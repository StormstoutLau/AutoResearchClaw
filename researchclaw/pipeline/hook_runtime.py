"""Lifecycle hook bus (P-287/P-288).

``hitl.hooks.HookRegistry`` already knew how to run pre/post/error/pause
hooks, but nothing in the pipeline ever instantiated it.  This module wires
it to the run/stage lifecycle behind ``config.hooks.enabled`` (default
``False``):

* ``run.start`` / ``run.end`` — recorded once per pipeline invocation
* ``stage.pre`` — after the HITL pre-stage decision, before execution
* ``stage.post`` — after the stage verdict is written
* ``stage.error`` — when ``execute_stage`` raises
* ``gate.decision`` — one record per gate in ``gate_report.json``

P-288 adds configuration (directories, event filter, timeout, fail policy,
shell allowlist) and entry-point plugin discovery.  ``stage.pre`` may raise
:class:`HookBlocked` when ``hooks.on_error == "closed"`` and a hook fails;
every other event is fail-open.  Every record is appended to
``run_dir/hooks.jsonl``; when disabled the bus is a no-op.
"""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from researchclaw.hitl.hooks import (
    DEFAULT_TIMEOUT_SEC,
    HookRegistry,
    HookResult,
)
from researchclaw.utils.paths import safe_join

logger = logging.getLogger(__name__)

HOOKS_LOG = "hooks.jsonl"
_MAX_TEXT = 1000

_KIND_BY_EVENT = {
    "stage.pre": "pre",
    "stage.post": "post",
    "stage.error": "error",
    "stage.pause": "pause",
}


class HookBlocked(RuntimeError):
    """A fail-closed ``stage.pre`` hook vetoed the stage (P-288)."""


def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@dataclass
class HookContext:
    """Everything a hook record needs about one lifecycle event."""

    event: str
    run_id: str
    stage: int | None = None
    stage_name: str = ""
    status: str = ""
    exit_class: str = ""
    error: str = ""
    artifacts: list[str] = field(default_factory=list)
    code_version: str = ""
    config_hash: str = ""
    extra: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "ts": _utcnow(),
            "event": self.event,
            "run_id": self.run_id,
            "stage": self.stage,
            "stage_name": self.stage_name,
            "status": self.status,
            "exit_class": self.exit_class,
            "error": str(self.error or "")[:_MAX_TEXT],
            "artifacts": list(self.artifacts),
            "code_version": self.code_version,
            "config_hash": self.config_hash,
            "extra": self.extra,
        }


def _result_dict(result: HookResult) -> dict[str, Any]:
    return {
        "hook_name": result.hook_name,
        "success": bool(result.success),
        "duration_sec": round(float(result.duration_sec), 6),
        "output": str(result.output or "")[:_MAX_TEXT],
        "error": str(result.error or "")[:500],
        "script_sha256": result.script_sha256,
        "timed_out": bool(result.timed_out),
    }


class HookRuntime:
    """Enabled/disabled wrapper around ``HookRegistry`` + ``hooks.jsonl``."""

    def __init__(
        self,
        run_dir: str | Path,
        run_id: str,
        *,
        enabled: bool = False,
        registry: HookRegistry | None = None,
        code_version: str = "",
        config_hash: str = "",
        events: tuple[str, ...] | list[str] = (),
        on_error: str = "open",
    ) -> None:
        self.run_dir = Path(run_dir)
        self.run_id = run_id
        self.enabled = bool(enabled)
        self.events = frozenset(str(item) for item in events if str(item))
        self.on_error = "closed" if str(on_error).lower() == "closed" else "open"
        self.registry = (
            registry
            if registry is not None
            else (HookRegistry(run_dir=self.run_dir) if self.enabled else None)
        )
        self.code_version = code_version
        self.config_hash = config_hash

    @classmethod
    def from_manifest(
        cls,
        run_dir: str | Path,
        run_id: str,
        config: Any,
        manifest: dict[str, Any] | None = None,
    ) -> "HookRuntime":
        hooks = getattr(config, "hooks", None)
        enabled = bool(getattr(hooks, "enabled", False))
        code = (manifest or {}).get("code") or {}
        registry = None
        if enabled:
            registry = HookRegistry(
                run_dir=Path(run_dir),
                timeout_sec=float(
                    getattr(hooks, "timeout_sec", DEFAULT_TIMEOUT_SEC)
                    or DEFAULT_TIMEOUT_SEC
                ),
                allow_shell=bool(getattr(hooks, "allow_shell", False)),
                extra_dirs=tuple(getattr(hooks, "dirs", ()) or ()),
            )
            for error in registry.load_entry_points():
                logger.warning("hook plugin skipped: %s", error)
        return cls(
            run_dir,
            run_id,
            enabled=enabled,
            registry=registry,
            code_version=str(code.get("code_version") or ""),
            config_hash=str((manifest or {}).get("config_hash") or ""),
            events=tuple(getattr(hooks, "events", ()) or ()),
            on_error=str(getattr(hooks, "on_error", "open") or "open"),
        )

    def context(self, event: str, **fields: Any) -> HookContext:
        return HookContext(
            event=event,
            run_id=self.run_id,
            code_version=self.code_version,
            config_hash=self.config_hash,
            **fields,
        )

    def emit(self, event: str, **fields: Any) -> list[dict[str, Any]]:
        """Run event hooks and append one ``hooks.jsonl`` record.

        Returns the serialized hook results (empty when disabled or filtered).
        """
        if not self.enabled:
            return []
        if self.events and event not in self.events:
            return []
        context = self.context(event, **fields)
        payload = context.as_dict()
        results: list[HookResult] = []
        if self.registry is not None:
            try:
                kind = _KIND_BY_EVENT.get(event)
                results = self.registry.run_hooks(
                    kind,
                    stage_num=int(context.stage or 0),
                    stage_name=context.stage_name,
                    event=event,
                    context=payload,
                    status=context.status or "done",
                    error=context.error,
                    reason=str(context.extra.get("reason") or context.error),
                )
            except Exception:  # noqa: BLE001 - a hook must never break a stage
                logger.warning("hook dispatch failed for %s", event, exc_info=True)
        payload["hooks"] = [_result_dict(result) for result in results]
        self._append(payload)
        if (
            event == "stage.pre"
            and self.on_error == "closed"
            and any(not result.success for result in results)
        ):
            failures = [
                result.hook_name for result in results if not result.success
            ]
            raise HookBlocked(
                "stage.pre hook vetoed the stage: " + ", ".join(failures)
            )
        return payload["hooks"]

    def _append(self, payload: dict[str, Any]) -> None:
        try:
            self.run_dir.mkdir(parents=True, exist_ok=True)
            with safe_join(self.run_dir, HOOKS_LOG).open(
                "a", encoding="utf-8",
            ) as handle:
                handle.write(json.dumps(payload, ensure_ascii=False) + "\n")
        except OSError:
            logger.warning("could not append %s", HOOKS_LOG, exc_info=True)

    def emit_gate_decisions(
        self, stage_dir: str | Path, *, stage: int, stage_name: str,
    ) -> list[dict[str, Any]]:
        """Record one ``gate.decision`` per gate in ``gate_report.json``."""
        if not self.enabled:
            return []
        report_path = Path(stage_dir) / "gate_report.json"
        if not report_path.is_file():
            return []
        try:
            report = json.loads(report_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return []
        out: list[dict[str, Any]] = []
        for gate in report.get("gates") or ():
            if not isinstance(gate, dict):
                continue
            out.extend(self.emit(
                "gate.decision",
                stage=stage,
                stage_name=stage_name,
                status=str(gate.get("status") or ""),
                exit_class=str(gate.get("exit_class") or ""),
                extra={
                    "gate": str(gate.get("gate") or ""),
                    "reason": str(gate.get("reason") or "")[:_MAX_TEXT],
                },
            ))
        return out


def read_hook_records(run_dir: str | Path) -> list[dict[str, Any]]:
    """Read ``hooks.jsonl`` for diagnostics (P-289 consumes this)."""
    path = Path(run_dir) / HOOKS_LOG
    if not path.is_file():
        return []
    records: list[dict[str, Any]] = []
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    for raw in lines:
        try:
            row = json.loads(raw)
        except json.JSONDecodeError:
            continue
        if isinstance(row, dict):
            records.append(row)
    return records

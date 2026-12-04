"""Lifecycle hook bus (P-287).

``hitl.hooks.HookRegistry`` already knew how to run pre/post/error/pause
hooks, but nothing in the pipeline ever instantiated it.  This module wires
it to the run/stage lifecycle behind ``config.hooks.enabled`` (default
``False``):

* ``run.start`` / ``run.end`` — recorded once per pipeline invocation
* ``stage.pre`` — after the HITL pre-stage decision, before execution
* ``stage.post`` — after the stage verdict is written
* ``stage.error`` — when ``execute_stage`` raises
* ``gate.decision`` — one record per gate in ``gate_report.json``

Every record is appended to ``run_dir/hooks.jsonl``.  When disabled the bus
is a no-op: no file is created and no callback runs, so behaviour is
identical to P-285.
"""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from researchclaw.hitl.hooks import HookRegistry, HookResult
from researchclaw.utils.paths import safe_join

logger = logging.getLogger(__name__)

HOOKS_LOG = "hooks.jsonl"
_MAX_TEXT = 1000

_EVENT_HOOKS = {
    "stage.pre": "pre",
    "stage.post": "post",
    "stage.error": "error",
    "stage.pause": "pause",
}


def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _status(value: Any) -> str:
    return str(getattr(value, "value", value) or "")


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
    ) -> None:
        self.run_dir = Path(run_dir)
        self.run_id = run_id
        self.enabled = bool(enabled)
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
        enabled = bool(getattr(getattr(config, "hooks", None), "enabled", False))
        code = (manifest or {}).get("code") or {}
        return cls(
            run_dir,
            run_id,
            enabled=enabled,
            registry=(HookRegistry(run_dir=Path(run_dir)) if enabled else None),
            code_version=str(code.get("code_version") or ""),
            config_hash=str((manifest or {}).get("config_hash") or ""),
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

        Returns the serialized hook results (empty when disabled).
        """
        if not self.enabled:
            return []
        context = self.context(event, **fields)
        results: list[HookResult] = []
        kind = _EVENT_HOOKS.get(event)
        if kind is not None and self.registry is not None:
            try:
                stage_num = int(context.stage or 0)
                if kind == "pre":
                    results = self.registry.run_pre_hooks(
                        stage_num, context.stage_name,
                    )
                elif kind == "post":
                    results = self.registry.run_post_hooks(
                        stage_num, context.stage_name, context.status or "done",
                    )
                elif kind == "error":
                    results = self.registry.run_error_hooks(
                        stage_num, context.stage_name, context.error,
                    )
                elif kind == "pause":
                    results = self.registry.run_pause_hooks(
                        stage_num, context.stage_name,
                        str(context.extra.get("reason") or context.error),
                    )
            except Exception:  # noqa: BLE001 - a hook must never break a stage
                logger.warning("hook dispatch failed for %s", event, exc_info=True)
        payload = context.as_dict()
        payload["hooks"] = [_result_dict(result) for result in results]
        try:
            self.run_dir.mkdir(parents=True, exist_ok=True)
            with safe_join(self.run_dir, HOOKS_LOG).open(
                "a", encoding="utf-8",
            ) as handle:
                handle.write(json.dumps(payload, ensure_ascii=False) + "\n")
        except OSError:
            logger.warning("could not append %s", HOOKS_LOG, exc_info=True)
        return payload["hooks"]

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

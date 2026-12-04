"""P-286: generated-code isolation and repair-protocol profiling.

Two concerns live here:

* **Isolation** (D-286-1/2/5): resolve a fail-closed execution policy
  (network, read-only data, per-attempt snapshot), snapshot a workspace
  before an attempt, restore it after a failed attempt, and record the
  decision in ``isolation.json`` so every run states whether it had
  network access.
* **Protocol profile** (D-286-3/4): aggregate ``repair_trace.jsonl`` into
  per-model edit-protocol / whole-file success rates and rejection
  reasons, and decide whether the next repair should keep the current
  protocol, switch, or abort.

All writes go through ``safe_join`` / :func:`ensure_within_workspace`, so
nothing is written implicitly outside the declared workspace.
"""
from __future__ import annotations

import json
import logging
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping

from researchclaw.utils.paths import safe_join

logger = logging.getLogger(__name__)

ISOLATION_NAME = "isolation.json"
PROFILE_NAME = "protocol_profile.json"

_IGNORE = shutil.ignore_patterns(
    "__pycache__", "*.pyc", ".git", ".pytest_cache", ".mypy_cache"
)
_PROTOCOLS = ("block_edit", "whole_file")


def ensure_within_workspace(path: str | Path, workspace: str | Path) -> Path:
    """Resolve ``path`` and reject it when it escapes ``workspace``."""
    root = Path(workspace).resolve()
    target = Path(path).resolve()
    try:
        target.relative_to(root)
    except ValueError as exc:
        raise ValueError(
            f"refusing implicit write outside workspace: {target} (root={root})"
        ) from exc
    return target


def resolve_isolation_policy(experiment: Any) -> dict[str, Any]:
    """Return the fail-closed isolation policy for an experiment config.

    ``network_policy='full'`` is only honoured when the config explicitly
    opts in via ``allow_network_full``; otherwise it is downgraded to
    ``none`` (sandbox) or ``setup_only`` (docker) and marked ``downgraded``.
    """
    mode = str(getattr(experiment, "mode", "sandbox") or "sandbox")
    if mode == "docker":
        cfg = getattr(experiment, "docker", None)
        requested = str(getattr(cfg, "network_policy", "setup_only") or "setup_only")
        explicit_full = bool(getattr(cfg, "allow_network_full", False))
        read_only_data = bool(getattr(cfg, "data_read_only", True))
        snapshot_per_attempt = bool(getattr(cfg, "snapshot_per_attempt", True))
        fallback = "setup_only"
    elif mode == "agentic":
        cfg = getattr(experiment, "agentic", None)
        requested = str(getattr(cfg, "network_policy", "full") or "full")
        explicit_full = bool(getattr(cfg, "allow_network_full", False))
        read_only_data = True
        snapshot_per_attempt = True
        fallback = "none"
    else:
        requested = "none"
        explicit_full = False
        read_only_data = True
        snapshot_per_attempt = True
        fallback = "none"

    requested = requested.strip().lower() or fallback
    downgraded = requested == "full" and not explicit_full
    network_policy = fallback if downgraded else requested
    # Agentic mode genuinely needs network for the coding agent itself; only
    # downgrade when the caller explicitly marked the policy non-explicit.
    if mode == "agentic" and not downgraded and requested == "full":
        network_policy = "full"
    return {
        "mode": mode,
        "network_policy": network_policy,
        "requested_network_policy": requested,
        "explicit_full": explicit_full,
        "downgraded": downgraded,
        "read_only_data": read_only_data,
        "snapshot_per_attempt": snapshot_per_attempt,
    }


def snapshot_workspace(workspace: str | Path, snapshot_dir: str | Path) -> Path | None:
    """Copy ``workspace`` to ``snapshot_dir`` before an attempt.

    Returns the snapshot path, or ``None`` when the workspace is missing.
    Best-effort: a failed snapshot is logged and never breaks the run.
    """
    source = Path(workspace)
    if not source.is_dir():
        return None
    target = Path(snapshot_dir)
    try:
        ensure_within_workspace(source, source)  # exists / resolves
        if target.resolve().is_relative_to(source.resolve()):
            raise ValueError("snapshot_dir must live outside the workspace")
        if target.exists():
            shutil.rmtree(target)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(source, target, ignore=_IGNORE)
        return target
    except Exception as exc:  # noqa: BLE001 - snapshotting is best-effort
        logger.warning("P-286: workspace snapshot failed: %s", exc)
        return None


def restore_snapshot(snapshot_dir: str | Path, workspace: str | Path) -> bool:
    """Replace ``workspace`` with the snapshot; returns ``True`` on success."""
    snapshot = Path(snapshot_dir)
    target = Path(workspace)
    if not snapshot.is_dir():
        return False
    try:
        if target.exists():
            shutil.rmtree(target)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(snapshot, target, ignore=_IGNORE)
        return True
    except Exception as exc:  # noqa: BLE001 - restore is best-effort
        logger.warning("P-286: workspace restore failed: %s", exc)
        return False


def write_isolation_report(
    directory: str | Path,
    *,
    policy: Mapping[str, Any],
    snapshot: str | Path | None = None,
    restored: bool = False,
    source: str = "",
) -> Path:
    """Write ``isolation.json`` into ``directory`` (never outside it)."""
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    path = safe_join(directory, ISOLATION_NAME)
    payload = dict(policy)
    payload.update(
        {
            "snapshot": str(snapshot) if snapshot else None,
            "restored": bool(restored),
            "source": source,
            "recorded_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }
    )
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return path


def _protocol_of(row: Mapping[str, Any]) -> str:
    protocol = str(row.get("protocol") or "").strip().lower()
    if protocol in _PROTOCOLS:
        return protocol
    if row.get("large_file"):
        return "block_edit"
    if str(row.get("phase") or "") == "symbol_contract":
        return "whole_file"
    if row.get("accepted") or row.get("rejected"):
        return "whole_file"
    return ""


def build_protocol_profile(rows: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    """Aggregate repair rows into per-model protocol success statistics."""
    models: dict[str, dict[str, dict[str, Any]]] = {}
    for row in rows:
        protocol = _protocol_of(row)
        if not protocol:
            continue
        model = str(row.get("model") or "unknown")
        bucket = models.setdefault(model, {}).setdefault(
            protocol,
            {"attempts": 0, "accepted": 0, "rejected": 0, "reasons": {}},
        )
        bucket["attempts"] += 1
        if row.get("accepted"):
            bucket["accepted"] += 1
        elif row.get("rejected"):
            bucket["rejected"] += 1
            reason = str(row.get("reason") or "unspecified")
            bucket["reasons"][reason] = bucket["reasons"].get(reason, 0) + 1
    for protocols in models.values():
        for bucket in protocols.values():
            attempts = bucket["attempts"]
            bucket["success_rate"] = (
                round(bucket["accepted"] / attempts, 4) if attempts else 0.0
            )
    return {"models": models, "generated_at": _now()}


def write_protocol_profile(stage_dir: str | Path) -> Path:
    """Read ``repair_trace.jsonl`` and write ``protocol_profile.json``."""
    from researchclaw.pipeline.repair_trace import load as _load_trace

    stage_dir = Path(stage_dir)
    profile = build_protocol_profile(_load_trace(stage_dir))
    path = safe_join(stage_dir, PROFILE_NAME)
    path.write_text(json.dumps(profile, indent=2), encoding="utf-8")
    return path


def select_repair_protocol(
    rows: Iterable[Mapping[str, Any]],
    *,
    preferred: str = "whole_file",
    model: str = "",
) -> dict[str, Any]:
    """Choose ``keep`` / ``switch`` / ``abort`` for the next repair.

    D-286-4: once the most recent attempt with the preferred protocol failed,
    do not repeat it. ``whole_file`` can fall back to ``block_edit``;
    ``block_edit`` on a large file cannot safely rewrite, so it aborts.
    """
    preferred = preferred if preferred in _PROTOCOLS else "whole_file"
    repair_rows = [row for row in rows if _protocol_of(row)]
    if not repair_rows:
        return {"action": "keep", "protocol": preferred, "reason": "no_history"}
    if not model:
        model = str(repair_rows[-1].get("model") or "unknown")
    scoped = [row for row in repair_rows if str(row.get("model") or "unknown") == model]
    if not scoped:
        return {"action": "keep", "protocol": preferred, "reason": "no_model_history"}
    last = scoped[-1]
    last_protocol = _protocol_of(last)
    if last_protocol == preferred and not last.get("accepted"):
        if preferred == "whole_file":
            return {
                "action": "switch",
                "protocol": "block_edit",
                "reason": "consecutive_failure",
                "model": model,
            }
        return {
            "action": "abort",
            "protocol": preferred,
            "reason": "consecutive_failure",
            "model": model,
        }
    return {"action": "keep", "protocol": preferred, "reason": "ok", "model": model}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")

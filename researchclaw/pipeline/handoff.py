"""Stage resume handoff (P-266).

``<stage_dir>/handoff.json`` is a *derived* view over the append-only step
journal (``steps.jsonl``), the repair-attempt ledger (``attempt_summary.json``)
and the persisted blueprint.  It exists so a resumed Stage 10 can be briefed
with facts (which modules finished, which are pending, what the last round
did) without replaying the whole journal into the prompt.

Invariants
----------
H-1  The handoff is derived, never an independent source of truth.  Deleting
     it loses nothing: the next write rebuilds it from the journal.
H-2  Only facts are copied — step ids, file names, digests, outcomes.  Raw
     failure text from the attempt ledger is deliberately excluded: replaying
     old error text anchors the model on the wrong fix (P-236 research,
     "Feedback That Backfires").
H-3  Every list is bounded so the document stays a compact resume brief rather
     than a second copy of the journal.
"""
from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping

from researchclaw.pipeline import attempt_ledger
from researchclaw.pipeline.step_journal import load_steps

logger = logging.getLogger(__name__)

HANDOFF_FILENAME = "handoff.json"
SCHEMA_VERSION = 1
MAX_COMPLETED_STEPS = 40
MAX_ARTIFACTS = 50
MAX_FAILED_ATTEMPTS = 5
MAX_PENDING_FILES = 40
MAX_BRIEF_FILES = 12


def _utcnow_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _blueprint_file_names(stage_dir: Path) -> list[str]:
    """Blueprints declared for this stage, best-effort (never raises)."""
    path = Path(stage_dir) / "architecture_spec.yaml"
    if not path.is_file():
        return []
    try:
        import yaml

        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001 - a broken blueprint is not fatal here
        return []
    entries = data.get("files") if isinstance(data, dict) else None
    if not isinstance(entries, list):
        return []
    names: list[str] = []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        name = entry.get("name") or entry.get("path") or entry.get("filename")
        if name:
            name = str(name).replace("\\", "/").rsplit("/", 1)[-1]
            if name not in names:
                names.append(name)
    return names


def _completed_steps(steps: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for entry in steps:
        if entry.get("status") != "done":
            continue
        outputs = entry.get("outputs")
        rows.append({
            "step_id": str(entry.get("step_id") or ""),
            "variant": str(entry.get("variant") or ""),
            "seq": int(entry.get("seq") or 0),
            "files": sorted(str(name) for name in outputs) if isinstance(
                outputs, Mapping
            ) else [],
        })
    return rows[-MAX_COMPLETED_STEPS:]


def _failed_attempts(stage_dir: Path) -> list[dict[str, Any]]:
    """Last rounds with *no* issue text — facts only (H-2)."""
    ledger = attempt_ledger.load(Path(stage_dir))
    rounds = ledger.get("rounds")
    if not isinstance(rounds, list):
        return []
    rows: list[dict[str, Any]] = []
    for row in rounds[-MAX_FAILED_ATTEMPTS:]:
        if not isinstance(row, Mapping):
            continue
        rows.append({
            "round": int(row.get("round") or 0),
            "phase": str(row.get("phase") or ""),
            "outcome": str(row.get("outcome") or ""),
            "files": sorted(str(name) for name in row.get("files") or []),
            "truncated": bool(row.get("truncated")),
        })
    return rows


def build_handoff(
    stage_dir: str | Path,
    *,
    stage_id: str,
    status: str,
    artifacts: Iterable[str] = (),
) -> dict[str, Any]:
    """Derive the handoff document (pure read of on-disk records)."""
    stage_dir = Path(stage_dir)
    steps = load_steps(stage_dir)
    completed = _completed_steps(steps)
    completed_files = {
        name for row in completed for name in row.get("files", [])
    }
    pending = [
        name for name in _blueprint_file_names(stage_dir)
        if name not in completed_files
    ][:MAX_PENDING_FILES]
    last_completed = None
    for entry in reversed(steps):
        if entry.get("status") == "done":
            last_completed = {
                "step_id": str(entry.get("step_id") or ""),
                "variant": str(entry.get("variant") or ""),
                "seq": int(entry.get("seq") or 0),
            }
            break

    failed = _failed_attempts(stage_dir)
    next_actions: list[str] = []
    if pending:
        next_actions.extend(f"generate:{name}" for name in pending[:MAX_BRIEF_FILES])
    if str(status) not in ("done", "succeeded", "success"):
        next_actions.append("retry_stage")

    return {
        "schema_version": SCHEMA_VERSION,
        "stage": str(stage_id),
        "status": str(status),
        "updated_at": _utcnow_iso(),
        "last_completed_step": last_completed,
        "completed_steps": completed,
        "pending_files": pending,
        "failed_attempts": failed,
        "artifacts": [str(name) for name in list(artifacts)[:MAX_ARTIFACTS]],
        "next_actions": next_actions,
    }


def write_handoff(
    stage_dir: str | Path,
    *,
    stage_id: str,
    status: str,
    artifacts: Iterable[str] = (),
) -> dict[str, Any] | None:
    """Write ``handoff.json`` atomically.  Best-effort — never blocks a stage."""
    try:
        payload = build_handoff(
            stage_dir, stage_id=stage_id, status=status, artifacts=artifacts,
        )
        path = Path(stage_dir) / HANDOFF_FILENAME
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8",
        )
        tmp.replace(path)
        return payload
    except Exception as exc:  # noqa: BLE001 - handoff is a convenience view
        logger.debug("handoff skipped: %s", exc)
        return None


def load_handoff(stage_dir: str | Path) -> dict[str, Any] | None:
    """Read ``handoff.json``; missing or corrupt yields ``None``."""
    path = Path(stage_dir) / HANDOFF_FILENAME
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def render_resume_brief(
    handoff: Mapping[str, Any] | None, *, limit_chars: int = 1500,
) -> str:
    """Compact, fact-only brief for the next attempt's prompt.

    Returns ``""`` when there is nothing to say, so callers can append the
    block unconditionally.
    """
    if not isinstance(handoff, Mapping) or not handoff:
        return ""
    completed: list[str] = []
    for row in handoff.get("completed_steps") or []:
        if not isinstance(row, Mapping):
            continue
        for name in row.get("files") or []:
            name = str(name)
            if name not in completed:
                completed.append(name)
    pending = [str(n) for n in handoff.get("pending_files") or []]
    failed = handoff.get("failed_attempts") or []

    lines = ["RESUME BRIEF (derived from steps.jsonl / attempt_summary.json)"]
    lines.append(f"- stage: {handoff.get('stage') or ''} ({handoff.get('status') or ''})")
    if completed:
        shown = ", ".join(completed[:MAX_BRIEF_FILES])
        suffix = "" if len(completed) <= MAX_BRIEF_FILES else f" (+{len(completed) - MAX_BRIEF_FILES} more)"
        lines.append(f"- completed modules: {shown}{suffix}")
    if pending:
        shown = ", ".join(pending[:MAX_BRIEF_FILES])
        suffix = "" if len(pending) <= MAX_BRIEF_FILES else f" (+{len(pending) - MAX_BRIEF_FILES} more)"
        lines.append(f"- pending modules: {shown}{suffix}")
    for row in failed[-2:]:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            f"- previous round: phase={row.get('phase') or '?'} "
            f"outcome={row.get('outcome') or '?'} "
            f"files={','.join(str(f) for f in row.get('files') or []) or '-'}"
        )
    if len(lines) == 2:
        return ""
    lines.append(
        "- reuse completed modules as-is; generate only pending modules and "
        "keep the contract blocks unchanged."
    )
    text = "\n".join(lines)
    return text if len(text) <= limit_chars else text[: limit_chars - 3] + "..."

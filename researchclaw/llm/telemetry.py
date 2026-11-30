"""Call-level LLM telemetry (P-240 / P-239 W-5).

One JSON line per successful call in ``<run_dir>/llm_calls.jsonl``::

    {"ts": "...", "run_id": "...", "stage": "10", "model": "...",
     "role": "executor", "prompt_tokens": 2789, "completion_tokens": 42429,
     "finish_reason": "stop", "truncated": false, "max_tokens": 65536,
     "context_length": 1048576, "elapsed_sec": 606.3}

``cost_log.jsonl`` answers "how much did it cost"; this log answers "why did it
stop, and was the budget the reason".  Writing is best-effort: telemetry must
never fail or slow down a call beyond one append.
"""

from __future__ import annotations

import json
import logging
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

LLM_CALLS_FILENAME = "llm_calls.jsonl"
SCHEMA_VERSION = 1
_LOCK = threading.Lock()


def _utcnow_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def record_call(
    *,
    model: str,
    role: str = "",
    prompt_tokens: int = 0,
    completion_tokens: int = 0,
    total_tokens: int = 0,
    max_tokens: int = 0,
    finish_reason: str = "",
    truncated: bool = False,
    elapsed_sec: float = 0.0,
    context_length: int = 0,
    extra: dict[str, Any] | None = None,
) -> None:
    """Append one call record under the active run directory, if any."""
    try:
        from researchclaw.cost_tracker import get_global_tracker

        tracker = get_global_tracker()
        run_dir = tracker.run_dir
        if run_dir is None:
            return
        record: dict[str, Any] = {
            "ts": _utcnow_iso(),
            "run_id": tracker.run_id,
            "stage": tracker.current_stage,
            "model": model,
            "role": role,
            "prompt_tokens": int(prompt_tokens or 0),
            "completion_tokens": int(completion_tokens or 0),
            "total_tokens": int(
                total_tokens
                or int(prompt_tokens or 0) + int(completion_tokens or 0)
            ),
            "max_tokens": int(max_tokens or 0),
            "finish_reason": finish_reason,
            "truncated": bool(truncated),
            "context_length": int(context_length or 0),
            "elapsed_sec": round(float(elapsed_sec or 0.0), 3),
            "schema_version": SCHEMA_VERSION,
        }
        if extra:
            record.update(extra)
        _append(Path(run_dir) / LLM_CALLS_FILENAME, record)
    except Exception as exc:  # noqa: BLE001 - telemetry must never break a call
        logger.debug("LLM telemetry skipped: %s", exc)


def load_calls(run_dir: Path) -> list[dict[str, Any]]:
    """Read ``llm_calls.jsonl`` (used by stage reports and tests)."""
    path = Path(run_dir) / LLM_CALLS_FILENAME
    if not path.is_file():
        return []
    rows: list[dict[str, Any]] = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        raw = raw.strip()
        if not raw:
            continue
        try:
            entry = json.loads(raw)
        except json.JSONDecodeError:
            continue
        if isinstance(entry, dict):
            rows.append(entry)
    return rows


def _append(path: Path, record: dict[str, Any]) -> None:
    line = json.dumps(record, ensure_ascii=False) + "\n"
    with _LOCK:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(line)

"""Repair-attempt ledger (P-240 / P-239 W-4, ledger form).

Every hard-validation round writes one compact row to
``<stage_dir>/attempt_summary.json``: which files were implicated, which issues
were reported, what the round did, and whether the reply was truncated.

The ledger is **diagnostic only**.  P-239 originally proposed injecting a
summary of older rounds into the next repair prompt; that was rejected because
ARC's repair prompts carry no conversation history (each round is rebuilt from
the current files) and because replayed failure text can anchor the model on
the wrong fix (P-236 research: "Feedback That Backfires").  The machine-readable
contract block and the current file contents stay the only prompt inputs.

Writing is best-effort and bounded: a broken ledger never blocks a repair, and
only the most recent :data:`MAX_ROUNDS` rows are kept.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

logger = logging.getLogger(__name__)

LEDGER_FILENAME = "attempt_summary.json"
SCHEMA_VERSION = 1
MAX_ROUNDS = 20
MAX_ISSUES = 12
ISSUE_TEXT_LIMIT = 240


def record(
    stage_dir: Path,
    *,
    round_no: int,
    phase: str,
    files: Iterable[str],
    issues: Iterable[str],
    outcome: str,
    max_tokens: int = 0,
    truncated: bool = False,
    extra: dict[str, Any] | None = None,
) -> bool:
    """Append one round to the ledger.  Returns False when it cannot be written."""
    row: dict[str, Any] = {
        "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "round": int(round_no),
        "phase": str(phase or ""),
        "files": sorted({str(name) for name in files if str(name)}),
        "issues": [
            str(issue)[:ISSUE_TEXT_LIMIT]
            for issue in list(issues)[:MAX_ISSUES]
        ],
        "outcome": str(outcome or ""),
        "max_tokens": int(max_tokens or 0),
        "truncated": bool(truncated),
    }
    if extra:
        row.update(extra)
    try:
        data = load(stage_dir)
        rounds = data.get("rounds") if isinstance(data.get("rounds"), list) else []
        rounds.append(row)
        payload = {
            "schema_version": SCHEMA_VERSION,
            "updated_at": row["ts"],
            "rounds": rounds[-MAX_ROUNDS:],
        }
        _write(stage_dir, payload)
        return True
    except Exception as exc:  # noqa: BLE001 - diagnostics must not block repair
        logger.debug("attempt ledger skipped: %s", exc)
        return False


def load(stage_dir: Path) -> dict[str, Any]:
    """Read the ledger; a missing/corrupt file yields an empty document."""
    path = Path(stage_dir) / LEDGER_FILENAME
    if not path.is_file():
        return {"schema_version": SCHEMA_VERSION, "rounds": []}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"schema_version": SCHEMA_VERSION, "rounds": []}
    if not isinstance(data, dict):
        return {"schema_version": SCHEMA_VERSION, "rounds": []}
    if not isinstance(data.get("rounds"), list):
        data["rounds"] = []
    return data


def _write(stage_dir: Path, payload: dict[str, Any]) -> None:
    stage_dir = Path(stage_dir)
    stage_dir.mkdir(parents=True, exist_ok=True)
    path = stage_dir / LEDGER_FILENAME
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    tmp.replace(path)

"""Stage 10 gate report and retry classification (P-247 / W1).

The 2026-12-01 review found that the LLM alignment judge ran before the
deterministic probe and metric checks, so a soft, uncalibrated judgement could
preempt hard evidence and trigger a whole-stage retry.  This module records
every gate outcome in one machine-readable report and defines which failures
may be retried by the executor.
"""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

from researchclaw.pipeline import gate_registry

GATE_REPORT = "gate_report.json"

# Whole-stage retries only make sense for infrastructure-class failures.  Code
# quality, contract and metric failures are deterministic: retrying the same
# prompt reproduces the same result and only burns hours.
RETRYABLE_EXIT_CLASSES = frozenset({"infra", "server", "capacity"})


def should_retry(exit_class: str | None) -> bool:
    """Backward-compatible retry policy.

    ``None`` keeps the historical behaviour (retry any failed stage) so other
    stages are unaffected; Stage 10 sets an explicit class on every failure.
    """
    if exit_class is None:
        return True
    return exit_class in RETRYABLE_EXIT_CLASSES


def _read(stage_dir: Path) -> dict:
    path = stage_dir / GATE_REPORT
    if not path.is_file():
        return {"gates": []}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"gates": []}
    if not isinstance(payload, dict) or not isinstance(payload.get("gates"), list):
        return {"gates": []}
    return payload


def _write(stage_dir: Path, payload: dict) -> None:
    stage_dir.mkdir(parents=True, exist_ok=True)
    path = stage_dir / GATE_REPORT
    fd, tmp_name = tempfile.mkstemp(
        dir=str(stage_dir), prefix=".gate_report.", suffix=".tmp",
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2)
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def record_gate(
    stage_dir: Path,
    gate: str,
    status: str,
    *,
    exit_class: str | None = None,
    reason: str = "",
    anchors: list[str] | None = None,
    extra: dict | None = None,
    attempt: int | None = None,
) -> dict:
    """Append one gate outcome atomically and return the new record.

    ``status`` is one of ``pass`` / ``warn`` / ``fail`` / ``skip``.
    ``attempt`` (P-252 / W6) lets a frame attribute a gate to one stage
    attempt; legacy callers leave it unset and the frame assigns those records
    to the latest attempt.

    P-284: the gate id must be registered in ``gate_registry``; an unknown id
    fails loudly instead of silently writing an untracked gate.
    """
    gate_registry.require(gate)
    payload = _read(stage_dir)
    record = {
        "gate": gate,
        "status": status,
        "exit_class": exit_class,
        "reason": reason,
        "anchors": list(anchors or []),
    }
    if attempt is not None:
        record["attempt"] = int(attempt)
    if extra:
        record["extra"] = extra
    payload["gates"].append(record)
    _write(stage_dir, payload)
    return record


def read_gate_report(stage_dir: Path) -> dict:
    """Read the accumulated gate report (never raises)."""
    return _read(stage_dir)

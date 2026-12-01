"""Run frame projection (P-252 / W6).

A frame is a pure projection of the append-only event log plus attempt records,
stage events and the stage gate report.  It never becomes a second source of
truth: ``events.jsonl`` remains authoritative and the frame can always be
rebuilt.  One frame exists per ``(stage, attempt)``.
"""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from pathlib import Path
from typing import Any

from researchclaw.pipeline.stage10_gates import read_gate_report
from researchclaw.runtime.attempt import (
    latest_attempt,
    read_attempt,
)
from researchclaw.runtime.event_log import EventLog, canonical_json
from researchclaw.runtime.stage_events import load_stage_events

FRAME_NAME = "run_frame.json"
SCHEMA_VERSION = 1
MAX_HASH_BYTES = 50 * 1024 * 1024


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return "sha256:" + digest.hexdigest()


def _frame_digest(frame: dict) -> str:
    body = {key: value for key, value in frame.items() if key != "frame_digest"}
    return "sha256:" + hashlib.sha256(
        canonical_json(body).encode("utf-8")
    ).hexdigest()


def _attempt_number(run_dir: Path, stage: int, attempt: int | None) -> int:
    if attempt is not None and int(attempt) > 0:
        return int(attempt)
    record = latest_attempt(run_dir, stage)
    if record and record.get("attempt"):
        return int(record["attempt"])
    return 1


def _events(run_dir: Path, stage: int, attempt: int) -> list[dict]:
    try:
        # P-252 review fix (D-20): the projection is read-only — it must
        # never mkdir or truncate a torn tail in the source log.
        rows = EventLog(run_dir, run_dir.name, read_only=True).read_all()
    except (OSError, ValueError):
        return []
    out = []
    for row in rows:
        if row.get("stage") != stage:
            continue
        row_attempt = row.get("attempt")
        if row_attempt is not None and int(row_attempt) != attempt:
            continue
        out.append(row)
    return out


def _gates(stage_dir: Path, stage: int, attempt: int, latest: int) -> list[dict]:
    records = read_gate_report(stage_dir).get("gates") or []
    out = []
    for record in records:
        gate_attempt = record.get("attempt")
        if gate_attempt is None:
            if attempt == latest:
                out.append(record)
            continue
        if int(gate_attempt) == attempt:
            out.append(record)
    return out


def _artifacts(run_dir: Path, stage: int, names: list[str]) -> list[dict]:
    stage_dir = run_dir / ("stage-%02d" % stage)
    out = []
    for name in names:
        rel = str(name).replace("\\", "/")
        path = stage_dir / rel if not rel.startswith("stage-") else run_dir / rel
        entry: dict[str, Any] = {"path": rel}
        if path.is_file():
            size = path.stat().st_size
            entry["bytes"] = size
            entry["sha256"] = (
                _sha256_file(path) if size <= MAX_HASH_BYTES else "skipped"
            )
        out.append(entry)
    return out


def fold(run_dir: str | Path, stage: int, attempt: int | None = None) -> dict:
    """Build one frame from the current sources (pure; does not write)."""
    run_dir = Path(run_dir)
    stage = int(stage)
    attempt = _attempt_number(run_dir, stage, attempt)
    stage_dir = run_dir / ("stage-%02d" % stage)

    events = _events(run_dir, stage, attempt)
    attempt_record = read_attempt(run_dir, stage, attempt) or {}
    stage_events = [
        event.as_dict() for event in load_stage_events(run_dir)
        if int(getattr(event, "stage", 0)) == stage
        and int(getattr(event, "attempt", 1)) == attempt
    ]

    status = str(attempt_record.get("status") or "unknown")
    exit_class = str(attempt_record.get("exit_class") or "")
    for row in events:
        kind = str(row.get("type") or "")
        if kind == "stage.completed":
            status = "done"
        elif kind == "stage.failed":
            status = "failed"
        elif kind == "stage.retried":
            # P-252 review fix (D-17): a retried attempt has no terminal
            # state of its own — never report it as done/failed (F9).
            status = "incomplete"

    timestamps = [str(row.get("ts")) for row in events if row.get("ts")]
    started_at = timestamps[0] if timestamps else str(attempt_record.get("started_at") or "")
    ended_at = timestamps[-1] if timestamps else str(attempt_record.get("ended_at") or "")

    latest = _attempt_number(run_dir, stage, None)
    artifacts = _artifacts(
        run_dir, stage, list(attempt_record.get("artifacts") or []),
    )
    frame = {
        "schema_version": SCHEMA_VERSION,
        "run_id": run_dir.name,
        "stage": stage,
        "attempt": attempt,
        "status": status,
        "exit_class": exit_class,
        "started_at": started_at,
        "ended_at": ended_at,
        "elapsed_sec": None,
        "gates": _gates(stage_dir, stage, attempt, latest),
        "artifacts": artifacts,
        "evidence_refs": [
            "stage-%02d/%s" % (stage, item["path"])
            for item in artifacts if item.get("sha256") not in (None, "skipped")
        ],
        "parent_attempt": attempt - 1 if attempt > 1 else None,
        "event_seq_range": [
            int(events[0]["seq"]) if events else None,
            int(events[-1]["seq"]) if events else None,
        ],
        "stage_events": stage_events,
    }
    frame["frame_digest"] = _frame_digest(frame)
    return frame


def _read_frames(path: Path) -> dict:
    if not path.is_file():
        return {"schema_version": SCHEMA_VERSION, "frames": []}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"schema_version": SCHEMA_VERSION, "frames": []}
    if not isinstance(data, dict) or not isinstance(data.get("frames"), list):
        return {"schema_version": SCHEMA_VERSION, "frames": []}
    return data


def _write_frames(path: Path, payload: dict) -> None:
    fd, tmp_name = tempfile.mkstemp(
        dir=str(path.parent), prefix=".run_frame.", suffix=".tmp",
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


def build_frame(
    run_dir: str | Path, stage: int, attempt: int | None = None,
) -> dict:
    """Compute and persist one frame (upsert, idempotent)."""
    run_dir = Path(run_dir)
    frame = fold(run_dir, stage, attempt)
    path = run_dir / FRAME_NAME
    payload = _read_frames(path)
    frames = [
        item for item in payload["frames"]
        if not (
            int(item.get("stage", -1)) == frame["stage"]
            and int(item.get("attempt", -1)) == frame["attempt"]
        )
    ]
    frames.append(frame)
    frames.sort(key=lambda item: (int(item.get("stage", 0)), int(item.get("attempt", 0))))
    payload["frames"] = frames
    _write_frames(path, payload)
    return frame


def verify_frame(
    run_dir: str | Path, stage: int, attempt: int | None = None,
) -> bool:
    """Recompute the frame and compare its digest with the persisted one."""
    run_dir = Path(run_dir)
    expected = fold(run_dir, stage, attempt)
    payload = _read_frames(run_dir / FRAME_NAME)
    for item in payload["frames"]:
        if (
            int(item.get("stage", -1)) == expected["stage"]
            and int(item.get("attempt", -1)) == expected["attempt"]
        ):
            return item.get("frame_digest") == expected["frame_digest"]
    return False

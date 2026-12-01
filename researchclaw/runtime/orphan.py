"""Orphaned-run reconciliation (P-251 / W5).

``orphaned`` is a derived state, never a ``StageStatus`` rewrite.  A lease that
is expired or whose process identity no longer matches is recorded in
``orphans.json``; the run can then be resumed or cancelled instead of being
silently counted as a normal failure.
"""

from __future__ import annotations

import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from researchclaw.runtime.lease import is_lease_live, read_lease

ORPHANS_NAME = "orphans.json"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _read(path: Path) -> list[dict]:
    if not path.is_file():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    return data if isinstance(data, list) else []


def _write(path: Path, records: list[dict]) -> None:
    fd, tmp_name = tempfile.mkstemp(
        dir=str(path.parent), prefix=".orphans.", suffix=".tmp",
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(records, handle, ensure_ascii=False, indent=2)
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def reconcile_orphans(run_dir: str | Path, *, now=None) -> list[dict]:
    """Record one orphan if the lease is no longer live; never rewrites status."""
    run_dir = Path(run_dir)
    lease = read_lease(run_dir)
    if lease is None or lease.released:
        return []
    if is_lease_live(lease, now=now):
        return []
    record = {
        "reason": "lease_expired_or_identity_mismatch",
        "owner": lease.owner,
        "pid": lease.pid,
        "fencing": lease.fencing,
        "acquired_at": lease.acquired_at,
        "expires_at": lease.expires_at,
        "boot_id": lease.boot_id,
        "pid_start_time": lease.pid_start_time,
        "detected_at": _now(),
    }
    path = run_dir / ORPHANS_NAME
    records = _read(path)
    key = (record["pid"], record["fencing"], record["expires_at"])
    if not any(
        (item.get("pid"), item.get("fencing"), item.get("expires_at")) == key
        for item in records
    ):
        records.append(record)
        _write(path, records)
    return [record]

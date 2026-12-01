"""Worker ready proof (P-251 / W5).

A port being open is not proof that a worker acquired the lease and reached
its main loop.  The worker writes ``ready.json`` once it is actually ready;
deployment scripts and the supervisor can then distinguish "starting" from
"ready" without guessing from process liveness.
"""

from __future__ import annotations

import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from researchclaw.runtime.lease import boot_identity

READY_NAME = "ready.json"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def write_ready_proof(
    run_dir: str | Path,
    *,
    stage: int = 0,
    attempt: int = 1,
) -> dict:
    """Atomically write the ready proof and return it."""
    run_dir = Path(run_dir)
    run_dir.mkdir(parents=True, exist_ok=True)
    boot_id, pid_start = boot_identity(os.getpid())
    payload = {
        "boot_id": boot_id,
        "pid": os.getpid(),
        "pid_start_time": pid_start,
        "stage": int(stage),
        "attempt": int(attempt),
        "ready_at": _now(),
    }
    target = run_dir / READY_NAME
    fd, tmp_name = tempfile.mkstemp(
        dir=str(run_dir), prefix=".ready.", suffix=".tmp",
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2)
        os.replace(tmp_name, target)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise
    return payload


def read_ready_proof(run_dir: str | Path) -> dict | None:
    path = Path(run_dir) / READY_NAME
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None

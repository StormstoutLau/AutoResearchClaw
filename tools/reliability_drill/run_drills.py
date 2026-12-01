"""B-station reliability drills R1/R3/R4/R9 (P-255 / R-253b).

Runs against the deployed ``researchclaw`` package and a scratch run dir; no
LLM, network or real pipeline is involved.

* R1: ``kill -9`` a lease holder -> ``reconcile_orphans`` records it once and
  the lease is not counted as a normal failure.
* R3: a live PID whose ``pid_start_time`` no longer matches (PID reuse) is not
  treated as a live lease.
* R4: two concurrent acquisitions -> exactly one winner, a ready proof owned
  by the winner, and the next acquisition gets ``fencing+1``.
* R9: a pending effect executes once; a poisoned effect is terminal and is
  not replayed by a second ``run_pending``.

Usage (on B station):
    ~/arc-venv/bin/python tools/reliability_drill/run_drills.py \
        --work-dir ~/arc-drills --json-out ~/arc-drills/report.json
"""

from __future__ import annotations

import argparse
import json
import os
import signal
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

import researchclaw
from researchclaw.runtime.event_log import EventLog
from researchclaw.runtime.lease import (
    LeaseBusy,
    acquire,
    is_lease_live,
    read_lease,
    release,
)
from researchclaw.runtime import outbox
from researchclaw.runtime.orphan import ORPHANS_NAME, reconcile_orphans
from researchclaw.runtime.ready import READY_NAME, read_ready_proof

REPO_ROOT = Path(researchclaw.__file__).resolve().parents[1]

CHILD_R1 = r"""
import sys, time
from researchclaw.runtime.lease import acquire
run_dir = sys.argv[1]
lease = acquire(run_dir, owner="drill-r1-child", ttl=300)
print("ACQUIRED %d %d" % (lease.pid, lease.fencing), flush=True)
time.sleep(300)
"""

CHILD_R4 = r"""
import json, sys, time
from pathlib import Path
from researchclaw.runtime.lease import acquire, LeaseBusy, release
from researchclaw.runtime.ready import write_ready_proof

run_dir, owner = sys.argv[1], sys.argv[2]
go = Path(run_dir) / "go"
deadline = time.time() + 15
while not go.exists():
    if time.time() > deadline:
        print(json.dumps({"status": "timeout"}), flush=True)
        raise SystemExit(3)
    time.sleep(0.01)
try:
    lease = acquire(run_dir, owner=owner, ttl=60)
except LeaseBusy:
    print(json.dumps({"status": "busy", "pid": None, "owner": owner}), flush=True)
    raise SystemExit(0)
proof = write_ready_proof(run_dir, stage=12, attempt=1)
print(json.dumps({
    "status": "acquired", "pid": lease.pid, "fencing": lease.fencing,
    "owner": owner, "ready_pid": proof.get("pid"),
}), flush=True)
time.sleep(3)
release(run_dir, lease)
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _wait_for(predicate, *, timeout: float = 20.0, interval: float = 0.02):
    deadline = time.time() + timeout
    while time.time() < deadline:
        value = predicate()
        if value:
            return value
        time.sleep(interval)
    return None


def _child_env() -> dict:
    env = dict(os.environ)
    env["PYTHONPATH"] = str(REPO_ROOT) + os.pathsep + env.get("PYTHONPATH", "")
    return env


def _run_child(code: str, *args: str) -> subprocess.Popen:
    return subprocess.Popen(
        [sys.executable, "-c", code, *args],
        cwd=str(REPO_ROOT),
        env=_child_env(),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )


def drill_r1(work: Path) -> dict:
    run_dir = work / "r1"
    run_dir.mkdir(parents=True, exist_ok=True)
    child = _run_child(CHILD_R1, str(run_dir))
    lease = _wait_for(lambda: read_lease(run_dir), timeout=20)
    if lease is None:
        child.kill()
        return {"passed": False, "detail": "child never acquired the lease"}
    if os.name == "nt":
        child.kill()
    else:
        os.kill(lease.pid, signal.SIGKILL)
    child.wait(timeout=15)
    first = reconcile_orphans(run_dir)
    second = reconcile_orphans(run_dir)
    orphans = json.loads((run_dir / ORPHANS_NAME).read_text(encoding="utf-8"))
    passed = (
        len(first) == 1
        and len(orphans) == 1
        and orphans[0].get("pid") == lease.pid
        and not is_lease_live(read_lease(run_dir))
    )
    return {
        "passed": passed,
        "child_pid": lease.pid,
        "child_exit": child.returncode,
        "orphan_records": len(orphans),
        "second_reconcile": len(second),
        "lease_live_after_kill": bool(is_lease_live(read_lease(run_dir))),
    }


def drill_r3(work: Path) -> dict:
    run_dir = work / "r3"
    run_dir.mkdir(parents=True, exist_ok=True)
    lease = acquire(run_dir, owner="drill-r3-parent", ttl=300)
    live_before = is_lease_live(lease)
    path = run_dir / "lease.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["pid_start_time"] = "pid-reuse-mismatch"
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    tampered = read_lease(run_dir)
    live_after = is_lease_live(tampered)
    orphans = reconcile_orphans(run_dir)
    release(run_dir, tampered)
    return {
        "passed": bool(live_before) and not live_after and len(orphans) == 1,
        "live_before": bool(live_before),
        "live_after_identity_mismatch": bool(live_after),
        "orphan_records": len(orphans),
        "pid_alive": True,
    }


def drill_r4(work: Path) -> dict:
    run_dir = work / "r4"
    run_dir.mkdir(parents=True, exist_ok=True)
    a = _run_child(CHILD_R4, str(run_dir), "drill-r4-a")
    b = _run_child(CHILD_R4, str(run_dir), "drill-r4-b")
    (run_dir / "go").write_text("go\n", encoding="utf-8")
    out_a, err_a = a.communicate(timeout=30)
    out_b, err_b = b.communicate(timeout=30)
    results = []
    for out in (out_a, out_b):
        lines = [line for line in out.splitlines() if line.strip()]
        if lines:
            try:
                results.append(json.loads(lines[-1]))
            except json.JSONDecodeError:
                results.append({"status": "bad-json", "raw": lines[-1][:200]})
        else:
            results.append({"status": "no-output"})
    statuses = sorted(item.get("status", "") for item in results)
    winner = next((item for item in results if item.get("status") == "acquired"), {})
    proof = read_ready_proof(run_dir)
    # Both children have exited by now; a fresh owner must get fencing+1.
    third = acquire(run_dir, owner="drill-r4-third", ttl=60)
    release(run_dir, third)
    passed = (
        statuses == ["acquired", "busy"]
        and proof is not None
        and int(proof.get("pid") or 0) == int(winner.get("pid") or -1)
        and third.fencing == 2
    )
    return {
        "passed": passed,
        "statuses": statuses,
        "winner_pid": winner.get("pid"),
        "ready_pid": (proof or {}).get("pid"),
        "ready_stage": (proof or {}).get("stage"),
        "third_fencing": third.fencing,
        "child_a_exit": a.returncode,
        "child_b_exit": b.returncode,
        "stderr_a": err_a[-300:],
        "stderr_b": err_b[-300:],
    }


def drill_r9(work: Path) -> dict:
    run_dir = work / "r9"
    run_dir.mkdir(parents=True, exist_ok=True)
    counter = run_dir / "side_effects.txt"
    log = EventLog(run_dir, "drill-r9", fsync=False)

    def handler(effect) -> str:
        with counter.open("a", encoding="utf-8") as handle:
            handle.write(effect.key + "\n")
        return "ok"

    healthy = outbox.enqueue(log, "drill.effect", {"n": 1})
    first = outbox.run_pending(log, handler)
    second = outbox.run_pending(log, handler)
    lines_after_healthy = len(counter.read_text(encoding="utf-8").splitlines())

    def poisoned(effect) -> str:
        with counter.open("a", encoding="utf-8") as handle:
            handle.write("poison\n")
        raise ValueError("simulated crash after side effect")

    outbox.enqueue(log, "drill.poison", {"n": 2})
    third = outbox.run_pending(log, poisoned)
    fourth = outbox.run_pending(log, poisoned)
    lines_final = len(counter.read_text(encoding="utf-8").splitlines())
    remaining = outbox.pending(log)
    passed = (
        first.get("ok") == 1
        and second == {"ok": 0, "failed": 0, "skipped": 0}
        and lines_after_healthy == 1
        and third.get("failed") == 1
        and fourth == {"ok": 0, "failed": 0, "skipped": 0}
        and lines_final == 2
        and remaining == []
    )
    return {
        "passed": passed,
        "healthy_effect": healthy.key,
        "first_run": first,
        "second_run": second,
        "poison_first": third,
        "poison_second": fourth,
        "side_effects": lines_final,
        "pending_after": [effect.key for effect in remaining],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run B-station reliability drills.")
    parser.add_argument("--work-dir", default="")
    parser.add_argument("--json-out", default="")
    args = parser.parse_args(argv)
    work = Path(args.work_dir) if args.work_dir else Path(
        tempfile.mkdtemp(prefix="arc-drills-")
    )
    work.mkdir(parents=True, exist_ok=True)
    results = {}
    for name, fn in (
        ("R1", drill_r1), ("R3", drill_r3),
        ("R4", drill_r4), ("R9", drill_r9),
    ):
        started = time.time()
        try:
            detail = fn(work)
        except Exception as exc:  # noqa: BLE001 - report the failing drill
            detail = {"passed": False, "error": f"{type(exc).__name__}: {exc}"}
        detail["elapsed_sec"] = round(time.time() - started, 3)
        results[name] = detail
        print(f"{name}: {'PASS' if detail.get('passed') else 'FAIL'} {detail}")
    report = {
        "schema": "reliability-drills/v1",
        "host": os.uname().nodename if hasattr(os, "uname") else os.name,
        "python": sys.version.split()[0],
        "work_dir": str(work),
        "generated_at": _now(),
        "results": results,
        "ok": all(item.get("passed") for item in results.values()),
    }
    payload = json.dumps(report, ensure_ascii=False, indent=2)
    print(payload)
    if args.json_out:
        Path(args.json_out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.json_out).write_text(payload + "\n", encoding="utf-8")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

"""Per-stage verdicts and the read-only ``explain`` view (P-285).

Stage outcomes used to be scattered across ``gate_report.json``,
``repair_trace.jsonl``, the attempt ledger and ``cost_log.jsonl``.  This
module writes one ``stage-NN/stage_verdict.json`` per finished stage with the
gates, attempts, accepted/rejected files, root cause and cost, and offers a
read-only aggregation for ``researchclaw explain``.

Historical runs (no verdict file) are reported as ``unknown`` and are never
retroactively marked failed (D-285-5).
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any

from researchclaw.pipeline.repro_manifest import read_manifest

VERDICT_NAME = "stage_verdict.json"
SCHEMA_VERSION = 1
_MAX_REASON = 300
_STAGE_DIR_RE = re.compile(r"^stage-(\d+)")

_FAILED_STATUSES = {"failed", "blocked_approval", "paused"}


def _status(value: Any) -> str:
    return str(getattr(value, "value", value) or "").lower()


def _trim(text: Any, limit: int = _MAX_REASON) -> str:
    return str(text or "").strip()[:limit]


def _read_json(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def _gates(stage_dir: Path) -> list[dict[str, Any]]:
    report = _read_json(stage_dir / "gate_report.json") or {}
    out: list[dict[str, Any]] = []
    for gate in report.get("gates") or ():
        if not isinstance(gate, dict):
            continue
        out.append({
            "gate": str(gate.get("gate") or ""),
            "status": str(gate.get("status") or ""),
            "exit_class": str(gate.get("exit_class") or ""),
            "reason": _trim(gate.get("reason")),
        })
    return out


def _repair(stage_dir: Path) -> dict[str, Any]:
    """Accepted/rejected files and the last rejection reason."""
    path = stage_dir / "repair_trace.jsonl"
    accepted: list[str] = []
    rejected: list[str] = []
    last_reason = ""
    rounds = 0
    if not path.is_file():
        return {"accepted": [], "rejected": [], "last_reason": "", "rounds": 0}
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        lines = []
    for raw in lines:
        raw = raw.strip()
        if not raw:
            continue
        try:
            row = json.loads(raw)
        except json.JSONDecodeError:
            continue
        if not isinstance(row, dict):
            continue
        rounds += 1
        for name in row.get("accepted") or ():
            if name not in accepted:
                accepted.append(str(name))
        for name in row.get("rejected") or ():
            if name not in rejected and name not in accepted:
                rejected.append(str(name))
        reason = _trim(row.get("reason"))
        if reason:
            last_reason = reason
    return {
        "accepted": accepted,
        "rejected": rejected,
        "last_reason": last_reason,
        "rounds": rounds,
    }


def _attempts(run_dir: Path, stage: int) -> tuple[int, dict[str, Any]]:
    directory = Path(run_dir) / "attempts" / ("stage-%02d" % int(stage))
    if not directory.is_dir():
        return 0, {}
    files = sorted(directory.glob("attempt-*.json"))
    last: dict[str, Any] = {}
    if files:
        # P-387 (S-5-b): numeric ordering — lexicographic sort selected
        # attempt-9.json over attempt-30.json and misreported exit_class=ok.
        def _attempt_number(path: Path) -> int:
            match = re.fullmatch(r"attempt-(\d+)\.json", path.name)
            return int(match.group(1)) if match else -1

        numbered = [p for p in files if _attempt_number(p) >= 0]
        last_path = max(numbered, key=_attempt_number) if numbered else files[-1]
        last = _read_json(last_path) or {}
    return len(files), last


def _stage_cost(run_dir: Path, stage_name: str) -> tuple[float, int]:
    path = Path(run_dir) / "cost_log.jsonl"
    if not path.is_file():
        return 0.0, 0
    cost = 0.0
    tokens = 0
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return 0.0, 0
    for raw in lines:
        try:
            row = json.loads(raw)
        except json.JSONDecodeError:
            continue
        if not isinstance(row, dict) or row.get("stage") != stage_name:
            continue
        try:
            cost += float(row.get("cost_usd", 0.0) or 0.0)
            tokens += int(row.get("total_tokens", 0) or 0)
        except (TypeError, ValueError):
            continue
    return round(cost, 6), tokens


def _hooks(run_dir: Path, stage: int) -> dict[str, Any]:
    """P-289: aggregate this stage's ``hooks.jsonl`` records."""
    try:
        from researchclaw.pipeline.hook_runtime import read_hook_records

        records = read_hook_records(run_dir)
    except Exception:  # noqa: BLE001 - observability must not break diagnosis
        records = []
    events = 0
    executions = 0
    failures = 0
    blocked_reason = ""
    for row in records:
        try:
            if int(row.get("stage")) != int(stage):
                continue
        except (TypeError, ValueError):
            continue
        events += 1
        results = row.get("hooks") or ()
        executions += len(results)
        failed = [item for item in results if not item.get("success")]
        failures += len(failed)
        if row.get("event") == "stage.pre" and failed:
            blocked_reason = str(row.get("error") or "stage.pre hook failed")
    return {
        "events": events,
        "executions": executions,
        "failures": failures,
        "blocked": bool(blocked_reason),
        "reason": blocked_reason,
    }


def build_stage_verdict(
    run_dir: str | Path,
    stage: int,
    result: Any,
    *,
    elapsed_sec: float = 0.0,
) -> dict[str, Any]:
    root = Path(run_dir)
    stage_dir = root / ("stage-%02d" % int(stage))
    stage_obj = getattr(result, "stage", None)
    stage_name = str(
        getattr(stage_obj, "name", "")
        or getattr(result, "stage_name", "")
        or ""
    )
    status = _status(getattr(result, "status", ""))
    attempts, last_attempt = _attempts(root, stage)
    repair = _repair(stage_dir)
    cost, tokens = _stage_cost(root, stage_name)
    error = _trim(getattr(result, "error", ""))
    return {
        "schema_version": SCHEMA_VERSION,
        "stage": int(stage),
        "stage_name": stage_name,
        "status": status,
        "verdict": (
            "pass" if status == "done"
            else "fail" if status in _FAILED_STATUSES
            else "unknown"
        ),
        "legacy": False,
        "decision": str(getattr(result, "decision", "") or ""),
        "exit_class": str(
            getattr(result, "exit_class", "") or last_attempt.get("exit_class") or ""
        ),
        "root_cause": error,
        "gates": _gates(stage_dir),
        "attempts": attempts,
        "repair": repair,
        "hooks": _hooks(root, int(stage)),
        "artifacts": [str(item) for item in getattr(result, "artifacts", ()) or ()],
        "elapsed_sec": round(float(elapsed_sec or 0.0), 3),
        "cost_usd": cost,
        "tokens": tokens,
    }


def write_stage_verdict(
    run_dir: str | Path,
    stage: int,
    result: Any,
    *,
    elapsed_sec: float = 0.0,
) -> Path:
    verdict = build_stage_verdict(
        run_dir, stage, result, elapsed_sec=elapsed_sec,
    )
    target = Path(run_dir) / ("stage-%02d" % int(stage)) / VERDICT_NAME
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(target.suffix + ".tmp")
    tmp.write_text(
        json.dumps(verdict, indent=2, ensure_ascii=False), encoding="utf-8",
    )
    os.replace(tmp, target)
    return target


def _minimal_verdict(stage: int, stage_name: str) -> dict[str, Any]:
    """Historical run: report what exists, never a retroactive failure."""
    return {
        "schema_version": SCHEMA_VERSION,
        "stage": int(stage),
        "stage_name": stage_name,
        "status": "unknown",
        "verdict": "unknown",
        "legacy": True,
        "decision": "",
        "exit_class": "",
        "root_cause": "",
        "gates": [],
        "attempts": 0,
        "repair": {"accepted": [], "rejected": [], "last_reason": "", "rounds": 0},
        "artifacts": [],
        "elapsed_sec": None,
        "cost_usd": None,
        "tokens": None,
    }


def explain_run(run_dir: str | Path) -> dict[str, Any]:
    """Read-only summary: manifest + per-stage verdicts (no stage is run)."""
    root = Path(run_dir)
    if not root.is_dir():
        raise FileNotFoundError(f"run directory not found: {root}")
    stages: list[dict[str, Any]] = []
    for child in sorted(root.iterdir()):
        match = _STAGE_DIR_RE.match(child.name)
        if not match or not child.is_dir():
            continue
        verdict = _read_json(child / VERDICT_NAME)
        stages.append(
            verdict if verdict is not None
            else _minimal_verdict(int(match.group(1)), child.name)
        )
    stages.sort(key=lambda item: int(item.get("stage") or 0))
    summary = {
        "stages": len(stages),
        "pass": sum(1 for item in stages if item.get("verdict") == "pass"),
        "fail": sum(1 for item in stages if item.get("verdict") == "fail"),
        "unknown": sum(1 for item in stages if item.get("verdict") == "unknown"),
    }
    return {
        "run_dir": str(root),
        "manifest": read_manifest(root),
        "stages": stages,
        "summary": summary,
    }

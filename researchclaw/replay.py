"""Deterministic Stage 10 gate replay (P-281).

Replays the static gates that field runs exercise after code generation, but
without LLM calls or sandbox execution. A case directory contains a blueprint,
the generated ``files/`` and an ``expected.json``; a run directory is replayed
against ``stage-10/experiment``. The report is JSON-serialisable so CI and the
CLI can compare expectations.
"""
from __future__ import annotations

import json
import math
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from statistics import median
from typing import Any, Mapping

from researchclaw.experiment.validator import check_variable_scoping
from researchclaw.gates import (
    GateRule,
    effective_mode,
    precision_report,
    shadow_record,
)
from researchclaw.pipeline.codegen_evidence import check_symbol_contract, load_blueprint
from researchclaw.pipeline.entrypoint_contract import entrypoint_issues
from researchclaw.pipeline.metric_scan import scan_source
from researchclaw.pipeline.repair_trace import load as load_repair_trace
from researchclaw.replay_metrics import (
    baseline_view,
    build_metrics,
    compare_views,
    corpus_hash,
    preflight_gate,
    report_digest,
)

SCHEMA_VERSION = 2
CASE_FILES_DIR = "files"
EXPECTED_NAME = "expected.json"


class ReplayError(ValueError):
    """The replay input cannot be interpreted."""


@dataclass
class GateResult:
    ok: bool
    findings: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {"ok": self.ok, "findings": list(self.findings)}


def _read_python_files(project: Path) -> dict[str, str]:
    files: dict[str, str] = {}
    for path in sorted(project.glob("*.py")):
        if path.is_file():
            files[path.name] = path.read_text(encoding="utf-8")
    return files


def _project_dir(root: Path) -> Path | None:
    for candidate in (
        root / CASE_FILES_DIR,
        root / "experiment",
        root / "stage-10" / "experiment",
        root,
    ):
        if candidate.is_dir() and any(candidate.glob("*.py")):
            return candidate
    return None


def _blueprint_dir(root: Path) -> Path:
    stage10 = root / "stage-10"
    return stage10 if stage10.is_dir() else root


def _syntax_gate(files: Mapping[str, str]) -> GateResult:
    findings: list[str] = []
    for name, code in files.items():
        try:
            compile(code, name, "exec")
        except SyntaxError as exc:
            findings.append(f"{name}: {exc.msg} (line {exc.lineno})")
    return GateResult(ok=not findings, findings=findings)


def _entrypoint_gate(files: Mapping[str, str]) -> GateResult:
    main = files.get("main.py")
    if not main:
        return GateResult(ok=False, findings=["main.py is missing"])
    issues = entrypoint_issues(main)
    return GateResult(ok=not issues, findings=list(issues))


def _contract_gate(
    blueprint: Mapping[str, Any] | None, files: Mapping[str, str],
) -> GateResult:
    if blueprint is None:
        return GateResult(ok=False, findings=["architecture blueprint unavailable"])
    failures = check_symbol_contract(blueprint, files)
    return GateResult(
        ok=not failures,
        findings=[f"{failure.code}: {failure.detail}" for failure in failures],
    )


def _scoping_gate(files: Mapping[str, str]) -> GateResult:
    findings: list[str] = []
    for name, code in files.items():
        findings.extend(check_variable_scoping(code, name))
    return GateResult(ok=not findings, findings=findings)


def _metric_gate(files: Mapping[str, str]) -> GateResult:
    main = files.get("main.py", "")
    if not main:
        return GateResult(ok=True, findings=[])
    findings = [
        f"{finding.code}: {finding.detail}"
        for finding in scan_source(main)
        if finding.severity == "fail"
    ]
    return GateResult(ok=not findings, findings=findings)


def _is_corpus(root: Path) -> bool:
    if (root / EXPECTED_NAME).is_file():
        return False
    return any(
        (child / EXPECTED_NAME).is_file()
        for child in root.iterdir()
        if child.is_dir()
    )


def _apply_policy(
    report: dict[str, Any],
    *,
    registry: Mapping[str, GateRule] | None,
    precision: Mapping[str, Any] | None = None,
) -> None:
    for name, gate in report["gates"].items():
        if name == "preflight":
            continue
        p = None
        if precision and isinstance(precision.get(name), Mapping):
            p = precision[name].get("precision")
        gate["mode"] = effective_mode(name, precision=p, registry=registry)
    report["policy_ok"] = all(
        gate["ok"] or gate.get("mode") in ("warn", "shadow")
        for name, gate in report["gates"].items()
        if name != "preflight"
    )
    report["shadow"] = [
        shadow_record(name, gate["findings"])
        for name, gate in report["gates"].items()
        if name != "preflight" and gate.get("mode") == "shadow" and gate["findings"]
    ]


def _timing_summary(samples: list[float]) -> dict[str, Any]:
    if not samples:
        return {"samples": 0, "median": None, "p95": None}
    ordered = sorted(samples)
    index = max(0, min(len(ordered) - 1, math.ceil(0.95 * len(ordered)) - 1))
    return {
        "samples": len(ordered),
        "median": median(ordered),
        "p95": ordered[index],
    }


def _trace_rows(root: Path) -> list[dict[str, Any]]:
    """Read ``repair_trace.jsonl`` from a run or stage directory (read-only)."""
    candidates = (root / "stage-10", root)
    for candidate in candidates:
        if (candidate / "repair_trace.jsonl").is_file():
            return load_repair_trace(candidate)
    return []


def _attempt_seconds(root: Path) -> list[float]:
    """Observed attempt durations from ``attempts/stage-*/attempt-*.json``."""
    values: list[float] = []
    for path in sorted(root.glob("attempts/stage-*/attempt-*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            started = datetime.fromisoformat(str(data.get("started_at") or ""))
            ended = datetime.fromisoformat(str(data.get("ended_at") or ""))
        except (OSError, ValueError, TypeError):
            continue
        seconds = (ended - started).total_seconds()
        if seconds >= 0:
            values.append(seconds)
    return values


def replay_corpus(
    path: str | Path,
    *,
    registry: Mapping[str, GateRule] | None = None,
    preflight: bool = True,
    repeats: int = 1,
    warmup: int = 0,
) -> dict[str, Any]:
    """Replay every case under a corpus root, with gate precision and metrics."""
    root = Path(path)
    cases = sorted(
        child for child in root.iterdir()
        if child.is_dir() and (child / EXPECTED_NAME).is_file()
    )
    if not cases:
        raise ReplayError(f"no replay cases under: {root}")
    reports = [
        replay_path(case, registry=registry, preflight=preflight)
        for case in cases
    ]
    precision = precision_report(reports, registry=registry)
    for report in reports:
        _apply_policy(report, registry=registry, precision=precision)
    timing: dict[str, Any] | None = None
    if repeats > 1 or warmup > 0:
        for _ in range(max(0, warmup)):
            for case in cases:
                replay_path(case, registry=registry, preflight=preflight)
        samples: list[float] = []
        for _ in range(max(1, repeats)):
            started = time.perf_counter()
            for case in cases:
                replay_path(case, registry=registry, preflight=preflight)
            samples.append((time.perf_counter() - started) * 1000)
        timing = {"replay_elapsed_ms": _timing_summary(samples)}
    matched = all(report.get("matched", report["ok"]) for report in reports)
    case_summaries = [
        {
            "case": report["path"],
            "matched": report.get("matched"),
            "ok": report["ok"],
            "preflight_ok": report.get("preflight_ok"),
            "blocking_ok": report.get("blocking_ok"),
            "policy_ok": report["policy_ok"],
            "gates": report["gates"],
            "expected_preflight_codes": report.get("expected_preflight_codes", []),
            "case_timing": report.get("case_timing"),
        }
        for report in reports
    ]
    report_out: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "path": str(root),
        "corpus": True,
        "ok": matched,
        "matched": matched,
        "cases": case_summaries,
        "precision": precision,
        "shadow": [row for report in reports for row in report.get("shadow", [])],
        "corpus_hash": corpus_hash(reports),
    }
    metrics = build_metrics(reports)
    if timing:
        metrics["gates"]["saved_duration"]["replay_elapsed_ms"] = timing["replay_elapsed_ms"]
    baseline = baseline_view(reports)
    report_out["metrics"] = metrics
    report_out["metrics_schema_version"] = metrics["schema_version"]
    report_out["timing"] = timing or {}
    report_out["baseline"] = baseline
    report_out["comparison"] = compare_views(report_out, baseline)
    report_out["report_digest"] = report_digest(report_out)
    return report_out


def replay_path(
    path: str | Path,
    *,
    registry: Mapping[str, GateRule] | None = None,
    preflight: bool = True,
    repeats: int = 1,
    warmup: int = 0,
) -> dict[str, Any]:
    """Replay one case, corpus, or run directory.

    Raises ``ReplayError`` on bad input.
    """
    root = Path(path)
    if not root.is_dir():
        raise ReplayError(f"replay path does not exist: {root}")
    if _is_corpus(root):
        return replay_corpus(
            root, registry=registry, preflight=preflight,
            repeats=repeats, warmup=warmup,
        )
    project = _project_dir(root)
    if project is None:
        raise ReplayError(f"no Python files found under: {root}")
    blueprint = load_blueprint(_blueprint_dir(root))
    metric = str(blueprint.get("metric") or "") if isinstance(blueprint, Mapping) else ""
    files = _read_python_files(project)
    gates: dict[str, Any] = {
        "syntax": _syntax_gate(files),
        "entrypoint": _entrypoint_gate(files),
        "contract": _contract_gate(blueprint, files),
        "scoping": _scoping_gate(files),
        "metric_scan": _metric_gate(files),
    }
    if preflight:
        gates["preflight"] = preflight_gate(files, blueprint, metric, str(project))
    legacy_ok = all(
        _gate_ok(gate) for name, gate in gates.items() if name != "preflight"
    )
    preflight_ok = _gate_ok(gates["preflight"]) if "preflight" in gates else None
    report: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "path": str(root),
        "project": str(project),
        "ok": legacy_ok,
        "preflight_ok": preflight_ok,
        "blocking_ok": legacy_ok and preflight_ok is not False,
        "gates": {
            name: gate.as_dict() if isinstance(gate, GateResult) else gate
            for name, gate in gates.items()
        },
    }
    expected_path = root / EXPECTED_NAME
    if expected_path.is_file():
        expected = _load_expected(expected_path)
        diffs = _compare(gates, expected)
        report["expected"] = expected
        report["matched"] = not diffs
        report["diffs"] = diffs
        expected_codes = expected.get("expected_preflight_codes")
        if isinstance(expected_codes, list):
            report["expected_preflight_codes"] = [
                str(code) for code in expected_codes if str(code)
            ]
        case_timing = expected.get("timing")
        if isinstance(case_timing, Mapping):
            report["case_timing"] = dict(case_timing)
    _apply_policy(report, registry=registry)
    trace_rows = _trace_rows(root)
    attempt_seconds = _attempt_seconds(root)
    report["metrics"] = build_metrics([report], trace_rows, attempt_seconds)
    if trace_rows:
        report["trace_rows"] = len(trace_rows)
    if attempt_seconds:
        report["attempt_seconds"] = attempt_seconds
    report["report_digest"] = report_digest(report)
    return report


def _gate_ok(gate: Any) -> bool:
    if isinstance(gate, GateResult):
        return gate.ok
    return bool(gate.get("ok")) if isinstance(gate, Mapping) else False


def _gate_findings(gate: Any) -> list[str]:
    if isinstance(gate, GateResult):
        return list(gate.findings)
    return list(gate.get("findings") or []) if isinstance(gate, Mapping) else []


def _load_expected(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ReplayError(f"expected.json unreadable: {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise ReplayError(f"expected.json is not an object: {path}")
    return data


def _compare(
    gates: Mapping[str, Any], expected: Mapping[str, Any],
) -> list[dict[str, Any]]:
    diffs: list[dict[str, Any]] = []
    expected_gates = expected.get("gates") or {}
    if isinstance(expected_gates, Mapping):
        for name, want_ok in expected_gates.items():
            gate = gates.get(str(name))
            if gate is None:
                diffs.append({"gate": name, "reason": "unknown_gate"})
            elif _gate_ok(gate) != bool(want_ok):
                diffs.append({
                    "gate": name,
                    "reason": "ok_mismatch",
                    "expected": bool(want_ok),
                    "actual": _gate_ok(gate),
                })
    expected_contains = expected.get("contains") or {}
    if isinstance(expected_contains, Mapping):
        for name, needles in expected_contains.items():
            gate = gates.get(str(name))
            if gate is None:
                diffs.append({"gate": name, "reason": "unknown_gate"})
                continue
            text = "\n".join(_gate_findings(gate))
            for needle in needles if isinstance(needles, list) else []:
                if str(needle) not in text:
                    diffs.append({
                        "gate": name,
                        "reason": "missing_finding",
                        "needle": str(needle),
                    })
    return diffs

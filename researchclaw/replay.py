"""Deterministic Stage 10 gate replay (P-281).

Replays the static gates that field runs exercise after code generation, but
without LLM calls or sandbox execution. A case directory contains a blueprint,
the generated ``files/`` and an ``expected.json``; a run directory is replayed
against ``stage-10/experiment``. The report is JSON-serialisable so CI and the
CLI can compare expectations.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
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

SCHEMA_VERSION = 1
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
        p = None
        if precision and isinstance(precision.get(name), Mapping):
            p = precision[name].get("precision")
        gate["mode"] = effective_mode(name, precision=p, registry=registry)
    report["policy_ok"] = all(
        gate["ok"] or gate["mode"] in ("warn", "shadow")
        for gate in report["gates"].values()
    )
    report["shadow"] = [
        shadow_record(name, gate["findings"])
        for name, gate in report["gates"].items()
        if gate["mode"] == "shadow" and gate["findings"]
    ]


def replay_corpus(
    path: str | Path,
    *,
    registry: Mapping[str, GateRule] | None = None,
) -> dict[str, Any]:
    """Replay every case under a corpus root and compute gate precision."""
    root = Path(path)
    cases = sorted(
        child for child in root.iterdir()
        if child.is_dir() and (child / EXPECTED_NAME).is_file()
    )
    if not cases:
        raise ReplayError(f"no replay cases under: {root}")
    reports = [replay_path(case, registry=registry) for case in cases]
    precision = precision_report(reports, registry=registry)
    for report in reports:
        _apply_policy(report, registry=registry, precision=precision)
    matched = all(report.get("matched", report["ok"]) for report in reports)
    return {
        "schema_version": SCHEMA_VERSION,
        "path": str(root),
        "corpus": True,
        "ok": matched,
        "matched": matched,
        "cases": [
            {
                "case": report["path"],
                "matched": report.get("matched"),
                "ok": report["ok"],
                "policy_ok": report["policy_ok"],
            }
            for report in reports
        ],
        "precision": precision,
        "shadow": [row for report in reports for row in report.get("shadow", [])],
    }


def replay_path(
    path: str | Path,
    *,
    registry: Mapping[str, GateRule] | None = None,
) -> dict[str, Any]:
    """Replay one case, corpus, or run directory.

    Raises ``ReplayError`` on bad input.
    """
    root = Path(path)
    if not root.is_dir():
        raise ReplayError(f"replay path does not exist: {root}")
    if _is_corpus(root):
        return replay_corpus(root, registry=registry)
    project = _project_dir(root)
    if project is None:
        raise ReplayError(f"no Python files found under: {root}")
    blueprint = load_blueprint(_blueprint_dir(root))
    files = _read_python_files(project)
    gates = {
        "syntax": _syntax_gate(files),
        "entrypoint": _entrypoint_gate(files),
        "contract": _contract_gate(blueprint, files),
        "scoping": _scoping_gate(files),
        "metric_scan": _metric_gate(files),
    }
    report: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "path": str(root),
        "project": str(project),
        "ok": all(gate.ok for gate in gates.values()),
        "gates": {name: gate.as_dict() for name, gate in gates.items()},
    }
    expected_path = root / EXPECTED_NAME
    if expected_path.is_file():
        expected = _load_expected(expected_path)
        diffs = _compare(gates, expected)
        report["expected"] = expected
        report["matched"] = not diffs
        report["diffs"] = diffs
    _apply_policy(report, registry=registry)
    return report


def _load_expected(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ReplayError(f"expected.json unreadable: {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise ReplayError(f"expected.json is not an object: {path}")
    return data


def _compare(
    gates: Mapping[str, GateResult], expected: Mapping[str, Any],
) -> list[dict[str, Any]]:
    diffs: list[dict[str, Any]] = []
    expected_gates = expected.get("gates") or {}
    if isinstance(expected_gates, Mapping):
        for name, want_ok in expected_gates.items():
            gate = gates.get(str(name))
            if gate is None:
                diffs.append({"gate": name, "reason": "unknown_gate"})
            elif bool(gate.ok) != bool(want_ok):
                diffs.append({
                    "gate": name,
                    "reason": "ok_mismatch",
                    "expected": bool(want_ok),
                    "actual": gate.ok,
                })
    expected_contains = expected.get("contains") or {}
    if isinstance(expected_contains, Mapping):
        for name, needles in expected_contains.items():
            gate = gates.get(str(name))
            if gate is None:
                diffs.append({"gate": name, "reason": "unknown_gate"})
                continue
            text = "\n".join(gate.findings)
            for needle in needles if isinstance(needles, list) else []:
                if str(needle) not in text:
                    diffs.append({
                        "gate": name,
                        "reason": "missing_finding",
                        "needle": str(needle),
                    })
    return diffs

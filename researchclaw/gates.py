"""Gate rule registry and precision metrics (P-282).

The registry is the single place that declares how a deterministic gate may
block a run. ``effective_mode`` downgrades a rule to ``warn`` when its measured
precision is below the rule's threshold, and ``shadow`` keeps a rule
observational regardless of its findings.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable, Mapping

DEFAULT_MIN_PRECISION = 0.95
MODES = ("critical", "warn", "shadow")


@dataclass(frozen=True)
class GateRule:
    gate_id: str
    severity: str = "critical"
    shadow: bool = False
    min_precision: float = DEFAULT_MIN_PRECISION
    corpus_cases: tuple[str, ...] = ()

    def as_dict(self) -> dict[str, Any]:
        return {
            "gate_id": self.gate_id,
            "severity": self.severity,
            "shadow": self.shadow,
            "min_precision": self.min_precision,
            "corpus_cases": list(self.corpus_cases),
        }


def default_registry() -> dict[str, GateRule]:
    return {
        "syntax": GateRule("syntax", corpus_cases=("clean", "entrypoint-missing-guard")),
        "entrypoint": GateRule(
            "entrypoint", corpus_cases=("clean", "entrypoint-missing-guard"),
        ),
        "contract": GateRule("contract", corpus_cases=("signature-drift", "clean")),
        "scoping": GateRule("scoping", corpus_cases=("scoping-branch-safe", "clean")),
        "metric_scan": GateRule("metric_scan", corpus_cases=("clean",)),
    }


def rule_for(
    gate_id: str, registry: Mapping[str, GateRule] | None = None,
) -> GateRule:
    rules = registry or default_registry()
    return rules.get(gate_id, GateRule(gate_id))


def effective_mode(
    gate_id: str,
    *,
    precision: float | None,
    registry: Mapping[str, GateRule] | None = None,
) -> str:
    """Resolve ``critical`` / ``warn`` / ``shadow`` for one gate."""
    rule = rule_for(gate_id, registry)
    if rule.shadow:
        return "shadow"
    if precision is not None and precision < rule.min_precision:
        return "warn"
    return rule.severity if rule.severity in MODES else "critical"


def precision_report(
    case_reports: Iterable[Mapping[str, Any]],
    *,
    registry: Mapping[str, GateRule] | None = None,
) -> dict[str, dict[str, Any]]:
    """Compute TP/FP/FN/TN and precision per gate from replay reports.

    A case only contributes when its ``expected.json`` names the gate.
    Unnamed cases are counted as ``unknown`` and never inflate precision.
    """
    rules = registry or default_registry()
    stats: dict[str, dict[str, int]] = {
        gate_id: {"tp": 0, "fp": 0, "fn": 0, "tn": 0, "unknown": 0}
        for gate_id in rules
    }
    for report in case_reports:
        expected = report.get("expected") if isinstance(report, Mapping) else None
        expected_gates = (expected or {}).get("gates") if isinstance(expected, Mapping) else None
        actual_gates = report.get("gates") if isinstance(report, Mapping) else None
        if not isinstance(expected_gates, Mapping) or not isinstance(actual_gates, Mapping):
            continue
        for gate_id, want_ok in expected_gates.items():
            if gate_id not in stats:
                continue
            actual = actual_gates.get(str(gate_id))
            if not isinstance(actual, Mapping) or "ok" not in actual:
                stats[gate_id]["unknown"] += 1
                continue
            want = bool(want_ok)
            got = bool(actual["ok"])
            if want and got:
                stats[gate_id]["tn"] += 1
            elif want and not got:
                stats[gate_id]["fp"] += 1
            elif not want and not got:
                stats[gate_id]["tp"] += 1
            else:
                stats[gate_id]["fn"] += 1

    out: dict[str, dict[str, Any]] = {}
    for gate_id, counts in stats.items():
        positives = counts["tp"] + counts["fp"]
        precision = counts["tp"] / positives if positives else None
        out[gate_id] = {
            **counts,
            "precision": None if precision is None else round(precision, 4),
            "mode": effective_mode(gate_id, precision=precision, registry=rules),
            "rule": rules[gate_id].as_dict(),
        }
    return out


def shadow_record(gate_id: str, findings: list[str]) -> dict[str, Any]:
    """One JSONL-ready shadow observation (no blocking effect)."""
    return {"gate": gate_id, "mode": "shadow", "findings": list(findings)}

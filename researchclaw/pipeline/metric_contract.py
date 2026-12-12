"""Runtime metric contract (P-247 / W2).

The P-240 postmortem showed a run can pass every Stage 10 gate while the
reported ``primary_metric`` is ``0.0`` because ``main()`` swallowed the real
exception and returned a fallback.  This module validates the *value* and its
provenance, not just the ``METRIC_DEF`` name.
"""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping

import yaml

ALLOWED_SOURCES = frozenset(
    {"provider", "structured", "stdout_parsed", "estimate", "fallback", "unknown"}
)
EXPECTATION_NAME = "metric_expectation.json"
# B-38 M2-A: the config default is a legal token but not a scientific metric.
# Stage 9 must replace it with a real endpoint before code generation.
PLACEHOLDER_METRIC = "primary_metric"


@dataclass(frozen=True)
class MetricIssue:
    code: str
    detail: str
    severity: str = "fail"


@dataclass
class MetricContractResult:
    ok: bool
    failures: list[MetricIssue] = field(default_factory=list)
    warnings: list[MetricIssue] = field(default_factory=list)
    values: list[float] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "ok": self.ok,
            "values": list(self.values),
            "failures": [
                {"code": i.code, "detail": i.detail} for i in self.failures
            ],
            "warnings": [
                {"code": i.code, "detail": i.detail} for i in self.warnings
            ],
        }


def normalize_metric(name: str) -> str:
    """Case/whitespace/hyphen-insensitive key for metric name comparison."""
    return re.sub(r"[\s\-]+", "_", str(name or "").strip().lower())


def is_placeholder_metric(name: str) -> bool:
    """True when ``name`` is the generic config placeholder."""
    return normalize_metric(name) == PLACEHOLDER_METRIC


def metric_values(metrics: dict[str, Any], metric_key: str) -> list[float]:
    """Collect numeric values for *metric_key* from a flat metrics mapping.

    Accepts the exact key, ``<prefix>/<metric>`` and ``<metric>_mean`` because
    the generated scripts use all three shapes.
    """
    if not isinstance(metrics, dict):
        return []
    key = str(metric_key or "").strip()
    if not key:
        return []
    values: list[float] = []
    for name, raw in metrics.items():
        text = str(name)
        if not (
            text == key
            or text.endswith("/" + key)
            or text == key + "_mean"
        ):
            continue
        if isinstance(raw, bool) or not isinstance(raw, (int, float)):
            continue
        values.append(float(raw))
    return values


def validate_metrics(
    metrics: dict[str, Any],
    *,
    metric_key: str,
    direction: str = "",
    source: str = "unknown",
    n_eval: int | None = None,
    baseline: float | None = None,
    canary: float | None = None,
    expected_conditions: int | None = None,
    per_condition: Mapping[str, Any] | None = None,
) -> MetricContractResult:
    """Validate metric value, sample count and provenance.

    Rules (P-246 D-8 / P-256 R-253d):
    - metric must exist and be finite;
    - ``n_eval`` must be positive;
    - ``source="fallback"`` with a zero metric is a silent failure;
    - a zero metric for a ``higher`` metric is only legal when the baseline is
      also zero **and** a non-zero canary proves the evaluation ran;
    - a metric not better than the provided baseline is rejected;
    - the observed per-condition count must match the plan.
    """
    failures: list[MetricIssue] = []
    warnings: list[MetricIssue] = []
    source = str(source or "unknown")
    if source not in ALLOWED_SOURCES:
        warnings.append(MetricIssue(
            "metric_source_unknown", f"unknown metric source {source!r}", "warn",
        ))
    values = metric_values(metrics, metric_key)
    if not values:
        failures.append(MetricIssue(
            "metric_missing", f"metric {metric_key!r} not found in results",
        ))
    for value in values:
        if not math.isfinite(value):
            failures.append(MetricIssue(
                "metric_non_finite", f"{metric_key}={value!r}",
            ))
    if n_eval is not None:
        if int(n_eval) <= 0:
            failures.append(MetricIssue(
                "metric_n_eval", f"n_eval={n_eval} must be positive",
            ))
    elif len(values) <= 0:
        failures.append(MetricIssue(
            "metric_n_eval", "no numeric evaluations found",
        ))
    if expected_conditions is not None:
        expected = int(expected_conditions)
        if expected <= 0:
            failures.append(MetricIssue(
                "metric_condition_count",
                f"expected_conditions={expected} must be positive",
            ))
        elif isinstance(per_condition, Mapping) and per_condition:
            if len(per_condition) != expected:
                failures.append(MetricIssue(
                    "metric_condition_count",
                    f"plan expects {expected} conditions; results expose "
                    f"{len(per_condition)}",
                ))

    finite = [v for v in values if math.isfinite(v)]
    if finite:
        zero = all(abs(v) <= 1e-12 for v in finite)
        if zero and source == "fallback":
            failures.append(MetricIssue(
                "metric_fallback_zero",
                "fallback metric is zero; evaluation did not run",
            ))
        elif zero and str(direction).strip().lower() in ("higher", "maximize", "max"):
            if baseline is None:
                failures.append(MetricIssue(
                    "metric_zero_unverified",
                    "higher-is-better metric is zero without a baseline",
                ))
            elif canary is None:
                failures.append(MetricIssue(
                    "metric_canary_missing",
                    "zero metric with a zero baseline needs a non-zero canary",
                ))
            elif not math.isfinite(float(canary)) or abs(float(canary)) <= 1e-12:
                failures.append(MetricIssue(
                    "metric_canary_zero",
                    f"canary={canary!r} does not prove the evaluation ran",
                ))
            else:
                warnings.append(MetricIssue(
                    "metric_zero",
                    "metric is zero, baseline is zero and canary is non-zero",
                    "warn",
                ))
        if baseline is not None and math.isfinite(float(baseline)):
            base = float(baseline)
            direction_l = str(direction).strip().lower()
            # Legal zero (D-8): zero vs a zero baseline is not a regression;
            # provenance was already decided by the checks above.
            if zero and abs(base) <= 1e-12:
                pass
            elif direction_l in ("higher", "maximize", "max"):
                if max(finite) <= base:
                    failures.append(MetricIssue(
                        "metric_not_better_than_baseline",
                        f"max({metric_key})={max(finite):.6g} <= baseline={base:.6g}",
                    ))
            elif direction_l in ("lower", "minimize", "min"):
                if min(finite) >= base:
                    failures.append(MetricIssue(
                        "metric_not_better_than_baseline",
                        f"min({metric_key})={min(finite):.6g} >= baseline={base:.6g}",
                    ))
    if not values:
        return MetricContractResult(False, failures, warnings, [])
    return MetricContractResult(not failures, failures, warnings, values)


# ---------------------------------------------------------------------------
# P-256 (R-253d): Stage 11 metric expectation + Stage 12 independent recompute
# ---------------------------------------------------------------------------


def _as_float(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def parse_metric_expectation(exp_plan: str) -> dict:
    """Independently read metric/baseline/canary/conditions from the plan.

    Stage 11 writes this block; Stage 12 consumes it so the runtime does not
    silently re-derive (or lose) the declared baseline/canary.
    """
    expectation: dict[str, Any] = {
        "metric": None,
        "direction": None,
        "baseline": None,
        "canary": None,
        "expected_conditions": None,
    }
    try:
        data = yaml.safe_load(str(exp_plan or ""))
    except (yaml.YAMLError, ValueError):
        return expectation
    if not isinstance(data, (dict, list)):
        return expectation
    conditions: list[str] = []

    def _take(key: str, value: Any) -> None:
        if key in ("primary_metric", "metric_key", "metric"):
            if expectation["metric"] is None:
                if isinstance(value, str) and value.strip():
                    expectation["metric"] = value.strip()
                elif isinstance(value, list):
                    first = next(
                        (str(item).strip() for item in value
                         if isinstance(item, str) and str(item).strip()),
                        None,
                    )
                    expectation["metric"] = first
        elif key in ("metric_direction", "direction"):
            if expectation["direction"] is None and isinstance(value, str):
                direction = value.strip().lower()
                if direction in ("higher", "maximize", "max", "lower",
                                 "minimize", "min"):
                    expectation["direction"] = direction
        elif key == "higher_is_better":
            if expectation["direction"] is None and isinstance(value, bool):
                expectation["direction"] = "higher" if value else "lower"
        elif key in ("baseline_metric", "baseline"):
            if expectation["baseline"] is None:
                expectation["baseline"] = _as_float(value)
        elif key in ("canary_metric", "canary", "canary_score"):
            if expectation["canary"] is None:
                expectation["canary"] = _as_float(value)
        elif key in ("conditions", "treatments"):
            if isinstance(value, dict):
                conditions.extend(str(name) for name in value)
            elif isinstance(value, list):
                for item in value:
                    if isinstance(item, dict):
                        name = item.get("name") or item.get("id")
                        if name:
                            conditions.append(str(name))
                    elif isinstance(item, str):
                        conditions.append(item)

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            for key, value in node.items():
                _take(str(key).lower(), value)
                walk(value)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    walk(data)
    names = {name for name in conditions if name}
    if names:
        expectation["expected_conditions"] = len(names)
    return expectation


def write_metric_expectation(stage_dir: str | Path, exp_plan: str) -> dict:
    """Persist Stage 11's independent metric expectation."""
    expectation = parse_metric_expectation(exp_plan)
    target = Path(stage_dir) / EXPECTATION_NAME
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(expectation, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return expectation


def load_metric_expectation(run_dir: str | Path) -> dict:
    """Read the Stage 11 expectation; any problem yields ``{}``."""
    path = Path(run_dir) / "stage-11" / EXPECTATION_NAME
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}

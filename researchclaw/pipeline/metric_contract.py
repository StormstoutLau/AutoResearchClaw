"""Runtime metric contract (P-247 / W2).

The P-240 postmortem showed a run can pass every Stage 10 gate while the
reported ``primary_metric`` is ``0.0`` because ``main()`` swallowed the real
exception and returned a fallback.  This module validates the *value* and its
provenance, not just the ``METRIC_DEF`` name.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

ALLOWED_SOURCES = frozenset(
    {"provider", "structured", "stdout_parsed", "estimate", "fallback", "unknown"}
)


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


def _metric_values(metrics: dict[str, Any], metric_key: str) -> list[float]:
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
) -> MetricContractResult:
    """Validate metric value, sample count and provenance.

    Rules (P-246 D-8):
    - metric must exist and be finite;
    - ``n_eval`` must be positive;
    - ``source="fallback"`` with a zero metric is a silent failure;
    - a zero metric for a ``higher`` metric without a baseline is unverified;
    - a metric not better than the provided baseline is rejected.
    """
    failures: list[MetricIssue] = []
    warnings: list[MetricIssue] = []
    source = str(source or "unknown")
    if source not in ALLOWED_SOURCES:
        warnings.append(MetricIssue(
            "metric_source_unknown", f"unknown metric source {source!r}", "warn",
        ))
    values = _metric_values(metrics, metric_key)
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
                    "higher-is-better metric is zero without a baseline/canary",
                ))
            else:
                warnings.append(MetricIssue(
                    "metric_zero", "metric is zero but baseline is zero too", "warn",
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

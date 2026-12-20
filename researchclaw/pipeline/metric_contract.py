"""Runtime metric contract (P-247 / W2).

The P-240 postmortem showed a run can pass every Stage 10 gate while the
reported ``primary_metric`` is ``0.0`` because ``main()`` swallowed the real
exception and returned a fallback.  This module validates the *value* and its
provenance, not just the ``METRIC_DEF`` name.
"""

from __future__ import annotations

import json
import logging
import math
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping, Sequence

import yaml

logger = logging.getLogger(__name__)

ALLOWED_SOURCES = frozenset(
    {"provider", "structured", "stdout_parsed", "estimate", "fallback", "unknown"}
)
EXPECTATION_NAME = "metric_expectation.json"
# P-398 S-4: adapt parse_metric_expectation to the current Stage 09 schema.
METRIC_EXPECTATION_CURRENT_SCHEMA_ENABLED = True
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


def _plan_metric_names(data: Mapping[str, Any]) -> list[str]:
    """Ordered, non-empty metric names declared by a parsed Stage 9 plan."""
    raw = data.get("metrics")
    if isinstance(raw, list):
        items = list(raw)
    elif raw is None:
        items = []
    else:
        items = [raw]
    names: list[str] = []
    for item in items:
        if isinstance(item, Mapping):
            name = item.get("name") or item.get("metric") or item.get("key")
        else:
            name = item
        text = str(name or "").strip()
        if text:
            names.append(text)
    return names


def _canonical_higher_lower(direction: str | None) -> str | None:
    if direction in ("higher", "maximize", "max"):
        return "higher"
    if direction in ("lower", "minimize", "min"):
        return "lower"
    return None


def _metric_definition_direction(definition: Mapping[str, Any]) -> tuple[str | None, list[tuple[str, str]]]:
    """Read direction declarations inside ``metric_definition``.

    Returns ``(normalized_direction, declarations)`` where declarations carries
    ``(field_name, 'higher'|'lower')`` for conflict detection.
    """
    declarations: list[tuple[str, str]] = []
    for key in ("direction", "metric_direction"):
        if key in definition:
            normalized = _normalize_expectation_direction(definition.get(key))
            canonical = _canonical_higher_lower(normalized)
            if canonical is not None:
                declarations.append((key, canonical))
    if "higher_is_better" in definition:
        value = definition.get("higher_is_better")
        if isinstance(value, bool):
            declarations.append(
                ("higher_is_better", "higher" if value else "lower")
            )
    if not declarations:
        return None, declarations
    canonical = declarations[0][1]
    return canonical, declarations


def validate_metric_definition(plan: Any) -> list[str]:
    """P-400 / D-399-2: hard validation errors for ``metric_definition``.

    Missing declarations stay legacy-compatible (old plans never emitted this
    contract).  Only explicit but invalid/contradictory declarations are
    errors, so Stage 09 can pause instead of silently guessing a metric.
    """
    if isinstance(plan, str):
        try:
            plan = yaml.safe_load(plan)
        except Exception:  # noqa: BLE001 - caller validates readable plans
            return []
    if not isinstance(plan, Mapping):
        return []
    definition = plan.get("metric_definition")
    if not isinstance(definition, Mapping):
        return []
    errors: list[str] = []

    if "primary_metric" in definition:
        raw = definition.get("primary_metric")
        if not isinstance(raw, str) or not raw.strip():
            errors.append(
                "metric_definition.primary_metric must be a non-empty string"
            )
        elif is_placeholder_metric(raw):
            errors.append(
                "metric_definition.primary_metric must not be a placeholder"
            )
        else:
            tokens = _plan_metric_names(plan)
            if raw.strip() not in tokens:
                errors.append(
                    "metric_definition.primary_metric "
                    f"{raw.strip()!r} is not one of metrics {tokens!r}"
                )

    for key in ("direction", "metric_direction"):
        if key in definition:
            value = definition.get(key)
            normalized = _normalize_expectation_direction(value)
            if normalized is None:
                errors.append(
                    f"metric_definition.{key} must be maximize|minimize "
                    f"(got {value!r})"
                )
    if "higher_is_better" in definition:
        value = definition.get("higher_is_better")
        if not isinstance(value, bool):
            errors.append(
                "metric_definition.higher_is_better must be boolean "
                f"(got {value!r})"
            )

    _, declarations = _metric_definition_direction(definition)
    if len({canonical for _, canonical in declarations}) > 1:
        detail = ", ".join(f"{key}={value}" for key, value in declarations)
        errors.append(
            "metric_definition direction declaration conflict: " + detail
        )

    for key in ("baseline", "baseline_metric", "canary", "canary_score"):
        if key in definition and _as_float(definition.get(key)) is None:
            errors.append(
                f"metric_definition.{key} must be numeric "
                f"(got {definition.get(key)!r})"
            )
    return errors


def plan_metric(exp_plan: str) -> str:
    """Primary metric declared by the Stage 9 plan (B-38 M2-A).

    The config key used to be the only source, so a scenario-specific metric
    (``auroc_delta``) was replaced by the ``primary_metric`` default before the
    blueprint was even written.  Reading the plan first keeps generation tied to
    the experiment that was designed.

    P-348: promoted from ``_code_generation._plan_metric`` so Stage 10 and
    Stage 12 share one plan parser (no second YAML implementation).
    P-400 / D-399-2: when ``metric_definition.primary_metric`` is declared it is
    authoritative and must match an entry in ``metrics``; an invalid declaration
    returns "" instead of silently falling back to ``metrics[0]``.
    """
    text = str(exp_plan or "").strip()
    if not text:
        return ""
    try:
        data = yaml.safe_load(text)
    except Exception:  # noqa: BLE001 - unreadable plan means no plan metric
        logger.warning("exp_plan is not readable YAML; treating as no metric")
        return ""
    if not isinstance(data, dict):
        return ""
    definition = data.get("metric_definition")
    if isinstance(definition, Mapping) and "primary_metric" in definition:
        declared = definition.get("primary_metric")
        declared_text = declared.strip() if isinstance(declared, str) else ""
        tokens = _plan_metric_names(data)
        if (
            not declared_text
            or is_placeholder_metric(declared_text)
            or declared_text not in tokens
        ):
            return ""
        return declared_text
    for name in _plan_metric_names(data):
        if name and not is_placeholder_metric(name):
            return name
    return ""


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


def _normalize_expectation_direction(value: Any) -> str | None:
    """Explicit direction declaration only; never inferred from metric names."""
    if isinstance(value, bool):
        return "higher" if value else "lower"
    if isinstance(value, str):
        direction = value.strip().lower()
        if direction in ("higher", "maximize", "max", "lower", "minimize", "min"):
            return direction
    return None


def _condition_identity(item: Any) -> str | None:
    if isinstance(item, str):
        name = item.strip()
        return name or None
    if isinstance(item, Mapping):
        for key in ("condition_ref", "name", "id"):
            value = item.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
    return None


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

    if isinstance(data, dict):
        # P-400 / A2: scan only declared scopes instead of the entire tree, so
        # unrelated nested mappings cannot inject a stray metric/direction.
        # Legacy top-level fields and the legacy ``experiment`` subtree stay
        # compatible; the canonical ``metric_definition`` block is handled
        # below under the current-schema switch.
        for key, value in data.items():
            lowered = str(key).lower()
            if lowered in ("experiment", "metric_definition"):
                continue
            _take(lowered, value)
            if lowered == "metrics" and isinstance(value, list):
                walk(value)
        experiment = data.get("experiment")
        if isinstance(experiment, (dict, list)):
            walk(experiment)
    elif isinstance(data, list):
        walk(data)
    names = {name for name in conditions if name}
    if names:
        expectation["expected_conditions"] = len(names)
    definition = data.get("metric_definition") if isinstance(data, dict) else None
    if METRIC_EXPECTATION_CURRENT_SCHEMA_ENABLED:
        primary_declared = False
        if isinstance(definition, Mapping):
            if "primary_metric" in definition:
                primary_declared = True
                raw_primary = definition.get("primary_metric")
                primary_text = (
                    raw_primary.strip() if isinstance(raw_primary, str) else ""
                )
                if (
                    primary_text
                    and not is_placeholder_metric(primary_text)
                    and primary_text in _plan_metric_names(data)
                ):
                    expectation["metric"] = primary_text
                else:
                    expectation["metric"] = None
                    logger.warning(
                        "Stage 11: invalid metric_definition.primary_metric %r; "
                        "not silently falling back to metrics[0]",
                        raw_primary,
                    )
            for field_name, keys in (
                ("baseline", ("baseline", "baseline_metric")),
                ("canary", ("canary", "canary_score")),
            ):
                for key in keys:
                    if key in definition:
                        value = _as_float(definition.get(key))
                        if value is not None:
                            expectation[field_name] = value
                        break
            canonical_direction, _ = _metric_definition_direction(definition)
            if canonical_direction is not None:
                expectation["direction"] = canonical_direction
        if expectation["metric"] is None and not primary_declared:
            plan_metric_name = ""
            try:
                plan_metric_name = str(plan_metric(exp_plan) or "").strip()
            except Exception:  # noqa: BLE001 - plan parser must not break Stage 11
                plan_metric_name = ""
            if plan_metric_name and not is_placeholder_metric(plan_metric_name):
                expectation["metric"] = plan_metric_name
            elif isinstance(definition, Mapping):
                candidate = definition.get("name")
                if (
                    isinstance(candidate, str)
                    and candidate.strip()
                    and not is_placeholder_metric(candidate)
                ):
                    expectation["metric"] = candidate.strip()
        if expectation["expected_conditions"] is None and isinstance(data, dict):
            schema_conditions: set[str] = set()
            for list_key in ("baselines", "proposed_methods", "ablations"):
                raw = data.get(list_key)
                if isinstance(raw, list):
                    for item in raw:
                        name = _condition_identity(item)
                        if name:
                            schema_conditions.add(name)
            if not schema_conditions:
                controls = data.get("controls")
                if isinstance(controls, Mapping):
                    for side in ("positive", "negative"):
                        name = _condition_identity(controls.get(side))
                        if name:
                            schema_conditions.add(name)
            if schema_conditions:
                expectation["expected_conditions"] = len(schema_conditions)
        if expectation["direction"] is None and isinstance(data, dict):
            scopes: list[Mapping] = [data]
            if isinstance(definition, Mapping):
                scopes.append(definition)
            for scope in scopes:
                for key in ("higher_is_better", "direction", "metric_direction"):
                    direction = _normalize_expectation_direction(scope.get(key))
                    if direction is not None:
                        expectation["direction"] = direction
                        break
                if expectation["direction"] is not None:
                    break
        if isinstance(data, dict) and data and all(
            expectation[key] is None
            for key in ("metric", "direction", "baseline", "canary", "expected_conditions")
        ):
            logger.warning(
                "Stage 11: metric_expectation is entirely null for non-empty "
                "exp_plan; parser may be out of date with Stage 09 schema"
            )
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


# ---------------------------------------------------------------------------
# P-348: Stage 12 contract metric resolution
# ---------------------------------------------------------------------------

METRIC_SOURCE_NAME = "metric_source.json"
DECLARATION_NAME = "metric_declaration.json"
_SUFFIX_WORDS = ("score", "metric", "value")
_DIRECTION_ALIASES = {
    "higher": "maximize",
    "maximize": "maximize",
    "max": "maximize",
    "lower": "minimize",
    "minimize": "minimize",
    "min": "minimize",
}


@dataclass(frozen=True)
class MetricResolution:
    """Outcome of the four-tier contract metric lookup (DESIGN §5.1)."""

    key: str
    source: str
    placeholder_seen: bool
    candidates: tuple[str, ...]


@dataclass(frozen=True)
class LayerSelection:
    """Values kept for the selected layer (DESIGN §5.3)."""

    layer: str  # "path" | "mean" | "top" | ""
    matched_key: str
    values: tuple[float, ...]


def candidate_keys(name: str) -> tuple[str, ...]:
    """Expand a declared metric name into the spellings results may use.

    ``Change-point detection F1 score`` yields the original name, the
    ``snake_case`` full form and the short ``f1`` tail.  Empty or
    symbol-only input yields ``()``.
    """
    text = str(name or "").strip()
    if not text or not re.search(r"[0-9a-zA-Z]", text):
        return ()
    candidates: list[str] = []

    def _add(value: str) -> None:
        value = str(value or "").strip()
        if value and value not in candidates:
            candidates.append(value)

    _add(text)
    _add(normalize_metric(text))
    tokens = [part for part in re.split(r"[\s\-]+", text) if part]
    while tokens and tokens[-1].lower() in _SUFFIX_WORDS:
        tokens.pop()
    if tokens:
        _add(re.sub(r"[^0-9a-z]+", "", tokens[-1].lower()))
    return tuple(candidates)


def metric_values_tagged(
    metrics: Mapping[str, Any], candidates: Sequence[str],
) -> list[tuple[str, str, float]]:
    """Collect ``(matched_candidate, layer, value)`` triples.

    Each candidate is matched with the three shapes the generated scripts use
    (exact, ``<prefix>/<candidate>``, ``<candidate>_mean``); booleans and
    non-numeric values are skipped.
    """
    if not isinstance(metrics, Mapping):
        return []
    wanted = [str(item).strip() for item in candidates or () if str(item or "").strip()]
    tagged: list[tuple[str, str, float]] = []
    for name, raw in metrics.items():
        if isinstance(raw, bool) or not isinstance(raw, (int, float)):
            continue
        text = str(name)
        for candidate in wanted:
            if text == candidate:
                tagged.append((candidate, "top", float(raw)))
                break
            if text.endswith("/" + candidate):
                tagged.append((candidate, "path", float(raw)))
                break
            if text == candidate + "_mean":
                tagged.append((candidate, "mean", float(raw)))
                break
    return tagged


def select_layer(tagged: Sequence[tuple[str, str, float]]) -> LayerSelection:
    """Short-circuit ``path > mean > top`` (DESIGN §5.3, I-3).

    An empty result is a valid selection (``layer=""``) so the caller can
    decide which failure code applies; this function never raises.
    """
    for layer in ("path", "mean", "top"):
        rows = [(key, value) for key, row_layer, value in tagged if row_layer == layer]
        if rows:
            return LayerSelection(layer, rows[0][0], tuple(value for _, value in rows))
    return LayerSelection("", "", ())


def resolve_contract_metric(run_dir: str | Path, config: Any) -> MetricResolution:
    """Resolve the primary metric: metric_source > plan > expectation > config.

    Every tier requires a non-empty, non-placeholder name.  EH-1/EH-3 unreadable
    files only log a warning and fall through to the next tier.
    """
    root = Path(run_dir)
    placeholder_seen = False

    def _accept(name: Any, source: str) -> MetricResolution | None:
        nonlocal placeholder_seen
        text = str(name or "").strip()
        if not text:
            return None
        if is_placeholder_metric(text):
            placeholder_seen = True
            return None
        return MetricResolution(text, source, placeholder_seen, candidate_keys(text))

    source_path = root / "stage-10" / METRIC_SOURCE_NAME
    if source_path.is_file():
        try:
            data = json.loads(source_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            logger.warning("Stage 12: ignoring unreadable %s (%s)", source_path, exc)
            data = None
        if isinstance(data, dict):
            hit = _accept(data.get("metric"), "metric_source")
            if hit is not None:
                return hit

    plan_path = root / "stage-09" / "exp_plan.yaml"
    if plan_path.is_file():
        try:
            plan_text = plan_path.read_text(encoding="utf-8")
        except OSError as exc:
            logger.warning("Stage 12: ignoring unreadable %s (%s)", plan_path, exc)
            plan_text = ""
        hit = _accept(plan_metric(plan_text), "exp_plan")
        if hit is not None:
            return hit

    hit = _accept(load_metric_expectation(root).get("metric"), "expectation")
    if hit is not None:
        return hit

    experiment = getattr(config, "experiment", None)
    hit = _accept(getattr(experiment, "metric_key", ""), "config")
    if hit is not None:
        return hit

    return MetricResolution("", "missing", placeholder_seen, ())


def _normalize_direction(value: Any) -> str:
    if isinstance(value, bool):
        return "maximize" if value else "minimize"
    return _DIRECTION_ALIASES.get(str(value or "").strip().lower(), "")


def _blueprint_direction(run_dir: Path) -> str:
    """``higher_is_better``/``direction`` claimed by the Stage 10 blueprint.

    DESIGN §5.4 gates this tier on ``metric_source.json`` existing: without it
    Stage 10 never consumed a blueprint, so its direction must not outrank the
    plan's.
    """
    stage_dir = run_dir / "stage-10"
    if not (stage_dir / METRIC_SOURCE_NAME).is_file():
        return ""
    for name in ("blueprint.yaml", "architecture_spec.json"):
        path = stage_dir / name
        if not path.is_file():
            continue
        try:
            if path.suffix == ".json":
                data = json.loads(path.read_text(encoding="utf-8"))
            else:
                data = yaml.safe_load(path.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001 - unreadable blueprint makes no claim
            continue
        if isinstance(data, dict):
            for key in ("higher_is_better", "direction", "metric_direction"):
                direction = _normalize_direction(data.get(key))
                if direction:
                    return direction
    return ""


def _plan_direction(run_dir: Path) -> str:
    """``direction`` claimed by ``stage-09/exp_plan.yaml``."""
    path = run_dir / "stage-09" / "exp_plan.yaml"
    if not path.is_file():
        return ""
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001 - unreadable plan makes no claim
        return ""
    if not isinstance(data, dict):
        return ""
    definition = data.get("metric_definition")
    if isinstance(definition, Mapping):
        for key in ("direction", "higher_is_better", "metric_direction"):
            direction = _normalize_direction(definition.get(key))
            if direction:
                return direction
    for key in ("higher_is_better", "direction", "metric_direction"):
        direction = _normalize_direction(data.get(key))
        if direction:
            return direction
    raw = data.get("metrics")
    items = list(raw) if isinstance(raw, list) else [raw] if raw else []
    for item in items:
        if isinstance(item, dict):
            for key in ("higher_is_better", "direction", "metric_direction"):
                direction = _normalize_direction(item.get(key))
                if direction:
                    return direction
    return ""


def resolve_contract_direction(
    run_dir: str | Path, config: Any,
) -> tuple[str, str]:
    """Resolve ``(direction, source)``: blueprint > plan > expectation > config.

    The config tier is a fallback, so its source is ``config_fallback``
    (IMPLEMENTATION §11 F-2).  Falling back is recorded in ``logger`` and in
    ``stage-12/metric_declaration.json`` (DESIGN §5.4, D-348-6).
    """
    root = Path(run_dir)
    candidates = (
        ("blueprint", _blueprint_direction(root)),
        ("exp_plan", _plan_direction(root)),
        ("expectation", _normalize_direction(load_metric_expectation(root).get("direction"))),
    )
    for source, direction in candidates:
        if direction:
            return direction, source

    experiment = getattr(config, "experiment", None)
    fallback = _normalize_direction(
        getattr(experiment, "metric_direction", ""),
    ) or "minimize"
    logger.warning(
        "Stage 12: metric direction falls back to %r (config); no blueprint, "
        "plan or expectation declared one",
        fallback,
    )
    target = root / "stage-12" / DECLARATION_NAME
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(
            json.dumps(
                {
                    "direction_declaration_missing": "warn",
                    "direction": fallback,
                    "source": "config_fallback",
                    "stage": "12",
                },
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
    except OSError as exc:
        logger.warning("Stage 12: could not write %s (%s)", target, exc)
    return fallback, "config_fallback"

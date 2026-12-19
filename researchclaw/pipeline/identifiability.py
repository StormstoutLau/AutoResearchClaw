"""B-42 U-3: Stage 10 可识别性忠实度门。

Stage 09 已经对「计划里根本没声明对照 / 基线 / 真值」做 fail-fast（U-1）。本模块
是 Stage 10 的另一半：蓝图声明这些设计要素如何落到代码上，交付物则被逐一核对。

十条稳定码与 `tools/identifiability_corpus`（findings §9.3）一一对应，20 例语料
是离线参数化对账的第一消费者。

两个阈值来自实测标定而非猜测（B-42 DESIGN §11）：

* ``TOLERANCE_RATIO_THRESHOLD = 0.2`` —— `tolerance / min_observable_effect`
  低于 0.2 判错配。可行区间 `(0.125, 0.3333]` 由语料标定点夹出，反向读法
  （比值过大判错配）已被机械反射证。
* 超参提取作用域 —— 扫全部 `*.py` 的模块级赋值 / 类属性 / 字典字面量，且只取
  字面量。夹具实测 recall 1.0 / fp 0，而「只读 main.py」只有 recall 0.333。

fail-closed 的边界（P-348 教训）：**声明缺失**只记 warn，绝不硬失败——生成侧
尚不可靠产出该块，按缺失判红会让每条 run strand。只有**声明存在且被违反**才
失败，出口类为 ``unidentifiable``。
"""
from __future__ import annotations

import ast
import json
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping

import yaml

from researchclaw.utils.paths import safe_join

REPORT_NAME = "identifiability_report.json"

# P-397 (S-1/S-2): condition-key normalization and explicit plan_ref mapping.
# Both are independent rollback switches; False restores pre-P-397 exact matching.
IDENTIFIABILITY_CONDITION_KEY_NORMALIZATION_ENABLED = True
IDENTIFIABILITY_PLAN_REF_MAPPING_ENABLED = True
_NON_WORD_RUN = re.compile(r"[\W_]+", re.UNICODE)

CONTROL_MISSING = "identifiability_control_missing"
CONTROL_NOT_IN_PLAN = "identifiability_control_not_in_plan"
BASELINE_NOT_IN_PLAN = "identifiability_baseline_not_in_plan"
GROUND_TRUTH_UNDEFINED = "identifiability_ground_truth_undefined"
TOLERANCE_SCALE_MISMATCH = "identifiability_tolerance_scale_mismatch"
THRESHOLD_UNCALIBRATED = "identifiability_threshold_uncalibrated"
SPLIT_OVERLAP = "identifiability_split_overlap"
HYPERPARAM_DRIFT = "identifiability_hyperparam_drift"
CLAIM_UNIMPLEMENTED = "identifiability_claim_unimplemented"
METRIC_UNDEFINED = "identifiability_metric_undefined"

CODES = frozenset({
    CONTROL_MISSING,
    CONTROL_NOT_IN_PLAN,
    BASELINE_NOT_IN_PLAN,
    GROUND_TRUTH_UNDEFINED,
    TOLERANCE_SCALE_MISMATCH,
    THRESHOLD_UNCALIBRATED,
    SPLIT_OVERLAP,
    HYPERPARAM_DRIFT,
    CLAIM_UNIMPLEMENTED,
    METRIC_UNDEFINED,
})

# P-380（P-378 E-1/E-3）：评测场景声明契约码族。刻意与 B-42 十码 `CODES`
# 分离——20 例语料的 vocabulary 对账（test_p367 / corpus_check）保持原样，
# 新码由本 feature 的单测单独覆盖（DESIGN §3.1 / IMPLEMENTATION §3.1）。
SCENARIO_UNDECLARED = "evaluation_scenario_undeclared"
SCENARIO_FAMILY_INVALID = "evaluation_scenario_family_invalid"
SCENARIO_THRESHOLD_SOURCE_MISSING = "evaluation_threshold_source_missing"
SCENARIO_CALIBRATION_CONTAINS_CHANGEPOINT = "evaluation_calibration_contains_changepoint"
SCENARIO_SPLIT_OVERLAP = "evaluation_split_overlap"
SCENARIO_EVENT_EXTRACTION_MISMATCH = "evaluation_event_extraction_mismatch"
SCENARIO_AGGREGATE_HAS_ALARM = "evaluation_aggregate_has_alarm"
# P-381（审查 R-1）：声明了 calibration_split 但区间非数值/反向/缺端点时显形，
# 不再静默跳过 E-3 的两项检查（旧行为与 B-42 _split_issues 一致但不可审计）。
SCENARIO_SPLIT_MALFORMED = "evaluation_split_malformed"

EVALUATION_SCENARIO_CODES = frozenset({
    SCENARIO_UNDECLARED,
    SCENARIO_FAMILY_INVALID,
    SCENARIO_THRESHOLD_SOURCE_MISSING,
    SCENARIO_CALIBRATION_CONTAINS_CHANGEPOINT,
    SCENARIO_SPLIT_OVERLAP,
    SCENARIO_SPLIT_MALFORMED,
    SCENARIO_EVENT_EXTRACTION_MISMATCH,
    SCENARIO_AGGREGATE_HAS_ALARM,
})

EVALUATION_FAMILIES = frozenset({"A", "B", "C", "D", "E", "F"})
EVALUATION_CALIBRATION_CONDITIONS = frozenset({
    "pure_prechange", "contaminated", "none",
    "validation_labeled", "literature_constant",
})
EVALUATION_THRESHOLD_METHODS = frozenset({
    "calibration_quantile", "calibration_max_margin", "arl",
    "validation_target_fpr", "statistical_test", "literature",
})
EVALUATION_THRESHOLD_SCOPES = frozenset({
    "per_condition", "shared_across_conditions",
})
EVALUATION_SCORE_KINDS = frozenset({
    "event_score", "window_score", "cumulative",
    "smoothed", "probability", "aggregate",
})
EVALUATION_EVENT_MODES = frozenset({
    "peak_prominence", "first_crossing", "alarm_reset",
    "window_boundary", "none",
})

# 与 DESIGN §3.1/§3.2 的场景族约束：只约束明确矛盾，避免误伤新声明。
_FAMILY_CONDITION_COMPAT = {
    "A": frozenset({"pure_prechange"}),
    "B": frozenset({"contaminated", "none"}),
    "D": frozenset({"validation_labeled"}),
    "F": frozenset({"literature_constant"}),
}
_FAMILY_THRESHOLD_METHODS = {
    "A": frozenset({"calibration_quantile", "calibration_max_margin"}),
    "B": frozenset({"calibration_quantile", "calibration_max_margin", "statistical_test"}),
    "C": frozenset({"arl"}),
    "D": frozenset({"validation_target_fpr"}),
    "E": frozenset({"statistical_test", "literature"}),
    "F": frozenset({"literature"}),
}
_ALARM_THRESHOLD_METHODS = frozenset({
    "calibration_quantile", "calibration_max_margin",
    "arl", "validation_target_fpr",
})

# D-1（DESIGN §11.1）：判红条件 ratio < 0.2，可行区间 (0.125, 0.3333]。
TOLERANCE_RATIO_THRESHOLD = 0.2
THRESHOLD_CALIBRATION_SOURCES = frozenset({
    "calibrated", "literature", "constant_justified",
})

_MISSING = object()


@dataclass(frozen=True)
class IdentifiabilityIssue:
    """一条可识别性缺口，``code`` 稳定可统计。"""

    code: str
    detail: str
    subject: str = ""

    def as_dict(self) -> dict[str, str]:
        return {"code": self.code, "subject": self.subject, "detail": self.detail}

    def as_text(self) -> str:
        prefix = f"{self.subject}: " if self.subject else ""
        return f"[{self.code}] {prefix}{self.detail}"

    @property
    def key(self) -> tuple[str, str, str]:
        return (self.code, self.subject, self.detail)


@dataclass(frozen=True)
class EvaluationScenario:
    """``identifiability.evaluation_scenario`` 的规范化声明（E-1 / P-380）。

    字段按 DESIGN §3.1 的 L 级声明面保留；D 级结论（split 实际区间 /
    contains_declared_changepoint / n_true）不在此对象中由模型填写。
    """

    family: str = ""
    score_semantics: Mapping[str, Any] = field(default_factory=dict)
    calibration_condition: str = ""
    threshold_policy: Mapping[str, Any] = field(default_factory=dict)
    event_extraction: Mapping[str, Any] = field(default_factory=dict)
    calibration_split: Mapping[str, Any] = field(default_factory=dict)
    detection_target: str = ""
    raw: Mapping[str, Any] = field(default_factory=dict)


EvaluationIssue = IdentifiabilityIssue


def _scenario_from_raw(
    raw: Mapping[str, Any], *, detection_target: str = "",
) -> EvaluationScenario:
    raw_map = _as_mapping(raw)
    return EvaluationScenario(
        family=str(raw_map.get("family") or "").strip(),
        score_semantics=_as_mapping(raw_map.get("score_semantics")),
        calibration_condition=str(raw_map.get("calibration_condition") or "").strip(),
        threshold_policy=_as_mapping(raw_map.get("threshold_policy")),
        event_extraction=_as_mapping(raw_map.get("event_extraction")),
        calibration_split=_as_mapping(raw_map.get("calibration_split")),
        detection_target=str(detection_target or "").strip(),
        raw=dict(raw_map),
    )


def parse_evaluation_scenario(
    design: Mapping[str, Any] | None,
) -> EvaluationScenario | None:
    """从 ``identifiability.evaluation_scenario`` 读取声明；缺失返回 None。"""
    design_map = _as_mapping(design)
    raw = design_map.get("evaluation_scenario")
    if not isinstance(raw, Mapping) and isinstance(
        design_map.get("identifiability"), Mapping,
    ):
        design_map = _as_mapping(design_map.get("identifiability"))
        raw = design_map.get("evaluation_scenario")
    if not isinstance(raw, Mapping) or not raw:
        return None
    metric = _as_mapping(design_map.get("metric_definition"))
    return _scenario_from_raw(
        raw, detection_target=str(metric.get("detection_target") or "").strip(),
    )


def _coerce_scenario(scenario: Any) -> EvaluationScenario | None:
    if scenario is None:
        return None
    if isinstance(scenario, EvaluationScenario):
        return scenario
    if isinstance(scenario, Mapping):
        if not scenario:
            return None
        return _scenario_from_raw(scenario)
    return None


def evaluation_scenario_warning(
    design: Mapping[str, Any] | None,
) -> IdentifiabilityIssue | None:
    """声明缺失时返回 ``evaluation_scenario_undeclared``（warn，不 fail）。"""
    if parse_evaluation_scenario(design) is not None:
        return None
    return IdentifiabilityIssue(
        SCENARIO_UNDECLARED,
        "identifiability.evaluation_scenario is missing",
        "evaluation_scenario",
    )


# --------------------------------------------------------------- 字面量提取
def _literal(node: ast.AST):
    """字面量取值；非字面量（计算值 / 名称引用）返回哨兵。"""
    try:
        return ast.literal_eval(node)
    except (ValueError, SyntaxError, TypeError):
        return _MISSING


def _emit_declaration(
    name: str, value_node: ast.AST, filename: str, out: list[tuple[str, Any, str]],
) -> None:
    """登记一处声明；字典字面量按键展开，``None`` 与计算值不计。"""
    literal = _literal(value_node)
    if literal is not _MISSING:
        if isinstance(literal, dict):
            for key, value in literal.items():
                if isinstance(key, str) and value is not None:
                    out.append((key, value, filename))
        elif literal is not None:
            out.append((str(name), literal, filename))
        return
    # 字典里混了非字面量值时逐项尝试，只收字面量且非 None 的项
    if isinstance(value_node, ast.Dict):
        for key_node, item_node in zip(value_node.keys, value_node.values):
            if key_node is None:
                continue
            key = _literal(key_node)
            if not isinstance(key, str):
                continue
            value = _literal(item_node)
            if value is _MISSING or value is None:
                continue
            out.append((key, value, filename))


def literal_declarations(
    sources: Mapping[str, str],
) -> list[tuple[str, Any, str]]:
    """``{filename: code}`` ⇒ ``[(name, value, filename)]``。

    只认模块作用域与类体的 ``Assign`` / ``AnnAssign``，右值必须字面量且非
    ``None``；函数体、循环目标、``self.x = ...`` 一律不计——它们不是配置声明
    （D-2 的误报陷阱：由数据推出的值、函数默认参数、循环变量）。
    """
    found: list[tuple[str, Any, str]] = []
    for filename in sorted(sources):
        text = str(sources.get(filename) or "")
        if not text.strip():
            continue
        try:
            tree = ast.parse(text, filename=str(filename))
        except SyntaxError:
            continue
        for node in tree.body:
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name):
                        _emit_declaration(target.id, node.value, str(filename), found)
            elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
                if node.value is not None:
                    _emit_declaration(node.target.id, node.value, str(filename), found)
            elif isinstance(node, ast.ClassDef):
                for sub in node.body:
                    if isinstance(sub, ast.Assign):
                        for target in sub.targets:
                            if isinstance(target, ast.Name):
                                _emit_declaration(target.id, sub.value, str(filename), found)
                    elif isinstance(sub, ast.AnnAssign) and isinstance(sub.target, ast.Name):
                        if sub.value is not None:
                            _emit_declaration(sub.target.id, sub.value, str(filename), found)
    return found


def hyperparameter_values(sources: Mapping[str, str]) -> dict[str, list[tuple[Any, str]]]:
    """``{name: [(value, filename)]}``——供超参比对读代码侧声明。"""
    grouped: dict[str, list[tuple[Any, str]]] = {}
    for name, value, filename in literal_declarations(sources):
        grouped.setdefault(str(name).strip().lower(), []).append((value, filename))
    return grouped


# ------------------------------------------------------------------- 判据
def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _non_empty(value: Any) -> bool:
    if value is None:
        return False
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, (list, tuple, dict)):
        return bool(value)
    return True


def _as_mapping(value: Any) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


def _control_refs(controls: Mapping[str, Any]) -> list[tuple[str, str]]:
    """``controls`` ⇒ ``[(slot, condition_ref)]``（只取带 ref 的槽位）。"""
    refs: list[tuple[str, str]] = []
    for slot in ("positive", "negative"):
        entry = _as_mapping(controls.get(slot))
        ref = str(entry.get("condition_ref") or "").strip()
        if ref:
            refs.append((slot, ref))
    return refs


def _refs(value: Any) -> list[str]:
    """把 baselines / proposed_methods / ablations 归一成名字列表。"""
    refs: list[str] = []
    if isinstance(value, str):
        return [value.strip()] if value.strip() else []
    if isinstance(value, Mapping):
        value = list(value.keys())
    if not isinstance(value, (list, tuple)):
        return refs
    for item in value:
        if isinstance(item, str):
            ref = item.strip()
        elif isinstance(item, Mapping):
            ref = str(item.get("condition_ref") or item.get("name") or "").strip()
        else:
            ref = ""
        if ref:
            refs.append(ref)
    return refs


def canonical_condition_key(value: Any) -> str:
    """P-397 (S-1): deterministic condition-key normalization.

    NFKC -> strip -> tau/Τ -> "tau" -> casefold -> non-word runs to "_" ->
    collapse/strip "_".  No stop-word removal, fuzzy matching or transliteration
    beyond Greek tau.
    """
    text = unicodedata.normalize("NFKC", str(value or "")).strip()
    if not text:
        return ""
    text = text.replace("τ", "tau").replace("Τ", "tau")
    text = text.casefold()
    text = _NON_WORD_RUN.sub("_", text)
    return text.strip("_")


def blueprint_condition_aliases(
    blueprint: Mapping[str, Any] | None,
) -> dict[str, str]:
    """P-397 (S-2): extract {condition name/id: plan_ref} from blueprint.

    ``plan_ref`` is the exact plan condition name copied by the blueprint
    generator.  Malformed entries are ignored; the first mapping for a
    duplicate condition name wins.
    """
    if not isinstance(blueprint, Mapping):
        return {}
    entries = blueprint.get("conditions")
    if isinstance(entries, Mapping):
        entries = list(entries.values())
    if not isinstance(entries, (list, tuple)):
        return {}
    aliases: dict[str, str] = {}
    for entry in entries:
        if not isinstance(entry, Mapping):
            continue
        name = str(entry.get("name") or entry.get("id") or "").strip()
        plan_ref = str(entry.get("plan_ref") or "").strip()
        if not name or not plan_ref or name in aliases:
            continue
        aliases[name] = plan_ref
    return aliases


def _condition_ref_resolver(
    plan_conditions: Iterable[str],
    condition_aliases: Mapping[str, str] | None = None,
) -> Any:
    """Resolve a condition reference against plan names under P-397 switches."""
    raw = {str(item).strip() for item in plan_conditions if str(item).strip()}
    normalized: set[str] = set()
    if IDENTIFIABILITY_CONDITION_KEY_NORMALIZATION_ENABLED:
        normalized = {
            key for key in (canonical_condition_key(item) for item in raw) if key
        }
    alias_lookup: dict[str, str] = {}
    if (
        IDENTIFIABILITY_PLAN_REF_MAPPING_ENABLED
        and isinstance(condition_aliases, Mapping)
    ):
        for key, value in condition_aliases.items():
            key_text = str(key or "").strip()
            value_text = str(value or "").strip()
            if not key_text or not value_text:
                continue
            alias_lookup.setdefault(key_text, value_text)
            if IDENTIFIABILITY_CONDITION_KEY_NORMALIZATION_ENABLED:
                key_norm = canonical_condition_key(key_text)
                if key_norm:
                    alias_lookup.setdefault(key_norm, value_text)

    def resolve(ref: Any) -> bool:
        text = str(ref or "").strip()
        if not text:
            return False
        if text in raw:
            return True
        ref_key = (
            canonical_condition_key(text)
            if IDENTIFIABILITY_CONDITION_KEY_NORMALIZATION_ENABLED
            else ""
        )
        if ref_key and ref_key in normalized:
            return True
        if alias_lookup:
            target = alias_lookup.get(text)
            if target is None and ref_key:
                target = alias_lookup.get(ref_key)
            if target is not None:
                if target in raw:
                    return True
                if IDENTIFIABILITY_CONDITION_KEY_NORMALIZATION_ENABLED:
                    target_key = canonical_condition_key(target)
                    if target_key and target_key in normalized:
                        return True
        return False

    return resolve


def plan_conditions(exp_plan: str) -> list[str]:
    """D-7：条件集 = ``baselines ∪ proposed_methods ∪ ablations`` 的名称并集。

    读不到或解析失败时返回空列表——调用方据此跳过「引用不在条件集」判据，
    避免把「读不到计划」误报成「计划没声明」。
    """
    if not str(exp_plan or "").strip():
        return []
    try:
        data = yaml.safe_load(exp_plan)
    except yaml.YAMLError:
        return []
    if not isinstance(data, Mapping):
        return []
    names: list[str] = []
    for key in ("baselines", "proposed_methods", "ablations"):
        names.extend(_refs(data.get(key)))
    return names


def _ranges_overlap(first: Any, second: Any) -> bool:
    """两段闭区间是否相交；形状非法时返回 False（由调用方另行判定）。"""
    if not (isinstance(first, (list, tuple)) and isinstance(second, (list, tuple))):
        return False
    if len(first) < 2 or len(second) < 2:
        return False
    try:
        low, high = float(first[0]), float(first[1])
        other_low, other_high = float(second[0]), float(second[1])
    except (TypeError, ValueError):
        return False
    return max(low, other_low) <= min(high, other_high)


def _as_closed_range(value: Any) -> tuple[int, int] | None:
    """合法闭区间 ``[start, end]`` ⇒ ``(start, end)``；否则 None。"""
    if not isinstance(value, (list, tuple)) or len(value) < 2:
        return None
    start, end = value[0], value[1]
    if isinstance(start, bool) or isinstance(end, bool):
        return None
    try:
        low, high = int(start), int(end)
    except (TypeError, ValueError):
        return None
    if low > high:
        return None
    return low, high


def _int_changepoints(changepoints: Iterable[Any] | None) -> list[int]:
    out: list[int] = []
    for cp in changepoints or ():
        if isinstance(cp, bool):
            continue
        try:
            out.append(int(cp))
        except (TypeError, ValueError):
            continue
    return sorted(set(out))


def derive_calibration_purity(
    cal_range: Any,
    changepoints: Iterable[Any] | None = None,
    evaluation_range: Any = None,
) -> dict[str, Any]:
    """D 级标定纯度计算（闭区间语义，与 ``_ranges_overlap`` 一致）。

    * ``first_cp``：已声明变点的最小值（无真值 ⇒ None）；
    * ``contains_declared_changepoint``：校准闭区间上界 ``>= first_cp``
      （即包含变点自身或其后的数据；A 族要求严格 ``<``）；
    * ``disjoint``：cal 与 evaluation 闭区间不相交；未提供 evaluation_range
      或区间形状非法时返回 None（不可判，不冒充 True）。
    """
    cal = _as_closed_range(cal_range)
    evaluation = _as_closed_range(evaluation_range)
    cps = _int_changepoints(changepoints)
    first_cp = cps[0] if cps else None
    contains = False
    if cal is not None and first_cp is not None:
        contains = cal[1] >= first_cp
    disjoint: bool | None = None
    if cal is not None and evaluation is not None:
        disjoint = not _ranges_overlap(list(cal), list(evaluation))
    return {
        "disjoint": disjoint,
        "contains_declared_changepoint": contains,
        "first_cp": first_cp,
    }


def evaluation_scenario_issues(
    scenario: EvaluationScenario | Mapping[str, Any] | None,
    *,
    implementation: Mapping[str, Any] | None = None,
    changepoints: Iterable[Any] = (),
    evaluation_range: Any = None,
) -> list[IdentifiabilityIssue]:
    """E-1 码族判据（纯函数）。缺失声明返回空，由上层记 warn。"""
    sc = _coerce_scenario(scenario)
    if sc is None:
        return []
    impl = _as_mapping(implementation)
    issues: list[IdentifiabilityIssue] = []

    family = sc.family
    condition = sc.calibration_condition
    family_valid = family in EVALUATION_FAMILIES
    if not family_valid:
        issues.append(IdentifiabilityIssue(
            SCENARIO_FAMILY_INVALID,
            f"family {family!r} is not one of {sorted(EVALUATION_FAMILIES)}",
            "evaluation_scenario.family",
        ))
    if condition not in EVALUATION_CALIBRATION_CONDITIONS:
        issues.append(IdentifiabilityIssue(
            SCENARIO_FAMILY_INVALID,
            f"calibration_condition {condition!r} is invalid; expected one of "
            f"{sorted(EVALUATION_CALIBRATION_CONDITIONS)}",
            "evaluation_scenario.calibration_condition",
        ))
    elif family_valid and family in _FAMILY_CONDITION_COMPAT and (
        condition not in _FAMILY_CONDITION_COMPAT[family]
    ):
        issues.append(IdentifiabilityIssue(
            SCENARIO_FAMILY_INVALID,
            f"family {family} contradicts calibration_condition "
            f"{condition!r}; expected one of "
            f"{sorted(_FAMILY_CONDITION_COMPAT[family])}",
            "evaluation_scenario.calibration_condition",
        ))

    policy = _as_mapping(sc.threshold_policy)
    method = str(policy.get("method") or "").strip() if policy else ""
    scope = str(policy.get("scope") or "").strip() if policy else ""
    if policy:
        if method and method not in EVALUATION_THRESHOLD_METHODS:
            issues.append(IdentifiabilityIssue(
                SCENARIO_FAMILY_INVALID,
                f"unknown threshold_policy.method {method!r}",
                "evaluation_scenario.threshold_policy.method",
            ))
        elif (
            family_valid
            and method
            and method not in _FAMILY_THRESHOLD_METHODS.get(family, frozenset())
        ):
            issues.append(IdentifiabilityIssue(
                SCENARIO_FAMILY_INVALID,
                f"family {family} contradicts threshold_policy.method "
                f"{method!r}",
                "evaluation_scenario.threshold_policy.method",
            ))
        if scope and scope not in EVALUATION_THRESHOLD_SCOPES:
            issues.append(IdentifiabilityIssue(
                SCENARIO_FAMILY_INVALID,
                f"unknown threshold_policy.scope {scope!r}",
                "evaluation_scenario.threshold_policy.scope",
            ))

    source = str(policy.get("calibration_source") or "").strip() if policy else ""
    if family == "E":
        needs_source = bool(policy) and (method == "literature" or bool(source))
    else:
        needs_source = family in {"A", "C", "D", "F"} or (
            family == "B" and bool(policy)
        )
    if needs_source:
        if source not in THRESHOLD_CALIBRATION_SOURCES:
            issues.append(IdentifiabilityIssue(
                SCENARIO_THRESHOLD_SOURCE_MISSING,
                f"threshold_policy has calibration_source {source!r}; expected "
                f"one of {sorted(THRESHOLD_CALIBRATION_SOURCES)}",
                "evaluation_scenario.threshold_policy",
            ))
        elif source in {"literature", "constant_justified"} and not str(
            policy.get("justification_ref") or ""
        ).strip():
            issues.append(IdentifiabilityIssue(
                SCENARIO_THRESHOLD_SOURCE_MISSING,
                f"threshold_policy source {source!r} requires justification_ref",
                "evaluation_scenario.threshold_policy",
            ))

    split = _as_mapping(sc.calibration_split)
    if not split:
        split = _as_mapping(impl.get("calibration_split"))
    malformed_keys = [
        key for key in ("calibration", "evaluation")
        if split and key in split and split.get(key) is not None
        and _as_closed_range(split.get(key)) is None
    ]
    if malformed_keys:
        issues.append(IdentifiabilityIssue(
            SCENARIO_SPLIT_MALFORMED,
            f"calibration_split has malformed closed range(s) for "
            f"{', '.join(malformed_keys)}; expected [start, end] with "
            f"start <= end",
            "calibration_split",
        ))
    cal_range = _as_closed_range(split.get("calibration")) if split else None
    declared_eval = _as_closed_range(split.get("evaluation")) if split else None
    effective_eval = (
        _as_closed_range(evaluation_range)
        if evaluation_range is not None
        else declared_eval
    )
    overlaps = False
    if cal_range is not None:
        for other in (declared_eval, effective_eval):
            if other is not None and _ranges_overlap(
                list(cal_range), list(other),
            ):
                overlaps = True
                break
    if overlaps or (split and split.get("disjoint") is False):
        issues.append(IdentifiabilityIssue(
            SCENARIO_SPLIT_OVERLAP,
            f"calibration {list(cal_range) if cal_range else split.get('calibration')!r} "
            f"intersects evaluation {list(effective_eval) if effective_eval else declared_eval!r}",
            "calibration_split",
        ))
    if (family == "A" or condition == "pure_prechange") and cal_range is not None:
        purity = derive_calibration_purity(
            cal_range, changepoints, effective_eval,
        )
        if purity["contains_declared_changepoint"]:
            issues.append(IdentifiabilityIssue(
                SCENARIO_CALIBRATION_CONTAINS_CHANGEPOINT,
                f"calibration {list(cal_range)} includes declared changepoint "
                f"{purity['first_cp']} (or later data)",
                "calibration_split.calibration",
            ))

    event = _as_mapping(sc.event_extraction)
    mode = str(event.get("mode") or "").strip() if event else ""
    semantics = _as_mapping(sc.score_semantics)
    kind = str(semantics.get("kind") or "").strip()
    monotone = semantics.get("monotone") is True
    if mode and mode not in EVALUATION_EVENT_MODES:
        issues.append(IdentifiabilityIssue(
            SCENARIO_EVENT_EXTRACTION_MISMATCH,
            f"unknown event_extraction.mode {mode!r}",
            "evaluation_scenario.event_extraction.mode",
        ))
    elif mode == "peak_prominence" and (kind == "cumulative" or monotone):
        issues.append(IdentifiabilityIssue(
            SCENARIO_EVENT_EXTRACTION_MISMATCH,
            "peak_prominence is invalid for cumulative/monotone scores; use "
            "first_crossing or alarm_reset",
            "evaluation_scenario.event_extraction.mode",
        ))
    elif mode == "peak_prominence" and sc.detection_target == "onset":
        issues.append(IdentifiabilityIssue(
            SCENARIO_EVENT_EXTRACTION_MISMATCH,
            "detection_target onset expects first_crossing/window_boundary, "
            "not peak_prominence",
            "evaluation_scenario.event_extraction.mode",
        ))

    if family == "E":
        bad_mode = bool(mode) and mode != "none"
        bad_method = method in _ALARM_THRESHOLD_METHODS
        bad_kind = kind in {"event_score", "window_score"}
        if bad_mode or bad_method or bad_kind:
            issues.append(IdentifiabilityIssue(
                SCENARIO_AGGREGATE_HAS_ALARM,
                "family E (aggregate metrics) must not configure alarm/event "
                f"mechanics (mode={mode!r}, method={method!r}, kind={kind!r})",
                "evaluation_scenario",
            ))

    seen: set[tuple[str, str, str]] = set()
    unique: list[IdentifiabilityIssue] = []
    for issue in issues:
        if issue.key in seen:
            continue
        seen.add(issue.key)
        unique.append(issue)
    return unique


def evaluate_evaluation_scenario(
    design: Mapping[str, Any] | None,
    *,
    implementation: Mapping[str, Any] | None = None,
    changepoints: Iterable[Any] = (),
    evaluation_range: tuple[int, int] | None = None,
) -> dict[str, Any]:
    """E-1/E-3 独立评估入口（三态 ``undeclared/pass/fail``；缺失只 warn）。"""
    scenario = parse_evaluation_scenario(design)
    if scenario is None:
        warning = evaluation_scenario_warning(design)
        return {
            "status": "undeclared",
            "issues": [],
            "codes": [],
            "warnings": [warning] if warning is not None else [],
            "warning_codes": [SCENARIO_UNDECLARED],
        }
    impl = (
        implementation
        if implementation is not None
        else _as_mapping(_as_mapping(design).get("implementation"))
    )
    issues = evaluation_scenario_issues(
        scenario,
        implementation=impl,
        changepoints=changepoints,
        evaluation_range=evaluation_range,
    )
    return {
        "status": "fail" if issues else "pass",
        "issues": issues,
        "codes": sorted({issue.code for issue in issues}),
        "warnings": [],
        "warning_codes": [],
    }


def _threshold_issues(implementation: Mapping[str, Any]) -> list[IdentifiabilityIssue]:
    issues: list[IdentifiabilityIssue] = []
    thresholds = implementation.get("thresholds")
    if not isinstance(thresholds, (list, tuple)):
        return issues
    for entry in thresholds:
        if not isinstance(entry, Mapping):
            continue
        name = str(entry.get("name") or "").strip() or "<unnamed>"
        source = str(entry.get("calibration_source") or "").strip()
        if source not in THRESHOLD_CALIBRATION_SOURCES:
            issues.append(IdentifiabilityIssue(
                THRESHOLD_UNCALIBRATED,
                f"threshold {name!r} has calibration_source {source!r}; "
                f"expected one of {sorted(THRESHOLD_CALIBRATION_SOURCES)}",
                name,
            ))
            continue
        if source == "constant_justified" and not str(
            entry.get("justification_ref") or ""
        ).strip():
            issues.append(IdentifiabilityIssue(
                THRESHOLD_UNCALIBRATED,
                f"threshold {name!r} is a constant without justification_ref",
                name,
            ))
    return issues


def _split_issues(implementation: Mapping[str, Any]) -> list[IdentifiabilityIssue]:
    split = _as_mapping(implementation.get("calibration_split"))
    if not split:
        return []
    calibration = split.get("calibration")
    evaluation = split.get("evaluation")
    if _ranges_overlap(calibration, evaluation):
        return [IdentifiabilityIssue(
            SPLIT_OVERLAP,
            f"calibration {list(calibration)} intersects evaluation {list(evaluation)}",
            "calibration_split",
        )]
    if split.get("disjoint") is not True:
        return [IdentifiabilityIssue(
            SPLIT_OVERLAP,
            "calibration_split does not declare disjoint: true",
            "calibration_split",
        )]
    return []


def _hyperparam_issues(
    implementation: Mapping[str, Any],
    code_values: Mapping[str, list[tuple[Any, str]]] | None,
    design_hyperparams: Mapping[str, Any],
) -> list[IdentifiabilityIssue]:
    issues: list[IdentifiabilityIssue] = []
    declared = implementation.get("hyperparams")
    if isinstance(declared, (list, tuple)):
        for entry in declared:
            if not isinstance(entry, Mapping):
                continue
            name = str(entry.get("name") or "").strip() or "<unnamed>"
            has_design = "design_value" in entry
            design_value = entry.get("design_value")
            code_value = entry.get("code_value")
            if has_design and code_value is not None and design_value != code_value:
                issues.append(IdentifiabilityIssue(
                    HYPERPARAM_DRIFT,
                    f"{name}: design declares {design_value!r} but code uses "
                    f"{code_value!r}",
                    name,
                ))
            elif not has_design and code_value is not None:
                issues.append(IdentifiabilityIssue(
                    HYPERPARAM_DRIFT,
                    f"{name}: code sets {code_value!r} but the design never declares it",
                    name,
                ))
    # 代码侧实测值 vs 设计声明（D-2：全模块字面量提取）
    if code_values:
        for raw_name, design_value in sorted(
            _as_mapping(design_hyperparams).items(), key=lambda item: str(item[0]),
        ):
            key = str(raw_name).strip().lower()
            observed = {value for value, _file in code_values.get(key, [])}
            if not observed:
                continue
            if len(observed) > 1:
                issues.append(IdentifiabilityIssue(
                    HYPERPARAM_DRIFT,
                    f"{key}: conflicting declarations in code {sorted(map(str, observed))} "
                    f"(design {design_value!r})",
                    key,
                ))
                continue
            (only,) = tuple(observed)
            if only != design_value:
                issues.append(IdentifiabilityIssue(
                    HYPERPARAM_DRIFT,
                    f"{key}: code declares {only!r} but design declares {design_value!r}",
                    key,
                ))
    return issues


def _claim_issues(
    implementation: Mapping[str, Any],
    sources: Mapping[str, str] | None,
) -> list[IdentifiabilityIssue]:
    issues: list[IdentifiabilityIssue] = []
    claims = implementation.get("claim_implementation")
    if not isinstance(claims, (list, tuple)):
        return issues
    for entry in claims:
        if not isinstance(entry, Mapping):
            continue
        claim_id = str(entry.get("claim_id") or entry.get("id") or "").strip() or "<unnamed>"
        code_ref = str(entry.get("code_ref") or "").strip()
        if entry.get("consistent") is False:
            issues.append(IdentifiabilityIssue(
                CLAIM_UNIMPLEMENTED,
                f"claim {claim_id} is declared inconsistent with its implementation",
                claim_id,
            ))
            continue
        if not code_ref:
            issues.append(IdentifiabilityIssue(
                CLAIM_UNIMPLEMENTED,
                f"claim {claim_id} has no code_ref",
                claim_id,
            ))
            continue
        if sources:
            path = code_ref.split(":", 1)[0].strip()
            if path and path not in {str(name) for name in sources}:
                issues.append(IdentifiabilityIssue(
                    CLAIM_UNIMPLEMENTED,
                    f"claim {claim_id} points at {code_ref!r}, which is not a "
                    f"delivered file",
                    claim_id,
                ))
    return issues


def identifiability_issues(
    design: Mapping[str, Any] | None,
    implementation: Mapping[str, Any] | None = None,
    plan_conditions: Iterable[str] = (),
    *,
    code_values: Mapping[str, list[tuple[Any, str]]] | None = None,
    sources: Mapping[str, str] | None = None,
    changepoints: Iterable[Any] = (),
    evaluation_range: tuple[int, int] | None = None,
    condition_aliases: Mapping[str, str] | None = None,
) -> list[IdentifiabilityIssue]:
    """对一份（设计声明, 实现声明, 计划条件集）出缺口清单。

    纯函数：不做 I/O、不做执行、不修任何东西。``plan_conditions`` 为空时跳过
    「引用不在条件集」两条判据——读不到计划不等于计划没声明（否则会误报）。
    """
    design_map = _as_mapping(design)
    implementation_map = _as_mapping(implementation)
    raw_conditions = [
        str(item).strip() for item in plan_conditions if str(item).strip()
    ]
    conditions = set(raw_conditions)
    condition_matches = _condition_ref_resolver(raw_conditions, condition_aliases)
    issues: list[IdentifiabilityIssue] = []

    metric = _as_mapping(design_map.get("metric_definition"))
    if not str(metric.get("name") or "").strip():
        issues.append(IdentifiabilityIssue(
            METRIC_UNDEFINED, "metric_definition.name is missing", "metric_definition",
        ))
    elif not str(metric.get("detection_target") or "").strip():
        issues.append(IdentifiabilityIssue(
            METRIC_UNDEFINED,
            "metric_definition.detection_target is missing (onset / peak / level "
            "must be stated)",
            "metric_definition",
        ))
    else:
        tolerance = metric.get("tolerance")
        effect = _as_mapping(design_map.get("min_observable_effect"))
        scale = effect.get("value")
        if _is_number(tolerance) and _is_number(scale) and float(scale) > 0:
            ratio = float(tolerance) / float(scale)
            if ratio < TOLERANCE_RATIO_THRESHOLD:
                issues.append(IdentifiabilityIssue(
                    TOLERANCE_SCALE_MISMATCH,
                    f"tolerance {tolerance!r} is {ratio:.3f} of the smallest "
                    f"observable effect {scale!r} (<{TOLERANCE_RATIO_THRESHOLD}); "
                    "correct detections would be counted as misses",
                    "metric_definition.tolerance",
                ))

    controls = _as_mapping(design_map.get("controls"))
    baselines = design_map.get("baselines")
    if not _non_empty(controls.get("positive")) or not _non_empty(
        controls.get("negative")
    ):
        issues.append(IdentifiabilityIssue(
            CONTROL_MISSING,
            "controls.positive and controls.negative must both be declared",
            "controls",
        ))
    if not _non_empty(baselines):
        issues.append(IdentifiabilityIssue(
            CONTROL_MISSING, "baselines is empty", "baselines",
        ))

    if conditions:
        for slot, ref in _control_refs(controls):
            if not condition_matches(ref):
                issues.append(IdentifiabilityIssue(
                    CONTROL_NOT_IN_PLAN,
                    f"controls.{slot} references {ref!r}, which is not one of the "
                    f"planned conditions",
                    f"controls.{slot}",
                ))
        for ref in _refs(baselines):
            if not condition_matches(ref):
                issues.append(IdentifiabilityIssue(
                    BASELINE_NOT_IN_PLAN,
                    f"baseline {ref!r} is not one of the planned conditions",
                    ref,
                ))

    truth = _as_mapping(design_map.get("ground_truth"))
    if not str(truth.get("definition") or "").strip():
        issues.append(IdentifiabilityIssue(
            GROUND_TRUTH_UNDEFINED,
            "ground_truth.definition is missing; the truth object cannot be judged",
            "ground_truth",
        ))

    issues.extend(_threshold_issues(implementation_map))
    issues.extend(_split_issues(implementation_map))
    issues.extend(_hyperparam_issues(
        implementation_map, code_values, _as_mapping(design_map.get("hyperparameters")),
    ))
    issues.extend(_claim_issues(implementation_map, sources))
    scenario = parse_evaluation_scenario(design_map)
    if scenario is not None:
        issues.extend(evaluation_scenario_issues(
            scenario,
            implementation=implementation_map,
            changepoints=changepoints,
            evaluation_range=evaluation_range,
        ))

    seen: set[tuple[str, str, str]] = set()
    unique: list[IdentifiabilityIssue] = []
    for issue in issues:
        if issue.key in seen:
            continue
        seen.add(issue.key)
        unique.append(issue)
    return unique


def evaluate_blueprint(
    blueprint: Mapping[str, Any] | None,
    sources: Mapping[str, str] | None = None,
    plan_conditions: Iterable[str] = (),
    *,
    changepoints: Iterable[Any] = (),
    evaluation_range: tuple[int, int] | None = None,
) -> dict[str, Any]:
    """按蓝图里 ``identifiability`` 块出结论。

    ``status`` 三态：``undeclared``（块缺失 ⇒ 只告警）/ ``pass`` / ``fail``。
    ``evaluation_scenario`` 缺失但 identifiability 块存在时，只把
    ``evaluation_scenario_undeclared`` 放入 ``warnings``，不改变 pass/fail。
    """
    blueprint_map = _as_mapping(blueprint)
    design = blueprint_map.get("identifiability")
    if not isinstance(design, Mapping) or not design:
        return {
            "status": "undeclared",
            "issues": [],
            "warnings": [],
            "codes": [],
            "detail": "blueprint has no identifiability block",
        }
    implementation = _as_mapping(design.get("implementation"))
    condition_aliases = (
        blueprint_condition_aliases(blueprint_map)
        if IDENTIFIABILITY_PLAN_REF_MAPPING_ENABLED
        else None
    )
    issues = identifiability_issues(
        design,
        implementation,
        plan_conditions,
        code_values=hyperparameter_values(sources or {}),
        sources=sources,
        changepoints=changepoints,
        evaluation_range=evaluation_range,
        condition_aliases=condition_aliases,
    )
    warnings: list[IdentifiabilityIssue] = []
    scenario_warning = evaluation_scenario_warning(design)
    if scenario_warning is not None:
        warnings.append(scenario_warning)
    return {
        "status": "fail" if issues else "pass",
        "issues": issues,
        "warnings": warnings,
        "codes": sorted({issue.code for issue in issues}),
        "detail": "; ".join(issue.as_text() for issue in issues[:6]),
    }


def write_identifiability_report(
    stage_dir: str | Path, result: Mapping[str, Any],
) -> Path:
    """落 ``stage-10/identifiability_report.json``（便于统计拦截与复盘）。"""
    base = Path(stage_dir)
    base.mkdir(parents=True, exist_ok=True)
    issues = list(result.get("issues") or [])
    counts: dict[str, int] = {}
    for issue in issues:
        counts[issue.code] = counts.get(issue.code, 0) + 1
    payload = {
        "status": str(result.get("status") or ""),
        "codes": list(result.get("codes") or []),
        "issue_count": len(issues),
        "counts": dict(sorted(counts.items())),
        "issues": [issue.as_dict() for issue in issues],
        "tolerance_ratio_threshold": TOLERANCE_RATIO_THRESHOLD,
        "at": datetime.now(timezone.utc).isoformat(),
    }
    warnings = list(result.get("warnings") or [])
    if warnings:
        payload["warnings"] = [
            item.as_dict() if hasattr(item, "as_dict") else dict(item)
            for item in warnings
        ]
        payload["warning_codes"] = sorted({
            item.code if hasattr(item, "code") else str(item.get("code") or "")
            for item in warnings
        })
    path = safe_join(base, REPORT_NAME)
    path.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8",
    )
    return path

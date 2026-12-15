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
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping

import yaml

from researchclaw.utils.paths import safe_join

REPORT_NAME = "identifiability_report.json"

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
) -> list[IdentifiabilityIssue]:
    """对一份（设计声明, 实现声明, 计划条件集）出缺口清单。

    纯函数：不做 I/O、不做执行、不修任何东西。``plan_conditions`` 为空时跳过
    「引用不在条件集」两条判据——读不到计划不等于计划没声明（否则会误报）。
    """
    design_map = _as_mapping(design)
    implementation_map = _as_mapping(implementation)
    conditions = {str(item).strip() for item in plan_conditions if str(item).strip()}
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
            if ref not in conditions:
                issues.append(IdentifiabilityIssue(
                    CONTROL_NOT_IN_PLAN,
                    f"controls.{slot} references {ref!r}, which is not one of the "
                    f"planned conditions",
                    f"controls.{slot}",
                ))
        for ref in _refs(baselines):
            if ref not in conditions:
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
) -> dict[str, Any]:
    """按蓝图里 ``identifiability`` 块出结论。

    ``status`` 三态：``undeclared``（块缺失 ⇒ 只告警）/ ``pass`` / ``fail``。
    """
    blueprint_map = _as_mapping(blueprint)
    design = blueprint_map.get("identifiability")
    if not isinstance(design, Mapping) or not design:
        return {
            "status": "undeclared",
            "issues": [],
            "codes": [],
            "detail": "blueprint has no identifiability block",
        }
    implementation = _as_mapping(design.get("implementation"))
    issues = identifiability_issues(
        design,
        implementation,
        plan_conditions,
        code_values=hyperparameter_values(sources or {}),
        sources=sources,
    )
    return {
        "status": "fail" if issues else "pass",
        "issues": issues,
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
    path = safe_join(base, REPORT_NAME)
    path.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8",
    )
    return path

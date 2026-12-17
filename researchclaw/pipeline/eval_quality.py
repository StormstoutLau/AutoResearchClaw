"""E-4 退化指标与评估质量护栏（P-382；P-378 DESIGN §3.4 / §4）。

产物 ``evaluation_report.json``（始终产出，即使没有 ``results.json``）：
场景摘要、split 核验、逐条件计数与退化诊断码列表。

初始策略（D-2 观察期）：所有诊断 ``severity="warn"``；存在诊断时报告
``status="warn"``，否则 ``"pass"``；**不新增门禁序号、不改退出类、不改
metric_scan 语义**。fail 线留待现场读数后再裁决（DESIGN §8.1 D-2）。
"""
from __future__ import annotations

import ast
import json
import math
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping

from researchclaw.pipeline import identifiability as ident
from researchclaw.utils.paths import safe_join

REPORT_NAME = "evaluation_report.json"

# D-2 观察期初值：唯一值 < 5 或 ptp==0；若给了 n_timesteps，则唯一值
# <= n_timesteps 的 5% 也视为窗口平台退化（现场 512 点：16/39/42 中 16 触发）。
DEGENERATE_UNIQUE_FLOOR = 5
DEGENERATE_UNIQUE_RATIO = 0.05

DIAGNOSTIC_CODES = frozenset({
    "evaluation_scenario_undeclared",
    "evaluation_results_unavailable",
    "evaluation_no_predictions",
    "evaluation_zero_true_events",
    "evaluation_degenerate_scores",
    "evaluation_threshold_unused",
    "evaluation_calibration_contains_changepoint",
    "evaluation_calibration_overlap",
    "evaluation_all_conditions_identical",
    "evaluation_fallback_delay",
    "evaluation_duplicate_helper",
    "evaluation_no_negative_control",
    "evaluation_no_positive_control",
    "evaluation_not_identifiable",
    "evaluation_alarm_on_aggregate",
})

_DETECTION_KEYS = (
    "precision", "recall", "f1", "false_alarm", "delay",
    "n_pred", "tp", "fp", "fn", "n_true",
)
_COUNT_ALIASES: dict[str, tuple[str, ...]] = {
    "n_true": ("n_true", "n_truth", "n_true_events"),
    "n_pred": ("n_pred", "n_predictions"),
    "tp": ("tp", "true_positives"),
    "fp": ("fp", "false_positives"),
    "fn": ("fn", "false_negatives", "misses"),
    "delay": ("delay", "detection_delay"),
}
_METRIC_KEYS = ("precision", "recall", "f1", "false_alarm")
_SCORE_KEYS = (
    "score_unique_values", "score_min", "score_max",
    "threshold_used", "threshold_source",
    "config_threshold_read", "alarm_test_count", "n_timesteps",
)


@dataclass(frozen=True)
class EvaluationDiagnostic:
    """一条评估退化诊断（D-2 观察期统一 warn）。"""

    code: str
    detail: str
    severity: str = "warn"

    def as_dict(self) -> dict[str, str]:
        return {"code": self.code, "detail": self.detail, "severity": self.severity}


# ------------------------------------------------------------------ helpers
def _num(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _present(value: Any) -> bool:
    if value is None:
        return False
    if isinstance(value, bool):
        return value
    if isinstance(value, (str, list, tuple, dict)):
        return bool(value if not isinstance(value, str) else value.strip())
    return True


def _read_json(path: Path) -> Any:
    try:
        if not path.is_file():
            return None
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        return None


def _aggregate(values: list[float]) -> int | float | None:
    if not values:
        return None
    first = values[0]
    if all(abs(value - first) <= 1e-9 for value in values[1:]):
        result = first
    else:
        result = sum(values) / len(values)
    if abs(result - round(result)) <= 1e-9:
        return int(round(result))
    return round(float(result), 6)


def _seed_records(value: Any) -> list[dict[str, Any]]:
    if isinstance(value, Mapping):
        seeds = value.get("seeds")
        if isinstance(seeds, Mapping):
            return [dict(v) for v in seeds.values() if isinstance(v, Mapping)]
        if isinstance(seeds, list):
            return [dict(v) for v in seeds if isinstance(v, Mapping)]
        seed_entries = [
            v for k, v in value.items()
            if str(k).startswith("seed") and isinstance(v, Mapping)
        ]
        if seed_entries:
            return [dict(v) for v in seed_entries]
        return [dict(value)]
    if isinstance(value, list):
        return [dict(v) for v in value if isinstance(v, Mapping)]
    return []


def summarize_results(results: Any) -> dict[str, dict[str, Any]]:
    """把 results.json 归一成 ``{condition: {计数/指标聚合, seeds}}``。"""
    if not isinstance(results, Mapping):
        return {}
    raw = results.get("conditions")
    if raw is None:
        raw = results.get("results")
    if raw is None:
        raw = {
            key: value for key, value in results.items()
            if isinstance(value, Mapping)
            and any(str(inner).startswith("seed") for inner in value)
        }
    collected: dict[str, list[dict[str, Any]]] = {}
    if isinstance(raw, Mapping):
        for name, value in raw.items():
            records = _seed_records(value)
            if records:
                collected[str(name)] = records
    elif isinstance(raw, list):
        for item in raw:
            if not isinstance(item, Mapping):
                continue
            name = item.get("name") or item.get("condition")
            if not name:
                continue
            records = _seed_records(item)
            if records:
                collected[str(name)] = records
    summary: dict[str, dict[str, Any]] = {}
    for name, records in collected.items():
        entry: dict[str, Any] = {"seeds": len(records)}
        for key, aliases in _COUNT_ALIASES.items():
            values = []
            for record in records:
                for alias in aliases:
                    if alias in record:
                        number = _num(record[alias])
                        if number is not None:
                            values.append(number)
                        break
            aggregate = _aggregate(values)
            if aggregate is not None:
                entry[key] = aggregate
        for key in _METRIC_KEYS:
            values = [
                number for number in (_num(rec.get(key)) for rec in records)
                if number is not None
            ]
            aggregate = _aggregate(values)
            if aggregate is not None:
                entry[key] = aggregate
        for key in _SCORE_KEYS:
            if key in (
                "score_unique_values", "score_min", "score_max",
                "threshold_used", "alarm_test_count", "n_timesteps",
            ):
                values = [
                    number for number in (_num(rec.get(key)) for rec in records)
                    if number is not None
                ]
                aggregate = _aggregate(values)
                if aggregate is not None:
                    entry[key] = aggregate
            else:
                values = [rec.get(key) for rec in records if key in rec]
                if values:
                    entry[key] = values[0]
        summary[name] = entry
    return summary


def _scenario_view(scenario: Any) -> dict[str, Any] | None:
    if scenario is None:
        return None
    if isinstance(scenario, Mapping):
        return dict(scenario) if scenario else None
    raw = getattr(scenario, "raw", None)
    view: dict[str, Any] = dict(raw) if isinstance(raw, Mapping) else {}
    family = getattr(scenario, "family", "")
    if family:
        view.setdefault("family", family)
    condition = getattr(scenario, "calibration_condition", "")
    if condition:
        view.setdefault("calibration_condition", condition)
    policy = getattr(scenario, "threshold_policy", None)
    if isinstance(policy, Mapping) and policy:
        view.setdefault("threshold_policy", dict(policy))
    split = getattr(scenario, "calibration_split", None)
    if isinstance(split, Mapping) and split:
        view.setdefault("calibration_split", dict(split))
    return view or None


def _declared_split(
    scenario_view: Mapping[str, Any] | None,
    identifiability: Mapping[str, Any] | None,
) -> dict[str, Any]:
    if isinstance(scenario_view, Mapping):
        split = scenario_view.get("calibration_split")
        if isinstance(split, Mapping) and split:
            return dict(split)
    block = identifiability if isinstance(identifiability, Mapping) else {}
    impl = block.get("implementation")
    if isinstance(impl, Mapping):
        split = impl.get("calibration_split")
        if isinstance(split, Mapping) and split:
            return dict(split)
    return {}


def _declared_tolerance(identifiability: Mapping[str, Any] | None) -> int | float | None:
    block = identifiability if isinstance(identifiability, Mapping) else {}
    metric = block.get("metric_definition")
    if isinstance(metric, Mapping):
        return _num(metric.get("tolerance"))
    return None


# ------------------------------------------------------------- static checks
def _top_level_functions(code: str) -> dict[str, str]:
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return {}
    results: dict[str, str] = {}
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            results[node.name] = ast.dump(node, include_attributes=False)
    return results


def _is_number_literal(node: ast.AST) -> bool:
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        node = node.operand
    return isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool)


def _config_threshold_keys(files: Mapping[str, str]) -> set[str]:
    keys: set[str] = set()
    for name, code in files.items():
        try:
            tree = ast.parse(code)
        except SyntaxError:
            continue
        is_config = str(name).lower() == "config.py" or any(
            isinstance(node, ast.ClassDef) and node.name == "Config"
            for node in tree.body
        )
        if not is_config:
            continue
        for node in ast.walk(tree):
            targets: list[ast.AST] = []
            value = None
            if isinstance(node, ast.Assign):
                targets = list(node.targets)
                value = node.value
            elif isinstance(node, ast.AnnAssign) and node.value is not None:
                targets = [node.target]
                value = node.value
            elif isinstance(node, ast.keyword) and node.arg:
                targets = [ast.Name(id=node.arg)]
                value = node.value
            if value is None or not _is_number_literal(value):
                continue
            for target in targets:
                if isinstance(target, ast.Name) and "threshold" in target.id.lower():
                    keys.add(target.id)
    return keys


def _used_identifiers(files: Mapping[str, str]) -> set[str]:
    used: set[str] = set()
    for code in files.values():
        try:
            tree = ast.parse(code)
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
                used.add(node.id)
            elif isinstance(node, ast.Attribute):
                used.add(node.attr)
    return used


def _duplicate_helper_groups(files: Mapping[str, str]) -> list[tuple[str, list[str]]]:
    definitions: dict[str, list[tuple[str, str]]] = {}
    for name, code in files.items():
        for func_name, dump in _top_level_functions(code).items():
            definitions.setdefault(func_name, []).append((str(name), dump))
    groups: list[tuple[str, list[str]]] = []
    for func_name, entries in sorted(definitions.items()):
        files_with = sorted({file_name for file_name, _ in entries})
        if len(files_with) < 2:
            continue
        dumps = {dump for _, dump in entries}
        if len(dumps) > 1:
            groups.append((func_name, files_with))
    return groups


# ----------------------------------------------------------------- diagnostics
def evaluation_quality_diagnostics(
    results: Mapping[str, Any] | None,
    report_inputs: Mapping[str, Any] | None = None,
    *,
    declared_scenario: Any = None,
) -> list[EvaluationDiagnostic]:
    """E-4 诊断码（纯函数；全部 warn 级，见 DESIGN §3.4 / D-2）。

    ``report_inputs`` 可含 ``files`` / ``identifiability`` / ``split`` /
    ``changepoints`` / ``evaluation_range`` / ``tolerance`` / ``generated_report``。
    """
    inputs = dict(report_inputs or {})
    scenario = declared_scenario if declared_scenario is not None else inputs.get("scenario")
    view = _scenario_view(scenario)
    identifiability = inputs.get("identifiability")
    files = inputs.get("files")
    files = files if isinstance(files, Mapping) else {}
    diagnostics: list[EvaluationDiagnostic] = []

    # 1) scenario declaration & controls
    if view is None:
        diagnostics.append(EvaluationDiagnostic(
            "evaluation_scenario_undeclared",
            "identifiability.evaluation_scenario is missing; diagnostics stay "
            "observation-only (D-1 warn boundary)",
        ))
    elif isinstance(identifiability, Mapping) and identifiability:
        controls = identifiability.get("controls")
        controls = controls if isinstance(controls, Mapping) else {}
        if not _present(controls.get("positive")):
            diagnostics.append(EvaluationDiagnostic(
                "evaluation_no_positive_control",
                "controls.positive is missing from the identifiability declaration",
            ))
        if not _present(controls.get("negative")):
            diagnostics.append(EvaluationDiagnostic(
                "evaluation_no_negative_control",
                "controls.negative is missing from the identifiability declaration",
            ))
    if view is not None:
        family = str(view.get("family") or "").strip().upper()
        condition = str(view.get("calibration_condition") or "").strip()
        # P-383 (review R-1): only family B is the honest-exit not-identifiable
        # path (DESIGN §3.4).  E/C declarations with calibration_condition=none
        # are legal under the E-1 matrix and must not be flagged.
        if family == "B":
            diagnostics.append(EvaluationDiagnostic(
                "evaluation_not_identifiable",
                f"family={family or '?'} calibration_condition={condition or '?'}: "
                "alarm metrics are not A-calibrated (honest exit, not a "
                "calibrated detection score)",
            ))

    # 2) split purity / overlap (D-level, from probe truth)
    split = inputs.get("split")
    if not isinstance(split, Mapping) or not split:
        split = _declared_split(view, identifiability)
    if isinstance(split, Mapping) and split:
        cal = ident._as_closed_range(split.get("calibration"))
        eval_range = inputs.get("evaluation_range")
        effective_eval = (
            ident._as_closed_range(eval_range)
            if eval_range is not None
            else ident._as_closed_range(split.get("evaluation"))
        )
        changepoints = inputs.get("changepoints") or ()
        purity = ident.derive_calibration_purity(cal, changepoints, effective_eval)
        if purity.get("contains_declared_changepoint"):
            diagnostics.append(EvaluationDiagnostic(
                "evaluation_calibration_contains_changepoint",
                f"calibration {list(cal)} includes declared changepoint "
                f"{purity['first_cp']} (or later data)",
            ))
        if purity.get("disjoint") is False:
            diagnostics.append(EvaluationDiagnostic(
                "evaluation_calibration_overlap",
                f"calibration {list(cal) if cal else split.get('calibration')!r} "
                f"overlaps evaluation {list(effective_eval) if effective_eval else split.get('evaluation')!r}",
            ))

    # 3) results-driven degradation
    summary = summarize_results(results)
    generated = inputs.get("generated_report")
    global_n = None
    if isinstance(generated, Mapping):
        global_n = _num(generated.get("n_timesteps"))
        gen_conditions = generated.get("conditions")
        if isinstance(gen_conditions, Mapping):
            for name, stats in gen_conditions.items():
                if not isinstance(stats, Mapping):
                    continue
                entry = summary.setdefault(str(name), {"seeds": 0})
                for key in _SCORE_KEYS:
                    if key in stats:
                        entry[key] = stats[key]
    if not summary:
        diagnostics.append(EvaluationDiagnostic(
            "evaluation_results_unavailable",
            "results.json not found/empty or has no parseable conditions; "
            "degradation diagnostics skipped",
        ))
    else:
        n_pred_values = [
            entry["n_pred"] for entry in summary.values() if "n_pred" in entry
        ]
        if n_pred_values and all(value == 0 for value in n_pred_values):
            diagnostics.append(EvaluationDiagnostic(
                "evaluation_no_predictions",
                f"all {len(n_pred_values)} conditions: n_pred == 0",
            ))
        n_true_values = [
            entry["n_true"] for entry in summary.values() if "n_true" in entry
        ]
        if n_true_values and all(value == 0 for value in n_true_values):
            diagnostics.append(EvaluationDiagnostic(
                "evaluation_zero_true_events",
                f"all {len(n_true_values)} conditions: n_true == 0 in the "
                "evaluation segment",
            ))
        degenerate: list[str] = []
        for name, entry in sorted(summary.items()):
            unique = _num(entry.get("score_unique_values"))
            n = _num(entry.get("n_timesteps")) or global_n
            low, high = _num(entry.get("score_min")), _num(entry.get("score_max"))
            reasons: list[str] = []
            if unique is not None and (
                unique < DEGENERATE_UNIQUE_FLOOR
                or (n is not None and n > 0 and unique <= DEGENERATE_UNIQUE_RATIO * n)
            ):
                reasons.append(f"unique={int(unique)}")
            if low is not None and high is not None and abs(high - low) < 1e-12:
                reasons.append("ptp==0")
            if reasons:
                degenerate.append(f"{name}: {','.join(reasons)}")
        if degenerate:
            diagnostics.append(EvaluationDiagnostic(
                "evaluation_degenerate_scores",
                "; ".join(degenerate[:6]),
            ))
        tol = _num(inputs.get("tolerance"))
        if tol is not None and tol > 0:
            fallback = [
                name for name, entry in summary.items()
                if entry.get("tp") == 0
                and (delay := _num(entry.get("delay"))) is not None
                and abs(delay - tol) <= 1e-9
            ]
            if fallback:
                diagnostics.append(EvaluationDiagnostic(
                    "evaluation_fallback_delay",
                    f"{len(fallback)} conditions report delay == tolerance "
                    f"({tol:g}) with no matches",
                ))
        if len(summary) >= 2:
            keys = [
                key for key in _DETECTION_KEYS
                if all(key in entry for entry in summary.values())
            ]
            if keys:
                vectors = {
                    tuple(round(float(entry[key]), 6) for key in keys)
                    for entry in summary.values()
                }
                if len(vectors) == 1:
                    sample = next(iter(summary.values()))
                    vector_text = ", ".join(f"{key}={sample[key]}" for key in keys[:6])
                    diagnostics.append(EvaluationDiagnostic(
                        "evaluation_all_conditions_identical",
                        f"all {len(summary)} conditions share identical detection "
                        f"metrics: {vector_text}",
                    ))
        if view is not None and str(view.get("family") or "").strip().upper() == "E":
            alarm_keys = {"n_pred", "false_alarm", "tp", "fp", "fn"}
            if any(alarm_keys & set(entry) for entry in summary.values()):
                diagnostics.append(EvaluationDiagnostic(
                    "evaluation_alarm_on_aggregate",
                    "family E (aggregate metrics) results contain alarm-style "
                    "counts (n_pred/false_alarm/tp/fp/fn)",
                ))

    # 4) static code checks
    if files:
        duplicate_groups = _duplicate_helper_groups(files)
        if duplicate_groups:
            details = [
                f"{name} defined in {', '.join(paths)} with divergent bodies"
                for name, paths in duplicate_groups[:4]
            ]
            diagnostics.append(EvaluationDiagnostic(
                "evaluation_duplicate_helper", "; ".join(details),
            ))
        config_keys = _config_threshold_keys(files)
        if config_keys:
            used = _used_identifiers(files)
            unused = sorted(key for key in config_keys if key not in used)
            if unused:
                diagnostics.append(EvaluationDiagnostic(
                    "evaluation_threshold_unused",
                    "config thresholds never read by evaluation code: "
                    + ", ".join(unused[:8]),
                ))
    return diagnostics


# ------------------------------------------------------------------ report
def build_evaluation_report(
    *,
    results: Mapping[str, Any] | None = None,
    files: Mapping[str, str] | None = None,
    scenario: Any = None,
    identifiability: Mapping[str, Any] | None = None,
    changepoints: Iterable[Any] = (),
    evaluation_range: Any = None,
    report_inputs: Mapping[str, Any] | None = None,
    tolerance: int | float | None = None,
) -> dict[str, Any]:
    """构建 ``evaluation_report.json`` 载荷（场景/split/条件计数/诊断码）。"""
    inputs = dict(report_inputs or {})
    if files is not None:
        inputs["files"] = files
    if identifiability is not None:
        inputs["identifiability"] = identifiability
    truth_cps = list(changepoints or inputs.get("changepoints") or ())
    inputs["changepoints"] = truth_cps
    if evaluation_range is not None:
        inputs["evaluation_range"] = evaluation_range
    if tolerance is not None:
        inputs["tolerance"] = tolerance
    view = _scenario_view(scenario)
    summary = summarize_results(results)
    generated = inputs.get("generated_report")
    if isinstance(generated, Mapping):
        gen_conditions = generated.get("conditions")
        if isinstance(gen_conditions, Mapping):
            for name, stats in gen_conditions.items():
                if isinstance(stats, Mapping):
                    entry = summary.setdefault(str(name), {"seeds": 0})
                    for key in _SCORE_KEYS:
                        if key in stats:
                            entry[key] = stats[key]

    split_decl = _declared_split(view, identifiability)
    cal = ident._as_closed_range(split_decl.get("calibration")) if split_decl else None
    declared_eval = ident._as_closed_range(split_decl.get("evaluation")) if split_decl else None
    effective_eval = (
        ident._as_closed_range(evaluation_range)
        if evaluation_range is not None
        else declared_eval
    )
    purity = (
        ident.derive_calibration_purity(cal, truth_cps, effective_eval)
        if cal is not None
        else {"disjoint": None, "contains_declared_changepoint": False, "first_cp": None}
    )
    split_payload = {
        "calibration": list(cal) if cal else (split_decl.get("calibration") if split_decl else None),
        "evaluation": list(effective_eval) if effective_eval else (split_decl.get("evaluation") if split_decl else None),
        "disjoint": purity.get("disjoint"),
        "contains_declared_changepoint": bool(purity.get("contains_declared_changepoint")),
        "truth_available": bool(truth_cps),
    }
    policy = view.get("threshold_policy") if isinstance(view, Mapping) else None
    scenario_payload = {
        "declared": view is not None,
        "family": (view or {}).get("family") or None,
        "calibration_condition": (view or {}).get("calibration_condition") or None,
        "threshold_method": (
            policy.get("method") if isinstance(policy, Mapping) else None
        ),
    }
    diagnostics = evaluation_quality_diagnostics(
        results, inputs, declared_scenario=scenario,
    )
    return {
        "status": "warn" if diagnostics else "pass",
        "scenario": scenario_payload,
        "split": split_payload,
        "conditions": summary,
        "diagnostics": [diag.as_dict() for diag in diagnostics],
        "diagnostic_codes": sorted({diag.code for diag in diagnostics}),
        "results_available": bool(summary),
        "at": datetime.now(timezone.utc).isoformat(),
    }


def write_evaluation_report(stage_dir: str | Path, report: Mapping[str, Any]) -> Path:
    """落 ``stage-10/evaluation_report.json``（始终产出）。"""
    base = Path(stage_dir)
    base.mkdir(parents=True, exist_ok=True)
    path = safe_join(base, REPORT_NAME)
    path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8",
    )
    return path


def load_stage_evaluation_report(
    stage_dir: str | Path,
    exp_dir: str | Path,
    files: Mapping[str, str] | None = None,
    blueprint: Mapping[str, Any] | None = None,
    probe_truth: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Stage 10 接线入口：读 results.json / 生成侧 evaluation_report.json 并组装报告。"""
    stage_path = Path(stage_dir)
    exp_path = Path(exp_dir)
    results = None
    results_path = None
    for candidate, label in (
        (exp_path / "results.json", "experiment/results.json"),
        (stage_path / "results.json", "results.json"),
    ):
        payload = _read_json(candidate)
        if isinstance(payload, Mapping) and payload:
            results = dict(payload)
            results_path = label
            break
    generated = _read_json(exp_path / "evaluation_report.json")
    blueprint_map = blueprint if isinstance(blueprint, Mapping) else {}
    scenario = ident.parse_evaluation_scenario(blueprint_map)
    ident_block = blueprint_map.get("identifiability")
    ident_block = ident_block if isinstance(ident_block, Mapping) else None
    truth = probe_truth if isinstance(probe_truth, Mapping) else {}
    report = build_evaluation_report(
        results=results,
        files=files,
        scenario=scenario,
        identifiability=ident_block,
        changepoints=truth.get("changepoints") or (),
        evaluation_range=truth.get("test_mask"),
        report_inputs={
            "generated_report": generated if isinstance(generated, Mapping) else None,
        },
        tolerance=_declared_tolerance(ident_block),
    )
    report["results_path"] = results_path
    return report

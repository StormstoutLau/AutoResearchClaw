"""P-380（T1 / P-A）：评测场景声明契约 E-1 + 标定不变量 E-3。

覆盖范围：
* E-1 场景声明解析与 7 条新码（独立于 B-42 十码 `CODES`）；
* E-3 `derive_calibration_purity` 的闭区间语义（现场 cal=[0..152]/cp128 正例、
  纯净负例、端点共享、无真值跳过）；
* `evaluate_blueprint` 集成：声明存在且违反 ⇒ fail；旧块缺 evaluation_scenario
  只记 warn 不失败（沿用 B-42 边界）；`evaluation_report` 写入不受旧用例影响。
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

from researchclaw.pipeline import identifiability as ident


# --------------------------------------------------------------- fixtures
def _scenario(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "family": "A",
        "score_semantics": {
            "kind": "window_score",
            "bounded": True,
            "monotone": False,
            "window": 32,
            "stride": 8,
        },
        "calibration_condition": "pure_prechange",
        "threshold_policy": {
            "method": "calibration_quantile",
            "value": None,
            "scope": "per_condition",
            "calibration_source": "calibrated",
            "justification_ref": None,
        },
        "event_extraction": {
            "mode": "peak_prominence",
            "merge_gap": 0,
            "min_separation": 0,
        },
        "calibration_split": {
            "calibration": [0, 127],
            "evaluation": [128, 511],
            "disjoint": True,
        },
    }
    base.update(copy.deepcopy(overrides))
    return base


def _ident_block(
    *, with_scenario: bool = True, scenario: dict[str, Any] | None = None,
    detection_target: str = "peak",
) -> dict[str, Any]:
    block: dict[str, Any] = {
        "controls": {
            "positive": {"condition_ref": "positive_control"},
            "negative": {"condition_ref": "negative_control"},
        },
        "baselines": [{"condition_ref": "arima"}],
        "ground_truth": {"definition": "annotated change points"},
        "metric_definition": {
            "name": "f1",
            "detection_target": detection_target,
            "tolerance": 5,
        },
        "min_observable_effect": {"value": 0.3, "unit": "normalized_std"},
    }
    if with_scenario:
        block["evaluation_scenario"] = scenario or _scenario()
    return block


def _issue_codes(
    scenario: Any,
    *,
    changepoints: list[int] | None = None,
    evaluation_range: tuple[int, int] | None = (128, 511),
    implementation: dict[str, Any] | None = None,
) -> list[str]:
    issues = ident.evaluation_scenario_issues(
        scenario,
        implementation=implementation or {},
        changepoints=changepoints if changepoints is not None else [128, 256, 384],
        evaluation_range=evaluation_range,
    )
    return sorted({issue.code for issue in issues})


# ------------------------------------------------- E-1 码族与解析
def test_evaluation_codes_are_separate_from_b42_codes() -> None:
    expected = {
        ident.SCENARIO_UNDECLARED,
        ident.SCENARIO_FAMILY_INVALID,
        ident.SCENARIO_THRESHOLD_SOURCE_MISSING,
        ident.SCENARIO_CALIBRATION_CONTAINS_CHANGEPOINT,
        ident.SCENARIO_SPLIT_OVERLAP,
        ident.SCENARIO_SPLIT_MALFORMED,
        ident.SCENARIO_EVENT_EXTRACTION_MISMATCH,
        ident.SCENARIO_AGGREGATE_HAS_ALARM,
    }
    assert ident.EVALUATION_SCENARIO_CODES == expected
    assert len(ident.CODES) == 10
    assert expected.isdisjoint(ident.CODES)


def test_parse_missing_scenario_returns_none_and_warns() -> None:
    assert ident.parse_evaluation_scenario({}) is None
    result = ident.evaluate_evaluation_scenario({})
    assert result["status"] == "undeclared"
    assert result["issues"] == []
    assert result["warning_codes"] == [ident.SCENARIO_UNDECLARED]


def test_parse_scenario_carries_declared_fields_and_metric_target() -> None:
    design = _ident_block(detection_target="onset")
    scenario = ident.parse_evaluation_scenario(design)
    assert scenario is not None
    assert isinstance(scenario, ident.EvaluationScenario)
    assert scenario.family == "A"
    assert scenario.calibration_condition == "pure_prechange"
    assert scenario.detection_target == "onset"
    assert scenario.calibration_split["calibration"] == [0, 127]


# ------------------------------------------------- E-3 标定纯度（闭区间）
def test_purity_onsite_contaminated_cal_mask_is_flagged() -> None:
    purity = ident.derive_calibration_purity(
        (0, 152), [128, 256, 384], (153, 511),
    )
    assert purity == {
        "disjoint": True,
        "contains_declared_changepoint": True,
        "first_cp": 128,
    }


def test_purity_clean_split_excludes_first_changepoint() -> None:
    purity = ident.derive_calibration_purity(
        (0, 127), [128, 256, 384], (128, 511),
    )
    assert purity == {
        "disjoint": True,
        "contains_declared_changepoint": False,
        "first_cp": 128,
    }


def test_purity_shared_endpoint_counts_as_overlap_and_changepoint() -> None:
    """闭区间语义：cal 上界 == cp == eval 下界 ⇒ 同时含变点并与评估相交。"""
    purity = ident.derive_calibration_purity(
        (0, 128), [128, 256, 384], (128, 511),
    )
    assert purity["contains_declared_changepoint"] is True
    assert purity["disjoint"] is False


def test_purity_without_truth_or_eval_range_is_unknown_not_false_pass() -> None:
    purity = ident.derive_calibration_purity((0, 127), [], None)
    assert purity["first_cp"] is None
    assert purity["contains_declared_changepoint"] is False
    assert purity["disjoint"] is None


# ------------------------------------------------- E-1 逐码判据
def test_clean_a_scenario_has_no_issue() -> None:
    assert _issue_codes(_scenario()) == []


def test_a_family_with_contaminated_calibration_is_flagged() -> None:
    scenario = _scenario(
        calibration_split={
            "calibration": [0, 152],
            "evaluation": [153, 511],
            "disjoint": True,
        },
    )
    assert _issue_codes(
        scenario, evaluation_range=(153, 511),
    ) == [ident.SCENARIO_CALIBRATION_CONTAINS_CHANGEPOINT]


def test_b_family_contaminated_calibration_is_allowed_honest_exit() -> None:
    scenario = _scenario(
        family="B",
        calibration_condition="contaminated",
        calibration_split={
            "calibration": [0, 152],
            "evaluation": [153, 511],
            "disjoint": True,
        },
    )
    assert _issue_codes(scenario, evaluation_range=(153, 511)) == []


def test_clean_calibration_endpoint_boundary_passes() -> None:
    scenario = _scenario(
        calibration_split={
            "calibration": [0, 127],
            "evaluation": [128, 511],
            "disjoint": True,
        },
    )
    assert _issue_codes(scenario, evaluation_range=(128, 511)) == []


def test_split_overlap_code_for_shared_endpoint_or_disjoint_false() -> None:
    shared = _scenario(
        calibration_split={
            "calibration": [0, 127],
            "evaluation": [127, 511],
            "disjoint": True,
        },
    )
    assert _issue_codes(shared, evaluation_range=(127, 511)) == [
        ident.SCENARIO_SPLIT_OVERLAP,
    ]
    flagged = _scenario(
        calibration_split={
            "calibration": [0, 127],
            "evaluation": [128, 511],
            "disjoint": False,
        },
    )
    assert _issue_codes(flagged, evaluation_range=(128, 511)) == [
        ident.SCENARIO_SPLIT_OVERLAP,
    ]


def test_family_invalid_for_unknown_family_and_contradictions() -> None:
    assert _issue_codes(_scenario(family="G")) == [
        ident.SCENARIO_FAMILY_INVALID,
    ]
    assert _issue_codes(_scenario(calibration_condition="none")) == [
        ident.SCENARIO_FAMILY_INVALID,
    ]
    assert _issue_codes(
        _scenario(threshold_policy={
            "method": "arl",
            "scope": "per_condition",
            "calibration_source": "calibrated",
        }),
    ) == [ident.SCENARIO_FAMILY_INVALID]


def test_threshold_source_missing_for_bad_source_or_constant_without_ref() -> None:
    bad_source = _scenario(threshold_policy={
        "method": "calibration_quantile",
        "scope": "per_condition",
        "calibration_source": "bogus",
    })
    assert _issue_codes(bad_source) == [ident.SCENARIO_THRESHOLD_SOURCE_MISSING]
    no_ref = _scenario(threshold_policy={
        "method": "calibration_quantile",
        "scope": "per_condition",
        "calibration_source": "constant_justified",
        "justification_ref": "",
    })
    assert _issue_codes(no_ref) == [ident.SCENARIO_THRESHOLD_SOURCE_MISSING]
    missing_policy = _scenario(threshold_policy={})
    assert _issue_codes(missing_policy) == [
        ident.SCENARIO_THRESHOLD_SOURCE_MISSING,
    ]


def test_event_extraction_mismatch_for_cumulative_peak_and_unknown_mode() -> None:
    cumulative = _scenario(
        score_semantics={"kind": "cumulative", "monotone": True},
    )
    assert _issue_codes(cumulative) == [
        ident.SCENARIO_EVENT_EXTRACTION_MISMATCH,
    ]
    unknown = _scenario(event_extraction={"mode": "bogus"})
    assert _issue_codes(unknown) == [
        ident.SCENARIO_EVENT_EXTRACTION_MISMATCH,
    ]
    onset_peak = _issue_codes(
        _scenario(),  # mode=peak_prominence, target=peak
    )
    assert onset_peak == []
    scenario = _scenario()
    design = _ident_block(
        with_scenario=True, scenario=scenario, detection_target="onset",
    )
    parsed = ident.parse_evaluation_scenario(design)
    assert _issue_codes(parsed) == [ident.SCENARIO_EVENT_EXTRACTION_MISMATCH]


def test_aggregate_family_with_alarm_mechanism_is_flagged() -> None:
    alarm = _scenario(
        family="E",
        score_semantics={"kind": "aggregate"},
        calibration_condition="none",
        threshold_policy={"method": "statistical_test", "scope": "per_condition"},
        event_extraction={"mode": "first_crossing"},
        calibration_split={},
    )
    assert _issue_codes(alarm, evaluation_range=None) == [
        ident.SCENARIO_AGGREGATE_HAS_ALARM,
    ]
    clean = _scenario(
        family="E",
        score_semantics={"kind": "aggregate"},
        calibration_condition="none",
        threshold_policy={"method": "statistical_test", "scope": "per_condition"},
        event_extraction={"mode": "none"},
        calibration_split={},
    )
    assert _issue_codes(clean, evaluation_range=None) == []


def test_missing_scenario_returns_empty_issues() -> None:
    assert _issue_codes(None) == []


# ------------------------------------------------- evaluate_blueprint 集成
def test_declared_clean_scenario_passes_without_warning() -> None:
    result = ident.evaluate_blueprint(
        {"files": [], "identifiability": _ident_block()}, {},
    )
    assert result["status"] == "pass"
    assert result["codes"] == []
    assert result.get("warnings", []) == []


def test_old_identifiability_block_without_scenario_warns_not_fails() -> None:
    result = ident.evaluate_blueprint(
        {"files": [], "identifiability": _ident_block(with_scenario=False)}, {},
    )
    assert result["status"] == "pass"
    assert result["codes"] == []
    warning_codes = [w.code for w in result.get("warnings", [])]
    assert warning_codes == [ident.SCENARIO_UNDECLARED]


def test_declared_but_violated_scenario_fails(tmp_path: Path) -> None:
    scenario = _scenario(
        score_semantics={"kind": "cumulative", "monotone": True},
    )
    blueprint = {
        "files": [],
        "identifiability": _ident_block(scenario=scenario),
    }
    result = ident.evaluate_blueprint(blueprint, {})
    assert result["status"] == "fail"
    assert result["codes"] == [ident.SCENARIO_EVENT_EXTRACTION_MISMATCH]
    path = ident.write_identifiability_report(tmp_path, result)
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert payload["status"] == "fail"
    assert payload["codes"] == [ident.SCENARIO_EVENT_EXTRACTION_MISMATCH]


def test_report_records_scenario_warning_without_breaking_old_schema(
    tmp_path: Path,
) -> None:
    result = ident.evaluate_blueprint(
        {"files": [], "identifiability": _ident_block(with_scenario=False)}, {},
    )
    path = ident.write_identifiability_report(tmp_path, result)
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert payload["status"] == "pass"
    assert payload["warning_codes"] == [ident.SCENARIO_UNDECLARED]
    # 旧缺块路径（无 warnings）不带 warning 键，保持既有 7 键契约
    old_result = ident.evaluate_blueprint({"files": []}, {})
    old_path = ident.write_identifiability_report(tmp_path, old_result)
    old_payload = json.loads(old_path.read_text(encoding="utf-8"))
    assert "warning_codes" not in old_payload

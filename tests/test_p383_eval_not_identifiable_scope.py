"""P-383（复核 R-1 微批）：``evaluation_not_identifiable`` 仅对 B 族诚实出口出码。

R-1 复核结论：E-1 的最小矩阵允许 E+none 与 C+none（`evaluation_scenario_issues`
返回空），但 E-4 原判据 `family == "B" or condition in {"contaminated","none"}`
对 E/C 也误报 `evaluation_not_identifiable`。本微批把触发收窄为 `family == "B"`
（DESIGN §3.4 的定义即「B 族诚实出口」），C/E 合法声明不再误报。
"""

from __future__ import annotations

from researchclaw.pipeline import eval_quality as eq

_RESULTS = {
    "conditions": {
        "proposed": {"seed_0": {
            "precision": 1.0, "recall": 0.667, "f1": 0.8, "false_alarm": 0.0,
            "delay": 1.0, "n_pred": 2, "n_true": 3, "tp": 2, "fp": 0, "fn": 1,
        }},
        "baseline": {"seed_0": {
            "precision": 0.5, "recall": 0.333, "f1": 0.4, "false_alarm": 0.0,
            "delay": 2.0, "n_pred": 2, "n_true": 3, "tp": 1, "fp": 1, "fn": 2,
        }},
    },
}

_IDENT = {
    "controls": {
        "positive": {"condition_ref": "proposed"},
        "negative": {"condition_ref": "baseline"},
    },
    "metric_definition": {"name": "f1", "detection_target": "peak", "tolerance": 5},
}


def _scenario(**overrides):
    base = {
        "family": "A",
        "score_semantics": {"kind": "window_score", "bounded": True, "monotone": False},
        "calibration_condition": "pure_prechange",
        "threshold_policy": {
            "method": "calibration_quantile", "scope": "per_condition",
            "calibration_source": "calibrated",
        },
        "event_extraction": {"mode": "peak_prominence"},
        "calibration_split": {
            "calibration": [0, 127], "evaluation": [128, 511], "disjoint": True,
        },
    }
    base.update(overrides)
    return base


def _codes(scenario):
    report = eq.build_evaluation_report(
        results=_RESULTS,
        files={"config.py": "class Config:\n    pass\n"},
        scenario=scenario,
        identifiability=_IDENT,
        changepoints=[],
        evaluation_range=None,
        tolerance=5,
    )
    return set(report["diagnostic_codes"])


def test_e_family_none_is_not_flagged_not_identifiable() -> None:
    scenario = _scenario(
        family="E",
        score_semantics={"kind": "aggregate"},
        calibration_condition="none",
        threshold_policy={"method": "statistical_test", "scope": "per_condition"},
        event_extraction={"mode": "none"},
        calibration_split={},
    )
    codes = _codes(scenario)
    assert "evaluation_not_identifiable" not in codes


def test_c_family_none_is_not_flagged_not_identifiable() -> None:
    scenario = _scenario(
        family="C",
        score_semantics={"kind": "cumulative", "monotone": True},
        calibration_condition="none",
        threshold_policy={
            "method": "arl", "scope": "per_condition",
            "calibration_source": "calibrated",
        },
        event_extraction={"mode": "first_crossing"},
        calibration_split={},
    )
    codes = _codes(scenario)
    assert "evaluation_not_identifiable" not in codes


def test_b_family_contaminated_and_none_are_flagged_honest_exit() -> None:
    for condition in ("contaminated", "none"):
        scenario = _scenario(
            family="B",
            calibration_condition=condition,
            threshold_policy={"method": "statistical_test", "scope": "per_condition"},
        )
        assert "evaluation_not_identifiable" in _codes(scenario), condition


def test_a_family_pure_prechange_remains_clean() -> None:
    assert "evaluation_not_identifiable" not in _codes(_scenario())

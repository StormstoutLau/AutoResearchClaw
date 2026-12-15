"""P-372 (B-42 onsite fixes): nested ground truth shape + n_pred readings.

O-10：现场两个 run（p346 / p343）把真值写在 ``datasets[].ground_truth``，且都
没有 ``controls``；形状误判与 B 档硬失败叠加会让每条旧 plan 死在 Stage 09。
O-9：真实 Stage 12 产物把读数写成 ``n_predictions`` 并放在
``structured_results.conditions[条件][seed_N]``，U-4 原先两条读取路径都看不到。
"""

from __future__ import annotations

from typing import Any

import pytest

from researchclaw.pipeline.experiment_diagnosis import (
    ExperimentDiagnosis,
    _check_identifiability,
    _n_pred_zero_ratio,
)
from researchclaw.pipeline.stage_impls._experiment_design import identifiability_gaps
from tests.test_p363_identifiability_gate import _run_stage9

_CONTROLS = {
    "positive": {"condition_ref": "proposed", "expected_direction": "increase"},
    "negative": {"condition_ref": "ablation_a", "expected_direction": "no_effect"},
}


def _field_plan_shape(*, with_controls: bool = False) -> dict[str, Any]:
    """p346 / p343 的真实计划形态（逐字取自现场 exp_plan.yaml 的键集）。"""
    plan: dict[str, Any] = {
        "topic": "hierarchical drift monitoring",
        "objectives": [{"id": "O1", "description": "detect onset earlier"}],
        "datasets": [
            {
                "name": "yahoo_finance_with_injected_regime_shifts",
                "ground_truth": {
                    "false_alarm_control_window": "pre-shift stationary interval",
                    "true_changepoint_time": "known injected onset",
                    "true_transition_window": "known gradual interval",
                },
            }
        ],
        "baselines": [{"name": "hidden_state_tau_kl_monitor"}],
        "proposed_methods": ["frechet_adjoint_monitor"],
        "ablations": ["without_adjoint_term"],
        "metrics": ["Change-point detection F1 score"],
    }
    if with_controls:
        plan["controls"] = _CONTROLS
    return plan


# ---------------------------------------------------------------- O-10: shape


def test_nested_ground_truth_counts_as_declared() -> None:
    unrecoverable, recoverable = identifiability_gaps(
        _field_plan_shape(with_controls=True)
    )
    assert unrecoverable == []
    assert "ground_truth.definition" not in unrecoverable
    assert "ground_truth.ambiguity_rule" in recoverable


def test_field_plan_only_misses_controls() -> None:
    """与现场读数对齐：只剩 controls 两项不可补救（其余是可恢复告警）。"""
    unrecoverable, recoverable = identifiability_gaps(_field_plan_shape())
    assert unrecoverable == ["controls.positive", "controls.negative"]
    assert "ground_truth.definition" not in unrecoverable
    assert "ground_truth.ambiguity_rule" in recoverable


@pytest.mark.parametrize(
    "datasets",
    [[], [{"name": "d"}], [{"name": "d", "ground_truth": {}}], "not-a-list"],
)
def test_ground_truth_absent_everywhere_is_still_unrecoverable(datasets) -> None:
    plan = _field_plan_shape(with_controls=True)
    plan["datasets"] = datasets
    assert "ground_truth.definition" in identifiability_gaps(plan)[0]


def test_top_level_definition_still_satisfies_the_gate() -> None:
    plan = _field_plan_shape(with_controls=True)
    plan["ground_truth"] = {"definition": "injected onset", "ambiguity_rule": "+-3"}
    unrecoverable, recoverable = identifiability_gaps(plan)
    assert unrecoverable == []
    assert recoverable == ["power.seeds", "metric_definition.tolerance"]


def test_nested_truth_plan_is_not_paused_by_stage9(tmp_path) -> None:
    plan_yaml = "\n".join(
        [
            "objectives:",
            "  - detect change points",
            "datasets:",
            "  - name: finance",
            "    ground_truth:",
            "      true_changepoint_time: injected onset",
            "baselines:",
            "  - name: arima",
            "proposed_methods:",
            "  - name: proposed",
            "ablations:",
            "  - name: ablation_a",
            "metrics:",
            "  - f1",
            "controls:",
            "  positive:",
            "    condition_ref: proposed",
            "    expected_direction: increase",
            "  negative:",
            "    condition_ref: ablation_a",
            "    expected_direction: no_effect",
        ]
    )
    result = _run_stage9(tmp_path, plan_yaml + "\n")
    assert result.decision != "unidentifiable_design"
    assert "identifiability_gaps.json" in result.artifacts or result.status.value == "done"


def test_fallback_plan_is_recorded_not_gated(tmp_path) -> None:
    """BUG-12 兜底 plan 是占位设计：只留痕，不因缺 controls 暂停。"""
    import json

    result = _run_stage9(tmp_path, "")
    assert result.decision != "unidentifiable_design"
    meta = json.loads(
        (tmp_path / "run" / "stage-09" / "plan_meta.json").read_text(encoding="utf-8")
    )
    assert meta["outcome"] == "identifiability_not_gated"
    assert meta["plan_source"] in ("fallback_topic", "fallback_hypotheses")


# ---------------------------------------------------------------- O-9: n_pred


def _structured(n_predictions: list[int]) -> dict[str, Any]:
    condition = {
        f"seed_{index}": {"f1": 0.0, "n_predictions": value}
        for index, value in enumerate(n_predictions)
    }
    return {"conditions": {"monitor|drift=volatility": condition}}


def test_n_pred_is_read_from_structured_results() -> None:
    ratio, source = _n_pred_zero_ratio(
        {"structured_results": _structured([0, 4, 0, 8])}
    )
    assert ratio == 0.5
    assert "4 structured_results readings" in source
    assert "2 at 0" in source


def test_n_predictions_alias_is_accepted_in_records() -> None:
    ratio, source = _n_pred_zero_ratio(
        {"records": [{"n_predictions": 0}, {"n_predictions": 2}]}
    )
    assert ratio == 0.5
    assert "2 records" in source


def test_structured_results_accepts_seed_list_and_singular_key() -> None:
    ratio, _ = _n_pred_zero_ratio(
        {"structured_results": {"conditions": [{"seeds": [{"n_pred": 0}, {"n_pred": 1}]}]}}
    )
    assert ratio == 0.5


def test_real_shape_without_any_n_pred_still_returns_none() -> None:
    """现场 run-1.json 的 226 个指标键里没有 n_pred：仍须如实返回 None。"""
    ratio, source = _n_pred_zero_ratio(
        {"metrics_summary": {"f1": {"max": 0.0}}, "runs": [{"metrics": {"f1": 0.0}}]}
    )
    assert ratio is None
    assert "no n_pred reading" in source


def test_draft_carries_the_structured_reading() -> None:
    diag = ExperimentDiagnosis()
    _check_identifiability(
        diag,
        {"structured_results": _structured([0, 0, 4])},
        {"status": "undeclared"},
    )
    draft = diag.identifiability_draft
    assert draft["n_pred_zero_ratio"] == pytest.approx(2 / 3)
    assert "structured_results" in draft["evidence"]["n_pred"]

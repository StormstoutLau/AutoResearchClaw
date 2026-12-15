# pyright: reportPrivateUsage=false
"""P-368 (B-42 U-4 + U-5): Stage 14 机械草稿与 Stage 15 复核前置。

U-4：`experiment_diagnosis` 只填七个机械可判字段；读不到就 ``None``，绝不用
``False`` 冒充「已判定的缺失」。U-5：仅 unidentifiable / 有 deficiencies /
负结果模式时暂停，复核记录须 confirmed + A..E 归因 + 证据锚点。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from researchclaw.pipeline.experiment_diagnosis import (
    Deficiency,
    DeficiencyType,
    ExperimentDiagnosis,
    _check_identifiability,
    _n_pred_zero_ratio,
    _split_disjoint_from,
    diagnose_experiment,
)
from researchclaw.pipeline.stage_impls._analysis import (
    _identifiability_review_gate,
    _review_complete,
)


def _declaration(**overrides: object) -> dict:
    base: dict = {
        "controls": {
            "positive": {"condition_ref": "positive_control"},
            "negative": {"condition_ref": "negative_control"},
        },
        "baselines": [{"condition_ref": "arima"}],
        "ground_truth": {"definition": "annotated change points"},
        "metric_definition": {"name": "f1", "detection_target": "onset"},
        "implementation": {
            "thresholds": [
                {"name": "t", "value": 2.4, "calibration_source": "calibrated"},
            ],
            "calibration_split": {
                "calibration": [0, 200], "evaluation": [300, 511], "disjoint": True,
            },
            "hyperparams": [{"name": "n_steps", "design_value": 2000, "code_value": 2000}],
        },
    }
    base.update(overrides)
    return base


# ------------------------------------------------------------------ U-4
def test_complete_declaration_fills_every_mechanical_field() -> None:
    diag = ExperimentDiagnosis()
    _check_identifiability(diag, {}, _declaration())
    draft = diag.identifiability_draft
    assert draft["status"] == "declared"
    assert draft["controls_present"] is True
    assert draft["baselines_present"] is True
    assert draft["ground_truth_defined"] is True
    assert draft["threshold_sources"] == ["calibrated"]
    assert draft["split_disjoint"] is True
    assert draft["hyperparams_aligned"] is True
    assert diag.deficiencies == []


def test_missing_controls_creates_unidentifiable_deficiency() -> None:
    diag = ExperimentDiagnosis()
    _check_identifiability(diag, {}, _declaration(controls={"positive": None}))
    assert diag.identifiability_draft["controls_present"] is False
    types = [d.type for d in diag.deficiencies]
    assert DeficiencyType.UNIDENTIFIABLE in types
    assert diag.deficiencies[0].severity == "critical"
    assert "never" in diag.deficiencies[0].suggested_fix


def test_absent_declaration_stays_undetermined_not_false() -> None:
    """读不到声明 ⇒ 字段全 None 且不记 deficiency（不能用 False 冒充缺失）。"""
    diag = ExperimentDiagnosis()
    _check_identifiability(diag, {}, None)
    draft = diag.identifiability_draft
    assert draft["status"] == "undeclared"
    for key in ("controls_present", "baselines_present", "ground_truth_defined"):
        assert draft[key] is None
    assert diag.deficiencies == []


def test_draft_carries_readings_for_every_claim() -> None:
    diag = ExperimentDiagnosis()
    _check_identifiability(diag, {"metrics_summary": {"c/n_pred": 0}}, _declaration())
    evidence = diag.identifiability_draft["evidence"]
    assert evidence["declaration"].endswith("#identifiability")
    assert "n_pred" in evidence
    assert "thresholds" in evidence and "hyperparams" in evidence


def test_n_pred_zero_ratio_from_metrics_summary() -> None:
    ratio, source = _n_pred_zero_ratio({"metrics_summary": {"a/n_pred": 0, "b/n_pred": 7}})
    assert ratio == 0.5
    assert "2 n_pred metrics" in source


def test_n_pred_zero_ratio_from_records() -> None:
    ratio, source = _n_pred_zero_ratio(
        {"records": [{"n_pred": 0}, {"n_pred": 3}, {"n_pred": 0}]},
    )
    assert ratio == pytest.approx(2 / 3)
    assert "3 records" in source and "2 with n_pred=0" in source


def test_n_pred_ratio_is_none_without_any_reading() -> None:
    ratio, source = _n_pred_zero_ratio({})
    assert ratio is None
    assert "no n_pred reading" in source


def test_split_disjoint_is_computed_not_trusted() -> None:
    """自报 disjoint=true 但区间相交 ⇒ False（同一教训：声明不等于事实）。"""
    overlapping = {"calibration_split": {
        "calibration": [0, 300], "evaluation": [250, 511], "disjoint": True,
    }}
    assert _split_disjoint_from(overlapping) is False
    assert _split_disjoint_from({"calibration_split": {
        "calibration": [0, 200], "evaluation": [300, 511], "disjoint": True,
    }}) is True
    assert _split_disjoint_from({}) is None


def test_diagnose_experiment_threads_the_declaration() -> None:
    diag = diagnose_experiment(
        experiment_summary={"metrics_summary": {"x": 1.0}},
        identifiability=_declaration(),
    )
    assert diag.to_dict()["identifiability_draft"]["status"] == "declared"


def test_diagnose_experiment_without_declaration_is_undeclared() -> None:
    diag = diagnose_experiment(experiment_summary={"metrics_summary": {"x": 1.0}})
    assert diag.to_dict()["identifiability_draft"]["status"] == "undeclared"


# ------------------------------------------------------------------ U-5
def _write_diagnosis(
    run_dir: Path, *, deficiencies: list[dict] | None = None, mode: str = "full_paper",
    draft: dict | None = None,
) -> None:
    run_dir.mkdir(parents=True, exist_ok=True)
    payload = {
        "diagnosis": {
            "deficiencies": deficiencies or [],
            "identifiability_draft": draft or {"status": "undeclared"},
        },
        "quality_assessment": {"mode": mode, "sufficient": not deficiencies},
    }
    (run_dir / "experiment_diagnosis.json").write_text(
        json.dumps(payload), encoding="utf-8",
    )


def test_green_run_is_not_paused(tmp_path: Path) -> None:
    _write_diagnosis(tmp_path, mode="full_paper")
    assert _identifiability_review_gate(tmp_path, tmp_path / "stage-15") is None


def test_missing_diagnosis_file_is_not_paused(tmp_path: Path) -> None:
    assert _identifiability_review_gate(tmp_path, tmp_path / "stage-15") is None


def test_unidentifiable_deficiency_pauses_and_writes_template(tmp_path: Path) -> None:
    _write_diagnosis(tmp_path, deficiencies=[{"type": "unidentifiable", "severity": "critical"}])
    result = _identifiability_review_gate(tmp_path, tmp_path / "stage-15")
    assert result is not None
    assert result.decision == "awaiting_identifiability_review"
    assert result.status.value == "paused"
    template = json.loads((tmp_path / "identifiability_review.json").read_text(encoding="utf-8"))
    assert template["confirmed"] is False
    assert template["attribution"] == ""
    assert "deficiency=unidentifiable" in template["triggers"]


def test_negative_result_mode_alone_pauses(tmp_path: Path) -> None:
    _write_diagnosis(tmp_path, mode="negative_result")
    result = _identifiability_review_gate(tmp_path, tmp_path / "stage-15")
    assert result is not None
    assert result.error == "identifiability review missing"


def test_unconfirmed_review_still_pauses(tmp_path: Path) -> None:
    _write_diagnosis(tmp_path, deficiencies=[{"type": "no_baseline", "severity": "critical"}])
    (tmp_path / "identifiability_review.json").write_text(
        json.dumps({"confirmed": False, "attribution": "B", "evidence": ["x"]}),
        encoding="utf-8",
    )
    result = _identifiability_review_gate(tmp_path, tmp_path / "stage-15")
    assert result is not None
    assert result.error == "identifiability review not confirmed"


def test_complete_review_lets_the_stage_continue(tmp_path: Path) -> None:
    _write_diagnosis(tmp_path, deficiencies=[{"type": "unidentifiable", "severity": "critical"}])
    (tmp_path / "identifiability_review.json").write_text(
        json.dumps({
            "confirmed": True,
            "attribution": "E",
            "evidence": ["stage-14/analysis.md#controls"],
        }),
        encoding="utf-8",
    )
    assert _identifiability_review_gate(tmp_path, tmp_path / "stage-15") is None


@pytest.mark.parametrize(
    ("review", "reason"),
    [
        ({}, "missing"),
        ({"confirmed": True}, "attribution"),
        ({"confirmed": True, "attribution": "F", "evidence": ["x"]}, "attribution"),
        ({"confirmed": True, "attribution": "A"}, "evidence"),
        ({"confirmed": True, "attribution": "A", "evidence": []}, "evidence"),
    ],
)
def test_review_completeness_rejects_partial_records(
    review: dict, reason: str,
) -> None:
    ok, message = _review_complete(review)
    assert ok is False
    assert reason in message


def test_review_state_records_triggers(tmp_path: Path) -> None:
    _write_diagnosis(tmp_path, deficiencies=[{"type": "unidentifiable", "severity": "critical"}])
    stage_dir = tmp_path / "stage-15"
    _identifiability_review_gate(tmp_path, stage_dir)
    state = json.loads(
        (stage_dir / "identifiability_review_state.json").read_text(encoding="utf-8")
    )
    assert state["required"] is True
    assert "deficiency=unidentifiable" in state["triggers"]


# ---------------------------------------------------- F-2 / F-4（P-371）
def test_minor_quality_deficiency_does_not_pause(tmp_path: Path) -> None:
    """F-4：种子不足这类 minor 质量缺陷不该要人工写可识别性复核。"""
    _write_diagnosis(tmp_path, deficiencies=[
        {"type": "few_seeds", "severity": "minor"},
        {"type": "bad_hyperparams", "severity": "critical"},
    ])
    assert _identifiability_review_gate(tmp_path, tmp_path / "stage-15") is None


def test_identifiability_deficiency_types_do_pause(tmp_path: Path) -> None:
    for kind in ("no_baseline", "no_conditions", "identical_conditions", "synthetic_data"):
        run_dir = tmp_path / kind
        _write_diagnosis(run_dir, deficiencies=[{"type": kind, "severity": "critical"}])
        result = _identifiability_review_gate(run_dir, run_dir / "stage-15")
        assert result is not None, kind
        state = json.loads(
            (run_dir / "stage-15" / "identifiability_review_state.json").read_text(encoding="utf-8")
        )
        assert f"deficiency={kind}" in state["triggers"], kind


def test_declared_draft_gap_pauses_without_deficiency(tmp_path: Path) -> None:
    """F-4：草稿明确判定缺项时，即使 U-4 没记 deficiency 也要暂停。"""
    _write_diagnosis(tmp_path, draft={
        "status": "declared", "controls_present": False, "baselines_present": True,
        "ground_truth_defined": True,
    })
    result = _identifiability_review_gate(tmp_path, tmp_path / "stage-15")
    assert result is not None
    state = json.loads(
        (tmp_path / "stage-15" / "identifiability_review_state.json").read_text(encoding="utf-8")
    )
    assert "draft_gap" in state["triggers"]


def test_undeclared_draft_with_no_deficiency_does_not_pause(tmp_path: Path) -> None:
    _write_diagnosis(tmp_path, draft={"status": "undeclared"})
    assert _identifiability_review_gate(tmp_path, tmp_path / "stage-15") is None


def test_missing_diagnosis_is_logged_not_silent(tmp_path: Path, caplog) -> None:
    """F-2：跳过必须留痕，否则运维分不清「放行」与「从未生效」。"""
    with caplog.at_level("INFO"):
        assert _identifiability_review_gate(tmp_path, tmp_path / "stage-15") is None
    assert any("identifiability review skipped" in r.message for r in caplog.records)


def test_unreadable_diagnosis_is_logged_as_warning(tmp_path: Path, caplog) -> None:
    tmp_path.mkdir(parents=True, exist_ok=True)
    (tmp_path / "experiment_diagnosis.json").write_text("{not json", encoding="utf-8")
    with caplog.at_level("WARNING"):
        assert _identifiability_review_gate(tmp_path, tmp_path / "stage-15") is None
    assert any(
        r.levelname == "WARNING" and "unreadable" in r.message for r in caplog.records
    )


def test_stage15_calls_the_gate_before_any_decision() -> None:
    """接线守卫：复核前置必须在 agent-mode 分支之前，否则会漏掉该模式。"""
    source = (
        Path(__file__).resolve().parents[1]
        / "researchclaw" / "pipeline" / "stage_impls" / "_analysis.py"
    ).read_text(encoding="utf-8")
    gate_call = source.index("_identifiability_review_gate(run_dir, stage_dir)")
    agent_branch = source.index("_agent_requirements_decision(\n            stage_dir=stage_dir")
    assert gate_call < agent_branch


def test_unidentifiable_type_is_registered() -> None:
    assert DeficiencyType.UNIDENTIFIABLE.value == "unidentifiable"
    deficiency = Deficiency(type=DeficiencyType.UNIDENTIFIABLE, severity="critical", description="")
    assert deficiency.type.value == "unidentifiable"

"""P-363 (B-42 U-1/U-2): Stage 9 identifiability gate + unidentifiable exit."""

from __future__ import annotations

from pathlib import Path

import pytest

from researchclaw.config import ExperimentConfig, RCConfig
from researchclaw.pipeline.stage_impls._experiment_design import identifiability_gaps
from researchclaw.runtime.exit_codes import ExitClass, classify_result, is_retryable

_COMPLETE = {
    "baselines": [{"name": "arima"}],
    "proposed_methods": [{"name": "proposed"}],
    "ablations": [{"name": "ablation_a"}],
    "controls": {
        "positive": {"condition_ref": "proposed", "expected_direction": "increase"},
        "negative": {"condition_ref": "ablation_a", "expected_direction": "no_effect"},
    },
    "ground_truth": {
        "definition": "annotated change points",
        "ambiguity_rule": "+-3 rows",
    },
    "power": {"seeds": 5},
    "metric_definition": {"tolerance": 8},
}


# ---------------------------------------------------------------- pure function


def test_complete_plan_has_no_gaps() -> None:
    assert identifiability_gaps(dict(_COMPLETE)) == ([], [])


@pytest.mark.parametrize("key", ["positive", "negative"])
def test_missing_control_slot_is_unrecoverable(key: str) -> None:
    plan = {**_COMPLETE, "controls": {**_COMPLETE["controls"], key: None}}
    unrecoverable, _ = identifiability_gaps(plan)
    assert f"controls.{key}" in unrecoverable


def test_missing_baselines_is_unrecoverable() -> None:
    plan = {**_COMPLETE, "baselines": []}
    assert "baselines" in identifiability_gaps(plan)[0]


@pytest.mark.parametrize("key", ["definition", "ambiguity_rule"])
def test_missing_ground_truth_fields_are_unrecoverable(key: str) -> None:
    truth = {k: v for k, v in _COMPLETE["ground_truth"].items() if k != key}
    plan = {**_COMPLETE, "ground_truth": truth}
    assert f"ground_truth.{key}" in identifiability_gaps(plan)[0]


def test_controls_as_string_is_unrecoverable() -> None:
    plan = {**_COMPLETE, "controls": "none"}
    unrecoverable, _ = identifiability_gaps(plan)
    assert "controls.positive" in unrecoverable
    assert "controls.negative" in unrecoverable


def test_missing_seeds_is_recoverable_only() -> None:
    plan = {k: v for k, v in _COMPLETE.items() if k != "power"}
    unrecoverable, recoverable = identifiability_gaps(plan)
    assert unrecoverable == []
    assert "power.seeds" in recoverable


def test_missing_tolerance_is_recoverable_only() -> None:
    plan = {k: v for k, v in _COMPLETE.items() if k != "metric_definition"}
    unrecoverable, recoverable = identifiability_gaps(plan)
    assert unrecoverable == []
    assert "metric_definition.tolerance" in recoverable


def test_non_mapping_plan_is_unrecoverable() -> None:
    assert identifiability_gaps(None)[0] == ["plan"]
    assert identifiability_gaps("oops")[0] == ["plan"]


def test_gate_is_enabled_by_default_and_disableable() -> None:
    assert ExperimentConfig().identifiability_gate is True
    assert _config(Path("."), gate=False).experiment.identifiability_gate is False


# ---------------------------------------------------------------- exit class


class _Result:
    def __init__(self, exit_class: str = "", error: str = "", status: str = "failed"):
        self.exit_class = exit_class
        self.error = error
        self.status = status


def test_unidentifiable_maps_to_data() -> None:
    assert classify_result(_Result(exit_class="unidentifiable")) is ExitClass.DATA


def test_data_is_not_retryable() -> None:
    """U-2: supervisor only retries 75, so DATA (65) is never retried."""
    from researchclaw.runtime.exit_codes import DATA, RETRYABLE_CODE

    assert is_retryable(RETRYABLE_CODE) is True
    assert is_retryable(DATA) is False


# ---------------------------------------------------------------- integration


def _config(tmp_path: Path, *, gate: bool = True) -> RCConfig:
    return RCConfig.from_dict(
        {
            "project": {"name": "rc-test", "mode": "docs-first"},
            "research": {
                "topic": "change point detection",
                "domains": ["ml"],
                "daily_paper_count": 2,
                "quality_threshold": 8.2,
            },
            "runtime": {"timezone": "UTC"},
            "notifications": {
                "channel": "local",
                "on_stage_start": True,
                "on_stage_fail": False,
                "on_gate_required": True,
            },
            "knowledge_base": {"backend": "markdown", "root": str(tmp_path / "kb")},
            "llm": {
                "provider": "openai-compatible",
                "base_url": "http://localhost:1234/v1",
                "api_key_env": "RC_TEST_KEY",
                "api_key": "inline-test-key",
                "primary_model": "fake-model",
                "fallback_models": [],
            },
            "experiment": {"mode": "sandbox", "identifiability_gate": gate},
        },
        project_root=tmp_path,
        check_paths=False,
    )


def _plan_yaml(*, with_controls: bool) -> str:
    parts = [
        "objectives:",
        "  - detect change points",
        "datasets:",
        "  - synthetic",
        "baselines:",
        "  - name: arima",
        "proposed_methods:",
        "  - name: proposed",
        "ablations:",
        "  - name: ablation_a",
        "metrics:",
        "  - f1",
    ]
    if with_controls:
        parts += [
            "controls:",
            "  positive:",
            "    condition_ref: proposed",
            "    expected_direction: increase",
            "  negative:",
            "    condition_ref: ablation_a",
            "    expected_direction: no_effect",
            "ground_truth:",
            "  definition: annotated change points",
            "  ambiguity_rule: +-3 rows",
        ]
    return "\n".join(parts) + "\n"


def _run_stage9(tmp_path: Path, plan_yaml: str, *, gate: bool = True):
    from researchclaw.adapters import AdapterBundle
    from researchclaw.pipeline.stage_impls import _experiment_design as ed
    from tests.test_rc_executor import FakeLLMClient

    run_dir = tmp_path / "run"
    run_dir.mkdir(exist_ok=True)
    stage_dir = run_dir / "stage-09"
    stage_dir.mkdir(parents=True, exist_ok=True)
    prior = run_dir / "stage-08"
    prior.mkdir(parents=True, exist_ok=True)
    (prior / "hypotheses.md").write_text(
        "# Hypotheses\n\nH1: hidden-state monitors detect change points.\n",
        encoding="utf-8",
    )
    return ed._execute_experiment_design(
        stage_dir, run_dir, _config(tmp_path, gate=gate), AdapterBundle(),
        llm=FakeLLMClient(plan_yaml),
    )


def test_missing_controls_fails_with_unidentifiable(tmp_path) -> None:
    result = _run_stage9(tmp_path, _plan_yaml(with_controls=False))
    assert result.status.value == "failed"
    assert result.exit_class == "unidentifiable"


def test_complete_plan_is_not_rejected_by_the_gate(tmp_path) -> None:
    result = _run_stage9(tmp_path, _plan_yaml(with_controls=True))
    assert result.exit_class != "unidentifiable"


def test_gate_can_be_disabled_for_legacy_plans(tmp_path) -> None:
    result = _run_stage9(tmp_path, _plan_yaml(with_controls=False), gate=False)
    assert result.exit_class != "unidentifiable"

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


def test_missing_ground_truth_definition_is_unrecoverable() -> None:
    truth = {
        k: v for k, v in _COMPLETE["ground_truth"].items() if k != "definition"
    }
    plan = {**_COMPLETE, "ground_truth": truth}
    assert "ground_truth.definition" in identifiability_gaps(plan)[0]


def test_missing_ambiguity_rule_is_recoverable_only() -> None:
    """P-372：近失规则与 tolerance 同类，可在分析期补齐，不再阻塞。"""
    truth = {
        k: v for k, v in _COMPLETE["ground_truth"].items() if k != "ambiguity_rule"
    }
    plan = {**_COMPLETE, "ground_truth": truth}
    unrecoverable, recoverable = identifiability_gaps(plan)
    assert unrecoverable == []
    assert "ground_truth.ambiguity_rule" in recoverable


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


def test_missing_controls_pauses_for_identifiability(tmp_path) -> None:
    """P-372：B 档由 FAILED 改 PAUSED——拒绝继续，但不丢整条 run。"""
    import json

    result = _run_stage9(tmp_path, _plan_yaml(with_controls=False))
    assert result.status.value == "paused"
    assert result.decision == "unidentifiable_design"
    assert result.exit_class in ("", None)
    meta = json.loads(
        (tmp_path / "run" / "stage-09" / "plan_meta.json").read_text(encoding="utf-8")
    )
    assert meta["outcome"] == "unidentifiable_design"
    assert "controls.positive" in meta["missing_unrecoverable"]
    assert "next_action" in meta


def test_complete_plan_is_not_rejected_by_the_gate(tmp_path) -> None:
    result = _run_stage9(tmp_path, _plan_yaml(with_controls=True))
    assert result.exit_class != "unidentifiable"


def test_gate_can_be_disabled_for_legacy_plans(tmp_path) -> None:
    result = _run_stage9(tmp_path, _plan_yaml(with_controls=False), gate=False)
    assert result.exit_class != "unidentifiable"

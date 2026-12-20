"""P-400: Stage 09 metric_definition contract (D-399-2 / A2 / A6).

Pins:
- ``metric_definition.primary_metric`` is authoritative, must be a member of
  ``metrics``, and invalid declarations never silently fall back to metrics[0];
- one canonical direction field; conflicting/legacy declarations are rejected;
- Stage 11 expectation parsing uses declared scopes, and explicit
  baseline/canary override legacy values;
- Stage 12 plan resolution sees the new declaration through shared
  ``plan_metric`` / ``_plan_direction``;
- Stage 09 pauses with E_METRIC_CONTRACT_INVALID on invalid declarations.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

import pytest

from researchclaw.config import RCConfig
from researchclaw.pipeline import metric_contract
from researchclaw.pipeline.metric_contract import (
    parse_metric_expectation,
    plan_metric,
    resolve_contract_direction,
    resolve_contract_metric,
    validate_metric_definition,
)
from researchclaw.pipeline.stages import StageStatus


def _plan(definition: str, metrics: str = "  - accuracy\n  - f1\n") -> str:
    return (
        "title: demo\n"
        f"metrics:\n{metrics}"
        f"metric_definition:\n{definition}"
        "baselines:\n  - baseline_a\n"
        "proposed_methods:\n  - proposed_a\n"
        "ablations:\n  - ablation_a\n"
        "controls:\n"
        "  positive:\n    condition_ref: proposed_a\n"
        "  negative:\n    condition_ref: ablation_a\n"
        "power:\n  seeds: 1\n"
    )


# --------------------------------------------------------------- plan_metric


def test_plan_metric_prefers_declared_primary_metric() -> None:
    plan = _plan(
        "  name: descriptive F1\n"
        "  primary_metric: f1\n"
        "  direction: maximize\n"
    )
    assert plan_metric(plan) == "f1"


def test_plan_metric_invalid_primary_metric_does_not_fallback_to_metrics_first() -> None:
    plan = _plan(
        "  primary_metric: recall\n"
        "  direction: maximize\n"
    )
    assert plan_metric(plan) == ""


def test_plan_metric_placeholder_primary_metric_is_invalid() -> None:
    plan = _plan(
        "  primary_metric: primary_metric\n"
        "  direction: maximize\n",
        metrics="  - primary_metric\n  - f1\n",
    )
    assert plan_metric(plan) == ""


def test_plan_metric_accepts_dict_metric_entries_for_membership() -> None:
    plan = _plan(
        "  primary_metric: f1\n"
        "  direction: maximize\n",
        metrics="  - name: accuracy\n  - name: f1\n",
    )
    assert plan_metric(plan) == "f1"


def test_plan_metric_without_primary_metric_keeps_legacy_first_metric() -> None:
    plan = _plan("  name: descriptive f1\n  direction: maximize\n")
    assert plan_metric(plan) == "accuracy"


# ------------------------------------------------------------- validation


def test_validate_accepts_valid_metric_definition() -> None:
    plan = _plan(
        "  name: descriptive F1\n"
        "  primary_metric: f1\n"
        "  direction: maximize\n"
        "  baseline: 0.42\n"
        "  canary: 0.91\n"
        "  tolerance: 0.03\n"
    )
    assert validate_metric_definition(plan) == []


def test_validate_allows_missing_declarations_for_legacy_plans() -> None:
    assert validate_metric_definition({"metrics": ["f1"]}) == []
    assert validate_metric_definition(
        {"metrics": ["f1"], "metric_definition": {"name": "F1"}}
    ) == []


def test_validate_rejects_primary_metric_not_in_metrics() -> None:
    plan = _plan("  primary_metric: recall\n  direction: maximize\n")
    errors = validate_metric_definition(plan)
    assert any("primary_metric" in error and "not one of metrics" in error for error in errors)


def test_validate_rejects_placeholder_and_empty_primary_metric() -> None:
    for raw in ('"primary_metric"', '""'):
        plan = _plan(
            f"  primary_metric: {raw}\n  direction: maximize\n",
            metrics="  - primary_metric\n  - f1\n",
        )
        assert validate_metric_definition(plan)


def test_validate_rejects_invalid_direction_and_non_bool_alias() -> None:
    bad_dir = _plan("  primary_metric: f1\n  direction: sideways\n")
    assert any("direction" in error for error in validate_metric_definition(bad_dir))
    bad_bool = _plan("  primary_metric: f1\n  higher_is_better: maybe\n")
    assert any("higher_is_better" in error for error in validate_metric_definition(bad_bool))


def test_validate_rejects_conflicting_direction_aliases() -> None:
    plan = _plan(
        "  primary_metric: f1\n"
        "  direction: maximize\n"
        "  higher_is_better: false\n"
    )
    errors = validate_metric_definition(plan)
    assert any("conflict" in error for error in errors)


def test_validate_accepts_consistent_direction_aliases() -> None:
    plan = _plan(
        "  primary_metric: f1\n"
        "  direction: maximize\n"
        "  higher_is_better: true\n"
    )
    assert validate_metric_definition(plan) == []


def test_validate_rejects_non_numeric_baseline_or_canary() -> None:
    plan = _plan(
        "  primary_metric: f1\n  direction: maximize\n  baseline: low\n"
    )
    assert any("baseline" in error for error in validate_metric_definition(plan))


# ------------------------------------------------------- Stage 11 expectation


def test_expectation_uses_metric_definition_primary_direction_and_values() -> None:
    plan = _plan(
        "  name: descriptive F1\n"
        "  primary_metric: f1\n"
        "  direction: minimize\n"
        "  baseline: 0.42\n"
        "  canary: 0.91\n"
    )
    expectation = parse_metric_expectation(plan)
    assert expectation["metric"] == "f1"
    assert expectation["direction"] == "lower"
    assert expectation["baseline"] == 0.42
    assert expectation["canary"] == 0.91
    assert expectation["expected_conditions"] == 3


def test_expectation_invalid_primary_metric_does_not_fallback(caplog: pytest.LogCaptureFixture) -> None:
    plan = _plan("  primary_metric: recall\n  direction: maximize\n")
    with caplog.at_level(logging.WARNING):
        expectation = parse_metric_expectation(plan)
    assert expectation["metric"] is None
    assert any("primary_metric" in record.getMessage() for record in caplog.records)


def test_expectation_ignores_unrelated_nested_mappings() -> None:
    plan = (
        "title: demo\n"
        "notes:\n"
        "  primary_metric: stray\n"
        "  direction: minimize\n"
        "  baseline: 99\n"
        "metrics:\n"
        "  - accuracy\n"
        "  - f1\n"
        "metric_definition:\n"
        "  primary_metric: f1\n"
        "  direction: maximize\n"
        "  baseline: 0.4\n"
        "baselines:\n  - b1\n"
        "proposed_methods:\n  - p1\n"
        "ablations:\n  - a1\n"
    )
    expectation = parse_metric_expectation(plan)
    assert expectation["metric"] == "f1"
    assert expectation["direction"] == "higher"
    assert expectation["baseline"] == 0.4


def test_expectation_metric_definition_overrides_legacy_top_level_conflict() -> None:
    plan = (
        "title: demo\n"
        "higher_is_better: false\n"
        "metrics:\n  - accuracy\n  - f1\n"
        "metric_definition:\n"
        "  primary_metric: f1\n"
        "  direction: maximize\n"
        "baselines:\n  - b1\n"
    )
    expectation = parse_metric_expectation(plan)
    assert expectation["metric"] == "f1"
    assert expectation["direction"] == "higher"


# ---------------------------------------------------------- Stage 12 resolution


def _stage12_config(tmp_path: Path) -> RCConfig:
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
                "on_stage_start": False,
                "on_stage_fail": False,
                "on_gate_required": False,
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
            "experiment": {
                "mode": "sandbox",
                "metric_key": "config_metric",
                "metric_direction": "minimize",
            },
        },
        project_root=tmp_path,
        check_paths=False,
    )


def test_stage12_resolution_uses_primary_metric_and_direction_from_plan(tmp_path: Path) -> None:
    run_dir = tmp_path / "run"
    stage9 = run_dir / "stage-09"
    stage9.mkdir(parents=True)
    (stage9 / "exp_plan.yaml").write_text(
        _plan(
            "  primary_metric: f1\n"
            "  direction: maximize\n",
        ),
        encoding="utf-8",
    )
    config = _stage12_config(tmp_path)
    resolution = resolve_contract_metric(run_dir, config)
    assert resolution.key == "f1"
    assert resolution.source == "exp_plan"
    direction, source = resolve_contract_direction(run_dir, config)
    assert (direction, source) == ("maximize", "exp_plan")


def test_stage12_plan_metric_ignores_invalid_primary_metric(tmp_path: Path) -> None:
    run_dir = tmp_path / "run"
    stage9 = run_dir / "stage-09"
    stage9.mkdir(parents=True)
    (stage9 / "exp_plan.yaml").write_text(
        _plan("  primary_metric: recall\n  direction: maximize\n"),
        encoding="utf-8",
    )
    resolution = resolve_contract_metric(run_dir, _stage12_config(tmp_path))
    # No silent metrics[0] fallback: falls through to expectation (None) then config.
    assert resolution.key == "config_metric"
    assert resolution.source == "config"


# ------------------------------------------------------------ condition helper


def test_condition_set_equivalence_with_identifiability_plan_conditions() -> None:
    from researchclaw.pipeline.identifiability import plan_conditions

    plan = _plan(
        "  primary_metric: f1\n  direction: maximize\n",
        metrics="  - f1\n",
    )
    plan = plan.replace(
        "  - baseline_a\n",
        "  - baseline_a\n  - ' baseline_a '\n  - {condition_ref: proposed_dict}\n",
    )
    expected = parse_metric_expectation(plan)["expected_conditions"]
    uniq = {name for name in plan_conditions(plan) if name}
    assert len(uniq) == expected == 4


# --------------------------------------------------------- Stage 09 pause gate


def _stage09_config(tmp_path: Path) -> RCConfig:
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
                "on_stage_start": False,
                "on_stage_fail": False,
                "on_gate_required": False,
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
            "experiment": {"mode": "sandbox"},
        },
        project_root=tmp_path,
        check_paths=False,
    )


class _ScriptedLLM:
    def __init__(self, content: str) -> None:
        self.content = content

    def chat(self, messages: list[dict[str, str]], **kwargs: Any):
        from researchclaw.llm.client import LLMResponse

        return LLMResponse(content=self.content, model="fake-model")


def test_stage09_pauses_on_invalid_metric_definition(tmp_path: Path) -> None:
    from researchclaw.adapters import AdapterBundle
    from researchclaw.pipeline.stage_impls import _experiment_design as ed

    run_dir = tmp_path / "run"
    stage_dir = run_dir / "stage-09"
    stage_dir.mkdir(parents=True)
    prior = run_dir / "stage-08"
    prior.mkdir(parents=True)
    (prior / "hypotheses.md").write_text("# Hypotheses\nH1: x beats y.\n", encoding="utf-8")
    plan = (
        "objectives:\n  - detect\n"
        "datasets:\n  - synthetic\n"
        "baselines:\n  - arima\n"
        "proposed_methods:\n  - proposed\n"
        "ablations:\n  - ablation_a\n"
        "metrics:\n  - f1\n"
        "controls:\n"
        "  positive:\n    condition_ref: proposed\n"
        "  negative:\n    condition_ref: ablation_a\n"
        "ground_truth:\n  definition: labels\n  ambiguity_rule: +-3\n"
        "metric_definition:\n"
        "  primary_metric: recall\n"
        "  direction: maximize\n"
        "power:\n  seeds: 5\n"
    )
    result = ed._execute_experiment_design(
        stage_dir,
        run_dir,
        _stage09_config(tmp_path),
        AdapterBundle(),
        llm=_ScriptedLLM(plan),
    )
    assert result.status is StageStatus.PAUSED
    assert result.decision == "metric_contract_invalid"
    assert "E_METRIC_CONTRACT_INVALID" in (result.error or "")
    meta = json.loads((stage_dir / "plan_meta.json").read_text(encoding="utf-8"))
    assert meta["outcome"] == "metric_contract_invalid"


@pytest.mark.parametrize("domain", ["ml", "hep_ph", "biology_metabolic"])
def test_experiment_design_prompt_declares_metric_definition(domain: str) -> None:
    from researchclaw.prompts import PromptManager

    prompt = PromptManager(domain=domain).for_stage("experiment_design").user
    assert "metric_definition" in prompt
    assert "primary_metric" in prompt
    assert "maximize" in prompt and "minimize" in prompt

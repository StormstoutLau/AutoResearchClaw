"""P-332 / B-38 M2-A: upstream metric contract.

The p327 failure had a syntactically valid but semantically empty metric
(``primary_metric``).  Option A requires a real metric before code generation:
config rejects malformed keys, the Stage 9 plan must declare metrics, the plan
graph never invents one, and the blueprint is stamped with the authoritative
metric so the entrypoint and evidence agree.
"""

from __future__ import annotations

import pytest

from researchclaw.config import ExperimentConfig
from researchclaw.pipeline.codegen_evidence import ensure_metric_declaration
from researchclaw.pipeline.stage_impls._code_generation import _plan_metric
from researchclaw.pipeline.stage_impls._experiment_design import _metric_contract_gap
from researchclaw.plan import add_experiment_nodes, build_initial_plan


def _base_plan() -> dict:
    return build_initial_plan(
        topic="metric contract",
        goal_text="# Goal\nValidate the metric contract.",
        problem_tree="# Problem\n\n## Sub-questions\n1. Does it work?",
        run_budget_usd=1.0,
        domains=["ml"],
    )


# ---------------------------------------------------------------------------
# A-1: config boundary validation
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("value", ["", "   ", "accuracy | higher", "a b", "metric;key"])
def test_config_rejects_malformed_metric_key(value: str) -> None:
    with pytest.raises(ValueError, match="metric_key"):
        ExperimentConfig(metric_key=value)


@pytest.mark.parametrize(
    "value", ["accuracy", "exclusion_95cl", "auroc_delta", "hit@k", "ndcg@10"],
)
def test_config_accepts_canonical_metric_keys(value: str) -> None:
    assert ExperimentConfig(metric_key=value).metric_key == value


# ---------------------------------------------------------------------------
# A-2: Stage 9 plan must carry a real metric
# ---------------------------------------------------------------------------

def test_metric_contract_gap_reports_missing_metrics() -> None:
    assert _metric_contract_gap({}) == "metrics_missing"


def test_metric_contract_gap_reports_placeholder() -> None:
    assert _metric_contract_gap({"metrics": ["primary_metric"]}) == "metrics_placeholder"


def test_metric_contract_gap_accepts_real_metric() -> None:
    assert _metric_contract_gap({"metrics": ["auroc"]}) == ""
    assert _metric_contract_gap({"metrics": [{"name": "auroc"}]}) == ""


# ---------------------------------------------------------------------------
# A-3: plan graph never invents a metric
# ---------------------------------------------------------------------------

def test_add_experiment_nodes_requires_metrics() -> None:
    with pytest.raises(ValueError, match="metrics"):
        add_experiment_nodes(
            _base_plan(),
            {"proposed_methods": ["M"], "baselines": ["B"], "datasets": ["D"]},
        )


def test_add_experiment_nodes_uses_declared_metric() -> None:
    plan = add_experiment_nodes(
        _base_plan(),
        {
            "proposed_methods": ["M"],
            "baselines": ["B"],
            "datasets": ["D"],
            "metrics": ["auroc"],
        },
    )
    experiment = next(n for n in plan["nodes"] if n["type"] == "experiment")
    assert experiment["metric"] == "auroc"


# ---------------------------------------------------------------------------
# A-4: Stage 10 reads the plan metric and rejects placeholders
# ---------------------------------------------------------------------------

def test_plan_metric_reads_first_real_metric() -> None:
    yaml_text = "metrics:\n  - auroc\n  - f1\n"
    assert _plan_metric(yaml_text) == "auroc"


def test_plan_metric_reads_mapping_shape() -> None:
    yaml_text = "metrics:\n  - name: auroc\n    direction: maximize\n"
    assert _plan_metric(yaml_text) == "auroc"


def test_plan_metric_ignores_placeholder() -> None:
    assert _plan_metric("metrics:\n  - primary_metric\n") == ""


def test_plan_metric_handles_bad_yaml() -> None:
    assert _plan_metric("metrics: [") == ""


# ---------------------------------------------------------------------------
# A-5: blueprint is stamped with the authoritative metric
# ---------------------------------------------------------------------------

def test_blueprint_metric_is_injected() -> None:
    blueprint = {"files": [{"name": "main.py"}]}

    assert ensure_metric_declaration(blueprint, "auroc") is True
    assert blueprint["metric"] == "auroc"


def test_blueprint_placeholder_is_overridden() -> None:
    blueprint = {"metric": "primary_metric", "files": [{"name": "main.py"}]}

    assert ensure_metric_declaration(blueprint, "auroc") is True
    assert blueprint["metric"] == "auroc"


def test_blueprint_matching_metric_is_untouched() -> None:
    blueprint = {"metric": "auroc", "files": [{"name": "main.py"}]}

    assert ensure_metric_declaration(blueprint, "auroc") is False
    assert blueprint["metric"] == "auroc"

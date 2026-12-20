"""P-374: Stage 09 plan recovery — truncation budget + strict retry schema."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml

from researchclaw.config import RCConfig
from researchclaw.pipeline.stage_impls._experiment_design import (
    _strict_yaml_retry_prompt,
    identifiability_gaps,
)
from researchclaw.prompts import PromptManager

_COMPLETE_PLAN_YAML = """\
objectives:
  - detect change points
datasets:
  - synthetic
baselines:
  - arima
proposed_methods:
  - proposed
ablations:
  - ablation_a
metrics:
  - f1
controls:
  positive:
    condition_ref: proposed
    expected_direction: increase
  negative:
    condition_ref: ablation_a
    expected_direction: no_effect
ground_truth:
  definition: annotated change points
  ambiguity_rule: +-3 rows
metric_definition:
  name: f1
  tolerance: 8
power:
  seeds: 5
"""


def _config(tmp_path: Path) -> RCConfig:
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
            "experiment": {"mode": "sandbox"},
        },
        project_root=tmp_path,
        check_paths=False,
    )


class _ScriptedLLM:
    """Return scripted replies in order; repeat the last one for extra calls."""

    def __init__(self, replies: list[str]) -> None:
        self.replies = list(replies)
        self.calls: list[dict[str, Any]] = []

    def chat(self, messages: list[dict[str, str]], **kwargs: Any):
        from researchclaw.llm.client import LLMResponse

        self.calls.append({"messages": messages, "kwargs": dict(kwargs)})
        content = self.replies[min(len(self.calls) - 1, len(self.replies) - 1)]
        return LLMResponse(content=content, model="fake-model")


def _run_stage9(tmp_path: Path, llm: _ScriptedLLM):
    from researchclaw.adapters import AdapterBundle
    from researchclaw.pipeline.stage_impls import _experiment_design as ed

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
    result = ed._execute_experiment_design(
        stage_dir, run_dir, _config(tmp_path), AdapterBundle(), llm=llm,
    )
    return result, stage_dir


# ---------------------------------------------------------------- prompt budget


@pytest.mark.parametrize("domain", ["ml", "hep_ph", "biology_metabolic"])
def test_experiment_design_prompt_declares_16384_budget(domain: str) -> None:
    """P-401: Stage 09 plan prompt now declares 16384 (was 8192; C station truncated)."""
    pm = PromptManager(domain=domain)
    assert pm.max_tokens("experiment_design") == 16384


def test_primary_stage9_call_uses_the_prompt_budget(tmp_path: Path) -> None:
    llm = _ScriptedLLM([_COMPLETE_PLAN_YAML])
    result, _stage_dir = _run_stage9(tmp_path, llm)
    assert llm.calls[0]["kwargs"].get("max_tokens") == 16384
    assert result.status.value == "done"


# ---------------------------------------------------------------- strict retry


def test_strict_retry_prompt_asks_for_the_identifiability_keys() -> None:
    prompt = _strict_yaml_retry_prompt("change point detection")
    for key in ("controls", "ground_truth", "metric_definition", "power"):
        assert key in prompt
    assert "condition_ref" in prompt
    assert "ambiguity_rule" in prompt


def test_strict_retry_plan_satisfies_the_stage9_gate(tmp_path: Path) -> None:
    """Field failure (2026-12-16): unparseable reply -> retry skeleton lacked
    controls -> U-1 paused.  The retry now asks for the identifiability block
    and gets the same 8192 budget."""
    llm = _ScriptedLLM(["not yaml at all — just prose", _COMPLETE_PLAN_YAML])
    result, stage_dir = _run_stage9(tmp_path, llm)

    assert len(llm.calls) >= 2
    retry_prompt = llm.calls[1]["messages"][0]["content"]
    for key in ("controls", "ground_truth", "metric_definition", "power"):
        assert key in retry_prompt
    assert llm.calls[1]["kwargs"].get("max_tokens") == 16384

    assert result.status.value == "done"
    plan = yaml.safe_load(
        (stage_dir / "exp_plan.yaml").read_text(encoding="utf-8")
    )
    assert identifiability_gaps(plan) == ([], [])
    meta = __import__("json").loads(
        (stage_dir / "plan_meta.json").read_text(encoding="utf-8")
    )
    assert meta["outcome"] == "ok"

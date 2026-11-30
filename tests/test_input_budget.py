"""P-240 (W-3): prompt/file budgets derive from the model's context length."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from researchclaw.config import CodeAgentConfig
from researchclaw.llm.limits import ModelLimits, UNKNOWN_LIMITS
from researchclaw.pipeline.code_agent import CodeAgent


class _PM:
    def sub_prompt(self, name, **kwargs):  # noqa: ANN001, ANN003
        return SimpleNamespace(system="sys", user="prompt", version="test")

    def system(self, name):  # noqa: ANN001
        return "sys"


def _agent(tmp_path: Path, limits: ModelLimits) -> CodeAgent:
    return CodeAgent(
        llm=SimpleNamespace(limits=limits),
        prompts=_PM(),
        config=CodeAgentConfig(review_max_rounds=0, hard_validation=False),
        stage_dir=tmp_path,
    )


class TestPromptBudget:
    def test_one_million_window_gets_the_250k_cap(self, tmp_path: Path) -> None:
        agent = _agent(tmp_path, ModelLimits(1_048_576, 65_536, 8_192))
        assert agent._prompt_budget_chars() == 750_000
        assert agent._files_budget_chars() == 300_000

    def test_small_window_scales_down(self, tmp_path: Path) -> None:
        agent = _agent(tmp_path, ModelLimits(100_000, 32_768, 8_192))
        assert agent._prompt_budget_chars() == 75_000
        # Files keep the historical floor so a small model is not starved.
        assert agent._files_budget_chars() == 60_000

    def test_unknown_endpoint_keeps_the_legacy_cap(self, tmp_path: Path) -> None:
        agent = _agent(tmp_path, UNKNOWN_LIMITS)
        assert agent._prompt_budget_chars() == 140_000
        assert agent._files_budget_chars() == 60_000

    def test_client_without_limits_attribute_is_tolerated(
        self, tmp_path: Path,
    ) -> None:
        agent = CodeAgent(
            llm=SimpleNamespace(),
            prompts=_PM(),
            config=CodeAgentConfig(review_max_rounds=0, hard_validation=False),
            stage_dir=tmp_path,
        )
        assert agent._prompt_budget_chars() == 140_000

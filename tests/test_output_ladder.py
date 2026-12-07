"""P-240 (W-2): output ladder follows the endpoint's advertised cap."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from researchclaw.config import CodeAgentConfig
from researchclaw.llm.limits import ModelLimits, UNKNOWN_LIMITS
from researchclaw.pipeline.code_agent import CodeAgent

BP_YAML = """```yaml
files:
  - name: config.py
    generation_order: 1
    max_lines: 80
primary_metric: auroc_delta
```
"""


class _PM:
    def sub_prompt(self, name, **kwargs):  # noqa: ANN001, ANN003
        return SimpleNamespace(system="sys", user="prompt", version="test")

    def system(self, name):  # noqa: ANN001
        return "sys"


def _agent(tmp_path: Path, limits: ModelLimits) -> CodeAgent:
    return CodeAgent(
        llm=SimpleNamespace(limits=limits),
        prompts=_PM(),
        config=CodeAgentConfig(
            review_max_rounds=0, hard_validation=False,
            exec_fix_max_iterations=0,
        ),
        stage_dir=tmp_path,
    )


def _truncated() -> SimpleNamespace:
    return SimpleNamespace(
        content="partial", truncated=True, finish_reason="length", model="fake",
    )


class TestChatLadder:
    def test_escalates_to_the_advertised_cap(
        self, tmp_path: Path, monkeypatch,
    ) -> None:
        agent = _agent(tmp_path, ModelLimits(1_048_576, 65_536, 8_192))
        seen: list[int] = []

        def fake_chat(system, user, max_tokens=8192, extra_body=None):  # noqa: ANN001
            seen.append(max_tokens)
            return _truncated()

        monkeypatch.setattr(agent, "_chat", fake_chat)
        _resp, budget = agent._chat_with_ladder("s", "u")

        assert seen == [8_192, 32_768, 65_536]
        assert budget == 65_536

    def test_unknown_endpoint_keeps_two_rungs(
        self, tmp_path: Path, monkeypatch,
    ) -> None:
        agent = _agent(tmp_path, UNKNOWN_LIMITS)
        seen: list[int] = []

        def fake_chat(system, user, max_tokens=8192, extra_body=None):  # noqa: ANN001
            seen.append(max_tokens)
            return _truncated()

        monkeypatch.setattr(agent, "_chat", fake_chat)
        _resp, budget = agent._chat_with_ladder("s", "u")

        assert seen == [8_192, 32_768]
        assert budget == 32_768

    def test_stop_is_not_escalated(
        self, tmp_path: Path, monkeypatch,
    ) -> None:
        agent = _agent(tmp_path, ModelLimits(1_048_576, 65_536, 8_192))
        seen: list[int] = []

        def fake_chat(system, user, max_tokens=8192, extra_body=None):  # noqa: ANN001
            seen.append(max_tokens)
            return SimpleNamespace(
                content="ok", truncated=False, finish_reason="stop", model="fake",
            )

        monkeypatch.setattr(agent, "_chat", fake_chat)
        _resp, budget = agent._chat_with_ladder("s", "u")

        assert seen == [8_192]
        assert budget == 8_192

    def test_thinking_payload_is_forwarded_on_every_rung(
        self, tmp_path: Path, monkeypatch,
    ) -> None:
        agent = _agent(tmp_path, ModelLimits(1_048_576, 65_536, 8_192))
        seen: list[dict] = []

        def fake_chat(system, user, max_tokens=8192, extra_body=None):  # noqa: ANN001
            seen.append({"max_tokens": max_tokens, "extra_body": extra_body})
            return _truncated()

        monkeypatch.setattr(agent, "_chat", fake_chat)
        agent._chat_with_ladder("s", "u", extra_body={"reasoning_effort": "low"})

        assert all(
            call["extra_body"] == {"reasoning_effort": "low"} for call in seen
        )


class TestBlueprintWiring:
    def test_blueprint_escalates_to_65536(
        self, tmp_path: Path, monkeypatch,
    ) -> None:
        agent = _agent(tmp_path, ModelLimits(1_048_576, 65_536, 8_192))
        replies = [_truncated(), _truncated(), SimpleNamespace(
            content=BP_YAML, truncated=False, finish_reason="stop", model="fake",
        )]
        seen: list[int] = []

        def fake_chat(system, user, max_tokens=8192, extra_body=None):  # noqa: ANN001
            seen.append(max_tokens)
            return replies[min(len(seen) - 1, len(replies) - 1)]

        monkeypatch.setattr(agent, "_chat", fake_chat)
        _spec, blueprint = agent._phase1_blueprint("topic", "plan", "auroc_delta")

        # P-314: after the ladder escalated, one compact-blueprint retry runs
        # at the top budget.
        assert seen == [8_192, 32_768, 65_536, 65_536]
        assert agent._codegen_diag.get("blueprint_compact_retry") == "applied"
        assert blueprint is not None
        assert [f["name"] for f in blueprint["files"]] == ["config.py"]

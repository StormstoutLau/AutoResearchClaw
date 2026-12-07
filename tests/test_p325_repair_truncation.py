"""P-325: per-file static repair continues truncated replies."""

from __future__ import annotations

import ast
import inspect
import textwrap
from types import SimpleNamespace

from researchclaw.pipeline.stage_impls import _code_generation
from researchclaw.pipeline.stage_impls._code_generation import (
    _FILE_REPAIR_MAX_TOKENS,
    _request_file_repair,
)


def _resp(content: str, *, truncated: bool = False) -> SimpleNamespace:
    return SimpleNamespace(
        content=content,
        truncated=truncated,
        finish_reason="length" if truncated else "stop",
        model="m",
        prompt_tokens=0,
        completion_tokens=0,
        total_tokens=0,
    )


class _Prompt:
    system = "sys"
    user = "usr"


def test_file_repair_budget_matches_symbol_path() -> None:
    assert _FILE_REPAIR_MAX_TOKENS >= 16384


def test_truncated_file_repair_is_continued(monkeypatch) -> None:  # noqa: ANN001
    calls: list[tuple] = []

    def fake_chat(llm, system, user, **kwargs):  # noqa: ANN001, ANN003
        calls.append(("chat", kwargs["max_tokens"], system, user))
        return _resp(
            "```python\ndef get_dataset(config):\n", truncated=True,
        )

    def fake_continuation(llm, system, prompt, partial, **kwargs):  # noqa: ANN001, ANN003
        calls.append(("cont", kwargs["max_tokens"], partial))
        return _resp("    return {'X': [[1.0]]}\n```\n")

    monkeypatch.setattr(_code_generation, "_chat_with_prompt", fake_chat)
    monkeypatch.setattr(
        _code_generation, "_chat_continuation", fake_continuation,
    )

    resp = _request_file_repair(object(), _Prompt())

    assert calls[0] == ("chat", _FILE_REPAIR_MAX_TOKENS, "sys", "usr")
    assert calls[1][0] == "cont"
    assert calls[1][1] == 32768
    assert "def get_dataset" in calls[1][2]
    assert not resp.truncated
    assert "return {'X'" in resp.content


def test_continuation_that_stays_truncated_is_still_rejected(
    monkeypatch,  # noqa: ANN001
) -> None:
    def fake_chat(llm, system, user, **kwargs):  # noqa: ANN001, ANN003
        return _resp("```python\ndef get_dataset(config):\n", truncated=True)

    def fake_continuation(llm, system, prompt, partial, **kwargs):  # noqa: ANN001, ANN003
        return _resp("    return {", truncated=True)

    monkeypatch.setattr(_code_generation, "_chat_with_prompt", fake_chat)
    monkeypatch.setattr(
        _code_generation, "_chat_continuation", fake_continuation,
    )

    resp = _request_file_repair(object(), _Prompt())

    assert resp.truncated is True
    assert resp.finish_reason == "length"


def test_static_repair_call_site_uses_the_helper() -> None:
    source = inspect.getsource(
        _code_generation._execute_code_generation_impl,
    )
    tree = ast.parse(textwrap.dedent(source))
    called = {
        node.func.id
        for node in ast.walk(tree)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
    }

    assert "_request_file_repair" in called

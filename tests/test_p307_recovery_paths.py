"""P-307: recovery paths for rejected entrypoints and large symbol repairs."""

from __future__ import annotations

from types import SimpleNamespace

from researchclaw.pipeline.entrypoint_contract import entrypoint_issues
from researchclaw.pipeline.stage_impls._code_generation import (
    _entrypoint_recovery_candidates,
    _symbol_names,
    _symbol_slice_repair,
)


class _FakePM:
    def system(self, _name: str) -> str:
        return "system"


class _FakeLLM:
    def __init__(self, replies: list[str]) -> None:
        self.replies = list(replies)
        self.calls = 0

    def chat(self, _messages=None, **_kwargs):
        self.calls += 1
        content = self.replies.pop(0) if self.replies else ""
        return SimpleNamespace(
            content=content,
            truncated=False,
            finish_reason="stop",
            model="fake",
            prompt_tokens=0,
            completion_tokens=0,
            total_tokens=0,
        )


def test_recovery_patches_previous_entrypoint() -> None:
    files = {
        "main.py": 'def main():\n    print("METRIC_DEF: acc=0.5")\n',
        "models.py": "class Model:\n    pass\n",
    }
    candidates = _entrypoint_recovery_candidates(files, "acc")
    assert candidates
    label, code = candidates[0]
    assert label == "patched previous"
    assert entrypoint_issues(code) == []


def test_recovery_synthesizes_from_module_entry() -> None:
    files = {
        "main.py": "import os\n",
        "train.py": 'def run():\n    print("METRIC_DEF: acc=0.5")\n',
    }
    candidates = _entrypoint_recovery_candidates(files, "acc")
    labels = [label for label, _ in candidates]
    assert "synthesized driver" in labels
    driver = dict(candidates)["synthesized driver"]
    assert entrypoint_issues(driver) == []


def test_symbol_names_parses_violation_rows() -> None:
    assert _symbol_names([
        "missing symbol Foo",
        "missing symbol `bar_baz`",
        "no identifier here",
    ]) == ["Foo", "bar_baz"]


def test_symbol_slice_repair_appends_definition() -> None:
    source = "import math\n\n\ndef existing():\n    return 1\n"
    llm = _FakeLLM([
        "Here you go:\n```python\nclass MissingModel:\n    def fit(self):\n        return math.pi\n```\n",
    ])
    merged = _symbol_slice_repair(
        "models.py", source, ["MissingModel"], llm=llm, pm=_FakePM(),
    )
    assert merged is not None
    assert "class MissingModel" in merged
    assert merged.startswith(source.rstrip())
    compile(merged, "models.py", "exec")


def test_symbol_slice_repair_rejects_wrong_definition() -> None:
    llm = _FakeLLM(["```python\ndef something_else():\n    return 1\n```"])
    merged = _symbol_slice_repair(
        "models.py", "x = 1\n", ["MissingModel"], llm=llm, pm=_FakePM(),
    )
    assert merged is None

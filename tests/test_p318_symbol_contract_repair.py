"""P-318: repair mixed contract violations (missing names + signatures).

P-314's symbol-only round only appended missing definitions, so `models.py`
with three missing constants plus one signature mismatch could never satisfy
the contract.  The repair now replaces existing definitions in place.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from researchclaw.config import CodeAgentConfig
from researchclaw.pipeline.code_agent import CodeAgent


class _PM:
    def sub_prompt(self, name, **kwargs):  # noqa: ANN001, ANN003
        return SimpleNamespace(system="sys", user="prompt", version="test")

    def system(self, name):  # noqa: ANN001
        return "sys"


def _agent(tmp_path: Path) -> CodeAgent:
    return CodeAgent(
        llm=None,
        prompts=_PM(),
        config=CodeAgentConfig(
            review_max_rounds=0, hard_validation=False, exec_fix_max_iterations=0,
        ),
        stage_dir=tmp_path,
    )


def _resp(content: str) -> SimpleNamespace:
    return SimpleNamespace(
        content=content, truncated=False, finish_reason="stop", model="fake",
    )


def test_replaces_wrong_signature(tmp_path: Path) -> None:
    agent = _agent(tmp_path)
    base = "def train_model(model, X):\n    return model\n"
    snippet = "```python\ndef train_model(config, dataset):\n    return config\n```"
    agent._chat = lambda *a, **k: _resp(snippet)  # type: ignore[assignment]

    merged = agent._symbol_only_repair(
        file_name="models.py",
        base=base,
        missing=[],
        system="sys",
        budget=8192,
        violations=[
            "train_model signature (model, X) does not match blueprint "
            "(config, dataset): first parameter is 'model', expected a config"
        ],
    )

    assert "def train_model(config, dataset):" in merged
    assert "def train_model(model, X):" not in merged
    assert merged.count("def train_model") == 1


def test_appends_missing_constant(tmp_path: Path) -> None:
    agent = _agent(tmp_path)
    base = "def helper():\n    return 1\n"
    agent._chat = lambda *a, **k: _resp(  # type: ignore[assignment]
        "```python\nDEFAULT_LR = 0.001\n```"
    )

    merged = agent._symbol_only_repair(
        file_name="models.py",
        base=base,
        missing=["DEFAULT_LR"],
        system="sys",
        budget=8192,
        violations=["missing symbol DEFAULT_LR"],
    )

    assert "DEFAULT_LR = 0.001" in merged
    assert "def helper():" in merged


def test_mixed_violations_apply_both(tmp_path: Path) -> None:
    agent = _agent(tmp_path)
    base = "def train_model(model, X):\n    return model\n"
    snippet = (
        "```python\n"
        "DEFAULT_LR = 0.001\n\n"
        "def train_model(config, dataset):\n"
        "    return config\n"
        "```"
    )
    agent._chat = lambda *a, **k: _resp(snippet)  # type: ignore[assignment]

    merged = agent._symbol_only_repair(
        file_name="models.py",
        base=base,
        missing=["DEFAULT_LR"],
        system="sys",
        budget=8192,
        violations=[
            "missing symbol DEFAULT_LR",
            "train_model signature (model, X) does not match blueprint "
            "(config, dataset): first parameter is 'model', expected a config",
        ],
    )

    assert "DEFAULT_LR = 0.001" in merged
    assert "def train_model(config, dataset):" in merged
    assert "def train_model(model, X):" not in merged


def test_no_actionable_names_skips_model(tmp_path: Path) -> None:
    agent = _agent(tmp_path)
    agent._chat = lambda *a, **k: pytest.fail("must not call the model")  # type: ignore[assignment]

    assert agent._symbol_only_repair(
        file_name="models.py",
        base="X = 1\n",
        missing=[],
        system="sys",
        budget=8192,
        violations=["call passes 3 positional argument(s)"],
    ) == ""


def test_snippet_missing_requested_name_is_rejected(tmp_path: Path) -> None:
    agent = _agent(tmp_path)
    agent._chat = lambda *a, **k: _resp(  # type: ignore[assignment]
        "```python\nOTHER = 1\n```"
    )

    assert agent._symbol_only_repair(
        file_name="models.py",
        base="X = 1\n",
        missing=["DEFAULT_LR"],
        system="sys",
        budget=8192,
        violations=["missing symbol DEFAULT_LR"],
    ) == ""


def test_decorated_definition_is_replaced_with_decorator(tmp_path: Path) -> None:
    agent = _agent(tmp_path)
    base = "@staticmethod\ndef compute(x):\n    return x\n"
    snippet = (
        "```python\n@staticmethod\n"
        "def compute(x, y):\n    return x + y\n```"
    )
    agent._chat = lambda *a, **k: _resp(snippet)  # type: ignore[assignment]

    merged = agent._symbol_only_repair(
        file_name="models.py",
        base=base,
        missing=[],
        system="sys",
        budget=8192,
        violations=[
            "compute signature (x) does not match blueprint (x, y): "
            "accepts 1 positional parameter(s), blueprint declares 2",
        ],
    )

    assert merged.count("@staticmethod") == 1
    assert "def compute(x, y):" in merged
    assert "def compute(x):" not in merged


def test_unparseable_base_returns_empty(tmp_path: Path) -> None:
    agent = _agent(tmp_path)
    agent._chat = lambda *a, **k: _resp(  # type: ignore[assignment]
        "```python\nDEFAULT_LR = 0.001\n```"
    )

    assert agent._symbol_only_repair(
        file_name="models.py",
        base="def broken(:\n",
        missing=["DEFAULT_LR"],
        system="sys",
        budget=8192,
        violations=["missing symbol DEFAULT_LR"],
    ) == ""

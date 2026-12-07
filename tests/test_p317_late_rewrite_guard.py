"""P-317: a late rewrite must not regress syntax or the symbol contract.

p316's review loop replaced data.py with a file that failed to parse and lost
seven declared symbols, which blocked the stage.  The guard keeps the previous
file whenever the rewrite is strictly worse.
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import yaml

from researchclaw.config import CodeAgentConfig
from researchclaw.pipeline.code_agent import CodeAgent

OLD_DATA = """def get_dataset(config):
    return {"X": [[1.0]], "y_next": [1.0]}
"""


class _PM:
    def sub_prompt(self, name, **kwargs):  # noqa: ANN001, ANN003
        return SimpleNamespace(system="sys", user="prompt", version="test")

    def system(self, name):  # noqa: ANN001
        return "sys"


def _agent(tmp_path: Path, *, with_blueprint: bool = True) -> CodeAgent:
    if with_blueprint:
        (tmp_path / "architecture_spec.yaml").write_text(
            yaml.safe_dump({
                "files": [{
                    "name": "data.py",
                    "generation_order": 1,
                    "functions": [{
                        "name": "get_dataset",
                        "signature": "(config) -> dict",
                    }],
                }],
            }),
            encoding="utf-8",
        )
    return CodeAgent(
        llm=None,
        prompts=_PM(),
        config=CodeAgentConfig(
            review_max_rounds=0, hard_validation=False, exec_fix_max_iterations=0,
        ),
        stage_dir=tmp_path,
    )


def test_syntax_regression_reverts_file(tmp_path: Path) -> None:
    agent = _agent(tmp_path)
    before = {"data.py": OLD_DATA}
    after = {"data.py": "def broken(:\n"}

    guarded = agent._guard_rewrites(before, after)

    assert guarded["data.py"] == OLD_DATA


def test_symbol_regression_reverts_file(tmp_path: Path) -> None:
    agent = _agent(tmp_path)
    before = {"data.py": OLD_DATA}
    after = {"data.py": "def other(config):\n    return {}\n"}

    guarded = agent._guard_rewrites(before, after)

    assert guarded["data.py"] == OLD_DATA


def test_clean_rewrite_is_accepted(tmp_path: Path) -> None:
    agent = _agent(tmp_path)
    new_code = """def get_dataset(config):
    return {"X": [[2.0]], "y_next": [2.0]}
"""
    guarded = agent._guard_rewrites({"data.py": OLD_DATA}, {"data.py": new_code})

    assert guarded["data.py"] == new_code


def test_without_blueprint_syntax_is_still_guarded(tmp_path: Path) -> None:
    agent = _agent(tmp_path, with_blueprint=False)
    guarded = agent._guard_rewrites(
        {"data.py": OLD_DATA}, {"data.py": "def broken(:\n"},
    )

    assert guarded["data.py"] == OLD_DATA


def test_new_file_is_kept(tmp_path: Path) -> None:
    agent = _agent(tmp_path)
    guarded = agent._guard_rewrites({}, {"extra.py": "X = 1\n"})

    assert guarded["extra.py"] == "X = 1\n"


def test_guard_writes_diagnostic(tmp_path: Path) -> None:
    agent = _agent(tmp_path)
    agent._guard_rewrites({"data.py": OLD_DATA}, {"data.py": "def broken(:\n"})

    payload = json.loads(
        (tmp_path / "late_rewrite_guard.json").read_text(encoding="utf-8")
    )
    entry = payload["rejected"]["data.py"]
    assert "syntax_regression" in entry["reasons"]
    assert entry["bytes_before"] == len(OLD_DATA)
    assert entry["bytes_after"] == len("def broken(:\n")


def test_identical_content_is_not_rejected(tmp_path: Path) -> None:
    agent = _agent(tmp_path)
    guarded = agent._guard_rewrites(
        {"data.py": OLD_DATA}, {"data.py": OLD_DATA},
    )

    assert guarded["data.py"] == OLD_DATA
    assert not (tmp_path / "late_rewrite_guard.json").exists()

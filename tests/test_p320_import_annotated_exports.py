"""P-320: cross-file import check must see annotated module exports.

`CONDITIONS: Dict[str, Dict] = {...}` is an ``ast.AnnAssign``; the old
exported-name collector only knew ``Assign``/``ClassDef``/``FunctionDef``,
so p318's `main.py` was flagged with a false ``ImportError``.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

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


def _main(import_line: str) -> str:
    return (
        f"from config import {import_line}\n"
        "\n"
        "\n"
        "def main() -> None:\n"
        "    print('ok')\n"
        "\n"
        "\n"
        "if __name__ == '__main__':\n"
        "    main()\n"
    )


def _critical(agent: CodeAgent, files: dict[str, str]) -> list[str]:
    critical, _ = agent._hard_validate(files)
    return critical


def test_annotated_assignment_counts_as_export(tmp_path: Path) -> None:
    files = {
        "config.py": 'CONDITIONS: dict[str, dict] = {"a": {}}\n',
        "main.py": _main("CONDITIONS"),
    }

    issues = _critical(_agent(tmp_path), files)

    assert not any("CONDITIONS" in issue for issue in issues), issues


def test_plain_assignment_still_counts_as_export(tmp_path: Path) -> None:
    files = {
        "config.py": "SEED = 7\n",
        "main.py": _main("SEED"),
    }

    issues = _critical(_agent(tmp_path), files)

    assert not any("SEED" in issue for issue in issues), issues


def test_async_function_counts_as_export(tmp_path: Path) -> None:
    files = {
        "config.py": "async def load() -> None:\n    return None\n",
        "main.py": _main("load"),
    }

    issues = _critical(_agent(tmp_path), files)

    assert not any("'load'" in issue for issue in issues), issues


def test_annotation_without_value_is_not_an_export(tmp_path: Path) -> None:
    # ``LIMIT: int`` does not bind ``LIMIT`` at module level.
    files = {
        "config.py": "LIMIT: int\n",
        "main.py": _main("LIMIT"),
    }

    issues = _critical(_agent(tmp_path), files)

    assert any(
        "LIMIT" in issue and "not defined in 'config.py'" in issue
        for issue in issues
    ), issues


def test_missing_name_is_still_flagged(tmp_path: Path) -> None:
    files = {
        "config.py": "SEED = 7\n",
        "main.py": _main("MISSING"),
    }

    issues = _critical(_agent(tmp_path), files)

    assert any(
        "MISSING" in issue and "not defined in 'config.py'" in issue
        for issue in issues
    ), issues

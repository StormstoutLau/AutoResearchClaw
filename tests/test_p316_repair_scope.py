"""P-316: critical-issue file scoping and repair-prompt blueprint source.

A scoping row is formatted ``[data.py:48]``.  The old extractor required
``.py]``, missed every such row and escalated repair to the whole project;
the p314 run then spent ~28 minutes per attempt rewriting seven files.
"""

from __future__ import annotations

import logging
from pathlib import Path
from types import SimpleNamespace

import yaml

from researchclaw.config import CodeAgentConfig
from researchclaw.pipeline import code_agent as ca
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


def test_critical_files_accepts_line_suffix() -> None:
    issues = [
        "[data.py:48] Variable 'X_raw' is assigned only inside an if-branch",
        "[main.py] Missing `if __name__ == \"__main__\":` block",
        "[experiment_harness.py:60] Variable 'condition_count' ...",
    ]
    assert CodeAgent._critical_files(issues) == [
        "data.py", "experiment_harness.py", "main.py",
    ]


def test_critical_files_ignores_unnamed_rows() -> None:
    assert CodeAgent._critical_files(["something went wrong"]) == []


def test_repair_targets_only_named_files(tmp_path: Path, monkeypatch) -> None:
    agent = _agent(tmp_path)
    files = {
        "config.py": "X = 1\n",
        "data.py": "Y = 2\n",
        "main.py": "Z = 3\n",
        "other.py": "W = 4\n",
    }
    seen: dict[str, set[str]] = {}

    def _fake_edits(files_arg, affected, large, issues_text, contract_ctx, blueprint, **kwargs):  # noqa: ANN001
        seen["affected"] = set(affected)
        return files_arg

    monkeypatch.setattr(agent, "_repair_by_edits", _fake_edits)
    monkeypatch.setattr(ca.patch_edit, "protocol_for", lambda code: "block_edit")

    agent._repair_critical_issues(
        files,
        ["[data.py:48] scoped row", "[main.py] entrypoint row"],
        "topic", "plan", "metric", "not: valid: yaml: [",
    )

    assert seen["affected"] == {"data.py", "main.py"}


def test_unscoped_rows_are_capped(tmp_path: Path, monkeypatch) -> None:
    agent = _agent(tmp_path)
    files = {f"f{i}.py": "X = 1\n" for i in range(7)}
    seen: dict[str, set[str]] = {}

    def _fake_edits(files_arg, affected, large, issues_text, contract_ctx, blueprint, **kwargs):  # noqa: ANN001
        seen["affected"] = set(affected)
        return files_arg

    monkeypatch.setattr(agent, "_repair_by_edits", _fake_edits)
    monkeypatch.setattr(ca.patch_edit, "protocol_for", lambda code: "block_edit")

    agent._repair_critical_issues(
        files, ["project-wide problem without a file"], "t", "p", "m", "",
    )

    assert seen["affected"] == {"f0.py", "f1.py", "f2.py"}


def test_repair_blueprint_prefers_canonical_yaml(tmp_path: Path) -> None:
    agent = _agent(tmp_path)
    canonical = {
        "files": [{
            "name": "main.py",
            "generation_order": 1,
            "functions": [{"name": "main", "signature": "() -> int"}],
        }],
    }
    (tmp_path / "architecture_spec.yaml").write_text(
        yaml.safe_dump(canonical), encoding="utf-8",
    )

    assert agent._load_repair_blueprint("garbage: [") == canonical


def test_repair_blueprint_falls_back_to_raw_yaml(tmp_path: Path) -> None:
    agent = _agent(tmp_path)
    spec = "files:\n  - name: main.py\n    generation_order: 1\n"

    blueprint = agent._load_repair_blueprint(spec)

    assert blueprint is not None
    assert blueprint["files"][0]["name"] == "main.py"


def test_parse_blueprint_logs_once_when_all_attempts_fail(
    tmp_path: Path, caplog,
) -> None:
    agent = _agent(tmp_path)
    with caplog.at_level(logging.INFO):
        assert agent._parse_blueprint("files: [\n  - name: x\n") is None

    errors = [
        record for record in caplog.records
        if "Blueprint YAML parse error" in record.getMessage()
    ]
    assert len(errors) == 1


def test_parse_blueprint_does_not_log_on_success(
    tmp_path: Path, caplog,
) -> None:
    agent = _agent(tmp_path)
    with caplog.at_level(logging.INFO):
        blueprint = agent._parse_blueprint(
            "files:\n  - name: main.py\n    generation_order: 1\n"
        )

    assert blueprint is not None
    assert not [
        record for record in caplog.records
        if "Blueprint YAML parse error" in record.getMessage()
    ]

"""P-314: standard static gate, symbol-only recovery and compact blueprint.

* ``static_gate`` wraps pylint and degrades when it is not installed.
* ``_symbol_only_repair`` asks only for the missing top-level definitions.
* ``_compact_blueprint_retry`` re-emits a truncated blueprint compactly.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from researchclaw.config import CodeAgentConfig
from researchclaw.experiment.validator import CodeValidation, ValidationIssue
from researchclaw.pipeline import static_gate as sg
from researchclaw.pipeline.code_agent import CodeAgent
from researchclaw.pipeline.stage_impls._code_generation import _with_static_issues


def _resp(content: str, *, truncated: bool = False) -> SimpleNamespace:
    return SimpleNamespace(
        content=content,
        truncated=truncated,
        finish_reason="length" if truncated else "stop",
        model="fake-model",
        total_tokens=0,
    )


class _FakePM:
    def sub_prompt(self, name, **kwargs):  # noqa: ANN001
        return SimpleNamespace(system="sys", user="user", version="test")

    def for_stage(self, *args, **kwargs):  # noqa: ANN002, ANN003
        return SimpleNamespace(system="sys", user="user", version="test")

    def system(self, name):  # noqa: ANN001
        return "sys"


def _agent(tmp_path: Path) -> CodeAgent:
    return CodeAgent(
        llm=None,
        prompts=_FakePM(),
        config=CodeAgentConfig(
            review_max_rounds=0, hard_validation=False, exec_fix_max_iterations=0,
        ),
        stage_dir=tmp_path,
    )


# ── static gate ──────────────────────────────────────────────────────────


def test_static_gate_without_python_files_is_clean() -> None:
    report = sg.run_static_gate({"notes.txt": "text"})
    assert report.available is True
    assert report.issues == []


def test_static_gate_degrades_when_pylint_missing(monkeypatch) -> None:
    monkeypatch.setitem(sys.modules, "pylint", None)
    report = sg.run_static_gate({"a.py": "X = 1\n"})
    assert report.available is False
    assert "pylint" in report.reason
    assert report.to_prompt_block() == ""


def test_static_gate_parses_pylint_json(monkeypatch) -> None:
    payload = json.dumps([
        {
            "path": "/tmp/rc-static-xyz/monitors.py",
            "line": 350,
            "symbol": "AdjointStateSensitivityMonitor._pressure",
            "message": "Method '__init__' of the parent class is not called",
            "message-id": "W0231",
        },
    ])
    monkeypatch.setattr(sg, "_pylint_available", lambda: True)
    monkeypatch.setattr(
        sg.subprocess, "run",
        lambda *a, **k: SimpleNamespace(stdout=payload, stderr="", returncode=4),
    )
    report = sg.run_static_gate({"monitors.py": "class A: pass\n"})
    assert report.available is True
    assert len(report.issues) == 1
    issue = report.issues[0]
    assert issue.file == "monitors.py"
    assert issue.check == "W0231"
    assert issue.line == 350
    assert report.for_file("monitors.py") == [issue]
    assert report.for_file("data.py") == []
    assert "W0231" in report.to_prompt_block()


def test_static_gate_degrades_on_unparseable_output(monkeypatch) -> None:
    monkeypatch.setattr(sg, "_pylint_available", lambda: True)
    monkeypatch.setattr(
        sg.subprocess, "run",
        lambda *a, **k: SimpleNamespace(stdout="not json", stderr="", returncode=2),
    )
    report = sg.run_static_gate({"a.py": "X = 1\n"})
    assert report.available is False
    assert "JSON" in report.reason


def test_static_gate_degrades_on_timeout(monkeypatch) -> None:
    def _boom(*args, **kwargs):  # noqa: ANN002, ANN003
        raise sg.subprocess.TimeoutExpired(cmd="pylint", timeout=1)

    monkeypatch.setattr(sg, "_pylint_available", lambda: True)
    monkeypatch.setattr(sg.subprocess, "run", _boom)
    report = sg.run_static_gate({"a.py": "X = 1\n"})
    assert report.available is False
    assert "pylint failed" in report.reason


def test_with_static_issues_keeps_category_static() -> None:
    base = CodeValidation(issues=[
        ValidationIssue(severity="warning", category="style", message="w"),
    ])
    assert _with_static_issues(base, []) is base
    merged = _with_static_issues(base, [
        sg.StaticIssue(
            file="a.py", line=7, symbol="A.run", message="undefined name",
            check="E0602",
        ),
    ])
    assert merged.ok is False
    static = [i for i in merged.issues if i.category == "static"]
    assert len(static) == 1
    assert static[0].severity == "error"
    assert static[0].line == 7
    assert "E0602" in static[0].message


# ── symbol-only recovery ─────────────────────────────────────────────────


def test_symbol_only_repair_merges_missing_definitions(tmp_path: Path) -> None:
    agent = _agent(tmp_path)
    agent._chat = lambda system, user, **kw: _resp(  # noqa: ANN001
        "```python\nCONDITION_REGISTRY = {}\n```"
    )
    merged = agent._symbol_only_repair(
        file_name="main.py",
        base="def main():\n    return CONDITION_REGISTRY\n",
        missing=["CONDITION_REGISTRY"],
        system="sys",
        budget=8192,
    )
    assert "CONDITION_REGISTRY = {}" in merged
    compile(merged, "main.py", "exec")


def test_symbol_only_repair_requires_missing_names(tmp_path: Path) -> None:
    agent = _agent(tmp_path)
    agent._chat = lambda *a, **k: pytest.fail("must not call the model")
    assert agent._symbol_only_repair(
        file_name="main.py", base="X = 1\n", missing=[], system="sys",
        budget=8192,
    ) == ""


def test_symbol_only_repair_rejects_broken_snippet(tmp_path: Path) -> None:
    agent = _agent(tmp_path)
    agent._chat = lambda system, user, **kw: _resp(  # noqa: ANN001
        "```python\ndef broken(:\n```"
    )
    assert agent._symbol_only_repair(
        file_name="main.py", base="X = 1\n", missing=["Y"], system="sys",
        budget=8192,
    ) == ""


def test_symbol_only_repair_survives_call_failure(tmp_path: Path) -> None:
    agent = _agent(tmp_path)

    def _boom(*args, **kwargs):  # noqa: ANN002, ANN003
        raise RuntimeError("endpoint down")

    agent._chat = _boom
    assert agent._symbol_only_repair(
        file_name="main.py", base="X = 1\n", missing=["Y"], system="sys",
        budget=8192,
    ) == ""


# ── compact blueprint ────────────────────────────────────────────────────


def test_compact_blueprint_retry_parses_reply(tmp_path: Path) -> None:
    agent = _agent(tmp_path)
    agent._chat = lambda system, user, **kw: _resp(  # noqa: ANN001
        "```yaml\nfiles:\n  - name: main.py\n```"
    )
    agent._parse_blueprint = lambda spec: (
        {"files": [{"name": "main.py"}]} if "files:" in spec else None
    )
    blueprint, spec = agent._compact_blueprint_retry("sys", "user", budget=65536)
    assert blueprint == {"files": [{"name": "main.py"}]}
    assert "files:" in spec


def test_compact_blueprint_retry_rejects_truncated_reply(tmp_path: Path) -> None:
    agent = _agent(tmp_path)
    agent._chat = lambda system, user, **kw: _resp(  # noqa: ANN001
        "```yaml\nfiles:\n", truncated=True,
    )
    assert agent._compact_blueprint_retry("sys", "user", budget=65536) == (None, "")


def test_compact_blueprint_retry_rejects_unparseable_reply(tmp_path: Path) -> None:
    agent = _agent(tmp_path)
    agent._chat = lambda system, user, **kw: _resp("no yaml here")  # noqa: ANN001
    agent._parse_blueprint = lambda spec: None
    assert agent._compact_blueprint_retry("sys", "user", budget=65536) == (None, "")

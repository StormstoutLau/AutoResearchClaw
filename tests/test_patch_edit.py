"""P-236 acceptance fixtures for the edit-protocol repair path.

Ten scenarios from ``spec/arc-stage10-edit-protocol-repair/DESIGN.md`` §4.
They run offline against ``patch_edit`` and the real
``CodeAgent._repair_critical_issues`` with a scripted LLM, so every guard
(anchor fallback, scope, no-op, protocol, atomicity) is exercised without a
provider or a sandbox.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from researchclaw.pipeline import patch_edit
from researchclaw.pipeline.repair_trace import load as load_repair_trace

from tests.test_repair_guardrails_fixture import (
    BLUEPRINT,
    GOOD_DATA,
    MAIN_OK,
    _FakeLLM,
    _agent,
    _named,
)


def _large_module(lines_per_class: int = 120) -> str:
    """A ~600-line, >20 KB module with five classes and two functions."""
    parts = ["import math", "", ""]
    for index in range(5):
        parts.append(f"class Model{index}:")
        parts.append(f'    """Model {index}."""')
        parts.append("")
        parts.append("    def __init__(self):")
        parts.append(f"        self.scale = {index + 1}")
        parts.append("")
        parts.append("    def forward(self, x):")
        for step in range(lines_per_class):
            parts.append(f"        x = x * self.scale + {step}")
        parts.append("        return x")
        parts.extend(["", ""])
    parts.append("def load_data(path):")
    parts.append("    try:")
    parts.append("        return open(path).read()")
    parts.append("    except OSError:")
    parts.append('        return ""')
    parts.extend(["", ""])
    parts.append("def build_features(rows):")
    parts.append("    return [row.strip() for row in rows]")
    return "\n".join(parts) + "\n"


def _top_names(code: str) -> set[str]:
    return {
        node.name
        for node in ast.parse(code).body
        if isinstance(node, (ast.ClassDef, ast.FunctionDef))
    }


FIX_EDIT = """@@EDIT data.py
---OLD---
def load_data(path):
    try:
        return open(path).read()
    except OSError:
        return ""
---NEW---
def load_data(path):
    try:
        with open(path, encoding="utf-8") as handle:
            return handle.read()
    except OSError:
        return ""
@@END
"""


class TestEditEngine:
    """D-1/D-2/D-3/D-5 mechanics, exercised without an LLM."""

    def test_01_large_file_gets_a_small_block_edit(self) -> None:
        source = _large_module()
        before = _top_names(source)
        reply = FIX_EDIT
        assert len(reply) <= 2048

        result = patch_edit.apply_edits(
            source, patch_edit.parse_edit_reply(reply), file_name="data.py",
        )

        assert result.applied == 1
        assert result.levels == ["exact"]
        assert _top_names(result.text) == before
        ast.parse(result.text)
        assert abs(result.bytes_after - result.bytes_before) < 2048
        assert "encoding=\"utf-8\"" in result.text

    def test_02_small_file_uses_whole_file_protocol(self) -> None:
        small = "x = 1\n" * 220
        assert patch_edit.protocol_for(small) == "whole_file"
        assert patch_edit.line_count(small) == 220
        assert patch_edit.protocol_for(_large_module()) == "block_edit"

    def test_04_multiple_matches_are_rejected(self) -> None:
        source = "def a():\n    return\n\ndef b():\n    return\n"
        reply = (
            "@@EDIT x.py\n---OLD---\n    return\n---NEW---\n    return None\n"
            "@@END\n"
        )
        with pytest.raises(patch_edit.PatchError) as excinfo:
            patch_edit.apply_edits(
                source, patch_edit.parse_edit_reply(reply), file_name="x.py",
            )
        assert excinfo.value.code == "multiple_matches"

    def test_04_replace_all_is_explicit(self) -> None:
        source = "x = 0\nx = 0\n"
        reply = "@@EDIT x.py replace_all\n---OLD---\nx = 0\n---NEW---\nx = 1\n@@END\n"
        result = patch_edit.apply_edits(
            source, patch_edit.parse_edit_reply(reply), file_name="x.py",
        )
        assert result.applied == 2
        assert result.text == "x = 1\nx = 1\n"

    def test_05_insert_only_changes_the_insertion(self) -> None:
        source = _large_module()
        reply = (
            "@@INSERT data.py after=build_features\n"
            "---NEW---\n"
            "def new_helper(rows):\n"
            "    return len(rows)\n"
            "@@END\n"
        )
        result = patch_edit.apply_edits(
            source, patch_edit.parse_edit_reply(reply), file_name="data.py",
        )
        assert "def new_helper" in result.text
        assert _top_names(result.text) == _top_names(source) | {"new_helper"}
        head = source.split("def build_features")[0]
        assert result.text.startswith(head)
        assert result.applied == 1

    def test_06_second_edit_failure_keeps_the_first_off_disk(self) -> None:
        source = GOOD_DATA
        good = patch_edit.EditSpec(
            file="data.py", old="    return 1", new="    return 11",
        )
        bad = patch_edit.EditSpec(
            file="data.py", old="def does_not_exist():",
            new="def nope():\n    pass",
        )
        with pytest.raises(patch_edit.PatchError) as excinfo:
            patch_edit.apply_edits(source, [good, bad], file_name="data.py")
        assert excinfo.value.code == "anchor_missing"
        # apply_edits is pure: the caller still holds the untouched source.
        assert source == GOOD_DATA

    def test_09_protocol_parsing_rejects_prose_and_malformed(self) -> None:
        kind, err, meta = patch_edit.classify_reply(
            "I could not produce a patch for this issue."
        )
        assert kind == "unknown" and err and "protocol_violation" in err
        with pytest.raises(patch_edit.PatchError):
            patch_edit.parse_edit_reply("@@EDIT data.py\n---NEW---\nx = 1\n@@END\n")

    def test_09_fence_preamble_is_stripped_before_extraction(self) -> None:
        reply = "Here is the fix:\n\n" + _named("data.py", GOOD_DATA)
        kind, err, meta = patch_edit.classify_reply(reply)
        assert kind == "files" and err is None
        assert meta["preamble_stripped"] is True
        clean, _ = patch_edit.strip_reply_protocol(reply)
        assert clean.startswith("```filename:data.py")


class TestAgentEditRepair:
    """D-4/D-6/D-7/D-8/D-9 through the real repair method."""

    def _large_files(self) -> dict[str, str]:
        return {"data.py": _large_module(), "main.py": MAIN_OK}

    def test_01_large_file_repair_is_recorded_as_block_edit(
        self, tmp_path: Path,
    ) -> None:
        llm = _FakeLLM([FIX_EDIT])
        out = _agent(tmp_path, llm)._repair_critical_issues(
            self._large_files(), ["[data.py] UnboundLocalError risk"],
            "t", "p", "m", BLUEPRINT,
        )

        assert "encoding=\"utf-8\"" in out["data.py"]
        row = load_repair_trace(tmp_path)[-1]
        assert row["protocol"] == "block_edit"
        assert row["edits_requested"] == 1
        assert row["edits_applied"] == 1
        assert row["changed_lines"]["data.py"] < 10
        assert row["response_excerpt"]

    def test_03_anchor_missing_reanchors_once(self, tmp_path: Path) -> None:
        stale = """@@EDIT data.py
---OLD---
def load_data(path):
    try:
        return open(path).read()
    except OSError:
        return ''
---NEW---
def load_data(path):
    return ''
@@END
"""
        llm = _FakeLLM([stale, FIX_EDIT])
        out = _agent(tmp_path, llm)._repair_critical_issues(
            self._large_files(), ["[data.py] Unreadable data"],
            "t", "p", "m", BLUEPRINT,
        )

        assert len(llm.calls) == 2
        assert "encoding=\"utf-8\"" in out["data.py"]
        row = load_repair_trace(tmp_path)[-1]
        assert row["anchor_fallbacks"] == 1
        assert row["anchor_events"][0]["reason"].startswith("anchor_missing")
        assert row["accepted"] == ["data.py"]

    def test_07_large_whole_file_reply_is_a_protocol_violation(
        self, tmp_path: Path,
    ) -> None:
        files = self._large_files()
        whole = _named(
            "data.py", files["data.py"].replace("return x", "return 0"),
        )
        llm = _FakeLLM([whole, FIX_EDIT])
        out = _agent(tmp_path, llm)._repair_critical_issues(
            files, ["[data.py] Wrong forward"], "t", "p", "m", BLUEPRINT,
        )

        row = load_repair_trace(tmp_path)[-1]
        assert row["protocol_error"].startswith("protocol_violation")
        assert row["edits_applied"] == 0
        # D-6: the ladder then tries one whole-file request; the fixture still
        # answers with an edit, which that path cannot apply, so the old file
        # survives byte-for-byte.
        assert row["fallback_whole_file"] is True
        assert out["data.py"] == files["data.py"]

    def test_07_small_whole_file_reply_still_works(self, tmp_path: Path) -> None:
        small = "def load_data():\n    return 1\n" * 1
        llm = _FakeLLM([_named("data.py", GOOD_DATA.replace("return 2", "return 3"))])
        out = _agent(tmp_path, llm)._repair_critical_issues(
            {"data.py": small}, ["[data.py] boom"], "t", "p", "m", BLUEPRINT,
        )

        assert "return 3" in out["data.py"]
        row = load_repair_trace(tmp_path)[-1]
        assert row["protocol"] == "whole_file"
        assert row["accepted"] == ["data.py"]

    def test_08_unaffected_file_and_no_change_are_rejected(
        self, tmp_path: Path,
    ) -> None:
        llm = _FakeLLM([_named("a.py", "x = 1\n") + _named("main.py", MAIN_OK)])
        agent = _agent(tmp_path, llm)
        out = agent._repair_critical_issues(
            {"a.py": "x = 0\n", "main.py": MAIN_OK},
            ["[a.py] boom"], "t", "p", "m", "",
        )

        assert out["a.py"] == "x = 1"
        row = load_repair_trace(tmp_path)[-1]
        assert "unaffected_file" in row["rejected_reasons"]["main.py"]
        # D-8: out-of-scope files never feed the P-226 stop-loss.
        assert not any(
            key[0] == "main.py" for key in agent._reject_streak
        )

    def test_08_no_op_reply_is_rejected(self, tmp_path: Path) -> None:
        llm = _FakeLLM([_named("a.py", "x = 0\n")])
        out = _agent(tmp_path, llm)._repair_critical_issues(
            {"a.py": "x = 0\n"}, ["[a.py] boom"], "t", "p", "m", "",
        )

        assert out["a.py"] == "x = 0\n"
        row = load_repair_trace(tmp_path)[-1]
        assert row["rejected_reasons"]["a.py"] == "no_change"
        assert row["accepted"] == []

    def test_09_prose_only_reply_is_protocol_violation(
        self, tmp_path: Path,
    ) -> None:
        llm = _FakeLLM(["Same, no change needed here."])
        out = _agent(tmp_path, llm)._repair_critical_issues(
            {"data.py": GOOD_DATA}, ["[data.py] boom"], "t", "p", "m", BLUEPRINT,
        )

        assert out["data.py"] == GOOD_DATA
        row = load_repair_trace(tmp_path)[-1]
        assert row["rejected_reasons"]["data.py"].startswith("protocol_violation")
        assert row["accepted"] == []

    def test_09_preamble_is_stripped_and_recovered(self, tmp_path: Path) -> None:
        reply = "Sure — here is the corrected file:\n\n" + _named(
            "data.py", GOOD_DATA.replace("return 2", "return 5"),
        )
        llm = _FakeLLM([reply])
        out = _agent(tmp_path, llm)._repair_critical_issues(
            {"data.py": GOOD_DATA}, ["[data.py] boom"], "t", "p", "m", BLUEPRINT,
        )

        assert "return 5" in out["data.py"]
        row = load_repair_trace(tmp_path)[-1]
        assert row["preamble_stripped"] is True
        assert row["accepted"] == ["data.py"]

    def test_09_bare_code_reply_is_accepted_for_one_file(
        self, tmp_path: Path,
    ) -> None:
        llm = _FakeLLM([
            "def load_data():\n    return 7\n\n\n"
            "def build_features():\n    return []\n"
        ])
        out = _agent(tmp_path, llm)._repair_critical_issues(
            {"data.py": GOOD_DATA}, ["[data.py] boom"], "t", "p", "m", BLUEPRINT,
        )

        assert "return 7" in out["data.py"]

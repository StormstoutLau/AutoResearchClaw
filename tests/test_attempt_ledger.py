"""P-240 (W-4): attempt ledger — bounded, atomic, never blocks a repair."""

from __future__ import annotations

import json
from pathlib import Path

from researchclaw.pipeline import attempt_ledger


class TestRecordAndLoad:
    def test_round_is_persisted(self, tmp_path: Path) -> None:
        assert attempt_ledger.record(
            tmp_path,
            round_no=0,
            phase="hard_validation",
            files=["methods.py", "config.py"],
            issues=["[methods.py] Syntax error: boom"],
            outcome="failed",
            max_tokens=16_384,
            truncated=True,
        )
        data = attempt_ledger.load(tmp_path)
        assert data["schema_version"] == 1
        row = data["rounds"][0]
        assert row["round"] == 0
        assert row["files"] == ["config.py", "methods.py"]
        assert row["outcome"] == "failed"
        assert row["max_tokens"] == 16_384
        assert row["truncated"] is True

    def test_rows_accumulate_in_order(self, tmp_path: Path) -> None:
        for index in range(3):
            attempt_ledger.record(
                tmp_path, round_no=index, phase="hard_validation",
                files=(), issues=(), outcome="failed",
            )
        rounds = attempt_ledger.load(tmp_path)["rounds"]
        assert [row["round"] for row in rounds] == [0, 1, 2]

    def test_ledger_is_bounded(self, tmp_path: Path) -> None:
        for index in range(attempt_ledger.MAX_ROUNDS + 5):
            attempt_ledger.record(
                tmp_path, round_no=index, phase="hard_validation",
                files=(), issues=(), outcome="failed",
            )
        rounds = attempt_ledger.load(tmp_path)["rounds"]
        assert len(rounds) == attempt_ledger.MAX_ROUNDS
        assert rounds[0]["round"] == 5

    def test_issues_are_capped(self, tmp_path: Path) -> None:
        attempt_ledger.record(
            tmp_path, round_no=0, phase="hard_validation", files=(),
            issues=[f"{index}:" + "x" * 500 for index in range(30)],
            outcome="failed",
        )
        issues = attempt_ledger.load(tmp_path)["rounds"][0]["issues"]
        assert len(issues) == attempt_ledger.MAX_ISSUES
        assert all(len(issue) <= attempt_ledger.ISSUE_TEXT_LIMIT for issue in issues)


class TestRobustness:
    def test_corrupt_ledger_reads_as_empty(self, tmp_path: Path) -> None:
        (tmp_path / attempt_ledger.LEDGER_FILENAME).write_text(
            "{not json", encoding="utf-8",
        )
        assert attempt_ledger.load(tmp_path)["rounds"] == []

    def test_corrupt_ledger_is_replaced_on_next_record(self, tmp_path: Path) -> None:
        (tmp_path / attempt_ledger.LEDGER_FILENAME).write_text(
            "{not json", encoding="utf-8",
        )
        assert attempt_ledger.record(
            tmp_path, round_no=0, phase="hard_validation", files=(),
            issues=(), outcome="passed",
        )
        rounds = attempt_ledger.load(tmp_path)["rounds"]
        assert [row["outcome"] for row in rounds] == ["passed"]

    def test_unwritable_stage_dir_returns_false(self, tmp_path: Path) -> None:
        blocker = tmp_path / "not-a-dir"
        blocker.write_text("x", encoding="utf-8")
        assert not attempt_ledger.record(
            blocker, round_no=0, phase="hard_validation", files=(),
            issues=(), outcome="failed",
        )

    def test_json_file_is_valid_utf8(self, tmp_path: Path) -> None:
        attempt_ledger.record(
            tmp_path, round_no=0, phase="hard_validation",
            files=("methods.py",), issues=("符号缺失",), outcome="failed",
        )
        raw = (tmp_path / attempt_ledger.LEDGER_FILENAME).read_text(
            encoding="utf-8"
        )
        assert json.loads(raw)["rounds"][0]["issues"] == ["符号缺失"]

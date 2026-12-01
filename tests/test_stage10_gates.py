"""Tests for the P-247 gate report and retry policy."""

from __future__ import annotations

import json
from pathlib import Path

from researchclaw.pipeline.stage10_gates import (
    GATE_REPORT,
    read_gate_report,
    record_gate,
    should_retry,
)


class TestShouldRetry:
    def test_none_keeps_historical_behaviour(self) -> None:
        assert should_retry(None) is True

    def test_infra_classes_are_retryable(self) -> None:
        for exit_class in ("infra", "server", "capacity"):
            assert should_retry(exit_class) is True

    def test_deterministic_classes_are_not_retryable(self) -> None:
        for exit_class in (
            "alignment_quality",
            "probe_contract",
            "metric_invalid",
            "hard_contract",
            "policy_denied",
        ):
            assert should_retry(exit_class) is False


class TestGateReport:
    def test_record_appends_and_persists(self, tmp_path: Path) -> None:
        record_gate(tmp_path, "probe", "pass")
        record_gate(
            tmp_path,
            "alignment",
            "warn",
            exit_class="alignment_quality",
            reason="topic drift",
            anchors=["stage-10/alignment_note.json"],
        )

        report = read_gate_report(tmp_path)
        assert [g["gate"] for g in report["gates"]] == ["probe", "alignment"]
        assert report["gates"][0]["status"] == "pass"
        assert report["gates"][1]["exit_class"] == "alignment_quality"
        assert report["gates"][1]["reason"] == "topic drift"
        assert report["gates"][1]["anchors"] == ["stage-10/alignment_note.json"]

        on_disk = json.loads((tmp_path / GATE_REPORT).read_text(encoding="utf-8"))
        assert on_disk == report

    def test_extra_payload_is_kept(self, tmp_path: Path) -> None:
        record_gate(tmp_path, "metric_scan", "pass", extra={"findings": 0})
        gates = read_gate_report(tmp_path)["gates"]
        assert gates[0]["extra"] == {"findings": 0}

    def test_missing_or_broken_report_reads_empty(self, tmp_path: Path) -> None:
        assert read_gate_report(tmp_path) == {"gates": []}
        (tmp_path / GATE_REPORT).write_text("{not json", encoding="utf-8")
        assert read_gate_report(tmp_path) == {"gates": []}

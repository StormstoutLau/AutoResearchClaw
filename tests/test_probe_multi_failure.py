"""P-300: one probe run reports every failure, and large files are patched.

B station g7-baseline-p297 (2026-12-06): monitor failures surfaced one probe
run at a time (methods_adjoint.py, then methods_base.py), and the whole-file
probe repair of a 20 KB module truncated at 32 768 tokens.
"""
from __future__ import annotations

from pathlib import Path

from researchclaw.pipeline import integration_probe as ip
from researchclaw.pipeline.stage_impls import _code_generation as cg


class _StubPM:
    def system(self, _name: str) -> str:
        return "system"


class _StubResponse:
    def __init__(self, content: str) -> None:
        self.content = content
        self.truncated = False
        self.finish_reason = "stop"
        self.model = "stub"
        self.prompt_tokens = 0
        self.completion_tokens = 0
        self.total_tokens = 0


def _multi_failure_result() -> ip.ProbeResult:
    return ip.ProbeResult(
        ok=False,
        failed_step="monitor:A",
        error="monitor:A: A: boom",
        files=["a.py", "b.py"],
        layer="hard_fail",
        failures=[
            {"step": "monitor:A", "error": "A: boom", "files": ["a.py"]},
            {
                "step": "monitor:B",
                "error": "B.score() is constant (std=0)",
                "files": ["b.py"],
            },
        ],
        steps=[
            {"step": "monitor:A", "ok": False, "traceback": "tb-a"},
            {"step": "monitor:B", "ok": False, "traceback": "tb-b"},
        ],
    )


class TestRepairIssuesForTarget:
    def test_target_gets_its_own_failure(self) -> None:
        text = ip.repair_issues_for_target(_multi_failure_result(), "b.py")
        assert "monitor:B" in text
        assert "absolute time index" in text
        assert "tb-b" in text
        assert "tb-a" not in text

    def test_first_failure_is_the_default(self) -> None:
        text = ip.repair_issues_for_target(_multi_failure_result(), "a.py")
        assert "monitor:A" in text
        assert "tb-a" in text

    def test_without_failures_it_falls_back(self) -> None:
        result = ip.ProbeResult(
            ok=False, failed_step="data_entry", error="boom",
            layer="hard_fail",
        )
        assert "boom" in ip.repair_issues_for_target(result, "data.py")

    def test_repair_issues_all_joins_every_target(self) -> None:
        text = ip.repair_issues_all(_multi_failure_result(), ["a.py", "b.py"])
        assert "### a.py" in text
        assert "### b.py" in text


class TestProbeReportFailures:
    def test_report_includes_failures(self, tmp_path: Path) -> None:
        path = ip.write_probe_report(tmp_path, _multi_failure_result())
        assert '"failures"' in path.read_text(encoding="utf-8")


class TestBlockEditProbeRepair:
    SOURCE = "def score(model, dataset):\n    return [0.0]\n"

    def test_edit_block_is_applied(self, monkeypatch) -> None:
        reply = (
            "@@EDIT methods_base.py\n"
            "---OLD---\n"
            "    return [0.0]\n"
            "---NEW---\n"
            "    return [0.0, 1.0]\n"
            "@@END\n"
        )
        monkeypatch.setattr(
            cg, "_chat_with_prompt", lambda *a, **k: _StubResponse(reply),
        )
        patched = cg._probe_block_edit_repair(
            object(), _StubPM(), "methods_base.py", self.SOURCE, "issues",
        )
        assert patched is not None
        assert "return [0.0, 1.0]" in patched

    def test_protocol_violation_returns_none(self, monkeypatch) -> None:
        monkeypatch.setattr(
            cg, "_chat_with_prompt",
            lambda *a, **k: _StubResponse("no blocks here"),
        )
        assert cg._probe_block_edit_repair(
            object(), _StubPM(), "methods_base.py", self.SOURCE, "issues",
        ) is None


class TestProbeScriptCollectsFailures:
    def test_script_accumulates_monitor_failures(self) -> None:
        assert "monitor_failures = []" in ip.PROBE_SCRIPT
        assert "failures=monitor_failures" in ip.PROBE_SCRIPT

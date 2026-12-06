"""P-301: contract rules reach generation, and monitor constructor mismatches
get an actionable repair hint.

B station g7-baseline-p298 (2026-12-06): ``HiddenStateTauKLMonitor`` declared
``__init__(window, detect_z)``, so the probe passed the model into ``window``;
lessons from earlier runs never reached the CodeAgent prompt.
"""
from __future__ import annotations

import json
from pathlib import Path

from researchclaw.pipeline import integration_probe as ip
from researchclaw.pipeline.stage_impls import _code_generation as cg


class TestMonitorConstructorHint:
    def _ctor_result(self) -> ip.ProbeResult:
        return ip.ProbeResult(
            ok=False,
            failed_step="monitor:HiddenStateTauKLMonitor",
            error=(
                "TypeError: '>' not supported between instances of 'SmallLNN' "
                "and 'int'"
            ),
            files=["monitors.py"],
            layer="hard_fail",
            steps=[{
                "step": "monitor:HiddenStateTauKLMonitor",
                "ok": False,
                "traceback": (
                    "Traceback (most recent call last):\n"
                    '  File "/tmp/probe.py", line 335, in _construct_monitor\n'
                    "    return cls(*args)\n"
                    '  File "monitors.py", line 114, in __init__\n'
                    "    self.window = int(max(2, window))\n"
                ),
            }],
        )

    def test_constructor_mismatch_is_explained(self) -> None:
        text = ip.repair_issues(self._ctor_result(), "monitors.py")
        assert "cls(config, model, dataset)" in text
        assert "derived from `config`" in text

    def test_score_failure_does_not_get_constructor_hint(self) -> None:
        result = ip.ProbeResult(
            ok=False,
            failed_step="monitor:A",
            error="AssertionError: A.score() is constant (std=0)",
            files=["a.py"],
            layer="hard_fail",
            steps=[{"step": "monitor:A", "ok": False, "traceback": "tb"}],
        )
        assert "wrong order" not in ip.repair_issues(result, "a.py")


class TestCrossRunContractRules:
    def test_curated_rules_without_lessons(self, tmp_path: Path) -> None:
        run_dir = tmp_path / "g7-baseline-p301"
        run_dir.mkdir()
        text = cg._cross_run_contract_rules(run_dir)
        assert "get_dataset(config)" in text
        assert "absolute time index" in text

    def test_sibling_lessons_are_summarised(self, tmp_path: Path) -> None:
        sibling = tmp_path / "g7-baseline-p300"
        (sibling / "evolution").mkdir(parents=True)
        (sibling / "evolution" / "lessons.jsonl").write_text(
            json.dumps({
                "stage_num": 10,
                "description": "Stage code_generation failed: probe monitor",
            }) + "\n" + json.dumps({
                "stage_num": 12,
                "description": "ignored",
            }) + "\n",
            encoding="utf-8",
        )
        run_dir = tmp_path / "g7-baseline-p301"
        run_dir.mkdir()
        text = cg._cross_run_contract_rules(run_dir)
        assert "Recent Stage 10 failures" in text
        assert "probe monitor" in text
        assert "ignored" not in text

    def test_no_run_dir_returns_empty(self) -> None:
        assert cg._cross_run_contract_rules(None) == ""


class TestEntrypointSkeleton:
    def test_skeleton_lists_declared_names(self) -> None:
        blueprint = {
            "files": [{
                "name": "main.py",
                "generation_order": 8,
                "functions": [
                    {"name": "main", "signature": "() -> None"},
                    {"name": "_registry", "signature": "() -> dict"},
                ],
            }],
        }
        text = cg._entrypoint_skeleton(blueprint, "detection_AUROC")
        assert "def main(" in text
        assert "def _registry(" in text
        assert 'if __name__ == "__main__":' in text
        assert "METRIC_DEF: detection_AUROC" in text

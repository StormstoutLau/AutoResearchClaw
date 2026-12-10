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

    def test_legacy_sibling_lessons_are_not_recalled(self, tmp_path: Path) -> None:
        """P-347: unindexed legacy rows must not cross the topic boundary."""
        sibling = tmp_path / "g7-baseline-p300"
        (sibling / "evolution").mkdir(parents=True)
        (sibling / "evolution" / "lessons.jsonl").write_text(
            json.dumps({
                "stage_num": 10,
                "description": "Stage code_generation failed: probe monitor",
            }) + "\n", encoding="utf-8",
        )
        run_dir = tmp_path / "g7-baseline-p301"
        run_dir.mkdir()
        text = cg._cross_run_contract_rules(run_dir)
        assert "probe monitor" not in text
        assert "get_dataset(config)" in text

    def test_indexed_sibling_lesson_is_recalled(self, tmp_path: Path) -> None:
        """P-347: same project+topic index hits still reach the prompt."""
        from researchclaw.memory.lesson_index import (
            LessonIndex,
            LessonRecord,
            error_signature,
            lesson_id_for,
            project_key,
            topic_key,
        )

        topic = "Change-point detection F1 score"
        run_dir = tmp_path / "g7-baseline-p301"
        run_dir.mkdir()
        (run_dir / "config.yaml").write_text(
            f"research:\n  topic: {topic}\n", encoding="utf-8"
        )
        project = project_key(tmp_path)
        key = topic_key(topic)
        sig = error_signature("ValueError: missing X")
        idx = LessonIndex(tmp_path / ".researchclaw" / "memory")
        idx.upsert(LessonRecord(
            lesson_id=lesson_id_for(project, key, 10, "hard_validation", sig, "X", ("methods.py",)),
            project_key=project,
            topic_key=key,
            stage_num=10,
            gate="hard_validation",
            error_code="hard_validation",
            error_sig=sig,
            files=("methods.py",),
            symbol="X",
            repair_action="auto_repair",
            description="indexed sibling failure",
            first_seen="2026-12-10T00:00:00+00:00",
            last_seen="2026-12-10T00:00:00+00:00",
            run_ids=("g7-baseline-p300",),
        ))
        text = cg._cross_run_contract_rules(run_dir)
        assert "indexed sibling failure" in text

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

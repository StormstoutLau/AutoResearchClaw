"""Deploy manifest, stage verdicts and ``explain`` (P-285)."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from researchclaw.pipeline import repro_manifest, step_journal
from researchclaw.pipeline._helpers import StageResult
from researchclaw.pipeline.stages import Stage, StageStatus
from researchclaw.pipeline.stage_verdict import (
    VERDICT_NAME,
    build_stage_verdict,
    explain_run,
    write_stage_verdict,
)


def _config() -> SimpleNamespace:
    return SimpleNamespace(
        llm=SimpleNamespace(
            provider="openai",
            primary_model="primary-x",
            reviewer_model="reviewer-y",
            fallback_models=["fallback-z"],
        ),
    )


def _result(status: StageStatus = StageStatus.DONE) -> StageResult:
    return StageResult(
        stage=Stage.CODE_GENERATION,
        status=status,
        artifacts=("files/main.py", "results.json"),
        error=None if status == StageStatus.DONE else "probe failed: import error",
        decision="proceed",
        exit_class="hard_contract",
    )


class TestDeployManifest:
    def test_written_once_with_code_config_and_models(self, tmp_path: Path) -> None:
        (tmp_path / "config.yaml").write_text(
            "llm:\n  api_key: sk-secret-value\n", encoding="utf-8",
        )
        manifest = repro_manifest.ensure_manifest(
            tmp_path, _config(), resume=False, from_stage=1,
        )

        assert manifest["legacy"] is False
        assert manifest["code"]["code_version"] == step_journal.code_version()
        assert manifest["models"]["primary"] == "primary-x"
        assert manifest["config_hash"].startswith("sha256:")
        assert manifest["run"]["from_stage"] == 1
        body = repro_manifest.manifest_path(tmp_path).read_text("utf-8")
        assert "sk-secret-value" not in body

        again = repro_manifest.ensure_manifest(
            tmp_path, _config(), resume=True,
        )
        assert again["code"]["code_version"] == manifest["code"]["code_version"]

    def test_resume_refuses_a_different_generator(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setattr(repro_manifest, "code_version", lambda: "v1")
        repro_manifest.ensure_manifest(tmp_path, _config(), resume=False)
        monkeypatch.setattr(repro_manifest, "code_version", lambda: "v2")

        with pytest.raises(repro_manifest.CodeVersionMismatch) as excinfo:
            repro_manifest.ensure_manifest(tmp_path, _config(), resume=True)
        assert excinfo.value.stored == "v1"
        assert excinfo.value.current == "v2"

    def test_resume_is_allowed_for_a_legacy_run(self, tmp_path: Path) -> None:
        (tmp_path / "stage-01").mkdir()
        manifest = repro_manifest.ensure_manifest(
            tmp_path, _config(), resume=True,
        )
        assert manifest["legacy"] is True

    def test_code_version_folds_the_commit_without_changing_shape(
        self, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setattr(step_journal, "git_commit", lambda: "a" * 40)
        first = step_journal.code_version()
        monkeypatch.setattr(step_journal, "git_commit", lambda: "b" * 40)
        second = step_journal.code_version()

        assert first != second
        assert len(first.split("+", 1)[1]) == 8


class TestStageVerdict:
    def _seed(self, run_dir: Path) -> None:
        stage_dir = run_dir / "stage-10"
        stage_dir.mkdir(parents=True)
        (stage_dir / "gate_report.json").write_text(json.dumps({
            "gates": [
                {"gate": "smoke", "status": "pass"},
                {"gate": "probe", "status": "fail", "exit_class": "probe_contract",
                 "reason": "x" * 500},
            ],
        }), encoding="utf-8")
        (stage_dir / "repair_trace.jsonl").write_text(
            json.dumps({"accepted": ["a.py"], "rejected": ["b.py"],
                        "reason": "syntax error"}) + "\n",
            encoding="utf-8",
        )
        attempts = run_dir / "attempts" / "stage-10"
        attempts.mkdir(parents=True)
        (attempts / "attempt-2.json").write_text(json.dumps({
            "exit_class": "hard_contract",
        }), encoding="utf-8")
        (run_dir / "cost_log.jsonl").write_text(
            json.dumps({"stage": "CODE_GENERATION", "cost_usd": 0.25,
                        "total_tokens": 1200}) + "\n",
            encoding="utf-8",
        )

    def test_verdict_aggregates_gates_attempts_repair_and_cost(
        self, tmp_path: Path,
    ) -> None:
        self._seed(tmp_path)
        verdict = build_stage_verdict(
            tmp_path, 10, _result(), elapsed_sec=12.5,
        )

        assert verdict["verdict"] == "pass"
        assert verdict["exit_class"] == "hard_contract"
        assert [gate["gate"] for gate in verdict["gates"]] == ["smoke", "probe"]
        assert len(verdict["gates"][1]["reason"]) <= 300
        assert verdict["attempts"] == 1
        assert verdict["repair"]["accepted"] == ["a.py"]
        assert verdict["repair"]["rejected"] == ["b.py"]
        assert verdict["cost_usd"] == 0.25
        assert verdict["tokens"] == 1200

    def test_failed_stage_records_root_cause(self, tmp_path: Path) -> None:
        self._seed(tmp_path)
        verdict = build_stage_verdict(
            tmp_path, 10, _result(StageStatus.FAILED),
        )
        assert verdict["verdict"] == "fail"
        assert verdict["root_cause"] == "probe failed: import error"

    def test_explain_never_marks_a_historical_stage_failed(
        self, tmp_path: Path,
    ) -> None:
        (tmp_path / "stage-03").mkdir()
        (tmp_path / "stage-10").mkdir()
        write_stage_verdict(tmp_path, 10, _result())

        report = explain_run(tmp_path)
        by_stage = {item["stage"]: item for item in report["stages"]}

        assert by_stage[3]["verdict"] == "unknown"
        assert by_stage[3]["legacy"] is True
        assert by_stage[10]["verdict"] == "pass"
        assert report["summary"] == {
            "stages": 2, "pass": 1, "fail": 0, "unknown": 1,
        }
        assert (tmp_path / "stage-10" / VERDICT_NAME).is_file()

    def test_verdict_aggregates_hook_records(self, tmp_path: Path) -> None:
        (tmp_path / "hooks.jsonl").write_text(
            "\n".join([
                json.dumps({"event": "run.start", "stage": None}),
                json.dumps({
                    "event": "stage.pre", "stage": 10, "error": "hook veto",
                    "hooks": [{"hook_name": "demo", "success": False}],
                }),
                json.dumps({
                    "event": "stage.post", "stage": 10,
                    "hooks": [{"hook_name": "ok", "success": True}],
                }),
            ]) + "\n",
            encoding="utf-8",
        )

        verdict = build_stage_verdict(tmp_path, 10, _result())

        assert verdict["hooks"] == {
            "events": 2,
            "executions": 2,
            "failures": 1,
            "blocked": True,
            "reason": "hook veto",
        }
        assert verdict["verdict"] == "pass"

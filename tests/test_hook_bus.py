"""P-287: lifecycle hook bus wiring (default off, zero behaviour change)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from researchclaw.adapters import AdapterBundle
from researchclaw.config import HooksConfig, RCConfig
from researchclaw.pipeline import runner as rc_runner
from researchclaw.pipeline.executor import StageResult
from researchclaw.pipeline.hook_runtime import (
    HOOKS_LOG,
    HookRuntime,
    read_hook_records,
)
from researchclaw.pipeline.stages import Stage, StageStatus


def _config(tmp_path: Path, *, hooks: bool) -> RCConfig:
    data = {
        "project": {"name": "hook-bus-test", "mode": "docs-first"},
        "research": {"topic": "hook testing"},
        "runtime": {"timezone": "UTC"},
        "notifications": {"channel": "local"},
        "knowledge_base": {"backend": "markdown", "root": str(tmp_path / "kb")},
        "openclaw_bridge": {},
        "llm": {
            "provider": "openai-compatible",
            "base_url": "http://localhost:1234/v1",
            "api_key_env": "RC_TEST_KEY",
            "api_key": "inline",
        },
    }
    if hooks:
        data["hooks"] = {"enabled": True}
    return RCConfig.from_dict(data, project_root=tmp_path, check_paths=False)


class TestDisabledByDefault:
    def test_config_defaults_to_disabled(self, tmp_path: Path) -> None:
        assert HooksConfig().enabled is False
        assert _config(tmp_path, hooks=False).hooks.enabled is False

    def test_disabled_runtime_is_a_noop(self, tmp_path: Path) -> None:
        called: list[str] = []
        runtime = HookRuntime(tmp_path, "run-off", enabled=False)
        assert runtime.registry is None
        assert runtime.emit("stage.pre", stage=1, stage_name="TOPIC_INIT") == []
        assert called == []
        assert not (tmp_path / HOOKS_LOG).exists()


class TestHookRuntime:
    def test_pre_and_post_callbacks_run_and_are_recorded(
        self, tmp_path: Path,
    ) -> None:
        runtime = HookRuntime(tmp_path, "run-on", enabled=True)
        seen: list[tuple] = []

        def pre(stage_num, stage_name):
            seen.append(("pre", stage_num, stage_name))
            return "ok"

        def post(stage_num, stage_name, status):
            seen.append(("post", stage_num, stage_name, status))

        runtime.registry.register_pre(10, pre)
        runtime.registry.register_post(10, post)

        runtime.emit("stage.pre", stage=10, stage_name="CODE_GENERATION")
        runtime.emit(
            "stage.post", stage=10, stage_name="CODE_GENERATION",
            status="done", artifacts=["main.py"],
        )

        assert seen == [
            ("pre", 10, "CODE_GENERATION"),
            ("post", 10, "CODE_GENERATION", "done"),
        ]
        records = read_hook_records(tmp_path)
        assert [row["event"] for row in records] == ["stage.pre", "stage.post"]
        assert records[0]["hooks"][0]["success"] is True
        assert records[1]["artifacts"] == ["main.py"]

    def test_error_hook_runs(self, tmp_path: Path) -> None:
        runtime = HookRuntime(tmp_path, "run-err", enabled=True)
        seen: list[str] = []
        runtime.registry.register_error(lambda *args: seen.append(args[-1]))

        runtime.emit(
            "stage.error", stage=12, stage_name="EXPERIMENT_RUN",
            status="failed", error="sandbox boom",
        )

        assert seen == ["sandbox boom"]
        record = read_hook_records(tmp_path)[-1]
        assert record["error"] == "sandbox boom"
        assert record["hooks"][0]["success"] is True

    def test_failing_hook_is_isolated(self, tmp_path: Path) -> None:
        runtime = HookRuntime(tmp_path, "run-bad", enabled=True)
        runtime.registry.register_pre(1, lambda *args: 1 / 0)

        # The hook failure is recorded, never raised to the stage.
        runtime.emit("stage.pre", stage=1, stage_name="TOPIC_INIT")
        record = read_hook_records(tmp_path)[-1]
        assert record["hooks"][0]["success"] is False
        assert "division" in record["hooks"][0]["error"]

    def test_gate_decisions_are_recorded(self, tmp_path: Path) -> None:
        stage_dir = tmp_path / "stage-10"
        stage_dir.mkdir()
        (stage_dir / "gate_report.json").write_text(json.dumps({
            "gates": [
                {"gate": "smoke", "status": "pass"},
                {"gate": "probe", "status": "fail",
                 "exit_class": "probe_contract", "reason": "import error"},
            ],
        }), encoding="utf-8")
        runtime = HookRuntime(tmp_path, "run-gates", enabled=True)

        runtime.emit_gate_decisions(stage_dir, stage=10, stage_name="CODE_GENERATION")

        records = read_hook_records(tmp_path)
        assert [row["extra"]["gate"] for row in records] == ["smoke", "probe"]
        assert records[1]["exit_class"] == "probe_contract"


class TestRunnerWiring:
    def test_pipeline_records_run_and_stage_events(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        config = _config(tmp_path, hooks=True)
        run_dir = tmp_path / "run"
        run_dir.mkdir()

        def mock_execute_stage(stage: Stage, **kwargs) -> StageResult:
            hooks = kwargs.get("hooks")
            if hooks is not None:
                hooks.emit("stage.pre", stage=int(stage), stage_name=stage.name)
            return StageResult(
                stage=stage, status=StageStatus.DONE, artifacts=("out.md",),
            )

        monkeypatch.setattr(rc_runner, "execute_stage", mock_execute_stage)
        rc_runner.execute_pipeline(
            run_dir=run_dir,
            run_id="run-hooks",
            config=config,
            adapters=AdapterBundle(),
            from_stage=Stage.TOPIC_INIT,
            to_stage=Stage.TOPIC_INIT,
        )

        records = read_hook_records(run_dir)
        assert [row["event"] for row in records] == [
            "run.start", "stage.pre", "stage.post", "run.end",
        ]
        assert records[0]["code_version"] == records[-1]["code_version"] != ""
        assert records[1]["stage"] == int(Stage.TOPIC_INIT)
        assert records[-1]["extra"]["stages_run"] == 1

    def test_pipeline_writes_nothing_when_disabled(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        config = _config(tmp_path, hooks=False)
        run_dir = tmp_path / "run"
        run_dir.mkdir()

        monkeypatch.setattr(
            rc_runner, "execute_stage",
            lambda stage, **kwargs: StageResult(
                stage=stage, status=StageStatus.DONE, artifacts=("out.md",),
            ),
        )
        rc_runner.execute_pipeline(
            run_dir=run_dir,
            run_id="run-off",
            config=config,
            adapters=AdapterBundle(),
            from_stage=Stage.TOPIC_INIT,
            to_stage=Stage.TOPIC_INIT,
        )
        assert not (run_dir / HOOKS_LOG).exists()

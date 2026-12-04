"""P-288: hook configuration, plugins, timeout, fail policy and shell safety."""

from __future__ import annotations

import hashlib
import sys
import time
from pathlib import Path

import pytest

from researchclaw.adapters import AdapterBundle
from researchclaw.config import RCConfig
from researchclaw.hitl.hooks import HookRegistry
from researchclaw.pipeline import executor
from researchclaw.pipeline.hook_runtime import (
    HOOKS_LOG,
    HookBlocked,
    HookRuntime,
    read_hook_records,
)
from researchclaw.pipeline.stages import Stage, StageStatus


def _base_config(tmp_path: Path, hooks: dict | None = None) -> dict:
    data = {
        "project": {"name": "hook-plugin-test", "mode": "docs-first"},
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
    if hooks is not None:
        data["hooks"] = hooks
    return data


class TestHooksConfig:
    def test_parses_all_fields(self, tmp_path: Path) -> None:
        config = RCConfig.from_dict(_base_config(tmp_path, {
            "enabled": True,
            "dirs": [str(tmp_path / "custom-hooks")],
            "events": ["stage.pre", "stage.post"],
            "timeout_sec": 5,
            "on_error": "closed",
            "allow_shell": True,
        }), project_root=tmp_path, check_paths=False)

        assert config.hooks.enabled is True
        assert config.hooks.dirs == (str(tmp_path / "custom-hooks"),)
        assert config.hooks.events == ("stage.pre", "stage.post")
        assert config.hooks.timeout_sec == 5.0
        assert config.hooks.on_error == "closed"
        assert config.hooks.allow_shell is True

    def test_defaults_are_safe(self, tmp_path: Path) -> None:
        config = RCConfig.from_dict(
            _base_config(tmp_path), project_root=tmp_path, check_paths=False,
        )
        assert config.hooks.enabled is False
        assert config.hooks.allow_shell is False
        assert config.hooks.on_error == "open"

    @pytest.mark.parametrize("hooks", [
        {"on_error": "explode"},
        {"timeout_sec": 0},
        {"timeout_sec": 301},
        {"events": ["not.an.event"]},
    ])
    def test_invalid_values_fail_fast(
        self, tmp_path: Path, hooks: dict,
    ) -> None:
        with pytest.raises(ValueError):
            RCConfig.from_dict(
                _base_config(tmp_path, hooks),
                project_root=tmp_path,
                check_paths=False,
            )


class TestPluginRegistration:
    def test_entry_points_are_loaded(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        registry = HookRegistry(run_dir=tmp_path, allow_shell=False)
        seen: list[dict] = []

        class Plugin:
            rc_event = "run.start"

            def __call__(self, context):
                seen.append(context)

        class FakeEntryPoint:
            name = "demo-plugin"

            def load(self):
                return Plugin()

        monkeypatch.setattr(
            "importlib.metadata.entry_points",
            lambda: [FakeEntryPoint()],
        )
        assert registry.load_entry_points() == []

        registry.run_event_hooks("run.start", {"event": "run.start", "run_id": "r"})
        assert seen and seen[0]["run_id"] == "r"

    def test_bad_plugin_is_isolated(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        registry = HookRegistry(run_dir=tmp_path, allow_shell=False)

        class BrokenEntryPoint:
            name = "broken"

            def load(self):
                raise RuntimeError("boom")

        monkeypatch.setattr(
            "importlib.metadata.entry_points",
            lambda: [BrokenEntryPoint()],
        )
        errors = registry.load_entry_points()
        assert errors == ["broken: boom"]

    def test_event_priority_order(self, tmp_path: Path) -> None:
        runtime = HookRuntime(tmp_path, "run-order", enabled=True)
        seen: list[str] = []
        runtime.registry.register_event(
            "run.start", lambda ctx: seen.append("late"), priority=200,
        )
        runtime.registry.register_event(
            "run.start", lambda ctx: seen.append("early"), priority=10,
        )

        runtime.emit("run.start")
        assert seen == ["early", "late"]

    def test_event_filter_records_only_selected_events(
        self, tmp_path: Path,
    ) -> None:
        runtime = HookRuntime(
            tmp_path, "run-filter", enabled=True, events=("run.end",),
        )
        assert runtime.emit("run.start") == []
        runtime.emit("run.end", status="run.completed")

        records = read_hook_records(tmp_path)
        assert [row["event"] for row in records] == ["run.end"]


class TestTimeoutAndFailPolicy:
    def test_callable_timeout_is_recorded(self, tmp_path: Path) -> None:
        runtime = HookRuntime(
            tmp_path, "run-slow", enabled=True, on_error="open",
        )
        runtime.registry.timeout_sec = 0.05
        runtime.registry.register_event(
            "run.start", lambda ctx: time.sleep(0.3),
        )

        results = runtime.emit("run.start")

        assert results[0]["success"] is False
        assert results[0]["timed_out"] is True

    def test_fail_closed_pre_hook_blocks(self, tmp_path: Path) -> None:
        runtime = HookRuntime(
            tmp_path, "run-closed", enabled=True, on_error="closed",
        )
        runtime.registry.register_event(
            "stage.pre", lambda ctx: (_ for _ in ()).throw(RuntimeError("no")),
        )

        with pytest.raises(HookBlocked):
            runtime.emit("stage.pre", stage=1, stage_name="TOPIC_INIT")

        record = read_hook_records(tmp_path)[-1]
        assert record["hooks"][0]["success"] is False

    def test_post_failure_stays_fail_open(self, tmp_path: Path) -> None:
        runtime = HookRuntime(
            tmp_path, "run-open", enabled=True, on_error="closed",
        )
        runtime.registry.register_event(
            "stage.post", lambda ctx: 1 / 0,
        )

        results = runtime.emit(
            "stage.post", stage=1, stage_name="TOPIC_INIT", status="done",
        )
        assert results[0]["success"] is False

    def test_executor_turns_hook_block_into_failed_stage(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        class Blocker:
            def emit(self, *args, **kwargs):
                raise HookBlocked("stage.pre hook vetoed the stage: demo")

        monkeypatch.setattr(
            executor, "_run_hitl_pre_stage", lambda *args, **kwargs: None,
        )
        result = executor.execute_stage(
            Stage.TOPIC_INIT,
            run_dir=tmp_path,
            run_id="run-blocked",
            config=None,
            adapters=AdapterBundle(),
            hooks=Blocker(),
        )
        assert result.status == StageStatus.FAILED
        assert result.exit_class == "hook_blocked"


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX exec bits")
class TestShellSafety:
    def _script(self, directory: Path, name: str = "run_start.sh") -> Path:
        directory.mkdir(parents=True, exist_ok=True)
        script = directory / name
        script.write_text("#!/bin/sh\necho ok\n", encoding="utf-8")
        script.chmod(0o755)
        return script

    def test_shell_disabled_by_default_in_runtime(self, tmp_path: Path) -> None:
        script = self._script(tmp_path / "hooks")
        config = RCConfig.from_dict(_base_config(tmp_path, {
            "enabled": True,
        }), project_root=tmp_path, check_paths=False)
        runtime = HookRuntime.from_manifest(tmp_path, "run-no-shell", config)

        runtime.emit("run.start")
        assert runtime.registry is not None
        assert not any(
            ".sh" in hook["hook_name"] for hook in read_hook_records(tmp_path)[0]["hooks"]
        )
        assert script.is_file()

    def test_shell_enabled_records_sha256(self, tmp_path: Path) -> None:
        script = self._script(tmp_path / "hooks")
        config = RCConfig.from_dict(_base_config(tmp_path, {
            "enabled": True, "allow_shell": True,
        }), project_root=tmp_path, check_paths=False)
        runtime = HookRuntime.from_manifest(tmp_path, "run-shell", config)

        runtime.emit("run.start")

        hooks = read_hook_records(tmp_path)[0]["hooks"]
        assert hooks[0]["success"] is True
        assert hooks[0]["script_sha256"] == hashlib.sha256(
            script.read_bytes()
        ).hexdigest()

    def test_extra_dirs_allowlist(self, tmp_path: Path) -> None:
        extra = tmp_path / "extra-hooks"
        self._script(extra)
        config = RCConfig.from_dict(_base_config(tmp_path, {
            "enabled": True, "allow_shell": True,
            "dirs": [str(extra)],
        }), project_root=tmp_path, check_paths=False)
        runtime = HookRuntime.from_manifest(tmp_path, "run-extra", config)

        runtime.emit("run.start")
        hooks = read_hook_records(tmp_path)[0]["hooks"]
        assert len(hooks) == 1 and hooks[0]["success"] is True

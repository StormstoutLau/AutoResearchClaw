"""P-286: generated-code isolation and repair-protocol profiling."""
from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from researchclaw.config import DockerSandboxConfig, RCConfig
from researchclaw.experiment.isolation import (
    build_protocol_profile,
    ensure_within_workspace,
    resolve_isolation_policy,
    restore_snapshot,
    select_repair_protocol,
    snapshot_workspace,
    write_isolation_report,
    write_protocol_profile,
)


def _docker(**kwargs) -> SimpleNamespace:
    return SimpleNamespace(
        mode="docker",
        docker=DockerSandboxConfig(**kwargs),
    )


# ── D-286-1/2: isolation policy ────────────────────────────────


def test_docker_default_has_no_experiment_network() -> None:
    policy = resolve_isolation_policy(_docker())
    assert policy["network_policy"] == "setup_only"
    assert policy["read_only_data"] is True
    assert policy["snapshot_per_attempt"] is True
    assert policy["downgraded"] is False


def test_full_network_requires_explicit_opt_in() -> None:
    policy = resolve_isolation_policy(_docker(network_policy="full"))
    assert policy["requested_network_policy"] == "full"
    assert policy["downgraded"] is True
    assert policy["network_policy"] == "setup_only"


def test_full_network_allowed_when_explicit() -> None:
    policy = resolve_isolation_policy(
        _docker(network_policy="full", allow_network_full=True)
    )
    assert policy["network_policy"] == "full"
    assert policy["downgraded"] is False
    assert policy["explicit_full"] is True


def test_sandbox_mode_has_no_network() -> None:
    policy = resolve_isolation_policy(SimpleNamespace(mode="sandbox"))
    assert policy["network_policy"] == "none"
    assert policy["snapshot_per_attempt"] is True


def test_config_parses_isolation_flags(tmp_path: Path) -> None:
    config = RCConfig.from_dict(
        {
            "project": {"name": "iso"},
            "research": {"topic": "iso"},
            "runtime": {"timezone": "UTC"},
            "notifications": {"channel": "console"},
            "knowledge_base": {"root": str(tmp_path / "kb")},
            "llm": {
                "provider": "openai-compatible",
                "base_url": "https://example.invalid/v1",
                "api_key_env": "OPENAI_API_KEY",
            },
            "experiment": {
                "mode": "docker",
                "docker": {
                    "network_policy": "full",
                    "allow_network_full": True,
                    "data_read_only": True,
                    "snapshot_per_attempt": False,
                },
            },
        },
        check_paths=False,
    )
    assert config.experiment.docker.allow_network_full is True
    assert config.experiment.docker.snapshot_per_attempt is False


# ── D-286-1/5: snapshots and workspace bounds ──────────────────


def test_snapshot_and_restore_roundtrip(tmp_path: Path) -> None:
    workspace = tmp_path / "experiment"
    workspace.mkdir()
    (workspace / "main.py").write_text("print('v1')\n", encoding="utf-8")
    snapshot = snapshot_workspace(workspace, tmp_path / "attempts" / "attempt-1")
    assert snapshot is not None
    (workspace / "main.py").write_text("print('mutated')\n", encoding="utf-8")
    assert restore_snapshot(snapshot, workspace) is True
    assert (workspace / "main.py").read_text(encoding="utf-8") == "print('v1')\n"


def test_snapshot_inside_workspace_is_refused(tmp_path: Path) -> None:
    workspace = tmp_path / "experiment"
    workspace.mkdir()
    assert snapshot_workspace(workspace, workspace / "snap") is None


def test_ensure_within_workspace_rejects_escape(tmp_path: Path) -> None:
    workspace = tmp_path / "experiment"
    workspace.mkdir()
    ensure_within_workspace(workspace / "main.py", workspace)
    with pytest.raises(ValueError):
        ensure_within_workspace(tmp_path / "outside.py", workspace)


def test_isolation_report_records_policy(tmp_path: Path) -> None:
    policy = resolve_isolation_policy(_docker(network_policy="full"))
    path = write_isolation_report(
        tmp_path, policy=policy, snapshot=None, restored=False, source="stage-12"
    )
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert payload["network_policy"] == "setup_only"
    assert payload["downgraded"] is True
    assert payload["source"] == "stage-12"


# ── D-286-3/4: protocol profile and selection ──────────────────


def _row(protocol: str, *, accepted: bool, model: str = "m1", reason: str = "") -> dict:
    return {
        "phase": "symbol_contract",
        "protocol": protocol,
        "model": model,
        "accepted": ["main.py"] if accepted else [],
        "rejected": [] if accepted else ["main.py"],
        "reason": reason or ("repaired" if accepted else "unusable_reply"),
    }


def test_protocol_profile_groups_by_model() -> None:
    profile = build_protocol_profile(
        [
            _row("whole_file", accepted=True),
            _row("whole_file", accepted=False, reason="truncated"),
            _row("block_edit", accepted=True),
            _row("whole_file", accepted=True, model="m2"),
        ]
    )
    m1 = profile["models"]["m1"]
    assert m1["whole_file"]["attempts"] == 2
    assert m1["whole_file"]["accepted"] == 1
    assert m1["whole_file"]["success_rate"] == 0.5
    assert m1["whole_file"]["reasons"]["truncated"] == 1
    assert m1["block_edit"]["success_rate"] == 1.0
    assert profile["models"]["m2"]["whole_file"]["success_rate"] == 1.0


def test_select_switches_after_whole_file_failure() -> None:
    decision = select_repair_protocol(
        [_row("whole_file", accepted=False)], preferred="whole_file", model="m1"
    )
    assert decision["action"] == "switch"
    assert decision["protocol"] == "block_edit"


def test_select_aborts_after_block_edit_failure() -> None:
    decision = select_repair_protocol(
        [_row("block_edit", accepted=False)], preferred="block_edit", model="m1"
    )
    assert decision["action"] == "abort"


def test_select_keeps_after_success() -> None:
    decision = select_repair_protocol(
        [_row("whole_file", accepted=True)], preferred="whole_file", model="m1"
    )
    assert decision["action"] == "keep"


def test_protocol_profile_written_from_trace(tmp_path: Path) -> None:
    from researchclaw.pipeline.repair_trace import record

    stage = tmp_path / "stage-10"
    stage.mkdir()
    record(
        stage,
        phase="symbol_contract",
        prompt="p",
        response="r",
        accepted=["main.py"],
        model="m1",
        extra={"protocol": "block_edit"},
    )
    path = write_protocol_profile(stage)
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert payload["models"]["m1"]["block_edit"]["success_rate"] == 1.0

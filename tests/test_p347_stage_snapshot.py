"""P-347 U-2: Stage 10 re-entry snapshots (red-first)."""
from __future__ import annotations

import json

import pytest

from researchclaw.pipeline.stage_snapshot import (
    SNAPSHOT_STAGES,
    list_snapshots,
    parse_snapshot_arg,
    restore_snapshot,
    snapshot_stage,
)
from researchclaw.pipeline.stages import Stage


def _make_stage_dir(run_dir, *, verdict: str = "failed", marker: str = "v1") -> None:
    stage = run_dir / "stage-10"
    (stage / "experiment").mkdir(parents=True, exist_ok=True)
    (stage / "experiment" / "main.py").write_text(f"print('{marker}')\n", encoding="utf-8")
    (stage / "stage_verdict.json").write_text(
        json.dumps({"stage": 10, "status": verdict}), encoding="utf-8"
    )
    (run_dir / "checkpoint.json").write_text(
        json.dumps({"last_completed_stage": 9, "run_id": "r1"}), encoding="utf-8"
    )


# T-24
def test_snapshot_keep_zero_disables(tmp_path) -> None:
    _make_stage_dir(tmp_path)
    info = snapshot_stage(tmp_path, Stage.CODE_GENERATION, reason="pre_rerun", keep=0)
    assert info is None
    assert not list(tmp_path.glob("stage-10_v*"))


# T-11
def test_snapshot_keep_three(tmp_path) -> None:
    for n in range(4):
        _make_stage_dir(tmp_path, marker=f"v{n}")
        info = snapshot_stage(
            tmp_path, Stage.CODE_GENERATION, reason="pre_rerun", keep=3
        )
        assert info is not None
    versions = [s.version for s in list_snapshots(tmp_path, Stage.CODE_GENERATION)]
    assert len(versions) == 3
    assert versions == sorted(versions)


# T-12
def test_snapshot_meta_records_verdict(tmp_path) -> None:
    _make_stage_dir(tmp_path, verdict="failed")
    info = snapshot_stage(tmp_path, Stage.CODE_GENERATION, reason="pre_rerun", keep=3)
    assert info is not None
    assert info.was_completed is False
    assert info.verdict_status == "failed"
    meta = json.loads((info.path / "snapshot_meta.json").read_text(encoding="utf-8"))
    assert meta["schema"] == "stage-snapshot/v1"
    assert meta["reason"] == "pre_rerun"
    assert meta["was_completed"] is False
    assert meta["verdict_status"] == "failed"


# T-13
def test_restore_roundtrip_keeps_snapshot(tmp_path) -> None:
    _make_stage_dir(tmp_path, marker="good")
    info = snapshot_stage(tmp_path, Stage.CODE_GENERATION, reason="pre_rerun", keep=3)
    assert info is not None
    _make_stage_dir(tmp_path, verdict="failed", marker="broken")
    restored = restore_snapshot(tmp_path, Stage.CODE_GENERATION, info.version)
    assert restored.version == info.version
    current = (tmp_path / "stage-10" / "experiment" / "main.py").read_text(encoding="utf-8")
    assert "good" in current
    # the source snapshot must survive the restore
    assert (info.path / "experiment" / "main.py").read_text(encoding="utf-8") == current
    assert list_snapshots(tmp_path, Stage.CODE_GENERATION)


# T-14
def test_restore_snapshots_current_first(tmp_path) -> None:
    _make_stage_dir(tmp_path, marker="good")
    info = snapshot_stage(tmp_path, Stage.CODE_GENERATION, reason="pre_rerun", keep=3)
    assert info is not None
    _make_stage_dir(tmp_path, verdict="failed", marker="broken")
    restore_snapshot(tmp_path, Stage.CODE_GENERATION, info.version)
    snapshots = list_snapshots(tmp_path, Stage.CODE_GENERATION)
    pre = [s for s in snapshots if s.reason == "pre_restore"]
    assert len(pre) == 1
    assert "broken" in (pre[0].path / "experiment" / "main.py").read_text(encoding="utf-8")


def _set_checkpoint(run_dir, payload: dict) -> None:
    (run_dir / "checkpoint.json").write_text(json.dumps(payload), encoding="utf-8")


# T-15
def test_restore_rewrites_checkpoint_for_completed(tmp_path) -> None:
    _make_stage_dir(tmp_path, marker="good")
    _set_checkpoint(tmp_path, {"last_completed_stage": 10, "run_id": "r1"})
    info = snapshot_stage(tmp_path, Stage.CODE_GENERATION, reason="pre_rerun", keep=3)
    assert info is not None and info.was_completed is True
    _make_stage_dir(tmp_path, verdict="failed", marker="broken")
    restore_snapshot(tmp_path, Stage.CODE_GENERATION, info.version)
    cp = json.loads((tmp_path / "checkpoint.json").read_text(encoding="utf-8"))
    assert cp["last_completed_stage"] == 10
    assert "in_progress_stage" not in cp


def test_restore_rewrites_checkpoint_for_in_progress(tmp_path) -> None:
    _make_stage_dir(tmp_path, marker="good")
    _set_checkpoint(tmp_path, {"in_progress_stage": 10, "run_id": "r1"})
    info = snapshot_stage(tmp_path, Stage.CODE_GENERATION, reason="pre_rerun", keep=3)
    assert info is not None and info.was_completed is False
    _make_stage_dir(tmp_path, verdict="failed", marker="broken")
    restore_snapshot(tmp_path, Stage.CODE_GENERATION, info.version)
    cp = json.loads((tmp_path / "checkpoint.json").read_text(encoding="utf-8"))
    assert cp["in_progress_stage"] == 10


def test_restore_unknown_version_rejected(tmp_path) -> None:
    _make_stage_dir(tmp_path)
    with pytest.raises(ValueError):
        restore_snapshot(tmp_path, Stage.CODE_GENERATION, 99)


# T-16
def test_parse_snapshot_arg_rejects_bad_input() -> None:
    assert parse_snapshot_arg("CODE_GENERATION:2") == (Stage.CODE_GENERATION, 2)
    assert parse_snapshot_arg("code_generation:2") == (Stage.CODE_GENERATION, 2)
    for bad in ("CODE_GENERATION", "CODE_GENERATION:x", "NOTASTAGE:1", "CODE_GENERATION:0"):
        with pytest.raises(ValueError):
            parse_snapshot_arg(bad)


def test_snapshot_stages_whitelist() -> None:
    assert SNAPSHOT_STAGES == (Stage.CODE_GENERATION,)


# EH-4
def test_snapshot_rename_failure_returns_none(tmp_path, monkeypatch) -> None:
    _make_stage_dir(tmp_path)

    def _boom(src, dst):
        raise OSError("cross-device link")

    monkeypatch.setattr(
        "researchclaw.pipeline.stage_snapshot.os.replace", _boom
    )
    info = snapshot_stage(tmp_path, Stage.CODE_GENERATION, reason="pre_rerun", keep=3)
    assert info is None
    # the original directory is untouched
    assert (tmp_path / "stage-10" / "experiment" / "main.py").exists()


# EH-6
def test_restore_checkpoint_failure_rolls_back(tmp_path, monkeypatch) -> None:
    _make_stage_dir(tmp_path, marker="good")
    info = snapshot_stage(tmp_path, Stage.CODE_GENERATION, reason="pre_rerun", keep=3)
    assert info is not None
    _make_stage_dir(tmp_path, verdict="failed", marker="broken")

    def _boom(*_args, **_kwargs):
        raise OSError("checkpoint locked")

    monkeypatch.setattr(
        "researchclaw.pipeline.stage_snapshot._rewrite_checkpoint", _boom
    )
    with pytest.raises(RuntimeError, match="rolled back"):
        restore_snapshot(tmp_path, Stage.CODE_GENERATION, info.version)
    current = (tmp_path / "stage-10" / "experiment" / "main.py").read_text(encoding="utf-8")
    assert "broken" in current
    # the guard snapshot was consumed back into place; no duplicate restored dir
    assert "good" not in current

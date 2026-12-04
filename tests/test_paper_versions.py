"""Tests for P-276 paper version registry."""

from __future__ import annotations

import json
from pathlib import Path

from researchclaw.pipeline.paper_versions import (
    PAPER_VERSION_DIR,
    diff_versions,
    latest_manifest,
    list_versions,
    register_after_stage,
    register_version,
    rollback,
)


def _stage_paper(run_dir: Path, stage: int, text: str, name: str) -> Path:
    stage_dir = run_dir / f"stage-{stage:02d}"
    stage_dir.mkdir(parents=True, exist_ok=True)
    path = stage_dir / name
    path.write_text(text, encoding="utf-8")
    return path


def test_register_creates_manifest_and_paper(tmp_path: Path) -> None:
    run_dir = tmp_path / "run"
    _stage_paper(run_dir, 17, "# Draft v1\n", "paper_draft.md")

    manifest = register_after_stage(run_dir, 17)

    assert manifest is not None
    assert manifest["version"] == 1
    assert manifest["source_stage"] == 17
    assert manifest["parent"] is None
    version_dir = run_dir / PAPER_VERSION_DIR / "v0001"
    assert (version_dir / "paper.md").read_text(encoding="utf-8") == "# Draft v1\n"
    assert (version_dir / "paper_draft.md").is_file()
    stored = json.loads((version_dir / "manifest.json").read_text(encoding="utf-8"))
    assert stored["files"]["paper.md"] == manifest["primary_sha256"]
    meta = json.loads((version_dir / "meta.json").read_text(encoding="utf-8"))
    assert meta["source_path"] == "stage-17/paper_draft.md"


def test_same_content_is_idempotent(tmp_path: Path) -> None:
    run_dir = tmp_path / "run"
    _stage_paper(run_dir, 17, "# Same\n", "paper_draft.md")
    register_after_stage(run_dir, 17)

    _stage_paper(run_dir, 19, "# Same\n", "paper_revised.md")
    duplicate = register_after_stage(run_dir, 19)

    assert duplicate is not None and duplicate["duplicate"] is True
    assert len(list_versions(run_dir)) == 1


def test_new_content_appends_child_version(tmp_path: Path) -> None:
    run_dir = tmp_path / "run"
    _stage_paper(run_dir, 17, "# v1\n", "paper_draft.md")
    register_after_stage(run_dir, 17)
    _stage_paper(run_dir, 19, "# v2\n", "paper_revised.md")
    manifest = register_after_stage(run_dir, 19)

    assert manifest is not None
    assert manifest["version"] == 2
    assert manifest["parent"] == 1
    rows = list_versions(run_dir)
    assert [row["version"] for row in rows] == [1, 2]
    assert latest_manifest(run_dir)["version"] == 2


def test_diff_and_rollback(tmp_path: Path) -> None:
    run_dir = tmp_path / "run"
    _stage_paper(run_dir, 17, "# old line\n", "paper_draft.md")
    register_after_stage(run_dir, 17)
    _stage_paper(run_dir, 19, "# new line\n", "paper_revised.md")
    register_after_stage(run_dir, 19)

    diff = diff_versions(run_dir, 1, 2)
    assert "-# old line" in diff and "+# new line" in diff

    target = rollback(run_dir, 1)
    assert target == run_dir / "paper.md"
    assert target.read_text(encoding="utf-8") == "# old line\n"
    # History is append-only: both version directories still exist.
    assert (run_dir / PAPER_VERSION_DIR / "v0001").is_dir()
    assert (run_dir / PAPER_VERSION_DIR / "v0002").is_dir()


def test_stage_without_paper_returns_none(tmp_path: Path) -> None:
    run_dir = tmp_path / "run"
    (run_dir / "stage-20").mkdir(parents=True)
    assert register_after_stage(run_dir, 20) is None


def test_register_version_explicit_stage_dir(tmp_path: Path) -> None:
    run_dir = tmp_path / "run"
    custom = tmp_path / "custom-stage"
    custom.mkdir()
    (custom / "paper_final.md").write_text("# final\n", encoding="utf-8")

    manifest = register_version(run_dir, source_stage=22, stage_dir=custom)
    assert manifest is not None
    assert manifest["primary_file"] == "paper_final.md"


def test_cli_versions_and_diff(tmp_path: Path, capsys) -> None:
    from researchclaw.cli import main

    run_dir = tmp_path / "run"
    _stage_paper(run_dir, 17, "# v1\n", "paper_draft.md")
    register_after_stage(run_dir, 17)
    _stage_paper(run_dir, 19, "# v2\n", "paper_revised.md")
    register_after_stage(run_dir, 19)

    assert main(["paper", "versions", "--run-dir", str(run_dir), "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert [row["version"] for row in payload] == [1, 2]

    assert main(["paper", "diff", "--run-dir", str(run_dir), "1", "2"]) == 0
    assert "+# v2" in capsys.readouterr().out

    assert main(["paper", "rollback", "--run-dir", str(run_dir), "1", "--dry-run"]) == 0
    assert "would restore" in capsys.readouterr().out

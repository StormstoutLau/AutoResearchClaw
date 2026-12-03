"""P-269: prior-artifact lookup must ignore archived stage directories."""

from __future__ import annotations

from pathlib import Path

from researchclaw.pipeline._helpers import (
    _canonical_stage_dirs,
    _find_prior_file,
    _read_prior_artifact,
)


def _stage(root: Path, name: str, payload: str = "live") -> None:
    exp = root / name / "experiment"
    exp.mkdir(parents=True, exist_ok=True)
    (exp / "main.py").write_text(payload, encoding="utf-8")


class TestCanonicalStageDirs:
    def test_archives_are_excluded(self, tmp_path: Path) -> None:
        _stage(tmp_path, "stage-10")
        _stage(tmp_path, "stage-10.bak-p242", "old")
        _stage(tmp_path, "stage-10.p242-data-entry-fail", "old")
        _stage(tmp_path, "stage-12.bak-p192", "old")
        names = {path.name for path in _canonical_stage_dirs(tmp_path)}
        assert names == {"stage-10"}

    def test_versioned_stage_is_kept(self, tmp_path: Path) -> None:
        _stage(tmp_path, "stage-13_v1", "v1")
        names = {path.name for path in _canonical_stage_dirs(tmp_path)}
        assert names == {"stage-13_v1"}

    def test_files_are_not_stage_dirs(self, tmp_path: Path) -> None:
        (tmp_path / "stage-10").write_text("not a dir", encoding="utf-8")
        assert _canonical_stage_dirs(tmp_path) == []


class TestPriorArtifactSelection:
    def test_experiment_dir_skips_archives(self, tmp_path: Path) -> None:
        _stage(tmp_path, "stage-10", "live")
        _stage(tmp_path, "stage-10.p242-data-entry-fail", "old")
        assert _read_prior_artifact(tmp_path, "experiment/") == str(
            tmp_path / "stage-10" / "experiment"
        )

    def test_file_skips_archives(self, tmp_path: Path) -> None:
        _stage(tmp_path, "stage-10", "live")
        _stage(tmp_path, "stage-10.bak-p242", "old")
        assert _read_prior_artifact(tmp_path, "experiment/main.py") == "live"

    def test_newer_live_stage_wins(self, tmp_path: Path) -> None:
        _stage(tmp_path, "stage-10", "old")
        _stage(tmp_path, "stage-11", "new")
        assert _read_prior_artifact(tmp_path, "experiment/main.py") == "new"

    def test_find_prior_file_skips_archives(self, tmp_path: Path) -> None:
        _stage(tmp_path, "stage-10", "live")
        _stage(tmp_path, "stage-10.p242-data-entry-fail", "old")
        got = _find_prior_file(tmp_path, "experiment/main.py")
        assert got == tmp_path / "stage-10" / "experiment" / "main.py"

    def test_missing_returns_none(self, tmp_path: Path) -> None:
        _stage(tmp_path, "stage-10.p242-data-entry-fail", "old")
        assert _read_prior_artifact(tmp_path, "experiment/") is None
        assert _find_prior_file(tmp_path, "experiment/main.py") is None

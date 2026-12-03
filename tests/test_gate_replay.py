"""Deterministic Stage 10 gate replay (P-281)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from researchclaw.replay import ReplayError, replay_path

CORPUS = Path(__file__).resolve().parents[1] / "tools" / "gate_replay" / "corpus"

CLEAN_MAIN = '''\
def main():
    print("METRIC_DEF: primary_metric")


if __name__ == "__main__":
    main()
'''


def test_corpus_cases_match_expectations() -> None:
    cases = sorted(path for path in CORPUS.iterdir() if path.is_dir())
    assert cases, "gate replay corpus must not be empty"
    for case in cases:
        report = replay_path(case)
        assert report["matched"], (case.name, report.get("diffs"))


def test_run_directory_replays_without_expected(tmp_path: Path) -> None:
    stage = tmp_path / "stage-10"
    (stage / "experiment").mkdir(parents=True)
    (stage / "architecture_spec.json").write_text('{"files": []}', encoding="utf-8")
    (stage / "experiment" / "main.py").write_text(CLEAN_MAIN, encoding="utf-8")

    report = replay_path(tmp_path)

    assert report["ok"] is True
    assert "matched" not in report
    assert report["gates"]["entrypoint"]["ok"] is True


def test_expected_mismatch_is_reported(tmp_path: Path) -> None:
    case = tmp_path / "case"
    (case / "files").mkdir(parents=True)
    (case / "architecture_spec.json").write_text('{"files": []}', encoding="utf-8")
    (case / "files" / "main.py").write_text(CLEAN_MAIN, encoding="utf-8")
    (case / "expected.json").write_text(
        json.dumps({"gates": {"contract": False}}), encoding="utf-8",
    )

    report = replay_path(case)

    assert report["matched"] is False
    assert report["diffs"] == [{
        "gate": "contract",
        "reason": "ok_mismatch",
        "expected": False,
        "actual": True,
    }]


def test_missing_path_is_unusable(tmp_path: Path) -> None:
    with pytest.raises(ReplayError):
        replay_path(tmp_path / "missing")


def test_no_python_files_is_unusable(tmp_path: Path) -> None:
    with pytest.raises(ReplayError):
        replay_path(tmp_path)

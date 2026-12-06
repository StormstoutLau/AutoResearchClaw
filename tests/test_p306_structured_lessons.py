"""P-306: structured lessons written at the failure point."""

from __future__ import annotations

import json
from pathlib import Path

from researchclaw.evolution import (
    EvolutionStore,
    LessonEntry,
    record_stage_lesson,
)
from researchclaw.pipeline.stage_impls._code_generation import (
    _run_lessons_summary,
)


def _read(run_dir: Path) -> list[dict]:
    path = run_dir / "evolution" / "lessons.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def test_record_failed_stage_writes_structured_fields(tmp_path: Path) -> None:
    entry = record_stage_lesson(
        tmp_path,
        stage_num=10,
        status="failed",
        error="[call_site] main.py: _history_dict() called with 1 argument",
        gate="call_site",
        repair_action="slice_rewrite",
        source_files=["experiment/main.py", "experiment/training.py"],
    )

    assert entry is not None
    stored = _read(tmp_path)
    assert len(stored) == 1
    row = stored[0]
    assert row["stage_num"] == 10
    assert row["severity"] == "error"
    assert row["gate"] == "call_site"
    assert row["repair_action"] == "slice_rewrite"
    assert row["files"] == ["main.py", "training.py"]
    assert row["symbol"] == "_history_dict"


def test_record_blocked_stage_is_warning(tmp_path: Path) -> None:
    record_stage_lesson(
        tmp_path,
        stage_num=10,
        status="blocked",
        error="hard validation blocked after 3 repairs",
    )
    assert _read(tmp_path)[0]["severity"] == "warning"


def test_record_skips_success_and_empty(tmp_path: Path) -> None:
    assert record_stage_lesson(
        tmp_path, stage_num=10, status="done", error="whatever",
    ) is None
    assert record_stage_lesson(
        tmp_path, stage_num=10, status="failed", error="",
    ) is None
    assert record_stage_lesson(
        None, stage_num=10, status="failed", error="boom",
    ) is None


def test_lesson_entry_round_trips_old_rows() -> None:
    old = {
        "stage_name": "code_generation",
        "stage_num": 10,
        "category": "pipeline",
        "severity": "error",
        "description": "legacy row",
        "timestamp": "2026-12-01T00:00:00+00:00",
        "run_id": "",
    }
    entry = LessonEntry.from_dict(old)
    assert entry.files == []
    assert entry.gate == ""
    assert entry.symbol == ""


def test_run_lessons_summary_returns_last_five(tmp_path: Path) -> None:
    store = EvolutionStore(tmp_path / "evolution")
    for index in range(6):
        store.append(LessonEntry(
            stage_name="code_generation",
            stage_num=10,
            category="pipeline",
            severity="error",
            description=f"failure {index}",
            timestamp="2026-12-07T00:00:00+00:00",
            gate="hard_validation",
            files=["models.py"],
        ))

    summary = _run_lessons_summary(tmp_path)
    assert "This run's recorded Stage 10 failures" in summary
    assert "failure 0" not in summary
    assert "failure 5" in summary
    assert "models.py" in summary


def test_run_lessons_summary_empty_without_run_dir(tmp_path: Path) -> None:
    assert _run_lessons_summary(None) == ""
    assert _run_lessons_summary(tmp_path) == ""
    assert _run_lessons_summary(tmp_path) == ""

"""P-347 U-1: structured cross-run lesson index (red-first)."""
from __future__ import annotations

import json

from researchclaw.evolution import LessonEntry
from researchclaw.memory.lesson_index import (
    LessonIndex,
    LessonRecord,
    error_signature,
    index_for_run,
    lesson_id_for,
    normalize_error,
    render_recall_block,
    topic_key,
)

NOW = "2026-12-10T00:00:00+00:00"


def _record(
    *,
    project: str = "proj-a",
    topic: str = "Change-point detection F1 score",
    gate: str = "hard_validation",
    error_code: str = "symbols_missing",
    error: str = "ValueError: missing X in methods.py line 42",
    files: tuple[str, ...] = ("methods.py",),
    outcome: str = "unknown",
    description: str = "symbols_missing: X",
) -> LessonRecord:
    sig = error_signature(error)
    return LessonRecord(
        lesson_id=lesson_id_for(project, topic_key(topic), 10, gate, sig, "X", files),
        project_key=project,
        topic_key=topic_key(topic),
        stage_num=10,
        gate=gate,
        error_code=error_code,
        error_sig=sig,
        files=files,
        symbol="X",
        repair_action="auto_repair",
        description=description,
        outcome=outcome,
        occurrences=1,
        first_seen=NOW,
        last_seen=NOW,
        run_ids=("run-1",),
    )


# T-1
def test_normalize_error_folds_volatile_parts() -> None:
    a = "ValueError at /tmp/a/methods.py line 42: deadbeef 123"
    b = "ValueError at C:\\work\\b\\methods.py line 7: cafe01 9"
    assert normalize_error(a) == normalize_error(b)
    assert error_signature(a) == error_signature(b)


# T-2
def test_project_key_isolated_between_projects(tmp_path) -> None:
    idx = LessonIndex(tmp_path / "memory")
    idx.upsert(_record(project="proj-a"))
    assert idx.recall(
        project_key="proj-b",
        topic_key=topic_key("Change-point detection F1 score"),
        stage_num=10,
    ) == []
    assert len(idx.recall(
        project_key="proj-a",
        topic_key=topic_key("Change-point detection F1 score"),
        stage_num=10,
    )) == 1


# T-3
def test_topic_key_normalizes_case_and_space() -> None:
    assert topic_key("  Change-point   Detection F1 ") == topic_key(
        "change-point detection f1"
    )


# T-4
def test_recall_requires_topic(tmp_path) -> None:
    idx = LessonIndex(tmp_path / "memory", mode="project_topic")
    idx.upsert(_record())
    assert idx.recall(project_key="proj-a", topic_key="", stage_num=10) == []


# T-5
def test_upsert_is_idempotent(tmp_path) -> None:
    root = tmp_path / "memory"
    idx = LessonIndex(root)
    first = idx.upsert(_record())
    second = idx.upsert(_record())
    path = root / "lessons" / "proj-a.jsonl"
    lines = [line for line in path.read_text(encoding="utf-8").splitlines() if line]
    assert len(lines) == 1
    assert first.lesson_id == second.lesson_id
    assert second.occurrences == 2
    payload = json.loads(lines[0])
    assert payload["occurrences"] == 2


# T-6
def test_recall_ranking_prioritizes_signature(tmp_path) -> None:
    idx = LessonIndex(tmp_path / "memory")
    idx.upsert(_record(description="same signature", files=("methods.py",)))
    idx.upsert(
        _record(
            gate="probe_contract",
            error_code="probe_contract",
            error="RuntimeError: other failure",
            description="only same file",
            files=("methods.py",),
        )
    )
    hits = idx.recall(
        project_key="proj-a",
        topic_key=topic_key("Change-point detection F1 score"),
        stage_num=10,
        gate="hard_validation",
        error_code="symbols_missing",
        files=("methods.py",),
    )
    assert hits[0].record.description == "same signature"
    assert "signature" in hits[0].reasons


# T-7
def test_recall_respects_budget(tmp_path) -> None:
    idx = LessonIndex(tmp_path / "memory")
    for n in range(10):
        idx.upsert(
            _record(
                error=f"ValueError: failure {chr(97 + n)} in methods.py line {n}",
                description=f"failure number {chr(97 + n)} " + "x" * 200,
            )
        )
    hits = idx.recall(
        project_key="proj-a",
        topic_key=topic_key("Change-point detection F1 score"),
        stage_num=10,
        limit=5,
        budget_chars=800,
    )
    assert len(hits) <= 5
    rendered = render_recall_block(hits, budget_chars=800)
    assert 0 < len(rendered) <= 800


# T-8
def test_recall_skips_ineffective_outcome(tmp_path) -> None:
    idx = LessonIndex(tmp_path / "memory")
    idx.upsert(_record(outcome="ineffective"))
    assert idx.recall(
        project_key="proj-a",
        topic_key=topic_key("Change-point detection F1 score"),
        stage_num=10,
    ) == []


# T-9
def test_legacy_lesson_row_still_parses() -> None:
    legacy = {
        "stage_name": "code_generation",
        "stage_num": 10,
        "category": "experiment",
        "severity": "error",
        "description": "Stage code_generation failed: old blob",
        "timestamp": NOW,
        "run_id": "run-old",
        "files": ["methods.py"],
        "symbol": "X",
        "gate": "hard_validation",
        "repair_action": "auto_repair",
    }
    entry = LessonEntry.from_dict(legacy)
    assert entry.project_key == ""
    assert entry.topic_key == ""
    assert entry.error_sig == ""
    assert entry.outcome == "unknown"
    assert entry.occurrences == 1


# T-10
def test_recall_block_contains_no_code(tmp_path) -> None:
    idx = LessonIndex(tmp_path / "memory")
    idx.upsert(_record(description="def broken(  class Oops"))
    hits = idx.recall(
        project_key="proj-a",
        topic_key=topic_key("Change-point detection F1 score"),
        stage_num=10,
    )
    rendered = render_recall_block(hits)
    assert "```" not in rendered
    assert "\ndef " not in rendered
    assert "\nclass " not in rendered


# T-23
def test_off_switch_disables_index(tmp_path, monkeypatch) -> None:
    run_dir = tmp_path / "run-a"
    run_dir.mkdir()
    monkeypatch.setenv("ARC_CROSS_RUN_MEMORY", "off")
    assert index_for_run(run_dir) is None


# EH-1
def test_index_corrupt_line_skipped(tmp_path) -> None:
    root = tmp_path / "memory"
    idx = LessonIndex(root)
    idx.upsert(_record())
    path = root / "lessons" / "proj-a.jsonl"
    with path.open("a", encoding="utf-8") as handle:
        handle.write("{corrupt json line\n")
    records = idx._load("proj-a")
    assert len(records) == 1
    # a second upsert must not rewrite the corrupt tail away silently? It may
    # compact, but recall must keep working with the corrupt line present.
    hits = idx.recall(
        project_key="proj-a",
        topic_key=topic_key("Change-point detection F1 score"),
        stage_num=10,
    )
    assert len(hits) == 1

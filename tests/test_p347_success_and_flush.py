"""P-347 U-4/U-3: kill-safe lesson flush and success fingerprint (red-first)."""
from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

from researchclaw.evolution import flush_run_lessons, record_stage_lesson
from researchclaw.pipeline.stage_fingerprint import (
    REQUIRED_GATES,
    build_fingerprint,
    load_success,
    render_success_block,
    write_fingerprint,
)


def _run_dir(tmp_path: Path) -> Path:
    run_dir = tmp_path / "run-a"
    (run_dir / "evolution").mkdir(parents=True)
    return run_dir


def _failed(stage: int = 10, error: str = "ValueError: missing X in methods.py"):
    return SimpleNamespace(stage=stage, status="failed", error=error, decision="proceed")


def _lessons(path: Path) -> list[dict]:
    lesson_path = path / "evolution" / "lessons.jsonl"
    if not lesson_path.exists():
        return []
    return [
        json.loads(line)
        for line in lesson_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


# T-20
def test_flush_lessons_is_idempotent(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("ARC_CROSS_RUN_MEMORY", "off")
    run_dir = _run_dir(tmp_path)
    first = flush_run_lessons(run_dir, [_failed()])
    second = flush_run_lessons(run_dir, [_failed()])
    assert first == 1
    assert second == 0
    assert len(_lessons(run_dir)) == 1


# T-21
def test_flush_lessons_records_unwritten_stage(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("ARC_CROSS_RUN_MEMORY", "off")
    run_dir = _run_dir(tmp_path)
    record_stage_lesson(
        run_dir,
        stage_num=10,
        status="failed",
        error="ValueError: missing X in methods.py",
        repair_action="stage_failed",
    )
    assert len(_lessons(run_dir)) == 1
    added = flush_run_lessons(run_dir, [_failed()])
    assert added == 0
    assert len(_lessons(run_dir)) == 1


# T-22
def test_flush_writes_run_summary(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("ARC_CROSS_RUN_MEMORY", "off")
    run_dir = _run_dir(tmp_path)
    flush_run_lessons(
        run_dir,
        [_failed(stage=10), SimpleNamespace(stage=11, status="done", error=None)],
    )
    summary = json.loads(
        (run_dir / "evolution" / "run_summary.json").read_text(encoding="utf-8")
    )
    assert summary["final_status"] == "failed"
    assert summary["last_stage"] == 11
    assert summary["lessons_total"] == 1
    assert "flushed_at" in summary


def test_flush_noop_without_results_or_error(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("ARC_CROSS_RUN_MEMORY", "off")
    run_dir = _run_dir(tmp_path)
    assert flush_run_lessons(run_dir, []) == 0
    assert not (run_dir / "evolution" / "run_summary.json").exists()


# ---------------------------------------------------------------------------
# U-3 fingerprint (T-17..T-19)
# ---------------------------------------------------------------------------
def _green_stage(tmp_path: Path) -> tuple[Path, Path]:
    run_dir = tmp_path / "run-a"
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "config.yaml").write_text(
        "research:\n  topic: Change-point detection F1 score\n", encoding="utf-8"
    )
    stage_dir = run_dir / "stage-10"
    (stage_dir / "experiment").mkdir(parents=True, exist_ok=True)
    (stage_dir / "experiment" / "methods.py").write_text(
        "class HiddenStateTauKLMonitor:\n    def update(self):\n        return 1\n",
        encoding="utf-8",
    )
    (stage_dir / "architecture_spec.yaml").write_text(
        "metric: F1\n", encoding="utf-8"
    )
    return run_dir, stage_dir


def _all_pass() -> dict[str, str]:
    return {gate: "pass" for gate in REQUIRED_GATES}


# T-17
def test_fingerprint_requires_all_gates_pass(tmp_path) -> None:
    run_dir, stage_dir = _green_stage(tmp_path)
    partial = build_fingerprint(
        stage_dir, run_dir, metric="F1",
        gates={**_all_pass(), "grant": "warn"}, probe_ok=True,
    )
    assert write_fingerprint(stage_dir, partial) is None
    missing = {k: v for k, v in _all_pass().items() if k != "evidence"}
    assert write_fingerprint(stage_dir, build_fingerprint(
        stage_dir, run_dir, metric="F1", gates=missing, probe_ok=True,
    )) is None
    ok = build_fingerprint(
        stage_dir, run_dir, metric="F1", gates=_all_pass(), probe_ok=True,
    )
    out = write_fingerprint(stage_dir, ok)
    assert out is not None and out.exists()


# T-18
def test_fingerprint_has_no_source_code(tmp_path) -> None:
    run_dir, stage_dir = _green_stage(tmp_path)
    fp = build_fingerprint(
        stage_dir, run_dir, metric="F1", gates=_all_pass(), probe_ok=True,
    )
    out = write_fingerprint(stage_dir, fp)
    assert out is not None
    text = out.read_text(encoding="utf-8")
    assert "def update" not in text
    assert "print(" not in text
    payload = json.loads(text)
    assert payload["schema"] == "stage10-fingerprint/v1"
    assert payload["monitor_classes"] == ["HiddenStateTauKLMonitor"]
    assert payload["metric"] == "F1"
    assert payload["blueprint_sha256"].startswith("sha256:")
    block = render_success_block(fp)
    assert 0 < len(block) <= 400
    assert "```" not in block
    assert "def update" not in block


# T-19
def test_failed_stage_writes_no_fingerprint(tmp_path) -> None:
    run_dir, stage_dir = _green_stage(tmp_path)
    fp = build_fingerprint(
        stage_dir, run_dir, metric="F1", gates=_all_pass(), probe_ok=False,
    )
    assert write_fingerprint(stage_dir, fp) is None
    assert not (stage_dir / "stage_fingerprint.json").exists()


def test_load_success_roundtrip(tmp_path) -> None:
    run_dir, stage_dir = _green_stage(tmp_path)
    fp = build_fingerprint(
        stage_dir, run_dir, metric="F1", gates=_all_pass(), probe_ok=True,
    )
    assert write_fingerprint(stage_dir, fp) is not None
    store = tmp_path / "memory-root"
    from researchclaw.memory.lesson_index import project_key, topic_key
    from researchclaw.pipeline.stage_fingerprint import upsert_success_index

    assert upsert_success_index(run_dir, fp, store_dir=store) is True
    hit = load_success(
        project_key(run_dir.parent),
        topic_key("Change-point detection F1 score"),
        "F1",
        store_dir=store,
    )
    assert hit is not None
    assert hit["metric"] == "F1"
    assert load_success(project_key(run_dir.parent), topic_key("other topic"), "F1", store_dir=store) is None


def test_success_index_write_read_share_run_anchored_root(tmp_path) -> None:
    """Audit P1 regression: write and read must anchor at run_dir.parent."""
    from researchclaw.memory.lesson_index import (
        memory_store_dir,
        project_key,
        topic_key,
    )
    from researchclaw.pipeline.stage_fingerprint import upsert_success_index

    run_dir, stage_dir = _green_stage(tmp_path)
    # relative store_dir in the run config → anchored at the artifacts root
    (run_dir / "config.yaml").write_text(
        "research:\n  topic: Change-point detection F1 score\n"
        "memory:\n  store_dir: .researchclaw/memory\n",
        encoding="utf-8",
    )
    fp = build_fingerprint(
        stage_dir, run_dir, metric="F1", gates=_all_pass(), probe_ok=True,
    )
    root = memory_store_dir(run_dir)
    assert root == (tmp_path / ".researchclaw" / "memory").resolve()
    # production write path passes the run-anchored root (the P1 fix)
    assert upsert_success_index(run_dir, fp, store_dir=root) is True
    hit = load_success(
        project_key(run_dir.parent),
        topic_key("Change-point detection F1 score"),
        "F1",
        store_dir=root,
    )
    assert hit is not None and hit["metric"] == "F1"


def test_fingerprint_attempts_reads_max_gate_attempt(tmp_path) -> None:
    """Audit H2 regression: attempts must reflect the real max gate attempt."""
    run_dir, stage_dir = _green_stage(tmp_path)
    (stage_dir / "gate_report.json").write_text(
        json.dumps({"gates": [
            {"gate": "alignment", "status": "pass", "attempt": 3},
            {"gate": "probe", "status": "pass", "attempt": 26},
            {"gate": "grant", "status": "pass"},
        ]}),
        encoding="utf-8",
    )
    fp = build_fingerprint(stage_dir, run_dir, metric="F1")
    assert fp["attempts"] == 26

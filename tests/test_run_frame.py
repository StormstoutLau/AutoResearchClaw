"""Tests for P-252 run frame projection (W6)."""

from __future__ import annotations

from pathlib import Path

from researchclaw.pipeline.stage10_gates import record_gate
from researchclaw.runtime.attempt import AttemptRecord, write_attempt
from researchclaw.runtime.event_log import EventLog
from researchclaw.runtime.frame import FRAME_NAME, build_frame, fold, verify_frame


def _run(tmp_path: Path) -> Path:
    run_dir = tmp_path / "run-1"
    (run_dir / "stage-10").mkdir(parents=True)
    (run_dir / "stage-10" / "experiment.py").write_text(
        "print('ok')\n", encoding="utf-8",
    )
    log = EventLog(run_dir, "run-1", fencing=1)
    log.append("stage.started", {}, stage=10, attempt=1)
    log.append("stage.completed", {"elapsed": 1.0}, stage=10, attempt=1)
    write_attempt(run_dir, AttemptRecord(
        stage=10, stage_name="CODE_GENERATION", attempt=1,
        started_at="2026-01-01T00:00:00+00:00",
        ended_at="2026-01-01T00:00:01+00:00",
        exit_class="ok", exit_code=0,
        artifacts=("experiment.py",),
    ))
    record_gate(run_dir / "stage-10", "probe", "pass", attempt=1)
    record_gate(run_dir / "stage-10", "alignment", "warn", reason="legacy")
    return run_dir


class TestFrame:
    def test_fold_contains_sources(self, tmp_path: Path) -> None:
        frame = fold(_run(tmp_path), 10, 1)
        assert frame["stage"] == 10
        assert frame["attempt"] == 1
        assert frame["status"] == "done"
        assert frame["frame_digest"].startswith("sha256:")
        assert frame["event_seq_range"][0] is not None
        assert [gate["gate"] for gate in frame["gates"]] == ["probe", "alignment"]
        assert frame["artifacts"][0]["path"] == "experiment.py"
        assert frame["artifacts"][0]["sha256"].startswith("sha256:")

    def test_build_is_idempotent(self, tmp_path: Path) -> None:
        run_dir = _run(tmp_path)
        first = build_frame(run_dir, 10, 1)
        second = build_frame(run_dir, 10, 1)
        assert first["frame_digest"] == second["frame_digest"]
        payload = (run_dir / FRAME_NAME).read_text(encoding="utf-8")
        assert payload.count('"stage": 10') == 1

    def test_verify_passes_then_detects_change(self, tmp_path: Path) -> None:
        run_dir = _run(tmp_path)
        build_frame(run_dir, 10, 1)
        assert verify_frame(run_dir, 10, 1) is True
        EventLog(run_dir, "run-1", fencing=1).append(
            "stage.retried", {}, stage=10, attempt=1,
        )
        assert verify_frame(run_dir, 10, 1) is False

    def test_legacy_gate_only_in_latest_attempt(self, tmp_path: Path) -> None:
        run_dir = _run(tmp_path)
        write_attempt(run_dir, AttemptRecord(
            stage=10, stage_name="CODE_GENERATION", attempt=2,
            started_at="2026-01-01T00:00:02+00:00",
            ended_at="2026-01-01T00:00:03+00:00",
            exit_class="ok", exit_code=0,
        ))
        frame1 = fold(run_dir, 10, 1)
        frame2 = fold(run_dir, 10, 2)
        assert [gate["gate"] for gate in frame1["gates"]] == ["probe"]
        assert [gate["gate"] for gate in frame2["gates"]] == ["alignment"]

    def test_gate_attempt_attribute_survives_newer_attempt(
        self, tmp_path: Path,
    ) -> None:
        # P-252 review fix (D-18): gates recorded with an explicit attempt
        # stay in that attempt's frame even when a newer attempt exists.
        run_dir = _run(tmp_path)
        write_attempt(run_dir, AttemptRecord(
            stage=10, stage_name="CODE_GENERATION", attempt=2,
            started_at="2026-01-01T00:00:02+00:00",
            ended_at="2026-01-01T00:00:03+00:00",
            exit_class="ok", exit_code=0,
        ))
        record_gate(run_dir / "stage-10", "probe", "fail", attempt=2)
        frame2 = fold(run_dir, 10, 2)
        # The fixture's attempt-less alignment gate belongs to the latest
        # attempt; the explicit attempt=2 probe gate stays in attempt 2.
        assert [gate["gate"] for gate in frame2["gates"]] == [
            "alignment", "probe",
        ]

    def test_retried_attempt_is_incomplete(self, tmp_path: Path) -> None:
        # P-252 review fix (D-17): a retried attempt has no terminal state.
        run_dir = _run(tmp_path)
        EventLog(run_dir, "run-1", fencing=1).append(
            "stage.retried", {}, stage=10, attempt=1,
        )
        frame = fold(run_dir, 10, 1)
        assert frame["status"] == "incomplete"

"""Tests for P-251 runtime reliability (W5)."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from researchclaw.runtime.event_log import EventLog, FencingViolation
from researchclaw.runtime.exit_codes import (
    DATA,
    RETRYABLE,
    classify_result,
    classify_results,
)
from researchclaw.runtime.lease import (
    Lease,
    acquire,
    boot_identity,
    is_lease_live,
    read_lease,
)
from researchclaw.runtime.orphan import reconcile_orphans
from researchclaw.runtime.ready import read_ready_proof, write_ready_proof


class _Result:
    def __init__(self, status: str, exit_class: str | None = None,
                 error: str = "") -> None:
        self.status = status
        self.exit_class = exit_class
        self.error = error


class TestLeaseIdentity:
    def test_acquire_records_identity_and_is_live(self, tmp_path: Path) -> None:
        lease = acquire(tmp_path, ttl=60)
        stored = read_lease(tmp_path)
        assert stored is not None
        assert stored.boot_id == lease.boot_id
        assert stored.pid_start_time == lease.pid_start_time
        assert is_lease_live(stored) is True

    def test_dead_pid_is_not_live(self) -> None:
        lease = Lease(
            owner="x", pid=999_999, acquired_at="now",
            expires_at=(datetime.now(timezone.utc) + timedelta(seconds=60)).isoformat(),
            fencing=1,
        )
        assert is_lease_live(lease) is False

    def test_released_is_not_live(self, tmp_path: Path) -> None:
        lease = acquire(tmp_path, ttl=60)
        released = Lease(**{**lease.to_dict(), "released": True})
        assert is_lease_live(released) is False

    def test_boot_identity_is_best_effort(self) -> None:
        boot_id, start = boot_identity(999_999)
        assert isinstance(boot_id, str)
        assert isinstance(start, str)


class TestReadyAndOrphans:
    def test_ready_proof_round_trip(self, tmp_path: Path) -> None:
        payload = write_ready_proof(tmp_path, stage=10, attempt=2)
        assert payload["stage"] == 10
        stored = read_ready_proof(tmp_path)
        assert stored is not None
        assert stored["attempt"] == 2
        assert stored["ready_at"]

    def test_expired_lease_becomes_orphan_once(self, tmp_path: Path) -> None:
        (tmp_path / "lease.json").write_text(json.dumps({
            "owner": "dead-host:1",
            "pid": 999_999,
            "acquired_at": "2026-01-01T00:00:00+00:00",
            "expires_at": "2026-01-01T00:00:01+00:00",
            "fencing": 3,
            "released": False,
            "boot_id": "",
            "pid_start_time": "",
        }), encoding="utf-8")
        first = reconcile_orphans(tmp_path)
        second = reconcile_orphans(tmp_path)
        assert len(first) == 1
        assert len(second) == 1
        records = json.loads((tmp_path / "orphans.json").read_text(encoding="utf-8"))
        assert len(records) == 1
        assert records[0]["fencing"] == 3

    def test_live_lease_is_not_orphan(self, tmp_path: Path) -> None:
        acquire(tmp_path, ttl=60)
        assert reconcile_orphans(tmp_path) == []


class TestExitClassification:
    @pytest.mark.parametrize("exit_class,expected", [
        ("infra", RETRYABLE),
        ("server", RETRYABLE),
        ("capacity", RETRYABLE),
        ("metric_invalid", DATA),
        ("alignment_quality", DATA),
        ("probe_contract", DATA),
        ("hard_contract", DATA),
    ])
    def test_explicit_exit_class(self, exit_class: str, expected: int) -> None:
        assert classify_result(_Result("failed", exit_class)) is not None
        assert classify_results([_Result("failed", exit_class)]) == expected

    def test_none_falls_back_to_text(self) -> None:
        result = _Result("failed", None, "invalid config: schema")
        assert classify_results([result]) == 78

    def test_unknown_text_is_retryable(self) -> None:
        assert classify_results([_Result("failed", None, "boom")]) == RETRYABLE


class TestFencing:
    def test_lower_token_is_rejected(self, tmp_path: Path) -> None:
        log = EventLog(tmp_path, "run-1", fencing=5)
        log.append("run.started", {})
        with pytest.raises(FencingViolation):
            log.append("run.started", {}, fencing=4)
        log.append("run.started", {}, fencing=6)

    def test_default_uses_own_token(self, tmp_path: Path) -> None:
        log = EventLog(tmp_path, "run-1", fencing=2)
        log.append("run.started", {})
        log.append("run.completed", {})

    def test_lease_fencing_is_the_floor(self, tmp_path: Path) -> None:
        # P-251 review fix (C-14): a stale writer reopening the log with its
        # own lower token must be rejected after a takeover.
        acquire(tmp_path, ttl=60)
        lease = read_lease(tmp_path)
        assert lease is not None and lease.fencing >= 1
        log = EventLog(tmp_path, "run-1", fencing=0)
        with pytest.raises(FencingViolation):
            log.append("run.started", {}, fencing=0)

    def test_read_only_never_truncates_torn_tail(self, tmp_path: Path) -> None:
        # P-252 review fix (D-20): a projection must not rewrite the log.
        log = EventLog(tmp_path, "run-1", fencing=1)
        log.append("run.started", {"n": 1})
        with (tmp_path / "events.jsonl").open("a", encoding="utf-8") as fh:
            fh.write('{"torn": true\n')
        before = (tmp_path / "events.jsonl").read_text(encoding="utf-8")
        EventLog(tmp_path, "run-1", read_only=True).read_all()
        after = (tmp_path / "events.jsonl").read_text(encoding="utf-8")
        assert before == after

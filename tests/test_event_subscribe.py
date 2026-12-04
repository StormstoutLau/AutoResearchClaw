"""P-289: read-only event subscription (incremental cursor)."""

from __future__ import annotations

from pathlib import Path

from researchclaw.runtime.event_log import EventLog


def _log(tmp_path: Path) -> EventLog:
    return EventLog(tmp_path, "run-sub", fsync=False)


def test_poll_advances_the_cursor(tmp_path: Path) -> None:
    log = _log(tmp_path)
    log.append("run.started", {"name": "run"})
    log.append("stage.started", {"name": "TOPIC_INIT"}, stage=1)

    subscription = log.subscribe()
    first = subscription.poll()

    assert [event["seq"] for event in first] == [1, 2]
    assert subscription.cursor == 2
    assert subscription.poll() == []

    log.append("stage.completed", {"name": "TOPIC_INIT"}, stage=1)
    second = subscription.poll()
    assert [event["seq"] for event in second] == [3]
    assert subscription.cursor == 3


def test_from_seq_skips_history(tmp_path: Path) -> None:
    log = _log(tmp_path)
    for index in range(3):
        log.append("stage.started", {"i": index}, stage=index + 1)

    subscription = log.subscribe(from_seq=2)
    assert [event["seq"] for event in subscription.poll()] == [3]


def test_callback_failure_is_isolated(tmp_path: Path) -> None:
    log = _log(tmp_path)
    log.append("run.started", {})
    seen: list[int] = []

    def callback(event: dict) -> None:
        if event["seq"] == 1:
            raise RuntimeError("subscriber bug")
        seen.append(event["seq"])

    subscription = log.subscribe(callback=callback)
    subscription.poll()
    log.append("run.completed", {})
    events = subscription.poll()

    assert [event["seq"] for event in events] == [2]
    assert seen == [2]
    assert subscription.errors and "subscriber bug" in subscription.errors[0]


def test_subscription_never_writes(tmp_path: Path) -> None:
    log = _log(tmp_path)
    log.append("run.started", {})
    before = (tmp_path / "events.jsonl").read_bytes()
    ok_before, _ = log.verify_chain()

    subscription = log.subscribe()
    subscription.poll()
    subscription.drain()

    assert (tmp_path / "events.jsonl").read_bytes() == before
    ok_after, _ = log.verify_chain()
    assert ok_before is True and ok_after is True
    assert subscription.cursor == 1


def test_read_only_log_can_be_subscribed(tmp_path: Path) -> None:
    log = _log(tmp_path)
    log.append("run.started", {})
    reader = EventLog(tmp_path, "run-sub", read_only=True)

    subscription = reader.subscribe()
    assert [event["seq"] for event in subscription.poll()] == [1]

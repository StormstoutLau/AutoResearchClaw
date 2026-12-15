"""P-361 (B-42 Q-4): tool_events.jsonl ledger."""

from __future__ import annotations

import json
from types import SimpleNamespace

from researchclaw.pipeline.tool_events import (
    TOOL_EVENTS_NAME,
    append_event,
    append_tool_calls,
    load_events,
)


def test_append_records_required_fields(tmp_path) -> None:
    row = append_event(
        tmp_path, tool="search_arxiv", query="change point", status="ok",
        hits=2, elapsed_ms=12.5, result={"results": [{}, {}]},
    )
    assert row["seq"] == 1
    for key in ("ts", "tool", "query", "status", "hits", "elapsed_ms",
                "result_digest"):
        assert key in row
    assert row["hits"] == 2
    assert row["elapsed_ms"] == 12.5
    assert row["result_digest"].startswith("sha256:")


def test_seq_is_strictly_monotonic(tmp_path) -> None:
    for _ in range(3):
        append_event(tmp_path, tool="t", result={"results": []})
    assert [row["seq"] for row in load_events(tmp_path)] == [1, 2, 3]


def test_result_body_is_never_persisted(tmp_path) -> None:
    secret = "BODY-CONTENT-MUST-NOT-APPEAR"
    append_event(tmp_path, tool="fetch_url", result={"content": secret})
    raw = (tmp_path / TOOL_EVENTS_NAME).read_text(encoding="utf-8")
    assert secret not in raw
    # The digest still changes when the body changes.
    before = load_events(tmp_path)[0]["result_digest"]
    append_event(tmp_path, tool="fetch_url", result={"content": "other"})
    after = load_events(tmp_path)[1]["result_digest"]
    assert before != after


def test_torn_tail_is_dropped(tmp_path) -> None:
    append_event(tmp_path, tool="a", result={"results": []})
    with (tmp_path / TOOL_EVENTS_NAME).open("a", encoding="utf-8") as fh:
        fh.write('{"seq": 2, "tool": "b"')      # crash mid-write
    rows = load_events(tmp_path)
    assert len(rows) == 1
    assert rows[0]["tool"] == "a"
    # A later append must not be poisoned by the torn line.
    assert append_event(tmp_path, tool="c", result={})["seq"] == 2


def test_append_tool_calls_maps_failure_and_hits(tmp_path) -> None:
    calls = [
        SimpleNamespace(
            name="search_arxiv", arguments={"query": "q"},
            ok=True, result={"results": [1, 2, 3]}, elapsed_ms=8.0,
        ),
        SimpleNamespace(
            name="lookup_crossref", arguments={"doi": "10.1000/x"},
            ok=False, result={"success": False, "error": "boom"}, elapsed_ms=2.0,
        ),
    ]
    written = append_tool_calls(tmp_path, calls)
    assert len(written) == 2
    assert written[0]["status"] == "ok" and written[0]["hits"] == 3
    assert written[1]["status"] == "failed" and written[1]["hits"] == 0
    assert written[1]["query"] == "10.1000/x"


def test_malformed_call_is_recorded_not_crashing(tmp_path) -> None:
    """A malformed record must degrade to 'unknown', never raise."""
    written = append_tool_calls(tmp_path, [SimpleNamespace()])
    assert len(written) == 1
    assert written[0]["tool"] == "unknown"
    assert written[0]["status"] == "failed"


def test_unwritable_ledger_is_swallowed(tmp_path) -> None:
    """An audit write failure must not break the pipeline."""
    blocker = tmp_path / "blocked"
    blocker.write_text("x", encoding="utf-8")     # a file, cannot be a dir
    call = SimpleNamespace(name="t", arguments={}, ok=True, result={})
    assert append_tool_calls(blocker, [call]) == []


def test_missing_ledger_reads_empty(tmp_path) -> None:
    assert load_events(tmp_path) == []


def test_digest_is_stable_for_equal_payloads(tmp_path) -> None:
    append_event(tmp_path, tool="t", result={"results": [{"a": 1}]})
    append_event(tmp_path, tool="t", result={"results": [{"a": 1}]})
    rows = load_events(tmp_path)
    assert rows[0]["result_digest"] == rows[1]["result_digest"]
    assert json.dumps(rows[0], ensure_ascii=False)  # row is plain JSON-able

"""P-334 / B-38 M3: transactional repair rounds and no-progress escape.

User verdict (2026-12-08): whole-round rollback, probe records a digest only,
and the issue digest includes the detail string.
"""

from __future__ import annotations

from researchclaw.pipeline.stage10_preflight import PreflightIssue
from researchclaw.pipeline.stage10_repair_transaction import (
    NoProgressTracker,
    evaluate_round,
    issue_digest,
    new_issue_keys,
    snapshot_round,
    text_issue_digest,
)


def _issue(code: str, file: str, detail: str) -> PreflightIssue:
    return PreflightIssue(code=code, detail=detail, file=file)


def test_issue_digest_is_order_independent() -> None:
    a = _issue("syntax_error", "a.py", "bad token")
    b = _issue("import_unresolved", "b.py", "missing x")

    assert issue_digest([a, b]) == issue_digest([b, a])


def test_issue_digest_includes_detail() -> None:
    before = _issue("syntax_error", "a.py", "bad token at line 1")
    after = _issue("syntax_error", "a.py", "bad token at line 2")

    assert issue_digest([before]) != issue_digest([after])


def test_text_issue_digest_is_stable_for_probe_rows() -> None:
    rows = ["probe: dataset_shape", "probe: entry_exit"]
    assert text_issue_digest(rows) == text_issue_digest(list(reversed(rows)))
    assert text_issue_digest(rows) != text_issue_digest(rows[:1])


def test_new_issue_keys_only_reports_introduced_rows() -> None:
    old = _issue("syntax_error", "a.py", "bad")
    new = _issue("symbol_missing", "b.py", "Model")
    before = [old]
    after = [old, new]

    assert new_issue_keys(after, before) == {new.key}
    assert new_issue_keys(before, after) == set()


def test_round_accepts_when_no_new_issue() -> None:
    files = {"main.py": "print('old')"}
    before = [_issue("syntax_error", "a.py", "bad")]
    round_ = snapshot_round(files, before, round_no=1)

    after_files = {"main.py": "print('new')"}
    accepted = evaluate_round(
        round_, after_files, [_issue("syntax_error", "a.py", "bad")],
    )

    assert accepted is True
    assert round_.accepted is True
    assert round_.introduced == []


def test_round_rejects_and_restores_when_new_issue() -> None:
    files = {"main.py": "print('old')"}
    round_ = snapshot_round(files, [], round_no=1)
    new = _issue("entrypoint_metric_missing", "main.py", "no METRIC_DEF")

    accepted = evaluate_round(round_, {"main.py": "print('new')"}, [new])

    assert accepted is False
    assert round_.accepted is False
    assert round_.introduced == [new]
    assert round_.restore() == {"main.py": "print('old')"}


def test_no_progress_tracker_escapes_after_two_identical_rounds() -> None:
    tracker = NoProgressTracker(limit=2)

    assert tracker.observe("sha256:a") is False
    assert tracker.observe("sha256:a") is True


def test_no_progress_tracker_resets_on_new_digest() -> None:
    tracker = NoProgressTracker(limit=2)

    assert tracker.observe("sha256:a") is False
    assert tracker.observe("sha256:b") is False
    assert tracker.observe("sha256:b") is True

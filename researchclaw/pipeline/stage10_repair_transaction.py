"""B-38 M3: transactional repair rounds for Stage 10.

The repair loops used to accept each file patch on its own, after re-running
only the check that had failed.  A patch could fix its target and introduce a
new contract issue that the next gate discovered much later (p323/p327).

This module keeps the transaction bookkeeping deliberately small:

* an issue-set digest over sorted ``(code, file, detail)`` rows (user verdict
  Q-3: the detail string participates);
* a round snapshot that can restore the exact pre-round file map (Q-1:
  whole-round rollback);
* an ``introduced`` comparison so inherited issues never block a round
  (P-234); and
* a two-identical-round no-progress tracker used to escape early.

Probe repairs use :func:`text_issue_digest` only: runtime repairs have side
effects, so M3 records progress but never rolls the sandbox back (Q-2).
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from typing import Iterable, Mapping

from researchclaw.pipeline.stage10_preflight import PreflightIssue

DEFAULT_NO_PROGRESS_LIMIT = 2


def _hash_payload(payload: str) -> str:
    return "sha256:" + hashlib.sha256(payload.encode("utf-8")).hexdigest()


def issue_digest(issues: Iterable[PreflightIssue]) -> str:
    """Stable digest of an issue set, including every detail string."""
    keys = sorted(
        (str(issue.code), str(issue.file), str(issue.detail))
        for issue in issues or ()
    )
    return _hash_payload("\n".join("\t".join(key) for key in keys))


def text_issue_digest(rows: Iterable[str]) -> str:
    """Stable digest for non-preflight rows such as probe failures."""
    return _hash_payload("\n".join(sorted(str(row) for row in rows or ())))


def new_issue_keys(
    after: Iterable[PreflightIssue],
    before: Iterable[PreflightIssue],
) -> set[tuple[str, str, str]]:
    """Keys present in ``after`` but not in ``before`` (P-234 semantics)."""
    known = {issue.key for issue in before or ()}
    return {issue.key for issue in after or () if issue.key not in known}


@dataclass
class RepairRound:
    """Snapshot of one repair round plus its post-round verdict."""

    round_no: int
    before_files: dict[str, str]
    before_issues: list[PreflightIssue] = field(default_factory=list)
    before_digest: str = ""
    after_digest: str = ""
    introduced: list[PreflightIssue] = field(default_factory=list)
    accepted: bool = False

    def restore(self) -> dict[str, str]:
        """Return a copy of the pre-round files (whole-round rollback)."""
        return dict(self.before_files)


def snapshot_round(
    files: Mapping[str, str],
    issues: Iterable[PreflightIssue],
    *,
    round_no: int,
) -> RepairRound:
    """Freeze the pre-round file map and issue set."""
    before = list(issues or ())
    return RepairRound(
        round_no=int(round_no),
        before_files={str(name): str(code) for name, code in files.items()},
        before_issues=before,
        before_digest=issue_digest(before),
    )


def evaluate_round(
    round_: RepairRound,
    after_files: Mapping[str, str],
    after_issues: Iterable[PreflightIssue],
) -> bool:
    """Accept only when the round introduces no new issue key.

    Returns ``True`` when accepted.  On rejection the caller must use
    :meth:`RepairRound.restore` (the helper never mutates caller state).
    """
    issues = list(after_issues or ())
    round_.after_digest = issue_digest(issues)
    introduced_keys = new_issue_keys(issues, round_.before_issues)
    round_.introduced = [
        issue for issue in issues if issue.key in introduced_keys
    ]
    round_.accepted = not round_.introduced
    return round_.accepted


@dataclass
class NoProgressTracker:
    """Escape after ``limit`` consecutive rounds with the same digest."""

    limit: int = DEFAULT_NO_PROGRESS_LIMIT
    previous: str = ""
    streak: int = 0

    def observe(self, digest: str) -> bool:
        """Return ``True`` when the loop should stop (no progress)."""
        value = str(digest or "")
        if value and value == self.previous:
            self.streak += 1
        else:
            self.streak = 1 if value else 0
            self.previous = value
        return bool(self.limit > 0 and self.streak >= self.limit)

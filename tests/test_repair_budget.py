"""Repair budget, no-progress predicate and function slices (P-283)."""

from __future__ import annotations

import json
from pathlib import Path

from researchclaw.pipeline.repair_budget import (
    RepairBudget,
    extract_function_names,
    function_slice,
    write_report,
)

CODE = '''\
import numpy as np


def keep(a):
    return a + 1


def drop(a):
    return a - 1
'''


def test_no_progress_stops_after_two_stalled_rounds() -> None:
    budget = RepairBudget(no_progress_rounds=2)

    assert budget.observe(3) is None
    assert budget.observe(3) is None
    assert budget.observe(3) == "no_progress"
    assert len(budget.rounds) == 3


def test_progress_resets_stall() -> None:
    budget = RepairBudget(no_progress_rounds=2)

    assert budget.observe(3) is None
    assert budget.observe(2) is None
    assert budget.observe(2) is None
    assert budget.observe(1) is None


def test_alternating_signatures_are_progress() -> None:
    """P-236 (D-8): a different critical issue is movement, not a stall."""
    budget = RepairBudget(no_progress_rounds=2)

    assert budget.observe(1, signatures=["[data.py:3] value"]) is None
    assert budget.observe(1, signatures=["[data.py:3] other"]) is None
    assert budget.observe(1, signatures=["[data.py:3] value"]) is None


def test_line_shift_of_same_issue_is_not_progress() -> None:
    budget = RepairBudget(no_progress_rounds=2)

    assert budget.observe(1, signatures=["[data.py:3] value"]) is None
    assert budget.observe(1, signatures=["[data.py:9] value"]) is None
    assert budget.observe(1, signatures=["[data.py:4] value"]) == "no_progress"


def test_zero_no_progress_rounds_disables_the_check() -> None:
    """The no-progress budget follows the repeat-rejection stop-loss flag."""
    budget = RepairBudget(no_progress_rounds=0)

    assert [budget.observe(3) for _ in range(5)] == [None] * 5


def test_time_budget_stops() -> None:
    budget = RepairBudget(no_progress_rounds=99, max_seconds=0.001)
    budget.started_at -= 1.0

    assert budget.observe(1) == "time_budget"


def test_function_slice_keeps_imports_and_requested_function() -> None:
    sliced = function_slice(CODE, {"keep"})

    assert "import numpy as np" in sliced
    assert "def keep" in sliced
    assert "def drop" not in sliced


def test_function_slice_falls_back_without_match() -> None:
    assert function_slice(CODE, {"missing"}) == CODE


def test_extract_function_names() -> None:
    names = extract_function_names([
        "[models.py] TypeError: train_model() missing 1 argument",
        "[main.py] print() failed",
    ])

    assert "train_model" in names
    assert "print" not in names


def test_write_report(tmp_path: Path) -> None:
    budget = RepairBudget()
    budget.observe(2, attempt=0)

    path = write_report(tmp_path, budget.report("no_progress", attempts=1))

    payload = json.loads(path.read_text(encoding="utf-8"))
    assert payload["reason"] == "no_progress"
    assert payload["rounds"][0]["critical"] == 2

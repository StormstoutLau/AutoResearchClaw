"""P-262: static completeness checks for generated data entries."""

from __future__ import annotations

from pathlib import Path

from researchclaw.pipeline.integration_probe import (
    ProbeResult,
    check_entry_completeness,
    repair_issues,
)

TRUNCATED = '''import numpy as np


def get_dataset(config):
    X = np.zeros((80, 2))
    train_fraction = 0.6
    cal_fraction = 0.2
'''

COMPLETE = TRUNCATED + '''
    return {"X": X, "y_next": X[:, 0]}
'''


def test_truncated_data_entry_is_flagged() -> None:
    warnings = check_entry_completeness({"data.py": TRUNCATED})

    assert len(warnings) == 1
    assert "get_dataset" in warnings[0]
    assert "no return statement" in warnings[0]


def test_complete_data_entry_passes() -> None:
    assert check_entry_completeness({"data.py": COMPLETE}) == []


def test_nested_return_does_not_count() -> None:
    code = '''def get_dataset(config):
    def helper():
        return {"X": 1}
    helper()
'''

    warnings = check_entry_completeness({"data.py": code})

    assert warnings
    assert "get_dataset" in warnings[0]


def test_dataset_none_repair_hint_is_actionable() -> None:
    result = ProbeResult(
        ok=False,
        failed_step="dataset_none",
        error="dataset is None",
        steps=[{"step": "dataset_none", "ok": False}],
    )

    text = repair_issues(result, "data.py")

    assert "returned None" in text
    assert "truncated" in text
    assert "y_next" in text


def test_experiment_sources_include_disk_modules(tmp_path: Path) -> None:
    from researchclaw.pipeline.stage_impls._code_generation import (
        _experiment_sources,
    )

    (tmp_path / "data.py").write_text("X = 1\n", encoding="utf-8")
    (tmp_path / "main.py").write_text("old = 1\n", encoding="utf-8")

    merged = _experiment_sources(tmp_path, {"main.py": "new = 2\n"})

    assert set(merged) == {"data.py", "main.py"}
    assert merged["data.py"] == "X = 1\n"
    assert merged["main.py"] == "new = 2\n"

"""P-308: repair meta-rules (new-diagnosis gate, rollback, format tiering)."""

from __future__ import annotations

from researchclaw.pipeline.stage_impls._code_generation import (
    _is_small_file,
    _no_new_diagnosis,
    _repair_regressed,
)


def test_no_new_diagnosis_requires_a_previous_round() -> None:
    assert _no_new_diagnosis("", "issues") is False
    assert _no_new_diagnosis("issues", "issues") is True
    assert _no_new_diagnosis("issues", "other issues") is False


def test_repair_regression_compares_error_counts() -> None:
    assert _repair_regressed(2, 3) is True
    assert _repair_regressed(3, 3) is False
    assert _repair_regressed(3, 2) is False
    assert _repair_regressed(0, 0) is False


def test_small_file_threshold() -> None:
    assert _is_small_file("\n".join(["x = 1"] * 10)) is True
    assert _is_small_file("\n".join(["x = 1"] * 120)) is True
    assert _is_small_file("\n".join(["x = 1"] * 121)) is False
    assert _is_small_file("") is False

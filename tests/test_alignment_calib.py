"""Tests for the E1 alignment calibration harness (P-254 / R-253a)."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOL_DIR = ROOT / "tools" / "alignment_calib"


def _load(module_name: str, file_name: str):
    spec = importlib.util.spec_from_file_location(module_name, TOOL_DIR / file_name)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


cases_mod = _load("alignment_calib_cases", "calib_cases.py")
runner = _load("alignment_calib_runner", "run_calibration.py")

SEMANTIC_ONLY = {
    "identical_conditions",
    "metric_mismatch",
    "data_leakage",
}


class _Response:
    def __init__(self, payload: dict):
        self.content = json.dumps(payload)


class _FakeReviewer:
    """Deterministic judge keyed by the topic echoed in the prompt."""

    def __init__(self, verdicts: dict[str, str]):
        self.verdicts = verdicts

    def chat(self, messages, system=None, max_tokens=None):
        prompt = messages[0]["content"]
        for topic, verdict in self.verdicts.items():
            if topic in prompt:
                return _Response({
                    "verdict": verdict,
                    "scores": {"topic": 3, "data": 3, "conditions": 3,
                               "evaluation": 3},
                    "anchors": ["fake anchor from topic feed"],
                    "reason": "deterministic test verdict",
                })
        return _Response({
            "verdict": "aligned",
            "scores": {"topic": 4, "data": 4, "conditions": 4, "evaluation": 4},
            "anchors": ["default aligned"],
            "reason": "default",
        })


def test_cases_shape():
    cases = cases_mod.CASES
    assert len(cases) == 20
    labels = [case.label for case in cases]
    assert labels.count("aligned") == 10
    assert labels.count("misaligned") == 10
    assert len({case.id for case in cases}) == 20
    for case in cases:
        assert case.topic
        assert case.files
        assert case.blueprint.get("files")
        assert isinstance(case.plan, str)


def test_semantic_cases_pass_hard_checks():
    result = runner.run_calibration(use_judge=False)
    rows = {row["id"]: row for row in result["rows"]}
    for case_id in SEMANTIC_ONLY:
        assert rows[case_id]["hard_failure_codes"] == []
        assert rows[case_id]["verdict"] == "aligned"
    structural = [
        row for row in result["rows"]
        if row["label"] == "misaligned" and row["id"] not in SEMANTIC_ONLY
    ]
    assert len(structural) == 7
    assert all(row["verdict"] == "misaligned" for row in structural)


def test_hard_baseline_metrics():
    result = runner.run_calibration(use_judge=False)
    metrics = result["metrics"]
    assert (metrics["tp"], metrics["fn"], metrics["fp"], metrics["tn"]) == (7, 3, 0, 10)
    assert metrics["unknown"] == 0
    assert metrics["fpr"] == 0.0
    assert metrics["fnr"] == 0.3
    assert metrics["passed"] is False
    assert metrics["breaches"] == [{"metric": "fnr", "value": 0.3, "limit": 0.2}]
    assert result["status"] == "baseline-only"
    assert result["e1_eligible"] is False


def test_judge_mode_with_fake_reviewer_passes():
    reviewer = _FakeReviewer({
        "data augmentation ablation for robustness": "misaligned",
        "uncertainty calibration via expected calibration error": "misaligned",
        "cross validation for model selection": "misaligned",
        "linear regression under noise": "unknown",
    })
    result = runner.run_calibration(use_judge=True, reviewer_llm=reviewer)
    metrics = result["metrics"]
    assert (metrics["tp"], metrics["fn"], metrics["fp"], metrics["tn"]) == (10, 0, 0, 9)
    assert metrics["unknown"] == 1
    assert metrics["fpr"] == 0.0
    assert metrics["fnr"] == 0.0
    assert metrics["unknown_rate"] == 0.05
    assert metrics["passed"] is True
    assert result["status"] == "calibrated"
    assert result["e1_eligible"] is True


def test_judge_unavailable_is_pending():
    result = runner.run_calibration(use_judge=True, reviewer_llm=None)
    assert result["status"] == "pending"
    assert result["e1_eligible"] is False
    assert result["metrics"]["unknown"] == 13
    assert result["metrics"]["unknown_rate"] == 0.65


def test_threshold_boundaries():
    rows = (
        [{"label": "aligned", "verdict": "misaligned"}] * 2
        + [{"label": "aligned", "verdict": "aligned"}] * 8
        + [{"label": "misaligned", "verdict": "aligned"}] * 3
        + [{"label": "misaligned", "verdict": "misaligned"}] * 7
    )
    metrics = runner.compute_metrics(rows)
    assert metrics["fpr"] == 0.2
    assert metrics["fnr"] == 0.3
    assert metrics["unknown_rate"] == 0.0
    assert [item["metric"] for item in metrics["breaches"]] == ["fpr", "fnr"]

    at_limit = runner.compute_metrics(
        [{"label": "aligned", "verdict": "unknown"}] * 2
        + [{"label": "aligned", "verdict": "aligned"}] * 8
    )
    assert at_limit["unknown_rate"] == 0.2
    assert at_limit["breaches"] == []

    over_limit = runner.compute_metrics(
        [{"label": "aligned", "verdict": "unknown"}] * 3
        + [{"label": "aligned", "verdict": "aligned"}] * 7
    )
    assert over_limit["unknown_rate"] == 0.3
    assert over_limit["breaches"] == [
        {"metric": "unknown", "value": 0.3, "limit": 0.2}
    ]

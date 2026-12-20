"""P-398: Stage 11 resource-planning degradation and metric expectation schema.

Pins S-1 (prompt budget), S-2 (truncation detection + bounded recovery),
S-3 (degradation visibility in ``schedule.json._meta``) and S-4 (current
Stage 09 schema adaptation for ``parse_metric_expectation``).
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from types import SimpleNamespace

import pytest

from researchclaw.llm.client import LLMResponse
from researchclaw.pipeline import metric_contract
from researchclaw.pipeline.metric_contract import (
    parse_metric_expectation,
    plan_metric,
)
from researchclaw.pipeline.stage_impls import _execution as execution_mod
from researchclaw.pipeline.stages import StageStatus

VALID_SCHEDULE = json.dumps({
    "tasks": [
        {
            "id": "t1",
            "name": "Run baseline",
            "depends_on": [],
            "gpu_count": 1,
            "estimated_minutes": 10,
            "priority": "high",
        },
    ],
    "total_gpu_budget": 1,
})

ONSITE_PLAN = """
title: hierarchical drift detection
metric_definition:
  name: hierarchical drift detection F1
  tolerance: 0.03
metrics:
  - precision
  - recall
  - F1
  - average detection delay
  - false alarm rate
  - Frechet drift distance error
baselines:
  - CUSUM
  - EWMA
proposed_methods:
  - tau-KL coarse screening
  - Frechet adjoint state changepoint detector
  - hierarchical drift monitor
ablations:
  - remove tau-KL coarse screening
  - remove Frechet adjoint state detector
  - use Euclidean embedding instead of Frechet
controls:
  positive:
    condition_ref: tau-KL coarse screening
    expected_direction: higher
  negative:
    condition_ref: remove tau-KL coarse screening
    expected_direction: lower
power:
  seeds: 7
"""

OLD_PLAN = """
experiment:
  metrics:
    primary_metric: accuracy
    direction: higher
  baseline: 0.0
  canary: 0.5
  conditions:
    - name: none
    - name: window
"""


def _resp(
    content: str = "",
    *,
    finish_reason: str = "",
    truncated: bool = False,
    completion_tokens: int = 0,
) -> LLMResponse:
    return LLMResponse(
        content=content,
        model="fake-model",
        completion_tokens=completion_tokens,
        finish_reason=finish_reason,
        truncated=truncated,
    )


class _SequenceLLM:
    def __init__(self, responses: list[LLMResponse]) -> None:
        self.responses = list(responses)
        self.calls: list[dict] = []

    def chat(self, messages: list[dict[str, str]], **kwargs: object) -> LLMResponse:
        self.calls.append({"messages": messages, **kwargs})
        index = min(len(self.calls) - 1, len(self.responses) - 1)
        return self.responses[index]


class _StubPrompts:
    def __init__(self, max_tokens: int | None) -> None:
        self._max_tokens = max_tokens

    def for_stage(self, stage: str, **kwargs: object) -> SimpleNamespace:
        return SimpleNamespace(
            system="system",
            user="user",
            json_mode=True,
            max_tokens=self._max_tokens,
        )


def _run_stage(
    tmp_path: Path, llm: object | None, *, prompts: object | None = None,
) -> tuple[object, dict]:
    run_dir = tmp_path / "run"
    stage_dir = run_dir / "stage-11"
    stage_dir.mkdir(parents=True)
    result = execution_mod._execute_resource_planning(
        stage_dir, run_dir, None, None, llm=llm, prompts=prompts,
    )
    schedule = json.loads((stage_dir / "schedule.json").read_text(encoding="utf-8"))
    return result, schedule


# ---------------------------------------------------------------------------
# T2-S2: truncation detection and bounded recovery
# ---------------------------------------------------------------------------


class TestS2TruncationRecovery:
    def test_truncated_first_attempt_retries_with_escalated_budget(
        self, tmp_path: Path, caplog: pytest.LogCaptureFixture,
    ) -> None:
        fake = _SequenceLLM([
            _resp(
                "",
                finish_reason="length",
                truncated=True,
                completion_tokens=8192,
            ),
            _resp(VALID_SCHEDULE, finish_reason="stop", completion_tokens=300),
        ])
        with caplog.at_level(logging.WARNING):
            result, schedule = _run_stage(tmp_path, fake)
        assert result.status == StageStatus.DONE
        assert [call["max_tokens"] for call in fake.calls] == [8192, 16384]
        meta = schedule["_meta"]
        assert meta["source"] == "model"
        assert meta["degraded"] is False
        assert meta["attempts"] == 2
        assert meta["max_tokens_tried"] == [8192, 16384]
        assert meta["finish_reason"] == "stop"
        assert meta["truncated"] is False
        assert meta["completion_tokens"] == 300
        assert any(
            "resource planning attempt 1/2 failed (truncated)" in record.getMessage()
            for record in caplog.records
        )

    def test_repeated_wrong_schema_bounded_fallback(
        self, tmp_path: Path,
    ) -> None:
        fake = _SequenceLLM([_resp('{"unrelated_key": "value"}', finish_reason="stop")])
        result, schedule = _run_stage(tmp_path, fake)
        assert result.status == StageStatus.DONE
        assert len(fake.calls) == 2
        assert [call["max_tokens"] for call in fake.calls] == [8192, 16384]
        assert schedule["_meta"]["source"] == "template"
        assert len(schedule["tasks"]) == 2
        meta = schedule["_meta"]
        assert meta["degraded"] is True
        assert meta["fallback_reason"] == "missing_tasks"
        assert meta["attempts"] == 2
        assert meta["max_tokens_tried"] == [8192, 16384]

    def test_minimum_budget_protection_when_prompt_max_tokens_missing(
        self, tmp_path: Path,
    ) -> None:
        fake = _SequenceLLM([
            _resp(VALID_SCHEDULE, finish_reason="stop", completion_tokens=100),
        ])
        result, schedule = _run_stage(
            tmp_path, fake, prompts=_StubPrompts(max_tokens=None),
        )
        assert result.status == StageStatus.DONE
        assert len(fake.calls) == 1
        assert fake.calls[0]["max_tokens"] == 8192
        assert schedule["_meta"]["source"] == "model"
        assert schedule["_meta"]["degraded"] is False
        assert schedule["_meta"]["attempts"] == 1
        assert schedule["_meta"]["max_tokens_tried"] == [8192]

    def test_recovery_switch_off_single_call_without_protection(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setattr(
            execution_mod, "RESOURCE_PLANNING_TRUNCATION_RECOVERY_ENABLED", False,
        )
        fake = _SequenceLLM([
            _resp(
                "",
                finish_reason="length",
                truncated=True,
                completion_tokens=4096,
            ),
        ])
        result, schedule = _run_stage(
            tmp_path, fake, prompts=_StubPrompts(max_tokens=None),
        )
        assert result.status == StageStatus.DONE
        assert len(fake.calls) == 1
        assert fake.calls[0].get("max_tokens") is None
        assert schedule["_meta"]["source"] == "template"
        assert len(schedule["tasks"]) == 2
        assert schedule["_meta"]["attempts"] == 1


# ---------------------------------------------------------------------------
# T3-S3: degradation visibility
# ---------------------------------------------------------------------------


class TestS3DegradedMarker:
    def test_model_failure_records_degradation_metadata(
        self, tmp_path: Path, caplog: pytest.LogCaptureFixture,
    ) -> None:
        fake = _SequenceLLM([
            _resp(
                "",
                finish_reason="length",
                truncated=True,
                completion_tokens=4096,
            ),
        ])
        with caplog.at_level(logging.WARNING):
            result, schedule = _run_stage(tmp_path, fake)
        assert result.status == StageStatus.DONE
        meta = schedule["_meta"]
        assert meta["source"] == "template"
        assert meta["degraded"] is True
        assert meta["fallback_reason"] == "truncated"
        assert meta["attempts"] == 2
        assert meta["max_tokens_tried"] == [8192, 16384]
        assert meta["finish_reason"] == "length"
        assert meta["truncated"] is True
        assert meta["completion_tokens"] == 4096
        assert "content" not in meta
        assert "prompt" not in meta
        assert any(
            record.levelno == logging.ERROR
            and "resource planning fell back to template (truncated)"
            in record.getMessage()
            for record in caplog.records
        )

    def test_llm_unavailable_template_mode_is_not_degraded(
        self, tmp_path: Path, caplog: pytest.LogCaptureFixture,
    ) -> None:
        with caplog.at_level(logging.WARNING):
            result, schedule = _run_stage(tmp_path, None)
        assert result.status == StageStatus.DONE
        meta = schedule["_meta"]
        assert meta["source"] == "template"
        assert meta["degraded"] is False
        assert meta["fallback_reason"] == "llm_unavailable"
        assert meta["attempts"] == 0
        assert meta["max_tokens_tried"] == []
        assert not any(
            record.levelno == logging.ERROR for record in caplog.records
        )

    def test_marker_switch_off_restores_exact_meta(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        monkeypatch.setattr(
            execution_mod, "RESOURCE_PLANNING_DEGRADED_MARKER_ENABLED", False,
        )
        fake = _SequenceLLM([_resp('{"unrelated_key": "value"}', finish_reason="stop")])
        with caplog.at_level(logging.WARNING):
            result, schedule = _run_stage(tmp_path, fake)
        assert result.status == StageStatus.DONE
        assert schedule["_meta"] == {"source": "template"}
        assert not any(
            record.levelno == logging.ERROR for record in caplog.records
        )


# ---------------------------------------------------------------------------
# T4-S4: metric expectation current-schema adaptation
# ---------------------------------------------------------------------------


class TestS4MetricExpectationCurrentSchema:
    def test_onsite_current_schema_fixture(self) -> None:
        expectation = parse_metric_expectation(ONSITE_PLAN)
        assert expectation == {
            "metric": "precision",
            "direction": None,
            "baseline": None,
            "canary": None,
            "expected_conditions": 8,
        }
        assert plan_metric(ONSITE_PLAN) == "precision"

    def test_old_schema_is_unchanged(self) -> None:
        expectation = parse_metric_expectation(OLD_PLAN)
        assert expectation == {
            "metric": "accuracy",
            "direction": "higher",
            "baseline": 0.0,
            "canary": 0.5,
            "expected_conditions": 2,
        }

    def test_metric_definition_name_fallback_and_metrics_priority(self) -> None:
        fallback = parse_metric_expectation(
            "metric_definition:\n  name: hierarchical drift detection F1\n"
            "baselines:\n  - CUSUM\n"
        )
        assert fallback["metric"] == "hierarchical drift detection F1"
        priority = parse_metric_expectation(ONSITE_PLAN)
        assert priority["metric"] == plan_metric(ONSITE_PLAN) == "precision"
        placeholder = parse_metric_expectation(
            "metric_definition:\n  name: primary_metric\n"
        )
        assert placeholder["metric"] is None

    def test_condition_union_dedup_and_controls_fallback(self) -> None:
        plan = """
baselines:
  - A
  - " A "
  - name: B
  - condition_ref: C
  - id: D
  - ""
  - 123
proposed_methods:
  - name: C
  - 123
  - null
ablations:
  - name: E
controls:
  positive:
    condition_ref: should_not_count
"""
        expectation = parse_metric_expectation(plan)
        assert expectation["expected_conditions"] == 5
        controls_only = parse_metric_expectation(
            "controls:\n"
            "  positive:\n    condition_ref: pos\n"
            "  negative:\n    condition_ref: neg\n"
        )
        assert controls_only["expected_conditions"] == 2
        duplicate_controls = parse_metric_expectation(
            "controls:\n"
            "  positive:\n    condition_ref: same\n"
            "  negative:\n    condition_ref: same\n"
        )
        assert duplicate_controls["expected_conditions"] == 1

    def test_direction_only_from_explicit_declarations(self) -> None:
        no_direction = parse_metric_expectation(
            "metrics:\n  - precision\n  - f1\n"
        )
        assert no_direction["metric"] == "precision"
        assert no_direction["direction"] is None
        top_bool = parse_metric_expectation(
            "metrics:\n  - precision\nhigher_is_better: true\n"
        )
        assert top_bool["direction"] == "higher"
        def_direction = parse_metric_expectation(
            "metric_definition:\n  name: precision\n  direction: higher\n"
        )
        assert def_direction["direction"] == "higher"
        def_false = parse_metric_expectation(
            "metric_definition:\n  name: delay\n  higher_is_better: false\n"
        )
        assert def_false["direction"] == "lower"
        minimize = parse_metric_expectation(
            "metrics:\n  - delay\nmetric_direction: minimize\n"
        )
        assert minimize["direction"] == "minimize"
        lower = parse_metric_expectation(
            "metrics:\n  - delay\ndirection: lower\n"
        )
        assert lower["direction"] == "lower"

    def test_non_empty_all_null_plan_warns_but_empty_does_not(
        self, caplog: pytest.LogCaptureFixture,
    ) -> None:
        with caplog.at_level(logging.WARNING):
            result = parse_metric_expectation("notes: no metric contract here\n")
        assert result == {
            "metric": None,
            "direction": None,
            "baseline": None,
            "canary": None,
            "expected_conditions": None,
        }
        assert any(
            "entirely null" in record.getMessage() for record in caplog.records
        )
        caplog.clear()
        with caplog.at_level(logging.WARNING):
            empty = parse_metric_expectation("")
            empty_mapping = parse_metric_expectation("{}")
        assert empty == empty_mapping
        assert not any(
            "entirely null" in record.getMessage() for record in caplog.records
        )

    def test_switch_off_restores_null_and_old_schema(
        self, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setattr(
            metric_contract, "METRIC_EXPECTATION_CURRENT_SCHEMA_ENABLED", False,
        )
        expectation = parse_metric_expectation(ONSITE_PLAN)
        assert expectation == {
            "metric": None,
            "direction": None,
            "baseline": None,
            "canary": None,
            "expected_conditions": None,
        }
        old = parse_metric_expectation(OLD_PLAN)
        assert old["metric"] == "accuracy"
        assert old["expected_conditions"] == 2

"""Tests for the P-247 runtime metric contract (E4)."""

from __future__ import annotations

import math

import pytest

from researchclaw.pipeline.metric_contract import (
    MetricContractResult,
    validate_metrics,
)


def _codes(result: MetricContractResult) -> list[str]:
    return [issue.code for issue in result.failures]


class TestMetricIdentity:
    def test_missing_metric_is_rejected(self) -> None:
        result = validate_metrics({"loss": 0.5}, metric_key="accuracy")
        assert result.ok is False
        assert "metric_missing" in _codes(result)

    def test_exact_suffix_and_mean_keys_match(self) -> None:
        for metrics in (
            {"accuracy": 0.9},
            {"eval/accuracy": 0.9},
            {"accuracy_mean": 0.9},
        ):
            result = validate_metrics(metrics, metric_key="accuracy")
            assert result.ok is True, metrics
            assert result.values == [0.9]

    def test_non_numeric_value_counts_as_missing(self) -> None:
        result = validate_metrics(
            {"accuracy": "0.9", "accuracy_mean": True}, metric_key="accuracy",
        )
        assert "metric_missing" in _codes(result)


class TestMetricValue:
    @pytest.mark.parametrize("value", [math.nan, math.inf, -math.inf])
    def test_non_finite_is_rejected(self, value: float) -> None:
        result = validate_metrics(
            {"accuracy": value}, metric_key="accuracy", direction="maximize",
        )
        assert "metric_non_finite" in _codes(result)

    def test_fallback_zero_is_rejected(self) -> None:
        result = validate_metrics(
            {"accuracy": 0.0},
            metric_key="accuracy",
            direction="maximize",
            source="fallback",
            n_eval=10,
        )
        assert "metric_fallback_zero" in _codes(result)

    def test_higher_zero_without_baseline_is_unverified(self) -> None:
        result = validate_metrics(
            {"accuracy": 0.0},
            metric_key="accuracy",
            direction="higher",
            source="stdout_parsed",
            n_eval=10,
        )
        assert "metric_zero_unverified" in _codes(result)

    def test_legal_zero_with_zero_baseline_passes(self) -> None:
        for direction in ("minimize", "maximize"):
            result = validate_metrics(
                {"primary_metric": 0.0},
                metric_key="primary_metric",
                direction=direction,
                source="stdout_parsed",
                n_eval=3,
                baseline=0.0,
            )
            assert result.ok is True, direction

    def test_lower_zero_without_baseline_passes(self) -> None:
        result = validate_metrics(
            {"primary_metric": 0.0},
            metric_key="primary_metric",
            direction="minimize",
            source="stdout_parsed",
            n_eval=3,
        )
        assert result.ok is True


class TestBaselineAndSamples:
    def test_higher_metric_not_better_than_baseline_is_rejected(self) -> None:
        result = validate_metrics(
            {"accuracy": 0.5},
            metric_key="accuracy",
            direction="maximize",
            source="stdout_parsed",
            n_eval=5,
            baseline=0.9,
        )
        assert "metric_not_better_than_baseline" in _codes(result)

    def test_lower_metric_better_than_baseline_passes(self) -> None:
        result = validate_metrics(
            {"error": 0.1},
            metric_key="error",
            direction="minimize",
            source="stdout_parsed",
            n_eval=5,
            baseline=0.5,
        )
        assert result.ok is True

    def test_zero_n_eval_is_rejected(self) -> None:
        result = validate_metrics(
            {"accuracy": 0.9},
            metric_key="accuracy",
            direction="maximize",
            n_eval=0,
        )
        assert "metric_n_eval" in _codes(result)

    def test_positive_n_eval_passes(self) -> None:
        result = validate_metrics(
            {"accuracy": 0.9},
            metric_key="accuracy",
            direction="maximize",
            n_eval=32,
        )
        assert result.ok is True

    def test_unknown_source_is_allowed(self) -> None:
        result = validate_metrics({"accuracy": 0.9}, metric_key="accuracy")
        assert result.ok is True
        assert result.warnings == []

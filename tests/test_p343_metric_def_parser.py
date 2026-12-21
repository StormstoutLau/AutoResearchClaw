"""P-343: METRIC_DEF parser must keep multi-word metric names intact."""

from __future__ import annotations

from researchclaw.pipeline.codegen_evidence import (
    entrypoint_contract_issues,
    entrypoint_metric_name,
)

FULL = "Change-point detection F1 score"

VALID_MAIN = (
    "def main() -> None:\n"
    f"    print('METRIC_DEF: {FULL}')\n"
    f"    print('{FULL}: 0.5')\n"
    "    print('METRICS_JSON: {\"metric\": \"Change-point detection F1 score\", "
    "\"value\": 0.5, \"n_eval\": 1, \"per_condition\": {\"main\": 0.5}, "
    "\"source\": \"measured\", \"aggregation\": \"mean\"}')\n"
    "\n"
    "\n"
    "if __name__ == '__main__':\n"
    "    main()\n"
)


def test_metric_name_keeps_spaces() -> None:
    assert entrypoint_metric_name(VALID_MAIN) == FULL


def test_metric_name_stops_at_pipe() -> None:
    code = f'print("METRIC_DEF: {FULL} | direction=higher | desc=x")\n'
    assert entrypoint_metric_name(code) == FULL


def test_metric_name_strips_trailing_punctuation() -> None:
    code = f'print("METRIC_DEF: {FULL};")\n'
    assert entrypoint_metric_name(code) == FULL


def test_metric_name_single_token_unchanged() -> None:
    assert entrypoint_metric_name('print("METRIC_DEF: accuracy")\n') == "accuracy"


def test_dynamic_metric_expression_is_unparseable() -> None:
    code = 'print("METRIC_DEF:" + metric_name)\n'
    assert entrypoint_metric_name(code) == ""


def test_full_name_entrypoint_passes_contract() -> None:
    assert entrypoint_contract_issues(VALID_MAIN, FULL) == []

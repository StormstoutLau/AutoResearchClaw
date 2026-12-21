"""P-402: Stage 10 primary-metric output contract and Stage 12 structured reads.

Pins:
- sandbox backends expose the exact per-call project directory;
- Stage 12 resolves that directory (interface or unique ``_project_*``),
  preserves structured ``results.json`` and never guesses among multiple dirs;
- entrypoint gate rejects old ``METRIC_DEF``-only main.py files, accepts
  canonical f-string/literal/format variants, and feeds issues back to repair;
- Stage 12 consumes ``METRICS_JSON`` only on exact metric match, with
  structured fields taking precedence and no heuristic alias mapping.
"""

from __future__ import annotations

import json
import logging
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from researchclaw.config import SandboxConfig
from researchclaw.experiment.docker_sandbox import DockerSandbox
from researchclaw.experiment.sandbox import ExperimentSandbox
from researchclaw.pipeline.entrypoint_contract import (
    ENTRYPOINT_METRIC_VALUE_MISSING,
    ENTRYPOINT_METRICS_JSON_MISSING,
    build_entrypoint_prompt,
    entrypoint_issue_details,
    entrypoint_issues,
    metric_output_issues,
)
from researchclaw.pipeline.metric_contract import candidate_keys, metric_values_tagged
from researchclaw.pipeline.stage10_preflight import _entrypoint_issues as _preflight_ep
from researchclaw.pipeline.stage_impls._execution import (
    _resolve_sandbox_project_dir,
)
from researchclaw.prompts import PromptManager

PRIMARY = "adjusted_detection_delay_at_fixed_fap"
CONDITIONS = [
    "tau_kl_only_coarse_screen_ablation",
    "random_adjoint_direction_control_ablation",
    "e_divisive_means_output_baseline",
    "external_volatility_hmm_baseline",
    "adjoint_compressibility_pressure_monitor",
    "tau_kl_frechet_adjoint_hierarchical_monitor",
]
PER_CONDITION = {
    name: value
    for name, value in zip(CONDITIONS, [12.0, 14.0, 11.0, 13.0, 12.5, 13.5])
}
MEAN_VALUE = sum(PER_CONDITION.values()) / len(PER_CONDITION)

OLD_MAIN = (
    "def run() -> None:\n"
    f'    print("METRIC_DEF: {PRIMARY}")\n'
    "    print('tau_kl_only_coarse_screen_ablation_delay_mean: 107.0')\n"
    "\n"
    "\n"
    'if __name__ == "__main__":\n'
    "    run()\n"
)

CANONICAL_MAIN = (
    "import json\n"
    "\n"
    "\n"
    "def run() -> None:\n"
    "    value = 12.666667\n"
    f'    print("METRIC_DEF: {PRIMARY} | direction=lower | desc=test")\n'
    f'    print(f"{PRIMARY}: {{value:.6f}}")\n'
    '    print("METRICS_JSON: " + json.dumps({"metric": "'
    + PRIMARY
    + '", "value": value, "n_eval": 36, '
    '"per_condition": {"a": 12.0}, "source": "measured", '
    '"aggregation": "mean"}))\n'
    "\n"
    "\n"
    'if __name__ == "__main__":\n'
    "    run()\n"
)


# ---------------------------------------------------------------------------
# S-1: sandbox exposes last_project_dir
# ---------------------------------------------------------------------------


def test_local_sandbox_last_project_dir_tracks_each_call(tmp_path: Path) -> None:
    project = tmp_path / "project"
    project.mkdir()
    (project / "main.py").write_text(
        "print('accuracy: 1.0')\n", encoding="utf-8",
    )
    sandbox = ExperimentSandbox(
        SandboxConfig(python_path=sys.executable), tmp_path / "sandbox",
    )
    assert sandbox.last_project_dir is None

    first = sandbox.run_project(project, timeout_sec=30)
    assert first.returncode == 0
    assert sandbox.last_project_dir == (tmp_path / "sandbox" / "_project_1")

    second = sandbox.run_project(project, timeout_sec=30)
    assert second.returncode == 0
    assert sandbox.last_project_dir == (tmp_path / "sandbox" / "_project_2")


def test_docker_sandbox_last_project_dir_updates_on_early_return(
    tmp_path: Path,
) -> None:
    project = tmp_path / "project"
    project.mkdir()
    (project / "main.py").write_text("print(1)\n", encoding="utf-8")
    sandbox = DockerSandbox(SimpleNamespace(), tmp_path / "docker")
    assert sandbox.last_project_dir is None

    first = sandbox.run_project(project, entry_point="../escape.py")
    assert first.returncode == -1
    assert sandbox.last_project_dir == (
        tmp_path / "docker" / "_docker_project_1"
    )
    second = sandbox.run_project(project, entry_point="../escape.py")
    assert second.returncode == -1
    assert sandbox.last_project_dir == (
        tmp_path / "docker" / "_docker_project_2"
    )


# ---------------------------------------------------------------------------
# S-2: structured result discovery and preservation
# ---------------------------------------------------------------------------


def test_resolve_project_dir_prefers_last_project_dir(tmp_path: Path) -> None:
    runs = tmp_path / "stage-12" / "runs"
    (runs / "sandbox" / "_project_1").mkdir(parents=True)
    (runs / "sandbox" / "_project_2").mkdir(parents=True)
    custom = tmp_path / "custom_project"
    custom.mkdir()
    sandbox = SimpleNamespace(last_project_dir=custom)

    assert _resolve_sandbox_project_dir(sandbox, runs) == custom


def test_resolve_project_dir_unique_fallback(tmp_path: Path) -> None:
    runs = tmp_path / "stage-12" / "runs"
    expected = runs / "sandbox" / "_project_1"
    expected.mkdir(parents=True)

    assert _resolve_sandbox_project_dir(SimpleNamespace(), runs) == expected


def test_resolve_project_dir_refuses_multiple_with_warning(
    tmp_path: Path, caplog: pytest.LogCaptureFixture,
) -> None:
    runs = tmp_path / "stage-12" / "runs"
    (runs / "sandbox" / "_project_1").mkdir(parents=True)
    (runs / "sandbox" / "_project_2").mkdir(parents=True)
    with caplog.at_level(logging.WARNING):
        assert _resolve_sandbox_project_dir(SimpleNamespace(), runs) is None
    assert "multiple sandbox project dirs" in caplog.text


def _write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def _stage_dirs(tmp_path: Path) -> tuple[Path, Path]:
    run_dir = tmp_path / "run"
    stage_dir = run_dir / "stage-12"
    stage_dir.mkdir(parents=True)
    _write_json(run_dir / "stage-10" / "metric_source.json", {"metric": PRIMARY})
    _write_json(
        run_dir / "stage-11" / "metric_expectation.json",
        {
            "metric": PRIMARY,
            "direction": "lower",
            "baseline": 35.0,
            "canary": 15.0,
            "expected_conditions": 6,
        },
    )
    return stage_dir, run_dir


def _result(
    metrics: dict, *, stdout: str = "", elapsed: float = 120.0,
) -> MagicMock:
    result = MagicMock()
    result.returncode = 0
    result.timed_out = False
    result.metrics = metrics
    result.stdout = stdout
    result.stderr = ""
    result.elapsed_sec = elapsed
    return result


def _run_stage12(
    stage_dir: Path,
    run_dir: Path,
    result_mock: MagicMock,
    *,
    last_project_dir: object = None,
    include_attr: bool = True,
):
    from researchclaw.pipeline.stage_impls._execution import (
        _execute_experiment_run,
    )

    class _Sandbox:
        def __init__(self) -> None:
            if include_attr:
                self.last_project_dir = last_project_dir

        def run(self, *args, **kwargs):  # noqa: ANN002, ANN003
            return result_mock

        def run_project(self, *args, **kwargs):  # noqa: ANN002, ANN003
            return result_mock

    config = MagicMock()
    config.experiment.mode = "sandbox"
    config.experiment.time_budget_sec = 7200
    config.experiment.metric_key = "primary_metric"
    config.experiment.metric_direction = "minimize"
    config.experiment.sandbox.python_path = "python3"
    with patch(
        "researchclaw.experiment.factory.create_sandbox",
        return_value=_Sandbox(),
    ), patch(
        "researchclaw.pipeline.stage_impls._execution._ensure_sandbox_deps",
    ), patch(
        "researchclaw.pipeline.stage_impls._execution._read_prior_artifact",
        return_value="",
    ), patch(
        "researchclaw.pipeline.stage_impls._execution._utcnow_iso",
        return_value="2026-01-01T00:00:00Z",
    ):
        return _execute_experiment_run(
            stage_dir, run_dir, config, MagicMock(), llm=None, prompts=None,
        )


def _contract(stage_dir: Path) -> dict:
    return json.loads(
        (stage_dir / "metric_contract.json").read_text(encoding="utf-8"),
    )


def _structured_results(count: int = 6, *, n_eval: int | None = 36) -> dict:
    payload: dict = {
        "hyperparameters": {"seeds": 3},
        "conditions": {
            name: {"seeds_run": 3, "delay": 10.0 + index, "ok": True}
            for index, name in enumerate(CONDITIONS[:count])
        },
    }
    if n_eval is not None:
        payload["n_eval"] = n_eval
    return payload


def test_stage12_reads_project_1_results_and_preserves_conditions(
    tmp_path: Path,
) -> None:
    stage_dir, run_dir = _stage_dirs(tmp_path)
    project = stage_dir / "runs" / "sandbox" / "_project_1"
    structured = _structured_results()
    _write_json(project / "results.json", structured)

    outcome = _run_stage12(
        stage_dir, run_dir, _result({PRIMARY: 12.0}),
        last_project_dir=None, include_attr=False,
    )

    assert outcome.status.value == "done", outcome.error
    copied = json.loads(
        (stage_dir / "runs" / "results.json").read_text(encoding="utf-8"),
    )
    assert copied == structured
    assert len(copied["conditions"]) == 6
    run_payload = json.loads(
        (stage_dir / "runs" / "run-1.json").read_text(encoding="utf-8"),
    )
    assert run_payload["structured_results"]["conditions"] == structured["conditions"]
    contract = _contract(stage_dir)
    assert contract["ok"] is True
    assert contract["resolved_key"] == PRIMARY
    assert contract["resolved_source"] == "metric_source"
    assert contract["n_eval"] == 36
    assert contract["per_condition_count"] == 6
    assert contract["failures"] == []
    declaration = json.loads(
        (stage_dir / "metric_declaration.json").read_text(encoding="utf-8"),
    )
    assert declaration["metric"] == PRIMARY
    assert declaration["source"] == "expectation"
    assert declaration["direction"] == "minimize"
    assert "direction_declaration_missing" not in declaration


def test_stage12_structured_condition_count_matches_plan(tmp_path: Path) -> None:
    stage_dir, run_dir = _stage_dirs(tmp_path)
    project = stage_dir / "runs" / "sandbox" / "_project_1"
    _write_json(project / "results.json", _structured_results(count=5))

    outcome = _run_stage12(
        stage_dir, run_dir, _result({PRIMARY: 12.0}),
        last_project_dir=project,
    )

    assert outcome.status.value == "failed"
    assert outcome.exit_class == "metric_invalid"
    failures = _contract(stage_dir)["failures"]
    assert "metric_condition_count" in [item["code"] for item in failures]
    assert any(
        "plan expects 6 conditions; results expose 5" in item["detail"]
        for item in failures
    )


def test_stage12_condition_count_six_passes(tmp_path: Path) -> None:
    stage_dir, run_dir = _stage_dirs(tmp_path)
    project = stage_dir / "runs" / "sandbox" / "_project_1"
    _write_json(project / "results.json", _structured_results(count=6))

    outcome = _run_stage12(
        stage_dir, run_dir, _result({PRIMARY: 12.0}),
        last_project_dir=project,
    )

    assert outcome.status.value == "done", outcome.error
    assert _contract(stage_dir)["per_condition_count"] == 6


def test_stage12_stdout_fallback_warns_when_structured_missing(
    tmp_path: Path, caplog: pytest.LogCaptureFixture,
) -> None:
    stage_dir, run_dir = _stage_dirs(tmp_path)
    project = stage_dir / "runs" / "sandbox" / "_project_1"
    project.mkdir(parents=True)

    with caplog.at_level(logging.WARNING):
        outcome = _run_stage12(
            stage_dir, run_dir,
            _result({PRIMARY: 12.0}, stdout=f"{PRIMARY}: 12.0\n"),
            last_project_dir=project,
        )

    assert outcome.status.value == "done", outcome.error
    assert "falling back to stdout_parsed" in caplog.text
    results = json.loads(
        (stage_dir / "runs" / "results.json").read_text(encoding="utf-8"),
    )
    assert results["source"] == "stdout_parsed"


# ---------------------------------------------------------------------------
# S-3: entrypoint static gate
# ---------------------------------------------------------------------------


def test_old_metric_def_only_main_reports_both_new_issues() -> None:
    codes = {
        issue.code
        for issue in entrypoint_issue_details(OLD_MAIN, metric=PRIMARY)
    }
    assert {ENTRYPOINT_METRIC_VALUE_MISSING, ENTRYPOINT_METRICS_JSON_MISSING} <= codes
    assert {
        issue.code for issue in metric_output_issues(OLD_MAIN, PRIMARY)
    } == {ENTRYPOINT_METRIC_VALUE_MISSING, ENTRYPOINT_METRICS_JSON_MISSING}


def test_complete_canonical_main_passes_metric_output_checks() -> None:
    issues = entrypoint_issue_details(CANONICAL_MAIN, metric=PRIMARY)
    assert issues == []


@pytest.mark.parametrize(
    "code",
    [
        (
            "def run() -> None:\n"
            "    print('METRIC_DEF: accuracy | direction=higher')\n"
            "    print('accuracy: 0.5')\n"
            "    print('METRICS_JSON: {\"metric\": \"accuracy\", \"value\": 0.5}')\n"
            "\n\n"
            "if __name__ == '__main__':\n"
            "    run()\n"
        ),
        (
            "def run() -> None:\n"
            "    print('METRIC_DEF: accuracy | direction=higher')\n"
            "    value = 0.5\n"
            "    print('accuracy: {:.4f}'.format(value))\n"
            "    print('METRICS_JSON: {}'.format('{\"metric\": \"accuracy\"}'))\n"
            "\n\n"
            "if __name__ == '__main__':\n"
            "    run()\n"
        ),
        (
            "def run() -> None:\n"
            "    print('METRIC_DEF: accuracy | direction=higher')\n"
            "    value = 0.5\n"
            "    print('accuracy: %.4f' % value)\n"
            "    print('METRICS_JSON: %s' % '{\"metric\": \"accuracy\"}')\n"
            "\n\n"
            "if __name__ == '__main__':\n"
            "    run()\n"
        ),
        (
            "METRIC = 'accuracy'\n"
            "\n\n"
            "def run() -> None:\n"
            "    print('METRIC_DEF: accuracy | direction=higher')\n"
            "    value = 0.5\n"
            "    print(f'{METRIC}: {value:.4f}')\n"
            "    print('METRICS_JSON: {\"metric\": \"accuracy\"}')\n"
            "\n\n"
            "if __name__ == '__main__':\n"
            "    run()\n"
        ),
        (
            "NAME = 'accuracy'\n"
            "\n\n"
            "def run() -> None:\n"
            "    print('METRIC_DEF: accuracy | direction=higher')\n"
            "    value = 0.5\n"
            "    print('{}: {:.4f}'.format(NAME, value))\n"
            "    print('METRICS_JSON: {}'.format('{\"metric\": \"accuracy\"}'))\n"
            "\n\n"
            "if __name__ == '__main__':\n"
            "    run()\n"
        ),
    ],
)
def test_entrypoint_metric_output_variants_pass(code: str) -> None:
    assert entrypoint_issue_details(code, metric="accuracy") == []


def test_entrypoint_metric_lines_written_to_file_are_rejected() -> None:
    code = (
        "def run() -> None:\n"
        "    print('METRIC_DEF: accuracy | direction=higher')\n"
        "    with open('results.txt', 'w', encoding='utf-8') as fh:\n"
        "        fh.write('accuracy: 0.5\\n')\n"
        "        fh.write('METRICS_JSON: {\"metric\": \"accuracy\"}\\n')\n"
        "\n\n"
        "if __name__ == '__main__':\n"
        "    run()\n"
    )
    assert {
        issue.code for issue in metric_output_issues(code, "accuracy")
    } == {ENTRYPOINT_METRIC_VALUE_MISSING, ENTRYPOINT_METRICS_JSON_MISSING}


def test_entrypoint_metric_lines_written_to_stdout_are_accepted() -> None:
    code = (
        "import sys\n"
        "\n\n"
        "def run() -> None:\n"
        "    print('METRIC_DEF: accuracy | direction=higher')\n"
        "    sys.stdout.write('accuracy: 0.5\\n')\n"
        "    sys.stdout.write('METRICS_JSON: {\"metric\": \"accuracy\"}\\n')\n"
        "\n\n"
        "if __name__ == '__main__':\n"
        "    run()\n"
    )
    assert entrypoint_issue_details(code, metric="accuracy") == []


def test_entrypoint_metric_comparison_uses_normalize_metric() -> None:
    name = "Change-point detection F1 score"
    code = (
        "def run() -> None:\n"
        f"    print({name!r})\n"
        "    print('change_point_detection_f1_score: 0.9')\n"
        "    print('METRICS_JSON: {\"metric\": \"Change-point detection F1 score\"}')\n"
        "\n\n"
        "if __name__ == '__main__':\n"
        "    run()\n"
    ).replace(f"print({name!r})", f"print('METRIC_DEF: {name}')")
    assert entrypoint_issue_details(code, metric=name) == []


def test_metric_none_keeps_legacy_entrypoint_behavior() -> None:
    legacy = (
        "def run() -> None:\n"
        "    print('METRIC_DEF: accuracy | direction=higher')\n"
        "    print('accuracy: 0.5')\n"
        "\n\n"
        "if __name__ == '__main__':\n"
        "    run()\n"
    )
    assert entrypoint_issues(legacy) == []
    assert entrypoint_issues(legacy, metric="accuracy") == [
        "main.py never prints a METRICS_JSON: line",
    ]


def test_stage10_preflight_surfaces_new_entrypoint_codes() -> None:
    old_issues = _preflight_ep({"main.py": OLD_MAIN}, PRIMARY)
    codes = {issue.code for issue in old_issues}
    assert {ENTRYPOINT_METRIC_VALUE_MISSING, ENTRYPOINT_METRICS_JSON_MISSING} <= codes
    assert _preflight_ep({"main.py": CANONICAL_MAIN}, PRIMARY) == []


def test_synthesize_entrypoint_with_metric_passes_gate() -> None:
    from researchclaw.pipeline.entrypoint_contract import synthesize_entrypoint

    code = synthesize_entrypoint(
        {"models.py": "def main():\n    return {'accuracy': 0.5}\n"},
        "accuracy",
    )
    assert code is not None
    assert "METRICS_JSON:" in code
    assert entrypoint_issue_details(code, metric="accuracy") == []
    compile(code, "main.py", "exec")


def test_synthesized_driver_does_not_fabricate_contract_fields() -> None:
    from researchclaw.pipeline.entrypoint_contract import synthesize_entrypoint

    code = synthesize_entrypoint(
        {"models.py": "def main():\n    return {'accuracy': 0.5}\n"},
        "accuracy",
    )
    assert code is not None
    assert '"n_eval"' not in code
    assert '"per_condition"' not in code
    assert '"aggregation"' not in code
    assert '"source": "synthesized_driver"' in code


def test_checkpoint_save_with_metric_rejects_legacy_main(tmp_path: Path) -> None:
    from researchclaw.pipeline.entrypoint_checkpoint import save

    legacy = (
        "def run() -> None:\n"
        "    print('METRIC_DEF: accuracy')\n"
        "    print('accuracy: 0.5')\n"
        "\n\n"
        "if __name__ == '__main__':\n"
        "    run()\n"
    )
    assert save(tmp_path, legacy, source="initial", metric="accuracy") is None
    # Calls without a metric keep legacy compatibility.
    assert save(tmp_path, legacy, source="initial") is not None


def test_entrypoint_prompt_states_aggregation_and_gate_rejection() -> None:
    prompt = build_entrypoint_prompt(
        topic="t", metric=PRIMARY, files={"config.py": "X = 1\n"},
    )
    for field in (
        "metric", "value", "n_eval", "per_condition", "source", "aggregation",
    ):
        assert field in prompt
    assert "macro mean" in prompt
    assert "returned for repair" in prompt


def test_generate_entrypoint_feeds_new_issue_back_to_retry() -> None:
    from researchclaw.pipeline.stage_impls._code_generation import (
        _generate_entrypoint,
    )

    class _LLM:
        def __init__(self) -> None:
            self.responses = [OLD_MAIN, CANONICAL_MAIN]
            self.calls: list[dict] = []

        def chat(self, messages, **kwargs):  # noqa: ANN001, ANN003
            self.calls.append({"messages": messages, **kwargs})
            content = self.responses[min(len(self.calls) - 1, 1)]
            return SimpleNamespace(
                content=f"```python\n{content}```\n",
                truncated=False,
                finish_reason="stop",
                total_tokens=0,
            )

    llm = _LLM()
    code = _generate_entrypoint(
        llm, PromptManager(), topic="t", metric=PRIMARY,
        files={"config.py": "X = 1\n"}, max_attempts=2,
    )
    assert "METRICS_JSON:" in code
    assert len(llm.calls) == 2
    retry_prompt = llm.calls[1]["messages"][0]["content"]
    assert "primary metric value line" in retry_prompt
    assert "METRICS_JSON" in retry_prompt


# ---------------------------------------------------------------------------
# S-5: METRICS_JSON exact consumption and fail-closed behavior
# ---------------------------------------------------------------------------


def _metrics_json_stdout(
    metric: str, value: float, *, n_eval: int = 36,
    per_condition: dict | None = None,
) -> str:
    payload = {
        "metric": metric,
        "value": value,
        "n_eval": n_eval,
        "per_condition": per_condition or PER_CONDITION,
        "source": "measured",
        "aggregation": "mean",
    }
    return (
        f"{metric}: {value:.6f}\n"
        f"METRICS_JSON: {json.dumps(payload)}\n"
    )


def test_stage12_metrics_json_exact_consumes_value_n_eval_and_conditions(
    tmp_path: Path,
) -> None:
    stage_dir, run_dir = _stage_dirs(tmp_path)
    metrics = {
        f"{name}_delay_mean": value
        for name, value in PER_CONDITION.items()
    }
    outcome = _run_stage12(
        stage_dir, run_dir,
        _result(metrics, stdout=_metrics_json_stdout(PRIMARY, MEAN_VALUE)),
        last_project_dir=None, include_attr=False,
    )

    assert outcome.status.value == "done", outcome.error
    contract = _contract(stage_dir)
    assert contract["ok"] is True
    assert contract["resolved_key"] == PRIMARY
    assert contract["resolved_source"] == "metric_source"
    assert contract["values"] == [pytest.approx(MEAN_VALUE)]
    assert contract["layer"] == "top"
    assert contract["matched_candidate"] == PRIMARY
    assert contract["n_eval"] == 36
    assert contract["per_condition_count"] == 6
    assert contract["aggregation"] == "mean"
    assert contract["failures"] == []


def test_stage12_metrics_json_mismatch_is_ignored(
    tmp_path: Path, caplog: pytest.LogCaptureFixture,
) -> None:
    stage_dir, run_dir = _stage_dirs(tmp_path)
    metrics = {
        f"{name}_delay_mean": value
        for name, value in PER_CONDITION.items()
    }
    with caplog.at_level(logging.WARNING):
        outcome = _run_stage12(
            stage_dir, run_dir,
            _result(metrics, stdout=_metrics_json_stdout("wrong_metric", 9.0)),
            last_project_dir=None, include_attr=False,
        )

    assert outcome.status.value == "failed"
    contract = _contract(stage_dir)
    codes = [item["code"] for item in contract["failures"]]
    assert "metric_missing" in codes
    assert "does not match resolved metric" in caplog.text
    assert contract["n_eval"] is None
    assert contract["per_condition_count"] == 0
    assert contract["values"] == []


def test_stage12_structured_fields_win_over_metrics_json(tmp_path: Path) -> None:
    stage_dir, run_dir = _stage_dirs(tmp_path)
    project = stage_dir / "runs" / "sandbox" / "_project_1"
    _write_json(
        project / "results.json",
        {
            "conditions": {
                name: {"delay": value}
                for name, value in PER_CONDITION.items()
            },
            "n_eval": 36,
        },
    )
    # Mismatched payload fields must not override structured n_eval/count.
    stdout = (
        f"{PRIMARY}: 12.666667\n"
        "METRICS_JSON: "
        + json.dumps({
            "metric": PRIMARY,
            "value": 12.666667,
            "n_eval": 99,
            "per_condition": {"a": 1.0, "b": 2.0},
            "aggregation": "weighted",
        })
        + "\n"
    )
    outcome = _run_stage12(
        stage_dir, run_dir,
        _result({PRIMARY: 12.666667}, stdout=stdout),
        last_project_dir=project,
    )

    assert outcome.status.value == "done", outcome.error
    contract = _contract(stage_dir)
    # Structured fields take precedence: n_eval=36 and count=6 even though the
    # matched METRICS_JSON payload carries different diagnostics.
    assert contract["n_eval"] == 36
    assert contract["per_condition_count"] == 6
    assert contract["aggregation"] == "weighted"
    assert contract["ok"] is True, contract["failures"]


def test_stage12_metrics_json_mismatch_does_not_use_payload_fields(
    tmp_path: Path,
) -> None:
    stage_dir, run_dir = _stage_dirs(tmp_path)
    outcome = _run_stage12(
        stage_dir, run_dir,
        _result(
            {f"{CONDITIONS[0]}_delay_mean": 12.0},
            stdout=_metrics_json_stdout("other_metric", 12.0, n_eval=99),
        ),
        last_project_dir=None, include_attr=False,
    )
    assert outcome.status.value == "failed"
    contract = _contract(stage_dir)
    codes = [item["code"] for item in contract["failures"]]
    assert "metric_missing" in codes
    assert contract["n_eval"] is None
    assert contract["per_condition_count"] == 0


def test_stage12_p348_short_precision_regression(tmp_path: Path) -> None:
    run_dir = tmp_path / "run"
    stage_dir = run_dir / "stage-12"
    stage_dir.mkdir(parents=True)
    _write_json(run_dir / "stage-10" / "metric_source.json", {"metric": "precision"})
    _write_json(
        run_dir / "stage-11" / "metric_expectation.json",
        {"metric": "precision", "direction": "higher", "baseline": 0.5},
    )
    outcome = _run_stage12(
        stage_dir, run_dir,
        _result({"precision_mean": 0.9}),
        last_project_dir=None, include_attr=False,
    )
    assert outcome.status.value == "done", outcome.error
    contract = _contract(stage_dir)
    assert contract["ok"] is True
    assert contract["matched_candidate"] == "precision"
    assert contract["layer"] == "mean"
    assert contract["values"] == [pytest.approx(0.9)]


def test_no_heuristic_alias_for_long_primary_metric() -> None:
    keys = candidate_keys(PRIMARY)
    assert "delay" not in keys
    assert metric_values_tagged(
        {"tau_kl_only_coarse_screen_ablation_delay_mean": 12.0},
        keys,
    ) == []

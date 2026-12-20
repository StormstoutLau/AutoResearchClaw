"""P-348: Stage 12 metric contract resolution (T-1..T-17).

The B-station run exposed ``metric_key`` being read from
``config.experiment.metric_key`` only, so a blueprint-declared full name never
matched the short result key and the config placeholder failed as
``metric_missing``.  These tests pin the four-tier resolver, the name
normalisation, the layer selection, the direction resolution and the Stage 12
exit wiring.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from researchclaw.pipeline import metric_contract as metric_contract_module
from researchclaw.pipeline.metric_contract import (
    LayerSelection,
    MetricResolution,
    candidate_keys,
    metric_values,
    metric_values_tagged,
    plan_metric,
    resolve_contract_direction,
    resolve_contract_metric,
    select_layer,
)

FULL_NAME = "Change-point detection F1 score"


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------


def _config(metric_key: str = "primary_metric", direction: str = "minimize"):
    return SimpleNamespace(
        experiment=SimpleNamespace(
            metric_key=metric_key,
            metric_direction=direction,
        ),
    )


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _write_json(path: Path, data: object) -> None:
    _write(path, json.dumps(data))


def _stage12_config(
    metric_key: str = "primary_metric", direction: str = "minimize",
) -> MagicMock:
    cfg = MagicMock()
    cfg.experiment.mode = "sandbox"
    cfg.experiment.time_budget_sec = 7200
    cfg.experiment.metric_key = metric_key
    cfg.experiment.metric_direction = direction
    cfg.experiment.sandbox.python_path = "python3"
    return cfg


def _stage12_result(
    metrics: dict, *, elapsed: float = 120.0, stdout: str = "Training complete",
) -> MagicMock:
    result = MagicMock()
    result.returncode = 0
    result.timed_out = False
    result.metrics = metrics
    result.stdout = stdout
    result.stderr = ""
    result.elapsed_sec = elapsed
    return result


def _run_stage12(stage_dir: Path, run_dir: Path, config, result_mock):
    """Invoke Stage 12 with a mocked sandbox (same pattern as P-247 tests)."""
    from researchclaw.pipeline.stage_impls._execution import _execute_experiment_run

    mock_sandbox = MagicMock()
    mock_sandbox.run.return_value = result_mock
    mock_sandbox.run_project.return_value = result_mock
    with patch(
        "researchclaw.experiment.factory.create_sandbox", return_value=mock_sandbox,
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


def _stage_dirs(tmp_path: Path) -> tuple[Path, Path]:
    run_dir = tmp_path / "run"
    stage_dir = run_dir / "stage-12"
    stage_dir.mkdir(parents=True)
    return stage_dir, run_dir


def _audit_payload(stage_dir: Path) -> dict:
    return json.loads((stage_dir / "metric_contract.json").read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------
# U-1 / T-1..T-4: four-tier priority
# ---------------------------------------------------------------------------


def test_t1_metric_source_is_the_first_tier(tmp_path: Path) -> None:
    _write_json(tmp_path / "stage-10" / "metric_source.json", {"metric": "auroc"})
    _write(tmp_path / "stage-09" / "exp_plan.yaml", "metrics: [f1]\n")
    resolution = resolve_contract_metric(tmp_path, _config("accuracy"))
    assert resolution == MetricResolution("auroc", "metric_source", False, ("auroc",))


def test_t2_plan_tier_reads_plural_metrics(tmp_path: Path) -> None:
    _write(
        tmp_path / "stage-09" / "exp_plan.yaml",
        "metrics:\n  - primary_metric\n  - change_point_detection_f1_score\n",
    )
    resolution = resolve_contract_metric(tmp_path, _config("accuracy"))
    assert resolution.source == "exp_plan"
    assert resolution.key == "change_point_detection_f1_score"
    assert plan_metric("metrics:\n  - auroc\n  - f1\n") == "auroc"


def test_t3_placeholder_tiers_are_skipped(tmp_path: Path) -> None:
    _write_json(
        tmp_path / "stage-10" / "metric_source.json", {"metric": "primary_metric"},
    )
    _write(tmp_path / "stage-09" / "exp_plan.yaml", "metrics: [primary_metric]\n")
    _write_json(
        tmp_path / "stage-11" / "metric_expectation.json",
        {"metric": "primary_metric"},
    )
    resolution = resolve_contract_metric(tmp_path, _config("primary_metric"))
    assert resolution.key == ""
    assert resolution.source == "missing"
    assert resolution.placeholder_seen is True


def test_t4_expectation_config_and_all_missing(tmp_path: Path) -> None:
    _write_json(
        tmp_path / "stage-11" / "metric_expectation.json", {"metric": "auroc"},
    )
    assert resolve_contract_metric(tmp_path, _config("accuracy")).source == "expectation"

    empty = tmp_path / "empty"
    empty.mkdir()
    assert resolve_contract_metric(empty, _config("accuracy")).source == "config"
    missing = resolve_contract_metric(empty, _config(""))
    assert (missing.key, missing.source) == ("", "missing")
    assert missing.placeholder_seen is False


def test_eh1_broken_metric_source_falls_through(tmp_path: Path) -> None:
    _write(tmp_path / "stage-10" / "metric_source.json", "{not json")
    assert resolve_contract_metric(tmp_path, _config("auroc")).source == "config"


def test_eh3_broken_exp_plan_falls_through(tmp_path: Path) -> None:
    _write(tmp_path / "stage-09" / "exp_plan.yaml", "metrics: [")
    assert resolve_contract_metric(tmp_path, _config("auroc")).source == "config"


# ---------------------------------------------------------------------------
# U-2 / T-5..T-8: name normalisation
# ---------------------------------------------------------------------------


def test_t5_full_name_hits_short_and_path_keys() -> None:
    keys = candidate_keys(FULL_NAME)
    assert keys == (FULL_NAME, "change_point_detection_f1_score", "f1")
    assert metric_values_tagged({"f1": 0.42}, keys) == [("f1", "top", 0.42)]
    assert metric_values_tagged({"cond/a/f1": 0.5}, keys) == [("f1", "path", 0.5)]
    assert metric_values_tagged({"f1_mean": 0.5}, keys) == [("f1", "mean", 0.5)]


def test_t6_ambiguity_is_reported_by_stage12(tmp_path: Path) -> None:
    stage_dir, run_dir = _stage_dirs(tmp_path)
    _write_json(run_dir / "stage-10" / "metric_source.json", {"metric": "F1 macro"})
    result = _stage12_result({"f1_macro": 0.3, "macro": 0.9})
    outcome = _run_stage12(stage_dir, run_dir, _stage12_config("primary_metric"), result)
    assert outcome.status.value == "failed"
    assert "metric_ambiguous" in (outcome.error or "")
    codes = [failure["code"] for failure in _audit_payload(stage_dir)["failures"]]
    assert "metric_ambiguous" in codes


def test_t7_short_name_does_not_match_longer_key() -> None:
    assert metric_values_tagged({"f1_macro": 0.5}, candidate_keys("f1 score")) == []
    assert metric_values_tagged({"f1_macro": 0.5}, ("f1",)) == []


def test_t8_empty_and_symbolic_names_are_safe() -> None:
    assert candidate_keys("") == ()
    assert candidate_keys("   ") == ()
    assert candidate_keys(" --- ") == ()
    assert metric_values_tagged({}, ()) == []


# ---------------------------------------------------------------------------
# U-3 / T-9..T-12: layer selection
# ---------------------------------------------------------------------------


def test_t9_path_layer_wins() -> None:
    tagged = [("f1", "top", 0.0), ("f1", "path", 0.45), ("f1", "mean", 0.3)]
    assert select_layer(tagged) == LayerSelection("path", "f1", (0.45,))


def test_t10_mean_layer_is_second() -> None:
    tagged = [("f1", "top", 0.0), ("f1", "mean", 0.3)]
    assert select_layer(tagged) == LayerSelection("mean", "f1", (0.3,))


def test_t11_top_layer_is_last_resort() -> None:
    assert select_layer([("f1", "top", 0.7)]) == LayerSelection("top", "f1", (0.7,))
    assert select_layer([]) == LayerSelection("", "", ())


def test_t12_top_level_degenerate_is_rejected(tmp_path: Path) -> None:
    stage_dir, run_dir = _stage_dirs(tmp_path)
    _write_json(run_dir / "stage-10" / "metric_source.json", {"metric": "f1"})
    result = _stage12_result({"f1": 0.0, "n_predictions": 10})
    outcome = _run_stage12(stage_dir, run_dir, _stage12_config("f1"), result)
    assert outcome.status.value == "failed"
    codes = [failure["code"] for failure in _audit_payload(stage_dir)["failures"]]
    assert "metric_top_level_degenerate" in codes


# ---------------------------------------------------------------------------
# U-4 / T-13..T-15: direction, Stage 09 warning, Stage 12 placeholder
# ---------------------------------------------------------------------------


def test_t13_direction_sources(tmp_path: Path) -> None:
    blueprint = tmp_path / "blueprint"
    _write_json(
        blueprint / "stage-10" / "metric_source.json", {"metric": "f1"},
    )
    _write(
        blueprint / "stage-10" / "blueprint.yaml",
        "metric: f1\nhigher_is_better: true\n",
    )
    assert resolve_contract_direction(
        blueprint, _config(direction="minimize"),
    ) == ("maximize", "blueprint")

    # DESIGN §5.4: the blueprint tier is gated on metric_source.json; without
    # it a stale blueprint must not outrank the plan.
    ungated = tmp_path / "ungated"
    _write(
        ungated / "stage-10" / "blueprint.yaml",
        "metric: f1\nhigher_is_better: true\n",
    )
    _write(
        ungated / "stage-09" / "exp_plan.yaml",
        "metrics:\n  - name: f1\n    direction: minimize\n",
    )
    assert resolve_contract_direction(
        ungated, _config(direction="maximize"),
    ) == ("minimize", "exp_plan")

    plan = tmp_path / "plan"
    _write(
        plan / "stage-09" / "exp_plan.yaml",
        "metrics:\n  - name: f1\n    direction: maximize\n",
    )
    assert resolve_contract_direction(
        plan, _config(direction="minimize"),
    ) == ("maximize", "exp_plan")

    expectation = tmp_path / "expectation"
    _write_json(
        expectation / "stage-11" / "metric_expectation.json",
        {"direction": "lower"},
    )
    assert resolve_contract_direction(
        expectation, _config(direction="maximize"),
    ) == ("minimize", "expectation")

    config = tmp_path / "config"
    config.mkdir()
    assert resolve_contract_direction(
        config, _config(direction="maximize"),
    ) == ("maximize", "config_fallback")


def test_t14_direction_fallback_is_recorded(tmp_path: Path) -> None:
    direction, source = resolve_contract_direction(
        tmp_path, _config(direction="maximize"),
    )
    assert (direction, source) == ("maximize", "config_fallback")
    payload = json.loads(
        (tmp_path / "stage-12" / "metric_declaration.json").read_text(encoding="utf-8"),
    )
    assert payload["direction_declaration_missing"] == "warn"
    assert payload["source"] == "config_fallback"
    assert not (tmp_path / "stage-12" / "stage_health.json").exists()


_STAGE9_PLAN = (
    "objectives:\n  - detect change points\n"
    "datasets: [synthetic]\n"
    "baselines:\n  - name: CUSUM\n    description: classic detector\n"
    "proposed_methods:\n  - name: Transformer detector\n"
    "ablations:\n  - no-attention\n"
    "metrics: []\n"
    "risks: [drift]\n"
    "compute_budget: {max_gpu: 1, max_hours: 4}\n"
    # U-1（P-363）的 B 档会因缺 controls / ground_truth 直接 FAILED。本用例只验
    # metric 契约（缺 metric 记 WARN 且不暂停），因此这里补齐可识别性声明，
    # 让断言只受 metric 路径影响。删掉这几行会让本用例被 B 档连带打掉（P-370）。
    "controls:\n"
    "  positive:\n    condition_ref: injected_step\n"
    "  negative:\n    condition_ref: flat_noise\n"
    "ground_truth:\n"
    "  definition: injected change points\n"
    "  ambiguity_rule: ±3 rows\n"
)


class _FakeLLM:
    def __init__(self, text: str) -> None:
        self.text = text

    def chat(self, messages, **kwargs):  # noqa: ANN001, ARG002
        from researchclaw.llm.client import LLMResponse

        return LLMResponse(content=self.text, model="fake-model")


def _stage9_config():
    from researchclaw.config import RCConfig

    return RCConfig.from_dict(
        {
            "project": {"name": "p348-demo"},
            "research": {"topic": "Change-point detection F1"},
            "runtime": {"timezone": "UTC"},
            "notifications": {"channel": "console"},
            "knowledge_base": {"root": "docs/kb"},
            "llm": {
                "provider": "openai-compatible",
                "base_url": "https://example.invalid/v1",
                "api_key_env": "OPENAI_API_KEY",
            },
        },
        check_paths=False,
    )


def test_t15_stage09_records_missing_metric_without_pausing(tmp_path: Path) -> None:
    from researchclaw.adapters import AdapterBundle
    from researchclaw.pipeline.stage_impls._experiment_design import (
        _execute_experiment_design,
    )
    from researchclaw.pipeline.stages import StageStatus

    run_dir = tmp_path / "run"
    stage_dir = run_dir / "stage-09"
    stage_dir.mkdir(parents=True)
    prior = run_dir / "stage-08"
    prior.mkdir()
    (prior / "hypotheses.md").write_text(
        "# Hypotheses\n\n1. Change points shift the F1 score.\n", encoding="utf-8",
    )
    outcome = _execute_experiment_design(
        stage_dir, run_dir, _stage9_config(), AdapterBundle(),
        llm=_FakeLLM(_STAGE9_PLAN),
    )
    assert outcome.status == StageStatus.DONE
    payload = json.loads(
        (stage_dir / "metric_declaration.json").read_text(encoding="utf-8"),
    )
    assert payload["metric_declaration_missing"] == "warn"
    assert payload["gap"] == "metrics_missing"
    assert not (stage_dir / "stage_health.json").exists()
    meta = json.loads((stage_dir / "plan_meta.json").read_text(encoding="utf-8"))
    assert meta["outcome"] == "ok"


def test_t15_stage12_rejects_placeholder_key(tmp_path: Path) -> None:
    stage_dir, run_dir = _stage_dirs(tmp_path)
    result = _stage12_result({"f1": 0.9})
    outcome = _run_stage12(
        stage_dir, run_dir, _stage12_config("primary_metric"), result,
    )
    assert outcome.status.value == "failed"
    assert "metric_placeholder" in (outcome.error or "")
    payload = _audit_payload(stage_dir)
    codes = [failure["code"] for failure in payload["failures"]]
    assert "metric_placeholder" in codes
    assert payload["resolved_source"] == "missing"
    assert payload["placeholder_seen"] is True


def test_eh6_stage12_reports_declaration_missing(tmp_path: Path) -> None:
    """EH-6 / scenario B: nothing declared anywhere and no placeholder seen."""
    stage_dir, run_dir = _stage_dirs(tmp_path)
    result = _stage12_result({"f1": 0.9})
    outcome = _run_stage12(stage_dir, run_dir, _stage12_config(""), result)
    assert outcome.status.value == "failed"
    assert "metric_declaration_missing" in (outcome.error or "")
    payload = _audit_payload(stage_dir)
    codes = [failure["code"] for failure in payload["failures"]]
    assert "metric_declaration_missing" in codes
    assert "metric_placeholder" not in codes
    assert payload["resolved_key"] == ""
    assert payload["resolved_source"] == "missing"
    assert payload["placeholder_seen"] is False


def test_p2_6_recompute_skips_absent_layer(tmp_path: Path) -> None:
    """A stdout that only echoes the top layer must not be compared to path."""
    stage_dir, run_dir = _stage_dirs(tmp_path)
    _write_json(
        run_dir / "stage-10" / "metric_source.json", {"metric": FULL_NAME},
    )
    result = _stage12_result(
        {"f1": 0.0, "cond/a/f1": 0.45, "n_predictions": 10},
        stdout="f1: 0.0\n",
    )
    outcome = _run_stage12(
        stage_dir, run_dir, _stage12_config("primary_metric"), result,
    )
    assert outcome.status.value == "done", outcome.error
    codes = [failure["code"] for failure in _audit_payload(stage_dir)["failures"]]
    assert "metric_recompute_mismatch" not in codes


def test_p2_6_recompute_detects_same_layer_mismatch(tmp_path: Path) -> None:
    stage_dir, run_dir = _stage_dirs(tmp_path)
    _write_json(
        run_dir / "stage-10" / "metric_source.json", {"metric": FULL_NAME},
    )
    result = _stage12_result(
        {"f1": 0.0, "cond/a/f1": 0.45, "n_predictions": 10},
        stdout="cond/a/f1: 0.90\n",
    )
    outcome = _run_stage12(
        stage_dir, run_dir, _stage12_config("primary_metric"), result,
    )
    assert outcome.status.value == "failed"
    codes = [failure["code"] for failure in _audit_payload(stage_dir)["failures"]]
    assert "metric_recompute_mismatch" in codes


# ---------------------------------------------------------------------------
# API-6 / scenario A: resolved full name passes through the short key
# ---------------------------------------------------------------------------


def test_api6_scenario_a_resolves_full_name_and_audits(tmp_path: Path) -> None:
    stage_dir, run_dir = _stage_dirs(tmp_path)
    _write_json(
        run_dir / "stage-10" / "metric_source.json", {"metric": FULL_NAME},
    )
    result = _stage12_result(
        {"f1": 0.0, "cond/a/f1": 0.45, "cond/b/f1": 0.55, "n_predictions": 20},
    )
    outcome = _run_stage12(
        stage_dir, run_dir, _stage12_config("primary_metric"), result,
    )
    assert outcome.status.value == "done", outcome.error
    payload = _audit_payload(stage_dir)
    assert payload["ok"] is True
    assert payload["resolved_key"] == FULL_NAME
    assert payload["resolved_source"] == "metric_source"
    assert payload["layer"] == "path"
    assert payload["matched_candidate"] == "f1"
    assert payload["placeholder_seen"] is False
    assert payload["values"] == [0.45, 0.55]


# ---------------------------------------------------------------------------
# T-16 / T-17 + I-5: regression and dependency direction
# ---------------------------------------------------------------------------


def test_t16_metric_values_legacy_shapes_unchanged() -> None:
    metrics = {
        "f1": 0.1,
        "cond/a/f1": 0.2,
        "f1_mean": 0.3,
        "f1_macro": 0.9,
        "flag": True,
        "text": "x",
    }
    assert metric_values(metrics, "f1") == [0.1, 0.2, 0.3]


def test_t17_metric_values_signature_unchanged() -> None:
    import inspect

    params = list(inspect.signature(metric_values).parameters)
    assert params == ["metrics", "metric_key"]


def test_i3_selection_is_deterministic(tmp_path: Path) -> None:
    """CHECKLIST I-3: the same fixture always yields the same key and layer."""
    metrics = {
        "f1": 0.0,
        "cond/a/f1": 0.45,
        "cond/b/f1": 0.55,
        "f1_mean": 0.5,
        "n_predictions": 20,
    }
    candidates = candidate_keys(FULL_NAME)
    first = select_layer(metric_values_tagged(metrics, candidates))
    second = select_layer(metric_values_tagged(metrics, candidates))
    assert first == second
    assert (first.layer, first.matched_key) == ("path", "f1")
    assert first.values == (0.45, 0.55)

    _write_json(tmp_path / "stage-10" / "metric_source.json", {"metric": FULL_NAME})
    assert resolve_contract_metric(tmp_path, _config()) == resolve_contract_metric(
        tmp_path, _config(),
    )


def test_i4_validate_metrics_body_matches_baseline() -> None:
    """IMPLEMENTATION §8.3: the threshold/judgement body must not drift."""
    import hashlib
    import inspect

    def _digest(func) -> str:
        return hashlib.sha256(inspect.getsource(func).encode("utf-8")).hexdigest()

    assert _digest(metric_contract_module.validate_metrics) == (
        "550a7a338a3f8f0e3570e4698278fb827bc5918910e292c54481c1e8971abe1d"
    )
    assert _digest(metric_contract_module.metric_values) == (
        "35f6a15fd259913d3d2eaec4c67e0d89d6082ef988d6711e434c32b47a8d1486"
    )


def test_i5_metric_contract_never_imports_codegen_evidence() -> None:
    text = Path(metric_contract_module.__file__).read_text(encoding="utf-8")
    assert "codegen_evidence" not in text


@pytest.mark.parametrize(
    "first,second",
    [
        ("researchclaw.pipeline.metric_contract", "researchclaw.pipeline.codegen_evidence"),
        ("researchclaw.pipeline.codegen_evidence", "researchclaw.pipeline.metric_contract"),
    ],
)
def test_i5_import_order_is_safe(first: str, second: str) -> None:
    root = Path(__file__).resolve().parents[1]
    proc = subprocess.run(
        [sys.executable, "-c", f"import {first}, {second}; print('ok')"],
        capture_output=True,
        text=True,
        cwd=str(root),
    )
    assert proc.returncode == 0, proc.stderr

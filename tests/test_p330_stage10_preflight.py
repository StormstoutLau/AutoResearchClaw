"""P-330 / B-38 M1: one unified Stage 10 pre-write contract preflight.

p323 failed at the probe (missing call arguments) and p327 failed at the
evidence gate (``metric_mismatch``) after 3853s, because each layer only saw a
subset of the contract.  ``validate_stage10_candidate`` must report every
static gap once, with stable codes, before a candidate is written.
"""

from __future__ import annotations

import json
from pathlib import Path

from researchclaw.pipeline.stage_impls._code_generation import _new_contract_issues
from researchclaw.pipeline.stage10_preflight import (
    CODES,
    introduced_preflight_issues,
    validate_stage10_candidate,
    write_preflight_report,
)

GOOD_MODEL = '''class Model:
    def score(self) -> float:
        return 0.5
'''

GOOD_MAIN = '''import json

from model import Model


def run() -> dict:
    print("METRIC_DEF: accuracy | direction=higher | desc=test")
    value = Model().score()
    print(f"accuracy: {value:.6f}")
    print(
        "METRICS_JSON: "
        + json.dumps({
            "metric": "accuracy",
            "value": value,
            "n_eval": 1,
            "per_condition": {"main": value},
            "source": "measured",
            "aggregation": "mean",
        })
    )
    return {"accuracy": value}


if __name__ == "__main__":
    run()
'''

BLUEPRINT = {
    "metric": "accuracy",
    "files": [
        {
            "name": "model.py",
            "generation_order": 1,
            "classes": ["Model"],
        },
        {
            "name": "main.py",
            "generation_order": 2,
            "functions": [{"name": "run", "signature": "() -> dict"}],
        },
    ],
}


def _codes(issues) -> set[str]:  # noqa: ANN001
    return {issue.code for issue in issues}


def test_good_candidate_has_no_issue() -> None:
    issues = validate_stage10_candidate(
        {"main.py": GOOD_MAIN, "model.py": GOOD_MODEL}, BLUEPRINT, "accuracy",
    )

    assert issues == []


def test_wrong_metric_name_is_reported() -> None:
    wrong = GOOD_MAIN.replace(
        "METRIC_DEF: accuracy", "METRIC_DEF: condition monitor seed",
    )

    issues = validate_stage10_candidate(
        {"main.py": wrong, "model.py": GOOD_MODEL}, BLUEPRINT, "accuracy",
    )

    assert "entrypoint_metric_mismatch" in _codes(issues)


def test_unparseable_metric_def_is_reported() -> None:
    # P-328 only compared a parseable name; "METRIC_DEF: " with no token still
    # reached the evidence gate as a failure.
    broken = GOOD_MAIN.replace(
        'print("METRIC_DEF: accuracy | direction=higher | desc=test")',
        'print("METRIC_DEF:" + metric_name)',
    )

    issues = validate_stage10_candidate(
        {"main.py": broken, "model.py": GOOD_MODEL}, BLUEPRINT, "accuracy",
    )

    assert "entrypoint_metric_unparseable" in _codes(issues)


def test_missing_declared_file_is_reported() -> None:
    issues = validate_stage10_candidate({"main.py": GOOD_MAIN}, BLUEPRINT, "accuracy")

    assert "declared_file_missing" in _codes(issues)


def test_missing_symbol_is_reported() -> None:
    hollow = "X = 1\n"

    issues = validate_stage10_candidate(
        {"main.py": GOOD_MAIN, "model.py": hollow}, BLUEPRINT, "accuracy",
    )

    missing = [issue for issue in issues if issue.code == "symbol_missing"]
    assert missing and missing[0].file == "model.py"
    assert "Model" in missing[0].detail


def test_signature_drift_is_reported() -> None:
    blueprint = {
        "metric": "accuracy",
        "files": [
            {
                "name": "model.py",
                "generation_order": 1,
                "classes": ["Model"],
                "functions": [
                    {"name": "train_model", "signature": "(config, dataset) -> tuple"},
                ],
            },
            {"name": "main.py", "generation_order": 2},
        ],
    }
    models = GOOD_MODEL + (
        "\n\ndef train_model(model, X, y):\n    return model, {}\n"
    )

    issues = validate_stage10_candidate(
        {"main.py": GOOD_MAIN, "model.py": models}, blueprint, "accuracy",
    )

    assert "signature_mismatch" in _codes(issues)


def test_call_site_missing_arguments_are_reported() -> None:
    # p323: build_monitor_inputs() omitted dataset/model/config and failed only
    # at the integration probe.
    main = GOOD_MAIN.replace(
        "    value = Model().score()\n",
        "    build_monitor_inputs()\n    value = Model().score()\n",
    ).replace(
        "from model import Model\n",
        "from model import Model\nfrom methods import build_monitor_inputs\n",
    )
    methods = "def build_monitor_inputs(dataset, model, config):\n    return {}\n"

    issues = validate_stage10_candidate(
        {"main.py": main, "model.py": GOOD_MODEL, "methods.py": methods},
        None,
        "accuracy",
    )

    call = [issue for issue in issues if issue.code == "call_site_mismatch"]
    assert call and "missing required argument(s) dataset, model, config" in call[0].detail


def test_unknown_keyword_is_reported() -> None:
    main = GOOD_MAIN.replace(
        "    value = Model().score()\n",
        "    build_monitor_inputs(dataset=d, model=m, config=c, seed=1)\n"
        "    value = Model().score()\n",
    ).replace(
        "from model import Model\n",
        "from model import Model\nfrom methods import build_monitor_inputs\n",
    )
    methods = "def build_monitor_inputs(dataset, model, config):\n    return {}\n"

    issues = validate_stage10_candidate(
        {"main.py": main, "model.py": GOOD_MODEL, "methods.py": methods},
        None,
        "accuracy",
    )

    call = [issue for issue in issues if issue.code == "call_site_mismatch"]
    assert call and "seed" in call[0].detail


def test_config_only_delivery_is_reported() -> None:
    config_only = '''class Config:
    seed = 1


def main() -> None:
    print("METRIC_DEF: accuracy | direction=higher | desc=config check")
    print("accuracy: 0.0")


if __name__ == "__main__":
    main()
'''

    issues = validate_stage10_candidate({"main.py": config_only}, None, "accuracy")

    assert "no_compute_unit" in _codes(issues)


def test_exp_dir_modules_are_part_of_the_candidate(tmp_path: Path) -> None:
    (tmp_path / "model.py").write_text(GOOD_MODEL, encoding="utf-8")

    issues = validate_stage10_candidate(
        {"main.py": GOOD_MAIN}, BLUEPRINT, "accuracy", exp_dir=tmp_path,
    )

    assert issues == []


def test_introduced_diff_ignores_an_improvement() -> None:
    wrong = GOOD_MAIN.replace(
        "METRIC_DEF: accuracy", "METRIC_DEF: condition monitor seed",
    )

    assert introduced_preflight_issues(
        {"main.py": wrong, "model.py": GOOD_MODEL},
        {"main.py": GOOD_MAIN, "model.py": GOOD_MODEL},
        BLUEPRINT,
        "accuracy",
    ) == []

    assert "entrypoint_metric_mismatch" in _codes(introduced_preflight_issues(
        {"main.py": GOOD_MAIN, "model.py": GOOD_MODEL},
        {"main.py": wrong, "model.py": GOOD_MODEL},
        BLUEPRINT,
        "accuracy",
    ))


def test_new_contract_issues_uses_the_unified_preflight() -> None:
    broken = GOOD_MAIN.replace(
        'print("METRIC_DEF: accuracy | direction=higher | desc=test")',
        'print("METRIC_DEF:" + metric_name)',
    )

    problems = _new_contract_issues(
        {"main.py": GOOD_MAIN, "model.py": GOOD_MODEL},
        {"main.py": broken, "model.py": GOOD_MODEL},
        BLUEPRINT,
        "accuracy",
    )

    assert any(problem.startswith("[entrypoint_metric_unparseable]") for problem in problems)


def test_new_contract_issues_reports_signature_drift() -> None:
    blueprint = {
        "metric": "accuracy",
        "files": [
            {
                "name": "model.py",
                "generation_order": 1,
                "classes": ["Model"],
                "functions": [
                    {"name": "train_model", "signature": "(config, dataset) -> tuple"},
                ],
            },
            {"name": "main.py", "generation_order": 2},
        ],
    }
    good_models = GOOD_MODEL + (
        "\n\ndef train_model(config, dataset):\n    return Model(), {}\n"
    )
    bad_models = GOOD_MODEL + (
        "\n\ndef train_model(model, X, y):\n    return model, {}\n"
    )

    problems = _new_contract_issues(
        {"main.py": GOOD_MAIN, "model.py": good_models},
        {"main.py": GOOD_MAIN, "model.py": bad_models},
        blueprint,
        "accuracy",
    )

    assert any(problem.startswith("[signature_mismatch]") for problem in problems)


def test_report_records_stable_codes(tmp_path: Path) -> None:
    wrong = GOOD_MAIN.replace(
        "METRIC_DEF: accuracy", "METRIC_DEF: condition monitor seed",
    )
    issues = validate_stage10_candidate(
        {"main.py": wrong, "model.py": GOOD_MODEL}, BLUEPRINT, "accuracy",
    )

    path = write_preflight_report(tmp_path, issues, metric="accuracy")
    payload = json.loads(path.read_text(encoding="utf-8"))

    assert payload["ok"] is False
    assert payload["counts"]["entrypoint_metric_mismatch"] == 1
    assert set(payload["counts"]) <= CODES

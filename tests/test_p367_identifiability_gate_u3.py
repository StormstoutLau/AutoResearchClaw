"""P-367 (B-42 U-3): Stage 10 可识别性忠实度门。

主证据是**离线参数化对账**：20 例语料的 `expected_codes` 必须与
`identifiability_issues` 的输出逐例一致（正例命中、负例为空）。其余用例锁定
D-1/D-2 标定结论、fail-closed 策略（声明缺失只告警）与 gate 注册顺序。
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from researchclaw.pipeline import gate_registry  # noqa: E402
from researchclaw.pipeline import identifiability as ident  # noqa: E402

CORPUS = ROOT / "tools" / "identifiability_corpus" / "corpus.json"


def _cases() -> list[dict[str, Any]]:
    return json.loads(CORPUS.read_text(encoding="utf-8"))["cases"]


def _codes(case: dict[str, Any]) -> list[str]:
    issues = ident.identifiability_issues(
        case["design"],
        case.get("implementation"),
        case["plan"]["conditions"],
    )
    return sorted({issue.code for issue in issues})


# ------------------------------------------------------- 20 例语料逐例对账
@pytest.mark.parametrize("case", _cases(), ids=[c["id"] for c in _cases()])
def test_corpus_case_matches_expected_codes(case: dict[str, Any]) -> None:
    assert _codes(case) == sorted(case["expected_codes"])


def test_corpus_covers_every_code() -> None:
    """语料与判据必须同覆盖：任何一条码都不能只有实现没有正例（D-6 的反向约束）。"""
    covered = {code for case in _cases() for code in case["expected_codes"]}
    assert covered == set(ident.CODES)


# ------------------------------------------------------------- 单条判据
def _design(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "controls": {
            "positive": {"condition_ref": "positive_control"},
            "negative": {"condition_ref": "negative_control"},
        },
        "baselines": [{"condition_ref": "arima"}],
        "ground_truth": {"definition": "annotated change points"},
        "metric_definition": {"name": "f1", "detection_target": "onset"},
    }
    base.update(overrides)
    return base


def test_clean_design_has_no_issue() -> None:
    assert ident.identifiability_issues(
        _design(), None, ["arima", "proposed", "positive_control", "negative_control"],
    ) == []


def test_empty_plan_conditions_skip_reference_checks() -> None:
    """读不到计划不等于计划没声明：空条件集不得把对照全判成不在计划里。"""
    codes = {
        issue.code for issue in ident.identifiability_issues(_design(), None, [])
    }
    assert codes == set()


def test_tolerance_ratio_uses_calibrated_threshold() -> None:
    """D-1：0.125 判错配、0.333 不判（阈值 0.2 夹在两者之间）。"""
    assert ident.TOLERANCE_RATIO_THRESHOLD == 0.2
    mismatched = _design(
        metric_definition={"name": "f1", "detection_target": "onset", "tolerance": 3},
        min_observable_effect={"value": 24, "unit": "rows"},
    )
    aligned = _design(
        metric_definition={"name": "f1", "detection_target": "onset", "tolerance": 8},
        min_observable_effect={"value": 24, "unit": "rows"},
    )
    assert [i.code for i in ident.identifiability_issues(mismatched, None, [])] == [
        ident.TOLERANCE_SCALE_MISMATCH
    ]
    assert ident.identifiability_issues(aligned, None, []) == []


def test_hyperparameter_extraction_reads_every_module() -> None:
    """D-2：模块级赋值 + 类属性可读，函数体 / 循环变量 / 计算值不可读。"""
    sources = {
        "main.py": "HYPERPARAMS = {'n_train_steps': 300}\n",
        "models.py": "HIDDEN_DIM = 24\n",
        "trainer.py": "class Trainer:\n    LR = 0.01\n",
        "analysis.py": (
            "def probe(x):\n"
            "    hidden = x.shape[1]\n"
            "    return hidden\n"
            "for step in range(300):\n"
            "    _ = step\n"
            "computed = 1 + 2\n"
        ),
    }
    found = ident.hyperparameter_values(sources)
    assert found["n_train_steps"] == [(300, "main.py")]
    assert found["hidden_dim"] == [(24, "models.py")]
    assert found["lr"] == [(0.01, "trainer.py")]
    assert "step" not in found
    assert "computed" not in found
    assert "hidden" not in found


def test_code_side_drift_is_reported_against_design() -> None:
    design = _design(hyperparameters={"n_train_steps": 2000, "hidden_dim": 32})
    issues = ident.identifiability_issues(
        design, None, [],
        code_values=ident.hyperparameter_values({
            "main.py": "HYPERPARAMS = {'n_train_steps': 300}\n",
            "models.py": "HIDDEN_DIM = 24\n",
        }),
    )
    assert sorted(issue.subject for issue in issues) == ["hidden_dim", "n_train_steps"]
    assert {issue.code for issue in issues} == {ident.HYPERPARAM_DRIFT}


def test_conflicting_code_values_are_reported_even_when_one_matches() -> None:
    """p346 的「两套真值并存」：32 与 24 同时存在就要报，不能挑一个看过。"""
    design = _design(hyperparameters={"hidden_dim": 32})
    issues = ident.identifiability_issues(
        design, None, [],
        code_values=ident.hyperparameter_values({
            "main.py": "HYPERPARAMS = {'hidden_dim': 32}\n",
            "models.py": "HIDDEN_DIM = 24\n",
        }),
    )
    assert [issue.code for issue in issues] == [ident.HYPERPARAM_DRIFT]
    assert "conflicting" in issues[0].detail


def test_claim_reference_must_be_a_delivered_file() -> None:
    implementation = {
        "claim_implementation": [{"claim_id": "C1", "code_ref": "gone.py:12"}],
    }
    issues = ident.identifiability_issues(
        _design(), implementation, [], sources={"main.py": ""},
    )
    assert [issue.code for issue in issues] == [ident.CLAIM_UNIMPLEMENTED]


# --------------------------------------------------------- fail-closed 策略
def test_missing_block_is_undeclared_not_failure() -> None:
    """P-348 教训：声明缺失只告警，绝不硬失败。"""
    result = ident.evaluate_blueprint({"files": []}, {})
    assert result["status"] == "undeclared"
    assert result["issues"] == []


def test_declared_but_violated_block_fails() -> None:
    blueprint = {
        "identifiability": {
            "controls": {"positive": None, "negative": {"condition_ref": "neg"}},
            "baselines": [{"condition_ref": "arima"}],
            "ground_truth": {"definition": "labelled"},
            "metric_definition": {"name": "f1", "detection_target": "onset"},
        },
    }
    result = ident.evaluate_blueprint(blueprint, {})
    assert result["status"] == "fail"
    assert result["codes"] == [ident.CONTROL_MISSING]


def test_report_records_codes_without_code_bodies(tmp_path: Path) -> None:
    result = ident.evaluate_blueprint({"files": []}, {})
    path = ident.write_identifiability_report(tmp_path, result)
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert payload["status"] == "undeclared"
    assert payload["tolerance_ratio_threshold"] == ident.TOLERANCE_RATIO_THRESHOLD
    assert set(payload) == {
        "status", "codes", "issue_count", "counts", "issues",
        "tolerance_ratio_threshold", "at",
    }


# ------------------------------------------------------------ gate 注册
def test_gate_registered_between_evidence_and_probe() -> None:
    gate = gate_registry.require("identifiability")
    assert gate.order == 35
    assert gate.exit_class == "unidentifiable"
    order = gate_registry.ordered_gate_ids()
    assert order.index("evidence") < order.index("identifiability") < order.index("probe")


def test_contract_order_unchanged_by_the_new_gate() -> None:
    """新门是附加层，不进入硬契约顺序（D-284-4 的声明保持原样）。"""
    assert gate_registry.contract_order() == (
        "smoke", "entrypoint", "evidence", "probe",
    )


def test_codegen_wires_the_gate_after_evidence_with_unidentifiable_exit() -> None:
    """接线守卫（源码级）：门必须在证据门之后跑，且以 unidentifiable 出口。

    端到端（真实蓝图 + 真实生成）不在本批覆盖范围，故用源码顺序锁住接线，
    避免后续重构把门悄悄挪到证据门之前或丢掉出口类。
    """
    source = (
        ROOT / "researchclaw" / "pipeline" / "stage_impls" / "_code_generation.py"
    ).read_text(encoding="utf-8")
    evidence = source.index('_record_gate(stage_dir, "evidence", "pass")')
    wiring = source.index("_evaluate_identifiability(")
    assert evidence < wiring
    assert '_record_gate(\n            stage_dir, "identifiability", "fail"' in source
    assert 'error="identifiability gate failed: "' in source
    assert '"identifiability_report.json"' in source

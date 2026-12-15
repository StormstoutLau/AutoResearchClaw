"""P-366 (B-42 §9 D-1 + D-2): 可识别性判据的标定读数。

锁定 `scripts/identifiability_calibration.py` 的两组结论：
  * D-1 比值阈值的可行区间与推荐值（规则方向由标定点机械夹出）
  * D-2 超参提取范围的 precision / recall（`main_py` 漏，`ast_all` 达标）
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import identifiability_calibration as ical  # noqa: E402


def _report() -> dict:
    return ical.build_report()


# ------------------------------------------------------------------ D-1
def test_ratio_points_cover_corpus_labeled_cases() -> None:
    """三个标定点：0.125 判红（p346 实况）、0.333 不判红（对齐例 + clean 基线）。"""
    points = ical.ratio_points(json.loads(ical.CORPUS.read_text(encoding="utf-8")))
    assert len(points) == 3
    flagged = sorted(p["ratio"] for p in points if p["should_flag"])
    clean = sorted(p["ratio"] for p in points if not p["should_flag"])
    assert flagged == [0.125]
    assert clean == [0.333333, 0.333333]


def test_admissible_interval_is_bounded_by_labeled_points() -> None:
    interval = _report()["d1_tolerance_ratio"]["interval"]
    assert interval["feasible"] is True
    assert interval["low_exclusive"] == 0.125
    assert interval["high_inclusive"] == 0.333333


def test_reverse_direction_is_mechanically_refuted() -> None:
    """若读成「比值 > T 判红」，判红点小于不判红点 ⇒ 无解。"""
    assert _report()["d1_tolerance_ratio"]["reverse_direction_refuted"] is True


def test_recommended_threshold_sits_inside_interval_with_margin() -> None:
    d1 = _report()["d1_tolerance_ratio"]
    threshold = d1["recommended_threshold"]
    assert threshold == 0.2
    assert d1["interval"]["low_exclusive"] < threshold <= d1["interval"]["high_inclusive"]
    assert d1["margins"]["above_low_x"] == 1.6
    assert d1["margins"]["below_high_x"] == 1.667


def test_interval_without_both_polarities_is_infeasible() -> None:
    only_flagged = [{"ratio": 0.1, "should_flag": True}]
    assert ical.admissible_interval(only_flagged)["feasible"] is False


# ------------------------------------------------------------------ D-2
def test_main_py_only_misses_declarations_outside_entrypoint() -> None:
    """p346 的 hidden_dim 两套真值分布在 models.py 与类属性里，只读 main.py 会漏。"""
    aggregate = _report()["d2_hyperparam_scope"]["strategies"]["main_py"]["aggregate"]
    assert aggregate["tp"] == 1
    assert aggregate["fn"] == 2
    assert aggregate["recall"] == 0.333


def test_ast_all_is_perfect_on_labeled_fixtures() -> None:
    aggregate = _report()["d2_hyperparam_scope"]["strategies"]["ast_all"]["aggregate"]
    assert aggregate == {"tp": 3, "fp": 0, "fn": 0, "precision": 1.0, "recall": 1.0}


def test_non_declarative_usages_are_not_reported() -> None:
    """计算值 / 函数默认参数 / 循环变量 / None 占位都不算声明。"""
    for scope in ("main_py", "ast_all"):
        row = next(
            r for r in _report()["d2_hyperparam_scope"]["strategies"][scope]["scenarios"]
            if r["scenario"] == "s2-non-declarative"
        )
        assert row["reported_drift"] == {}
        assert row["fp"] == []


def test_declarations_ignore_function_body_and_loop_targets() -> None:
    files = ical._files(ical.FIXTURES / "s2-non-declarative", "ast_all")
    names = {str(name).lower() for name, _value, _file in ical.declarations(files)}
    assert "hidden_dim" not in names
    assert "n_train_steps" not in names


def test_ast_all_reads_class_attributes() -> None:
    files = ical._files(ical.FIXTURES / "s3-class-attribute", "ast_all")
    found = {(str(name).lower(), value) for name, value, _file in ical.declarations(files)}
    assert ("hidden_dim", 24) in found


# ------------------------------------------------------------------ 汇总
def test_recommendation_prefers_narrow_scope_only_when_perfect() -> None:
    scope = _report()["d2_hyperparam_scope"]
    assert scope["perfect"] == ["ast_all"]
    assert scope["recommendation"] == "ast_all"


def test_cli_exits_zero_and_emits_json(capsys) -> None:
    assert ical.main(["--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["d1_tolerance_ratio"]["recommended_threshold"] == 0.2
    assert payload["d2_hyperparam_scope"]["recommendation"] == "ast_all"

"""P-381（P-378 E-2 + E-5）：按场景族评测模板与生成/数据层接线。

覆盖范围：
* E-2 纯函数：``derive_threshold`` / ``extract_events`` / ``match_events``
  （A 校准分位/最大+margin、C ARL 控制限、D 验证 FPR、F 文献常数+ref、
  E/B 诚实出口、窗口平台/重置/首穿越、margin 一对一匹配与计数）；
* E-5 生成侧提示（``evaluation_scenario`` / 按族模板 / 单点 helper /
  ``evaluation_report.json``）；
* E-5 数据层接线：probe 记录数据集真值摘要，Stage 10 把它传入
  ``evaluate_blueprint``，使「校准区间含变点」判据运行期生效；
* 审查 R-1：畸形 ``calibration_split``（非数值/反向区间）报
  ``evaluation_split_malformed`` 而不是静默跳过。
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from researchclaw.adapters import AdapterBundle
from researchclaw.config import RCConfig
from researchclaw.llm.client import LLMResponse
from researchclaw.pipeline import eval_scenario_templates as tpl
from researchclaw.pipeline import identifiability as ident
from researchclaw.pipeline.integration_probe import (
    ProbeResult,
    dataset_truth,
    run_probe,
)
from researchclaw.pipeline.stage_impls import _code_generation as cg
from researchclaw.pipeline.stages import StageStatus


# --------------------------------------------------------------- E-2: 阈值
def test_derive_threshold_a_calibration_quantile_and_max_margin() -> None:
    cal = np.arange(1.0, 21.0)  # 1..20
    assert tpl.derive_threshold(
        "A", cal, policy={"method": "calibration_quantile", "alpha": 0.1},
    ) == pytest.approx(18.1)
    assert tpl.derive_threshold(
        "A", cal, policy={"method": "calibration_max_margin", "margin": 0.25},
    ) == pytest.approx(25.0)
    # 显式锁定值优先（D 级结论不被模板覆盖）
    assert tpl.derive_threshold(
        "A", cal, policy={"method": "calibration_quantile", "value": 7.5},
    ) == 7.5


def test_derive_threshold_a_requires_calibration_scores() -> None:
    with pytest.raises(ValueError):
        tpl.derive_threshold(
            "A", np.array([]), policy={"method": "calibration_quantile"},
        )


def test_derive_threshold_c_ewma_control_limit() -> None:
    cal = np.array([1.0, 2.0, 3.0, 4.0, 5.0])
    sigma = float(np.std(cal))
    lam, limit = 0.10, 2.70
    expected = limit * sigma * math.sqrt(lam / (2.0 - lam))
    thr = tpl.derive_threshold(
        "C", cal, policy={"method": "arl", "chart": "ewma", "lambda": lam},
    )
    assert thr == pytest.approx(expected)
    # 显式 sigma 时无需分数序列
    explicit = tpl.derive_threshold(
        "C", None,
        policy={"method": "arl", "chart": "ewma", "lambda": 0.20, "sigma": 2.0},
    )
    assert explicit == pytest.approx(
        2.86 * 2.0 * math.sqrt(0.20 / 1.80),
    )


def test_derive_threshold_c_cusum_from_h_or_arl0() -> None:
    assert tpl.derive_threshold(
        "C", None,
        policy={"method": "arl", "chart": "cusum", "h": 4.0, "sigma": 2.0},
    ) == pytest.approx(8.0)
    cal = np.array([1.0, 1.0, 3.0])
    assert tpl.derive_threshold(
        "C", cal, policy={"method": "arl", "chart": "cusum", "h": 4.0},
    ) == pytest.approx(4.0 * float(np.std(cal)))
    # NIST §6.3.2.3.1 / Hawkins & Olwell 锚点：k=0.5, ARL0≈370 ⇒ h≈4.77
    assert tpl.derive_threshold(
        "C", None, policy={"method": "arl", "chart": "cusum", "arl0": 370},
    ) == pytest.approx(4.77)


def test_derive_threshold_d_validation_target_fpr() -> None:
    val = np.arange(0.0, 100.0)
    thr = tpl.derive_threshold(
        "D", val, policy={"method": "validation_target_fpr", "target_fpr": 0.05},
    )
    assert thr == pytest.approx(float(np.quantile(val, 0.95)))
    assert tpl.derive_threshold(
        "D", val, policy={"method": "validation_target_fpr", "value": 3.2},
    ) == 3.2


def test_derive_threshold_f_literature_requires_value_and_ref() -> None:
    assert tpl.derive_threshold(
        "F", None,
        policy={
            "method": "literature",
            "value": 2.4,
            "calibration_source": "literature",
            "justification_ref": "Smith 2019 Table 2",
        },
    ) == 2.4
    with pytest.raises(ValueError):
        tpl.derive_threshold(
            "F", None, policy={"method": "literature", "value": 2.4},
        )


def test_derive_threshold_e_aggregate_has_no_alarm() -> None:
    with pytest.raises(ValueError):
        tpl.derive_threshold("E", None, policy={"method": "statistical_test"})


def test_derive_threshold_b_honest_exit_vs_rolling_baseline() -> None:
    with pytest.raises(ValueError):
        tpl.derive_threshold("B", None, policy={"method": "statistical_test"})
    # B 族带轨迹基线（滚动/自适应分位）时可用，但必须由调用方显式给基线分数
    assert tpl.derive_threshold(
        "B", np.arange(1.0, 11.0),
        policy={"method": "calibration_max_margin", "margin": 0.1},
    ) == pytest.approx(11.0)


# --------------------------------------------------------------- E-2: 事件
def test_extract_events_peak_prominence_plateau_single_event() -> None:
    scores = np.array([0, 0, 5, 5, 5, 0, 0, 4, 0, 0], dtype=float)
    assert tpl.extract_events(
        scores, mode="peak_prominence", threshold=1.0,
    ) == [2, 7]


def test_extract_events_peak_nms_keeps_higher_and_merge_gap() -> None:
    scores = np.array([0, 0, 5, 0, 0, 3, 0, 0], dtype=float)
    assert tpl.extract_events(
        scores, mode="peak_prominence", threshold=1.0, min_separation=5,
    ) == [2]
    assert tpl.extract_events(
        scores, mode="peak_prominence", threshold=1.0, merge_gap=4,
    ) == [2]


def test_extract_events_first_crossing_and_warmup() -> None:
    scores = np.array([0, 0, 5, 0, 6, 0], dtype=float)
    assert tpl.extract_events(
        scores, mode="first_crossing", threshold=4.0,
    ) == [2]
    assert tpl.extract_events(
        scores, mode="first_crossing", threshold=4.0, warmup=3,
    ) == [4]
    assert tpl.extract_events(
        np.array([0, 1, 2.0]), mode="first_crossing", threshold=4.0,
    ) == []


def test_extract_events_alarm_reset_emits_each_excursion_start() -> None:
    scores = np.array([0, 5, 6, 0, 0, 7, 0, 8, 8, 0], dtype=float)
    assert tpl.extract_events(
        scores, mode="alarm_reset", threshold=4.0,
    ) == [1, 5, 7]
    assert tpl.extract_events(
        scores, mode="alarm_reset", threshold=4.0, merge_gap=3,
    ) == [1, 7]


def test_extract_events_window_boundary_collapses_plateau_to_trailing_edge() -> None:
    scores = np.zeros(256)
    scores[100:131] = 5.0  # 涂抹平台 100..130
    events = tpl.extract_events(scores, mode="window_boundary", threshold=1.0)
    assert events == [130]
    assert tpl.match_events(events, [128], tolerance=5)["tp"] == 1


def test_extract_events_none_empty_and_unknown_mode() -> None:
    assert tpl.extract_events(
        np.array([1.0, 5.0]), mode="none", threshold=1.0,
    ) == []
    assert tpl.extract_events(
        np.array([]), mode="peak_prominence", threshold=1.0,
    ) == []
    with pytest.raises(ValueError):
        tpl.extract_events(np.array([1.0]), mode="bogus", threshold=1.0)


# --------------------------------------------------------------- E-2: 匹配
def test_match_events_onsite_no_predictions_reports_counts() -> None:
    res = tpl.match_events([], [256, 384], tolerance=5)
    assert (res["n_true"], res["n_pred"]) == (2, 0)
    assert (res["tp"], res["fp"], res["fn"]) == (0, 0, 2)
    assert res["delays"] == []
    assert res["precision"] is None
    assert res["recall"] == 0.0
    assert res["f1"] == 0.0


def test_match_events_margin_matching_and_delays() -> None:
    res = tpl.match_events([129, 256], [128, 256], tolerance=5)
    assert (res["tp"], res["fp"], res["fn"]) == (2, 0, 0)
    assert res["delays"] == [1, 0]
    assert (res["precision"], res["recall"], res["f1"]) == (1.0, 1.0, 1.0)


def test_match_events_one_to_one_and_tolerance_boundary() -> None:
    res = tpl.match_events([10, 12], [11], tolerance=1)
    assert (res["tp"], res["fp"], res["fn"]) == (1, 1, 0)
    assert tpl.match_events([5], [10], tolerance=5)["tp"] == 1
    assert tpl.match_events([4], [10], tolerance=5)["tp"] == 0


def test_template_pipeline_recovers_planted_peaks_from_pure_calibration() -> None:
    rng = np.random.default_rng(0)
    cal = rng.normal(0.0, 1.0, size=128)
    tail = rng.normal(0.0, 0.1, size=384)
    scores = np.concatenate([cal, tail])
    truth = [128, 256, 384]
    for cp in truth:
        scores[cp - 1:cp + 2] = [4.0, 6.0, 4.0]
    thr = tpl.derive_threshold(
        "A", scores[:128],
        policy={"method": "calibration_quantile", "alpha": 0.01},
    )
    events = tpl.extract_events(
        scores, mode="peak_prominence", threshold=thr, warmup=128,
    )
    res = tpl.match_events(events, truth, tolerance=5)
    assert res["n_true"] == 3
    assert (res["tp"], res["fp"], res["fn"]) == (3, 0, 0)


# --------------------------------------------------------------- R-1: 畸形 split
def _scenario(**overrides):
    base = {
        "family": "A",
        "score_semantics": {
            "kind": "window_score", "bounded": True, "monotone": False,
            "window": 32, "stride": 8,
        },
        "calibration_condition": "pure_prechange",
        "threshold_policy": {
            "method": "calibration_quantile", "value": None,
            "scope": "per_condition", "calibration_source": "calibrated",
            "justification_ref": None,
        },
        "event_extraction": {"mode": "peak_prominence", "merge_gap": 0, "min_separation": 0},
        "calibration_split": {
            "calibration": [0, 127], "evaluation": [128, 511], "disjoint": True,
        },
    }
    base.update(overrides)
    return base


def test_malformed_calibration_split_is_flagged_not_silently_skipped() -> None:
    codes = lambda sc: sorted({
        i.code for i in ident.evaluation_scenario_issues(
            sc, changepoints=[128], evaluation_range=(128, 511),
        )
    })
    assert ident.SCENARIO_SPLIT_MALFORMED not in codes(_scenario())
    non_numeric = _scenario(calibration_split={
        "calibration": "x", "evaluation": "y", "disjoint": True,
    })
    assert ident.SCENARIO_SPLIT_MALFORMED in codes(non_numeric)
    reversed_range = _scenario(calibration_split={
        "calibration": [127, 0], "evaluation": [128, 511], "disjoint": True,
    })
    assert ident.SCENARIO_SPLIT_MALFORMED in codes(reversed_range)
    single_point = _scenario(calibration_split={
        "calibration": [0], "evaluation": [128, 511], "disjoint": True,
    })
    assert ident.SCENARIO_SPLIT_MALFORMED in codes(single_point)


# --------------------------------------------------------------- E-5: 提示
def test_prompts_request_evaluation_scenario_and_family_templates() -> None:
    from researchclaw.prompts import PromptManager

    pm = PromptManager()
    planning = pm.sub_prompt(
        "architecture_planning", topic="t", exp_plan="p", metric="f1",
    )
    assert "evaluation_scenario" in planning.user
    assert "calibration_split" in planning.user
    assert "calibration_quantile" in planning.user

    generation = pm.sub_prompt(
        "generate_single_file",
        file_name="evaluate.py",
        file_spec="{}",
        blueprint="{}",
        dependency_summaries="",
        dependency_code="",
        topic="topic",
        exp_plan="plan",
        pkg_hint="",
    )
    assert "evaluation_scenario" in generation.user
    assert "evaluation_report.json" in generation.user
    assert "median" in generation.user
    assert "build_monitor_inputs" in generation.user


# --------------------------------------------------------------- E-5: 数据层
def test_dataset_truth_reads_probe_step_summary() -> None:
    result = ProbeResult(ok=True, steps=[{
        "step": "dataset_shape", "ok": True,
        "truth": {"changepoints": [128, 256], "test_mask": [153, 511]},
    }])
    assert dataset_truth(result) == {
        "changepoints": [128, 256], "test_mask": [153, 511],
    }
    assert dataset_truth(ProbeResult(ok=True)) == {}


_PROBE_TRUTH_DATA_PY = """import numpy as np


def get_dataset(config):
    rng = np.random.default_rng(0)
    X = rng.normal(size=(128, 4))
    y = rng.normal(size=128)
    cal_mask = np.zeros(128, dtype=bool)
    cal_mask[:64] = True
    test_mask = ~cal_mask
    return {
        "X": X,
        "y_next": y,
        "cal_mask": cal_mask,
        "test_mask": test_mask,
        "changepoints": np.asarray([100], dtype=np.int64),
    }
"""

_PROBE_MODELS_PY = """class Model:
    def forward(self, x):
        return x


def train_model(config, dataset):
    return Model(), {"loss": 0.0}
"""

_PROBE_MAIN_PY = """from config import Config
from data import get_dataset
from models import train_model


def main():
    cfg = Config()
    dataset = get_dataset(cfg)
    train_model(cfg, dataset)
    print("METRIC_DEF: f1")
    print("f1: 1.000000")


if __name__ == "__main__":
    main()
"""


def test_probe_records_dataset_truth_for_stage10(tmp_path: Path) -> None:
    project = tmp_path / "exp"
    project.mkdir()
    (project / "config.py").write_text(
        "class Config:\n    seed = 0\n", encoding="utf-8",
    )
    (project / "data.py").write_text(_PROBE_TRUTH_DATA_PY, encoding="utf-8")
    (project / "models.py").write_text(_PROBE_MODELS_PY, encoding="utf-8")
    (project / "main.py").write_text(_PROBE_MAIN_PY, encoding="utf-8")
    result = run_probe(project, timeout_sec=120, min_samples=64, layers="v1")
    assert result.ok, result.error
    truth = dataset_truth(result)
    assert truth["changepoints"] == [100]
    assert truth["test_mask"] == [64, 127]


# ------------------------------------------------- Stage 10 数据层端到端
_STAGE10_DATA_PY = """import numpy as np


def get_dataset(config):
    rng = np.random.default_rng(0)
    X = rng.normal(size=(128, 4))
    y = rng.normal(size=128)
    cal_mask = np.zeros(128, dtype=bool)
    cal_mask[:64] = True
    test_mask = ~cal_mask
    return {
        "X": X,
        "y_next": y,
        "cal_mask": cal_mask,
        "test_mask": test_mask,
        "changepoints": np.asarray([100], dtype=np.int64),
    }
"""

_STAGE10_MONITORS_PY = """class Monitor:
    def __init__(self, config):
        self.config = config

    def fit_calibration(self, model, dataset):
        self.cal = dataset["X"]

    def score(self, model, dataset):
        return dataset["X"][:, 0]
"""

_STAGE10_MAIN_PY = '''from config import Config
from data import get_dataset
from models import train_model
from monitors import Monitor


def main():
    cfg = Config()
    dataset = get_dataset(cfg)
    model, history = train_model(cfg, dataset)
    monitor = Monitor(cfg)
    monitor.fit_calibration(model, dataset)
    scores = monitor.score(model, dataset)
    value = float(scores[len(scores) // 2])
    print("METRIC_DEF: f1")
    print(f"f1: {value:.6f}")
    print('METRICS_JSON: {"metric": "f1", "value": 0.5, "n_eval": 1, '
          '"per_condition": {"proposed": 0.5}, "source": "measured", '
          '"aggregation": "mean"}')


if __name__ == "__main__":
    main()
'''

_STAGE10_DELIVERED = {
    "config.py": "class Config:\n    seed = 0\n    hidden_dim = 16\n",
    "data.py": _STAGE10_DATA_PY,
    "models.py": _PROBE_MODELS_PY,
    "monitors.py": _STAGE10_MONITORS_PY,
    "main.py": _STAGE10_MAIN_PY,
}

_STAGE10_PLAN_YAML = """topic: synthetic drift detection
baselines:
  - name: baseline
proposed_methods:
  - name: proposed
ablations:
  - name: ablation_a
metrics:
  - f1
"""


def _stage10_blueprint() -> dict:
    return {
        "files": [
            {"name": "config.py", "generation_order": 1},
            {"name": "data.py", "generation_order": 2},
            {"name": "models.py", "generation_order": 3},
            {"name": "monitors.py", "generation_order": 4},
            {"name": "main.py", "generation_order": 5},
        ],
        "metric": "f1",
        "symbols": {
            "config.py": ["Config"],
            "data.py": ["get_dataset"],
            "models.py": ["Model", "train_model"],
            "monitors.py": ["Monitor"],
        },
        "identifiability": {
            "evaluation_scenario": _scenario(
                calibration_split={
                    "calibration": [0, 110],
                    "evaluation": [111, 127],
                    "disjoint": True,
                },
            ),
            "metric_definition": {
                "name": "f1",
                "direction": "maximize",
                "detection_target": "peak",
                "tolerance": 5,
            },
            "ground_truth": {
                "definition": "injected drift onset",
                "ambiguity_rule": "+-1",
            },
            "controls": {
                "positive": {
                    "condition_ref": "proposed",
                    "expected_direction": "increase",
                },
                "negative": {
                    "condition_ref": "ablation_a",
                    "expected_direction": "no_effect",
                },
            },
            "baselines": ["baseline"],
            "hyperparameters": {"hidden_dim": 16},
            "implementation": {},
        },
    }


class _FakeLLM:
    def __init__(self, response: str) -> None:
        self.response = response
        self.config = SimpleNamespace(base_url="http://fake", api_key="fake-key")

    def chat(self, messages, **kwargs):
        _ = kwargs
        return LLMResponse(content=self.response, model="fake-model")

    def chat_with_tools(self, messages, tools=None, **kwargs):
        _ = tools
        return self.chat(messages, **kwargs)


def _config(tmp_path: Path) -> RCConfig:
    data = {
        "project": {"name": "rc-test", "mode": "docs-first"},
        "research": {
            "topic": "synthetic drift detection",
            "domains": ["ml"],
            "daily_paper_count": 2,
            "quality_threshold": 8.2,
        },
        "runtime": {"timezone": "UTC"},
        "notifications": {
            "channel": "local",
            "on_stage_start": False,
            "on_stage_fail": False,
            "on_gate_required": False,
        },
        "knowledge_base": {"backend": "markdown", "root": str(tmp_path / "kb")},
        "llm": {
            "provider": "openai-compatible",
            "base_url": "http://localhost:1234/v1",
            "api_key_env": "RC_TEST_KEY",
            "api_key": "inline-test-key",
            "primary_model": "fake-model",
            "fallback_models": [],
        },
        "experiment": {
            "mode": "sandbox",
            "time_budget_sec": 60,
            "metric_key": "f1",
            "metric_direction": "maximize",
            "code_agent": {"enabled": False, "architecture_planning": False},
            "sandbox": {
                "python_path": __import__("sys").executable,
                "gpu_required": False,
                "max_memory_mb": 1024,
            },
        },
    }
    return RCConfig.from_dict(data, project_root=tmp_path, check_paths=False)


def test_stage10_passes_probe_truth_to_evaluation_scenario_check(
    tmp_path: Path,
) -> None:
    """数据层真值（changepoints/test_mask）接入后，校准含变点判据在运行期生效。"""
    run_dir = tmp_path / "run"
    (run_dir / "stage-08").mkdir(parents=True)
    (run_dir / "stage-08" / "hypotheses.md").write_text(
        "# H1\nsynthetic drift\n", encoding="utf-8",
    )
    (run_dir / "stage-09").mkdir(parents=True)
    (run_dir / "stage-09" / "exp_plan.yaml").write_text(
        _STAGE10_PLAN_YAML, encoding="utf-8",
    )
    stage_dir = run_dir / "stage-10"
    stage_dir.mkdir(parents=True)
    (stage_dir / "architecture_spec.json").write_text(
        json.dumps(_stage10_blueprint(), indent=2), encoding="utf-8",
    )
    response = "\n".join(
        f"```filename:{name}\n{code}```"
        for name, code in _STAGE10_DELIVERED.items()
    )
    result = cg._execute_code_generation(
        stage_dir, run_dir, _config(tmp_path), AdapterBundle(),
        llm=_FakeLLM(response),
    )
    report = json.loads(
        (stage_dir / "identifiability_report.json").read_text(encoding="utf-8"),
    )
    assert ident.SCENARIO_CALIBRATION_CONTAINS_CHANGEPOINT in report["codes"]
    assert result.status == StageStatus.FAILED
    assert result.exit_class == "unidentifiable"

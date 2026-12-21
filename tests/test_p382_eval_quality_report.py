"""P-382（P-378 E-4 + D-1..D-4 批次）：evaluation_report 退化诊断与接线。

覆盖范围：
* E-4 报告构建：现场形态 8 条件 × 3 seeds 全零/无预测/窗口平台/死配置/
  重复 helper/标定含变点 全部显形，干净 A 族场景零诊断；
* 诊断码正反例：results 不可用、场景未声明、正负控缺失、B 族诚实出口、
  E 族 alarm 误用、零真值、split 相交；
* 报告字段：status=warn/pass、scenario/split/conditions/diagnostics、
  results_available；
* Stage 10 端到端接线：生成代码写出 results.json 后，Stage 10 落
  ``evaluation_report.json`` 并记入 artifacts（不新增门禁序号/不改退出类）。
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

from researchclaw.adapters import AdapterBundle
from researchclaw.config import RCConfig
from researchclaw.llm.client import LLMResponse
from researchclaw.pipeline import eval_quality as eq
from researchclaw.pipeline.stage_impls import _code_generation as cg
from researchclaw.pipeline.stages import StageStatus


# --------------------------------------------------------------- fixtures
_SCENARIO = {
    "family": "A",
    "score_semantics": {
        "kind": "window_score", "bounded": True, "monotone": False,
        "window": 32, "stride": 8,
    },
    "calibration_condition": "pure_prechange",
    "threshold_policy": {
        "method": "calibration_quantile", "scope": "per_condition",
        "calibration_source": "calibrated",
    },
    "event_extraction": {"mode": "peak_prominence"},
    "calibration_split": {
        "calibration": [0, 152], "evaluation": [153, 511], "disjoint": True,
    },
}

_IDENT = {
    "controls": {
        "positive": {"condition_ref": "proposed"},
        "negative": {"condition_ref": "ablation_a"},
    },
    "baselines": [{"condition_ref": "baseline"}],
    "ground_truth": {"definition": "injected changepoints"},
    "metric_definition": {"name": "f1", "detection_target": "peak", "tolerance": 5},
    "min_observable_effect": {"value": 0.3, "unit": "normalized_std"},
    "implementation": {},
    "evaluation_scenario": _SCENARIO,
}

_CONDITIONS = (
    "tau", "frechet", "hier", "euclid", "CUSUM", "EWMA", "rm_tau", "rm_frechet",
)


def _onsite_results() -> dict:
    conditions = {}
    for idx, name in enumerate(_CONDITIONS):
        conditions[name] = {
            f"seed_{seed}": {
                "precision": 0.0,
                "recall": 0.0,
                "f1": 0.0,
                "false_alarm": 0.0,
                "delay": 5.0,
                "n_pred": 0,
                "n_true": 2,
                "tp": 0,
                "fp": 0,
                "fn": 2,
                "frechet_drift_distance_error": 0.004 + 0.001 * seed + 0.01 * idx,
            }
            for seed in range(3)
        }
    return {"completed_runs": 24, "conditions": conditions}


def _onsite_generated_report() -> dict:
    return {
        "n_timesteps": 512,
        "conditions": {
            "tau": {"score_unique_values": 39, "score_min": 7.56, "score_max": 18.59},
            "frechet": {"score_unique_values": 16, "score_min": 0.50, "score_max": 0.76},
            "hier": {"score_unique_values": 42, "score_min": 8.16, "score_max": 19.23},
            "euclid": {"score_unique_values": 16, "score_min": 0.43, "score_max": 0.64},
        },
    }


_ONSITE_FILES = {
    "config.py": (
        "class Config:\n"
        "    tau_kl_threshold = 0.01\n"
        "    frechet_threshold = 0.05\n"
        "    hierarchical_coarse_threshold = 0.02\n"
        "    hierarchical_fine_threshold = 0.08\n"
        "    ewma_threshold = 3.0\n"
        "    changepoint_tolerance = 5\n"
    ),
    "evaluate.py": (
        "import numpy as np\n\n\n"
        "def build_monitor_inputs(dataset, config=None):\n"
        "    if not dataset.get('changepoints'):\n"
        "        return {'regime': np.diff(dataset.get('regime_labels', []))}\n"
        "    return {}\n\n\n"
        "def evaluate_monitor(monitor, dataset, config):\n"
        "    scores = np.asarray(monitor.score(dataset))\n"
        "    threshold = np.median(scores) + 2.0 * np.std(scores)\n"
        "    return {'threshold': threshold}\n"
    ),
    "methods.py": (
        "import numpy as np\n\n\n"
        "def build_monitor_inputs(dataset, config=None):\n"
        "    return {}\n\n\n"
        "class Monitor:\n"
        "    def score(self, dataset):\n"
        "        return np.zeros(len(dataset['X']))\n"
    ),
}


def _codes(report: dict) -> set[str]:
    return {item["code"] for item in report["diagnostics"]}


# --------------------------------------------------------------- E-4 现场形态
def test_onsite_shape_report_flags_all_degradation_codes() -> None:
    report = eq.build_evaluation_report(
        results=_onsite_results(),
        files=_ONSITE_FILES,
        scenario=_SCENARIO,
        identifiability=_IDENT,
        changepoints=[128, 256, 384],
        evaluation_range=(153, 511),
        report_inputs={"generated_report": _onsite_generated_report()},
        tolerance=5,
    )
    codes = _codes(report)
    assert {
        "evaluation_calibration_contains_changepoint",
        "evaluation_no_predictions",
        "evaluation_degenerate_scores",
        "evaluation_threshold_unused",
        "evaluation_all_conditions_identical",
        "evaluation_fallback_delay",
        "evaluation_duplicate_helper",
    } <= codes
    assert "evaluation_calibration_overlap" not in codes
    assert "evaluation_zero_true_events" not in codes
    assert report["status"] == "warn"
    assert report["scenario"]["declared"] is True
    assert report["scenario"]["family"] == "A"
    assert report["scenario"]["threshold_method"] == "calibration_quantile"
    assert report["split"]["contains_declared_changepoint"] is True
    assert report["split"]["disjoint"] is True
    assert report["split"]["truth_available"] is True
    assert report["results_available"] is True
    assert len(report["conditions"]) == 8
    tau = report["conditions"]["tau"]
    assert tau["n_pred"] == 0
    assert tau["n_true"] == 2
    assert tau["score_unique_values"] == 39
    detail = {d["code"]: d["detail"] for d in report["diagnostics"]}
    assert "tau_kl_threshold" in detail["evaluation_threshold_unused"]
    assert "build_monitor_inputs" in detail["evaluation_duplicate_helper"]
    assert "frechet" in detail["evaluation_degenerate_scores"]


def test_clean_a_scenario_report_has_no_diagnostics() -> None:
    results = {
        "conditions": {
            "proposed": {
                "seed_0": {
                    "precision": 1.0, "recall": 0.667, "f1": 0.8, "false_alarm": 0.0,
                    "delay": 1.0, "n_pred": 2, "n_true": 3, "tp": 2, "fp": 0, "fn": 1,
                },
                "seed_1": {
                    "precision": 1.0, "recall": 0.667, "f1": 0.8, "false_alarm": 0.0,
                    "delay": 2.0, "n_pred": 2, "n_true": 3, "tp": 2, "fp": 0, "fn": 1,
                },
            },
            "baseline": {
                "seed_0": {
                    "precision": 0.5, "recall": 0.333, "f1": 0.4, "false_alarm": 0.0,
                    "delay": 2.0, "n_pred": 2, "n_true": 3, "tp": 1, "fp": 1, "fn": 2,
                },
                "seed_1": {
                    "precision": 0.5, "recall": 0.333, "f1": 0.4, "false_alarm": 0.0,
                    "delay": 2.0, "n_pred": 2, "n_true": 3, "tp": 1, "fp": 1, "fn": 2,
                },
            },
        },
    }
    files = {
        "config.py": "class Config:\n    detection_threshold = 2.4\n",
        "evaluate.py": (
            "def evaluate_monitor(monitor, dataset, config):\n"
            "    threshold = float(config.detection_threshold)\n"
            "    return {'threshold': threshold}\n"
        ),
    }
    generated = {
        "n_timesteps": 512,
        "conditions": {
            "proposed": {"score_unique_values": 300, "score_min": 0.0, "score_max": 4.0},
            "baseline": {"score_unique_values": 280, "score_min": 0.0, "score_max": 3.5},
        },
    }
    scenario = dict(_SCENARIO)
    scenario["calibration_split"] = {
        "calibration": [0, 127], "evaluation": [128, 511], "disjoint": True,
    }
    report = eq.build_evaluation_report(
        results=results,
        files=files,
        scenario=scenario,
        identifiability=_IDENT,
        changepoints=[128, 256, 384],
        evaluation_range=(128, 511),
        report_inputs={"generated_report": generated},
        tolerance=5,
    )
    assert report["diagnostics"] == []
    assert report["status"] == "pass"
    assert report["diagnostic_codes"] == []
    assert report["split"]["contains_declared_changepoint"] is False


def test_results_unavailable_still_reports() -> None:
    report = eq.build_evaluation_report(
        results=None,
        files={"config.py": "class Config:\n    pass\n"},
        scenario=_SCENARIO,
        identifiability=_IDENT,
        changepoints=[],
        evaluation_range=(153, 511),
        tolerance=5,
    )
    assert report["results_available"] is False
    assert "evaluation_results_unavailable" in _codes(report)
    assert report["status"] == "warn"
    # 无真值时 contains 绝不是 True（不冒充结论）
    assert report["split"]["contains_declared_changepoint"] is False
    assert report["split"]["truth_available"] is False


def test_scenario_and_control_diagnostics() -> None:
    results = {
        "conditions": {
            "proposed": {"seed_0": {
                "n_pred": 1, "n_true": 2, "tp": 1, "fp": 0, "fn": 1, "delay": 1.0,
                "precision": 1.0, "recall": 0.5, "f1": 0.667, "false_alarm": 0.0,
            }},
        },
    }
    undeclared = eq.build_evaluation_report(
        results=results, files={}, scenario=None, identifiability=None,
        changepoints=[128], evaluation_range=(128, 511), tolerance=5,
    )
    assert "evaluation_scenario_undeclared" in _codes(undeclared)
    assert undeclared["scenario"]["declared"] is False

    block = dict(_IDENT)
    block["controls"] = {"positive": {"condition_ref": "p"}}
    report = eq.build_evaluation_report(
        results=results, files={}, scenario=_SCENARIO, identifiability=block,
        changepoints=[100], evaluation_range=(153, 511), tolerance=5,
    )
    assert "evaluation_no_negative_control" in _codes(report)
    assert "evaluation_no_positive_control" not in _codes(report)

    b_scenario = dict(_SCENARIO)
    b_scenario["family"] = "B"
    b_scenario["calibration_condition"] = "contaminated"
    b_report = eq.build_evaluation_report(
        results=results, files={}, scenario=b_scenario, identifiability=_IDENT,
        changepoints=[128], evaluation_range=(153, 511), tolerance=5,
    )
    assert "evaluation_not_identifiable" in _codes(b_report)

    e_scenario = dict(_SCENARIO)
    e_scenario["family"] = "E"
    e_scenario["calibration_condition"] = "none"
    e_scenario["score_semantics"] = {"kind": "aggregate"}
    e_scenario["threshold_policy"] = {"method": "statistical_test", "scope": "per_condition"}
    e_scenario["event_extraction"] = {"mode": "none"}
    e_scenario["calibration_split"] = {}
    e_report = eq.build_evaluation_report(
        results=results, files={}, scenario=e_scenario, identifiability=_IDENT,
        changepoints=[], evaluation_range=None, tolerance=5,
    )
    assert "evaluation_alarm_on_aggregate" in _codes(e_report)


def test_zero_true_overlap_and_degenerate_ptp() -> None:
    results = {
        "conditions": {
            "proposed": {"seed_0": {
                "n_pred": 2, "n_true": 0, "tp": 0, "fp": 2, "fn": 0, "delay": 3.0,
                "precision": 0.0, "recall": 0.0, "f1": 0.0, "false_alarm": 0.0,
            }},
            "baseline": {"seed_0": {
                "n_pred": 3, "n_true": 0, "tp": 0, "fp": 3, "fn": 0, "delay": 2.0,
                "precision": 0.0, "recall": 0.0, "f1": 0.0, "false_alarm": 0.0,
            }},
        },
    }
    generated = {
        "conditions": {
            "proposed": {"score_unique_values": 40, "score_min": 1.0, "score_max": 1.0},
            "baseline": {"score_unique_values": 40, "score_min": 1.0, "score_max": 2.0},
        },
    }
    scenario = dict(_SCENARIO)
    scenario["calibration_split"] = {
        "calibration": [0, 200], "evaluation": [150, 511], "disjoint": True,
    }
    report = eq.build_evaluation_report(
        results=results, files={}, scenario=scenario, identifiability=_IDENT,
        changepoints=[300], evaluation_range=(150, 511),
        report_inputs={"generated_report": generated}, tolerance=5,
    )
    codes = _codes(report)
    assert "evaluation_zero_true_events" in codes
    assert "evaluation_calibration_overlap" in codes
    assert "evaluation_degenerate_scores" in codes


# --------------------------------------------------------------- Stage 10 接线
_STAGE10_DATA_PY = """import numpy as np


def get_dataset(config):
    rng = np.random.default_rng(0)
    X = rng.normal(size=(128, 4))
    y = rng.normal(size=128)
    return {"X": X, "y_next": y}
"""

_STAGE10_MODELS_PY = """class Model:
    def forward(self, x):
        return x


def train_model(config, dataset):
    return Model(), {"loss": 0.0}
"""

_STAGE10_MONITORS_PY = """class Monitor:
    def __init__(self, config):
        self.config = config

    def fit_calibration(self, model, dataset):
        self.cal = dataset["X"]

    def score(self, model, dataset):
        return dataset["X"][:, 0]
"""

_STAGE10_MAIN_PY = '''import json

from config import Config
from data import get_dataset
from models import train_model


def main():
    cfg = Config()
    dataset = get_dataset(cfg)
    train_model(cfg, dataset)
    results = {
        "conditions": {
            "proposed": {
                "seed_0": {
                    "precision": 0.0, "recall": 0.0, "f1": 0.0,
                    "false_alarm": 0.0, "delay": 5.0,
                    "n_pred": 0, "n_true": 2, "tp": 0, "fp": 0, "fn": 2,
                },
            },
        },
    }
    with open("results.json", "w", encoding="utf-8") as handle:
        json.dump(results, handle)
    print("METRIC_DEF: f1")
    print("f1: 0.000000")
    print('METRICS_JSON: {"metric": "f1", "value": 0.0, "n_eval": 1, '
          '"per_condition": {"proposed": 0.0}, "source": "measured", '
          '"aggregation": "mean"}')


if __name__ == "__main__":
    main()
'''

_STAGE10_FILES = {
    "config.py": "class Config:\n    seed = 0\n    hidden_dim = 16\n",
    "data.py": _STAGE10_DATA_PY,
    "models.py": _STAGE10_MODELS_PY,
    "monitors.py": _STAGE10_MONITORS_PY,
    "main.py": _STAGE10_MAIN_PY,
}

_PLAN_YAML = """topic: synthetic drift detection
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
            "evaluation_scenario": _SCENARIO,
            "metric_definition": {
                "name": "f1", "direction": "maximize",
                "detection_target": "peak", "tolerance": 5,
            },
            "ground_truth": {"definition": "injected drift onset", "ambiguity_rule": "+-1"},
            "controls": {
                "positive": {"condition_ref": "proposed", "expected_direction": "increase"},
                "negative": {"condition_ref": "ablation_a", "expected_direction": "no_effect"},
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
            "topic": "synthetic drift detection", "domains": ["ml"],
            "daily_paper_count": 2, "quality_threshold": 8.2,
        },
        "runtime": {"timezone": "UTC"},
        "notifications": {
            "channel": "local", "on_stage_start": False,
            "on_stage_fail": False, "on_gate_required": False,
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
            "mode": "sandbox", "time_budget_sec": 60,
            "metric_key": "f1", "metric_direction": "maximize",
            "code_agent": {"enabled": False, "architecture_planning": False},
            "sandbox": {
                "python_path": __import__("sys").executable,
                "gpu_required": False, "max_memory_mb": 1024,
            },
        },
    }
    return RCConfig.from_dict(data, project_root=tmp_path, check_paths=False)


def test_stage10_writes_evaluation_report_artifact(tmp_path: Path) -> None:
    run_dir = tmp_path / "run"
    (run_dir / "stage-08").mkdir(parents=True)
    (run_dir / "stage-08" / "hypotheses.md").write_text(
        "# H1\nsynthetic drift\n", encoding="utf-8",
    )
    (run_dir / "stage-09").mkdir(parents=True)
    (run_dir / "stage-09" / "exp_plan.yaml").write_text(_PLAN_YAML, encoding="utf-8")
    stage_dir = run_dir / "stage-10"
    stage_dir.mkdir(parents=True)
    (stage_dir / "architecture_spec.json").write_text(
        json.dumps(_stage10_blueprint(), indent=2), encoding="utf-8",
    )
    response = "\n".join(
        f"```filename:{name}\n{code}```"
        for name, code in _STAGE10_FILES.items()
    )
    result = cg._execute_code_generation(
        stage_dir, run_dir, _config(tmp_path), AdapterBundle(),
        llm=_FakeLLM(response),
    )
    report_path = stage_dir / "evaluation_report.json"
    assert report_path.is_file()
    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert report["results_available"] is True
    assert "evaluation_no_predictions" in report["diagnostic_codes"]
    assert report["status"] == "warn"
    assert report["scenario"]["family"] == "A"
    assert result.status == StageStatus.DONE
    assert "evaluation_report.json" in result.artifacts

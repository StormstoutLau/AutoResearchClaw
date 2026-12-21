"""P-373 (B-42 O-5): Stage 10 identifiability gate — execution path.

用**真实** `_execute_code_generation`（桩 LLM + 合成健康项目 + 预置蓝图）把
Stage 10 走到 identifiability 门，核对三件事：

1. 门真的在真实调度里执行，且 `identifiability_report.json` 落盘、`status`
   三态与输入一致；
2. 门在 gate_report 里的位置正确：`evidence` 之后、`grant` 之前；
3. 出口类正确：违反声明 ⇒ `FAILED` + `exit_class=unidentifiable` 且**没有**
   `grant` 记录（提前返回）；`undeclared` ⇒ `warn` 且继续；声明一致 ⇒ `pass`。

此前（P-367）只有源码级接线守卫，本文件补齐 P-372 遗留的 O-5「执行面」。
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

from researchclaw.adapters import AdapterBundle
from researchclaw.config import RCConfig
from researchclaw.llm.client import LLMResponse
from researchclaw.pipeline.stage_impls import _code_generation as cg
from researchclaw.pipeline.stages import StageStatus

CONFIG_PY = """class Config:
    seed = 0
    hidden_dim = 16
"""

DATA_PY = """import numpy as np


def get_dataset(config):
    rng = np.random.default_rng(0)
    X = rng.normal(size=(128, 4))
    y = rng.normal(size=128)
    return {
        "X": X,
        "y_next": y,
        "cal_mask": np.ones(128, dtype=bool),
        "test_mask": np.ones(128, dtype=bool),
    }
"""

MODELS_PY = """class Model:
    def forward(self, x):
        return x


def train_model(config, dataset):
    return Model(), {"loss": 0.0}
"""

MONITORS_PY = """class Monitor:
    def __init__(self, config):
        self.config = config

    def fit_calibration(self, model, dataset):
        self.cal = dataset["X"]

    def score(self, model, dataset):
        return dataset["X"][:, 0]
"""

MAIN_PY = '''from config import Config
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
    print(f"WARN: history={len(history)}")


if __name__ == "__main__":
    main()
'''

_DELIVERED = {
    "config.py": CONFIG_PY,
    "data.py": DATA_PY,
    "models.py": MODELS_PY,
    "monitors.py": MONITORS_PY,
    "main.py": MAIN_PY,
}

_RESPONSE = "\n".join(
    f"```filename:{name}\n{code}```" for name, code in _DELIVERED.items()
)

PLAN_YAML = """topic: synthetic drift detection
baselines:
  - name: baseline
proposed_methods:
  - name: proposed
ablations:
  - name: ablation_a
metrics:
  - f1
"""


def _declaration(*, hyperparameters: dict) -> dict:
    return {
        "metric_definition": {
            "name": "f1",
            "direction": "maximize",
            "detection_target": "onset",
            "tolerance": 0.05,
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
        "hyperparameters": hyperparameters,
        "implementation": {},
    }


def _blueprint(*, identifiability: dict | None) -> dict:
    bp: dict = {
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
    }
    if identifiability is not None:
        bp["identifiability"] = identifiability
    return bp


class _FakeLLM:
    """Fixed response for every chat call; no network."""

    def __init__(self, response: str = _RESPONSE) -> None:
        self.response = response
        self.calls: list[list[dict]] = []
        self.config = SimpleNamespace(base_url="http://fake", api_key="fake-key")

    def chat(self, messages, **kwargs):
        _ = kwargs
        self.calls.append(messages)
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


def _run_stage10(
    tmp_path: Path, *, identifiability: dict | None
):
    """Seed a minimal run and drive the REAL Stage 10 function to the gate."""
    run_dir = tmp_path / "run"
    (run_dir / "stage-08").mkdir(parents=True)
    (run_dir / "stage-08" / "hypotheses.md").write_text(
        "# H1\nsynthetic drift\n", encoding="utf-8"
    )
    (run_dir / "stage-09").mkdir(parents=True)
    (run_dir / "stage-09" / "exp_plan.yaml").write_text(PLAN_YAML, encoding="utf-8")
    stage_dir = run_dir / "stage-10"
    stage_dir.mkdir(parents=True)
    (stage_dir / "architecture_spec.json").write_text(
        json.dumps(_blueprint(identifiability=identifiability), indent=2),
        encoding="utf-8",
    )
    result = cg._execute_code_generation(
        stage_dir, run_dir, _config(tmp_path), AdapterBundle(), llm=_FakeLLM(),
    )
    return stage_dir, result


def _gate_rows(stage_dir: Path) -> list[tuple[str, str]]:
    data = json.loads((stage_dir / "gate_report.json").read_text(encoding="utf-8"))
    return [(row["gate"], row["status"]) for row in data["gates"]]


def _ident_gate(stage_dir: Path) -> dict:
    data = json.loads((stage_dir / "gate_report.json").read_text(encoding="utf-8"))
    return next(row for row in data["gates"] if row["gate"] == "identifiability")


def _report(stage_dir: Path) -> dict:
    return json.loads(
        (stage_dir / "identifiability_report.json").read_text(encoding="utf-8")
    )


def test_declared_and_consistent_passes_and_continues(tmp_path: Path) -> None:
    stage_dir, result = _run_stage10(
        tmp_path,
        identifiability=_declaration(hyperparameters={"hidden_dim": 16}),
    )

    assert result.status == StageStatus.DONE
    assert result.exit_class is None
    assert _report(stage_dir)["status"] == "pass"
    assert ("identifiability", "pass") in _gate_rows(stage_dir)
    assert ("grant", "pass") in _gate_rows(stage_dir)


def test_declared_but_violated_fails_as_unidentifiable_before_grant(
    tmp_path: Path,
) -> None:
    stage_dir, result = _run_stage10(
        tmp_path,
        identifiability=_declaration(hyperparameters={"hidden_dim": 99}),
    )

    assert result.status == StageStatus.FAILED
    assert result.exit_class == "unidentifiable"
    assert "identifiability_hyperparam_drift" in (result.error or "")

    report = _report(stage_dir)
    assert report["status"] == "fail"
    assert report["codes"] == ["identifiability_hyperparam_drift"]
    assert "identifiability_report.json" in result.artifacts

    gate = _ident_gate(stage_dir)
    assert gate["status"] == "fail"
    assert gate["exit_class"] == "unidentifiable"
    rows = _gate_rows(stage_dir)
    assert ("grant", "pass") not in rows
    assert not any(name == "grant" for name, _ in rows)


def test_undeclared_blueprint_warns_and_continues(tmp_path: Path) -> None:
    stage_dir, result = _run_stage10(tmp_path, identifiability=None)

    assert result.status == StageStatus.DONE
    assert _report(stage_dir)["status"] == "undeclared"

    gate = _ident_gate(stage_dir)
    assert gate["status"] == "warn"
    assert gate["exit_class"] == "unidentifiable"
    assert gate["reason"] == "identifiability_undeclared"
    assert ("grant", "pass") in _gate_rows(stage_dir)


def test_identifiability_gate_sits_between_evidence_and_grant(tmp_path: Path) -> None:
    stage_dir, _ = _run_stage10(
        tmp_path,
        identifiability=_declaration(hyperparameters={"hidden_dim": 16}),
    )
    names = [name for name, _ in _gate_rows(stage_dir)]
    assert names.index("evidence") < names.index("identifiability") < names.index("grant")

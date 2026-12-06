"""P-290: Stage 10 probe diagnostics and always-on protocol profile."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

from researchclaw.pipeline.integration_probe import (
    ProbeResult,
    build_probe_diagnostics,
    run_probe,
    write_probe_diagnostics,
)
from researchclaw.pipeline.stage_impls import _code_generation
from researchclaw.pipeline.stages import StageStatus

CONFIG_PY = '''class Config:
    seed = 0
'''

DATA_PY = '''
import numpy as np


def get_dataset(config):
    rng = np.random.default_rng(0)
    return {
        "X": rng.normal(size=(128, 4)),
        "y_next": rng.normal(size=128),
    }
'''

BAD_TRAIN_PY = '''
class Model:
    def forward(self, x):
        return x


def train_model(model, X_train, y_train, config):
    return Model(), {}
'''


def _write_project(root: Path) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    (root / "config.py").write_text(CONFIG_PY, encoding="utf-8")
    (root / "data.py").write_text(DATA_PY, encoding="utf-8")
    (root / "models.py").write_text(BAD_TRAIN_PY, encoding="utf-8")
    (root / "main.py").write_text(
        "if __name__ == '__main__':\n    pass\n", encoding="utf-8"
    )
    return root


def test_build_probe_diagnostics_names_expectation_and_signature(
    tmp_path: Path,
) -> None:
    result = run_probe(_write_project(tmp_path / "exp"))

    assert result.ok is False
    assert result.failed_step == "train"

    payload = build_probe_diagnostics(result)

    assert payload["failed_step"] == "train"
    assert payload["target"] == "models.py"
    assert "train_model(config, dataset)" in payload["expected"]
    assert payload["actual"] == "(model, X_train, y_train, config)"
    assert "train entry signature" in payload["error"]
    assert payload["traceback_tail"]
    assert len(payload["traceback_tail"].splitlines()) <= 20
    assert payload["anchors"] == ["stage-10/integration_probe.json"]


def test_write_probe_diagnostics_is_valid_json(tmp_path: Path) -> None:
    result = run_probe(_write_project(tmp_path / "exp"))
    stage_dir = tmp_path / "stage-10"

    path = write_probe_diagnostics(stage_dir, result, target="models.py")

    assert path is not None
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert payload["target"] == "models.py"
    assert payload["code"] == "train"
    assert payload["layer"] == "hard_fail"
    assert isinstance(payload["steps"], list)


def test_wrapper_writes_protocol_profile_on_failed_result(
    tmp_path: Path, monkeypatch,
) -> None:
    stage_dir = tmp_path / "stage-10"
    stage_dir.mkdir(parents=True)
    (stage_dir / "repair_trace.jsonl").write_text(
        json.dumps({
            "phase": "whole_file",
            "accepted": ["models.py"],
            "model": "test-model",
        }) + "\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(
        _code_generation,
        "_execute_code_generation_impl",
        lambda *args, **kwargs: SimpleNamespace(status=StageStatus.FAILED),
    )
    config = SimpleNamespace(experiment=SimpleNamespace(mode="sandbox"))

    result = _code_generation._execute_code_generation(
        stage_dir, tmp_path, config, object(), llm=None,
    )

    assert result.status == StageStatus.FAILED
    profile = json.loads(
        (stage_dir / "protocol_profile.json").read_text(encoding="utf-8")
    )
    assert "test-model" in profile["models"]


def test_probe_report_target_uses_current_probe() -> None:
    probe = ProbeResult(
        ok=False,
        failed_step="monitor:HiddenStateTauKLMonitor",
        files=["monitors.py"],
    )

    assert (
        _code_generation._probe_report_target(probe, {"models.py": "", "monitors.py": ""})
        == "monitors.py"
    )


def test_probe_report_target_prefers_module_on_disk() -> None:
    probe = ProbeResult(
        ok=False,
        failed_step="train",
        files=["models.py", "training.py"],
    )

    assert (
        _code_generation._probe_report_target(probe, {"training.py": ""})
        == "training.py"
    )
    assert _code_generation._probe_report_target(probe, {}) == "models.py"


def test_probe_repair_round_budget_allows_third_round() -> None:
    probe = ProbeResult(
        ok=False,
        failed_step="dataset_shape",
        files=["data.py"],
        layer="hard_fail",
    )

    assert _code_generation._next_probe_repair_round(
        0, probe, {"data.py": ""}, object(),
    ) == ["data.py"]
    assert _code_generation._next_probe_repair_round(
        1, probe, {"data.py": ""}, object(),
    ) == ["data.py"]
    assert _code_generation._next_probe_repair_round(
        2, probe, {"data.py": ""}, object(),
    ) == ["data.py"]
    assert _code_generation._next_probe_repair_round(
        3, probe, {"data.py": ""}, object(),
    ) == []


def test_probe_repair_round_returns_every_failing_file() -> None:
    """P-300: one round repairs all failing files the probe reported."""
    probe = ProbeResult(
        ok=False,
        failed_step="monitor:A",
        files=["methods_adjoint.py", "methods_base.py", "missing.py"],
        layer="hard_fail",
    )

    assert _code_generation._next_probe_repair_round(
        0, probe, {"methods_adjoint.py": "", "methods_base.py": ""}, object(),
    ) == ["methods_adjoint.py", "methods_base.py"]


def test_probe_repair_round_gates_on_status_and_sources() -> None:
    hard = ProbeResult(
        ok=False, failed_step="dataset_shape", files=["data.py"], layer="hard_fail",
    )
    ok_probe = ProbeResult(ok=True, files=["data.py"], layer="ok")

    assert _code_generation._next_probe_repair_round(0, ok_probe, {"data.py": ""}, object()) == []
    assert _code_generation._next_probe_repair_round(0, hard, {"data.py": ""}, None) == []
    assert _code_generation._next_probe_repair_round(0, hard, {}, object()) == []


def test_blueprint_monitor_names_skips_abstract_base() -> None:
    blueprint = {
        "files": [
            {
                "name": "methods.py",
                "classes": [
                    {"name": "BaseDriftMonitor"},
                    {"name": "HiddenStateTauKLMonitor"},
                    {"name": "Config"},
                ],
            },
            {"name": "data.py", "classes": [{"name": "Dataset"}]},
        ]
    }

    assert _code_generation._blueprint_monitor_names(blueprint) == [
        "HiddenStateTauKLMonitor"
    ]
    assert _code_generation._blueprint_monitor_names(None) == []
    assert _code_generation._blueprint_monitor_names({}) == []

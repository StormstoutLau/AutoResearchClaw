"""R-1 (P-242): Stage 10 integration probe."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from researchclaw.pipeline.integration_probe import (
    MISSING_TRAIN_ENTRY,
    ProbeResult,
    repair_issues,
    run_probe,
    write_probe_report,
)

T = 128

CONFIG_PY = '''class Config:
    seed = 0
    hidden_dim = 16
'''

DATA_PY = '''
import numpy as np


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
'''

MODELS_PY = '''
class Model:
    def forward(self, x):
        return x


def train_model(config, dataset):
    return Model(), {"loss": 0.0}
'''

MONITORS_PY = '''
class Monitor:
    def __init__(self, config):
        self.config = config

    def fit_calibration(self, model, dataset):
        self.cal = dataset["X"]

    def score(self, model, dataset):
        return dataset["X"][:, 0]
'''


def _write_project(
    root: Path,
    *,
    config: str = CONFIG_PY,
    data: str = DATA_PY,
    models: str = MODELS_PY,
    monitors: str | None = MONITORS_PY,
) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    (root / "config.py").write_text(config, encoding="utf-8")
    (root / "data.py").write_text(data, encoding="utf-8")
    (root / "models.py").write_text(models, encoding="utf-8")
    if monitors is not None:
        (root / "monitors.py").write_text(monitors, encoding="utf-8")
    (root / "main.py").write_text(
        "if __name__ == '__main__':\n    pass\n", encoding="utf-8"
    )
    return root


def _snapshot(root: Path) -> set[str]:
    return {path.relative_to(root).as_posix() for path in root.rglob("*")}


def test_healthy_project_passes(tmp_path: Path) -> None:
    root = _write_project(tmp_path / "exp")

    result = run_probe(root)

    assert result.ok, result.error
    assert result.failed_step is None
    monitor_steps = [
        step["step"] for step in result.steps
        if step["step"].startswith("monitor:")
    ]
    assert monitor_steps == ["monitor:Monitor"]


def test_dataset_none_fails(tmp_path: Path) -> None:
    data = '''
def get_dataset(config):
    return None
'''
    root = _write_project(tmp_path / "exp", data=data)

    result = run_probe(root)

    assert result.ok is False
    assert result.failed_step == "dataset_none"
    assert "data.py" in result.files


def test_train_raising_fails(tmp_path: Path) -> None:
    models = '''
class Model:
    def forward(self, x):
        return x


def train_model(config, dataset):
    raise RuntimeError("boom")
'''
    root = _write_project(tmp_path / "exp", models=models)

    result = run_probe(root)

    assert result.ok is False
    assert result.failed_step == "train"
    assert "boom" in result.error
    assert "models.py" in result.files


def test_missing_train_entry_reports_train_with_candidates(tmp_path: Path) -> None:
    models = '''
class Model:
    def forward(self, x):
        return x
'''
    root = _write_project(tmp_path / "exp", models=models)

    result = run_probe(root)

    assert result.ok is False
    assert result.failed_step == "train"
    assert "models.py" in result.files


def test_monitor_requiring_window_fails(tmp_path: Path) -> None:
    monitors = '''
class WindowMonitor:
    def __init__(self, *, window):
        self.window = window

    def fit_calibration(self, model, dataset):
        self.cal = model

    def score(self, model, dataset):
        return [1.0, 2.0]
'''
    root = _write_project(tmp_path / "exp", monitors=monitors)

    result = run_probe(root)

    assert result.ok is False
    assert result.failed_step == "monitor:WindowMonitor"
    assert "must accept (config)" in result.error


def test_abstract_base_and_leaf_runs_only_leaf(tmp_path: Path) -> None:
    monitors = '''
class BaseMonitor:
    def fit_calibration(self, model, dataset):
        raise NotImplementedError

    def score(self, model, dataset):
        raise NotImplementedError


class LeafMonitor(BaseMonitor):
    def __init__(self, config):
        self.config = config

    def fit_calibration(self, model, dataset):
        self.cal = dataset["X"]

    def score(self, model, dataset):
        return dataset["X"][:, 1]
'''
    root = _write_project(tmp_path / "exp", monitors=monitors)

    result = run_probe(root)

    assert result.ok, result.error
    monitor_steps = [
        step["step"] for step in result.steps
        if step["step"].startswith("monitor:")
    ]
    assert monitor_steps == ["monitor:LeafMonitor"]


def test_mapping_is_passed_through_as_is(tmp_path: Path) -> None:
    data = '''
import numpy as np


def get_dataset(config):
    rng = np.random.default_rng(1)
    X = rng.normal(size=(128, 4))
    return {
        "X": X,
        "y_next": rng.normal(size=128),
        "custom_key": 42,
        "cal_mask": np.ones(128, dtype=bool),
        "test_mask": np.ones(128, dtype=bool),
    }
'''
    monitors = '''
class KeyMonitor:
    def __init__(self, config):
        self.config = config

    def fit_calibration(self, model, dataset):
        self.cal = dataset["X"]

    def score(self, model, dataset):
        assert dataset["custom_key"] == 42
        return dataset["X"][:, 2]
'''
    root = _write_project(tmp_path / "exp", data=data, monitors=monitors)

    result = run_probe(root)

    assert result.ok, result.error


def test_single_argument_monitor_receives_dataset(tmp_path: Path) -> None:
    monitors = '''
class ScoresMonitor:
    def __init__(self, config):
        self.config = config

    def fit_calibration(self, dataset):
        self.cal = dataset["X"]

    def score(self, dataset):
        return dataset["X"][:, 3]
'''
    root = _write_project(tmp_path / "exp", monitors=monitors)

    result = run_probe(root)

    assert result.ok, result.error
    assert result.steps[-1]["step"] == "monitor:ScoresMonitor"


CLASS_PIPELINE_DATA = '''
import numpy as np


class FeatureFrame:
    def __init__(self, values):
        self.values = values


def _tensor(values):
    return np.asarray(values)


def _rolling_mean(values, window):
    return np.convolve(values, np.ones(window) / window, mode="valid")
'''


def test_class_pipeline_without_entry_reports_data_entry(tmp_path: Path) -> None:
    root = _write_project(tmp_path / "exp", data=CLASS_PIPELINE_DATA)

    result = run_probe(root)

    assert result.ok is False
    assert result.failed_step == "data_entry"
    assert result.files == ["data.py"]


def test_no_monitors_is_ok_and_skips(tmp_path: Path) -> None:
    root = _write_project(tmp_path / "exp", monitors=None)

    result = run_probe(root)

    assert result.ok, result.error
    skipped = [step for step in result.steps if step.get("skipped")]
    assert skipped and skipped[0]["skipped"] == "no monitor classes"


def test_project_directory_is_unchanged(tmp_path: Path) -> None:
    root = _write_project(tmp_path / "exp")
    before = _snapshot(root)

    run_probe(root)

    after = _snapshot(root)
    assert after == before


def test_write_probe_report_is_valid_json(tmp_path: Path) -> None:
    result = ProbeResult(
        ok=True,
        failed_step=None,
        error="",
        steps=[{"step": "import_modules", "ok": True, "elapsed_sec": 0.0}],
        elapsed_sec=0.1,
        files=["data.py"],
        raw={"ok": True, "failed_step": None},
    )

    path = write_probe_report(tmp_path / "stage", result)

    payload = json.loads(path.read_text(encoding="utf-8"))
    assert payload["ok"] is True
    assert payload["files"] == ["data.py"]
    assert payload["steps"][0]["step"] == "import_modules"
    assert payload["raw"]["ok"] is True


def test_repair_issues_train_runtime_error_keeps_its_own_text() -> None:
    result = ProbeResult(
        ok=False,
        failed_step="train",
        error="RuntimeError: matmul shape mismatch",
        steps=[{
            "step": "train",
            "ok": False,
            "traceback": "Traceback (most recent call last): ...",
        }],
    )

    text = repair_issues(result, "models.py")

    assert "RuntimeError: matmul shape mismatch" in text
    assert "No module-level training entry" not in text
    assert "Traceback" in text


def test_repair_issues_missing_train_entry_requests_contract() -> None:
    result = ProbeResult(
        ok=False,
        failed_step="train",
        error=MISSING_TRAIN_ENTRY,
        steps=[{"step": "train", "ok": False}],
    )

    text = repair_issues(result, "models.py")

    assert "train_model(config" in text
    assert "Do not modify main.py" in text


def test_repair_issues_data_entry_requests_dataset_contract() -> None:
    result = ProbeResult(
        ok=False,
        failed_step="data_entry",
        error="no white-listed data entry found",
        steps=[{"step": "data_entry", "ok": False}],
    )

    text = repair_issues(result, "data.py")

    assert "get_dataset(config)" in text
    assert "train_model(config" in text


def test_probe_repair_code_accepts_named_target_only() -> None:
    from researchclaw.pipeline.stage_impls._code_generation import (
        _probe_repair_code,
    )

    content = (
        "```filename:data.py\nprint('data')\n```\n\n"
        "```filename:models.py\nprint('models')\n```\n"
    )

    assert _probe_repair_code(content, "models.py") == "print('models')"
    assert _probe_repair_code(content, "monitors.py") == ""


def test_timeout_is_reported(tmp_path: Path, monkeypatch) -> None:
    def _raise(*args, **kwargs):
        raise subprocess.TimeoutExpired(cmd="probe.py", timeout=1)

    monkeypatch.setattr(subprocess, "run", _raise)

    result = run_probe(tmp_path, timeout_sec=1)

    assert result.ok is False
    assert result.failed_step == "timeout"
    assert "timeout" in result.error.lower()

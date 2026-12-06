"""R-1 (P-242): Stage 10 integration probe."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from researchclaw.pipeline.integration_probe import (
    MISSING_TRAIN_ENTRY,
    ProbeResult,
    _is_nonfinite_failure,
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


def test_train_wrong_signature_reports_contract(tmp_path: Path) -> None:
    models = '''
class Model:
    def forward(self, x):
        return x


def train_model(model, X_train, y_train, config):
    return Model(), {}
'''
    root = _write_project(tmp_path / "exp", models=models)

    result = run_probe(root)

    assert result.ok is False
    assert result.failed_step == "train"
    assert "signature" in result.error
    assert "model, X_train, y_train, config" in result.error
    assert "contract requires (config, dataset)" in result.error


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
    assert "must accept (config, model, dataset)" in result.error


def test_monitor_constructor_with_model_and_dataset(tmp_path: Path) -> None:
    monitors = '''
import numpy as np


def build_monitor_inputs(dataset, config=None):
    return {"X": dataset["X"], "y_next": dataset["y_next"]}


class FullMonitor:
    def __init__(self, config, model, dataset):
        self.config = config
        self.model = model
        self.dataset = dataset

    def fit_calibration(self):
        self.cal = float(np.mean(self.dataset["X"]))

    def score(self):
        return self.dataset["X"][:, 0]
'''
    root = _write_project(tmp_path / "exp", monitors=monitors)

    result = run_probe(root)

    assert result.ok, result.error
    assert result.failed_step is None


def test_monitor_constructor_model_before_config(tmp_path: Path) -> None:
    monitors = '''
class ModelFirstMonitor:
    def __init__(self, model, config):
        self.model = model
        self.config = config

    def fit_calibration(self, dataset):
        assert hasattr(self.model, "forward"), type(self.model).__name__
        assert not isinstance(self.config, dict)
        self.cal = dataset["X"]

    def score(self, dataset):
        return dataset["X"][:, 0]
'''
    root = _write_project(tmp_path / "exp", monitors=monitors)

    result = run_probe(root)

    assert result.ok, result.error


def test_monitor_constructor_internal_error_keeps_own_text(
    tmp_path: Path,
) -> None:
    monitors = '''
class ExplodingMonitor:
    def __init__(self, config, model, dataset):
        raise ValueError("boom")

    def fit_calibration(self, model, dataset):
        self.cal = dataset["X"]

    def score(self, model, dataset):
        return dataset["X"][:, 0]
'''
    root = _write_project(tmp_path / "exp", monitors=monitors)

    result = run_probe(root)

    assert result.ok is False
    assert result.failed_step == "monitor:ExplodingMonitor"
    assert "boom" in result.error
    assert "must accept" not in result.error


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
    # P-271 appends an entrypoint step after the per-monitor steps.
    assert any(
        step["step"] == "monitor:ScoresMonitor" for step in result.steps
    )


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


def test_monitor_inherits_fit_from_base(tmp_path: Path) -> None:
    monitors = '''
class BaseMonitor:
    def __init__(self, config):
        self.config = config

    def fit(self, model, dataset):
        self.cal = dataset["X"]

    def score(self, model, dataset):
        raise NotImplementedError


class InheritedFitMonitor(BaseMonitor):
    def score(self, model, dataset):
        return dataset["X"][:, 1]
'''
    root = _write_project(tmp_path / "exp", monitors=monitors)

    result = run_probe(root)

    assert result.ok, result.error
    assert any(
        step["step"] == "monitor:InheritedFitMonitor" for step in result.steps
    )


def test_expected_monitors_without_testable_class_fails(tmp_path: Path) -> None:
    monitors = '''
class DeclaredMonitor:
    def __init__(self, config):
        self.config = config

    def compute(self, model, dataset):
        return dataset["X"][:, 0]
'''
    root = _write_project(tmp_path / "exp", monitors=monitors)

    result = run_probe(root, expected_monitors=["DeclaredMonitor"])

    assert result.ok is False
    assert result.failed_step == "monitors"
    assert "DeclaredMonitor" in result.error
    assert result.files == ["monitors.py"]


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


def test_repair_issues_missing_config_input_dim_hint() -> None:
    result = ProbeResult(
        ok=False,
        failed_step="train",
        error=(
            "AttributeError: 'DataConfig' object has no attribute "
            "'input_dim'"
        ),
        steps=[{"step": "train", "ok": False}],
    )

    text = repair_issues(result, "models.py")

    assert "config.data.input_dim" in text
    assert "dataset['X'].shape[1]" in text
    assert "evaluated eagerly" in text
    assert "No module-level training entry" not in text


def test_repair_issues_recurrent_cell_dimension_hint() -> None:
    result = ProbeResult(
        ok=False,
        failed_step="train",
        error=(
            "RuntimeError: input has inconsistent input_size: "
            "got 16 expected 4"
        ),
        steps=[{"step": "train", "ok": False}],
    )

    text = repair_issues(result, "models.py")

    assert "GRUCell" in text
    assert "hidden_dim" in text
    assert "No module-level training entry" not in text


def test_repair_issues_data_entry_runtime_error_keeps_its_own_text() -> None:
    """P-260 v1.1 review: an entry that raised must not get whitelist text."""
    result = ProbeResult(
        ok=False,
        failed_step="data_entry",
        error=(
            "get_dataset: AttributeError: 'DataConfig' object has no "
            "attribute 'window_stride'"
        ),
        steps=[{"step": "data_entry", "ok": False}],
    )

    text = repair_issues(result, "data.py")

    assert "No module-level data entry matched" not in text
    assert "window_stride" in text
    assert "declared in config.py" in text


def test_repair_issues_data_entry_config_input_dim_hint() -> None:
    """The eager-default config speculation also fires on the data path."""
    result = ProbeResult(
        ok=False,
        failed_step="data_entry",
        error=(
            "get_dataset: AttributeError: 'DataConfig' object has no "
            "attribute 'input_dim'"
        ),
        steps=[{"step": "data_entry", "ok": False}],
    )

    text = repair_issues(result, "data.py")

    assert "config.data.input_dim" in text
    assert "dataset['X'].shape[1]" in text
    assert "evaluated eagerly" in text
    assert "No module-level data entry matched" not in text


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


def test_repair_issues_dataset_shape_mapping_hint() -> None:
    """P-297: a dataclass dataset must be converted to a plain dict."""
    result = ProbeResult(
        ok=False,
        failed_step="dataset_shape",
        error=(
            "AssertionError: dataset must be a mapping, got "
            "YahooFinanceRegimeDataset"
        ),
        steps=[{"step": "dataset_shape", "ok": False}],
    )

    text = repair_issues(result, "data.py")

    assert "plain dict" in text
    assert "'y_next'" in text
    assert "Dataclass" in text
    assert 'return {"X": ds.X' in text


def test_repair_issues_dataset_shape_other_errors_keep_plain_text() -> None:
    result = ProbeResult(
        ok=False,
        failed_step="dataset_shape",
        error="X must be 2-D, got shape ()",
        steps=[{"step": "dataset_shape", "ok": False}],
    )

    text = repair_issues(result, "data.py")

    assert "plain dict" not in text


def test_repair_issues_monitor_constant_score_hint() -> None:
    """P-298: name the enumerate-index slice bug behind std=0."""
    result = ProbeResult(
        ok=False,
        failed_step="monitor:HiddenStateTauKLMonitor",
        error=(
            "AssertionError: HiddenStateTauKLMonitor.score() is constant "
            "(std=0)"
        ),
        steps=[{"step": "monitor:HiddenStateTauKLMonitor", "ok": False}],
    )

    text = repair_issues(result, "methods_base.py")

    assert "absolute time index" in text
    assert "delta_test[t - w + 1 : t + 1]" in text
    assert "calibration region" in text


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


HISTORY_MONITORS_PY = '''
class HistoryMonitor:
    def __init__(self, config):
        self.config = config

    def fit_calibration(self, model, dataset, history):
        assert history is not None

    def score(self, model, dataset, history):
        assert history is not None
        return dataset["X"][:, 0]
'''


def test_monitor_receives_history_when_signature_accepts_it(tmp_path: Path) -> None:
    root = _write_project(tmp_path / "exp", monitors=HISTORY_MONITORS_PY)

    result = run_probe(root)

    assert result.ok, result.error


def test_import_failure_reports_import_modules(tmp_path: Path) -> None:
    root = _write_project(tmp_path / "exp")
    (root / "broken.py").write_text("def (\n", encoding="utf-8")

    result = run_probe(root)

    assert result.failed_step == "import_modules"
    assert "broken.py" in result.files


def test_monitor_internal_constructor_error_keeps_its_own_text(
    tmp_path: Path,
) -> None:
    monitors = '''
class BrokenMonitor:
    def __init__(self, config):
        raise AttributeError("missing hidden_dim")

    def fit_calibration(self, model, dataset):
        self.cal = dataset["X"]

    def score(self, model, dataset):
        return dataset["X"][:, 0]
'''
    root = _write_project(tmp_path / "exp", monitors=monitors)

    result = run_probe(root)

    assert result.failed_step == "monitor:BrokenMonitor"
    assert "AttributeError" in result.error
    assert "must accept (config)" not in result.error


def test_slotted_config_does_not_crash_probe(tmp_path: Path) -> None:
    config = '''
class Config:
    __slots__ = ("seed", "hidden_dim")

    def __init__(self):
        self.seed = 0
        self.hidden_dim = 16
'''
    root = _write_project(tmp_path / "exp", config=config, monitors=None)

    result = run_probe(root)

    assert result.ok, result.error


def test_nonfinite_failure_predicate_discriminates() -> None:
    assert _is_nonfinite_failure(ProbeResult(
        ok=False,
        failed_step="monitor:M",
        error="AssertionError: M.score() returned non-finite values",
    ))
    assert _is_nonfinite_failure(ProbeResult(
        ok=False,
        failed_step="dataset_shape",
        error="AssertionError: X contains non-finite values",
    ))
    assert not _is_nonfinite_failure(ProbeResult(
        ok=False,
        failed_step="train",
        error="AssertionError: no white-listed training entry found",
    ))
    assert not _is_nonfinite_failure(ProbeResult(
        ok=False,
        failed_step="timeout",
        error="timeout after 180s: nan",
    ))


def test_run_probe_retries_once_on_nonfinite(
    tmp_path: Path, monkeypatch,
) -> None:
    from researchclaw.pipeline import integration_probe as probe

    calls: list[tuple[int, int]] = []
    first = ProbeResult(
        ok=False,
        failed_step="monitor:M",
        error="AssertionError: score() returned non-finite values",
    )
    second = ProbeResult(ok=True, steps=[{"step": "import_modules", "ok": True}])

    def _fake(exp_dir, *, timeout_sec=180, min_samples=64):
        calls.append((timeout_sec, min_samples))
        return first if len(calls) == 1 else second

    monkeypatch.setattr(probe, "_run_probe_once", _fake)

    result = probe.run_probe(tmp_path, timeout_sec=9, min_samples=7)

    assert result.ok
    assert calls == [(9, 7), (9, 7)]
    assert result.raw["retry_of"]["failed_step"] == "monitor:M"


def test_run_probe_does_not_retry_structural_failure(
    tmp_path: Path, monkeypatch,
) -> None:
    from researchclaw.pipeline import integration_probe as probe

    calls: list[int] = []

    def _fake(exp_dir, *, timeout_sec=180, min_samples=64):
        calls.append(1)
        return ProbeResult(ok=False, failed_step="dataset_none",
                           error="dataset is None")

    monkeypatch.setattr(probe, "_run_probe_once", _fake)

    result = probe.run_probe(tmp_path)

    assert result.ok is False
    assert len(calls) == 1


def test_timeout_is_reported(tmp_path: Path, monkeypatch) -> None:
    def _raise(*args, **kwargs):
        raise subprocess.TimeoutExpired(cmd="probe.py", timeout=1)

    monkeypatch.setattr(subprocess, "run", _raise)

    result = run_probe(tmp_path, timeout_sec=1)

    assert result.ok is False
    assert result.failed_step == "timeout"
    assert "timeout" in result.error.lower()


class TestEntrypointProbe:
    """P-271: run main.py once and reject silent harness fallbacks."""

    def test_clean_entrypoint_passes(self, tmp_path: Path) -> None:
        root = _write_project(tmp_path / "exp")
        result = run_probe(root)
        assert result.ok, result.error
        assert result.steps[-1]["step"] == "entrypoint"
        assert result.steps[-1]["ok"] is True

    def test_fallback_warning_fails(self, tmp_path: Path) -> None:
        root = _write_project(tmp_path / "exp")
        (root / "main.py").write_text(
            "import sys\n"
            "print('WARN: train_model: takes 2 positional arguments but 3 "
            "were given', file=sys.stderr)\n"
            "print('WARN: score: invalid index', file=sys.stderr)\n",
            encoding="utf-8",
        )
        result = run_probe(root)
        assert result.ok is False
        assert result.failed_step == "entrypoint"
        assert "fallback warnings" in result.error

    def test_nonzero_exit_fails(self, tmp_path: Path) -> None:
        root = _write_project(tmp_path / "exp")
        (root / "main.py").write_text(
            "raise SystemExit(3)\n", encoding="utf-8",
        )
        result = run_probe(root)
        assert result.ok is False
        assert result.failed_step == "entrypoint"
        assert "exited 3" in result.error

    def test_missing_main_is_skipped(self, tmp_path: Path) -> None:
        root = _write_project(tmp_path / "exp")
        (root / "main.py").unlink()
        result = run_probe(root)
        assert result.ok, result.error
        assert result.steps[-1]["step"] == "entrypoint"
        assert result.steps[-1]["ok"] is True


# P-291 / D-291-1: the module that raised must be the repair target.
RAISING_MODELS_PY = '''
import numpy as np


class Model:
    def __init__(self, hidden_dim=16):
        self.log_tau = (
            np.log(np.expm1(2.0)).astype(np.float32).reshape(hidden_dim)
        )

    def forward(self, x):
        return x
'''

TRAINING_PY = '''
from models import Model


def train_model(config, dataset):
    return Model(), {}
'''


def test_traceback_module_becomes_probe_target(tmp_path: Path) -> None:
    root = _write_project(tmp_path / "exp", models=RAISING_MODELS_PY)
    (root / "training.py").write_text(TRAINING_PY, encoding="utf-8")

    result = run_probe(root)

    assert result.ok is False
    assert result.failed_step == "train"
    assert "cannot reshape array of size 1" in result.error
    assert result.files[0] == "models.py"
    assert "training.py" in result.files


def test_repair_issues_scalar_reshape_hint() -> None:
    result = ProbeResult(
        ok=False,
        failed_step="train",
        error=(
            "ValueError: cannot reshape array of size 1 into shape (16,) "
            "(train entry signature (config, dataset: dict); contract "
            "requires (config, dataset))"
        ),
    )

    text = repair_issues(result, "models.py")

    assert "Scalar broadcast error" in text
    assert "np.full" in text
    assert "never call `.reshape(dim)` on a scalar" in text

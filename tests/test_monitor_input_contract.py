"""P-261: monitor input builder contract and non-empty score enforcement."""

from __future__ import annotations

from pathlib import Path

from researchclaw.pipeline.integration_probe import (
    repair_issues,
    run_probe,
)

CONFIG_PY = """
class Config:
    def __init__(self):
        self.seed = 0
"""

DATA_PY = """
import numpy as np


def get_dataset(config):
    t = 80
    x = np.arange(t * 3, dtype=float).reshape(t, 3)
    y = x[:, 0].copy()
    return {"X": x, "y_next": y}
"""

MODELS_PY = """
class Model:
    def forward(self, x):
        return x


def train_model(config, dataset):
    return Model(), {"epochs": 1}
"""


def _monitor(score_body: str, builder: str) -> str:
    return f"""
import numpy as np


class VolMonitor:
    def __init__(self, config):
        self.mean = 0.0
        self.std = 1.0

    def fit_calibration(self, model, dataset):
        controls = np.asarray(dataset.get("controls", []), dtype=float).reshape(-1)
        if controls.size:
            self.mean = float(np.mean(controls))
            self.std = float(np.std(controls)) + 1e-6
        return self

    def score(self, model, dataset):
        controls = np.asarray(dataset.get("controls", []), dtype=float).reshape(-1)
{score_body}


{builder}
"""


BUILDER_DATASET = """
def build_monitor_inputs(dataset, config=None):
    x = np.asarray(dataset.get("X"), dtype=float)
    controls = dataset.get("controls")
    if controls is None or len(controls) == 0:
        controls = np.mean(x, axis=1)
    return {"controls": controls}
"""

BUILDER_LEGACY = """
def build_monitor_inputs(config, dataset):
    x = np.asarray(dataset.get("X"), dtype=float)
    return {"controls": np.mean(x, axis=1)}
"""

SCORE_OK = """
        if controls.size == 0:
            return np.asarray([], dtype=float)
        return (controls - self.mean) / self.std
"""

SCORE_EMPTY = """
        return np.asarray([], dtype=float)
"""


def _project(tmp_path: Path, methods: str) -> Path:
    project = tmp_path / "experiment"
    project.mkdir()
    (project / "config.py").write_text(CONFIG_PY, encoding="utf-8")
    (project / "data.py").write_text(DATA_PY, encoding="utf-8")
    (project / "models.py").write_text(MODELS_PY, encoding="utf-8")
    (project / "methods.py").write_text(methods, encoding="utf-8")
    return project


def test_documented_builder_order_is_used(tmp_path: Path) -> None:
    project = _project(
        tmp_path, _monitor(SCORE_OK, BUILDER_DATASET),
    )

    result = run_probe(project, timeout_sec=120, min_samples=64, layers="v1")

    assert result.ok, result.error
    assert any(
        step.get("step", "").startswith("monitor_inputs:")
        for step in result.steps
    )


def test_legacy_builder_order_is_still_supported(tmp_path: Path) -> None:
    project = _project(
        tmp_path, _monitor(SCORE_OK, BUILDER_LEGACY),
    )

    result = run_probe(project, timeout_sec=120, min_samples=64, layers="v1")

    assert result.ok, result.error


def test_empty_score_is_a_hard_failure_with_actionable_hint(tmp_path: Path) -> None:
    project = _project(
        tmp_path, _monitor(SCORE_EMPTY, BUILDER_DATASET),
    )

    result = run_probe(project, timeout_sec=120, min_samples=64, layers="v1")

    assert not result.ok
    assert result.failed_step == "monitor:VolMonitor"
    assert "empty array" in result.error

    text = repair_issues(result, "methods.py")
    assert "non-empty" in text
    assert "controls" in text
    assert "build_monitor_inputs(dataset, config=None)" in text
    assert "No module-level" not in text


def test_monitor_prompt_requires_all_keys_and_non_empty_score() -> None:
    from researchclaw.prompts import PromptManager

    prompt = PromptManager().sub_prompt(
        "generate_single_file",
        file_name="methods.py",
        file_spec="{}",
        blueprint="{}",
        dependency_summaries="",
        dependency_code="",
        topic="topic",
        exp_plan="plan",
        pkg_hint="",
    )

    assert "build_monitor_inputs(dataset, config=None)" in prompt.user
    assert "non-empty" in prompt.user
    assert "constant zero series is rejected" in prompt.user

"""P-391: Stage 10 monitor contract upstream constraint, probe discovery
preflight and repair-progress recognition (S-1..S-4).

Covers:
* S-1 ``ensure_monitor_entry_contract`` (blueprint injection, canonical
  write/reload, prompt requirements);
* S-2 probe discovery (inherited score, full declared coverage, per-class
  missing reasons, ``probe_report.expected``) and alignment parity
  (``fit`` accepted, ``evaluate_monitor``-only rejected);
* S-3 ``monitor_contract_issue_text`` / ``repair_issues`` monitors branch and
  alignment regen guidance;
* S-4 ``monitor_contract_progress`` and ``validate_probe_candidate`` acceptance
  for coarse ``monitors`` -> granular ``monitor:<Class>`` progression.
"""
from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

from researchclaw.config import CodeAgentConfig
from researchclaw.pipeline import integration_probe as ip
from researchclaw.pipeline import stage10_alignment as align
from researchclaw.pipeline import stage10_probe_transaction as txn
from researchclaw.pipeline.code_agent import CodeAgent
from researchclaw.pipeline.codegen_evidence import ensure_monitor_entry_contract
from researchclaw.pipeline.stage_impls import _code_generation as cg
from researchclaw.prompts import PromptManager

T = 128

CONFIG_PY = """class Config:
    seed = 0
    hidden_dim = 16
"""

DATA_PY = """
import numpy as np


def get_dataset(config):
    rng = np.random.default_rng(0)
    return {
        "X": rng.normal(size=(128, 4)),
        "y_next": rng.normal(size=128),
        "cal_mask": np.ones(128, dtype=bool),
        "test_mask": np.ones(128, dtype=bool),
    }
"""

MODELS_PY = """
class Model:
    def forward(self, x):
        return x


def train_model(config, dataset):
    return Model(), {"loss": 0.0}
"""


def _write_project(root: Path, *, monitors: str | None = None) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    (root / "config.py").write_text(CONFIG_PY, encoding="utf-8")
    (root / "data.py").write_text(DATA_PY, encoding="utf-8")
    (root / "models.py").write_text(MODELS_PY, encoding="utf-8")
    if monitors is not None:
        (root / "monitors.py").write_text(monitors, encoding="utf-8")
    (root / "main.py").write_text(
        "if __name__ == '__main__':\n    pass\n", encoding="utf-8"
    )
    return root


# ------------------------------------------------------------------ S-1
def _monitor_blueprint() -> dict:
    return {
        "files": [
            {"name": "config.py", "generation_order": 1},
            {
                "name": "monitors.py",
                "generation_order": 2,
                "dependencies": ["config.py"],
                "purpose": "Drift monitors; update returns float",
                "classes": [
                    {
                        "name": "DriftMonitor",
                        "methods": [
                            {"name": "__init__", "pseudocode": "store config"},
                            {
                                "name": "update",
                                "pseudocode": "update stats; return float",
                            },
                            {"name": "detect", "pseudocode": "threshold test"},
                        ],
                    },
                    {
                        "name": "EwmaMonitor",
                        "methods": [
                            {"name": "update", "pseudocode": "ewma update"},
                        ],
                    },
                ],
            },
        ],
    }


def test_ensure_monitor_entry_contract_injects_methods_and_builder() -> None:
    blueprint = _monitor_blueprint()

    assert ensure_monitor_entry_contract(blueprint) is True

    monitors = blueprint["files"][1]
    for cls in monitors["classes"]:
        names = [m["name"] for m in cls["methods"]]
        assert "score" in names
        assert "fit_calibration" in names
        # Existing monitor methods are preserved in place.
        assert names[0] == "__init__" if cls["name"] == "DriftMonitor" else True
        assert "update" in names
    drift = monitors["classes"][0]["methods"]
    assert [m["name"] for m in drift[:3]] == ["__init__", "update", "detect"]
    functions = monitors.get("functions") or []
    builder = [f for f in functions if f.get("name") == "build_monitor_inputs"]
    assert len(builder) == 1
    assert "config=None" in str(builder[0].get("signature"))


def test_ensure_monitor_entry_contract_respects_existing_hooks_and_builder() -> None:
    blueprint = {
        "files": [
            {
                "name": "monitors.py",
                "generation_order": 1,
                "classes": [
                    {
                        "name": "DriftMonitor",
                        "methods": [
                            {"name": "score", "pseudocode": "compute scores"},
                            {"name": "fit", "pseudocode": "calibrate"},
                            {"name": "update", "pseudocode": "update"},
                        ],
                    }
                ],
                "functions": [
                    {
                        "name": "build_monitor_inputs",
                        "signature": "(dataset, config=None) -> dict",
                        "pseudocode": "return kwargs",
                    }
                ],
            }
        ]
    }

    assert ensure_monitor_entry_contract(blueprint) is False
    methods = blueprint["files"][0]["classes"][0]["methods"]
    assert [m["name"] for m in methods] == ["score", "fit", "update"]
    assert len(blueprint["files"][0]["functions"]) == 1


def test_ensure_monitor_entry_contract_is_idempotent_and_handles_edges() -> None:
    blueprint = _monitor_blueprint()
    assert ensure_monitor_entry_contract(blueprint) is True
    snapshot = json.dumps(blueprint, sort_keys=True)
    assert ensure_monitor_entry_contract(blueprint) is False
    assert json.dumps(blueprint, sort_keys=True) == snapshot

    no_monitor = {"files": [{"name": "config.py", "generation_order": 1}]}
    assert ensure_monitor_entry_contract(no_monitor) is False
    assert "classes" not in no_monitor["files"][0]

    base_only = {
        "files": [
            {
                "name": "monitors.py",
                "classes": [
                    {"name": "BaseDriftMonitor", "methods": [{"name": "update"}]}
                ],
            }
        ]
    }
    assert ensure_monitor_entry_contract(base_only) is False
    assert len(base_only["files"][0]["classes"][0]["methods"]) == 1

    assert ensure_monitor_entry_contract({"files": "bad"}) is False  # type: ignore[arg-type]
    assert ensure_monitor_entry_contract({"files": [None, 3]}) is False  # type: ignore[list-item]


BLUEPRINT_YAML = """```yaml
files:
  - name: config.py
    generation_order: 1
  - name: monitors.py
    generation_order: 2
    dependencies: [config.py]
    purpose: Drift monitors
    classes:
      - name: DriftMonitor
        methods:
          - name: __init__
            pseudocode: store config
          - name: update
            pseudocode: update statistics and return float
```
"""


class _PM:
    def sub_prompt(self, name, **kwargs):  # noqa: ANN001
        return SimpleNamespace(system="sys", user="plan", version="test")


class _LLM:
    def __init__(self, content: str):
        self._content = content

    def chat(self, messages, **kwargs):  # noqa: ANN001, ANN003
        return SimpleNamespace(
            content=self._content,
            truncated=False,
            finish_reason="stop",
            model="fake",
        )


def test_canonical_blueprint_carries_monitor_contract(tmp_path: Path) -> None:
    from researchclaw.pipeline.codegen_evidence import load_blueprint

    agent = CodeAgent(
        llm=_LLM(BLUEPRINT_YAML),
        prompts=_PM(),
        config=CodeAgentConfig(review_max_rounds=0),
        stage_dir=tmp_path,
    )

    _, blueprint = agent._phase1_blueprint("topic", "plan", "auroc")

    assert blueprint is not None
    reloaded = load_blueprint(tmp_path)
    assert reloaded is not None
    classes = reloaded["files"][1]["classes"]
    names = [m["name"] for m in classes[0]["methods"]]
    assert "score" in names and "fit_calibration" in names
    functions = reloaded["files"][1].get("functions") or []
    assert any(f.get("name") == "build_monitor_inputs" for f in functions)


def test_prompts_require_monitor_contract() -> None:
    pm = PromptManager()
    planning = pm.sub_prompt(
        "architecture_planning",
        topic="drift monitor detection",
        exp_plan="plan",
        metric="auroc",
    )
    generation = pm.sub_prompt(
        "generate_single_file",
        file_name="monitors.py",
        file_spec="{}",
        blueprint="{}",
        dependency_summaries="",
        dependency_code="",
        topic="topic",
        exp_plan="plan",
        pkg_hint="",
    )
    assert "MONITOR ENTRY CONTRACT" in planning.user
    assert "build_monitor_inputs" in planning.user
    assert "fit_calibration" in planning.user
    assert "MONITOR CONTRACT" in generation.user
    assert "fit_calibration" in generation.user
    assert "build_monitor_inputs(dataset, config=None)" in generation.user


# ------------------------------------------------------------------ S-2
def test_probe_accepts_inherited_score_monitor(tmp_path: Path) -> None:
    monitors = """
class BaseDriftMonitor:
    def __init__(self, config):
        self.config = config

    def fit_calibration(self, model, dataset):
        self.cal = dataset["X"]

    def score(self, model, dataset):
        return dataset["X"][:, 2]

    def update(self, x):
        return 0.0


class ChildDriftMonitor(BaseDriftMonitor):
    def update(self, x):
        return float(x[0]) if x else 0.0
"""
    root = _write_project(tmp_path / "exp", monitors=monitors)

    result = ip.run_probe(root, expected_monitors=["ChildDriftMonitor"])

    assert result.ok, result.error
    steps = [s["step"] for s in result.steps]
    assert "monitor:ChildDriftMonitor" in steps


def test_probe_requires_every_declared_monitor_with_reasons(tmp_path: Path) -> None:
    monitors = """
class DriftMonitor:
    def __init__(self, config):
        self.config = config

    def fit_calibration(self, model, dataset):
        self.mean = 0.0

    def score(self, model, dataset):
        return dataset["X"][:, 0]


class EwmaMonitor:
    def __init__(self, config):
        self.config = config

    def update(self, x):
        return 0.0


class CusumMonitor:
    def __init__(self, config):
        self.config = config

    def detect(self, x):
        return False
"""
    root = _write_project(tmp_path / "exp", monitors=monitors)

    result = ip.run_probe(
        root,
        expected_monitors=["DriftMonitor", "EwmaMonitor", "CusumMonitor"],
    )

    assert result.ok is False
    assert result.failed_step == "monitors"
    assert "monitor contract unmet" in result.error
    assert "EwmaMonitor" in result.error and "CusumMonitor" in result.error
    assert "missing_score" in result.error
    assert result.files == ["monitors.py"]
    step = next(s for s in result.steps if s["step"] == "monitors")
    missing = {m["name"]: m["reason"] for m in step["missing"]}
    assert missing["EwmaMonitor"] == "missing_score"
    assert missing["CusumMonitor"] == "missing_score"


def test_probe_reports_missing_declared_class_and_stub(tmp_path: Path) -> None:
    monitors = """
class StubMonitor:
    def __init__(self, config):
        self.config = config

    def fit_calibration(self, model, dataset):
        self.cal = dataset["X"]

    def score(self, model, dataset):
        pass
"""
    root = _write_project(tmp_path / "exp", monitors=monitors)

    result = ip.run_probe(
        root, expected_monitors=["StubMonitor", "GhostMonitor"],
    )

    assert result.failed_step == "monitors"
    step = next(s for s in result.steps if s["step"] == "monitors")
    missing = {m["name"]: m["reason"] for m in step["missing"]}
    assert missing["StubMonitor"] == "stub"
    assert missing["GhostMonitor"] == "missing_class"


def test_monitor_contract_status_static_reasons() -> None:
    files = {
        "monitors.py": """
class GoodMonitor:
    def fit(self, model, dataset):
        self.cal = dataset["X"]

    def score(self, model, dataset):
        return dataset["X"][:, 0]


class BadMonitor:
    def update(self, x):
        return 0.0


class StubMonitor:
    def fit_calibration(self, model, dataset):
        pass

    def score(self, model, dataset):
        return dataset["X"][:, 0]


class BaseMonitor:
    def update(self, x):
        return 0.0
"""
    }
    statuses = {
        row["name"]: row["reason"]
        for row in ip.monitor_contract_status(
            files, ["GoodMonitor", "BadMonitor", "StubMonitor", "GhostMonitor"],
        )
    }
    assert statuses == {
        "GoodMonitor": "ok",
        "BadMonitor": "missing_score",
        "StubMonitor": "stub",
        "GhostMonitor": "missing_class",
    }
    auto = {row["name"]: row["reason"] for row in ip.monitor_contract_status(files)}
    assert "GoodMonitor" in auto and "BaseMonitor" not in auto


_HEALTHY_FILES = {
    "main.py": '''
# batch normalization and generalization experiment
from pipeline import get_dataset, train_model
from monitor import Monitor

def run_one(condition):
    ds = get_dataset(config)
    model = train_model(config, ds)
    m = Monitor()
    m.fit_calibration(model, ds, None)
    print("condition=%s score: %s" % (condition, m.score(model, ds)))

def main():
    run_one(condition="baseline")
    run_one(condition="proposed")

if __name__ == "__main__":
    main()
''',
    "pipeline.py": '''
def get_dataset(config):
    return {"X": [[1.0], [2.0]], "y_next": [0.1, 0.2]}

def train_model(config, dataset):
    return {"model": "ok"}
''',
    "monitor.py": '''
class Monitor:
    def fit(self, model, ds, history=None):
        self.center = 0.0

    def score(self, model, ds, history=None):
        return [0.1, 0.9, 0.2]
''',
}

_HEALTHY_BLUEPRINT = {
    "files": [
        {"name": "main.py", "generation_order": 1, "symbols": ["main"]},
        {
            "name": "pipeline.py", "generation_order": 2,
            "symbols": ["get_dataset", "train_model"],
        },
        {"name": "monitor.py", "generation_order": 3, "symbols": ["Monitor"]},
    ]
}

_HEALTHY_PLAN = """
conditions:
  - name: baseline
  - name: proposed
"""

_TOPIC = "Does batch normalization improve generalization in cnns?"


def _alignment_codes(files: dict[str, str], blueprint: dict) -> list[str]:
    return [
        item["code"]
        for item in align.hard_checks(
            _TOPIC, files, blueprint, _HEALTHY_PLAN,
        )
    ]


def test_alignment_accepts_fit_and_score_contract() -> None:
    codes = _alignment_codes(dict(_HEALTHY_FILES), _HEALTHY_BLUEPRINT)
    assert "core_monitor_missing" not in codes


def test_alignment_rejects_update_only_monitor() -> None:
    files = dict(_HEALTHY_FILES)
    files["monitor.py"] = """
class Monitor:
    def update(self, x):
        return 0.0

    def detect(self, x):
        return False
"""
    assert "core_monitor_missing" in _alignment_codes(files, _HEALTHY_BLUEPRINT)


def test_alignment_evaluate_monitor_cannot_mask_declared_class() -> None:
    files = dict(_HEALTHY_FILES)
    files["monitor.py"] = """
def evaluate_monitor(monitor, dataset, config=None):
    return [0.1, 0.2]
"""
    blueprint = {
        "files": [
            {"name": "main.py", "generation_order": 1, "symbols": ["main"]},
            {
                "name": "pipeline.py", "generation_order": 2,
                "symbols": ["get_dataset", "train_model"],
            },
            {
                "name": "monitor.py",
                "generation_order": 3,
                "classes": [{"name": "DriftMonitor", "methods": [{"name": "update"}]}],
            },
        ]
    }
    codes = _alignment_codes(files, blueprint)
    assert "core_monitor_missing" in codes


def test_alignment_legacy_evaluate_monitor_without_declared_class() -> None:
    files = dict(_HEALTHY_FILES)
    files["monitor.py"] = """
def evaluate_monitor(monitor, dataset, config=None):
    return [0.1, 0.2]
"""
    blueprint = {
        "files": [
            {"name": "main.py", "generation_order": 1, "symbols": ["main"]},
            {
                "name": "pipeline.py", "generation_order": 2,
                "symbols": ["get_dataset", "train_model"],
            },
            {
                "name": "monitor.py", "generation_order": 3,
                "symbols": ["evaluate_monitor"],
            },
        ]
    }
    assert "core_monitor_missing" not in _alignment_codes(files, blueprint)


def test_probe_report_expected_contract_for_monitors() -> None:
    expected = ip._expected_contract("monitors")
    assert expected
    assert "score" in expected and "fit_calibration" in expected
    diag = ip.build_probe_diagnostics(
        ip.ProbeResult(
            ok=False,
            failed_step="monitors",
            error="monitor contract unmet: blueprint declares DriftMonitor",
            files=["monitors.py"],
            layer="hard_fail",
            code="monitors",
        )
    )
    assert diag["expected"] == expected


# ------------------------------------------------------------------ S-3
def test_repair_issues_monitors_contract_checklist() -> None:
    result = ip.ProbeResult(
        ok=False,
        failed_step="monitors",
        error=(
            "monitor contract unmet: blueprint declares DriftMonitor, "
            "EwmaMonitor but missing: EwmaMonitor(missing_score)"
        ),
        files=["monitors.py"],
        layer="hard_fail",
        code="monitors",
        steps=[
            {
                "step": "monitors",
                "ok": False,
                "missing": [
                    {
                        "name": "EwmaMonitor",
                        "reason": "missing_score",
                        "file": "monitors.py",
                    }
                ],
            }
        ],
    )
    text = ip.repair_issues(result, "monitors.py")
    for needle in (
        "fit_calibration",
        "score",
        "build_monitor_inputs(dataset, config=None)",
        "EwmaMonitor",
        "missing_score",
        "update",
        "detect",
        "(config, model, dataset)",
        "non-empty",
        "constant",
    ):
        assert needle in text, needle


def test_monitor_contract_issue_text_standalone() -> None:
    text = ip.monitor_contract_issue_text(
        ["DriftMonitor"],
        [{"name": "DriftMonitor", "reason": "missing_fit", "file": "m.py"}],
    )
    assert "DriftMonitor" in text and "missing_fit" in text
    generic = ip.monitor_contract_issue_text()
    assert "build_monitor_inputs" in generic


def test_alignment_contract_guidance_only_for_monitor_hard_failure() -> None:
    with_monitor = SimpleNamespace(
        hard_failures=[{"code": "core_monitor_missing", "detail": "x"}],
    )
    without = SimpleNamespace(
        hard_failures=[{"code": "topic_terms_missing", "detail": "x"}],
    )
    assert "build_monitor_inputs" in cg._alignment_contract_guidance(with_monitor)
    assert cg._alignment_contract_guidance(without) == ""
    source = __import__("inspect").getsource(cg._execute_code_generation_impl)
    assert "_alignment_contract_guidance" in source


# ------------------------------------------------------------------ S-4
def _steps(**status):
    return [{"step": name, "ok": ok} for name, ok in status.items()]


def _monitors_contract_probe():
    return SimpleNamespace(
        ok=False,
        failed_step="monitors",
        layer="hard_fail",
        files=["monitors.py"],
        steps=_steps(
            import_modules=True,
            dataset_shape=True,
            **{
                "data:get_dataset": True,
                "train:train_model": True,
                "monitors": False,
            },
        ),
    )


def _candidate_monitor_detail_probe(*, entrypoint_ok: bool | None = None):
    steps = _steps(
        import_modules=True,
        dataset_shape=True,
        **{
            "data:get_dataset": True,
            "train:train_model": True,
            "monitor:DriftMonitor": False,
        },
    )
    if entrypoint_ok is not None:
        steps.append({"step": "entrypoint", "ok": entrypoint_ok})
    return SimpleNamespace(
        ok=False,
        failed_step="monitor:DriftMonitor",
        layer="hard_fail",
        files=["monitors.py"],
        steps=steps,
    )


def test_monitor_contract_progress_recognizes_coarse_to_fine() -> None:
    prev = _monitors_contract_probe()
    cand = _candidate_monitor_detail_probe()
    assert txn.monitor_contract_progress(prev, cand) == [
        "monitors->monitor_discovery"
    ]


def test_monitor_contract_progress_rejects_unchanged_and_foreign_failures() -> None:
    prev = _monitors_contract_probe()
    unchanged = SimpleNamespace(
        ok=False,
        failed_step="monitors",
        layer="hard_fail",
        steps=_steps(
            import_modules=True,
            dataset_shape=True,
            monitors=False,
        ),
    )
    assert txn.monitor_contract_progress(prev, unchanged) == []
    foreign = _candidate_monitor_detail_probe(entrypoint_ok=False)
    assert txn.monitor_contract_progress(prev, foreign) == []
    other_prev = SimpleNamespace(
        ok=False, failed_step="training.py", layer="hard_fail",
        steps=_steps(import_modules=True, train=False),
    )
    assert txn.monitor_contract_progress(
        other_prev, _candidate_monitor_detail_probe(),
    ) == []


def _setup_exp(tmp_path: Path) -> Path:
    exp = tmp_path / "experiment"
    exp.mkdir()
    (exp / "monitors.py").write_text("VALUE = 1\n", encoding="utf-8")
    return exp


def test_validate_accepts_monitor_progress_and_records_field(
    tmp_path: Path,
) -> None:
    exp = _setup_exp(tmp_path)
    verdict = txn.validate_probe_candidate(
        {"monitors.py": "VALUE = 2\n"},
        exp_dir=exp,
        previous_probe=_monitors_contract_probe(),
        run_probe_fn=lambda project, **kw: _candidate_monitor_detail_probe(),
    )
    assert verdict.accepted is True
    assert verdict.reason == ""
    assert verdict.fixed == []
    assert verdict.regressions == []
    assert verdict.progressed == ["monitors->monitor_discovery"]
    payload = verdict.as_dict()
    assert payload["progressed"] == ["monitors->monitor_discovery"]
    assert "progressed" in payload["diff"]
    assert payload["verdict_accepted"] is True
    # candidate never touched the delivered directory
    assert (exp / "monitors.py").read_text(encoding="utf-8") == "VALUE = 1\n"


def test_validate_monitor_progress_respects_regression_priority(
    tmp_path: Path,
) -> None:
    exp = _setup_exp(tmp_path)
    prev = _monitors_contract_probe()
    prev.steps.append({"step": "monitor:OtherMonitor", "ok": True})
    cand = _candidate_monitor_detail_probe()
    cand.steps.append({"step": "monitor:OtherMonitor", "ok": False})
    verdict = txn.validate_probe_candidate(
        {"monitors.py": "VALUE = 2\n"},
        exp_dir=exp,
        previous_probe=prev,
        run_probe_fn=lambda project, **kw: cand,
    )
    assert verdict.accepted is False
    assert verdict.reason == "regression"
    assert verdict.regressions == ["monitor:OtherMonitor"]


def test_validate_monitor_progress_can_be_disabled(
    tmp_path: Path, monkeypatch,
) -> None:
    exp = _setup_exp(tmp_path)
    monkeypatch.setattr(txn, "MONITOR_PREFLIGHT_PROGRESS_ENABLED", False)
    verdict = txn.validate_probe_candidate(
        {"monitors.py": "VALUE = 2\n"},
        exp_dir=exp,
        previous_probe=_monitors_contract_probe(),
        run_probe_fn=lambda project, **kw: _candidate_monitor_detail_probe(),
    )
    assert verdict.accepted is False
    assert verdict.reason == "no_progress"
    assert verdict.progressed == []


def test_preflight_trace_row_records_progressed(tmp_path: Path) -> None:
    exp = _setup_exp(tmp_path)
    stage_dir = tmp_path / "stage-10"
    stage_dir.mkdir()
    verdict = cg._preflight_probe_candidate(
        {"monitors.py": "VALUE = 2\n"},
        stage_dir=stage_dir,
        exp_dir=exp,
        previous_probe=_monitors_contract_probe(),
        target="monitors.py",
        round_no=1,
        timeout_sec=30,
        min_samples=64,
        layers="v1",
        expected_monitors=["DriftMonitor"],
        run_probe_fn=lambda project, **kw: _candidate_monitor_detail_probe(),
    )
    assert verdict.accepted is True
    rows = [
        json.loads(line)
        for line in (stage_dir / "repair_trace.jsonl").read_text(
            encoding="utf-8",
        ).splitlines()
        if line.strip()
    ]
    preflight = [r for r in rows if r.get("phase") == "probe_candidate_preflight"]
    assert len(preflight) == 1
    row = preflight[0]
    assert row["accepted"] == ["monitors.py"]
    assert row["verdict_accepted"] is True
    assert row["progressed"] == ["monitors->monitor_discovery"]

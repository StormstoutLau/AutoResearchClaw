"""P-396 (S-1/S-2/S-3): config-contract guard, probe config discovery and
review exec-fix rollback/score convergence.

Covers:
* S-1 — ``_find_config`` discovers blueprint names such as ``ExperimentConfig``,
  keeps ``Config`` priority and surfaces the real config field error.
* S-2 — ``config_contract_delta_problems`` rejects late rewrites introducing
  unknown ``config.<attr>`` reads, with an independent rollback switch.
* S-3 — pre-review sandbox snapshot is restored when post-review exec-fix
  still fails; ``runs_ok``/``score`` reflect sandbox outcome; switch off
  restores legacy behaviour.
"""

from __future__ import annotations

import json
import types
from pathlib import Path
from types import SimpleNamespace

import pytest

from researchclaw.config import CodeAgentConfig
from researchclaw.pipeline import code_agent as ca
from researchclaw.pipeline import codegen_evidence as ce
from researchclaw.pipeline import integration_probe as ip
from researchclaw.pipeline.code_agent import CodeAgent
from researchclaw.pipeline.codegen_evidence import config_contract_delta_problems
from researchclaw.pipeline.stage_impls._code_generation import _new_contract_issues

CONFIG_PY = (
    "from dataclasses import dataclass\n"
    "\n"
    "@dataclass\n"
    "class ExperimentConfig:\n"
    "    seed: int = 0\n"
    "    T: int = 128\n"
    "    feature_dim: int = 4\n"
)

GOOD_DATA = (
    "def get_dataset(config):\n"
    "    return {'X': [[float(config.T)]], 'y_next': [0.0]}\n"
)

BAD_DATA = (
    "def get_dataset(config):\n"
    "    return {'X': [[float(config.n_points)]], 'y_next': [0.0]}\n"
)

VALID_MAIN = (
    "def run() -> None:\n"
    "    print('METRIC_DEF: accuracy | direction=higher')\n"
    "    print('accuracy: 0.5')\n"
    "\n"
    "\n"
    "if __name__ == '__main__':\n"
    "    run()\n"
)


def _probe_ns() -> dict:
    ns: dict = {"__name__": "probe_test_module"}
    exec(compile(ip.PROBE_SCRIPT, "<probe>", "exec"), ns)
    return ns


def _module(name: str, **attrs) -> types.ModuleType:
    mod = types.ModuleType(name)
    for key, value in attrs.items():
        setattr(mod, key, value)
    return mod


def _write_probe_project(
    root: Path,
    *,
    config: str,
    data: str,
    models: str | None = None,
    monitors: str | None = None,
) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    (root / "config.py").write_text(config, encoding="utf-8")
    (root / "data.py").write_text(data, encoding="utf-8")
    (root / "models.py").write_text(
        models
        or (
            "class Model:\n"
            "    def forward(self, x):\n"
            "        return x\n"
            "\n"
            "def train_model(config, dataset):\n"
            "    return Model(), {'loss': 0.0}\n"
        ),
        encoding="utf-8",
    )
    if monitors is not None:
        (root / "monitors.py").write_text(monitors, encoding="utf-8")
    (root / "main.py").write_text(
        "if __name__ == '__main__':\n    pass\n", encoding="utf-8"
    )
    return root


# ---------------------------------------------------------------------------
# S-1 probe config discovery
# ---------------------------------------------------------------------------


class TestS1ProbeConfigDiscovery:
    def test_module_switch_default_is_enabled(self) -> None:
        assert ip.PROBE_CONFIG_DISCOVERY_ENABLED is True

    def test_find_config_discovers_experiment_config(self) -> None:
        ns = _probe_ns()

        class ExperimentConfig:
            seed = 7
            T = 64

        result = ns["_find_config"]({
            "config": _module("config", ExperimentConfig=ExperimentConfig),
        })

        assert isinstance(result, ExperimentConfig)
        assert result.seed == 7 and result.T == 64

    def test_find_config_preserves_config_priority(self) -> None:
        ns = _probe_ns()

        class ExperimentConfig:
            seed = 1

        class Config:
            seed = 2

        result = ns["_find_config"]({
            "config": _module("config", ExperimentConfig=ExperimentConfig),
            "data": _module("data", Config=Config),
        })

        assert isinstance(result, Config)
        assert result.seed == 2

    def test_find_config_skips_uninstantiable_and_orders_deterministically(
        self,
    ) -> None:
        ns = _probe_ns()

        class BadConfig:
            def __init__(self, required):  # noqa: ANN001
                self.required = required

        class GoodConfig:
            seed = 9

        result = ns["_find_config"]({
            "config": _module(
                "config", BadConfig=BadConfig, GoodConfig=GoodConfig,
            ),
        })

        assert isinstance(result, GoodConfig)
        assert result.seed == 9

    def test_find_config_disabled_restores_legacy_config_only_lookup(self) -> None:
        ns = _probe_ns()
        ns["PROBE_CONFIG_DISCOVERY_ENABLED"] = False

        class ExperimentConfig:
            seed = 1

        class Config:
            seed = 2

        experiment_only = _module(
            "config", ExperimentConfig=ExperimentConfig,
        )
        assert ns["_find_config"]({"config": experiment_only}) is None

        legacy = ns["_find_config"]({
            "config": _module("config", Config=Config),
        })
        assert isinstance(legacy, Config)
        assert legacy.seed == 2

    def test_probe_with_experiment_config_surfaces_real_missing_attr(
        self, tmp_path: Path,
    ) -> None:
        root = _write_probe_project(
            tmp_path / "exp",
            config=(
                "from dataclasses import dataclass\n"
                "\n"
                "@dataclass\n"
                "class ExperimentConfig:\n"
                "    seed: int = 0\n"
                "    T: int = 128\n"
            ),
            data=(
                "def get_dataset(config):\n"
                "    _ = config.n_points\n"
                "    return {'X': [[1.0]], 'y_next': [1.0]}\n"
            ),
        )

        result = ip.run_probe(root)

        assert result.ok is False
        assert result.failed_step == "data_entry"
        # The wrapper still owns the attribute error, but the real missing
        # field (n_points) now surfaces instead of the old seed false lead.
        assert "has no attribute 'n_points'" in result.error
        assert "seed" not in result.error

    def test_probe_passes_with_experiment_config_using_seed(
        self, tmp_path: Path,
    ) -> None:
        root = _write_probe_project(
            tmp_path / "exp",
            config=(
                "from dataclasses import dataclass\n"
                "\n"
                "@dataclass\n"
                "class ExperimentConfig:\n"
                "    seed: int = 0\n"
                "    T: int = 128\n"
            ),
            data=(
                "import numpy as np\n"
                "\n"
                "def get_dataset(config):\n"
                "    rng = np.random.default_rng(int(config.seed))\n"
                "    n = int(config.T)\n"
                "    X = rng.normal(size=(n, 4))\n"
                "    y = rng.normal(size=n)\n"
                "    return {\n"
                "        'X': X,\n"
                "        'y_next': y,\n"
                "        'cal_mask': np.ones(n, dtype=bool),\n"
                "        'test_mask': np.ones(n, dtype=bool),\n"
                "    }\n"
            ),
            monitors=(
                "class Monitor:\n"
                "    def __init__(self, config):\n"
                "        self.config = config\n"
                "\n"
                "    def fit_calibration(self, model, dataset):\n"
                "        self.cal = dataset['X']\n"
                "\n"
                "    def score(self, model, dataset):\n"
                "        return dataset['X'][:, 0]\n"
            ),
        )

        result = ip.run_probe(root)

        assert result.ok, result.error
        assert "data:get_dataset" in [step["step"] for step in result.steps]


# ---------------------------------------------------------------------------
# S-2 config attribute contract guard
# ---------------------------------------------------------------------------


class TestS2ConfigContractGuard:
    def test_delta_flags_new_unknown_attr(self) -> None:
        before = {"config.py": CONFIG_PY, "data.py": GOOD_DATA}
        after = {"config.py": CONFIG_PY, "data.py": BAD_DATA}

        problems = config_contract_delta_problems(
            before, after, changed={"data.py"},
        )

        assert set(problems) == {"data.py"}
        text = " ".join(problems["data.py"])
        assert "config.n_points" in text
        assert "ExperimentConfig" in text
        assert "data.py" in text

    def test_delta_accepts_declared_field_rewrite(self) -> None:
        rewritten = (
            "def get_dataset(config):\n"
            "    return {'X': [[float(config.feature_dim)]], 'y_next': [0.0]}\n"
        )
        before = {"config.py": CONFIG_PY, "data.py": GOOD_DATA}
        after = {"config.py": CONFIG_PY, "data.py": rewritten}

        assert config_contract_delta_problems(
            before, after, changed={"data.py"},
        ) == {}

    def test_delta_flags_config_field_removal_and_blames_config_change(self) -> None:
        before = {"config.py": CONFIG_PY, "data.py": GOOD_DATA}
        after_config = CONFIG_PY.replace("    T: int = 128\n", "")
        after = {"config.py": after_config, "data.py": GOOD_DATA}

        problems = config_contract_delta_problems(
            before, after, changed={"config.py"},
        )

        assert set(problems) == {"config.py"}
        text = " ".join(problems["config.py"])
        assert "data.py" in text
        assert "config.T" in text

    def test_delta_ignores_getattr_and_dynamic_config_class(self) -> None:
        dynamic_data = (
            "def get_dataset(config):\n"
            "    return {'X': [[getattr(config, 'n_points', 1)]], "
            "'y_next': [0.0]}\n"
        )
        before = {"config.py": CONFIG_PY, "data.py": GOOD_DATA}
        after = {"config.py": CONFIG_PY, "data.py": dynamic_data}
        assert config_contract_delta_problems(
            before, after, changed={"data.py"},
        ) == {}

        dynamic_config = (
            "class ExperimentConfig:\n"
            "    seed = 0\n"
            "    T = 128\n"
            "    def __getattr__(self, name):\n"
            "        return 1\n"
        )
        after_dynamic = {"config.py": dynamic_config, "data.py": BAD_DATA}
        assert config_contract_delta_problems(
            before, after_dynamic, changed={"config.py", "data.py"},
        ) == {}

    def test_delta_rollback_switch_disables_guard(
        self, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setattr(ce, "CONFIG_CONTRACT_GUARD_ENABLED", False)
        before = {"config.py": CONFIG_PY, "data.py": GOOD_DATA}
        after = {"config.py": CONFIG_PY, "data.py": BAD_DATA}

        assert config_contract_delta_problems(
            before, after, changed={"data.py"},
        ) == {}

    def test_guard_rewrites_rejects_config_contract_regression(
        self, tmp_path: Path,
    ) -> None:
        agent = _agent(tmp_path)
        before = {"config.py": CONFIG_PY, "data.py": GOOD_DATA}
        after = {"config.py": CONFIG_PY, "data.py": BAD_DATA}

        guarded = agent._guard_rewrites(before, after)

        assert guarded["data.py"] == GOOD_DATA
        payload = json.loads(
            (tmp_path / "late_rewrite_guard.json").read_text(encoding="utf-8")
        )
        reasons = payload["rejected"]["data.py"]["reasons"]
        assert any("config_contract_regression" in item for item in reasons)
        assert any("config.n_points" in item for item in reasons)

    def test_merge_late_write_records_config_contract_reason(
        self, tmp_path: Path,
    ) -> None:
        agent = _agent(tmp_path)
        files = {"config.py": CONFIG_PY, "data.py": GOOD_DATA}

        merged = agent._merge_late_write(
            files, {"data.py": BAD_DATA}, phase="review",
        )

        assert merged["data.py"] == GOOD_DATA
        payload = json.loads(
            (tmp_path / "late_write_guard.json").read_text(encoding="utf-8")
        )
        row = payload["rejected"][-1]
        assert row["file"] == "data.py"
        assert row["reason"] == "config_contract_regression"
        assert any("config.n_points" in item for item in row["reasons"])

    def test_merge_late_write_rollback_switch_accepts_legacy(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setattr(ce, "CONFIG_CONTRACT_GUARD_ENABLED", False)
        agent = _agent(tmp_path)
        files = {"config.py": CONFIG_PY, "data.py": GOOD_DATA}

        merged = agent._merge_late_write(
            files, {"data.py": BAD_DATA}, phase="review",
        )

        assert merged["data.py"] == BAD_DATA
        assert not (tmp_path / "late_write_guard.json").exists()

    def test_new_contract_issues_includes_config_contract(self) -> None:
        before = {"config.py": CONFIG_PY, "data.py": GOOD_DATA}
        after = {"config.py": CONFIG_PY, "data.py": BAD_DATA}

        problems = _new_contract_issues(before, after, None, "")

        assert any(
            item.startswith("[config_contract]")
            and "config.n_points" in item
            for item in problems
        )


# ---------------------------------------------------------------------------
# S-3 review rollback + score convergence
# ---------------------------------------------------------------------------


class _FakeSandbox:
    def __init__(self, returncodes: list[int]) -> None:
        self.returncodes = list(returncodes)
        self.calls = 0

    def run_project(self, run_dir, timeout_sec=None):  # noqa: ANN001, ANN002
        index = min(self.calls, len(self.returncodes) - 1)
        self.calls += 1
        rc = self.returncodes[index]
        return SimpleNamespace(
            returncode=rc,
            stdout="",
            stderr="" if rc == 0 else "AttributeError: 'ExperimentConfig' object has no attribute 'n_points'",
        )


def _agent(tmp_path: Path, *, cfg: CodeAgentConfig | None = None,
           sandbox: _FakeSandbox | None = None) -> CodeAgent:
    return CodeAgent(
        llm=None,
        prompts=SimpleNamespace(),
        config=cfg or CodeAgentConfig(
            review_max_rounds=0, hard_validation=False,
            exec_fix_max_iterations=0,
        ),
        stage_dir=tmp_path,
        sandbox_factory=(
            (lambda cfg_, wd: sandbox) if sandbox is not None else None
        ),
    )


def _generate_with_review(
    tmp_path: Path,
    *,
    sandbox_codes: list[int],
    reviewed_files: dict[str, str],
    enable_rollback: bool = True,
    monkeypatch: pytest.MonkeyPatch | None = None,
):
    if monkeypatch is not None and not enable_rollback:
        monkeypatch.setattr(ca, "REVIEW_ROLLBACK_ON_EXEC_FAIL_ENABLED", False)
    sandbox = _FakeSandbox(sandbox_codes)
    cfg = CodeAgentConfig(
        architecture_planning=False,
        sequential_generation=False,
        hard_validation=False,
        review_max_rounds=1,
        exec_fix_max_iterations=1,
    )
    agent = _agent(tmp_path, cfg=cfg, sandbox=sandbox)
    initial = {
        "config.py": CONFIG_PY,
        "data.py": GOOD_DATA,
        "main.py": VALID_MAIN,
    }
    agent._generate_code = lambda *a, **k: dict(initial)  # type: ignore[assignment]
    agent._fix_runtime_error = lambda files, result: dict(files)  # type: ignore[assignment]
    agent._phase4_review = lambda files, *a, **k: (dict(reviewed_files), 1)  # type: ignore[assignment]
    result = agent.generate(topic="t", exp_plan="p", metric="accuracy", pkg_hint="")
    return result, agent, sandbox


class TestS3ReviewRollback:
    def test_review_rollback_restores_pre_review_snapshot(
        self, tmp_path: Path,
    ) -> None:
        reviewed = {
            "config.py": CONFIG_PY,
            "data.py": BAD_DATA,
            "main.py": VALID_MAIN,
        }
        result, agent, sandbox = _generate_with_review(
            tmp_path, sandbox_codes=[0, 1], reviewed_files=reviewed,
        )

        assert result.files["data.py"] == GOOD_DATA
        assert result.best_score == 1.0
        diag = json.loads(
            (tmp_path / "codegen_diag.json").read_text(encoding="utf-8")
        )
        rollback = diag["review_rollback"]
        assert rollback["restored"] is True
        assert rollback["reason"] == "exec_fix_failed_after_review"
        assert rollback["restored_digest"] != rollback["failed_digest"]
        assert diag["exec_fix"]["ok"] is False
        assert diag["exec_fix"]["phase"] == "post_review"
        assert any(
            "Review rollback" in line for line in agent._log
        )
        assert sandbox.calls == 2

    def test_review_success_keeps_reviewed_files_without_rollback(
        self, tmp_path: Path,
    ) -> None:
        reviewed = {
            "config.py": CONFIG_PY,
            "data.py": BAD_DATA,
            "main.py": VALID_MAIN,
        }
        result, _, _ = _generate_with_review(
            tmp_path, sandbox_codes=[0, 0], reviewed_files=reviewed,
        )

        assert result.files["data.py"] == BAD_DATA
        assert result.best_score == 1.0
        diag = json.loads(
            (tmp_path / "codegen_diag.json").read_text(encoding="utf-8")
        )
        assert "review_rollback" not in diag
        assert diag["exec_fix"]["ok"] is True

    def test_rollback_switch_off_keeps_legacy_files_and_score(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        reviewed = {
            "config.py": CONFIG_PY,
            "data.py": BAD_DATA,
            "main.py": VALID_MAIN,
        }
        result, _, _ = _generate_with_review(
            tmp_path,
            sandbox_codes=[0, 1],
            reviewed_files=reviewed,
            enable_rollback=False,
            monkeypatch=monkeypatch,
        )

        assert result.files["data.py"] == BAD_DATA
        assert result.best_score == 1.0
        diag = json.loads(
            (tmp_path / "codegen_diag.json").read_text(encoding="utf-8")
        )
        assert "review_rollback" not in diag
        assert "exec_fix" not in diag

    def test_sequential_initial_sandbox_failure_scores_zero(
        self, tmp_path: Path,
    ) -> None:
        sandbox = _FakeSandbox([1])
        cfg = CodeAgentConfig(
            architecture_planning=True,
            sequential_generation=True,
            hard_validation=False,
            review_max_rounds=0,
            exec_fix_max_iterations=1,
        )
        agent = _agent(tmp_path, cfg=cfg, sandbox=sandbox)
        blueprint = {
            "files": [
                {"name": "config.py", "generation_order": 1},
                {"name": "data.py", "generation_order": 2},
            ],
        }
        agent._phase1_blueprint = lambda *a, **k: ("arch", blueprint)  # type: ignore[assignment]
        agent._phase2_sequential_generate = lambda *a, **k: {  # type: ignore[assignment]
            "config.py": CONFIG_PY,
            "data.py": GOOD_DATA,
            "main.py": VALID_MAIN,
        }
        agent._fix_runtime_error = lambda files, result: dict(files)  # type: ignore[assignment]

        result = agent.generate(
            topic="t", exp_plan="p", metric="accuracy", pkg_hint="",
        )

        assert result.best_score == 0.0
        diag = json.loads(
            (tmp_path / "codegen_diag.json").read_text(encoding="utf-8")
        )
        assert diag["exec_fix"]["ok"] is False
        assert diag["exec_fix"]["phase"] == "initial"

    def test_exec_fix_loop_without_sandbox_keeps_legacy_success(
        self, tmp_path: Path,
    ) -> None:
        agent = _agent(tmp_path)
        files = {"main.py": VALID_MAIN}

        returned = agent._exec_fix_loop(files)

        assert returned == files
        assert agent._last_exec_fix["ran"] is False
        assert agent._exec_fix_ok_or_legacy() is True

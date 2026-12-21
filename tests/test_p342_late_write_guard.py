"""P-342: late-write guard + entrypoint last-good + entrypoint sampling.

TDD red tests first (Step 9).  Every case is mechanical: syntax/entrypoint/
symbol deltas, checkpoint hashes, sampling counts.  No LLM judge.
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

from researchclaw.config import CodeAgentConfig
from researchclaw.pipeline.code_agent import CodeAgent
from researchclaw.pipeline.codegen_evidence import contract_delta_problems
from researchclaw.pipeline.entrypoint_checkpoint import (
    CheckpointMeta,
    load,
    restore,
    save,
)
from researchclaw.pipeline.entrypoint_contract import (
    canonical_metric_lines,
    synthesize_entrypoint,
)
from researchclaw.pipeline.stage_impls._code_generation import (
    _generate_entrypoint,
    _new_contract_issues,
)

VALID_MAIN = (
    "def run() -> None:\n"
    "    print('METRIC_DEF: accuracy | direction=higher')\n"
    "    print('accuracy: 0.5')\n"
    "    print('METRICS_JSON: {\"metric\": \"accuracy\", \"value\": 0.5, "
    "\"n_eval\": 1, \"per_condition\": {\"main\": 0.5}, "
    "\"source\": \"measured\", \"aggregation\": \"mean\"}')\n"
    "\n"
    "\n"
    "if __name__ == '__main__':\n"
    "    run()\n"
)

NO_GUARD_MAIN = "def run() -> None:\n    print('accuracy: 0.5')\n"

CONFIG_AS_MAIN = (
    "from dataclasses import dataclass\n"
    "\n"
    "\n"
    "@dataclass\n"
    "class Config:\n"
    "    seed: int = 1\n"
)


# ---------------------------------------------------------------------------
# U-1 contract_delta_problems
# ---------------------------------------------------------------------------


def test_contract_delta_reports_only_new_syntax_error() -> None:
    before = {"training.py": "def train():\n    return 1\n"}
    after = {"training.py": "def train(:\n"}

    problems = contract_delta_problems(before, after, None, "accuracy")

    assert len(problems) == 1
    assert problems[0].startswith("training.py: syntax error")


def test_contract_delta_does_not_report_inherited_syntax_error() -> None:
    broken = {"training.py": "def train(:\n"}

    assert contract_delta_problems(broken, dict(broken), None, "accuracy") == []


def test_contract_delta_reports_entrypoint_regression_only() -> None:
    before = {"main.py": VALID_MAIN}
    after = {"main.py": NO_GUARD_MAIN}

    problems = contract_delta_problems(before, after, None, "accuracy")

    assert any(
        "main.py: main.py missing `if __name__ == \"__main__\":` block"
        in problem
        for problem in problems
    )


def test_contract_delta_does_not_report_inherited_entrypoint_issue() -> None:
    broken = {"main.py": NO_GUARD_MAIN}

    assert contract_delta_problems(broken, dict(broken), None, "accuracy") == []


def test_contract_delta_reports_symbol_loss_per_file() -> None:
    blueprint = {
        "files": [
            {
                "name": "data.py",
                "generation_order": 1,
                "functions": [{"name": "get_dataset", "signature": "(config)"}],
            },
            {"name": "models.py", "generation_order": 2, "classes": ["Model"]},
        ],
    }
    before = {
        "data.py": "def get_dataset(config):\n    return {}\n",
        "models.py": "class Model:\n    pass\n",
    }
    after = {
        "data.py": "def load(config):\n    return {}\n",
        "models.py": "class Model:\n    pass\n",
    }

    problems = contract_delta_problems(before, after, blueprint, "accuracy")

    assert problems == ["symbol contract: data.py loses get_dataset"]


# ---------------------------------------------------------------------------
# U-2 _new_contract_issues keeps its message order
# ---------------------------------------------------------------------------


def test_new_contract_issues_matches_legacy_output() -> None:
    blueprint = {
        "files": [
            {
                "name": "data.py",
                "generation_order": 1,
                "functions": [{"name": "get_dataset", "signature": "(config)"}],
            },
            {"name": "main.py", "generation_order": 2},
        ],
    }
    before = {
        "data.py": "def get_dataset(config):\n    return {}\n",
        "main.py": VALID_MAIN,
        "training.py": "def train():\n    return 1\n",
    }
    after = {
        "data.py": "def load(config):\n    return {}\n",
        "main.py": VALID_MAIN,
        "training.py": "def train(:\n",
    }

    problems = _new_contract_issues(before, after, blueprint, "accuracy")

    assert problems[0] == "training.py: syntax error (invalid syntax, line 1)"
    assert problems[1] == "symbol contract: data.py loses get_dataset"


# ---------------------------------------------------------------------------
# U-3 entrypoint checkpoint
# ---------------------------------------------------------------------------


def test_checkpoint_save_rejects_invalid_entrypoint(tmp_path: Path) -> None:
    assert save(tmp_path, NO_GUARD_MAIN, source="initial", metric="accuracy") is None
    assert not (tmp_path / "entrypoint_last_good.py").exists()


def test_checkpoint_load_rejects_tampered_file(tmp_path: Path) -> None:
    assert save(tmp_path, VALID_MAIN, source="initial", metric="accuracy") is not None
    path = tmp_path / "entrypoint_last_good.py"
    path.write_text(VALID_MAIN + "# tampered\n", encoding="utf-8")

    assert load(tmp_path, metric="accuracy") is None


def test_restore_accepts_valid_checkpoint(tmp_path: Path) -> None:
    assert save(tmp_path, VALID_MAIN, source="initial", metric="accuracy") is not None
    files = {"main.py": CONFIG_AS_MAIN, "data.py": "x = 1\n"}

    restored, reason = restore(tmp_path, files, metric="accuracy")

    assert restored is True
    assert reason == "restored"
    assert files["main.py"] == VALID_MAIN
    assert (tmp_path / "experiment" / "main.py").read_text(encoding="utf-8") == VALID_MAIN
    assert (tmp_path / "late_write_guard.json").exists() is False
    trace = (tmp_path / "repair_trace.jsonl").read_text(encoding="utf-8")
    assert "entrypoint_checkpoint_saved" in trace


def test_restore_rejects_snapshot_missing_declared_symbols(tmp_path: Path) -> None:
    # Saved without a blueprint (single-shot path), so the snapshot only has
    # `run`.  Restoring under a blueprint that also declares `build_report`
    # must refuse: I-2 requires the snapshot to satisfy the contract outright.
    assert save(tmp_path, VALID_MAIN, source="initial", metric="accuracy") is not None
    files = {"main.py": NO_GUARD_MAIN}
    blueprint = {
        "files": [{
            "name": "main.py",
            "generation_order": 1,
            "functions": ["run", "build_report"],
        }],
    }

    restored, reason = restore(
        tmp_path, files, metric="accuracy", blueprint=blueprint,
    )

    assert restored is False
    assert reason == "no_checkpoint"


# ---------------------------------------------------------------------------
# U-4 CodeAgent merge guard
# ---------------------------------------------------------------------------


def _agent(tmp_path: Path) -> CodeAgent:
    return CodeAgent(
        llm=SimpleNamespace(),
        prompts=SimpleNamespace(),
        config=CodeAgentConfig(review_max_rounds=0),
        stage_dir=tmp_path,
    )


def test_exec_fix_merge_keeps_valid_main(tmp_path: Path) -> None:
    agent = _agent(tmp_path)
    files = {
        "main.py": VALID_MAIN,
        "data.py": "x = 1\n",
        "training.py": "def train():\n    return 0\n",
    }

    merged = agent._merge_late_write(
        files,
        {
            "main.py": CONFIG_AS_MAIN,
            "training.py": "def train():\n    return 1\n",
            "extra.py": "x = 2\n",
        },
        phase="exec_fix",
    )

    assert merged["main.py"] == VALID_MAIN
    assert merged["training.py"].endswith("return 1\n")
    assert "extra.py" not in merged
    guard = json.loads(
        (tmp_path / "late_write_guard.json").read_text(encoding="utf-8"),
    )
    rejected = {row["file"]: row for row in guard["rejected"]}
    assert rejected["main.py"]["reasons"][0].startswith("main.py: main.py missing")
    assert rejected["extra.py"]["reasons"] == ["undeclared_file: extra.py"]


def test_merge_guard_is_fail_safe_on_judge_error(
    tmp_path: Path, monkeypatch,
) -> None:  # noqa: ANN001
    agent = _agent(tmp_path)
    files = {"main.py": VALID_MAIN}

    def _boom(*_args, **_kwargs):  # noqa: ANN002, ANN003
        raise RuntimeError("judge exploded")

    monkeypatch.setattr(
        "researchclaw.pipeline.code_agent.contract_delta_problems", _boom,
    )

    merged = agent._merge_late_write(
        files, {"main.py": CONFIG_AS_MAIN}, phase="exec_fix",
    )

    assert merged["main.py"] == VALID_MAIN
    guard = json.loads(
        (tmp_path / "late_write_guard.json").read_text(encoding="utf-8"),
    )
    assert guard["rejected"][0]["reasons"][0].startswith("judge_error")
    guard = json.loads(
        (tmp_path / "late_write_guard.json").read_text(encoding="utf-8"),
    )
    assert guard["rejected"][0]["file"] == "main.py"


# ---------------------------------------------------------------------------
# U-5 probe judgement reuses the superset
# ---------------------------------------------------------------------------


def test_probe_repair_rejects_entrypoint_regression() -> None:
    before = {"main.py": VALID_MAIN, "data.py": "x = 1\n"}
    after = {"main.py": NO_GUARD_MAIN, "data.py": "x = 1\n"}

    problems = _new_contract_issues(before, after, None, "accuracy")

    assert any("main.py missing" in problem for problem in problems)


# ---------------------------------------------------------------------------
# U-6 entrypoint sampling, synthesis, metric literals
# ---------------------------------------------------------------------------


class _FakeLLM:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = 0

    def chat(self, messages, **kwargs):  # noqa: ANN001, ANN003
        index = min(self.calls, len(self.responses) - 1)
        self.calls += 1
        return SimpleNamespace(
            content=self.responses[index],
            truncated=False,
            finish_reason="stop",
            model="fake",
        )


class _FakePM:
    def system(self, name):  # noqa: ANN001
        return "sys"


def test_entrypoint_sampling_accepts_second_sample(tmp_path: Path) -> None:
    llm = _FakeLLM([NO_GUARD_MAIN, VALID_MAIN])

    code = _generate_entrypoint(
        llm,
        _FakePM(),
        topic="t",
        metric="accuracy",
        files={"data.py": "x = 1\n"},
        max_attempts=1,
        samples=2,
        stage_dir=tmp_path,
    )

    assert code.strip() == VALID_MAIN.strip()
    assert llm.calls == 2
    rows = [
        json.loads(line)
        for line in (tmp_path / "repair_trace.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    samples = [row for row in rows if row.get("phase") == "entrypoint_sample"]
    assert [row["sample"] for row in samples] == [1, 2]


def test_entrypoint_sampling_best_of_one_matches_legacy(tmp_path: Path) -> None:
    llm = _FakeLLM([NO_GUARD_MAIN])

    code = _generate_entrypoint(
        llm,
        _FakePM(),
        topic="t",
        metric="accuracy",
        files={"data.py": "x = 1\n"},
        max_attempts=1,
        samples=1,
        stage_dir=tmp_path,
    )

    assert code == ""
    assert llm.calls == 1


def test_synthesize_entrypoint_zero_arg_and_last_good() -> None:
    requires_args = {
        "training.py": (
            "def train_model(config, dataset):\n"
            "    return 1\n"
        ),
    }
    assert synthesize_entrypoint(requires_args, "accuracy") is None

    zero_arg = dict(requires_args)
    zero_arg["training.py"] += "\ndef train():\n    return 1\n"
    synthesized = synthesize_entrypoint(zero_arg, "accuracy")
    assert synthesized is not None
    assert "import training as _impl" in synthesized
    assert 'getattr(_impl, \'train\'' in synthesized

    assert synthesize_entrypoint(
        requires_args, "accuracy", last_good=VALID_MAIN,
    ) == VALID_MAIN


def test_canonical_metric_lines_exact() -> None:
    metric_line, value_line = canonical_metric_lines("accuracy")

    assert metric_line == 'print("METRIC_DEF: accuracy | direction=higher | desc=measured")'
    assert value_line == 'print(f"accuracy: {value:.6f}")'


def test_checkpoint_meta_is_frozen_and_has_hash(tmp_path: Path) -> None:
    meta = save(tmp_path, VALID_MAIN, source="initial", metric="accuracy")

    assert isinstance(meta, CheckpointMeta)
    assert meta.sha256.startswith("sha256:")
    assert meta.metric == "accuracy"

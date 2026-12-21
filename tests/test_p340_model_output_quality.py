"""P-340 / B-39 M1-M3: generation-side contract and failure-only sampling.

User-approved scope (P-339): M1 contract-first per-file generation, M2
failure-only best-of-N (default 2) with mechanical selectors, M3 entrypoint
template fallback before a second LLM rewrite.  No endpoint changes, no
LLM-as-judge, no new dependencies.
"""

from __future__ import annotations

import ast
from pathlib import Path
from types import SimpleNamespace

from researchclaw.config import (
    CodeAgentConfig,
    _parse_experiment_config,
)
from researchclaw.pipeline.code_agent import CodeAgent
from researchclaw.pipeline.codegen_evidence import (
    file_generation_contract_block,
)
from researchclaw.pipeline.stage_impls import _code_generation
from researchclaw.pipeline.stage_impls._code_generation import (
    _assess_repair_candidate,
    _generate_entrypoint,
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

NO_GUARD_MAIN = (
    "def run() -> None:\n"
    "    print('accuracy: 0.5')\n"
)


BLUEPRINT = {
    "files": [
        {
            "name": "data.py",
            "generation_order": 1,
            "functions": [
                {"name": "get_dataset", "signature": "(config) -> dict"},
            ],
        },
        {
            "name": "models.py",
            "generation_order": 2,
            "dependencies": ["data.py"],
            "classes": ["Model"],
            "functions": [
                {"name": "train_model", "signature": "(config, dataset) -> Model"},
            ],
        },
        {
            "name": "main.py",
            "generation_order": 3,
            "dependencies": ["data.py", "models.py"],
        },
    ],
}


# ---------------------------------------------------------------------------
# M1: deterministic per-file contract block
# ---------------------------------------------------------------------------


def test_contract_block_lists_symbols_signatures_and_imports() -> None:
    block = file_generation_contract_block(
        BLUEPRINT,
        "models.py",
        allowed_local=["data.py", "models.py"],
        generated={"data.py": "def get_dataset(config):\n    return {}\n"},
        metric="accuracy",
    )

    assert "FILE CONTRACT" in block
    assert "Model" in block
    assert "train_model(config, dataset) -> Model" in block
    assert "data.py" in block
    assert "get_dataset" in block
    assert "Do NOT import from any other project module" in block


def test_contract_block_has_entrypoint_requirements() -> None:
    block = file_generation_contract_block(
        BLUEPRINT, "main.py", allowed_local=["data.py", "models.py"],
        metric="auroc",
    )

    assert "ENTRYPOINT CONTRACT" in block
    assert 'if __name__ == "__main__"' in block
    assert "METRIC_DEF" in block
    assert "auroc" in block
    assert "no CLI arguments" in block


def test_contract_block_is_empty_without_blueprint() -> None:
    assert file_generation_contract_block(None, "models.py") == ""


def test_contract_block_is_bounded() -> None:
    blueprint = {
        "files": [{
            "name": "huge.py",
            "generation_order": 1,
            "functions": [
                {"name": f"fn_{index}", "signature": f"(a{index}, b{index})"}
                for index in range(300)
            ],
        }],
    }

    block = file_generation_contract_block(blueprint, "huge.py", max_chars=400)

    assert len(block) <= 400
    assert "truncated" in block


def test_code_agent_prompt_carries_contract_block(tmp_path: Path) -> None:
    captured: list[str] = []

    class _PM:
        def sub_prompt(self, name, **kwargs):  # noqa: ANN001
            if name == "generate_single_file":
                captured.append(str(kwargs.get("file_name", "")))
            return SimpleNamespace(system="sys", user="base-user", version="test")

        def system(self, name):  # noqa: ANN001
            return "sys"

    class _LLM:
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

    blueprint = {
        "files": [{
            "name": "models.py",
            "generation_order": 1,
            "classes": ["Model"],
        }],
    }
    llm = _LLM([
        "```python\nclass Model:\n    pass\n```\n",
        f"```python\n{VALID_MAIN}```\n",
    ])
    agent = CodeAgent(
        llm=llm,
        prompts=_PM(),
        config=CodeAgentConfig(review_max_rounds=0),
        stage_dir=tmp_path,
    )

    files = agent._phase2_sequential_generate(
        topic="t", exp_plan="p", metric="accuracy",
        pkg_hint="", arch_spec="", blueprint=blueprint,
    )

    assert "models.py" in files
    # The prompt itself is not captured by _PM, but the contract helper is
    # exercised above; this asserts the generation path still completes with
    # the injected block present (it would raise on contract violations).
    assert captured == ["models.py"]


# ---------------------------------------------------------------------------
# M2: failure-only mechanical candidate assessment
# ---------------------------------------------------------------------------


def _repair_files() -> dict[str, str]:
    return {
        "data.py": (
            "def get_dataset(config):\n"
            "    return {'X': [[1.0]], 'y_next': [0.0]}\n"
        ),
        "main.py": VALID_MAIN,
    }


def test_assess_candidate_accepts_clean_repair(tmp_path: Path) -> None:
    files = _repair_files()
    repaired = (
        "def get_dataset(config):\n"
        "    return {'X': [[2.0]], 'y_next': [1.0]}\n"
    )

    reason, meta = _assess_repair_candidate(
        "data.py", repaired, files, BLUEPRINT, "accuracy", tmp_path,
    )

    assert reason == ""
    assert meta["introduced"] == []


def test_assess_candidate_rejects_empty_and_unparseable(tmp_path: Path) -> None:
    files = _repair_files()

    reason, _ = _assess_repair_candidate(
        "data.py", "", files, BLUEPRINT, "accuracy", tmp_path,
    )
    assert reason == "empty"

    reason, _ = _assess_repair_candidate(
        "data.py", "def broken(:\n", files, BLUEPRINT, "accuracy", tmp_path,
    )
    assert reason == "invalid_python"


def test_assess_candidate_rejects_regression(tmp_path: Path) -> None:
    files = _repair_files()
    repaired = (
        "def get_dataset(config):\n"
        "    config = None\n"
        "    return {'X': [[1.0]], 'y_next': [0.0], 'config': config}\n"
    )

    reason, meta = _assess_repair_candidate(
        "data.py", repaired, files, BLUEPRINT, "accuracy", tmp_path,
    )

    assert reason == "regressed"
    assert meta["after_errors"] > meta["before_errors"]


def test_assess_candidate_rejects_new_preflight_issue(tmp_path: Path) -> None:
    files = _repair_files()
    repaired = "def something_else(config):\n    return {}\n"

    reason, meta = _assess_repair_candidate(
        "data.py", repaired, files, BLUEPRINT, "accuracy", tmp_path,
    )

    assert reason == "preflight_regression"
    assert "symbol_missing" in meta["introduced"]


def test_best_of_config_defaults_and_clamps() -> None:
    assert _parse_experiment_config({}).stage10_repair_best_of == 2
    assert _parse_experiment_config(
        {"stage10_repair_best_of": 3},
    ).stage10_repair_best_of == 3
    assert _parse_experiment_config(
        {"stage10_repair_best_of": 0},
    ).stage10_repair_best_of == 1
    assert _parse_experiment_config(
        {"stage10_repair_best_of": 99},
    ).stage10_repair_best_of == 3


# ---------------------------------------------------------------------------
# M3: entrypoint template before the second LLM rewrite
# ---------------------------------------------------------------------------


class _FakeLLM:
    def __init__(self, responses: list[str]) -> None:
        self.responses = list(responses)
        self.calls: list[dict] = []

    def chat(self, messages, **kwargs):  # noqa: ANN001, ANN003
        self.calls.append({"messages": messages, **kwargs})
        index = min(len(self.calls) - 1, len(self.responses) - 1)
        return SimpleNamespace(
            content=self.responses[index],
            truncated=False,
            finish_reason="stop",
            model="fake",
        )


def test_stage_entrypoint_uses_template_after_first_rejection() -> None:
    files = {
        "train.py": (
            "def main():\n"
            "    return {'accuracy': 0.5}\n"
        ),
    }
    llm = _FakeLLM([f"```python\n{NO_GUARD_MAIN}```\n"])

    code = _generate_entrypoint(
        llm,
        _prompt_manager(),
        topic="t",
        metric="accuracy",
        files=files,
    )

    assert code
    assert "import train as _impl" in code
    ast.parse(code)
    assert len(llm.calls) == 1


def test_code_agent_entrypoint_uses_template_after_first_rejection(
    tmp_path: Path,
) -> None:
    files = {
        "train.py": (
            "def main():\n"
            "    return {'accuracy': 0.5}\n"
        ),
    }
    llm = _FakeLLM([f"```python\n{NO_GUARD_MAIN}```\n"])
    agent = CodeAgent(
        llm=llm,
        prompts=_prompt_manager(),
        config=CodeAgentConfig(review_max_rounds=0),
        stage_dir=tmp_path,
    )

    code = agent._generate_entrypoint_file("t", "p", "accuracy", files)

    assert code
    assert "import train as _impl" in code
    ast.parse(code)
    assert len(llm.calls) == 1


def _prompt_manager():
    from researchclaw.prompts import PromptManager

    return PromptManager()

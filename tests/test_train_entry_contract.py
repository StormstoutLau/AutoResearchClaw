"""Blueprint-level training entry contract (P-258).

The integration probe calls module-level ``train_model`` / ``fit_model`` /
``train`` and requires a model exposing ``forward()``.  A blueprint that
describes training as an internal helper (for example ``train_frozen_model``)
generates code the probe cannot call; these tests pin the deterministic
blueprint injection that closes the gap at planning time.
"""

from __future__ import annotations

from types import SimpleNamespace

from researchclaw.config import CodeAgentConfig
from researchclaw.pipeline.code_agent import CodeAgent
from researchclaw.pipeline.codegen_evidence import (
    declared_symbols,
    ensure_train_entry_contract,
    load_blueprint,
)
from researchclaw.prompts import PromptManager

BLUEPRINT = """```yaml
files:
  - name: config.py
    generation_order: 1
  - name: models.py
    generation_order: 2
    dependencies: [config.py]
    purpose: Model definition and training helpers
    functions:
      - name: train_frozen_model
        signature: (model, dataset, config) -> model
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


def test_injects_train_model_into_training_module() -> None:
    blueprint = {
        "files": [
            {"name": "config.py", "generation_order": 1},
            {
                "name": "models.py",
                "generation_order": 2,
                "purpose": "Model definition and training helpers",
            },
        ],
    }

    assert ensure_train_entry_contract(blueprint) is True

    functions = blueprint["files"][1]["functions"]
    assert [fn["name"] for fn in functions] == ["train_model"]
    assert "train_model" in declared_symbols(blueprint, "models.py")
    assert "forward" in functions[0]["pseudocode"]
    assert "history" in functions[0]["pseudocode"]
    assert "shape[1]" in functions[0]["pseudocode"]
    assert "config.data.input_dim" in functions[0]["pseudocode"]


def test_no_injection_when_whitelisted_entry_already_declared() -> None:
    blueprint = {
        "files": [
            {
                "name": "training.py",
                "generation_order": 1,
                "functions": [{"name": "fit_model"}],
            },
        ],
    }

    assert ensure_train_entry_contract(blueprint) is False
    assert [fn["name"] for fn in blueprint["files"][0]["functions"]] == [
        "fit_model"
    ]


def test_injects_into_purpose_matched_module() -> None:
    blueprint = {
        "files": [
            {"name": "config.py", "generation_order": 1},
            {
                "name": "optim_loop.py",
                "generation_order": 2,
                "purpose": "Training loop and optimizer",
            },
        ],
    }

    assert ensure_train_entry_contract(blueprint) is True
    assert "train_model" in declared_symbols(blueprint, "optim_loop.py")


def test_no_injection_without_identifiable_training_module() -> None:
    blueprint = {
        "files": [
            {"name": "data.py", "generation_order": 1},
            {"name": "evaluate.py", "generation_order": 2},
        ],
    }

    assert ensure_train_entry_contract(blueprint) is False
    assert "functions" not in blueprint["files"][0]


def test_injection_is_idempotent() -> None:
    blueprint = {
        "files": [
            {"name": "training.py", "generation_order": 1},
        ],
    }

    assert ensure_train_entry_contract(blueprint) is True
    assert ensure_train_entry_contract(blueprint) is False
    assert len(blueprint["files"][0]["functions"]) == 1


def test_canonical_blueprint_carries_injected_contract(tmp_path) -> None:
    agent = CodeAgent(
        llm=_LLM(BLUEPRINT),
        prompts=_PM(),
        config=CodeAgentConfig(review_max_rounds=0),
        stage_dir=tmp_path,
    )

    _, blueprint = agent._phase1_blueprint("topic", "plan", "auroc")

    assert blueprint is not None
    reloaded = load_blueprint(tmp_path)
    assert reloaded is not None
    assert "train_model" in declared_symbols(reloaded, "models.py")


def test_prompts_require_module_level_training_entry() -> None:
    pm = PromptManager()

    planning = pm.sub_prompt(
        "architecture_planning",
        topic="topic",
        exp_plan="plan",
        metric="auroc",
    )
    generation = pm.sub_prompt(
        "generate_single_file",
        file_name="training.py",
        file_spec="{}",
        blueprint="{}",
        dependency_summaries="",
        dependency_code="",
        topic="topic",
        exp_plan="plan",
        pkg_hint="",
    )

    assert "train_model(config, dataset)" in planning.user
    assert "train_model(config, dataset)" in generation.user
    assert "name: train_model" in planning.user
    assert "shape[1]" in planning.user
    assert "shape[1]" in generation.user
    assert "RECURRENT CELL DIMENSIONS" in generation.user
    assert "GRUCell" in generation.user
    assert "CONFIG FIELD DISCIPLINE" in generation.user
    assert "config.data.input_dim" in generation.user

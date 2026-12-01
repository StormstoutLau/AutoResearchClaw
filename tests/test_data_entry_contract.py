"""Blueprint-level data entry contract (P-257).

The integration probe only calls module-level ``get_dataset``/``load_dataset``/
``make_dataset``/``build_dataset`` functions.  A blueprint that models data
loading as a class method makes the model generate code the probe can never
call; these tests pin the deterministic blueprint injection that closes that
gap at planning time.
"""

from __future__ import annotations

from types import SimpleNamespace

from researchclaw.config import CodeAgentConfig
from researchclaw.pipeline.code_agent import CodeAgent
from researchclaw.pipeline.codegen_evidence import (
    declared_symbols,
    ensure_data_entry_contract,
    load_blueprint,
)
from researchclaw.prompts import PromptManager

BLUEPRINT = """```yaml
files:
  - name: config.py
    generation_order: 1
  - name: data.py
    generation_order: 2
    dependencies: [config.py]
    purpose: Dataset loading and preprocessing
    classes:
      - name: FinancialRegimeDataset
        methods:
          - name: build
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


def test_injects_get_dataset_into_data_module() -> None:
    blueprint = {
        "files": [
            {"name": "config.py", "generation_order": 1},
            {
                "name": "data.py",
                "generation_order": 2,
                "classes": [{"name": "FinancialRegimeDataset"}],
            },
        ],
    }

    assert ensure_data_entry_contract(blueprint) is True

    functions = blueprint["files"][1]["functions"]
    assert [fn["name"] for fn in functions] == ["get_dataset"]
    assert "get_dataset" in declared_symbols(blueprint, "data.py")
    assert "X" in functions[0]["pseudocode"]
    assert "y_next" in functions[0]["pseudocode"]
    assert "config.data.input_dim" in functions[0]["pseudocode"]


def test_no_injection_when_whitelisted_entry_already_declared() -> None:
    blueprint = {
        "files": [
            {
                "name": "data.py",
                "generation_order": 1,
                "functions": [{"name": "load_dataset"}],
            },
        ],
    }

    assert ensure_data_entry_contract(blueprint) is False
    assert [fn["name"] for fn in blueprint["files"][0]["functions"]] == [
        "load_dataset"
    ]


def test_injects_into_purpose_matched_module() -> None:
    blueprint = {
        "files": [
            {"name": "config.py", "generation_order": 1},
            {
                "name": "io_helpers.py",
                "generation_order": 2,
                "purpose": "Dataset loading and feature preprocessing",
            },
        ],
    }

    assert ensure_data_entry_contract(blueprint) is True
    assert "get_dataset" in declared_symbols(blueprint, "io_helpers.py")


def test_no_injection_without_identifiable_data_module() -> None:
    blueprint = {
        "files": [
            {"name": "methods.py", "generation_order": 1},
            {"name": "config.py", "generation_order": 2},
        ],
    }

    assert ensure_data_entry_contract(blueprint) is False
    assert "functions" not in blueprint["files"][0]


def test_injection_is_idempotent() -> None:
    blueprint = {
        "files": [
            {"name": "data.py", "generation_order": 1},
        ],
    }

    assert ensure_data_entry_contract(blueprint) is True
    assert ensure_data_entry_contract(blueprint) is False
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
    assert "get_dataset" in declared_symbols(reloaded, "data.py")


def test_prompts_require_module_level_data_entry() -> None:
    pm = PromptManager()

    planning = pm.sub_prompt(
        "architecture_planning",
        topic="topic",
        exp_plan="plan",
        metric="auroc",
    )
    generation = pm.sub_prompt(
        "generate_single_file",
        file_name="data.py",
        file_spec="{}",
        blueprint="{}",
        dependency_summaries="",
        dependency_code="",
        topic="topic",
        exp_plan="plan",
        pkg_hint="",
    )

    assert "get_dataset(config)" in planning.user
    assert "get_dataset(config)" in generation.user
    assert "name: get_dataloaders" not in planning.user

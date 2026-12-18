"""P-315: segmented blueprint generation (skeleton + per-file contracts).

The full blueprint kept truncating on the output limit, so a skeleton is
requested first and each file's contract is elaborated in its own small call.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from researchclaw.config import CodeAgentConfig
from researchclaw.pipeline.code_agent import CodeAgent

SKELETON = """```yaml
files:
  - name: config.py
    generation_order: 1
    dependencies: []
    purpose: Config
    max_lines: 60
  - name: data.py
    generation_order: 2
    dependencies: [config.py]
    purpose: Data
    max_lines: 200
  - name: models.py
    generation_order: 3
    dependencies: [config.py]
    purpose: Models
    max_lines: 300
  - name: main.py
    generation_order: 4
    dependencies: [config.py, data.py, models.py]
    purpose: Entry
    max_lines: 120
```
"""

DETAIL_CONFIG_DATA = """```yaml
files:
  - name: config.py
    generation_order: 99
    dependencies: [models.py]
    required_symbols:
      - name: CONDITION_REGISTRY
  - name: data.py
    functions:
      - name: get_dataset
        signature: (config) -> dict
        pseudocode: |
          1. Load or synthesize X, y_next
          2. Return the mapping
```
"""

DETAIL_MODELS_MAIN = """```yaml
files:
  - name: models.py
    classes:
      - name: BaseModel
        methods:
          - name: forward
            signature: (x)
  - name: main.py
    functions:
      - name: main
        signature: () -> int
```
"""


class _PM:
    def sub_prompt(self, name, **kwargs):  # noqa: ANN001, ANN003
        return SimpleNamespace(system="sys", user="prompt", version="test")

    def system(self, name):  # noqa: ANN001
        return "sys"


def _agent(tmp_path: Path, config: CodeAgentConfig | None = None) -> CodeAgent:
    return CodeAgent(
        llm=None,
        prompts=_PM(),
        config=config or CodeAgentConfig(
            review_max_rounds=0, hard_validation=False, exec_fix_max_iterations=0,
        ),
        stage_dir=tmp_path,
    )


def _resp(content: str, *, truncated: bool = False) -> SimpleNamespace:
    return SimpleNamespace(
        content=content,
        truncated=truncated,
        finish_reason="length" if truncated else "stop",
        model="fake",
    )


def _segmented_chat(calls: list[str]):
    def fake_chat(system, user, **kwargs):  # noqa: ANN001, ANN003
        calls.append(user)
        if "Elaborate ONLY the contract" not in user:
            return _resp(SKELETON)
        if "models.py" in user:
            return _resp(DETAIL_MODELS_MAIN)
        return _resp(DETAIL_CONFIG_DATA)

    return fake_chat


def _skeleton_files(blueprint: dict) -> dict[str, dict]:
    return {f["name"]: f for f in blueprint["files"]}


class TestSegmentedBlueprint:
    def test_merges_skeleton_and_detail_contracts(self, tmp_path: Path) -> None:
        agent = _agent(tmp_path)
        calls: list[str] = []
        agent._chat = _segmented_chat(calls)  # type: ignore[assignment]

        blueprint, text = agent._segmented_blueprint("sys", "prompt", budget=65536)

        assert blueprint is not None
        # 1 skeleton call + 2 batches of 2 files
        assert len(calls) == 3
        files = _skeleton_files(blueprint)
        assert files["config.py"]["required_symbols"] == [
            {"name": "CONDITION_REGISTRY"},
        ]
        assert files["data.py"]["functions"][0]["name"] == "get_dataset"
        assert files["models.py"]["classes"][0]["name"] == "BaseModel"
        assert files["main.py"]["functions"][0]["name"] == "main"
        assert "name: config.py" in text

    def test_detail_cannot_reorder_files(self, tmp_path: Path) -> None:
        agent = _agent(tmp_path)
        agent._chat = _segmented_chat([])  # type: ignore[assignment]

        blueprint, _ = agent._segmented_blueprint("sys", "prompt", budget=65536)

        config = _skeleton_files(blueprint)["config.py"]
        assert config["generation_order"] == 1
        assert config["dependencies"] == []

    def test_unparseable_detail_keeps_skeleton(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        from researchclaw.pipeline import code_agent

        monkeypatch.setattr(code_agent, "BLUEPRINT_DETAIL_GUARD_ENABLED", False)
        agent = _agent(tmp_path)
        calls: list[str] = []

        def fake_chat(system, user, **kwargs):  # noqa: ANN001, ANN003
            calls.append(user)
            if "Elaborate ONLY the contract" in user:
                return _resp("not yaml at all")
            return _resp(SKELETON)

        agent._chat = fake_chat  # type: ignore[assignment]
        blueprint, _ = agent._segmented_blueprint("sys", "prompt", budget=65536)

        assert blueprint is not None
        assert len(blueprint["files"]) == 4
        assert "functions" not in _skeleton_files(blueprint)["data.py"]

    def test_truncated_skeleton_fails(self, tmp_path: Path) -> None:
        agent = _agent(tmp_path)
        agent._chat = lambda *a, **k: _resp("files:\n", truncated=True)  # type: ignore[assignment]
        assert agent._segmented_blueprint("sys", "prompt", budget=65536) == (None, "")

    def test_single_file_skeleton_is_invalid(self, tmp_path: Path) -> None:
        agent = _agent(tmp_path)
        agent._chat = lambda *a, **k: _resp(  # type: ignore[assignment]
            "```yaml\nfiles:\n  - name: main.py\n    generation_order: 1\n```"
        )
        assert agent._segmented_blueprint("sys", "prompt", budget=65536) == (None, "")


class TestPhase1Trigger:
    def _stub_agent(self, tmp_path: Path) -> CodeAgent:
        agent = _agent(tmp_path)
        # Parseable but truncated: the ladder escalated, so compact and
        # segmented paths are both reachable.
        agent._chat_with_ladder = lambda *a, **k: (  # type: ignore[assignment]
            _resp(
                "```yaml\nfiles:\n  - name: config.py\n    generation_order: 1\n",
                truncated=True,
            ),
            65536,
        )
        return agent

    def test_segmentation_runs_after_compact_rejected(
        self, tmp_path: Path,
    ) -> None:
        agent = self._stub_agent(tmp_path)
        agent._compact_blueprint_retry = lambda *a, **k: (None, "")  # type: ignore[assignment]
        segmented = {
            "files": [
                {"name": "config.py", "generation_order": 1},
                {"name": "main.py", "generation_order": 2},
            ],
        }
        agent._segmented_blueprint = lambda *a, **k: (segmented, "files: []\n")  # type: ignore[assignment]

        _spec, blueprint = agent._phase1_blueprint("topic", "plan", "accuracy")

        assert blueprint == segmented
        assert agent._codegen_diag["blueprint_segmentation"] == "applied"

    def test_no_segmentation_when_compact_is_applied(
        self, tmp_path: Path,
    ) -> None:
        agent = self._stub_agent(tmp_path)
        compact = {
            "files": [
                {"name": "config.py", "generation_order": 1},
                {"name": "main.py", "generation_order": 2},
            ],
        }
        agent._compact_blueprint_retry = lambda *a, **k: (compact, "files: []\n")  # type: ignore[assignment]

        def _must_not_run(*args, **kwargs):  # noqa: ANN002, ANN003
            pytest.fail("segmentation must not run when compact succeeded")

        agent._segmented_blueprint = _must_not_run  # type: ignore[assignment]
        _spec, blueprint = agent._phase1_blueprint("topic", "plan", "accuracy")

        assert blueprint == compact
        assert agent._codegen_diag["blueprint_compact_retry"] == "applied"
        assert "blueprint_segmentation" not in agent._codegen_diag

    def test_segmentation_failure_keeps_original_blueprint(
        self, tmp_path: Path,
    ) -> None:
        agent = self._stub_agent(tmp_path)
        agent._compact_blueprint_retry = lambda *a, **k: (None, "")  # type: ignore[assignment]
        agent._segmented_blueprint = lambda *a, **k: (None, "")  # type: ignore[assignment]

        _spec, blueprint = agent._phase1_blueprint("topic", "plan", "accuracy")

        assert blueprint == {
            "files": [{"name": "config.py", "generation_order": 1}],
        }
        assert agent._codegen_diag["blueprint_segmentation"] == "failed"

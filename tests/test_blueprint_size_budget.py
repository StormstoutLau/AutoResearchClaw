"""P-238: per-file size budget at the blueprint stage (D-4 of P-237)."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

from researchclaw.config import CodeAgentConfig
from researchclaw.pipeline.code_agent import (
    BLUEPRINT_MAX_FILE_LINES,
    CodeAgent,
    _estimate_module_lines,
)
from researchclaw.pipeline.codegen_evidence import load_blueprint
from researchclaw.pipeline.step_journal import load_steps
from researchclaw.prompts import PromptManager

OVERSIZE = """files:
  - name: config.py
    generation_order: 1
    max_lines: 60
  - name: models.py
    generation_order: 2
    max_lines: 600
    classes:
      - name: BaseModel
      - name: ProposedModel
"""

SPLIT_OK = """files:
  - name: config.py
    generation_order: 1
    max_lines: 60
  - name: models_core.py
    generation_order: 2
    max_lines: 300
    classes:
      - name: BaseModel
  - name: models_heads.py
    generation_order: 3
    max_lines: 300
    classes:
      - name: ProposedModel
"""

SPLIT_STILL_OVERSIZE = """files:
  - name: config.py
    generation_order: 1
    max_lines: 60
  - name: models.py
    generation_order: 2
    max_lines: 600
    classes:
      - name: BaseModel
  - name: models_heads.py
    generation_order: 3
    max_lines: 200
    classes:
      - name: ProposedModel
"""

FITS = """files:
  - name: config.py
    generation_order: 1
    max_lines: 80
  - name: methods.py
    generation_order: 2
    max_lines: 240
"""

MAIN_OK = '''def main() -> None:
    print("METRIC_DEF: auroc_delta | direction=higher")
    print("auroc_delta: 0.7")


if __name__ == "__main__":
    main()
'''


class _FakeLLM:
    def __init__(self, responses: list[str]) -> None:
        self._responses = list(responses)
        self.calls: list[dict] = []

    def chat(self, messages, **kwargs):  # noqa: ANN001, ANN003
        self.calls.append({"messages": messages, **kwargs})
        idx = min(len(self.calls) - 1, len(self._responses) - 1)
        return SimpleNamespace(
            content=self._responses[idx],
            truncated=False,
            finish_reason="stop",
            model="fake",
            total_tokens=0,
        )


def _agent(tmp_path: Path, llm, **cfg) -> CodeAgent:
    return CodeAgent(
        llm=llm,
        prompts=PromptManager(),
        config=CodeAgentConfig(
            review_max_rounds=0, hard_validation=False, **cfg,
        ),
        stage_dir=tmp_path,
    )


def _fenced(body: str) -> str:
    return "```yaml\n" + body + "```"


def _names(blueprint) -> list[str]:
    return [f["name"] for f in blueprint["files"]]


class TestEstimator:
    def test_declared_max_lines_wins(self) -> None:
        assert _estimate_module_lines({"max_lines": 600}) == 600

    def test_invalid_max_lines_falls_back_to_promise(self) -> None:
        spec = {
            "max_lines": "many",
            "functions": [{"name": "f", "pseudocode": "1\n2\n3\n"}],
        }
        # 20 overhead + 12 per unit + 3 pseudocode lines.
        assert _estimate_module_lines(spec) == 35

    def test_many_symbols_cross_the_budget(self) -> None:
        spec = {"functions": [{"name": f"f{i}"} for i in range(32)]}
        assert _estimate_module_lines(spec) > BLUEPRINT_MAX_FILE_LINES

    def test_nested_methods_are_counted(self) -> None:
        spec = {
            "classes": [{
                "name": "C",
                "methods": [{"name": f"m{i}"} for i in range(33)],
            }],
        }
        assert _estimate_module_lines(spec) > BLUEPRINT_MAX_FILE_LINES


class TestSizeSignals:
    def test_over_budget_file_is_flagged(self) -> None:
        blueprint = {"files": [
            {"name": "config.py", "max_lines": 60},
            {"name": "models.py", "max_lines": 401},
        ]}
        signals = CodeAgent._blueprint_size_signals(blueprint)
        assert signals == [{"file": "models.py", "est_lines": 401}]

    def test_exactly_at_budget_is_not_flagged(self) -> None:
        blueprint = {"files": [{"name": "models.py", "max_lines": 400}]}
        assert CodeAgent._blueprint_size_signals(blueprint) == []

    def test_unnamed_or_non_mapping_entries_are_skipped(self) -> None:
        blueprint = {"files": ["config.py", {"max_lines": 600}, {"name": ""}]}
        assert CodeAgent._blueprint_size_signals(blueprint) == []


class TestSplitRepair:
    def test_oversized_blueprint_is_split_and_persisted(
        self, tmp_path: Path,
    ) -> None:
        llm = _FakeLLM([_fenced(OVERSIZE), _fenced(SPLIT_OK)])
        agent = _agent(tmp_path, llm)

        arch, blueprint = agent._phase1_blueprint("t", "p", "m")

        assert _names(blueprint) == ["config.py", "models_core.py", "models_heads.py"]
        assert agent._codegen_diag["blueprint_size_split"] == "applied"
        assert agent._codegen_diag["oversize_planned"] == [
            {"file": "models.py", "est_lines": 600},
        ]
        steps = [s for s in load_steps(tmp_path) if s["step_id"] == "blueprint"]
        assert [s["variant"] for s in steps] == ["first", "size_split", "final"]
        assert _names(load_blueprint(tmp_path)) == _names(blueprint)
        assert "models_core.py" in arch
        size = json.loads(
            (tmp_path / "blueprint_size.json").read_text(encoding="utf-8")
        )
        assert size["oversize_planned"][0]["file"] == "models.py"
        assert size["max_lines"] == BLUEPRINT_MAX_FILE_LINES

    def test_unparsable_split_keeps_the_original(self, tmp_path: Path) -> None:
        llm = _FakeLLM([_fenced(OVERSIZE), "not a blueprint"])
        agent = _agent(tmp_path, llm)

        _, blueprint = agent._phase1_blueprint("t", "p", "m")

        assert _names(blueprint) == ["config.py", "models.py"]
        assert agent._codegen_diag["blueprint_size_split"] == "failed"
        assert _names(load_blueprint(tmp_path)) == ["config.py", "models.py"]
        steps = [s for s in load_steps(tmp_path) if s["step_id"] == "blueprint"]
        assert [s["variant"] for s in steps] == ["first", "final"]

    def test_still_oversized_split_keeps_the_original(
        self, tmp_path: Path,
    ) -> None:
        llm = _FakeLLM([_fenced(OVERSIZE), _fenced(SPLIT_STILL_OVERSIZE)])
        agent = _agent(tmp_path, llm)

        _, blueprint = agent._phase1_blueprint("t", "p", "m")

        assert _names(blueprint) == ["config.py", "models.py"]
        assert agent._codegen_diag["blueprint_size_split"] == "failed"
        assert agent._codegen_diag["oversize_after_split"] == [
            {"file": "models.py", "est_lines": 600},
        ]
        assert _names(load_blueprint(tmp_path)) == ["config.py", "models.py"]

    def test_blueprint_within_budget_costs_no_extra_call(
        self, tmp_path: Path,
    ) -> None:
        llm = _FakeLLM([_fenced(FITS)])
        agent = _agent(tmp_path, llm)

        _, blueprint = agent._phase1_blueprint("t", "p", "m")

        assert len(llm.calls) == 1
        assert _names(blueprint) == ["config.py", "methods.py"]
        assert "oversize_planned" not in agent._codegen_diag
        size = json.loads(
            (tmp_path / "blueprint_size.json").read_text(encoding="utf-8")
        )
        assert [f["file"] for f in size["files"]] == ["config.py", "methods.py"]


class TestActualSizeTelemetry:
    def test_over_line_budget_is_recorded(self, tmp_path: Path) -> None:
        agent = _agent(tmp_path, None)
        code = "".join(f"x{i} = {i}\n" for i in range(450))

        agent._record_actual_module_size("big.py", code)

        assert agent._codegen_diag["oversize_actual"] == [
            {"file": "big.py", "lines": 450, "est_tokens": (len(code) + 3) // 4},
        ]

    def test_over_token_budget_is_recorded(self, tmp_path: Path) -> None:
        agent = _agent(tmp_path, None)
        wide = "X = '" + "a" * 60_000 + "'\n"

        agent._record_actual_module_size("wide.py", wide)

        entry = agent._codegen_diag["oversize_actual"][0]
        assert entry["lines"] == 1
        assert entry["est_tokens"] > 12_000

    def test_module_within_budget_is_not_recorded(self, tmp_path: Path) -> None:
        agent = _agent(tmp_path, None)
        agent._record_actual_module_size("small.py", "x = 1\n")
        assert "oversize_actual" not in agent._codegen_diag

    def test_sequential_generation_updates_the_artifact(
        self, tmp_path: Path,
    ) -> None:
        blueprint = {"files": [
            {"name": "methods.py", "generation_order": 1, "max_lines": 100},
            {"name": "main.py", "generation_order": 2},
        ]}
        big = "".join(f"x{i} = {i}\n" for i in range(450))
        llm = _FakeLLM([f"```python\n{big}```\n", f"```python\n{MAIN_OK}```\n"])

        _agent(tmp_path, llm)._phase2_sequential_generate(
            topic="t", exp_plan="p", metric="m", pkg_hint="",
            arch_spec="", blueprint=blueprint,
        )

        size = json.loads(
            (tmp_path / "blueprint_size.json").read_text(encoding="utf-8")
        )
        assert size["oversize_actual"][0]["file"] == "methods.py"


class TestBlueprintPrompt:
    def test_prompt_states_the_per_file_budget(self) -> None:
        prompt = PromptManager().sub_prompt(
            "architecture_planning", topic="t", exp_plan="p", metric="m",
        )
        assert "PER-FILE SIZE BUDGET" in prompt.user
        assert "400 lines" in prompt.user
        assert "12k" in prompt.user
        assert "max_lines" in prompt.user

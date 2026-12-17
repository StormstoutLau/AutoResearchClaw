"""P-386 (P-A): Stage 10 generation-time syntax recovery (S-1/S-2/S-3).

Covers the three units implemented from
``spec/arc-stage10-syntax-recovery/DESIGN.md`` §3.1-§3.3:

* S-2 — deterministic hoist of misplaced top-level ``from __future__`` imports
* S-1 — one bounded compile-error feedback repair round inside Phase 2
* S-3 — generation prompt rule for future-import placement
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from researchclaw.config import CodeAgentConfig
from researchclaw.pipeline import attempt_ledger
from researchclaw.pipeline.code_agent import (
    CodeAgent,
    ModuleExtractionError,
    _syntax_error,
    hoist_late_future_imports,
)
from researchclaw.pipeline.step_journal import load_steps

_FUTURE_MSG = "from __future__ imports must occur at the beginning of the file"


def _resp(content: str, *, truncated: bool = False) -> SimpleNamespace:
    return SimpleNamespace(
        content=content,
        truncated=truncated,
        finish_reason="length" if truncated else "stop",
        model="fake-model",
        total_tokens=0,
    )


class _FakePM:
    def sub_prompt(self, name, **kwargs):  # noqa: ANN001
        return SimpleNamespace(
            system="SYS", user="USER PROMPT", version="test",
        )

    def for_stage(self, *args, **kwargs):  # noqa: ANN002, ANN003
        return SimpleNamespace(system="", user="", version="test")

    def system(self, name):  # noqa: ANN001
        return ""


def _agent(tmp_path: Path) -> CodeAgent:
    return CodeAgent(
        llm=None,
        prompts=_FakePM(),
        config=CodeAgentConfig(
            review_max_rounds=0,
            hard_validation=False,
            exec_fix_max_iterations=0,
        ),
        stage_dir=tmp_path,
    )


def _blueprint(*extra: dict) -> dict:
    entry = {"name": "main.py", "generation_order": 1}
    entry.update(extra[0] if extra else {})
    return {"files": [entry]}


# --------------------------------------------------------------- S-2: hoist
class TestHoistLateFutureImports:
    def test_misplaced_future_is_moved_after_docstring(self) -> None:
        code = (
            '"""Module docstring."""\n'
            "import os\n"
            "\n"
            "from __future__ import annotations\n"
            "\n"
            "VALUE = 1\n"
        )
        assert isinstance(_syntax_error(code, "main.py"), SyntaxError)

        fixed, moved = hoist_late_future_imports(code)

        assert moved == [4]
        assert fixed != code
        assert fixed.startswith('"""Module docstring."""\n')
        assert "from __future__ import annotations" in fixed
        # Future import must now precede the other import.
        assert fixed.index("from __future__") < fixed.index("import os")
        assert _syntax_error(fixed, "main.py") is None
        assert "VALUE = 1\n" in fixed

    def test_multiple_misplaced_futures_keep_relative_order(self) -> None:
        code = (
            '"""Doc."""\n'
            "from __future__ import annotations\n"
            "import math\n"
            "from __future__ import division\n"
            "from __future__ import print_function\n"
            "X = math.pi\n"
        )
        fixed, moved = hoist_late_future_imports(code)

        assert moved == [4, 5]
        assert _syntax_error(fixed, "main.py") is None
        lines = [line for line in fixed.splitlines() if line.strip()]
        assert lines[0] == '"""Doc."""'
        assert lines[1] == "from __future__ import annotations"
        assert lines[2] == "from __future__ import division"
        assert lines[3] == "from __future__ import print_function"
        assert lines[4] == "import math"
        assert lines[5] == "X = math.pi"

    def test_insertion_without_docstring_respects_leading_comments(self) -> None:
        code = (
            "#!/usr/bin/env python3\n"
            "# module comment\n"
            "import os\n"
            "from __future__ import annotations\n"
            "NAME = os.name\n"
        )
        fixed, moved = hoist_late_future_imports(code)

        assert moved == [4]
        assert _syntax_error(fixed, "main.py") is None
        assert fixed.startswith("#!/usr/bin/env python3\n# module comment\n")
        assert fixed.index("from __future__") < fixed.index("import os")
        assert 'NAME = os.name\n' in fixed

    def test_non_future_lines_are_preserved(self) -> None:
        code = (
            '"""Doc."""\n'
            "import os\n"
            "\n"
            "def helper(x):\n"
            "    return x + 1  # keep me\n"
            "\n"
            "from __future__ import annotations\n"
        )
        fixed, moved = hoist_late_future_imports(code)

        assert moved == [7]
        assert "def helper(x):\n    return x + 1  # keep me\n" in fixed
        assert _syntax_error(fixed, "main.py") is None

    def test_idempotent_on_already_fixed_code(self) -> None:
        bad = (
            '"""Doc."""\n'
            "import os\n"
            "from __future__ import annotations\n"
        )
        fixed, moved = hoist_late_future_imports(bad)
        assert moved == [3]
        assert _syntax_error(fixed, "main.py") is None

        again, moved_again = hoist_late_future_imports(fixed)
        assert again == fixed
        assert moved_again == []

    def test_other_syntax_error_is_left_untouched(self) -> None:
        code = "def broken(:\n    pass\n"
        fixed, moved = hoist_late_future_imports(code)
        assert fixed == code
        assert moved == []

    def test_valid_code_is_left_untouched(self) -> None:
        code = "import os\nX = 1\n"
        fixed, moved = hoist_late_future_imports(code)
        assert fixed == code
        assert moved == []

    def test_multiline_future_import_is_not_hoisted(self) -> None:
        code = (
            "import os\n"
            "from __future__ import (\n"
            "    annotations,\n"
            ")\n"
            "X = 1\n"
        )
        fixed, moved = hoist_late_future_imports(code)
        assert fixed == code
        assert moved == []

    def test_semicolon_future_import_is_not_hoisted(self) -> None:
        code = "import os; from __future__ import annotations\nX = 1\n"
        fixed, moved = hoist_late_future_imports(code)
        assert fixed == code
        assert moved == []

    def test_import_dunder_future_module_is_not_touched(self) -> None:
        code = "import __future__\nX = 1\n"
        fixed, moved = hoist_late_future_imports(code)
        assert fixed == code
        assert moved == []

    def test_trigger_message_matches_python_runtime(self) -> None:
        err = _syntax_error("import os\nfrom __future__ import annotations\n", "m.py")
        assert err is not None
        assert err.msg == _FUTURE_MSG

    def test_nonstandard_spacing_future_import_is_hoisted(self) -> None:
        code = (
            '"""Doc."""\n'
            "import os\n"
            "from  __future__  import annotations\n"
            "VALUE = 1\n"
        )
        fixed, moved = hoist_late_future_imports(code)
        assert moved == [3]
        assert _syntax_error(fixed, "main.py") is None
        assert fixed.index("from  __future__") < fixed.index("import os")


# --------------------------------------------------------------- S-1: repair
class TestGenerationSyntaxRecovery:
    def _run(self, agent: CodeAgent, blueprint: dict | None = None):
        return agent._phase2_sequential_generate(
            topic="t",
            exp_plan="p",
            metric="m",
            pkg_hint="",
            arch_spec="",
            blueprint=blueprint or _blueprint(),
        )

    def test_hoist_recovers_without_repair_call(self, tmp_path: Path) -> None:
        agent = _agent(tmp_path)
        bad = (
            '"""Doc."""\n'
            "import os\n"
            "from __future__ import annotations\n"
            "VALUE = os.name\n"
        )
        calls: list[int] = []

        def fake_chat(system, user, max_tokens=8192, **kwargs):  # noqa: ANN001
            calls.append(max_tokens)
            return _resp("```python\n" + bad + "```\n")

        agent._chat = fake_chat  # type: ignore[assignment]
        files = self._run(agent)

        assert calls == [8192]
        assert "main.py" in files
        assert _syntax_error(files["main.py"], "main.py") is None
        assert "from __future__" in files["main.py"]
        hoist = agent._codegen_diag["syntax_hoist"][0]
        assert hoist["file"] == "main.py"
        assert hoist["moved_lines"] == [3]
        assert hoist["before_digest"] != hoist["after_digest"]
        steps = load_steps(tmp_path)
        assert [
            (s["step_id"], s["variant"], s["status"]) for s in steps
        ] == [("generate_file", "main.py", "done")]

    def test_repair_round_fixes_non_hoistable_syntax_error(
        self, tmp_path: Path,
    ) -> None:
        agent = _agent(tmp_path)
        bad = "def broken(:\n    pass\n"
        good = "def fixed():\n    return 1\n"
        users: list[str] = []
        budgets: list[int] = []

        def fake_chat(system, user, max_tokens=8192, **kwargs):  # noqa: ANN001
            budgets.append(max_tokens)
            users.append(user)
            if len(budgets) == 1:
                return _resp("```python\n" + bad + "```\n")
            return _resp("```python\n" + good + "```\n")

        agent._chat = fake_chat  # type: ignore[assignment]
        files = self._run(agent)

        assert budgets == [8192, 8192]
        assert len(users) == 2
        assert "failed to compile as main.py at line 1" in users[1]
        assert 'Re-emit the COMPLETE file "main.py"' in users[1]
        assert files["main.py"] == good.strip()
        repairs = agent._codegen_diag["syntax_repairs"]
        assert repairs == [{
            "file": "main.py",
            "line": 1,
            "message": "invalid syntax",
            "repaired": True,
        }]
        ledger = attempt_ledger.load(tmp_path)
        rows = [r for r in ledger["rounds"] if r["phase"] == "syntax_repair"]
        assert len(rows) == 1
        assert rows[0]["outcome"] == "repaired"
        assert rows[0]["files"] == ["main.py"]
        steps = load_steps(tmp_path)
        assert any(
            s["step_id"] == "generate_file"
            and s["variant"] == "main.py"
            and s["status"] == "done"
            for s in steps
        )

    def test_repair_truncated_escalates_to_32768(
        self, tmp_path: Path,
    ) -> None:
        agent = _agent(tmp_path)
        bad = "def broken(:\n    pass\n"
        good = "def fixed():\n    return 1\n"
        budgets: list[int] = []

        def fake_chat(system, user, max_tokens=8192, **kwargs):  # noqa: ANN001
            budgets.append(max_tokens)
            if len(budgets) == 1:
                return _resp("```python\n" + bad + "```\n")
            if len(budgets) == 2:
                return _resp("```python\n" + good, truncated=True)
            return _resp("```python\n" + good + "```\n")

        agent._chat = fake_chat  # type: ignore[assignment]
        files = self._run(agent)

        assert budgets == [8192, 8192, 32768]
        assert files["main.py"] == good.strip()

    def test_failed_repair_keeps_fail_fast_semantics(
        self, tmp_path: Path,
    ) -> None:
        agent = _agent(tmp_path)
        bad = "def broken(:\n    pass\n"

        def fake_chat(system, user, max_tokens=8192, **kwargs):  # noqa: ANN001
            return _resp("```python\n" + bad + "```\n")

        agent._chat = fake_chat  # type: ignore[assignment]
        with pytest.raises(ModuleExtractionError) as excinfo:
            self._run(agent)

        assert excinfo.value.reason == "syntax_error"
        assert "syntax_repairs" not in agent._codegen_diag
        steps = load_steps(tmp_path)
        assert [
            (s["step_id"], s["variant"], s["status"]) for s in steps
        ] == [("generate_file", "main.py", "failed")]

    def test_truncated_repair_at_32768_is_rejected(
        self, tmp_path: Path,
    ) -> None:
        agent = _agent(tmp_path)
        bad = "def broken(:\n    pass\n"
        good = "def fixed():\n    return 1\n"
        budgets: list[int] = []

        def fake_chat(system, user, max_tokens=8192, **kwargs):  # noqa: ANN001
            budgets.append(max_tokens)
            if len(budgets) == 1:
                return _resp("```python\n" + bad + "```\n")
            return _resp("```python\n" + good, truncated=True)

        agent._chat = fake_chat  # type: ignore[assignment]
        with pytest.raises(ModuleExtractionError):
            self._run(agent)

        assert budgets == [8192, 8192, 32768]
        assert "syntax_repairs" not in agent._codegen_diag

    def test_repair_reply_missing_declared_symbol_is_rejected(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        agent = _agent(tmp_path)
        bad = (
            "import os\n"
            "from __future__ import annotations\n"
            "def run():\n"
            "    return os.name\n"
        )
        reply = "def other():\n    return 1\n"

        calls: list[int] = []

        def fake_chat(system, user, max_tokens=8192, **kwargs):  # noqa: ANN001
            calls.append(max_tokens)
            if len(calls) == 1:
                return _resp("```python\n" + bad + "```\n")
            return _resp("```python\n" + reply + "```\n")

        def fake_violations(blueprint, file_name, code):  # noqa: ANN001
            return ["missing symbol run"] if "other" in code else []

        agent._chat = fake_chat  # type: ignore[assignment]
        monkeypatch.setattr(
            "researchclaw.pipeline.code_agent.SYNTAX_HOIST_ENABLED", False,
        )
        monkeypatch.setattr(
            "researchclaw.pipeline.code_agent.file_contract_violations",
            fake_violations,
        )
        with pytest.raises(ModuleExtractionError) as excinfo:
            self._run(agent)

        assert excinfo.value.reason == "syntax_error"
        assert "syntax_repairs" not in agent._codegen_diag

    def test_repair_disabled_rounds_zero_keeps_old_behaviour(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        agent = _agent(tmp_path)
        bad = "def broken(:\n    pass\n"
        calls: list[int] = []

        def fake_chat(system, user, max_tokens=8192, **kwargs):  # noqa: ANN001
            calls.append(max_tokens)
            return _resp("```python\n" + bad + "```\n")

        agent._chat = fake_chat  # type: ignore[assignment]
        monkeypatch.setattr(
            "researchclaw.pipeline.code_agent.SYNTAX_REPAIR_ROUNDS", 0,
        )
        with pytest.raises(ModuleExtractionError):
            self._run(agent)

        assert calls == [8192]

    def test_repair_rounds_constant_counts_rounds(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        agent = _agent(tmp_path)
        bad = "def broken(:\n    pass\n"
        good = "def fixed():\n    return 1\n"
        budgets: list[int] = []

        def fake_chat(system, user, max_tokens=8192, **kwargs):  # noqa: ANN001
            budgets.append(max_tokens)
            if len(budgets) == 1:
                return _resp("```python\n" + bad + "```\n")
            if len(budgets) == 2:
                return _resp("```python\n" + bad + "```\n")
            return _resp("```python\n" + good + "```\n")

        agent._chat = fake_chat  # type: ignore[assignment]
        monkeypatch.setattr(
            "researchclaw.pipeline.code_agent.SYNTAX_REPAIR_ROUNDS", 2,
        )
        files = self._run(agent)

        assert budgets == [8192, 8192, 8192]
        assert files["main.py"] == good.strip()
        rows = [
            r for r in attempt_ledger.load(tmp_path)["rounds"]
            if r["phase"] == "syntax_repair"
        ]
        assert len(rows) == 1
        assert rows[0]["round"] == 2

    def test_hoist_disabled_falls_through_to_repair(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        agent = _agent(tmp_path)
        bad = (
            '"""Doc."""\n'
            "import os\n"
            "from __future__ import annotations\n"
            "VALUE = 1\n"
        )
        good = (
            '"""Doc."""\n'
            "from __future__ import annotations\n"
            "import os\n"
            "VALUE = 1\n"
        )
        calls: list[int] = []

        def fake_chat(system, user, max_tokens=8192, **kwargs):  # noqa: ANN001
            calls.append(max_tokens)
            if len(calls) == 1:
                return _resp("```python\n" + bad + "```\n")
            return _resp("```python\n" + good + "```\n")

        agent._chat = fake_chat  # type: ignore[assignment]
        monkeypatch.setattr(
            "researchclaw.pipeline.code_agent.SYNTAX_HOIST_ENABLED", False,
        )
        files = self._run(agent)

        assert calls == [8192, 8192]
        assert files["main.py"] == good.strip()
        assert "syntax_hoist" not in agent._codegen_diag
        assert agent._codegen_diag["syntax_repairs"][0]["repaired"] is True


# --------------------------------------------------------------- S-3: prompt
class TestPromptFutureImportRule:
    def test_generate_single_file_has_future_import_placement_rule(self) -> None:
        from researchclaw.prompts import PromptManager

        pm = PromptManager()
        prompt = pm.sub_prompt(
            "generate_single_file",
            file_name="main.py",
            file_spec="{}",
            blueprint="{}",
            dependency_summaries="",
            dependency_code="",
            topic="topic",
            exp_plan="plan",
            pkg_hint="",
        )
        assert "20. FUTURE IMPORTS:" in prompt.user
        assert "immediately after the module docstring" in prompt.user
        assert "before all other imports and statements" in prompt.user

    def test_p381_prompt_rules_remain_present(self) -> None:
        from researchclaw.prompts import PromptManager

        pm = PromptManager()
        prompt = pm.sub_prompt(
            "generate_single_file",
            file_name="evaluate.py",
            file_spec="{}",
            blueprint="{}",
            dependency_summaries="",
            dependency_code="",
            topic="topic",
            exp_plan="plan",
            pkg_hint="",
        )
        assert "17. EVALUATION SCENARIO (hard, P-381):" in prompt.user
        assert "19. EVALUATION REPORT:" in prompt.user

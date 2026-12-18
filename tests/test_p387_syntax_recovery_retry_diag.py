"""P-387 (P-B): Stage 10 exception retry classification (S-4) and diagnostics (S-5).

Covers:
* S-4 — Stage 10 wrapper + ``_call_with_retries`` exception classification
* S-5-a — ``module_failures.jsonl`` syntax_error detail row
* S-5-b — numeric ``attempt-N.json`` ordering in stage_verdict
* S-5-c — repair replies must pass ``compile()``, not only ``ast.parse()``
* S-5-d — persistent ``codegen_diag.json`` summary on success and failure
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from researchclaw.config import CodeAgentConfig
from researchclaw.pipeline.code_agent import CodeAgent, ModuleExtractionError
from researchclaw.pipeline.executor import _call_with_retries, _exception_exit_class
from researchclaw.pipeline.stage_verdict import build_stage_verdict
from researchclaw.pipeline.stages import Stage, StageStatus
from researchclaw.runtime.exit_codes import DATA, RETRYABLE, classify_results, is_retryable


class _Result:
    def __init__(self, status: StageStatus, exit_class: str | None = None) -> None:
        self.status = status
        self.exit_class = exit_class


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
        return SimpleNamespace(system="SYS", user="USER", version="test")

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


def _run_phase2(agent: CodeAgent):
    return agent._phase2_sequential_generate(
        topic="t",
        exp_plan="p",
        metric="m",
        pkg_hint="",
        arch_spec="",
        blueprint={"files": [{"name": "main.py", "generation_order": 1}]},
    )


# --------------------------------------------------------------- S-4: retries
class TestExceptionRetryClassification:
    def test_timeout_exception_is_retried_then_succeeds(self) -> None:
        calls: list[int] = []

        def call():
            calls.append(1)
            if len(calls) < 3:
                raise TimeoutError("read timed out")
            return _Result(StageStatus.DONE)

        result = _call_with_retries(call, 2, Stage.CODE_GENERATION)

        assert result.status is StageStatus.DONE
        assert len(calls) == 3

    def test_timeout_exception_exhausts_retries_as_infra(self) -> None:
        calls: list[int] = []

        def call():
            calls.append(1)
            raise TimeoutError("still down")

        result = _call_with_retries(call, 2, Stage.CODE_GENERATION)

        assert len(calls) == 3
        assert result.status is StageStatus.FAILED
        assert result.exit_class == "infra"
        assert result.stage is Stage.CODE_GENERATION
        assert classify_results([result]) == RETRYABLE

    def test_module_extraction_error_is_not_retried(self) -> None:
        calls: list[int] = []

        def call():
            calls.append(1)
            raise ModuleExtractionError(file_name="main.py", reason="syntax_error")

        result = _call_with_retries(call, 2, Stage.CODE_GENERATION)

        assert len(calls) == 1
        assert result.status is StageStatus.FAILED
        assert result.exit_class == "hard_contract"
        assert classify_results([result]) == DATA
        assert is_retryable(DATA) is False
        assert "main.py" in (result.error or "")

    def test_unknown_exception_is_hard_contract_and_not_retried(self) -> None:
        calls: list[int] = []

        def call():
            calls.append(1)
            raise RuntimeError("unexpected deterministic failure")

        result = _call_with_retries(call, 2, Stage.CODE_GENERATION)

        assert len(calls) == 1
        assert result.exit_class == "hard_contract"
        assert classify_results([result]) == DATA

    def test_explicit_exception_exit_class_wins(self) -> None:
        class _TransientServerError(RuntimeError):
            exit_class = "server"

        class _HardError(RuntimeError):
            exit_class = "hard_contract"

        assert _exception_exit_class(_TransientServerError("x")) == "server"
        assert _exception_exit_class(_HardError("x")) == "hard_contract"
        assert _exception_exit_class(TimeoutError()) == "infra"
        assert _exception_exit_class(ConnectionResetError()) == "infra"
        assert _exception_exit_class(ValueError("x")) == "hard_contract"

        calls: list[int] = []

        def call():
            calls.append(1)
            if len(calls) == 1:
                raise _TransientServerError("retry me")
            return _Result(StageStatus.DONE)

        result = _call_with_retries(call, 1, Stage.CODE_GENERATION)
        assert result.status is StageStatus.DONE
        assert len(calls) == 2

    def test_stage10_wrapper_returns_hard_contract_for_module_extraction_error(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        from researchclaw.pipeline.stage_impls import _code_generation as cg

        def boom(*args, **kwargs):  # noqa: ANN002, ANN003
            raise ModuleExtractionError(file_name="main.py", reason="syntax_error")

        monkeypatch.setattr(cg, "_execute_code_generation_impl", boom)
        monkeypatch.setattr(
            cg, "_write_protocol_profile_best_effort", lambda stage_dir: None,
        )
        config = SimpleNamespace(experiment=SimpleNamespace(mode="python"))

        result = cg._execute_code_generation(
            tmp_path / "stage-10", tmp_path, config, adapters=None,
        )

        assert result.stage is Stage.CODE_GENERATION
        assert result.status is StageStatus.FAILED
        assert result.exit_class == "hard_contract"
        assert result.decision == "retry"
        assert "main.py" in (result.error or "")
        assert classify_results([result]) == DATA

    def test_stage10_wrapper_propagates_other_exceptions(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        from researchclaw.pipeline.stage_impls import _code_generation as cg

        def boom(*args, **kwargs):  # noqa: ANN002, ANN003
            raise RuntimeError("boom")

        monkeypatch.setattr(cg, "_execute_code_generation_impl", boom)
        monkeypatch.setattr(
            cg, "_write_protocol_profile_best_effort", lambda stage_dir: None,
        )
        config = SimpleNamespace(experiment=SimpleNamespace(mode="python"))

        with pytest.raises(RuntimeError):
            cg._execute_code_generation(
                tmp_path / "stage-10", tmp_path, config, adapters=None,
            )


# --------------------------------------------------------------- S-5-b: sort
class TestStageVerdictNumericAttempts:
    def test_attempt_10_beats_attempt_9(self, tmp_path: Path) -> None:
        attempts = tmp_path / "attempts" / "stage-10"
        attempts.mkdir(parents=True)
        (attempts / "attempt-2.json").write_text(
            json.dumps({"exit_class": "hard_contract"}), encoding="utf-8",
        )
        (attempts / "attempt-9.json").write_text(
            json.dumps({"exit_class": "ok"}), encoding="utf-8",
        )
        (attempts / "attempt-10.json").write_text(
            json.dumps({"exit_class": "hard_contract"}), encoding="utf-8",
        )
        result = SimpleNamespace(
            stage=Stage.CODE_GENERATION,
            status=StageStatus.FAILED,
            error="module extraction failed",
            decision="retry",
            exit_class=None,
            artifacts=(),
        )

        verdict = build_stage_verdict(tmp_path, 10, result)

        # Lexicographic sort previously picked attempt-9 ("ok").
        assert verdict["attempts"] == 3
        assert verdict["exit_class"] == "hard_contract"


# --------------------------------------------------------------- S-5-a/c/d
class TestDiagnosticsAndRepairCompile:
    def test_syntax_failure_writes_module_failures_detail_and_diag(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        agent = _agent(tmp_path)
        bad = "def broken(:\n    pass\n"

        def fake_chat(system, user, max_tokens=8192, **kwargs):  # noqa: ANN001
            return _resp("```python\n" + bad + "```\n")

        agent._chat = fake_chat  # type: ignore[assignment]
        monkeypatch.setattr(
            "researchclaw.pipeline.code_agent.SYNTAX_REPAIR_ROUNDS", 0,
        )
        with pytest.raises(ModuleExtractionError):
            _run_phase2(agent)

        rows = [
            json.loads(line)
            for line in (tmp_path / "module_failures.jsonl")
            .read_text(encoding="utf-8")
            .splitlines()
            if line.strip()
        ]
        assert rows == [{
            "file": "main.py",
            "reason": "syntax_error",
            "line": 1,
            "message": "invalid syntax",
            "repair_attempted": False,
            "hoisted": False,
            "failure_class": "syntax_error",
        }]
        diag = json.loads(
            (tmp_path / "codegen_diag.json").read_text(encoding="utf-8"),
        )
        assert diag["module_failures"][0]["reason"] == "syntax_error"
        assert diag["module_failures"][0]["line"] == 1

    def test_success_hoist_writes_codegen_diag_summary(self, tmp_path: Path) -> None:
        agent = _agent(tmp_path)
        bad = (
            '"""Doc."""\n'
            "import os\n"
            "from __future__ import annotations\n"
            "VALUE = os.name\n"
        )

        def fake_chat(system, user, max_tokens=8192, **kwargs):  # noqa: ANN001
            return _resp("```python\n" + bad + "```\n")

        agent._chat = fake_chat  # type: ignore[assignment]
        files = _run_phase2(agent)

        assert "main.py" in files
        diag = json.loads(
            (tmp_path / "codegen_diag.json").read_text(encoding="utf-8"),
        )
        hoist = diag["syntax_hoist"][0]
        assert hoist["file"] == "main.py"
        assert hoist["moved_lines"] == [3]
        assert hoist["before_digest"] != hoist["after_digest"]
        raw = (tmp_path / "codegen_diag.json").read_text(encoding="utf-8")
        assert "from __future__" not in raw  # no code body persisted (I-2)

    def test_accept_repair_files_rejects_misplaced_future_import(
        self, tmp_path: Path,
    ) -> None:
        agent = _agent(tmp_path)
        before = {"helper.py": "import os\nX = 1\n"}
        candidate = (
            "import os\n"
            "from __future__ import annotations\n"
            "X = 1\n"
        )
        accepted, rejected = agent._accept_repair_files(
            before, {"helper.py": candidate}, None,
        )

        assert "helper.py" not in accepted
        assert rejected["helper.py"].startswith("syntax_error:")
        assert "from __future__" in rejected["helper.py"]
        assert "(line 2)" in rejected["helper.py"]

    def test_accept_repair_files_accepts_valid_future_import(
        self, tmp_path: Path,
    ) -> None:
        agent = _agent(tmp_path)
        before = {"helper.py": "import os\nX = 1\n"}
        candidate = (
            "from __future__ import annotations\n"
            "import os\n"
            "X = 1\n"
        )
        accepted, rejected = agent._accept_repair_files(
            before, {"helper.py": candidate}, None,
        )

        assert accepted == {"helper.py": candidate}
        assert rejected == {}

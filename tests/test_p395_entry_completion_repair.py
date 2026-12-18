"""P-395 (P-394 DESIGN S-1/S-2): Stage 10 entry-completeness early repair
and deep-repair targeted single-file fallback.

Covers:
* S-1 — Phase 2 checks P-262 ``check_entry_completeness`` before
  ``file_smoke``/write and spends at most one bounded single-file repair
  round; rollback flag restores the baseline (no extra call/diag).
* S-2 — after a P-375-rejected project-level deep repair reply, extract at
  most ``PROJECT_REPAIR_TARGETED_MAX_FILES`` known files (entry-completeness
  first), repair each one independently through the P-384 preflight
  transaction, and never salvage the truncated project reply.
"""

from __future__ import annotations

import inspect
import json
from pathlib import Path
from types import SimpleNamespace

from researchclaw.config import CodeAgentConfig
from researchclaw.pipeline import code_agent as ca
from researchclaw.pipeline.code_agent import CodeAgent
from researchclaw.pipeline.stage10_preflight import PreflightIssue
from researchclaw.pipeline.stage_impls import _code_generation as cg

_INCOMPLETE_DATA = (
    "```python\n"
    "def get_dataset(config):\n"
    "    x = 1\n"
    "    # generation stopped here inside the entry body\n"
    "```\n"
)
_GOOD_DATA = (
    "```filename:data.py\n"
    "def get_dataset(config):\n"
    "    return {\n"
    "        'X': [[1.0] * 64 for _ in range(64)],\n"
    "        'y_next': [0.0] * 64,\n"
    "    }\n"
    "```\n"
)
_GOOD_MAIN = (
    "```python\n"
    "def run():\n"
    "    return 1\n"
    "```\n"
)


def _resp(content: str, *, truncated: bool = False) -> SimpleNamespace:
    return SimpleNamespace(
        content=content,
        truncated=truncated,
        finish_reason="length" if truncated else "stop",
        model="fake-model",
        total_tokens=0,
        prompt_tokens=0,
        completion_tokens=0,
    )


class _FakePM:
    def sub_prompt(self, name, **kwargs):  # noqa: ANN001
        return SimpleNamespace(system="SYS", user="USER PROMPT", version="test")

    def for_stage(self, *args, **kwargs):  # noqa: ANN002, ANN003
        return SimpleNamespace(system="", user="", version="test")

    def system(self, name):  # noqa: ANN001
        return "SYS"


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


def _entry_blueprint() -> dict:
    return {
        "files": [
            {
                "name": "data.py",
                "generation_order": 1,
                "functions": [{"name": "get_dataset", "signature": "(config)"}],
            },
            {
                "name": "main.py",
                "generation_order": 2,
                "functions": [{"name": "run", "signature": "()"}],
            },
        ],
    }


def _run_phase2(agent: CodeAgent):
    return agent._phase2_sequential_generate(
        topic="t",
        exp_plan="p",
        metric="m",
        pkg_hint="",
        arch_spec="",
        blueprint=_entry_blueprint(),
    )


class TestS1EntryCompletenessEarlyRepair:
    def test_truncated_entry_is_repaired_before_next_file(self, tmp_path: Path) -> None:
        agent = _agent(tmp_path)
        users: list[str] = []
        budgets: list[int] = []

        def fake_chat(system, user, max_tokens=8192, **kwargs):  # noqa: ANN001
            users.append(user)
            budgets.append(max_tokens)
            if "INCOMPLETE ENTRY" in user:
                return _resp(_GOOD_DATA)
            if len(users) == 1:
                return _resp(_INCOMPLETE_DATA)
            return _resp(_GOOD_MAIN)

        agent._chat = fake_chat  # type: ignore[assignment]
        files = _run_phase2(agent)

        assert len(users) == 3
        assert "has no return statement" in users[1]
        assert "get_dataset" in users[1]
        assert budgets == [8192, 8192, 8192]
        assert "return" in files["data.py"]
        assert "'X'" in files["data.py"]
        assert "run" in files["main.py"]
        diag = agent._codegen_diag["entry_completeness"][0]
        assert diag["file"] == "data.py"
        assert diag["repair_attempted"] is True
        assert diag["repaired"] is True
        assert diag["truncated"] is False
        assert any(
            item.get("label") == "data.py:entry_completeness_repair"
            for item in agent._codegen_diag.get("ladder_history", [])
        )

    def test_truncated_repair_reply_is_rejected_and_original_kept(
        self, tmp_path: Path,
    ) -> None:
        agent = _agent(tmp_path)
        users: list[str] = []
        budgets: list[int] = []

        def fake_chat(system, user, max_tokens=8192, **kwargs):  # noqa: ANN001
            users.append(user)
            budgets.append(max_tokens)
            if "INCOMPLETE ENTRY" in user:
                return _resp(_GOOD_DATA, truncated=True)
            if len(users) == 1:
                return _resp(_INCOMPLETE_DATA)
            return _resp(_GOOD_MAIN)

        agent._chat = fake_chat  # type: ignore[assignment]
        files = _run_phase2(agent)

        assert len(users) == 4
        assert budgets == [8192, 8192, 32768, 8192]
        assert files["data.py"].strip().endswith(
            "# generation stopped here inside the entry body"
        )
        diag = agent._codegen_diag["entry_completeness"][0]
        assert diag["repair_attempted"] is True
        assert diag["repaired"] is False
        assert diag["truncated"] is True
        assert diag["budget_tokens"] == 32768

    def test_complete_repair_without_return_is_rejected(
        self, tmp_path: Path,
    ) -> None:
        agent = _agent(tmp_path)
        users: list[str] = []

        def fake_chat(system, user, max_tokens=8192, **kwargs):  # noqa: ANN001
            users.append(user)
            if "INCOMPLETE ENTRY" in user:
                return _resp(
                    "```python\ndef get_dataset(config):\n"
                    "    x = 1\n"
                    "    # still no return\n```\n"
                )
            if len(users) == 1:
                return _resp(_INCOMPLETE_DATA)
            return _resp(_GOOD_MAIN)

        agent._chat = fake_chat  # type: ignore[assignment]
        files = _run_phase2(agent)

        assert len(users) == 3
        assert "generation stopped here" in files["data.py"]
        diag = agent._codegen_diag["entry_completeness"][0]
        assert diag["repaired"] is False

    def test_rollback_flag_restores_legacy_single_call(
        self, tmp_path: Path, monkeypatch,
    ) -> None:
        monkeypatch.setattr(ca, "ENTRY_COMPLETENESS_GUARD_ENABLED", False)
        agent = _agent(tmp_path)
        calls: list[str] = []

        def fake_chat(system, user, max_tokens=8192, **kwargs):  # noqa: ANN001
            calls.append(user)
            if len(calls) == 1:
                return _resp(_INCOMPLETE_DATA)
            return _resp(_GOOD_MAIN)

        agent._chat = fake_chat  # type: ignore[assignment]
        files = _run_phase2(agent)

        assert len(calls) == 2
        assert "generation stopped here" in files["data.py"]
        assert "entry_completeness" not in agent._codegen_diag

    def test_diag_key_is_persisted_in_summary(self) -> None:
        source = inspect.getsource(CodeAgent._write_codegen_diag_summary)
        assert '"entry_completeness"' in source


def _fallback_files() -> dict[str, str]:
    return {
        "data.py": (
            "def get_dataset(config):\n"
            "    # truncated body\n"
        ),
        "models.py": "class _Dummy:\n    pass\n",
        "monitors.py": "class Base:\n    def score(self):\n        return 1\n",
        "main.py": "def main():\n    return 0\n",
    }


_FALLBACK_ISSUES = [
    "[models.py] Class '_Dummy' is an empty or trivial subclass",
    "[monitors.py] identical method signatures",
    "[data.py] data entry 'get_dataset' has no return statement — the file is likely truncated",
]


class TestS2DeepRepairTargetedFallback:
    def test_target_files_prioritize_entry_and_respect_cap(self) -> None:
        files = _fallback_files()
        targets = cg._deep_repair_target_files(_FALLBACK_ISSUES, files)
        assert targets == ["data.py", "models.py"]

    def test_target_files_ignore_unknown_and_empty(self) -> None:
        files = {"data.py": "", "main.py": "def main():\n    return 0\n"}
        issues = [
            "[data.py] data entry has no return",
            "[unknown.py] something",
            "[main.py] trivial",
        ]
        assert cg._deep_repair_target_files(issues, files) == ["main.py"]

    def test_targeted_prompt_is_single_file_and_states_entry_rule(self) -> None:
        prompt = cg._deep_repair_targeted_prompt(
            "data.py",
            ["[data.py] data entry 'get_dataset' has no return statement"],
            "def get_dataset(config):\n    pass\n",
        )
        assert "SINGLE-FILE CRITICAL REPAIR: data.py" in prompt
        assert "has no return statement" in prompt
        assert "get_dataset" in prompt
        assert "MUST execute a `return` statement" in prompt
        assert "models.py" not in prompt

    def test_deep_repair_truncated_project_uses_targeted_fallback(self) -> None:
        source = inspect.getsource(cg._execute_code_generation_impl)
        assert "PROJECT_REPAIR_FALLBACK_ENABLED" in source
        assert "_deep_repair_target_files(_issues, files)" in source
        assert "_run_deep_repair_targeted_fallback(" in source
        assert "project_repair_truncated" in source
        assert "project_repair_no_valid_file" in source
        assert "if not PROJECT_REPAIR_FALLBACK_ENABLED:" in source
        assert "if not _targeted_accepted:" in source
        assert "_deep_no_progress.observe" in source
        assert "_deep_repair_next_issues(" in source

    def test_fallback_accepts_complete_single_file_and_writes(
        self, tmp_path: Path, monkeypatch,
    ) -> None:
        files = _fallback_files()
        stage_dir = tmp_path / "stage-10"
        exp_dir = stage_dir / "experiment"
        stage_dir.mkdir(parents=True)
        exp_dir.mkdir()

        calls: list[str] = []

        def fake_chat(messages, system=None, max_tokens=32768, **kwargs):  # noqa: ANN001
            user = messages[0]["content"]
            calls.append(user)
            assert "data.py" in user
            assert "models.py" not in user.split("Current code:")[0]
            return _resp(_GOOD_DATA)

        writes: list[dict] = []
        monkeypatch.setattr(
            cg, "validate_stage10_candidate",
            lambda *a, **k: [],
        )
        monkeypatch.setattr(
            cg, "granted_write_files",
            lambda *a, **k: writes.append({"args": a, "kwargs": k}),
        )

        updated, accepted = cg._run_deep_repair_targeted_fallback(
            stage_dir=stage_dir,
            exp_dir=exp_dir,
            llm=SimpleNamespace(chat=fake_chat),
            system_prompt="SYS",
            files=files,
            issues=_FALLBACK_ISSUES,
            blueprint=None,
            metric="m",
            round_no=1,
            code_max_tokens=8192,
            grant_attempt=1,
            trigger_reason="project_repair_truncated",
            targets=["data.py"],
        )

        assert accepted == ["data.py"]
        assert len(calls) == 1
        assert "return" in updated["data.py"]
        assert updated["data.py"] != files["data.py"]
        assert writes and writes[0]["kwargs"]["attempt"] == 1
        trace = [
            json.loads(line)
            for line in (stage_dir / "repair_trace.jsonl").read_text(
                encoding="utf-8",
            ).splitlines()
            if line.strip()
        ]
        row = trace[-1]
        assert row["phase"] == "deep_repair_targeted"
        assert row["file"] == "data.py"
        assert row["reason"] == "project_repair_truncated"
        assert row["accepted"] == ["data.py"]
        assert row["rejected"] == []

    def test_fallback_rejects_truncated_single_file_reply(
        self, tmp_path: Path, monkeypatch,
    ) -> None:
        files = _fallback_files()
        stage_dir = tmp_path / "stage-10"
        exp_dir = stage_dir / "experiment"
        stage_dir.mkdir(parents=True)
        exp_dir.mkdir()

        def fake_chat(messages, system=None, max_tokens=32768, **kwargs):  # noqa: ANN001
            return _resp(_GOOD_DATA, truncated=True)

        writes: list[dict] = []
        monkeypatch.setattr(cg, "validate_stage10_candidate", lambda *a, **k: [])
        monkeypatch.setattr(
            cg, "granted_write_files", lambda *a, **k: writes.append(a),
        )

        updated, accepted = cg._run_deep_repair_targeted_fallback(
            stage_dir=stage_dir,
            exp_dir=exp_dir,
            llm=SimpleNamespace(chat=fake_chat),
            system_prompt="SYS",
            files=files,
            issues=_FALLBACK_ISSUES,
            blueprint=None,
            metric="m",
            round_no=1,
            code_max_tokens=8192,
            grant_attempt=1,
            trigger_reason="project_repair_truncated",
            targets=["data.py"],
        )

        assert accepted == []
        assert updated == files
        assert writes == []
        row = json.loads(
            (stage_dir / "repair_trace.jsonl").read_text(
                encoding="utf-8",
            ).splitlines()[-1]
        )
        assert row["accepted"] == []
        assert row["rejected"] == ["data.py"]
        assert row["reject_reason"] == "truncated"

    def test_fallback_preflight_regression_rolls_back(
        self, tmp_path: Path, monkeypatch,
    ) -> None:
        files = _fallback_files()
        stage_dir = tmp_path / "stage-10"
        exp_dir = stage_dir / "experiment"
        stage_dir.mkdir(parents=True)
        exp_dir.mkdir()

        def fake_chat(messages, system=None, max_tokens=32768, **kwargs):  # noqa: ANN001
            return _resp(_GOOD_DATA)

        calls = {"n": 0}

        def fake_validate(*args, **kwargs):  # noqa: ANN002, ANN003
            calls["n"] += 1
            if calls["n"] == 1:
                return []
            return [PreflightIssue(code="symbol_missing", detail="run lost", file="main.py")]

        writes: list[dict] = []
        monkeypatch.setattr(cg, "validate_stage10_candidate", fake_validate)
        monkeypatch.setattr(
            cg, "granted_write_files", lambda *a, **k: writes.append(a),
        )

        updated, accepted = cg._run_deep_repair_targeted_fallback(
            stage_dir=stage_dir,
            exp_dir=exp_dir,
            llm=SimpleNamespace(chat=fake_chat),
            system_prompt="SYS",
            files=files,
            issues=_FALLBACK_ISSUES,
            blueprint=None,
            metric="m",
            round_no=1,
            code_max_tokens=8192,
            grant_attempt=1,
            trigger_reason="project_repair_no_valid_file",
            targets=["data.py"],
        )

        assert accepted == []
        assert updated == files
        assert writes == []
        row = json.loads(
            (stage_dir / "repair_trace.jsonl").read_text(
                encoding="utf-8",
            ).splitlines()[-1]
        )
        assert row["reason"] == "project_repair_no_valid_file"
        assert row["reject_reason"] == "preflight_regression"

    def test_fallback_rollback_flag_disables_targeted_call(
        self, tmp_path: Path, monkeypatch,
    ) -> None:
        monkeypatch.setattr(cg, "PROJECT_REPAIR_FALLBACK_ENABLED", False)
        calls: list[str] = []

        def fake_chat(messages, system=None, max_tokens=32768, **kwargs):  # noqa: ANN001
            calls.append(messages[0]["content"])
            return _resp(_GOOD_DATA)

        files = _fallback_files()
        stage_dir = tmp_path / "stage"
        updated, accepted = cg._run_deep_repair_targeted_fallback(
            stage_dir=stage_dir,
            exp_dir=tmp_path,
            llm=SimpleNamespace(chat=fake_chat),
            system_prompt="SYS",
            files=files,
            issues=_FALLBACK_ISSUES,
            blueprint=None,
            metric="m",
            round_no=1,
            code_max_tokens=8192,
            grant_attempt=1,
            trigger_reason="project_repair_truncated",
            targets=["data.py"],
        )

        assert updated == files
        assert accepted == []
        assert calls == []
        assert not (stage_dir / "repair_trace.jsonl").exists()

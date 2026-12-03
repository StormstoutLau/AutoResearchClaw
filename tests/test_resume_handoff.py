"""P-266: resume handoff derivation, journal reuse and prompt compression."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from researchclaw.config import CodeAgentConfig
from researchclaw.pipeline import attempt_ledger
from researchclaw.pipeline.code_agent import CodeAgent
from researchclaw.pipeline.handoff import (
    HANDOFF_FILENAME,
    build_handoff,
    load_handoff,
    render_resume_brief,
    write_handoff,
)
from researchclaw.pipeline.step_journal import (
    append_step,
    code_version,
    hash_text,
    load_steps,
)
from researchclaw.prompts import PromptManager


class _NoLLM:
    """The resume/compression paths never call the model."""

    def chat(self, *args, **kwargs):  # pragma: no cover - must not run
        raise AssertionError("no LLM call expected")


def _agent(stage_dir: Path, **overrides) -> CodeAgent:
    return CodeAgent(_NoLLM(), PromptManager(), CodeAgentConfig(**overrides), stage_dir)


# ---------------------------------------------------------------------------
# handoff.json
# ---------------------------------------------------------------------------


class TestBuildHandoff:
    def _seed(self, stage_dir: Path) -> None:
        append_step(
            stage_dir,
            step_id="generate_file",
            variant="data.py",
            inputs_digest="d1",
            outputs={"data.py": hash_text("print(1)")},
        )
        append_step(stage_dir, step_id="alignment", variant="dataset_plan")
        (stage_dir / "architecture_spec.yaml").write_text(
            "files:\n"
            "  - name: config.py\n"
            "  - name: data.py\n"
            "  - name: model.py\n",
            encoding="utf-8",
        )
        attempt_ledger.record(
            stage_dir,
            round_no=1,
            phase="hard_validation",
            files=["model.py"],
            issues=["SECRET ERROR TEXT that must never be replayed"],
            outcome="failed",
            truncated=True,
        )

    def test_pending_and_completed_files(self, tmp_path: Path) -> None:
        self._seed(tmp_path)
        doc = build_handoff(
            tmp_path, stage_id="10-code_generation", status="failed",
            artifacts=["codegen_evidence.json"],
        )
        completed = {f for row in doc["completed_steps"] for f in row["files"]}
        assert "data.py" in completed
        assert doc["pending_files"] == ["config.py", "model.py"]
        assert doc["last_completed_step"]["step_id"] == "alignment"
        assert doc["status"] == "failed"
        assert "retry_stage" in doc["next_actions"]

    def test_failed_attempts_carry_no_issue_text(self, tmp_path: Path) -> None:
        self._seed(tmp_path)
        doc = build_handoff(tmp_path, stage_id="10-code_generation", status="failed")
        assert doc["failed_attempts"]
        row = doc["failed_attempts"][0]
        assert set(row) == {"round", "phase", "outcome", "files", "truncated"}
        assert "SECRET" not in json.dumps(doc, ensure_ascii=False)

    def test_write_and_load_round_trip(self, tmp_path: Path) -> None:
        self._seed(tmp_path)
        assert write_handoff(
            tmp_path, stage_id="10-code_generation", status="failed",
        )
        assert (tmp_path / HANDOFF_FILENAME).is_file()
        loaded = load_handoff(tmp_path)
        assert loaded and loaded["stage"] == "10-code_generation"

    def test_missing_handoff_is_none(self, tmp_path: Path) -> None:
        assert load_handoff(tmp_path) is None


class TestResumeBrief:
    def test_brief_contains_facts_only(self, tmp_path: Path) -> None:
        append_step(
            tmp_path,
            step_id="generate_file",
            variant="data.py",
            outputs={"data.py": hash_text("x")},
        )
        (tmp_path / "architecture_spec.yaml").write_text(
            "files:\n  - name: data.py\n  - name: model.py\n", encoding="utf-8",
        )
        attempt_ledger.record(
            tmp_path,
            round_no=2,
            phase="probe",
            files=["model.py"],
            issues=["boom: traceback details"],
            outcome="failed",
        )
        doc = build_handoff(tmp_path, stage_id="10-code_generation", status="failed")
        brief = render_resume_brief(doc)
        assert "RESUME BRIEF" in brief
        assert "data.py" in brief and "model.py" in brief
        assert "probe" in brief
        assert "boom" not in brief and "traceback" not in brief

    def test_empty_handoff_renders_empty(self) -> None:
        assert render_resume_brief(None) == ""
        assert render_resume_brief({}) == ""


# ---------------------------------------------------------------------------
# journal-backed resume
# ---------------------------------------------------------------------------


class TestResumeModule:
    def _seed_done(self, stage_dir: Path, code: str, digest: str) -> None:
        append_step(
            stage_dir,
            step_id="generate_file",
            variant="data.py",
            inputs_digest=digest,
            outputs={"data.py": hash_text(code)},
            code_version_value=code_version(),
            prompt_version="v1",
        )

    def test_hit_reuses_disk_file(self, tmp_path: Path) -> None:
        code = "def build():\n    return 1\n"
        exp = tmp_path / "experiment"
        exp.mkdir()
        (exp / "data.py").write_text(code, encoding="utf-8")
        self._seed_done(tmp_path, code, "d1")
        agent = _agent(tmp_path)
        agent._journal_steps = load_steps(tmp_path)
        agent._journal_version = code_version()
        assert agent._try_resume_module(
            "data.py", inputs_digest="d1", prompt_version="v1",
        ) == code

    def test_miss_on_inputs_prompt_or_disk(self, tmp_path: Path) -> None:
        code = "def build():\n    return 1\n"
        exp = tmp_path / "experiment"
        exp.mkdir()
        (exp / "data.py").write_text(code, encoding="utf-8")
        self._seed_done(tmp_path, code, "d1")
        agent = _agent(tmp_path)
        agent._journal_steps = load_steps(tmp_path)
        agent._journal_version = code_version()
        assert agent._try_resume_module(
            "data.py", inputs_digest="other", prompt_version="v1",
        ) is None
        assert agent._try_resume_module(
            "data.py", inputs_digest="d1", prompt_version="v2",
        ) is None
        (exp / "data.py").write_text("tampered\n", encoding="utf-8")
        assert agent._try_resume_module(
            "data.py", inputs_digest="d1", prompt_version="v1",
        ) is None

    def test_disabled_never_reuses(self, tmp_path: Path) -> None:
        code = "x = 1\n"
        exp = tmp_path / "experiment"
        exp.mkdir()
        (exp / "data.py").write_text(code, encoding="utf-8")
        self._seed_done(tmp_path, code, "d1")
        agent = _agent(tmp_path, resume_from_journal=False)
        agent._journal_steps = load_steps(tmp_path)
        agent._journal_version = code_version()
        assert agent._try_resume_module(
            "data.py", inputs_digest="d1", prompt_version="v1",
        ) is None


# ---------------------------------------------------------------------------
# deterministic prompt compression
# ---------------------------------------------------------------------------


class TestPromptCompression:
    def _build(self, *, dep_block: str, blueprint_text: str):
        return SimpleNamespace(
            system="system",
            user=f"{blueprint_text}\n{dep_block}\n" + "rules " * 50,
            version="v1",
        )

    def test_under_threshold_is_untouched(self, tmp_path: Path, monkeypatch) -> None:
        agent = _agent(tmp_path)
        monkeypatch.setattr(agent, "_prompt_budget_chars", lambda: 10_000)
        sp = self._build(dep_block="small", blueprint_text="blueprint")
        out = agent._fit_module_prompt(
            sp,
            file_name="data.py",
            deps=["config.py"],
            code_memory={},
            build=self._build,
            arch_spec="blueprint",
        )
        assert out.user == sp.user
        assert not (tmp_path / "context_budget.json").exists()

    def test_dependencies_downgraded_to_signatures(
        self, tmp_path: Path, monkeypatch,
    ) -> None:
        agent = _agent(tmp_path)
        monkeypatch.setattr(agent, "_prompt_budget_chars", lambda: 2_000)
        body = "def build():\n" + "    x = 1\n" * 200
        sp = self._build(dep_block=body, blueprint_text="bp " * 200)
        out = agent._fit_module_prompt(
            sp,
            file_name="data.py",
            deps=["config.py"],
            code_memory={"config.py": {"filename": "config.py", "functions": []}},
            build=self._build,
            arch_spec="bp " * 200,
        )
        assert "signatures only" in out.user
        assert len(out.user) < len(sp.user)
        payload = json.loads((tmp_path / "context_budget.json").read_text("utf-8"))
        assert payload["events"][0]["action"].startswith("signatures")

    def test_over_budget_after_compression_raises(
        self, tmp_path: Path, monkeypatch,
    ) -> None:
        agent = _agent(tmp_path)
        monkeypatch.setattr(agent, "_prompt_budget_chars", lambda: 100)
        sp = SimpleNamespace(system="", user="x " * 200, version="v1")
        with pytest.raises(RuntimeError, match="context_overflow"):
            agent._fit_module_prompt(
                sp,
                file_name="data.py",
                deps=[],
                code_memory={},
                build=self._build,
                arch_spec="blueprint " * 20,
            )

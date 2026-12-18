"""P-388 / P-389: Stage 10 generation-time resume gates, file smoke and ladder.

Covers the five T1 implementation units from
``spec/arc-stage10-generation-resume-gates``:

* S-1 — blueprint resume + canonical final journal row
* S-2 — per-file runtime smoke (observe / enforce / off)
* S-3 — capability-aware output budget start + sticky escalation
* S-4 — module resume diagnostics + failure classes
* S-5 — ``codegen_diag.json`` schema v2
"""

from __future__ import annotations

import copy
import json
import logging
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from researchclaw.config import CodeAgentConfig
from researchclaw.llm.limits import (
    BLUEPRINT_START_FLOOR,
    DEFAULT_OUTPUT_TOKENS,
    ModelLimits,
    UNKNOWN_LIMITS,
    ladder_start_for_role,
    output_ladder,
)
from researchclaw.pipeline import code_agent
from researchclaw.pipeline.code_agent import (
    BLUEPRINT_RESUME_ENABLED,
    FILE_GENERATION_FAILURE_CLASSES,
    FILE_SMOKE_GATE,
    LADDER_START_POLICY_ENABLED,
    CodeAgent,
    ModuleExtractionError,
    _blueprint_inputs_digest,
    _latest_blueprint_done,
)
from researchclaw.pipeline.codegen_evidence import declared_symbols
from researchclaw.pipeline.step_journal import (
    append_step,
    code_version,
    hash_text,
    last_done,
    load_steps,
    should_skip,
)


class _PM:
    def sub_prompt(self, name, **kwargs):  # noqa: ANN001, ANN003
        return SimpleNamespace(system="sys", user="prompt", version="test")

    def system(self, name):  # noqa: ANN001
        return "sys"


class _LLM:
    def __init__(self, replies: list[SimpleNamespace]) -> None:
        self.replies = list(replies)
        self.calls: list[dict] = []

    def chat(self, **kwargs):  # noqa: ANN003
        self.calls.append(kwargs)
        idx = min(len(self.calls) - 1, len(self.replies) - 1)
        return self.replies[idx]


class _BoomLLM:
    def __init__(self) -> None:
        self.calls: list[dict] = []

    def chat(self, **kwargs):  # noqa: ANN003
        self.calls.append(kwargs)
        raise AssertionError("LLM must not be called when resuming")


def _agent(
    tmp_path: Path,
    *,
    llm: object | None = None,
    config: CodeAgentConfig | None = None,
) -> CodeAgent:
    return CodeAgent(
        llm=llm,
        prompts=_PM(),
        config=config
        or CodeAgentConfig(
            review_max_rounds=0,
            hard_validation=False,
            exec_fix_max_iterations=0,
        ),
        stage_dir=tmp_path,
    )


def _resp(content: str, *, truncated: bool = False) -> SimpleNamespace:
    return SimpleNamespace(
        content=content,
        truncated=truncated,
        finish_reason="length" if truncated else "stop",
        model="fake",
        total_tokens=0,
    )


def _fenced_yaml(data: dict) -> str:
    text = yaml.safe_dump(data, sort_keys=False, allow_unicode=True)
    return "```yaml\n" + text + "```\n"


def _fenced_python(code: str) -> str:
    return "```python\n" + code + "```\n"


BLUEPRINT = {
    "primary_metric": "auroc",
    "files": [
        {
            "name": "config.py",
            "generation_order": 1,
            "dependencies": [],
            "purpose": "Config",
            "max_lines": 60,
            "required_symbols": ["VALUE"],
        },
        {
            "name": "main.py",
            "generation_order": 2,
            "dependencies": ["config.py"],
            "purpose": "Entry",
            "max_lines": 80,
            "functions": [{"name": "run", "signature": "() -> int"}],
        },
    ],
}

SMOKE_BLUEPRINT = {
    "files": [
        {
            "name": "config.py",
            "generation_order": 1,
            "dependencies": [],
            "required_symbols": ["VALUE"],
        },
        {
            "name": "main.py",
            "generation_order": 2,
            "dependencies": ["config.py"],
            "functions": [{"name": "run", "signature": "() -> int"}],
        },
    ],
}


def _seed_blueprint(
    stage_dir: Path,
    *,
    blueprint: dict | None = None,
    yaml_text: str | None = None,
    topic: str = "topic",
    exp_plan: str = "plan",
    metric: str = "accuracy",
    prompt_version: str = "test",
    variant: str = "final",
) -> str:
    bp = copy.deepcopy(blueprint or BLUEPRINT)
    text = (
        yaml_text
        if yaml_text is not None
        else yaml.safe_dump(bp, sort_keys=False, allow_unicode=True)
    )
    stage_dir.mkdir(parents=True, exist_ok=True)
    (stage_dir / "architecture_spec.yaml").write_text(text, encoding="utf-8")
    append_step(
        stage_dir,
        step_id="blueprint",
        variant=variant,
        status="done",
        inputs_digest=_blueprint_inputs_digest(topic, exp_plan, metric),
        outputs={"architecture_spec.yaml": hash_text(text)},
        prompt_version=prompt_version,
        code_version_value=code_version(),
    )
    return text


def _seed_done_module(
    stage_dir: Path,
    *,
    blueprint: dict,
    file_spec: dict,
    code: str,
    dep_code: str = "(no dependencies yet)",
    prompt_version: str = "test",
) -> str:
    exp = stage_dir / "experiment"
    exp.mkdir(parents=True, exist_ok=True)
    (exp / str(file_spec["name"])).write_text(code, encoding="utf-8")
    file_spec_str = json.dumps(file_spec, indent=2, default=str)
    digest = hash_text(file_spec_str + "\n---\n" + dep_code)
    append_step(
        stage_dir,
        step_id="generate_file",
        variant=str(file_spec["name"]),
        status="done",
        inputs_digest=digest,
        outputs={str(file_spec["name"]): hash_text(code)},
        prompt_version=prompt_version,
        code_version_value=code_version(),
    )
    return digest


# ---------------------------------------------------------------------------
# S-1 blueprint resume + final journal
# ---------------------------------------------------------------------------


class TestBlueprintResume:
    def test_blueprint_resume_hits_when_journal_and_disk_match(
        self, tmp_path: Path,
    ) -> None:
        _seed_blueprint(tmp_path)
        llm = _BoomLLM()
        agent = _agent(tmp_path, llm=llm)

        arch, bp = agent._phase1_blueprint("topic", "plan", "accuracy")

        assert llm.calls == []
        assert bp is not None
        assert [f["name"] for f in bp["files"]] == ["config.py", "main.py"]
        assert agent._codegen_diag["resume"]["blueprint"] == {
            "hit": True,
            "reason": "digest_match",
        }
        assert arch
        # A resume hit does not append a duplicate journal row.
        rows = [s for s in load_steps(tmp_path) if s["step_id"] == "blueprint"]
        assert len(rows) == 1

    def test_blueprint_resume_rejects_digest_mismatch(
        self, tmp_path: Path,
    ) -> None:
        text = yaml.safe_dump(copy.deepcopy(BLUEPRINT), sort_keys=False)
        (tmp_path / "architecture_spec.yaml").write_text(text, encoding="utf-8")
        append_step(
            tmp_path,
            step_id="blueprint",
            variant="final",
            status="done",
            inputs_digest=_blueprint_inputs_digest("topic", "plan", "accuracy"),
            outputs={"architecture_spec.yaml": hash_text("tampered")},
            prompt_version="test",
            code_version_value=code_version(),
        )
        llm = _LLM([_resp(_fenced_yaml(BLUEPRINT))])
        agent = _agent(tmp_path, llm=llm)

        _arch, bp = agent._phase1_blueprint("topic", "plan", "accuracy")

        assert bp is not None
        assert len(llm.calls) >= 1
        assert agent._codegen_diag["resume"]["blueprint"] == {
            "hit": False,
            "reason": "digest_mismatch",
        }

    def test_blueprint_resume_rejects_invalid_yaml(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        cases = [
            "files: [unclosed\n",
            "files:\n  - name: only.py\n    generation_order: 1\n",
        ]
        for idx, bad_yaml in enumerate(cases):
            stage = tmp_path / f"case{idx}"
            _seed_blueprint(stage, yaml_text=bad_yaml)
            llm = _LLM([_resp(_fenced_yaml(BLUEPRINT))])
            agent = _agent(stage, llm=llm)

            _arch, bp = agent._phase1_blueprint("topic", "plan", "accuracy")

            assert bp is not None
            assert len(llm.calls) >= 1
            assert agent._codegen_diag["resume"]["blueprint"] == {
                "hit": False,
                "reason": "invalid_blueprint",
            }

    def test_blueprint_finalize_journal_matches_canonical_disk(
        self, tmp_path: Path,
    ) -> None:
        agent = _agent(tmp_path)
        truncated = _resp(_fenced_yaml(BLUEPRINT), truncated=True)
        agent._chat_with_ladder = lambda *a, **k: (truncated, 65536)  # type: ignore[assignment]
        compact = {
            "files": [
                {"name": "config.py", "generation_order": 1},
                {"name": "main.py", "generation_order": 2},
            ],
        }
        agent._compact_blueprint_retry = lambda *a, **k: (  # type: ignore[assignment]
            compact,
            yaml.safe_dump(compact, sort_keys=False),
        )

        _arch, bp = agent._phase1_blueprint("t", "p", "m")

        assert bp is not None
        rows = [s for s in load_steps(tmp_path) if s["step_id"] == "blueprint"]
        assert [s["variant"] for s in rows] == ["retry", "final"]
        disk_text = (tmp_path / "architecture_spec.yaml").read_text(
            encoding="utf-8",
        )
        assert rows[-1]["outputs"]["architecture_spec.yaml"] == hash_text(
            disk_text,
        )
        json_twin = json.loads(
            (tmp_path / "architecture_spec.json").read_text(encoding="utf-8"),
        )
        assert [f["name"] for f in json_twin["files"]] == [
            "config.py",
            "main.py",
        ]

    def test_blueprint_resume_disabled_keeps_old_path(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setattr(code_agent, "BLUEPRINT_RESUME_ENABLED", False)
        _seed_blueprint(tmp_path)
        llm = _LLM([_resp(_fenced_yaml(BLUEPRINT))])
        agent = _agent(tmp_path, llm=llm)

        _arch, bp = agent._phase1_blueprint("topic", "plan", "accuracy")

        assert bp is not None
        assert llm.calls
        assert agent._codegen_diag["resume"]["blueprint"] == {
            "hit": False,
            "reason": "disabled",
        }

    def test_latest_blueprint_done_scans_any_variant(self) -> None:
        steps = [
            {
                "step_id": "blueprint",
                "variant": "first",
                "status": "done",
                "truncated": False,
                "outputs": {"architecture_spec.yaml": "sha256:a"},
            },
            {
                "step_id": "blueprint",
                "variant": "retry",
                "status": "done",
                "truncated": False,
                "outputs": {"architecture_spec.yaml": "sha256:b"},
            },
            {
                "step_id": "blueprint",
                "variant": "final",
                "status": "done",
                "truncated": False,
                "outputs": {"architecture_spec.yaml": "sha256:c"},
            },
            {
                "step_id": "blueprint",
                "variant": "failed",
                "status": "failed",
                "truncated": False,
                "outputs": {"architecture_spec.yaml": "sha256:d"},
            },
            {
                "step_id": "blueprint",
                "variant": "trunc",
                "status": "done",
                "truncated": True,
                "outputs": {"architecture_spec.yaml": "sha256:e"},
            },
            {
                "step_id": "blueprint",
                "variant": "empty",
                "status": "done",
                "truncated": False,
                "outputs": {},
            },
            {
                "step_id": "other",
                "variant": "x",
                "status": "done",
                "truncated": False,
                "outputs": {"x": "y"},
            },
        ]

        found = _latest_blueprint_done(steps)

        assert found is not None
        assert found["variant"] == "final"
        assert found["outputs"]["architecture_spec.yaml"] == "sha256:c"


# ---------------------------------------------------------------------------
# S-5 codegen_diag.json schema v2
# ---------------------------------------------------------------------------


class TestCodegenDiagV2:
    def test_codegen_diag_written_on_happy_path_schema_v2(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setattr(code_agent, "FILE_SMOKE_GATE", "off")
        agent = _agent(tmp_path)
        code = "def run():\n    return 1\n"
        agent._chat = lambda system, user, max_tokens=8192, extra_body=None: (  # type: ignore[assignment]
            _resp(_fenced_python(code))
        )

        files = agent._phase2_sequential_generate(
            "t", "p", "m", "", "",
            {"files": [{"name": "main.py", "generation_order": 1}]},
        )

        assert "main.py" in files
        path = tmp_path / "codegen_diag.json"
        assert path.is_file()
        diag = json.loads(path.read_text(encoding="utf-8"))
        assert diag["schema_version"] == 2
        assert "phase_timings" in diag
        assert diag["phase_timings"]["phase2_sec"] >= 0
        assert "main.py" in diag["phase_timings"]["per_file"]
        assert isinstance(diag["ladder_history"], list) and diag["ladder_history"]
        assert diag["ladder_history"][0]["role"] == "codegen"
        assert isinstance(diag["resume"], dict)
        assert "files" in diag["resume"]
        assert isinstance(diag["file_sizes"], list)
        assert any(
            entry.get("file") == "main.py" and entry.get("actual_lines") == 2
            for entry in diag["file_sizes"]
        )
        assert "syntax_hoist" not in diag
        assert "syntax_repairs" not in diag
        assert "module_failures" not in diag

    def test_codegen_diag_contains_no_code_body(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setattr(code_agent, "FILE_SMOKE_GATE", "off")
        agent = _agent(tmp_path)
        marker = "TOP_SECRET_CODE_BODY_MARKER_388"
        prose_marker = "MODEL_REPLY_TEXT_MARKER_388"
        code = (
            f"# {prose_marker}\n"
            f"{marker} = 123\n"
            "def run():\n"
            f"    return {marker}\n"
        )
        agent._chat = lambda system, user, max_tokens=8192, extra_body=None: (  # type: ignore[assignment]
            _resp(_fenced_python(code))
        )

        agent._phase2_sequential_generate(
            "t", "p", "m", "", "",
            {"files": [{"name": "main.py", "generation_order": 1}]},
        )

        raw = (tmp_path / "codegen_diag.json").read_text(encoding="utf-8")
        assert marker not in raw
        assert prose_marker not in raw

    def test_codegen_diag_best_effort_write_failure(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        monkeypatch.setattr(code_agent, "FILE_SMOKE_GATE", "off")
        agent = _agent(tmp_path)
        orig_write_text = Path.write_text

        def flaky_write_text(self, data, *args, **kwargs):  # noqa: ANN001
            if self.name == "codegen_diag.json.tmp":
                raise OSError("disk full")
            return orig_write_text(self, data, *args, **kwargs)

        monkeypatch.setattr(Path, "write_text", flaky_write_text)
        agent._chat = lambda system, user, max_tokens=8192, extra_body=None: (  # type: ignore[assignment]
            _resp(_fenced_python("def run():\n    return 1\n"))
        )

        with caplog.at_level(
            logging.WARNING, logger="researchclaw.pipeline.code_agent",
        ):
            files = agent._phase2_sequential_generate(
                "t", "p", "m", "", "",
                {"files": [{"name": "main.py", "generation_order": 1}]},
            )

        assert "main.py" in files
        assert not (tmp_path / "codegen_diag.json").exists()
        assert any(
            "codegen diagnostics" in record.getMessage()
            for record in caplog.records
        )


# ---------------------------------------------------------------------------
# S-3 capability-aware output budget start
# ---------------------------------------------------------------------------


class TestLadderStartPolicy:
    def test_ladder_start_for_role_blueprint_known_cap(self) -> None:
        limits = ModelLimits(1_048_576, 65_536, 8_192, source="endpoint")

        assert BLUEPRINT_START_FLOOR == 32_768
        assert ladder_start_for_role("blueprint", limits) == 32_768
        assert (
            ladder_start_for_role(
                "blueprint", limits, sticky_floor=65_536,
            )
            == 65_536
        )

    def test_ladder_start_for_role_unknown_limits_keeps_default(self) -> None:
        assert DEFAULT_OUTPUT_TOKENS == 8_192
        assert ladder_start_for_role("blueprint", UNKNOWN_LIMITS) == 8_192
        assert ladder_start_for_role("blueprint", None) == 8_192
        fallback = ModelLimits(0, 32_768, 8_192, source="fallback")
        assert ladder_start_for_role("blueprint", fallback) == 8_192
        default_source = ModelLimits(1_048_576, 65_536, 8_192)
        assert ladder_start_for_role("blueprint", default_source) == 8_192
        assert output_ladder(UNKNOWN_LIMITS) == [8_192, 32_768]

    def test_ladder_start_never_exceeds_cap(self) -> None:
        for cap, default in [(16_384, 8_192), (8_192, 8_192), (4_096, 8_192)]:
            limits = ModelLimits(1_048_576, cap, default, source="endpoint")
            combos = [
                ("blueprint", 0, 0),
                ("blueprint", 0, 10**6),
                ("codegen", 10**6, 0),
                ("codegen", 1_000, 0),
                ("repair", 10**6, 0),
                ("generic", 0, 10**6),
            ]
            for role, est, sticky in combos:
                start = ladder_start_for_role(
                    role,
                    limits,
                    est_output_tokens=est,
                    sticky_floor=sticky,
                )
                assert 0 < start <= cap
                assert start >= min(default, cap)

        zero_cap = ModelLimits(0, 0, 8_192, source="endpoint")
        assert ladder_start_for_role("blueprint", zero_cap) == 32_768
        assert (
            ladder_start_for_role(
                "blueprint", zero_cap, sticky_floor=999_999,
            )
            == 32_768
        )

    def test_ladder_sticky_escalation_after_truncation(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        limits = ModelLimits(1_048_576, 65_536, 8_192, source="endpoint")
        agent = _agent(tmp_path, llm=SimpleNamespace(limits=limits))
        seen: list[int] = []

        def fake_chat(system, user, max_tokens=8192, extra_body=None):  # noqa: ANN001
            seen.append(max_tokens)
            if len(seen) == 1:
                return _resp("partial", truncated=True)
            return _resp("ok")

        monkeypatch.setattr(agent, "_chat", fake_chat)
        start = ladder_start_for_role("blueprint", limits)
        _resp_obj, budget = agent._chat_with_ladder(
            "s", "u", start=start, label="Blueprint", role="blueprint",
        )

        assert seen == [32_768, 65_536]
        assert budget == 65_536
        assert agent._ladder_sticky["blueprint"] == 65_536
        history = agent._codegen_diag["ladder_history"][-1]
        assert history["label"] == "Blueprint"
        assert history["role"] == "blueprint"
        assert history["start"] == 32_768
        assert history["rungs"] == [32_768, 65_536]
        assert history["budget"] == 65_536
        assert history["truncated_count"] == 1
        assert history["calls"] == 2
        assert history["elapsed_sec"] >= 0

        next_start = ladder_start_for_role(
            "blueprint",
            limits,
            sticky_floor=agent._ladder_sticky["blueprint"],
        )
        assert next_start == 65_536 <= limits.max_output_tokens
        seen.clear()
        agent._chat_with_ladder(
            "s", "u", start=next_start, label="Blueprint2", role="blueprint",
        )
        assert seen == [65_536]

    def test_ladder_policy_disabled_keeps_default(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        limits = ModelLimits(1_048_576, 65_536, 8_192, source="endpoint")
        monkeypatch.setattr(code_agent, "LADDER_START_POLICY_ENABLED", False)
        seen: list[int] = []
        agent = _agent(tmp_path, llm=SimpleNamespace(limits=limits))
        agent._chat = lambda system, user, max_tokens=8192, extra_body=None: (  # type: ignore[assignment]
            seen.append(max_tokens) or _resp(_fenced_yaml(BLUEPRINT))
        )

        _arch, bp = agent._phase1_blueprint("topic", "plan", "accuracy")

        assert bp is not None
        assert seen == [8_192]

        captured: dict[str, object] = {}

        def fake_ladder(
            system, user, *, start=DEFAULT_OUTPUT_TOKENS,
            extra_body=None, label="response", role="generic",
        ):
            captured["start"] = start
            captured["role"] = role
            return _resp(_fenced_python("def run():\n    return 1\n")), start

        agent2 = _agent(tmp_path / "p2", llm=SimpleNamespace(limits=limits))
        agent2._chat_with_ladder = fake_ladder  # type: ignore[assignment]
        agent2._phase2_sequential_generate(
            "t", "p", "m", "", "",
            {
                "files": [{
                    "name": "main.py",
                    "generation_order": 1,
                    "max_lines": 400,
                }],
            },
        )
        assert captured == {"start": 8_192, "role": "codegen"}

        # Policy enabled: known endpoint starts blueprint at the floor and
        # codegen from the estimated file size.
        monkeypatch.setattr(code_agent, "LADDER_START_POLICY_ENABLED", True)
        seen_on: list[int] = []
        agent3 = _agent(tmp_path / "p3", llm=SimpleNamespace(limits=limits))
        agent3._chat = lambda system, user, max_tokens=8192, extra_body=None: (  # type: ignore[assignment]
            seen_on.append(max_tokens) or _resp(_fenced_yaml(BLUEPRINT))
        )
        agent3._phase1_blueprint("topic", "plan", "accuracy")
        assert seen_on == [32_768]

        captured3: dict[str, object] = {}

        def fake_ladder3(
            system, user, *, start=DEFAULT_OUTPUT_TOKENS,
            extra_body=None, label="response", role="generic",
        ):
            captured3["start"] = start
            captured3["role"] = role
            return _resp(_fenced_python("def run():\n    return 1\n")), start

        agent4 = _agent(tmp_path / "p4", llm=SimpleNamespace(limits=limits))
        agent4._chat_with_ladder = fake_ladder3  # type: ignore[assignment]
        agent4._phase2_sequential_generate(
            "t", "p", "m", "", "",
            {
                "files": [{
                    "name": "main.py",
                    "generation_order": 1,
                    "max_lines": 400,
                }],
            },
        )
        assert captured3["role"] == "codegen"
        assert 8_192 < int(captured3["start"]) <= 65_536


# ---------------------------------------------------------------------------
# S-2 per-file runtime smoke
# ---------------------------------------------------------------------------


class TestFileSmoke:
    def test_file_smoke_pass_with_deps_importable(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setattr(code_agent, "FILE_SMOKE_GATE", "observe")
        agent = _agent(tmp_path)
        code = "from config import VALUE\n\ndef run():\n    return VALUE\n"

        result = agent._file_smoke_check(
            "main.py",
            code,
            generated_files={"config.py": "VALUE = 1\n"},
            blueprint=SMOKE_BLUEPRINT,
        )

        assert result.status == "pass"
        assert declared_symbols(SMOKE_BLUEPRINT, "main.py") == ["run"]
        assert result.elapsed_sec <= code_agent.FILE_SMOKE_TIMEOUT_SEC
        assert not (tmp_path / "experiment").exists()
        assert agent._codegen_diag["file_smoke"][-1]["status"] == "pass"

    def test_file_smoke_deferred_when_dependency_not_generated(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setattr(code_agent, "FILE_SMOKE_GATE", "observe")

        def must_not_spawn(*args, **kwargs):  # noqa: ANN002, ANN003
            raise AssertionError("subprocess must not run before dependencies")

        monkeypatch.setattr(code_agent.subprocess, "run", must_not_spawn)
        agent = _agent(tmp_path)

        result = agent._file_smoke_check(
            "main.py",
            "from config import VALUE\n\ndef run():\n    return VALUE\n",
            generated_files={},
            blueprint=SMOKE_BLUEPRINT,
        )

        assert result.status == "deferred"
        assert result.detail == "dependency_not_generated"

    def test_file_smoke_deferred_on_missing_external_library(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setattr(code_agent, "FILE_SMOKE_GATE", "observe")
        agent = _agent(tmp_path)
        blueprint = {
            "files": [{
                "name": "main.py",
                "generation_order": 1,
                "dependencies": [],
            }],
        }
        code = (
            "import totally_missing_external_pkg_388\n\n"
            "def run():\n    return 1\n"
        )

        result = agent._file_smoke_check(
            "main.py", code, generated_files={}, blueprint=blueprint,
        )

        assert result.status == "deferred"
        assert "totally_missing_external_pkg_388" in result.detail
        assert len(result.detail) <= 200
        assert not (tmp_path / "module_failures.jsonl").exists()

    def test_file_smoke_fail_on_generated_import_error(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setattr(code_agent, "FILE_SMOKE_GATE", "observe")
        agent = _agent(tmp_path)
        blueprint = {
            "files": [{
                "name": "main.py",
                "generation_order": 1,
                "dependencies": [],
                "functions": [{"name": "run", "signature": "() -> int"}],
            }],
        }
        marker = "TOP_SECRET_SMOKE_CODE_MARKER_388"
        code = (
            f"# {marker}\n"
            "RUNTIME_BOOM = UNDEFINED_NAME_388\n\n"
            "def run():\n    return RUNTIME_BOOM\n"
        )

        result = agent._file_smoke_check(
            "main.py", code, generated_files={}, blueprint=blueprint,
        )

        assert result.status == "fail"
        rows = [
            json.loads(line)
            for line in (tmp_path / "module_failures.jsonl")
            .read_text(encoding="utf-8")
            .splitlines()
            if line.strip()
        ]
        assert len(rows) == 1
        row = rows[0]
        assert {"file", "reason", "detail", "elapsed_sec"} <= set(row)
        assert row["file"] == "main.py"
        assert row["reason"] == "file_smoke_failed"
        assert row["failure_class"] == "file_smoke_failed"
        assert marker not in (tmp_path / "module_failures.jsonl").read_text(
            encoding="utf-8",
        )

        missing_symbol = agent._file_smoke_check(
            "main.py",
            "def other():\n    return 1\n",
            generated_files={},
            blueprint=blueprint,
        )
        assert missing_symbol.status == "fail"
        assert "run" in missing_symbol.detail

    def test_file_smoke_observe_does_not_fail_generation(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setattr(code_agent, "FILE_SMOKE_GATE", "observe")
        agent = _agent(tmp_path)
        agent._chat = lambda system, user, max_tokens=8192, extra_body=None: (  # type: ignore[assignment]
            _resp(_fenced_python(
                "BOOM = UNDEFINED_OBSERVE_388\n\ndef run():\n    return 1\n",
            ))
        )

        files = agent._phase2_sequential_generate(
            "t", "p", "m", "", "",
            {"files": [{"name": "main.py", "generation_order": 1}]},
        )

        assert "main.py" in files
        smoke = agent._codegen_diag["file_smoke"]
        assert smoke and smoke[-1]["status"] == "fail"
        diag = json.loads(
            (tmp_path / "codegen_diag.json").read_text(encoding="utf-8"),
        )
        assert diag["file_smoke"][-1]["status"] == "fail"
        rows = [
            json.loads(line)
            for line in (tmp_path / "module_failures.jsonl")
            .read_text(encoding="utf-8")
            .splitlines()
            if line.strip()
        ]
        assert rows and rows[-1]["reason"] == "file_smoke_failed"
        rows_steps = [
            s for s in load_steps(tmp_path)
            if s["step_id"] == "generate_file" and s["variant"] == "main.py"
        ]
        assert rows_steps and rows_steps[-1]["status"] == "done"

    def test_file_smoke_enforce_raises_and_off_skips(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        blueprint = {
            "files": [{
                "name": "main.py",
                "generation_order": 1,
                "dependencies": [],
            }],
        }
        monkeypatch.setattr(code_agent, "FILE_SMOKE_GATE", "enforce")
        agent = _agent(tmp_path / "enforce")

        with pytest.raises(ModuleExtractionError) as excinfo:
            agent._file_smoke_check(
                "main.py",
                "BOOM = UNDEFINED_ENFORCE_388\n",
                generated_files={},
                blueprint=blueprint,
            )

        assert excinfo.value.reason == "file_smoke_failed"
        assert excinfo.value.exit_class == "hard_contract"
        assert agent._codegen_diag["file_smoke"][-1]["status"] == "fail"

        monkeypatch.setattr(code_agent, "FILE_SMOKE_GATE", "off")

        def must_not_spawn(*args, **kwargs):  # noqa: ANN002, ANN003
            raise AssertionError("subprocess must not run when gate is off")

        monkeypatch.setattr(code_agent.subprocess, "run", must_not_spawn)
        off_agent = _agent(tmp_path / "off")
        result = off_agent._file_smoke_check(
            "main.py",
            "BOOM = UNDEFINED_OFF_388\n",
            generated_files={},
            blueprint=blueprint,
        )

        assert result.status == "skipped"

    def test_file_smoke_timeout_falls_back_to_deferred(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        import subprocess

        monkeypatch.setattr(code_agent, "FILE_SMOKE_GATE", "observe")
        blueprint = {
            "files": [{
                "name": "main.py",
                "generation_order": 1,
                "dependencies": [],
            }],
        }

        def timeout_run(*args, **kwargs):  # noqa: ANN002, ANN003
            raise subprocess.TimeoutExpired(cmd="python", timeout=1)

        monkeypatch.setattr(code_agent.subprocess, "run", timeout_run)
        agent = _agent(tmp_path)

        result = agent._file_smoke_check(
            "main.py",
            "def run():\n    return 1\n",
            generated_files={},
            blueprint=blueprint,
        )

        assert result.status == "deferred"
        assert result.detail == "timeout"


# ---------------------------------------------------------------------------
# S-4 module resume diagnostics + failure classes
# ---------------------------------------------------------------------------


class TestModuleResumeDiagnostics:
    def test_module_resume_records_hit_and_failure_class(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setattr(code_agent, "SYNTAX_REPAIR_ROUNDS", 0)
        blueprint = {
            "files": [
                {"name": "config.py", "generation_order": 1, "dependencies": []},
                {
                    "name": "main.py",
                    "generation_order": 2,
                    "dependencies": ["config.py"],
                },
            ],
        }
        _seed_done_module(
            tmp_path,
            blueprint=blueprint,
            file_spec=blueprint["files"][0],
            code="VALUE = 1\n",
        )
        agent = _agent(tmp_path)
        agent._chat = lambda system, user, max_tokens=8192, extra_body=None: (  # type: ignore[assignment]
            _resp(_fenced_python("def broken(:\n    pass\n"))
        )

        with pytest.raises(ModuleExtractionError) as excinfo:
            agent._phase2_sequential_generate(
                "t", "p", "m", "", "", blueprint,
            )

        assert excinfo.value.file_name == "main.py"
        assert excinfo.value.reason == "syntax_error"
        by_file = {
            entry["file"]: entry
            for entry in agent._codegen_diag["resume"]["files"]
        }
        assert by_file["config.py"] == {
            "file": "config.py",
            "hit": True,
            "reason": "digest_match",
        }
        assert by_file["main.py"]["hit"] is False
        assert by_file["main.py"]["reason"]

        rows = [
            json.loads(line)
            for line in (tmp_path / "module_failures.jsonl")
            .read_text(encoding="utf-8")
            .splitlines()
            if line.strip()
        ]
        main_row = next(r for r in rows if r["file"] == "main.py")
        assert main_row["failure_class"] in FILE_GENERATION_FAILURE_CLASSES
        assert main_row["failure_class"] == "syntax_error"

        diag = json.loads(
            (tmp_path / "codegen_diag.json").read_text(encoding="utf-8"),
        )
        assert {e["file"] for e in diag["resume"]["files"]} == {
            "config.py",
            "main.py",
        }
        assert diag["module_failures"][0]["failure_class"] == "syntax_error"

    def test_failed_module_not_reused(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setattr(code_agent, "FILE_SMOKE_GATE", "off")
        blueprint = {
            "files": [{"name": "main.py", "generation_order": 1}],
        }
        exp = tmp_path / "experiment"
        exp.mkdir()
        old_code = "OLD = 1\n"
        (exp / "main.py").write_text(old_code, encoding="utf-8")
        file_spec_str = json.dumps(
            blueprint["files"][0], indent=2, default=str,
        )
        digest = hash_text(file_spec_str + "\n---\n(no dependencies yet)")
        append_step(
            tmp_path,
            step_id="generate_file",
            variant="main.py",
            status="failed",
            inputs_digest=digest,
            outputs={"main.py": hash_text(old_code)},
            prompt_version="test",
            code_version_value=code_version(),
        )
        assert last_done(load_steps(tmp_path), "generate_file", "main.py") is None
        agent = _agent(tmp_path)
        agent._journal_steps = load_steps(tmp_path)
        agent._journal_version = code_version()
        assert agent._try_resume_module(
            "main.py", inputs_digest=digest, prompt_version="test",
        ) is None
        agent._chat = lambda system, user, max_tokens=8192, extra_body=None: (  # type: ignore[assignment]
            _resp(_fenced_python("NEW = 2\n"))
        )

        files = agent._phase2_sequential_generate(
            "t", "p", "m", "", "", blueprint,
        )

        assert "NEW" in files["main.py"]
        assert "OLD" not in files["main.py"]
        assert agent._codegen_diag["resume"]["files"][0]["hit"] is False

        failed_row = {
            "step_id": "generate_file",
            "variant": "main.py",
            "status": "failed",
            "outputs": {"main.py": hash_text(old_code)},
        }
        assert should_skip(
            failed_row,
            inputs_digest=digest,
            files_on_disk={"main.py": hash_text(old_code)},
        ) is False

    def test_resume_from_journal_false_disables_all(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setattr(code_agent, "FILE_SMOKE_GATE", "off")
        config = CodeAgentConfig(
            review_max_rounds=0,
            hard_validation=False,
            exec_fix_max_iterations=0,
            resume_from_journal=False,
        )
        _seed_blueprint(tmp_path)
        llm = _LLM([_resp(_fenced_yaml(BLUEPRINT))])
        agent = _agent(tmp_path, llm=llm, config=config)

        _arch, bp = agent._phase1_blueprint("topic", "plan", "accuracy")

        assert bp is not None
        assert llm.calls
        assert agent._codegen_diag["resume"]["blueprint"] == {
            "hit": False,
            "reason": "disabled",
        }

        mod_dir = tmp_path / "modules"
        blueprint = {
            "files": [{"name": "main.py", "generation_order": 1}],
        }
        _seed_done_module(
            mod_dir,
            blueprint=blueprint,
            file_spec=blueprint["files"][0],
            code="OLD = 1\n",
        )
        mod_agent = _agent(mod_dir, config=config)
        mod_agent._chat = lambda system, user, max_tokens=8192, extra_body=None: (  # type: ignore[assignment]
            _resp(_fenced_python("NEW = 2\n"))
        )

        files = mod_agent._phase2_sequential_generate(
            "t", "p", "m", "", "", blueprint,
        )

        assert "NEW" in files["main.py"]
        entry = mod_agent._codegen_diag["resume"]["files"][0]
        assert entry == {
            "file": "main.py",
            "hit": False,
            "reason": "disabled",
        }

    def test_stage_attempt_journal_continuity_fixture(
        self, tmp_path: Path,
    ) -> None:
        from researchclaw.runtime.attempt import (
            AttemptRecord,
            attempts_dir,
            write_attempt,
        )

        run_dir = tmp_path / "run"
        stage_dir = run_dir / "stage-10"
        stage_dir.mkdir(parents=True)
        assert attempts_dir(run_dir, 10) != stage_dir
        write_attempt(
            run_dir,
            AttemptRecord(
                stage=10,
                stage_name="code_generation",
                attempt=1,
                started_at="t0",
                ended_at="t1",
                exit_class="hard_contract",
                exit_code=4,
            ),
        )
        first = _agent(stage_dir, llm=_LLM([_resp(_fenced_yaml(BLUEPRINT))]))
        _arch, bp1 = first._phase1_blueprint("topic", "plan", "accuracy")
        assert bp1 is not None

        # The stage retry reuses the same stage-10 directory, so steps.jsonl
        # (not attempts/stage-10/attempt-N.json) is the shared journal.
        second = _agent(stage_dir, llm=_BoomLLM())
        _arch2, bp2 = second._phase1_blueprint("topic", "plan", "accuracy")
        assert bp2 is not None
        assert second._codegen_diag["resume"]["blueprint"]["hit"] is True
        assert (stage_dir / "steps.jsonl").is_file()
        assert not (stage_dir / "attempt-1.json").exists()
        assert (run_dir / "attempts" / "stage-10" / "attempt-1.json").is_file()

    def test_repair_calls_record_ladder_history(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setattr(code_agent, "FILE_SMOKE_GATE", "off")
        agent = _agent(tmp_path)
        module_calls: list[int] = []
        repair_calls: list[int] = []

        def _chat(system, user, max_tokens=8192, extra_body=None):  # noqa: ANN001
            if "SYNTAX ERROR" in user:
                repair_calls.append(max_tokens)
                return _resp(_fenced_python("def run():\n    return 1\n"))
            module_calls.append(max_tokens)
            return _resp(_fenced_python("def run(:\n    return 1\n"))

        agent._chat = _chat  # type: ignore[assignment]
        files = agent._phase2_sequential_generate(
            "t", "p", "m", "", "",
            {"files": [{"name": "main.py", "generation_order": 1}]},
        )

        assert "main.py" in files
        assert len(module_calls) == 1
        assert repair_calls == [8192]
        history = [
            entry
            for entry in agent._codegen_diag["ladder_history"]
            if entry.get("role") == "repair"
        ]
        assert len(history) == 1
        entry = history[0]
        assert {
            "label", "role", "start", "rungs", "budget",
            "truncated_count", "calls", "elapsed_sec",
        } <= set(entry)
        assert entry["start"] == 8192
        assert entry["rungs"] == [8192]
        assert entry["budget"] == 8192
        assert entry["truncated_count"] == 0
        assert entry["calls"] == 1

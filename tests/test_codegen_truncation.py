"""P-178: Stage 10 truncation handling and entrypoint gate."""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from researchclaw.config import CodeAgentConfig
from researchclaw.experiment.validator import validate_syntax
from researchclaw.pipeline._helpers import (
    _close_unterminated_fence,
    _extract_code_block,
    _extract_multi_file_blocks,
    _strip_leading_filename_line,
)
from researchclaw.pipeline.code_agent import CodeAgent
from researchclaw.pipeline.stage_impls import _code_generation
from researchclaw.pipeline.stage_impls._code_generation import (
    _accept_ablation_repair,
    _entrypoint_issues,
    _extract_valid_repair_files,
    _is_parseable,
    _merge_repair_files,
    _request_repair_response,
    _valid_single_file,
)

CONFIG_ONLY_MAIN = '''"""Configuration for the experiment."""

N_SAMPLES = 2400
SEEDS = [0, 1, 2]
WINDOW = 80
'''

RUNNABLE_MAIN = '''import numpy as np


def run() -> None:
    score = float(np.mean([1.0, 2.0]))
    print(f"METRIC_DEF: accuracy | direction=higher | desc=mean score")
    print(f"accuracy: {score:.6f}")
    print('METRICS_JSON: {"metric": "accuracy", "value": 1.5, "n_eval": 1, '
          '"per_condition": {"main": 1.5}, "source": "measured", '
          '"aggregation": "mean"}')


if __name__ == "__main__":
    run()
'''


def _resp(content: str, *, truncated: bool = False) -> SimpleNamespace:
    return SimpleNamespace(
        content=content,
        truncated=truncated,
        finish_reason="length" if truncated else "stop",
        total_tokens=0,
    )


class _FakePM:
    def sub_prompt(self, name, **kwargs):  # noqa: ANN001
        return SimpleNamespace(system="", user="")

    def for_stage(self, *args, **kwargs):  # noqa: ANN002, ANN003
        return SimpleNamespace(system="", user="", json_mode=False, max_tokens=8192)

    def system(self, name):  # noqa: ANN001
        return ""


class TestTolerantFences:
    def test_close_unterminated_fence(self) -> None:
        assert _close_unterminated_fence("```python\nprint(1)").endswith("```")
        closed = "```python\nprint(1)\n```"
        assert _close_unterminated_fence(closed) == closed

    def test_single_block_without_closing_fence(self) -> None:
        assert _extract_code_block("```python\nprint(1)") == "print(1)"

    def test_multi_file_without_closing_fence(self) -> None:
        content = (
            "```filename:a.py\nx = 1\n```\n"
            "```filename:b.py\ny = 2\n"
        )
        files = _extract_multi_file_blocks(content)
        assert set(files) == {"main.py", "b.py"}
        assert files["b.py"] == "y = 2"


class TestBlueprintFence:
    def test_parse_blueprint_strips_unclosed_fence(self, tmp_path: Path) -> None:
        agent = CodeAgent(
            llm=None,
            prompts=_FakePM(),
            config=CodeAgentConfig(review_max_rounds=0, exec_fix_max_iterations=0),
            stage_dir=tmp_path,
        )
        text = (
            "```yaml\n"
            "files:\n"
            "  - name: a.py\n"
            "    generation_order: 1\n"
            "  - name: b.py\n"
            "    generation_order: 2\n"
        )
        blueprint = agent._parse_blueprint(text)
        assert blueprint is not None
        assert len(blueprint["files"]) == 2

    def test_blueprint_retries_when_truncated(self, tmp_path: Path) -> None:
        agent = CodeAgent(
            llm=None,
            prompts=_FakePM(),
            config=CodeAgentConfig(review_max_rounds=0, exec_fix_max_iterations=0),
            stage_dir=tmp_path,
        )
        calls: list[int] = []
        valid = (
            "```yaml\n"
            "files:\n"
            "  - name: a.py\n"
            "    generation_order: 1\n"
            "  - name: b.py\n"
            "    generation_order: 2\n"
            "```\n"
        )

        def fake_chat(system, user, max_tokens=8192):  # noqa: ANN001
            calls.append(max_tokens)
            if len(calls) == 1:
                return _resp("```yaml\nfiles:\n  - name: a.py\n", truncated=True)
            return _resp(valid)

        agent._chat = fake_chat  # type: ignore[assignment]
        _arch, blueprint = agent._phase1_blueprint("topic", "plan", "accuracy")
        # P-314: the escalation is followed by one compact-blueprint retry.
        assert calls == [8192, 32768, 32768]
        assert agent._codegen_diag.get("blueprint_compact_retry") == "applied"
        assert blueprint is not None
        assert len(blueprint["files"]) == 2


class TestEntrypointGate:
    def test_config_only_main_is_rejected(self) -> None:
        issues = _entrypoint_issues(CONFIG_ONLY_MAIN)
        assert issues
        assert any("__main__" in item for item in issues)
        assert any("METRIC_DEF" in item for item in issues)

    def test_runnable_main_passes(self) -> None:
        assert _entrypoint_issues(RUNNABLE_MAIN) == []

    def test_empty_main_is_rejected(self) -> None:
        assert _entrypoint_issues("") != []


class TestReviewGuard:
    def _agent(self, tmp_path: Path, cfg: CodeAgentConfig) -> CodeAgent:
        return CodeAgent(
            llm=None,
            prompts=_FakePM(),
            config=cfg,
            stage_dir=tmp_path,
            sandbox_factory=None,
        )

    def test_review_skipped_when_no_files(self, tmp_path: Path) -> None:
        cfg = CodeAgentConfig(
            architecture_planning=False,
            sequential_generation=False,
            hard_validation=False,
            review_max_rounds=2,
            exec_fix_max_iterations=0,
        )
        agent = self._agent(tmp_path, cfg)
        agent._phase2_generate_and_fix = lambda *a, **k: {}  # type: ignore[assignment]

        def boom(*args, **kwargs):  # noqa: ANN002, ANN003
            raise AssertionError("review must not run on empty files")

        agent._phase4_review = boom  # type: ignore[assignment]
        result = agent.generate(topic="t", exp_plan="p", metric="m", pkg_hint="")
        assert result.files == {}
        assert result.review_rounds == 0

    def test_review_changes_are_revalidated(self, tmp_path: Path) -> None:
        cfg = CodeAgentConfig(
            architecture_planning=False,
            sequential_generation=False,
            hard_validation=True,
            review_max_rounds=1,
            exec_fix_max_iterations=1,
        )
        agent = self._agent(tmp_path, cfg)
        agent._phase2_generate_and_fix = lambda *a, **k: {"main.py": "old"}  # type: ignore[assignment]
        agent._phase4_review = lambda files, *a, **k: ({"main.py": "new"}, 1)  # type: ignore[assignment]
        seen: list[str] = []

        def fake_validate(files, *args, **kwargs):  # noqa: ANN001, ANN002, ANN003
            seen.append(files["main.py"])
            return files

        agent._hard_validate_and_repair = fake_validate  # type: ignore[assignment]
        agent._exec_fix_loop = lambda files: files  # type: ignore[assignment]
        agent.generate(topic="t", exp_plan="p", metric="m", pkg_hint="")
        assert seen[-1] == "new"


class TestRepairMerge:
    """B-28: repair/review-fix must not drop untouched files or truncated code."""

    def test_partial_repair_preserves_untouched_files(self) -> None:
        original = {
            "main.py": "print('old')\n",
            "data.py": "X = 1\n",
            "config.py": "Y = 2\n",
        }
        merged = _merge_repair_files(original, {"main.py": "print('new')\n"})
        assert merged["main.py"] == "print('new')\n"
        assert merged["data.py"] == "X = 1\n"
        assert merged["config.py"] == "Y = 2\n"
        assert original["main.py"] == "print('old')\n"

    def test_truncated_or_invalid_files_are_rejected(self) -> None:
        content = (
            "```filename:main.py\n"
            "def run():\n"
            "    print('METRIC_DEF: acc | direction=higher | desc=ok')\n"
            "    print('acc: 1.0')\n"
            "\n"
            "if __name__ == '__main__':\n"
            "    run()\n"
            "```\n"
            "```filename:data.py\n"
            "def broken(:\n"
            "```\n"
            "```filename:unknown.py\n"
            "Z = 3\n"
            "```\n"
        )
        accepted = _extract_valid_repair_files(
            content, {"main.py", "data.py"},
        )
        assert set(accepted) == {"main.py"}

    def test_unterminated_fragment_is_rejected(self) -> None:
        accepted = _extract_valid_repair_files(
            "```filename:main.py\nx = \"cor", {"main.py"},
        )
        assert accepted == {}

    def test_truncated_repair_continues_instead_of_resending(
        self, monkeypatch,
    ) -> None:
        """P-300: a truncated reply is continued, not re-requested."""
        calls: list[int] = []

        def fake_chat(llm, system, user, **kwargs):  # noqa: ANN001, ANN002, ANN003
            calls.append(int(kwargs["max_tokens"]))
            return _resp(
                "```filename:main.py\nprint(1)\n", truncated=True,
            )

        def fake_continuation(llm, system, prompt, partial, **kwargs):  # noqa: ANN001, ANN002, ANN003
            calls.append(int(kwargs["max_tokens"]))
            assert "print(1)" in partial
            return _resp("```\n")

        monkeypatch.setattr(_code_generation, "_chat_with_prompt", fake_chat)
        monkeypatch.setattr(
            _code_generation, "_chat_continuation", fake_continuation,
        )
        resp = _request_repair_response(
            object(), "", "", max_tokens=8192,
        )
        assert calls == [8192, 32768]
        assert not resp.truncated
        assert "print(1)" in resp.content


class TestBlockedReportCounts:
    """The BLOCKED report must print the repairs that actually ran."""

    def test_reports_performed_repairs_not_the_limit(self) -> None:
        report = _code_generation._blocked_validation_report(
            {"data.py": 2}, 5, ["File data.py: repair aborted after 2 unusable responses"],
        )
        assert "after 2 repair attempt(s)" in report
        assert "limit 5/file" in report
        assert "- data.py: 2" in report
        assert "after 5 repairs" not in report

    def test_sums_across_files(self) -> None:
        report = _code_generation._blocked_validation_report(
            {"a.py": 1, "b.py": 3}, 5, [],
        )
        assert "after 4 repair attempt(s)" in report
        assert "- a.py: 1" in report and "- b.py: 3" in report

    def test_no_repairs_at_all_is_reported_as_zero(self) -> None:
        report = _code_generation._blocked_validation_report({}, 5, ["boom"])
        assert "after 0 repair attempt(s)" in report
        assert "- boom" in report


class TestDeepRepairCounts:
    """P-220: a repair that adds warnings must not report a negative count."""

    def test_reduction_is_counted(self) -> None:
        before = ["[a.py] Variable 'x' ... UnboundLocalError", "clean warning"]
        after = ["clean warning"]
        assert _code_generation._deep_repair_counts(before, after) == (1, 0)

    def test_increase_is_clamped_to_zero(self) -> None:
        before = ["[a.py] UnboundLocalError risk"]
        after = [
            "[a.py] UnboundLocalError risk",
            "[b.py] copy-paste ablation detected",
            "[c.py] shadows stdlib/pip",
        ]
        fixed, remaining = _code_generation._deep_repair_counts(before, after)
        assert fixed == 0
        assert remaining == 3

    def test_non_critical_warnings_do_not_count(self) -> None:
        before = ["[a.py] very long function"]
        after = ["[a.py] very long function", "[b.py] deeply nested"]
        assert _code_generation._deep_repair_counts(before, after) == (0, 0)


class TestAblationRepairGuard:
    """P-267: a partial ablation reply must never overwrite complete files."""

    def _files(self) -> dict[str, str]:
        return {
            "main.py": RUNNABLE_MAIN,
            "data.py": "def get_dataset():\n    return [1, 2, 3]\n",
            "methods.py": "def baseline():\n    return 0\n",
        }

    def _blueprint(self) -> dict:
        return {
            "files": [
                {
                    "name": "data.py",
                    "generation_order": 1,
                    "functions": ["get_dataset"],
                },
            ],
        }

    def test_truncated_reply_is_rejected_whole(self) -> None:
        content = (
            "```filename:main.py\n"
            "import numpy as np\n"
            "```\n"
            "```filename:data.py\n"
            "try:\n"
            "    import pandas as pd\n"
            "except Exception:\n"
            "    pd ="
        )
        assert _accept_ablation_repair(
            content, files=self._files(), blueprint=self._blueprint(),
            truncated=True,
        ) == {}

    def test_partial_reply_merges_without_dropping_files(self) -> None:
        content = "```filename:methods.py\ndef baseline():\n    return 1\n```\n"
        accepted = _accept_ablation_repair(
            content, files=self._files(), blueprint=self._blueprint(),
            truncated=False,
        )
        merged = _merge_repair_files(self._files(), accepted)
        assert set(accepted) == {"methods.py"}
        assert set(merged) == {"main.py", "data.py", "methods.py"}
        assert merged["data.py"].startswith("def get_dataset")

    def test_syntax_invalid_reply_is_rejected(self) -> None:
        content = "```filename:data.py\ndef broken(:\n```\n"
        assert _accept_ablation_repair(
            content, files=self._files(), blueprint=self._blueprint(),
            truncated=False,
        ) == {}

    def test_symbol_loss_is_rejected(self) -> None:
        content = "```filename:data.py\ndef other():\n    return 1\n```\n"
        assert _accept_ablation_repair(
            content, files=self._files(), blueprint=self._blueprint(),
            truncated=False,
        ) == {}


class TestFilenameEcho:
    """P-268: a model-echoed filename must not reach the compiler."""

    def test_bare_filename_line_is_stripped(self) -> None:
        code = "data.py\ndef get_dataset():\n    return 1\n"
        assert _strip_leading_filename_line(code, "data.py").startswith(
            "def get_dataset"
        )

    def test_comment_marker_is_stripped(self) -> None:
        for first in ("# filename: data.py", "# file: data.py", "filename:data.py"):
            code = f"{first}\nX = 1\n"
            assert _strip_leading_filename_line(code, "data.py").strip() == "X = 1"

    def test_real_code_is_untouched(self) -> None:
        code = "from __future__ import annotations\n\nX = 1\n"
        assert _strip_leading_filename_line(code, "data.py") == code

    def test_multi_file_blocks_strip_echo(self) -> None:
        content = (
            "```filename:main.py\n"
            "def run():\n"
            "    return 1\n"
            "```\n"
            "```filename:data.py\n"
            "data.py\n"
            "from __future__ import annotations\n"
            "def get_dataset():\n"
            "    return 1\n"
            "```\n"
        )
        blocks = _extract_multi_file_blocks(content)
        assert blocks["data.py"].startswith("from __future__")
        assert "data.py\n" not in blocks["data.py"]

    def test_single_file_extraction_strips_echo(self) -> None:
        content = (
            "```python\n"
            "adjoint_monitors.py\n"
            "from __future__ import annotations\n"
            "def score():\n"
            "    return 1\n"
            "```\n"
        )
        code = CodeAgent._extract_single_file_code(content, "adjoint_monitors.py")
        assert code.startswith("from __future__")


class TestCompileGate:
    """P-268: compile() catches what ast.parse accepts."""

    MISPLACED_FUTURE = "x.py\nfrom __future__ import annotations\nX = 1\n"

    def test_ast_accepts_but_compile_rejects(self) -> None:
        import ast

        ast.parse(self.MISPLACED_FUTURE)  # must not raise
        assert not _is_parseable(self.MISPLACED_FUTURE, "x.py")
        assert not _valid_single_file("x.py", self.MISPLACED_FUTURE)

    def test_validate_syntax_reports_it(self) -> None:
        result = validate_syntax(self.MISPLACED_FUTURE)
        assert not result.ok
        assert any(issue.category == "syntax" for issue in result.issues)

    def test_valid_code_still_passes(self) -> None:
        assert _is_parseable("from __future__ import annotations\nX = 1\n", "x.py")
        assert validate_syntax("X = 1\n").ok

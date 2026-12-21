"""P-321: entrypoint recovery against stale memory and silent handlers.

p318 reported `main.py missing __main__ guard` while the file on disk had a
guard; the entrypoint repair targeted the stale in-memory copy and never saw
the two silent exception handlers that actually violated the contract.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from researchclaw.pipeline.entrypoint_contract import (
    annotate_silent_handlers,
    entrypoint_issues,
    strip_entrypoint_marker,
)
from researchclaw.pipeline.stage_impls import _code_generation
from researchclaw.pipeline.stage_impls._code_generation import _ensure_entrypoint
from researchclaw.prompts import PromptManager

METRICS_JSON_LINE = (
    "    print('METRICS_JSON: {\"metric\": \"accuracy\", \"value\": 0.5, "
    "\"n_eval\": 1, \"per_condition\": {\"main\": 0.5}, "
    "\"source\": \"measured\", \"aggregation\": \"mean\"}')\n"
)

RUNNABLE_MAIN = (
    "import numpy as np\n"
    "\n"
    "\n"
    "def run() -> None:\n"
    "    score = float(np.mean([1.0, 2.0]))\n"
    "    print('METRIC_DEF: accuracy | direction=higher | desc=score')\n"
    "    print(f'accuracy: {score:.6f}')\n"
    + METRICS_JSON_LINE
    + "\n"
    "\n"
    "if __name__ == '__main__':\n"
    "    run()\n"
)

NO_GUARD_MAIN = (
    "import numpy as np\n"
    "\n"
    "def run() -> None:\n"
    "    print(np.mean([1.0, 2.0]))\n"
)

SILENT_MAIN = (
    "import numpy as np\n"
    "\n"
    "\n"
    "def run() -> None:\n"
    "    try:\n"
    "        score = float(np.mean([1.0, 2.0]))\n"
    "    except Exception:\n"
    "        pass\n"
    "    print('METRIC_DEF: accuracy | direction=higher | desc=score')\n"
    "    print(f'accuracy: {score:.6f}')\n"
    + METRICS_JSON_LINE
    + "\n"
    "\n"
    "if __name__ == '__main__':\n"
    "    run()\n"
)

SILENT_INLINE_MAIN = (
    "import numpy as np\n"
    "\n"
    "\n"
    "def run() -> None:\n"
    "    try:\n"
    "        score = float(np.mean([1.0, 2.0]))\n"
    "    except Exception: pass\n"
    "    print('METRIC_DEF: accuracy | direction=higher | desc=score')\n"
    "    print(f'accuracy: {score:.6f}')\n"
    + METRICS_JSON_LINE
    + "\n"
    "\n"
    "if __name__ == '__main__':\n"
    "    run()\n"
)


class _FakeLLM:
    def __init__(self, responses: list[str]) -> None:
        self.responses = list(responses)
        self.calls: list[dict] = []

    def chat(self, messages, **kwargs):  # noqa: ANN001, ANN003
        self.calls.append({"messages": messages, **kwargs})
        idx = min(len(self.calls) - 1, len(self.responses) - 1)
        return SimpleNamespace(
            content=self.responses[idx],
            truncated=False,
            finish_reason="stop",
            total_tokens=0,
        )


def _fenced(code: str) -> str:
    return f"```python\n{code}```\n"


class TestSilentHandlerAnnotation:
    def test_multiline_handler_gets_warn_line(self) -> None:
        out = annotate_silent_handlers(SILENT_MAIN)

        assert out is not None
        assert "WARN: suppressed exception" in out
        assert entrypoint_issues(out) == []

    def test_inline_handler_is_split_and_annotated(self) -> None:
        out = annotate_silent_handlers(SILENT_INLINE_MAIN)

        assert out is not None
        assert "except Exception:\n" in out
        assert "WARN: suppressed exception" in out
        assert entrypoint_issues(out) == []

    def test_clean_code_is_unchanged(self) -> None:
        assert annotate_silent_handlers(RUNNABLE_MAIN) is None

    def test_unparseable_code_is_unchanged(self) -> None:
        assert annotate_silent_handlers("def broken(:\n") is None


class TestEntrypointMarker:
    def test_strips_colon_marker(self) -> None:
        assert strip_entrypoint_marker("main.py:\nimport os\n") == "import os"

    def test_strips_filename_marker(self) -> None:
        assert strip_entrypoint_marker("filename: main.py\nx = 1\n") == "x = 1"

    def test_keeps_real_code(self) -> None:
        assert strip_entrypoint_marker("import os\n") == "import os\n"


class TestEnsureEntrypointRecovery:
    def test_adopts_clean_disk_copy_over_stale_memory(
        self, tmp_path: Path,
    ) -> None:
        exp_dir = tmp_path / "experiment"
        exp_dir.mkdir()
        (exp_dir / "main.py").write_text(RUNNABLE_MAIN, encoding="utf-8")
        files = {"main.py": NO_GUARD_MAIN, "config.py": "X = 1\n"}

        out = _ensure_entrypoint(
            files,
            llm=None,
            pm=PromptManager(),
            topic="t",
            metric="accuracy",
            exp_dir=exp_dir,
        )

        assert out["main.py"] == RUNNABLE_MAIN
        assert entrypoint_issues(out["main.py"]) == []

    def test_adopts_disk_copy_and_annotates_silent_handlers(
        self, tmp_path: Path,
    ) -> None:
        exp_dir = tmp_path / "experiment"
        exp_dir.mkdir()
        (exp_dir / "main.py").write_text(SILENT_MAIN, encoding="utf-8")
        blocker = "def run(seed):\n    return seed\n"
        files = {"main.py": blocker, "config.py": "X = 1\n"}

        out = _ensure_entrypoint(
            files,
            llm=None,
            pm=PromptManager(),
            topic="t",
            metric="accuracy",
            exp_dir=exp_dir,
        )

        assert entrypoint_issues(out["main.py"]) == []
        assert "WARN: suppressed exception" in out["main.py"]
        assert (exp_dir / "main.py").read_text(encoding="utf-8") == out["main.py"]

    def test_does_not_adopt_a_worse_disk_copy(self, tmp_path: Path) -> None:
        exp_dir = tmp_path / "experiment"
        exp_dir.mkdir()
        (exp_dir / "main.py").write_text(NO_GUARD_MAIN, encoding="utf-8")
        files = {"main.py": SILENT_MAIN}

        out = _ensure_entrypoint(
            files,
            llm=None,
            pm=PromptManager(),
            topic="t",
            metric="accuracy",
            exp_dir=exp_dir,
        )

        assert entrypoint_issues(out["main.py"]) == []
        assert "WARN: suppressed exception" in out["main.py"]


class TestGenerateEntrypoint:
    def test_colon_marker_reply_is_accepted(self) -> None:
        reply = "```python\nmain.py:\n" + RUNNABLE_MAIN + "```\n"
        llm = _FakeLLM([reply])

        code = _code_generation._generate_entrypoint(
            llm, PromptManager(), topic="t", metric="accuracy",
            files={"config.py": "X = 1\n"},
        )

        assert entrypoint_issues(code) == []
        assert not code.startswith("main.py:")
        assert len(llm.calls) == 1

    def test_first_attempt_receives_current_issues(self) -> None:
        llm = _FakeLLM([_fenced(RUNNABLE_MAIN)])
        files = {"main.py": "def run(seed):\n    return seed\n"}

        code = _code_generation._generate_entrypoint(
            llm, PromptManager(), topic="t", metric="accuracy", files=files,
        )

        assert entrypoint_issues(code) == []
        prompt = llm.calls[0]["messages"][0]["content"]
        assert "previous attempt" in prompt
        assert "__main__" in prompt

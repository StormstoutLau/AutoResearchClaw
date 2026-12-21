"""P-326: rejected entrypoint candidates must feed their reasons back once.

p323 generated a complete ``main.py`` that called ``run_evaluation(cfg=...)``
while ``evaluate.py`` accepted only ``config``.  The cross-file call-site check
refused the candidate *after* generation, so the retry prompt never carried the
rejection reason and the model could not target the actual defect.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from researchclaw.pipeline.entrypoint_contract import entrypoint_issues
from researchclaw.pipeline.stage_impls._code_generation import _ensure_entrypoint
from researchclaw.prompts import PromptManager

EVALUATE_PY = """
def run_evaluation(config):
    return 0.5
"""

BAD_CALL_MAIN = '''import evaluate


def run() -> None:
    print("METRIC_DEF: accuracy | direction=higher | desc=check")
    score = evaluate.run_evaluation(cfg={"seed": 0})
    print(f"accuracy: {score:.6f}")
    print('METRICS_JSON: {"metric": "accuracy", "value": 0.5, "n_eval": 1, '
          '"per_condition": {"main": 0.5}, "source": "measured", '
          '"aggregation": "mean"}')


if __name__ == "__main__":
    run()
'''

FIXED_CALL_MAIN = '''import evaluate


def run() -> None:
    print("METRIC_DEF: accuracy | direction=higher | desc=check")
    score = evaluate.run_evaluation(config={"seed": 0})
    print(f"accuracy: {score:.6f}")
    print('METRICS_JSON: {"metric": "accuracy", "value": 0.5, "n_eval": 1, '
          '"per_condition": {"main": 0.5}, "source": "measured", '
          '"aggregation": "mean"}')


if __name__ == "__main__":
    run()
'''

BLOCKER_MAIN = "def run(seed):\n    return seed\n"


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


def _files() -> dict[str, str]:
    return {"main.py": BLOCKER_MAIN, "evaluate.py": EVALUATE_PY}


def test_rejected_candidate_reasons_reach_the_retry(tmp_path: Path) -> None:
    llm = _FakeLLM([_fenced(BAD_CALL_MAIN), _fenced(FIXED_CALL_MAIN)])

    out = _ensure_entrypoint(
        _files(),
        llm=llm,
        pm=PromptManager(),
        topic="t",
        metric="accuracy",
        exp_dir=tmp_path / "experiment",
    )

    assert entrypoint_issues(out["main.py"]) == []
    assert "config=" in out["main.py"]
    assert len(llm.calls) == 2

    retry_prompt = llm.calls[1]["messages"][0]["content"]
    assert "unknown keyword" in retry_prompt
    assert "cfg" in retry_prompt


def test_failed_retry_falls_back_to_deterministic_recovery(
    tmp_path: Path,
) -> None:
    llm = _FakeLLM([_fenced(BAD_CALL_MAIN), _fenced(BAD_CALL_MAIN)])
    files = _files()
    files["models.py"] = "def run():\n    return 0.5\n"

    out = _ensure_entrypoint(
        files,
        llm=llm,
        pm=PromptManager(),
        topic="t",
        metric="accuracy",
        exp_dir=tmp_path / "experiment",
    )

    assert "_impl" in out["main.py"]
    assert "models" in out["main.py"]
    assert len(llm.calls) == 2


def test_accepted_candidate_does_not_spend_a_retry(tmp_path: Path) -> None:
    llm = _FakeLLM([_fenced(FIXED_CALL_MAIN)])

    out = _ensure_entrypoint(
        _files(),
        llm=llm,
        pm=PromptManager(),
        topic="t",
        metric="accuracy",
        exp_dir=tmp_path / "experiment",
    )

    assert entrypoint_issues(out["main.py"]) == []
    assert "config=" in out["main.py"]
    assert len(llm.calls) == 1

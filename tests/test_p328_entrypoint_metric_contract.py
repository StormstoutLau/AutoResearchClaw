"""P-328: catch ``METRIC_DEF`` name mismatches at the entrypoint write gate.

p327's ``main.py`` printed ``METRIC_DEF: condition monitor seed ...`` while the
blueprint declared ``primary_metric``.  The basic entrypoint contract only
checked that the marker exists, so the candidate was written and the evidence
gate failed the whole stage with ``metric_mismatch`` after 3853s.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from researchclaw.pipeline.stage_impls._code_generation import (
    _ensure_entrypoint,
    _new_contract_issues,
)
from researchclaw.prompts import PromptManager

WRONG_METRIC_MAIN = '''def run() -> None:
    print("METRIC_DEF: condition monitor seed")
    print("condition: 0.5")
    print('METRICS_JSON: {"metric": "primary_metric", "value": 0.5, '
          '"n_eval": 1, "per_condition": {"main": 0.5}, '
          '"source": "measured", "aggregation": "mean"}')


if __name__ == "__main__":
    run()
'''

FIXED_METRIC_MAIN = '''def run() -> None:
    print("METRIC_DEF: primary_metric | direction=higher | desc=check")
    print("primary_metric: 0.5")
    print('METRICS_JSON: {"metric": "primary_metric", "value": 0.5, '
          '"n_eval": 1, "per_condition": {"main": 0.5}, '
          '"source": "measured", "aggregation": "mean"}')


if __name__ == "__main__":
    run()
'''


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


def _ensure(
    files: dict[str, str], llm: _FakeLLM, tmp_path: Path,
) -> dict[str, str]:
    return _ensure_entrypoint(
        files,
        llm=llm,
        pm=PromptManager(),
        topic="t",
        metric="primary_metric",
        exp_dir=tmp_path / "experiment",
    )


def test_wrong_metric_is_repaired_before_write(tmp_path: Path) -> None:
    llm = _FakeLLM([_fenced(FIXED_METRIC_MAIN)])

    out = _ensure({"main.py": WRONG_METRIC_MAIN}, llm, tmp_path)

    assert "METRIC_DEF: primary_metric" in out["main.py"]
    assert len(llm.calls) == 1


def test_retry_receives_the_metric_mismatch_reason(tmp_path: Path) -> None:
    llm = _FakeLLM([_fenced(WRONG_METRIC_MAIN), _fenced(FIXED_METRIC_MAIN)])

    out = _ensure({"main.py": WRONG_METRIC_MAIN}, llm, tmp_path)

    assert "METRIC_DEF: primary_metric" in out["main.py"]
    assert len(llm.calls) == 2
    retry_prompt = llm.calls[1]["messages"][0]["content"]
    assert "METRIC_DEF" in retry_prompt
    assert "primary_metric" in retry_prompt
    assert "condition" in retry_prompt


def test_matching_metric_does_not_spend_a_generation(tmp_path: Path) -> None:
    llm = _FakeLLM([])

    out = _ensure({"main.py": FIXED_METRIC_MAIN}, llm, tmp_path)

    assert out["main.py"] == FIXED_METRIC_MAIN
    assert llm.calls == []


def test_new_contract_issues_only_reports_introduced_mismatch() -> None:
    before = {"main.py": FIXED_METRIC_MAIN}
    after = {"main.py": WRONG_METRIC_MAIN}

    problems = _new_contract_issues(before, after, None, "primary_metric")

    # P-343: the parser keeps the full printed name (it used to stop at the
    # first space and report only "condition").
    assert any(
        "METRIC_DEF names 'condition monitor seed'" in problem
        for problem in problems
    )
    assert _new_contract_issues(after, before, None, "primary_metric") == []

"""P-327: call sites that omit required positional arguments.

p323's ``main.py`` called ``build_monitor_inputs()`` while the definition
required ``dataset, model, config``.  ``call_site_issues`` only flagged too many
arguments or unknown keywords, so the candidate passed the write gate and failed
at the integration probe after the repair budget was spent.
"""

from __future__ import annotations

from researchclaw.pipeline.codegen_evidence import call_site_issues
from researchclaw.pipeline.stage_impls._code_generation import _new_contract_issues

METHODS_PY = "def build_monitor_inputs(dataset, model, config):\n    return {}\n"


def _files(call: str) -> dict[str, str]:
    return {
        "methods.py": METHODS_PY,
        "main.py": f"from methods import build_monitor_inputs\n\n{call}\n",
    }


def test_reports_all_missing_required_arguments() -> None:
    issues = call_site_issues(_files("build_monitor_inputs()"))

    assert len(issues) == 1
    assert "missing required argument(s) dataset, model, config" in issues[0]
    assert "methods.py" in issues[0]


def test_reports_only_unsupplied_arguments() -> None:
    issues = call_site_issues(_files("build_monitor_inputs(dataset, config=cfg)"))

    assert len(issues) == 1
    assert "missing required argument(s) model" in issues[0]


def test_accepts_keyword_and_mixed_supply() -> None:
    assert call_site_issues(
        _files("build_monitor_inputs(dataset=d, model=m, config=c)")
    ) == []
    assert call_site_issues(
        _files("build_monitor_inputs(d, model=m, config=c)")
    ) == []


def test_defaults_are_optional() -> None:
    files = {
        "methods.py": "def f(a, b=1):\n    return a\n",
        "main.py": "from methods import f\n\nf(a=1)\n",
    }

    assert call_site_issues(files) == []


def test_starred_and_kwargs_calls_are_skipped() -> None:
    assert call_site_issues(_files("build_monitor_inputs(*args)")) == []
    assert call_site_issues(_files("build_monitor_inputs(**kwargs)")) == []


def test_new_contract_issues_reports_the_missing_argument() -> None:
    before = {"main.py": "X = 1\n", "methods.py": METHODS_PY}
    after = {
        "main.py": "from methods import build_monitor_inputs\n\nbuild_monitor_inputs()\n",
        "methods.py": METHODS_PY,
    }

    problems = _new_contract_issues(before, after, None)

    assert any(
        problem.startswith("[call_site]") and "missing required" in problem
        for problem in problems
    )

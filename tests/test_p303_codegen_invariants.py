"""P-303: deterministic repair first, entrypoint invariant, call-site contract."""

from __future__ import annotations

from researchclaw.pipeline.code_agent import CodeAgent
from researchclaw.pipeline.codegen_evidence import call_site_issues

_VALID_MAIN = (
    'METRIC_DEF = "accuracy"\n'
    "\n"
    "def main():\n"
    "    print(METRIC_DEF)\n"
    "\n"
    'if __name__ == "__main__":\n'
    "    main()\n"
)


def test_call_site_flags_too_many_positional_arguments() -> None:
    files = {
        "data.py": "def inject(returns, labels, rng, config):\n    return returns\n",
        "main.py": "from data import inject\n\ninject(1, 2, 3, 4, 5)\n",
    }

    issues = call_site_issues(files)

    assert any("5 positional" in issue for issue in issues)
    assert any("data.py" in issue for issue in issues)


def test_call_site_accepts_valid_and_variadic() -> None:
    files = {
        "data.py": (
            "def exact(a, b):\n    return a\n\n"
            "def variadic(a, *rest, **kwargs):\n    return a\n"
        ),
        "main.py": (
            "from data import exact, variadic\n\n"
            "exact(1, 2)\n"
            "variadic(1, 2, 3, extra=4)\n"
            "variadic(*[1, 2], **{'kw': 3})\n"
        ),
    }

    assert call_site_issues(files) == []


def test_call_site_flags_unknown_keyword() -> None:
    files = {
        "data.py": "def build(size, seed):\n    return size\n",
        "main.py": "from data import build\n\nbuild(size=1, epochs=2)\n",
    }

    issues = call_site_issues(files)

    assert any("epochs" in issue for issue in issues)


def test_deterministic_fix_runs_before_model_repair() -> None:
    agent = object.__new__(CodeAgent)
    files = {
        "m.py": (
            "def run(x):\n"
            "    if x:\n"
            "        y = 1\n"
            "    return y\n"
        )
    }

    applied = agent._apply_deterministic_fixes(
        files, ["[m.py] 'y' may be UnboundLocalError"]
    )

    assert applied >= 1
    assert "y = None" in files["m.py"]
    assert CodeAgent._parses(files["m.py"]) is True


def test_deterministic_fix_handles_line_numbered_rows() -> None:
    """P-304: scoping rows carry a line number (``[models.py:26]``)."""
    agent = object.__new__(CodeAgent)
    files = {
        "models.py": (
            "def f(c):\n"
            "    if c:\n"
            "        x = 1\n"
            "    return x\n"
        )
    }

    applied = agent._apply_deterministic_fixes(
        files,
        ["[models.py:26] Variable 'x' is assigned only inside an if-branch"],
    )

    assert applied >= 1
    assert "x = None" in files["models.py"]


def test_review_edit_cannot_drop_entrypoint_contract() -> None:
    agent = object.__new__(CodeAgent)
    agent._log_event = lambda *args, **kwargs: None
    before = {"main.py": _VALID_MAIN}
    after = {"main.py": "def helper():\n    return 1\n", "data.py": "X = 1\n"}

    protected = agent._protect_entrypoint(before, after)

    assert protected["main.py"] == _VALID_MAIN
    assert protected["data.py"] == "X = 1\n"

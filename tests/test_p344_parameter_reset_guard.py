"""P-344: a parameter must never be pre-seeded with ``None`` by the codemod.

B station ``g7-baseline-p343`` (2026-12-09) failed Stage 10 because
``auto_fix_unbound_locals`` treated a function parameter as an unbound local
and inserted ``X = None`` at the top of ``fit_calibration``.  A keyword
argument binds to the parameter (not to ``**kwargs``), so the reset made the
fallback unreachable and every monitor raised ``ValueError``.
"""

from __future__ import annotations

from researchclaw.experiment.validator import (
    auto_fix_unbound_locals,
    check_parameter_resets,
    check_variable_scoping,
    deep_validate_files,
    fix_parameter_resets,
)

# The exact shape generated on the B station: a bound parameter with a
# ``kwargs`` fallback, which is legal and works.
PARAM_FALLBACK = (
    "def fit_calibration(self, X=None, **kwargs):\n"
    "    if X is None:\n"
    '        X = kwargs.get("X")\n'
    "    if X is None:\n"
    '        raise ValueError("fit_calibration requires X.")\n'
    "    return X\n"
)

# The codemod output that broke p343: the parameter is clobbered at entry.
PARAM_RESET = (
    "def fit_calibration(self, X=None, **kwargs):\n"
    "    X = None\n"
    "    if X is None:\n"
    '        X = kwargs.get("X")\n'
    "    if X is None:\n"
    '        raise ValueError("fit_calibration requires X.")\n'
    "    return X\n"
)


def test_scoping_does_not_flag_parameter_fallback():
    """A parameter is always bound, so the fallback is not UnboundLocalError."""
    assert check_variable_scoping(PARAM_FALLBACK, "methods.py") == []


def test_auto_fix_does_not_clobber_parameter():
    fixed, n_fixes = auto_fix_unbound_locals(PARAM_FALLBACK)

    assert n_fixes == 0
    assert fixed == PARAM_FALLBACK
    assert "    X = None\n" not in fixed


def test_check_parameter_resets_flags_entry_reset():
    warnings = check_parameter_resets(PARAM_RESET, "methods.py")

    assert len(warnings) == 1
    assert "X" in warnings[0]
    assert "parameter_reset_none" in warnings[0]


def test_fix_parameter_resets_removes_entry_reset_and_restores_call():
    fixed, n_fixes = fix_parameter_resets(PARAM_RESET)

    assert n_fixes == 1
    assert "    X = None\n" not in fixed
    namespace: dict = {}
    exec(fixed, namespace)  # noqa: S102 - deliberate fixture execution
    dummy = object()
    assert namespace["fit_calibration"](dummy, X=[1, 2, 3]) == [1, 2, 3]


def test_fix_parameter_resets_keeps_local_initialisation():
    code = (
        "def f(flag):\n"
        "    result = None\n"
        "    if flag:\n"
        "        result = 1\n"
        "    return result\n"
    )

    fixed, n_fixes = fix_parameter_resets(code)

    assert n_fixes == 0
    assert fixed == code
    assert "result = None" in fixed


def test_fix_parameter_resets_skips_function_with_only_reset():
    code = "def f(x=None):\n    x = None\n"

    fixed, n_fixes = fix_parameter_resets(code)

    assert n_fixes == 0
    assert fixed == code


def test_deep_validate_files_reports_parameter_reset():
    warnings = deep_validate_files({"methods.py": PARAM_RESET})

    assert any("parameter_reset_none" in w for w in warnings)


def test_hard_validate_classifies_parameter_reset_as_critical():
    from researchclaw.pipeline.code_agent import CodeAgent

    critical, _warnings = CodeAgent._hard_validate(None, {"methods.py": PARAM_RESET})

    assert any("parameter_reset_none" in issue for issue in critical)

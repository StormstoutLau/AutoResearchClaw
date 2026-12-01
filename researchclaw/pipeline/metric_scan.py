"""Static silent-failure scan for generated entrypoints (P-247 / W2).

``main.py`` in the P-240 product wrapped metric computation in ``_try`` and
returned ``0.0`` when the experiment crashed.  The evidence gate only checked
that ``METRIC_DEF`` was printed, so the run looked successful.  This scan
rejects metric-computation exception handlers that silently return a constant
or swallow the error.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass

# Handlers whose entire body is one of these are suspicious.  A broad handler
# (bare ``except`` / ``Exception``) that only passes is a hard finding: the
# metric is then implicitly ``None``.  Narrow handlers (e.g. ``ImportError``)
# stay warnings because they may guard an optional import.  Returning 0/0.0/
# None from any handler is a hard finding: it fabricates a metric value.
HARD_RETURNS = (0, 0.0, None)
BROAD_EXCEPTIONS = frozenset({"Exception", "BaseException"})


def _is_broad_handler(node: ast.ExceptHandler) -> bool:
    """True for bare ``except:`` and catch-all exception types."""
    if node.type is None:
        return True
    return ast.unparse(node.type) in BROAD_EXCEPTIONS


@dataclass(frozen=True)
class ScanFinding:
    line: int
    code: str
    severity: str
    detail: str


def _return_constant(node: ast.AST):
    if isinstance(node, ast.Return) and isinstance(node.value, ast.Constant):
        return node.value.value
    return "not-a-constant"


def scan_source(code: str) -> list[ScanFinding]:
    """Return silent-failure findings for *code* (never raises)."""
    try:
        tree = ast.parse(str(code or ""))
    except SyntaxError:
        return []
    findings: list[ScanFinding] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.ExceptHandler):
            continue
        body = list(node.body)
        if not body:
            continue
        # Only inspect handlers that do nothing but pass or return a constant.
        if len(body) != 1:
            continue
        stmt = body[0]
        if isinstance(stmt, ast.Pass):
            broad = _is_broad_handler(node)
            findings.append(ScanFinding(
                getattr(node, "lineno", 0),
                "silent_except_pass",
                "fail" if broad else "warn",
                (
                    "broad exception handler only passes; metric failures "
                    "are hidden"
                )
                if broad
                else "narrow exception handler only passes; may guard an "
                "optional import",
            ))
            continue
        value = _return_constant(stmt)
        if value == "not-a-constant":
            continue
        if value is None or (
            isinstance(value, (int, float))
            and not isinstance(value, bool)
            and value == 0
        ):
            findings.append(ScanFinding(
                getattr(node, "lineno", 0),
                "silent_fallback_return",
                "fail",
                f"exception handler returns constant {value!r}; metric may be fabricated",
            ))
    return findings


def has_hard_findings(findings: list[ScanFinding]) -> bool:
    return any(f.severity == "fail" for f in findings)

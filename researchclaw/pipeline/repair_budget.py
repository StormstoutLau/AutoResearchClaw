"""Repair budget, progress predicate and function slices (P-283).

The hard-validation loop used to retry until a fixed attempt count even when
the number of critical issues never dropped.  ``RepairBudget`` adds the two
missing stop conditions (no progress, wall clock), and ``function_slice``
keeps repair prompts proportional to the issue instead of resending whole
files.
"""
from __future__ import annotations

import ast
import json
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

DEFAULT_NO_PROGRESS_ROUNDS = 2
_IDENT_CALL_RE = re.compile(r"\b([A-Za-z_][A-Za-z0-9_]*)\s*\(")
# ``[data.py:3] ...`` — line numbers shift as repairs insert or delete lines,
# so they are stripped before comparing critical signatures.
_LINE_REF_RE = re.compile(r":\d+(?=[\]\s])")


@dataclass
class RepairBudget:
    no_progress_rounds: int = DEFAULT_NO_PROGRESS_ROUNDS
    max_seconds: float = 0.0
    started_at: float = field(default_factory=time.monotonic)
    last_count: int | None = None
    last_key: tuple[str, ...] | None = None
    stalled: int = 0
    rounds: list[dict[str, Any]] = field(default_factory=list)

    def observe(
        self,
        critical_count: int,
        *,
        signatures: Iterable[str] | None = None,
        attempt: int = 0,
        prompt_chars: int = 0,
        response_chars: int = 0,
    ) -> str | None:
        """Record one round; return a stop reason or ``None``.

        Progress is "fewer critical issues" or "a different set of critical
        issues".  P-236 (D-8) already treats alternating reasons as movement,
        so an unchanged count alone must not stop the loop.  When
        ``signatures`` is omitted the count is the only signal, which keeps
        the original count-based behaviour for callers without issue text.
        """
        key: tuple[str, ...] | None = None
        if signatures is not None:
            key = tuple(sorted({
                _LINE_REF_RE.sub("", str(sig)).strip() for sig in signatures
            }))
        progressed = (
            self.last_count is None
            or critical_count < self.last_count
            or (key is not None and self.last_key is not None and key != self.last_key)
        )
        self.stalled = 0 if progressed else self.stalled + 1
        self.last_count = critical_count
        self.last_key = key
        self.rounds.append({
            "attempt": int(attempt),
            "critical": int(critical_count),
            "stalled_rounds": self.stalled,
            "prompt_chars": int(prompt_chars),
            "response_chars": int(response_chars),
            "elapsed_sec": round(time.monotonic() - self.started_at, 3),
        })
        if self.no_progress_rounds > 0 and self.stalled >= self.no_progress_rounds:
            return "no_progress"
        if self.max_seconds > 0 and (
            time.monotonic() - self.started_at > self.max_seconds
        ):
            return "time_budget"
        return None

    def report(
        self,
        reason: str,
        *,
        attempts: int = 0,
        max_attempts: int = 0,
        extra: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        return {
            "schema_version": 1,
            "reason": reason,
            "attempts": int(attempts),
            "max_attempts": int(max_attempts),
            "no_progress_rounds": int(self.no_progress_rounds),
            "max_seconds": float(self.max_seconds),
            "rounds": list(self.rounds),
            "extra": dict(extra or {}),
        }


def write_report(stage_dir: str | Path, report: dict[str, Any]) -> Path:
    path = Path(stage_dir) / "repair_budget.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return path


def extract_function_names(issues: Iterable[str]) -> set[str]:
    """Function names mentioned as ``name(...)`` in critical issue strings."""
    names: set[str] = set()
    for issue in issues:
        for name in _IDENT_CALL_RE.findall(str(issue)):
            if name not in {"if", "for", "while", "print", "return"}:
                names.add(name)
    return names


def function_slice(code: str, names: Iterable[str]) -> str:
    """Return imports plus the requested top-level functions.

    Falls back to the full source when no requested function exists at module
    level (for example a method or a syntax error without a function name).
    """
    wanted = {str(name) for name in names if name}
    if not wanted:
        return code
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return code
    lines = code.splitlines(keepends=True)
    pieces: list[str] = []
    found = False
    for node in tree.body:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            pieces.append(_segment(code, lines, node))
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if node.name in wanted:
                pieces.append(_segment(code, lines, node))
                found = True
    if not found:
        return code
    return "\n\n".join(piece.rstrip() for piece in pieces if piece.strip()) + "\n"


def _segment(code: str, lines: list[str], node: ast.AST) -> str:
    segment = ast.get_source_segment(code, node)
    if segment is not None:
        return segment
    start = getattr(node, "lineno", 1) - 1
    end = getattr(node, "end_lineno", start + 1)
    return "".join(lines[start:end])

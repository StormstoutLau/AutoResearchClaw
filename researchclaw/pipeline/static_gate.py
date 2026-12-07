"""P-314: standard static-analysis gate for generated modules.

The pipeline kept re-deriving checks that pylint already implements: a subclass
that never calls ``super().__init__`` (``W0231``, the p312 ``self.probes``
failure), an attribute assigned outside ``__init__`` (``W0201``), undefined
names and arity errors.  This module therefore shells out to pylint and only
translates its JSON into :class:`StaticIssue` records.

pylint is an optional extra (``pip install researchclaw[lint]``).  When it is
not importable the gate reports ``available=False`` and the caller degrades —
a missing linter must never fail a stage.
"""

from __future__ import annotations

import json
import logging
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping

logger = logging.getLogger(__name__)

# Errors that always break at runtime plus the two warnings behind the p312
# probe failure.  Everything else stays disabled so generated code is not
# flooded with style noise.
STATIC_CHECKS = (
    "E0601",  # used-before-assignment
    "E0602",  # undefined-variable
    "E0611",  # no-name-in-module
    "E1120",  # no-value-for-parameter
    "E1121",  # too-many-function-args
    "E1123",  # unexpected-keyword-arg
    "W0201",  # attribute-defined-outside-init
    "W0231",  # super-init-not-called
)
STATIC_TIMEOUT = 120


@dataclass
class StaticIssue:
    """One pylint finding, normalised to the file names the stage uses."""

    file: str
    line: int
    symbol: str
    message: str
    check: str

    def to_text(self) -> str:
        return f"[{self.file}:{self.line}] {self.check} {self.symbol}: {self.message}"


@dataclass
class StaticGateReport:
    available: bool = True
    reason: str = ""
    issues: list[StaticIssue] = field(default_factory=list)

    def for_file(self, name: str) -> list[StaticIssue]:
        base = Path(str(name)).name
        return [issue for issue in self.issues if issue.file == base]

    def to_prompt_block(self, limit: int = 12) -> str:
        if not self.available or not self.issues:
            return ""
        lines = [issue.to_text() for issue in self.issues[:limit]]
        return "STATIC ANALYSIS (pylint):\n" + "\n".join(lines)

    def to_dict(self) -> dict[str, Any]:
        return {
            "available": self.available,
            "reason": self.reason,
            "checks": list(STATIC_CHECKS),
            "issues": [
                {
                    "file": issue.file,
                    "line": issue.line,
                    "symbol": issue.symbol,
                    "check": issue.check,
                    "message": issue.message,
                }
                for issue in self.issues
            ],
        }


def _pylint_available() -> bool:
    try:
        import pylint  # noqa: F401
    except ImportError:
        return False
    return True


def run_static_gate(
    files: Mapping[str, str], *, timeout: int = STATIC_TIMEOUT,
) -> StaticGateReport:
    """Run pylint over *files* and return its findings.

    Never raises: an unavailable or failing linter degrades to
    ``available=False`` with a reason the caller can record as a degradation.
    """
    py_files = {
        Path(str(name)).name: str(code)
        for name, code in files.items()
        if str(name).endswith(".py") and str(code).strip()
    }
    if not py_files:
        return StaticGateReport()
    if not _pylint_available():
        return StaticGateReport(available=False, reason="pylint not installed")

    with tempfile.TemporaryDirectory(prefix="rc-static-") as tmp:
        paths: list[str] = []
        for name, code in py_files.items():
            path = Path(tmp) / name
            path.write_text(code, encoding="utf-8")
            paths.append(str(path))
        cmd = [
            sys.executable, "-m", "pylint",
            "--disable=all",
            "--enable=" + ",".join(STATIC_CHECKS),
            "--output-format=json",
            "--score=n",
            *paths,
        ]
        try:
            proc = subprocess.run(  # noqa: S603 - fixed argv, no shell
                cmd, capture_output=True, text=True, timeout=timeout, check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            return StaticGateReport(available=False, reason=f"pylint failed: {exc}")

    payload = (proc.stdout or "").strip()
    if not payload:
        return StaticGateReport()
    try:
        entries = json.loads(payload)
    except json.JSONDecodeError:
        return StaticGateReport(
            available=False, reason="pylint output was not valid JSON",
        )
    issues: list[StaticIssue] = []
    for entry in entries if isinstance(entries, list) else []:
        if not isinstance(entry, dict):
            continue
        issues.append(StaticIssue(
            file=Path(str(entry.get("path") or "")).name,
            line=int(entry.get("line") or 0),
            symbol=str(entry.get("symbol") or ""),
            message=str(entry.get("message") or ""),
            check=str(entry.get("message-id") or ""),
        ))
    return StaticGateReport(issues=issues)

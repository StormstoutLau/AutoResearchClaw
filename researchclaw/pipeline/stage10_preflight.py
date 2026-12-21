"""B-38 M1: one Stage 10 contract preflight for every candidate write.

Stage 10 used to validate a delivery in three places with three different
coverages: the write gate (syntax/imports/call sites/entrypoint basics), the
integration probe (runtime imports/calls) and the evidence gate (declared
files, symbols, metric name, compute markers).  A constraint that only lived in
the evidence gate was invisible to every repair loop, so p323 and p327 failed
later and later as each earlier failure was patched.

This module is the single read-only answer to "is this file set shippable?".
It performs no runtime work and never repairs anything; callers decide whether
to reject, re-prompt or merely report.  Issues carry stable codes so a repair
prompt, a repair trace and a statistics pass can all key off the same strings.

Boundary (deliberate): numeric metric contracts, data-source warnings and the
probe stay where they are.  The evidence gate remains the final authority — M1
only moves the discovery of *static* gaps to the write site.
"""

from __future__ import annotations

import ast
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

from researchclaw.pipeline.codegen_evidence import (
    call_site_issues,
    check_compute_presence,
    check_declared_files,
    check_entrypoint_calls,
    entrypoint_metric_name,
    import_resolution_issues,
    missing_symbols,
    normalize_metric,
    signature_mismatches,
)
from researchclaw.pipeline.entrypoint_contract import (
    ENTRYPOINT_METRIC_VALUE_MISSING,
    ENTRYPOINT_METRICS_JSON_MISSING,
    entrypoint_issue_details,
)
from researchclaw.utils.paths import safe_join

PREFLIGHT_NAME = "preflight.json"

# Stable issue codes.  Keep them sorted here so a test can pin the vocabulary
# and downstream statistics do not drift when wording changes.
SYNTAX_ERROR = "syntax_error"
IMPORT_UNRESOLVED = "import_unresolved"
CALL_SITE_MISMATCH = "call_site_mismatch"
ENTRYPOINT_MISSING = "entrypoint_missing"
ENTRYPOINT_GUARD_MISSING = "entrypoint_guard_missing"
ENTRYPOINT_METRIC_MISSING = "entrypoint_metric_missing"
ENTRYPOINT_METRIC_UNPARSEABLE = "entrypoint_metric_unparseable"
ENTRYPOINT_METRIC_MISMATCH = "entrypoint_metric_mismatch"
ENTRYPOINT_SILENT_HANDLER = "entrypoint_silent_handler"
DECLARED_FILE_MISSING = "declared_file_missing"
SYMBOL_MISSING = "symbol_missing"
SIGNATURE_MISMATCH = "signature_mismatch"
ENTRYPOINT_CALL_MISMATCH = "entrypoint_call_mismatch"
NO_COMPUTE_UNIT = "no_compute_unit"

CODES = frozenset({
    SYNTAX_ERROR,
    IMPORT_UNRESOLVED,
    CALL_SITE_MISMATCH,
    ENTRYPOINT_MISSING,
    ENTRYPOINT_GUARD_MISSING,
    ENTRYPOINT_METRIC_MISSING,
    ENTRYPOINT_METRIC_UNPARSEABLE,
    ENTRYPOINT_METRIC_MISMATCH,
    ENTRYPOINT_METRIC_VALUE_MISSING,
    ENTRYPOINT_METRICS_JSON_MISSING,
    ENTRYPOINT_SILENT_HANDLER,
    DECLARED_FILE_MISSING,
    SYMBOL_MISSING,
    SIGNATURE_MISMATCH,
    ENTRYPOINT_CALL_MISMATCH,
    NO_COMPUTE_UNIT,
})


@dataclass(frozen=True)
class PreflightIssue:
    """One blocking contract gap with a stable ``code``."""

    code: str
    detail: str
    file: str = ""

    def as_dict(self) -> dict[str, str]:
        return {"code": self.code, "file": self.file, "detail": self.detail}

    def as_text(self) -> str:
        prefix = f"{self.file}: " if self.file else ""
        return f"[{self.code}] {prefix}{self.detail}"

    @property
    def key(self) -> tuple[str, str, str]:
        return (self.code, self.file, self.detail)


def _merge_exp_dir(
    files: Mapping[str, str], exp_dir: str | Path | None,
) -> dict[str, str]:
    """Merge in-memory files with the modules already written under ``exp_dir``.

    The candidate wins when a name exists in both.  Disk modules matter for a
    partial candidate (an entrypoint rewrite), because Stage 12 executes the
    whole directory, not just the files this round happened to touch.
    """
    merged: dict[str, str] = {}
    if exp_dir is not None:
        base = Path(exp_dir)
        if base.is_dir():
            for path in sorted(base.glob("*.py")):
                try:
                    merged[path.name] = path.read_text(encoding="utf-8")
                except OSError:
                    continue
    merged.update({str(name): str(code) for name, code in files.items()})
    return merged


def _split_issue_text(text: str) -> tuple[str, str]:
    """Split ``[file.py] detail`` into ``(file, detail)``.

    ``import_resolution_issues`` and ``call_site_issues`` already prefix their
    human-readable strings this way; the code path stays the same so the
    evidence gate's wording is not duplicated.
    """
    raw = str(text or "")
    if raw.startswith("[") and "]" in raw:
        file_name, _, detail = raw[1:].partition("]")
        return file_name.strip(), detail.strip()
    return "", raw


def _parses(code: str) -> bool:
    try:
        ast.parse(str(code or ""))
        compile(str(code or ""), "<preflight>", "exec")
    except SyntaxError:
        return False
    return True


def _entrypoint_issues(
    files: Mapping[str, str], metric: str,
) -> list[PreflightIssue]:
    """Structural entrypoint checks plus the precise ``METRIC_DEF`` contract."""
    main_name = next(
        (name for name in files if Path(str(name)).name == "main.py"), "",
    )
    if not main_name:
        return [PreflightIssue(ENTRYPOINT_MISSING, "main.py is empty or missing", "main.py")]
    code = str(files.get(main_name) or "")
    issues: list[PreflightIssue] = []
    for item in entrypoint_issue_details(code, metric=metric):
        # A syntax error is reported once by the per-file loop; skip the
        # duplicate that the shared entrypoint helper would add.
        if item.code == SYNTAX_ERROR:
            continue
        issues.append(PreflightIssue(item.code, item.detail, main_name))
    if not code.strip() or not _parses(code) or "METRIC_DEF" not in code:
        return issues
    actual = entrypoint_metric_name(code)
    if not actual:
        # P-328 only compared a parseable name; a marker followed by prose that
        # the parser cannot read still reaches evidence as a failure.
        issues.append(PreflightIssue(
            ENTRYPOINT_METRIC_UNPARSEABLE,
            "main.py prints METRIC_DEF but the metric name cannot be parsed",
            main_name,
        ))
    elif metric and normalize_metric(actual) != normalize_metric(metric):
        issues.append(PreflightIssue(
            ENTRYPOINT_METRIC_MISMATCH,
            f"METRIC_DEF names {actual!r} but the blueprint metric is {metric!r}",
            main_name,
        ))
    return issues


def validate_stage10_candidate(
    files: Mapping[str, str],
    blueprint: Mapping[str, Any] | None,
    metric: str = "",
    exp_dir: str | Path | None = None,
) -> list[PreflightIssue]:
    """Every static contract a Stage 10 delivery must satisfy before it ships.

    ``files`` is the candidate; ``exp_dir`` (optional) adds modules already on
    disk so a partial in-memory mapping is judged as the directory Stage 12
    will execute.  An empty list means no known static gap.  The checks never
    execute generated code.
    """
    delivered = _merge_exp_dir(files, exp_dir)
    issues: list[PreflightIssue] = []

    for name in sorted(delivered):
        code = str(delivered.get(name) or "")
        if not name.endswith(".py") or not code.strip():
            continue
        try:
            ast.parse(code)
            compile(code, name, "exec")
        except SyntaxError as exc:
            issues.append(PreflightIssue(
                SYNTAX_ERROR,
                f"{name}: syntax error ({exc.msg}, line {exc.lineno})",
                name,
            ))

    issues.extend(_entrypoint_issues(delivered, metric))

    for raw in import_resolution_issues(delivered):
        file_name, detail = _split_issue_text(raw)
        issues.append(PreflightIssue(IMPORT_UNRESOLVED, detail, file_name))
    for raw in call_site_issues(delivered):
        file_name, detail = _split_issue_text(raw)
        issues.append(PreflightIssue(CALL_SITE_MISMATCH, detail, file_name))

    if isinstance(blueprint, Mapping) and blueprint:
        for failure in check_declared_files(blueprint, delivered):
            issues.append(PreflightIssue(
                DECLARED_FILE_MISSING,
                str(getattr(failure, "detail", failure)),
            ))
        for name in sorted(delivered):
            code = str(delivered.get(name) or "")
            if not name.endswith(".py") or not code.strip():
                continue
            for symbol in missing_symbols(blueprint, name, code):
                issues.append(PreflightIssue(
                    SYMBOL_MISSING, f"missing symbol {symbol}", name,
                ))
            for detail in signature_mismatches(blueprint, name, code):
                issues.append(PreflightIssue(SIGNATURE_MISMATCH, detail, name))
        for failure in check_entrypoint_calls(blueprint, delivered):
            issues.append(PreflightIssue(
                ENTRYPOINT_CALL_MISMATCH,
                str(getattr(failure, "detail", failure)),
                "main.py",
            ))

    for failure in check_compute_presence(delivered):
        issues.append(PreflightIssue(
            NO_COMPUTE_UNIT, str(getattr(failure, "detail", failure)),
        ))

    seen: set[tuple[str, str, str]] = set()
    unique: list[PreflightIssue] = []
    for issue in issues:
        if issue.key in seen:
            continue
        seen.add(issue.key)
        unique.append(issue)
    return unique


def introduced_preflight_issues(
    before: Mapping[str, str],
    after: Mapping[str, str],
    blueprint: Mapping[str, Any] | None,
    metric: str = "",
) -> list[PreflightIssue]:
    """Preflight issues that exist in ``after`` but not in ``before``.

    Stage 10 keeps accepting a write that repairs one gap while unrelated
    inherited gaps remain (P-234).  The diff is per stable key, so a partial
    improvement is never reported as a regression.
    """
    known = {
        issue.key
        for issue in validate_stage10_candidate(before, blueprint, metric)
    }
    return [
        issue
        for issue in validate_stage10_candidate(after, blueprint, metric)
        if issue.key not in known
    ]


def write_preflight_report(
    stage_dir: str | Path,
    issues: list[PreflightIssue],
    *,
    metric: str = "",
    source: str = "preflight",
) -> Path:
    """Persist ``stage-10/preflight.json`` so interception can be counted.

    Best-effort callers may ignore failures; the write itself is plain JSON and
    carries no code bodies.
    """
    base = Path(stage_dir)
    base.mkdir(parents=True, exist_ok=True)
    counts: dict[str, int] = {}
    for issue in issues:
        counts[issue.code] = counts.get(issue.code, 0) + 1
    payload = {
        "ok": not issues,
        "source": source,
        "metric": metric,
        "issue_count": len(issues),
        "counts": dict(sorted(counts.items())),
        "issues": [issue.as_dict() for issue in issues],
        "at": datetime.now(timezone.utc).isoformat(),
    }
    path = safe_join(base, PREFLIGHT_NAME)
    path.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8",
    )
    return path

"""Stage 10: Code generation."""

from __future__ import annotations

import ast
import json
import logging
import re
import time
from pathlib import Path
from typing import Any

from researchclaw.adapters import AdapterBundle
from researchclaw.config import RCConfig
from researchclaw.experiment.validator import (
    CodeValidation,
    ValidationIssue,
    format_issues_for_llm,
    validate_code,
    validate_data_entry_return,
)
from researchclaw.llm.client import LLMClient
from researchclaw.pipeline._domain import _detect_domain
from researchclaw.pipeline.codegen_evidence import (
    blueprint_metric,
    call_site_issues,
    check_symbol_contract,
    config_contract_delta_problems,
    contract_delta_problems,
    declared_symbols,
    entrypoint_contract_issues,
    evaluate_stage10_evidence,
    file_contract_violations,
    import_resolution_issues,
    load_blueprint,
    missing_symbols,
    resolve_metric,
    symbol_contract_block,
    write_evidence_report,
)
from researchclaw.pipeline.metric_contract import plan_metric
from researchclaw.pipeline.contract_registry import is_data_entry_name
from researchclaw.pipeline.repair_trace import (
    digest as _repair_digest,
    record as _record_repair_trace,
)
from researchclaw.pipeline.step_journal import (
    append_step as _append_progress_step,
    hash_text as _progress_digest,
)
from researchclaw.pipeline._helpers import (
    StageResult,
    _chat_continuation,
    _chat_with_prompt,
    _ensure_sandbox_deps,
    _extract_code_block,
    _extract_multi_file_blocks,
    _extract_named_block,
    _extract_yaml_block,
    _get_evolution_overlay,
    _load_hardware_profile,
    _read_prior_artifact,
    _safe_json_loads,
    _utcnow_iso,
)
from researchclaw.pipeline.entrypoint_contract import (
    ENTRYPOINT_MAX_TOKENS,
    ENTRYPOINT_RETRY_MAX_TOKENS,
    annotate_silent_handlers,
    build_entrypoint_prompt,
    canonical_metric_lines,
    entrypoint_issues as _entrypoint_issues,
    patch_entrypoint_guard,
    strip_entrypoint_marker,
    synthesize_entrypoint,
)
from researchclaw.pipeline.integration_probe import (
    check_entry_completeness,
    dataset_truth as _probe_dataset_truth,
    monitor_contract_issue_text as _monitor_contract_issue_text,
    repair_issues_for_target as _probe_repair_issues_for_target,
    run_probe,
    write_probe_diagnostics,
    write_probe_report,
)
from researchclaw.pipeline.stage10_probe_transaction import (
    alignment_hard_codes as _alignment_hard_codes,
    probe_failed_steps as _probe_failed_steps,
    validate_probe_candidate as _validate_probe_candidate,
)
from researchclaw.pipeline.stage10_preflight import (
    introduced_preflight_issues,
    validate_stage10_candidate,
    write_preflight_report,
)
from researchclaw.pipeline.identifiability import (
    evaluate_blueprint as _evaluate_identifiability,
    plan_conditions as _plan_conditions,
    write_identifiability_report as _write_identifiability_report,
)
from researchclaw.pipeline.eval_quality import (
    load_stage_evaluation_report as _load_stage_evaluation_report,
    write_evaluation_report as _write_evaluation_report,
)
from researchclaw.pipeline.stage10_repair_transaction import (
    NoProgressTracker,
    evaluate_round,
    issue_digest,
    new_issue_keys,
    snapshot_round,
    text_issue_digest,
)
from researchclaw.agents.dependency_evidence import build_dependency_evidence
from researchclaw.llm import build_reviewer_llm
from researchclaw.pipeline.metric_scan import (
    has_hard_findings as _metric_hard_findings,
    scan_source as _metric_scan_source,
)
from researchclaw.pipeline.stage10_alignment import (
    build_report as _build_alignment_report,
)
from researchclaw.pipeline.stage10_gates import record_gate as _gate_record
from researchclaw.pipeline import patch_edit
from researchclaw.pipeline.static_gate import (
    StaticIssue as _StaticIssue,
    run_static_gate as _run_static_gate,
)
from researchclaw.runtime.attempt import next_attempt_number as _next_attempt_number
from researchclaw.runtime.grant import granted_write_files, verify_grant
from researchclaw.pipeline.stages import Stage, StageStatus
from researchclaw.prompts import PromptManager
from researchclaw.utils.paths import safe_join

logger = logging.getLogger(__name__)

# P-235 (C-1): a file above either threshold cannot round-trip in one reply.
LARGE_FILE_BYTES = 12000
LARGE_FILE_SYMBOLS = 3


def _quarantine_stale(
    exp_dir: Path, stage_dir: Path, *, keep: set[str], tag: str,
) -> list[str]:
    """P-227 (F-1): move delivered-code leftovers out of ``experiment/``.

    Attempts share one directory.  Without this, a module produced by a failed
    attempt (run L: ``data_generator.py`` from attempt 1) survived into the
    final deliverable and was not declared by the blueprint.  Files are moved
    to ``stage-10/quarantine/<tag>/`` instead of deleted, so the evidence
    trail stays auditable.
    """
    if not exp_dir.is_dir():
        return []
    dest = stage_dir / "quarantine" / tag
    moved: list[str] = []
    for path in sorted(exp_dir.iterdir()):
        if not path.is_file() or path.suffix != ".py":
            continue
        if path.name in keep:
            continue
        dest.mkdir(parents=True, exist_ok=True)
        target = dest / path.name
        if target.exists():
            target = dest / f"{path.stem}.{int(path.stat().st_mtime)}{path.suffix}"
        path.replace(target)
        moved.append(path.name)
    if moved:
        logger.warning(
            "Stage 10: quarantined stale file(s) from experiment/: %s",
            ", ".join(moved),
        )
    return moved


def _experiment_sources(exp_dir: Path, files: dict[str, str]) -> dict[str, str]:
    """Merge in-memory files with the modules already written under ``exp_dir``.

    P-262: an entrypoint repair can replace ``files`` with only the repaired
    subset (``main.py``).  The probe reads modules from disk, so a failure in
    ``data.py`` was skipped as "not in generated files".  Disk modules are
    valid probe-repair targets; in-memory content still wins when both exist.
    """
    merged: dict[str, str] = {}
    if exp_dir.is_dir():
        for path in sorted(exp_dir.glob("*.py")):
            try:
                merged[path.name] = path.read_text(encoding="utf-8")
            except OSError:
                continue
    merged.update(files)
    return merged


# P-293 (D-293-2): one repair round cannot see the failure exposed by its own
# fix (B station 2026-12-05: data_entry broadcast fixed, dataset_shape
# mapping surfaced).  P-298: monitor repairs surfaced one at a time
# (methods_adjoint.py, then methods_base.py), so the second round still ran
# out before the real failing monitor; the budget is three now.
PROBE_REPAIR_ROUNDS = 3
# P-384 (G-3/G-4): transactional candidate preflight.  False restores the
# direct-write probe repair path (DESIGN §3.3 rollback switch).
PROBE_CANDIDATE_PREFLIGHT = True
PROBE_CANDIDATE_TIMEOUT_SEC = 180
# P-393 (S-3): rollback switch for probe-repair continuation/compile rejection
# trace + in-budget retry and data-entry symbol targeting.
PROBE_REPAIR_RESILIENCE_ENABLED = True

# P-395 (P-394 DESIGN S-2): when a project-level deep-repair reply is rejected
# by P-375 (truncated) or yields no valid file, do not stop the round: repair
# at most this many known files one at a time, entry-completeness issues
# first.  False restores the P-375-era immediate ``break`` (no extra call and
# no deep_repair_targeted trace).
PROJECT_REPAIR_FALLBACK_ENABLED = True
PROJECT_REPAIR_TARGETED_MAX_FILES = 2
_ISSUE_FILE_RE = re.compile(r"([A-Za-z0-9_]+\.py)")


def _probe_repair_reject_trace(
    stage_dir: Path,
    *,
    target: str,
    round_no: int,
    reason: str,
    error: str,
    continuation_used: bool = False,
) -> None:
    """P-393 (S-3): record a candidate rejected before preflight."""
    _record_repair_trace(
        stage_dir,
        phase="probe_candidate_rejected",
        file=target,
        attempt=round_no,
        max_attempts=PROBE_REPAIR_ROUNDS,
        reason=reason,
        error_summary=str(error),
        rejected=[target],
        extra={
            "round": round_no,
            "target": target,
            "continuation_used": bool(continuation_used),
        },
    )


def _probe_should_retry_after_rejections(
    repaired: int,
    retryable_rejections: int,
    rounds_done: int,
    max_rounds: int = PROBE_REPAIR_ROUNDS,
) -> bool:
    """P-393 (S-3): only preflight-unreachable invalid candidates are retried."""
    if repaired:
        return True
    if not PROBE_REPAIR_RESILIENCE_ENABLED:
        return False
    return retryable_rejections > 0 and rounds_done < max_rounds


def _probe_data_entry_symbols(source: str) -> list[str]:
    """P-393 (S-3): top-level data entry functions for symbol-level repair."""
    try:
        tree = ast.parse(str(source or ""))
    except SyntaxError:
        return []
    names: list[str] = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if is_data_entry_name(node.name) and node.name not in names:
                names.append(node.name)
    if "get_dataset" in names:
        return ["get_dataset"] + [name for name in names if name != "get_dataset"]
    return names


def _probe_issues_with_alignment(issues: str, hard_codes: list[str]) -> str:
    """P-384 (G-4): surface alignment hard failures inside probe repair issues."""
    codes = [str(code) for code in (hard_codes or []) if str(code).strip()]
    if not codes:
        return issues
    return f"{issues}\nAlignment hard failures: " + ", ".join(codes[:6])


def _alignment_contract_guidance(alignment_report: Any) -> str:
    """P-391 (S-3): targeted monitor contract guidance for alignment regen.

    p389 spent ~25 minutes on a generic regen prompted only by
    ``core_monitor_missing``; the regenerated files still had no monitor
    hooks.  Append the concrete contract checklist when the hard failure is
    monitor-related; other hard failures keep the previous prompt unchanged.
    """
    failures = getattr(alignment_report, "hard_failures", None) or []
    for item in failures:
        if not isinstance(item, dict):
            continue
        if str(item.get("code") or "") == "core_monitor_missing":
            return _monitor_contract_issue_text()
    return ""


def _preflight_probe_candidate(
    candidate_files: dict[str, str],
    *,
    stage_dir: Path,
    exp_dir: Path,
    previous_probe: Any,
    target: str,
    round_no: int,
    timeout_sec: int = PROBE_CANDIDATE_TIMEOUT_SEC,
    min_samples: int = 64,
    layers: str = "v1",
    expected_monitors: list[str] | None = None,
    run_probe_fn: Any = None,
) -> Any:
    """P-384 (G-3/G-4): preflight a probe repair candidate in a temp copy of
    ``exp_dir`` and record the verdict in ``repair_trace.jsonl`` (phase
    ``probe_candidate_preflight``).  The delivered ``exp_dir`` is never touched.
    """
    verdict = _validate_probe_candidate(
        candidate_files,
        exp_dir=exp_dir,
        previous_probe=previous_probe,
        run_probe_fn=run_probe_fn,
        timeout_sec=timeout_sec,
        min_samples=min_samples,
        layers=layers,
        expected_monitors=expected_monitors,
    )
    _record_repair_trace(
        stage_dir,
        phase="probe_candidate_preflight",
        file=target,
        attempt=round_no,
        max_attempts=PROBE_REPAIR_ROUNDS,
        reason=verdict.reason or ("accepted" if verdict.accepted else ""),
        accepted=[target] if verdict.accepted else [],
        rejected=[] if verdict.accepted else [target],
        extra=verdict.as_dict(),
    )
    return verdict


def _next_probe_repair_round(
    rounds_done: int, probe: Any, sources: dict[str, str], llm: Any,
) -> list[str]:
    """P-300: every file this round must repair, or ``[]`` when none may run.

    The probe now reports all monitor failures at once, so one round repairs
    every failing file instead of discovering them one probe run at a time.
    """
    if rounds_done >= PROBE_REPAIR_ROUNDS:
        return []
    if getattr(probe, "layer", "hard_fail") != "hard_fail":
        return []
    if llm is None:
        return []
    files = [str(name) for name in (getattr(probe, "files", None) or [])]
    targets: list[str] = []
    for name in files:
        if name in sources and name not in targets:
            targets.append(name)
    return targets


def _probe_report_target(probe: Any, sources: dict[str, str]) -> str:
    """P-292: pick the target from the *current* probe, not a stale repair.

    After a probe repair the stage re-runs the probe; a second failure in a
    different module must not reuse the first round's ``_probe_target``
    (B station 2026-12-05: monitor failed but diagnostics named ``models.py``).
    """
    files = [str(name) for name in (getattr(probe, "files", None) or [])]
    for name in files:
        if name in sources:
            return name
    return files[0] if files else ""


def _blueprint_file_names(blueprint: Any) -> set[str]:
    """Basenames declared by the blueprint (P-227 F-3)."""
    entries = (blueprint or {}).get("files") if isinstance(blueprint, dict) else None
    if not isinstance(entries, list):
        return set()
    names: set[str] = set()
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        name = entry.get("name") or entry.get("path") or entry.get("filename")
        if name:
            names.add(str(name).replace("\\", "/").rsplit("/", 1)[-1])
    return names


def _blueprint_monitor_names(blueprint: Any) -> list[str]:
    """P-294: monitor classes declared by the blueprint (skip abstract bases)."""
    entries = (blueprint or {}).get("files") if isinstance(blueprint, dict) else None
    if not isinstance(entries, list):
        return []
    names: list[str] = []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        for cls in entry.get("classes") or []:
            if not isinstance(cls, dict):
                continue
            name = str(cls.get("name") or "")
            if name.endswith("Monitor") and not name.startswith("Base"):
                names.append(name)
    return names


def _is_parseable(code: str, name: str = "<generated>") -> bool:
    """B-29/P-268: reject code the compiler cannot accept.

    ``ast.parse`` accepts a misplaced ``from __future__`` import; ``compile``
    does not.  Both are pure syntax checks — nothing is executed.
    """
    text = str(code or "")
    try:
        ast.parse(text)
        compile(text, str(name or "<generated>"), "exec")
    except SyntaxError:
        return False
    return True


def _assess_repair_candidate(
    fname: str,
    repaired: str,
    files: dict[str, str],
    blueprint: dict[str, Any] | None,
    metric: str,
    exp_dir: Path,
    *,
    truncated: bool = False,
    before_errors: int | None = None,
) -> tuple[str, dict[str, Any]]:
    """B-39 M2 (P-340): mechanical accept/reject for one repair sample.

    Returns ``("", meta)`` when the candidate may be committed, otherwise a
    stable reason.  The selector never calls an LLM: syntax, error-count
    regression and the full Stage 10 preflight delta are the only judge.
    """
    if not str(repaired or "").strip():
        return "empty", {}
    if not _is_parseable(repaired, fname):
        return ("truncated" if truncated else "invalid_python"), {}

    if before_errors is None:
        before_errors = sum(
            1 for issue in validate_code(files[fname]).issues
            if issue.severity == "error"
        )
    after_errors = sum(
        1 for issue in validate_code(repaired).issues
        if issue.severity == "error"
    )
    meta: dict[str, Any] = {
        "before_errors": before_errors,
        "after_errors": after_errors,
    }
    if _repair_regressed(before_errors, after_errors):
        return "regressed", meta

    before_issues = validate_stage10_candidate(
        files, blueprint, metric, exp_dir=exp_dir,
    )
    after_issues = validate_stage10_candidate(
        {**files, fname: repaired}, blueprint, metric, exp_dir=exp_dir,
    )
    introduced = new_issue_keys(after_issues, before_issues)
    meta.update({
        "before_digest": issue_digest(before_issues),
        "after_digest": issue_digest(after_issues),
        "introduced": sorted(code for code, _, _ in introduced),
    })
    if introduced:
        return "preflight_regression", meta
    return "", meta


def _with_static_issues(
    validation: CodeValidation, issues: list[_StaticIssue],
) -> CodeValidation:
    """P-314: fold pylint findings into a validation result.

    Findings use ``category="static"``: they drive the existing repair loop but
    never join the syntax/import CRITICAL class that blocks the stage, so a
    linter false positive cannot kill a run.
    """
    if not issues:
        return validation
    return type(validation)(issues=[
        *validation.issues,
        *[
            ValidationIssue(
                severity="error",
                category="static",
                message=f"{issue.check} {issue.symbol}: {issue.message}",
                line=issue.line or None,
            )
            for issue in issues
        ],
    ])


def _blocked_validation_report(
    repair_counts: dict[str, int],
    max_repair: int,
    validation_log: list[str],
) -> str:
    """Render the BLOCKED report with the repairs that actually ran.

    The header used to print ``max_repair`` (the per-file limit), so an early
    abort after two unusable replies was reported as "after 5 repairs" — the
    same contradiction the run-I postmortem flagged for the log lines.
    """
    performed = sum(int(n) for n in repair_counts.values())
    lines = [
        "# Code Validation Report",
        "",
        f"**Status**: BLOCKED — critical issues remain after {performed} "
        f"repair attempt(s) (limit {max_repair}/file)",
        "",
    ]
    if repair_counts:
        lines.append("Repairs performed per file:")
        lines.extend(
            f"- {name}: {count}"
            for name, count in sorted(repair_counts.items())
        )
        lines.append("")
    lines.extend(f"- {entry}" for entry in validation_log)
    return "\n".join(lines)


def _journal_alignment(
    stage_dir: Path, variant: str, status: str, text: str,
) -> None:
    """Record one alignment decision as a progress-only step (B-31b/B-33).

    Alignment is not reusable work, so ``outputs`` is empty and
    ``should_skip`` can never suppress a later run.
    """
    try:
        _append_progress_step(
            stage_dir,
            step_id="alignment",
            variant=variant,
            status=status,
            inputs_digest=_progress_digest(text),
        )
    except Exception:  # noqa: BLE001 - journal is best-effort
        logger.debug("could not journal alignment step", exc_info=True)


def _extract_valid_repair_files(
    content: str, known_files: set[str], *, promote_main: bool = True,
    metric: str = "",
) -> dict[str, str]:
    """B-28: accept only complete, syntactically valid files from a repair reply.

    A truncated repair response often ends mid-string. ``ast.parse`` rejects
    that fragment, so the caller keeps the last known-good file instead of
    overwriting it. Unknown filenames are ignored to avoid surprise files.

    ``promote_main=False`` keeps the model's filenames (P-267); repair callers
    that merge into the existing project must not have ``data.py`` renamed to
    ``main.py``.
    """
    raw = _extract_multi_file_blocks(content, promote_main=promote_main)
    allowed = set(known_files) | {"main.py"}
    accepted: dict[str, str] = {}
    for name, code in raw.items():
        if name not in allowed:
            logger.warning("Stage 10 repair: ignoring unknown file %s", name)
            continue
        if not isinstance(code, str) or not code.strip():
            continue
        if not _is_parseable(code, name):
            logger.warning(
                "Stage 10 repair: ignoring syntax-invalid %s", name,
            )
            continue
        if name == "main.py":
            issues = _entrypoint_issues(code, metric=metric or None)
            if issues:
                logger.warning(
                    "Stage 10 repair: ignoring main.py that breaks the entrypoint "
                    "contract (%s)", "; ".join(issues),
                )
                continue
        accepted[name] = code
    return accepted


def _repair_reply_is_truncated(resp: Any) -> bool:
    """P-375: a repair reply cut by the output limit must not be merged."""
    return bool(getattr(resp, "truncated", False)) or (
        str(getattr(resp, "finish_reason", "") or "") == "length"
    )


def _extract_mergeable_repair_files(
    content: str,
    known_files: set[str],
    resp: Any,
    *,
    promote_main: bool = True,
    metric: str = "",
) -> dict[str, str]:
    """P-375: reject a still-truncated repair reply as a whole before merging.

    p374 onsite (2026-12-16): the deep-repair reply hit the output ceiling and
    the cut landed on a parseable expression line inside ``methods.py``
    (``self.use_fre``).  ``ast.parse`` accepted the partial file, so the merge
    overwrote a complete module with a fragment that had silently lost every
    definition after the cut (``CUSUMMonitor`` / ``EWMAMonitor``); the probe
    then failed with ``probe_contract``.  P-267 already rejects a truncated
    ablation reply as a whole — the same rule now guards every repair merge.
    """
    if _repair_reply_is_truncated(resp):
        logger.warning(
            "Stage 10 repair: reply still truncated — rejecting the whole "
            "reply instead of merging partial files",
        )
        return {}
    return _extract_valid_repair_files(
        content, known_files, promote_main=promote_main, metric=metric,
    )


def _is_entry_completeness_issue_text(issue: str) -> bool:
    """P-395 S-2: identify P-262 entry-completeness issue text."""
    low = str(issue).lower()
    return (
        "has no return" in low
        or "data entry" in low
        or "data_entry" in low
        or "incomplete generated entry" in low
    )


def _deep_repair_target_files(
    issues: list[str], files: dict[str, str],
) -> list[str]:
    """P-395 S-2: resolve known target files from deep-repair issues.

    Entry-completeness files come first (C-17's fatal ``data.py`` issue must
    not be hidden behind copy-paste/quality issues), then remaining files in
    issue order.  Deduplicated, known non-empty ``.py`` files only, capped by
    ``PROJECT_REPAIR_TARGETED_MAX_FILES``.
    """
    known = [
        name for name, code in files.items()
        if isinstance(name, str)
        and name.endswith(".py")
        and str(code or "").strip()
    ]
    entry_targets: list[str] = []
    other_targets: list[str] = []
    for issue in issues or []:
        text = str(issue)
        matched: list[str] = []
        for name in _ISSUE_FILE_RE.findall(text):
            if name in known and name not in matched:
                matched.append(name)
        if not matched:
            continue
        bucket = (
            entry_targets
            if _is_entry_completeness_issue_text(text)
            else other_targets
        )
        for name in matched:
            if name not in bucket:
                bucket.append(name)
    ordered: list[str] = []
    for name in [*entry_targets, *other_targets]:
        if name not in ordered:
            ordered.append(name)
    cap = max(0, int(PROJECT_REPAIR_TARGETED_MAX_FILES))
    return ordered[:cap]


def _deep_repair_target_issues(target: str, issues: list[str]) -> list[str]:
    """P-395 S-2: keep only issue rows that mention ``target``."""
    matched: list[str] = []
    for issue in issues or []:
        text = str(issue)
        mentioned = set(_ISSUE_FILE_RE.findall(text))
        if target in mentioned or target in text:
            matched.append(text)
    return matched


def _deep_repair_targeted_prompt(
    target: str, issues: list[str], source: str,
) -> str:
    """P-395 S-2: single-file targeted repair prompt (one file only)."""
    issue_lines = "\n".join(f"- {issue}" for issue in issues) or (
        "- preserve every declared symbol and return a complete file"
    )
    return (
        f"SINGLE-FILE CRITICAL REPAIR: {target}\n"
        f"CRITICAL CODE QUALITY ISSUES FOR {target}:\n{issue_lines}\n\n"
        f"Fix ONLY `{target}`. Return the complete corrected `{target}` "
        f"using ```filename:{target} format.\n\n"
        "RULES:\n"
        "- Preserve every declared symbol (class/function); never remove or "
        "rename one\n"
        "- Re-emit the COMPLETE file; never stop mid-function, mid-statement "
        "or mid-comment\n"
        "- If this file defines a data entry such as `get_dataset`, it MUST "
        "execute a `return` statement returning a mapping with 'X' (2-D, "
        "T>=64 rows) and 'y_next' (length T)\n"
        "- Keep every function, class, constant and behavior intact except "
        "the listed issues\n"
        "- Never rename the file, add files, or touch other modules\n\n"
        f"Current code:\n```python\n{source}\n```\n"
    )


def _repair_usage(resp: Any) -> dict[str, Any]:
    return {
        "prompt_tokens": int(getattr(resp, "prompt_tokens", 0) or 0),
        "completion_tokens": int(getattr(resp, "completion_tokens", 0) or 0),
        "total_tokens": int(getattr(resp, "total_tokens", 0) or 0),
        "finish_reason": str(getattr(resp, "finish_reason", "") or ""),
    }


def _run_deep_repair_targeted_fallback(
    *,
    stage_dir: Path,
    exp_dir: Path,
    llm: LLMClient,
    system_prompt: str,
    files: dict[str, str],
    issues: list[str],
    blueprint: dict[str, Any] | None,
    metric: str,
    round_no: int,
    code_max_tokens: int,
    grant_attempt: int,
    trigger_reason: str,
    targets: list[str] | None = None,
) -> tuple[dict[str, str], list[str]]:
    """P-395 S-2: degrade an unusable project reply into single-file repairs.

    Every candidate is an independent complete-file reply; the rejected
    project-level reply is never salvaged.  Each accepted target goes through
    the same P-384 snapshot/evaluate/grant transaction as project repair.
    """
    if not PROJECT_REPAIR_FALLBACK_ENABLED:
        return files, []
    working = dict(files)
    if targets is None:
        target_list = _deep_repair_target_files(issues, working)
    else:
        cap = max(0, int(PROJECT_REPAIR_TARGETED_MAX_FILES))
        target_list = [
            target for target in list(targets)
            if target in working and str(working.get(target) or "").strip()
        ][:cap]
    if not target_list:
        return working, []

    from researchclaw.pipeline.code_agent import CodeAgent as _ContextAgent

    accepted_targets: list[str] = []
    for target in target_list:
        target_issues = _deep_repair_target_issues(target, issues)
        source_ctx = _ContextAgent._format_files(
            {target: working[target]}, keep_full={target}, budget=80000,
        )
        prompt = _deep_repair_targeted_prompt(
            target, target_issues, source_ctx,
        )
        try:
            resp = _request_repair_response(
                llm,
                system_prompt,
                prompt,
                max_tokens=max(16384, int(code_max_tokens)),
            )
        except Exception as exc:  # noqa: BLE001 - one target must not kill others
            _record_repair_trace(
                stage_dir,
                phase="deep_repair_targeted",
                file=target,
                attempt=int(round_no),
                max_attempts=2,
                reason=trigger_reason,
                error_summary=f"exception: {type(exc).__name__}",
                accepted=[],
                rejected=[target],
                prompt=prompt,
                extra={
                    "round": int(round_no),
                    "trigger_reason": trigger_reason,
                    "reject_reason": "exception",
                },
            )
            continue

        content = str(getattr(resp, "content", "") or "")
        truncated = _repair_reply_is_truncated(resp)
        extracted = (
            {} if truncated
            else _extract_mergeable_repair_files(
                content, {target}, resp, promote_main=False, metric=metric,
            )
        )
        candidate = extracted.get(target)
        reject_reason = ""
        if truncated:
            reject_reason = "truncated"
        elif not candidate:
            reject_reason = "no_valid_file"
        elif str(candidate).strip() == str(working.get(target, "")).strip():
            reject_reason = "no_change"
        if candidate and not reject_reason:
            candidate_issues = check_entry_completeness({target: candidate})
            if candidate_issues:
                reject_reason = "completeness_failed"
            elif blueprint is not None and file_contract_violations(
                blueprint, target, candidate,
            ):
                reject_reason = "contract_regression"

        if candidate and not reject_reason:
            merged = _merge_repair_files(working, {target: candidate})
            if merged.get(target) != candidate:
                reject_reason = "contract_regression"
            else:
                deep_round = snapshot_round(
                    working,
                    validate_stage10_candidate(
                        working, blueprint, metric, exp_dir=exp_dir,
                    ),
                    round_no=round_no,
                )
                after_issues = validate_stage10_candidate(
                    merged, blueprint, metric, exp_dir=exp_dir,
                )
                if not evaluate_round(deep_round, merged, after_issues):
                    reject_reason = "preflight_regression"
                    working = deep_round.restore()
                else:
                    working = merged
                    granted_write_files(
                        stage_dir, exp_dir, working, attempt=grant_attempt,
                    )
                    accepted_targets.append(target)

        accepted = bool(
            candidate and not reject_reason and target in accepted_targets
        )
        _record_repair_trace(
            stage_dir,
            phase="deep_repair_targeted",
            file=target,
            attempt=int(round_no),
            max_attempts=2,
            reason=trigger_reason,
            error_summary="" if accepted else reject_reason,
            accepted=[target] if accepted else [],
            rejected=[] if accepted else [target],
            prompt=prompt,
            response=content,
            model=str(getattr(resp, "model", "") or ""),
            truncated=getattr(resp, "truncated", None),
            extra={
                "round": int(round_no),
                "trigger_reason": trigger_reason,
                "reject_reason": "" if accepted else reject_reason,
                "target_issues": len(target_issues),
                "usage": _repair_usage(resp),
            },
        )
        if accepted:
            logger.info(
                "Stage 10 deep repair: targeted single-file repair accepted %s",
                target,
            )
    return working, accepted_targets


def _deep_repair_next_issues(
    files: dict[str, str],
    *,
    baseline: list[str],
    blueprint: dict[str, Any] | None,
) -> tuple[int, int, list[str], list[str]]:
    """P-395 S-2: shared post-round deep-warning recomputation."""
    deep_warnings_after = deep_validate_files(
        files,
        declared_files=_blueprint_file_names(blueprint),
    )
    deep_warnings_after.extend(check_entry_completeness(files))
    fixed, remaining = _deep_repair_counts(baseline, deep_warnings_after)
    issues = _critical_deep(deep_warnings_after)
    for failure in check_symbol_contract(blueprint, files):
        issues.append(f"[symbols] {failure.detail}")
    late_issues = [
        f"[imports] {failure}"
        for failure in import_resolution_issues(files)
    ] + [
        f"[data_entry] {failure}"
        for failure in _data_entry_return_issues(files)
    ]
    issues.extend(late_issues)
    return fixed, remaining, issues, late_issues


def _data_entry_return_issues(files: dict[str, str]) -> list[str]:
    """P-299: data entries that return a local non-mapping type.

    ``validate_data_entry_return`` only needs the source, so this gate works
    for every write — including probe repairs, which previously bypassed it
    and re-introduced a dataclass dataset (B station 2026-12-06).
    """
    issues: list[str] = []
    for name, code in sorted(files.items()):
        if not name.endswith(".py") or not str(code).strip():
            continue
        for issue in validate_data_entry_return(code).issues:
            issues.append(f"{name}: {issue.message}")
    return issues


def _introduced_data_entry_issues(
    before: dict[str, str], after: dict[str, str],
) -> list[str]:
    """P-299: data-entry return problems that only exist in *after*."""
    known = set(_data_entry_return_issues(before))
    return [
        issue for issue in _data_entry_return_issues(after)
        if issue not in known
    ]


def _introduced_import_issues(
    before: dict[str, str], after: dict[str, str],
) -> list[str]:
    """P-297: stale imports that only exist in *after*.

    A late write must not add ``from X import Y`` while ``X`` is missing and
    ``Y`` lives in another generated module: the pipeline only accepts declared
    files, so the model cannot deliver the renamed module and a later round
    would see a half-applied rename (B station 2026-12-06).
    """
    known = set(import_resolution_issues(before))
    return [
        issue for issue in import_resolution_issues(after)
        if issue not in known
    ]


def _merge_repair_files(
    original: dict[str, str], repaired: dict[str, str],
) -> dict[str, str]:
    """B-28: merge repaired files; never drop files the model did not return.

    P-297: a repaired file that introduces an unresolved local import is
    rejected individually, so one bad block cannot poison the project.
    P-299: the same per-file rejection now covers a data entry that starts
    returning a local non-mapping type.
    """
    merged = dict(original)
    for name, code in repaired.items():
        candidate = {**merged, name: code}
        introduced = _introduced_import_issues(merged, candidate)
        introduced += _introduced_data_entry_issues(merged, candidate)
        if introduced:
            logger.warning(
                "Stage 10 repair: rejected %s — introduced contract "
                "regression: %s", name, "; ".join(introduced[:2]),
            )
            continue
        merged[name] = code
    return merged


def _accept_ablation_repair(
    content: str,
    *,
    files: dict[str, str],
    blueprint: dict[str, Any] | None,
    truncated: bool,
    metric: str = "",
) -> dict[str, str]:
    """P-267: accept only complete, valid, symbol-preserving ablation files.

    The ablation repair used to replace the whole project with whatever
    ``_extract_multi_file_blocks`` returned, so one truncated reply overwrote a
    complete ``data.py`` with a 160-byte fragment (run b16, 2026-12-03).  A
    truncated reply is now rejected as a whole; complete files are filtered by
    the same AST/entrypoint rules as every other repair and must keep the
    symbols the blueprint declares for that file.
    """
    if truncated:
        return {}
    accepted = _extract_valid_repair_files(
        content, set(files), promote_main=False, metric=metric,
    )
    if not accepted or not blueprint:
        return accepted
    for name in list(accepted):
        if missing_symbols(blueprint, name, accepted[name]):
            accepted.pop(name, None)
    return accepted



_CURATED_CONTRACT_RULES = (
    "## Contract rules learned from previous runs (P-301)\n"
    "- `get_dataset(config)` must return a plain dict with 'X' and 'y_next' "
    "(never a dataclass or object); every module reads `dataset['X']`.\n"
    "- Monitor `__init__` must accept `(config, model, dataset)` in that order "
    "or a compatible subset; derive window/threshold from `config` inside it.\n"
    "- Monitor `score()` must return a non-constant array: slice windows with "
    "the absolute time index `t`, never the enumerate counter `i`.\n"
    "- Never rename a delivered file; import declared modules by their "
    "declared names (for example `from config import Config`).\n"
    "- `main.py` must define every symbol the blueprint declares for it, end "
    "with `if __name__ == \"__main__\": main()` and print the METRIC_DEF line.\n"
)


def _cross_run_contract_rules(run_dir: Path | None) -> str:
    """P-301/P-347: contract rules injected before generation.

    P-347 replaces the "last five free-text lessons from every sibling run"
    scan with a project+topic scoped recall.  Legacy lessons that predate the
    index are intentionally not recalled (negative-transfer guard, B-40 R-1).
    """
    if run_dir is None:
        return ""
    recalled = _recalled_lessons_block(run_dir, budget_chars=800)
    if not recalled:
        return _CURATED_CONTRACT_RULES
    return _CURATED_CONTRACT_RULES + "\n" + recalled


def _recalled_lessons_block(run_dir: Path, *, budget_chars: int) -> str:
    try:
        from researchclaw.memory.lesson_index import recall_for_run, render_recall_block

        hits = recall_for_run(
            run_dir,
            stage_num=10,
            limit=5,
            budget_chars=budget_chars,
        )
        return render_recall_block(hits, budget_chars=budget_chars)
    except Exception:  # noqa: BLE001 - memory is an enhancement, never a blocker
        logger.debug("cross-run lesson recall skipped", exc_info=True)
        return ""


def _run_lessons_summary(run_dir: Path | None) -> str:
    """P-306/P-347: this run's Stage 10 lessons plus scoped cross-run recall.

    Once a run has recorded a hard-validation failure, its repair rounds
    should see it too; P-347 additionally appends project+topic scoped hits
    from the durable index (budget 600 chars, no code).
    """
    if run_dir is None:
        return ""
    path = Path(run_dir) / "evolution" / "lessons.jsonl"
    entries: list[str] = []
    seen: set[str] = set()
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        lines = []
    for line in lines[-20:]:
        try:
            entry = json.loads(line)
        except (TypeError, ValueError):
            continue
        if not isinstance(entry, dict):
            continue
        if int(entry.get("stage_num", 0) or 0) != 10:
            continue
        text = str(entry.get("description") or "").strip()
        if not text or text in seen:
            continue
        seen.add(text)
        gate = str(entry.get("gate") or "")
        files = entry.get("files") or []
        where = ", ".join(str(f) for f in files[:3]) if isinstance(files, list) else ""
        label = f"[{gate}] " if gate else ""
        suffix = f" ({where})" if where else ""
        entries.append(f"- {label}{text[:160]}{suffix}")
    body = ""
    if entries:
        body = (
            "## This run's recorded Stage 10 failures (avoid repeating them)\n"
            + "\n".join(entries[-5:])
            + "\n"
        )
    recalled = _recalled_lessons_block(Path(run_dir), budget_chars=600)
    return body + recalled


def _prior_success_block(run_dir: Path | None, metric: str, *, budget_chars: int = 400) -> str:
    """P-347 U-3: metadata-only reference from the last green run, if any."""
    if run_dir is None or not metric:
        return ""
    try:
        from researchclaw.memory.lesson_index import (
            memory_store_dir,
            project_key,
            read_run_topic,
            topic_key,
        )
        from researchclaw.pipeline.stage_fingerprint import load_success, render_success_block

        run_path = Path(run_dir)
        fp = load_success(
            project_key(run_path.parent),
            topic_key(read_run_topic(run_path)),
            metric,
            store_dir=memory_store_dir(run_path),
        )
        if fp is None:
            return ""
        return "\n" + render_success_block(fp, budget_chars=budget_chars) + "\n"
    except Exception:  # noqa: BLE001 - memory is an enhancement, never a blocker
        logger.debug("prior success block skipped", exc_info=True)
        return ""


def _entrypoint_skeleton(
    blueprint: dict[str, Any] | None, metric: str,
) -> str:
    """P-301: deterministic skeleton every entrypoint reply must contain."""
    names: list[str] = []
    if blueprint:
        for symbol in declared_symbols(blueprint, "main.py"):
            if (
                symbol.isidentifier()
                and symbol != "__main__"
                and symbol not in names
            ):
                names.append(symbol)
    if not names:
        names = ["main"]
    stubs = "\n".join(
        f"def {name}(...):\n    ...  # implement {name}\n" for name in names
    )
    metric_line, value_line = canonical_metric_lines(metric)
    metrics_json_example = (
        'print("METRICS_JSON: " + json.dumps({"metric": '
        f'{metric!r}, "value": value, "n_eval": n_eval, '
        '"per_condition": per_condition, "source": "measured", '
        '"aggregation": "mean"}))'
    )
    return (
        "\n## Required skeleton (keep every name and the guard)\n"
        "```python\n"
        f"{stubs}\n"
        'if __name__ == "__main__":\n'
        "    main()\n"
        "```\n"
        "## Metric lines (copy both lines verbatim)\n"
        "```python\n"
        f"{metric_line}\n"
        f"{value_line}\n"
        "```\n"
        "## METRICS_JSON line (one compact JSON line; macro mean over "
        "plan conditions)\n"
        "```python\n"
        f"{metrics_json_example}\n"
        "```\n"
        f"Before running, print one line starting with `METRIC_DEF: {metric}`.\n"
    )


def _request_repair_response(
    llm: LLMClient, system: str, user: str, *, max_tokens: int,
):
    """B-28: repair/fix calls continue a truncated reply.

    P-300: resending the same prompt produced the same truncation (run S and
    p297 both lost a round that way).  The continuation keeps the partial
    reply and asks the model to finish it.
    """
    resp = _chat_with_prompt(llm, system, user, max_tokens=max_tokens)
    truncated = bool(getattr(resp, "truncated", False)) or (
        getattr(resp, "finish_reason", "") == "length"
    )
    if truncated:
        logger.warning(
            "Stage 10 repair: response truncated — continuing from %d chars",
            len(str(getattr(resp, "content", "") or "")),
        )
        resp, truncated = _continue_truncated(
            llm, system, user, resp, max_tokens=max(32768, int(max_tokens)),
        )
        if truncated:
            logger.warning("Stage 10 repair: continuation still truncated")
    return resp


# P-325: run p323's per-file static repair received a 3.3k-char truncated
# data.py and rejected it, then burned the next two files on empty replies.
# The symbol path (P-235) and the main repair cycle (P-300) already continue
# truncated replies; per-file static repair must use the same policy.
_FILE_REPAIR_MAX_TOKENS = 16384


def _request_file_repair(llm: LLMClient, prompt: Any):
    """P-325: per-file static repair with continuation and a real budget."""
    return _request_repair_response(
        llm, prompt.system, prompt.user,
        max_tokens=_FILE_REPAIR_MAX_TOKENS,
    )


def _probe_block_edit_repair(
    llm: LLMClient,
    pm: PromptManager,
    name: str,
    source: str,
    issues_text: str,
) -> str | None:
    """P-300: repair a large file with ``@@EDIT``/``@@INSERT`` blocks only.

    Whole-file probe repairs of a 20 KB module truncated at 32 768 tokens and
    burned the round (B station 2026-12-06).  A block reply is proportional
    to the fix and leaves every untouched byte alone.
    """
    prompt = (
        f"The file `{name}` is large. Do NOT rewrite it.\n\n"
        f"## Issues to fix in `{name}`\n{issues_text}\n\n"
        f"## Current `{name}`\n```filename:{name}\n{source}\n```\n\n"
        "## Protocol\n"
        "Emit only edit blocks, one per change:\n"
        f"@@EDIT {name}\n---OLD---\n<exact existing lines>\n---NEW---\n"
        "<replacement lines>\n@@END\n"
        f"@@INSERT {name} after=<definition name or Class.method>\n---NEW---\n"
        "<new definition lines>\n@@END\n"
        "Copy the OLD block verbatim from the file above and keep every other "
        "line unchanged. Output no prose and no whole-file block."
    )
    try:
        resp = _chat_with_prompt(
            llm, pm.system("code_generation"), prompt, max_tokens=8192,
        )
        specs = patch_edit.parse_edit_reply(resp.content)
        result = patch_edit.apply_edits(source, specs, file_name=name)
    except patch_edit.PatchError as exc:
        logger.warning(
            "Stage 10: block-edit probe repair for %s failed: %s", name, exc,
        )
        return None
    except Exception as exc:  # noqa: BLE001 - a protocol problem must not end the round
        logger.warning(
            "Stage 10: block-edit probe repair for %s errored: %s", name, exc,
        )
        return None
    return result.text


def _probe_symbols_for_target(
    probe: Any, target: str, sources: dict[str, str] | None = None,
) -> list[str]:
    """P-311: the symbol a probe failure names inside *target*, if any."""
    files = [str(name) for name in (getattr(probe, "files", None) or [])]
    if target not in files:
        return []
    failing_file = str(getattr(probe, "target", "") or "")
    if failing_file and failing_file != target:
        return []
    code = str(getattr(probe, "code", "") or "")
    _prefix, _, symbol = code.partition(":")
    symbol = symbol.strip()
    if symbol.isidentifier():
        return [symbol]
    # P-393 (S-3): data entry steps have no ":" symbol; use the top-level data
    # entry definitions so a small symbol-level repair can run instead of
    # rewriting the whole module.
    if PROBE_REPAIR_RESILIENCE_ENABLED and code in (
        "dataset_shape", "dataset_none", "data_entry",
    ):
        return _probe_data_entry_symbols(str((sources or {}).get(target) or ""))
    return []


def _class_surface(code: str, symbol: str) -> dict[str, Any] | None:
    """P-377 (G-1): bases, methods, and class attributes of top-level *symbol*."""
    try:
        tree = ast.parse(str(code or ""))
    except SyntaxError:
        return None
    for node in tree.body:
        if not isinstance(node, ast.ClassDef) or node.name != symbol:
            continue
        bases = [ast.unparse(base) for base in node.bases]
        bases += [
            f"{kw.arg}={ast.unparse(kw.value)}" if kw.arg else ast.unparse(kw.value)
            for kw in node.keywords
        ]
        methods: set[str] = set()
        attrs: set[str] = set()
        for child in node.body:
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                methods.add(child.name)
            elif isinstance(child, ast.Assign):
                attrs.update(
                    target.id for target in child.targets
                    if isinstance(target, ast.Name)
                )
            elif isinstance(child, ast.AnnAssign) and isinstance(
                child.target, ast.Name
            ):
                attrs.add(child.target.id)
        return {"bases": bases, "methods": methods, "attrs": attrs}
    return None


def class_surface_regressions(before: str, after: str, symbol: str) -> list[str]:
    """P-377 (G-1): bases/members lost when a class symbol is rewritten.

    p375 onsite: the model's replacement for ``BaseMonitor`` dropped the
    ``nn.Module`` base and every helper method (``_as_batch`` / ``_bool_mask``
    / ...) while staying parseable, so the merge was accepted and the probe
    failed later at ``train`` (``model.parameters()``).  A class rewrite must
    keep every base, method, and class attribute that existed before;
    additions are allowed.  Non-class targets keep the P-311 behaviour.
    """
    old = _class_surface(before, symbol)
    if old is None:
        return []
    new = _class_surface(after, symbol)
    if new is None:
        return [f"{symbol}: class definition is missing after replacement"]
    issues: list[str] = []
    missing_bases = [base for base in old["bases"] if base not in new["bases"]]
    if missing_bases:
        issues.append(f"{symbol}: base class(es) lost: {', '.join(missing_bases)}")
    missing_methods = sorted(old["methods"] - new["methods"])
    if missing_methods:
        issues.append(f"{symbol}: method(s) lost: {', '.join(missing_methods)}")
    missing_attrs = sorted(old["attrs"] - new["attrs"])
    if missing_attrs:
        issues.append(f"{symbol}: attribute(s) lost: {', '.join(missing_attrs)}")
    return issues


def _replace_symbol(source: str, symbol: str, replacement: str) -> str | None:
    """P-311: swap one top-level definition, leaving every other line intact.

    P-377 (G-1): a class replacement must preserve the class surface (bases,
    methods, class attributes) of the definition it replaces.
    """
    try:
        tree = ast.parse(str(source or ""))
        new_tree = ast.parse(str(replacement or ""))
    except SyntaxError:
        return None
    defined = {
        node.name
        for node in new_tree.body
        if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
    }
    if symbol not in defined:
        return None
    target_node = next(
        (
            node
            for node in tree.body
            if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
            and node.name == symbol
        ),
        None,
    )
    if target_node is None:
        return None
    start = min(
        [target_node.lineno]
        + [decorator.lineno for decorator in getattr(target_node, "decorator_list", [])]
    )
    lines = str(source).splitlines(keepends=True)
    merged = (
        "".join(lines[: start - 1])
        + str(replacement).rstrip("\n")
        + "\n"
        + "".join(lines[target_node.end_lineno:])
    )
    if not _is_parseable(merged):
        return None
    surface_issues = class_surface_regressions(source, merged, symbol)
    if surface_issues:
        logger.warning(
            "Stage 10 symbol repair: rejected %s replacement — %s",
            symbol, "; ".join(surface_issues[:3]),
        )
        return None
    return merged


def _probe_symbol_repair(
    llm: LLMClient,
    pm: PromptManager,
    name: str,
    source: str,
    symbol: str,
    issues_text: str,
) -> str | None:
    """P-311: repair one definition of a large file instead of the whole file.

    p304: a 600-line ``monitors.py`` exhausted all three probe rounds because
    every whole-file reply truncated (3548→4113 chars).  One class fits one
    reply, and the splice is validated by ``compile``.
    """
    _prompt = pm.sub_prompt(
        "code_repair",
        fname=name,
        issues_text=issues_text,
        all_files_ctx="",
    )
    user = (
        f"Rewrite ONLY the top-level definition `{symbol}` in `{name}`.\n"
        "Output exactly one ```python block containing the complete "
        "definition (decorators included).\n"
        "Preserve every existing base class, method, and class attribute.\n"
        "Do not output imports, other definitions, or prose.\n\n"
        f"## Failure\n{issues_text}\n"
    )
    try:
        resp = _request_repair_response(
            llm, _prompt.system, user, max_tokens=16384,
        )
    except Exception:  # noqa: BLE001 - fall back to the whole-file path
        logger.debug("probe symbol repair request failed", exc_info=True)
        return None
    block = _extract_code_block(resp.content)
    if not block:
        return None
    return _replace_symbol(source, symbol, block)


def _probe_repair_code(content: str, target: str) -> str:
    """P-243 (H-4): accept only the block named for *target*.

    The bare ``_extract_code_block`` fallback could write another file's first
    fence into the target when the reply named the wrong file.  Ambiguous
    replies now skip the repair instead of corrupting the target.
    """
    block = _extract_named_block(content, target)
    if isinstance(block, str) and block.strip():
        return block
    return ""


def _contract_issues(
    files: dict[str, str], blueprint: dict[str, Any] | None,
    metric: str = "",
) -> list[str]:
    """P-231 (D-4): syntax + entrypoint + symbol checks in one place.

    Every late write (entrypoint regeneration, alignment regeneration, symbol
    repair) used to validate only the contract it was fixing, so fixing one
    silently broke the other.  Run O lost ``main``/``ExperimentRunner`` this
    way three times in a row.
    """
    problems: list[str] = []
    for name, code in sorted(files.items()):
        if not name.endswith(".py"):
            continue
        try:
            ast.parse(code)
        except SyntaxError as exc:
            problems.append(
                f"{name}: syntax error ({exc.msg}, line {exc.lineno})"
            )
    problems.extend(
        f"main.py: {issue}"
        for issue in _entrypoint_issues(
            files.get("main.py", ""), metric=metric or None,
        )
    )
    if blueprint:
        problems.extend(
            "symbol contract: " + str(getattr(failure, "detail", failure))
            for failure in check_symbol_contract(blueprint, files)
        )
    return list(dict.fromkeys(problems))


def _parses(code: str) -> bool:
    try:
        ast.parse(code)
    except SyntaxError:
        return False
    return True


def _entrypoint_contract_issues(code: str, metric: str) -> list[str]:
    """P-328/P-342: delegate to the shared contract check.

    The CodeAgent late-write guard calls the same function, so the two paths
    cannot drift in wording or strictness.
    """
    return entrypoint_contract_issues(code, metric)


# B-38 M1: preflight codes the legacy differential checks already report in
# their own wording.  Appending those again would only duplicate the prompt;
# the remaining codes are new coverage and join the rejection as-is.
_PREFLIGHT_DIFF_CODES = frozenset({
    "declared_file_missing",
    "signature_mismatch",
    "entrypoint_call_mismatch",
    "entrypoint_metric_unparseable",
    "no_compute_unit",
})


def _preflight_regressions(
    before: dict[str, str],
    after: dict[str, str],
    blueprint: dict[str, Any] | None,
    metric: str = "",
) -> list[str]:
    """Unified-preflight gaps introduced by a candidate write (B-38 M1)."""
    return [
        issue.as_text()
        for issue in introduced_preflight_issues(before, after, blueprint, metric)
        if issue.code in _PREFLIGHT_DIFF_CODES
    ]


def _new_contract_issues(
    before: dict[str, str],
    after: dict[str, str],
    blueprint: dict[str, Any] | None,
    metric: str = "",
) -> list[str]:
    """P-234: contract problems *introduced* by a change.

    Run R's attempt 1 rejected two valid ``main.py`` repairs because an
    unrelated ``data.py`` was already syntactically broken and missing nine
    declared symbols.  Blocking on inherited problems turns every later fix
    into a no-op; only regressions should block a write.  Symbols are compared
    per file so a partial improvement is never reported as a regression.
    """
    problems: list[str] = contract_delta_problems(before, after, blueprint, metric)
    # P-396 (S-2): reject a candidate that introduces config attribute reads
    # the project's statically enumerable config class does not declare.
    for _owner, _issues in sorted(
        config_contract_delta_problems(before, after).items()
    ):
        for _issue in _issues:
            problems.append(f"[config_contract] {_issue}")
    # P-297: reject a candidate write that introduces a stale local import.
    for issue in _introduced_import_issues(before, after):
        problems.append(f"[imports] {issue}")
    # P-299: reject a candidate write that breaks the data-entry return
    # contract (the probe would fail at dataset_shape hours later).
    for issue in _introduced_data_entry_issues(before, after):
        problems.append(f"[data_entry] {issue}")
    # P-303 (M3): reject a write that introduces a call-site arity mismatch.
    before_calls = set(call_site_issues(before))
    for issue in call_site_issues(after):
        if issue not in before_calls:
            problems.append(f"[call_site] {issue}")
    # B-38 M1: the unified preflight adds the gaps the legacy comparisons above
    # never covered (declared files, signature drift, entrypoint call arity vs.
    # the blueprint, unparseable METRIC_DEF, compute markers).
    problems.extend(_preflight_regressions(before, after, blueprint, metric))
    return problems


def _smoke_modules(
    files: dict[str, str], exp_dir: Path, *, timeout: int = 120,
) -> tuple[list[str], list[str]]:
    """P-231 (D-5): compile every delivered module and import it once.

    Returns ``(failures, warnings)``.  A compile error always fails the stage.
    An import error only fails it when the missing module is one of the
    delivered files; a third-party package absent from this host is an
    environment problem, so it stays a warning.

    ``compile`` runs in-process (no temporary files, no extra write site); the
    import runs in a child interpreter with ``cwd=exp_dir`` so experiment code
    cannot pollute the pipeline process.
    """
    import subprocess
    import sys

    modules = sorted(
        name[:-3] for name, code in files.items()
        if name.endswith(".py") and str(code).strip()
    )
    if not modules:
        return [], []
    for name in modules:
        try:
            compile(files[f"{name}.py"], f"{name}.py", "exec")
        except SyntaxError as exc:
            return [f"{name}.py: {exc.msg} (line {exc.lineno})"], []
    if not exp_dir.is_dir():
        return [], ["import smoke skipped: experiment directory missing"]
    try:
        imported = subprocess.run(
            [sys.executable, "-c", "import " + ", ".join(modules)],
            cwd=str(exp_dir), capture_output=True, text=True, timeout=timeout,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return [], [f"import smoke unavailable ({exc})"]
    if imported.returncode == 0:
        return [], []
    detail = (imported.stderr or "").strip()
    missing = [
        name for name in modules if f"No module named '{name}'" in detail
    ]
    if missing:
        return [f"import failed for delivered module(s): {', '.join(missing)}"], []
    # P-296: a delivered module may import a *renamed* module that was never
    # created (``experiment_config`` after ``config.py``).  Treat it as a
    # failure only when the missing name maps to a delivered module; a
    # genuinely absent third-party package stays a warning.
    absent = re.findall(r"No module named '([A-Za-z_][\w.]*)'", detail)
    for name in dict.fromkeys(absent):
        root = name.split(".", 1)[0]
        stem = _local_module_stem(root, modules)
        if not stem:
            continue
        referencing = [
            fname for fname, code in files.items()
            if fname.endswith(".py") and re.search(
                rf"^\s*(?:from\s+{re.escape(root)}\s+import|import\s+{re.escape(root)}\b)",
                code, re.MULTILINE,
            )
        ]
        if referencing:
            return [
                f"import failed: {', '.join(sorted(referencing))} import "
                f"missing local module '{root}' (delivered module is "
                f"'{stem}.py')"
            ], []
    tail = detail.splitlines()[-1] if detail else "unknown import error"
    return [], [f"import smoke warning: {tail[:200]}"]


def _local_module_stem(name: str, modules: list[str]) -> str:
    """P-296: map a missing module name to the delivered stem it renames."""
    lowered = name.lower()
    for stem in modules:
        candidate = stem.lower()
        if lowered == candidate:
            return stem
        for prefix in ("experiment_", "arc_", "project_"):
            if lowered == prefix + candidate:
                return stem
        if lowered.endswith("_" + candidate) or lowered.startswith(candidate + "_"):
            return stem
    return ""


def _generate_entrypoint(
    llm: LLMClient,
    pm: PromptManager,
    *,
    topic: str,
    metric: str,
    files: dict[str, str],
    exp_plan: str = "",
    max_attempts: int = 2,
    blueprint: dict[str, Any] | None = None,
    extra_issues: list[str] | None = None,
    samples: int = 1,
    stage_dir: Path | None = None,
) -> str:
    """B-29: ask for one complete ``main.py`` that satisfies the contract.

    Returns "" when every attempt fails.  The prompt lists the other modules so
    the entrypoint imports them instead of re-implementing their logic, and
    (P-231 D-2) the names the blueprint assigns to ``main.py`` itself — a thin
    driver cannot satisfy those, so hiding them made every regeneration drop
    them.

    P-326: ``extra_issues`` carries rejections that only the caller can see —
    the cross-file call-site check runs after this function returns, so the
    model used to retry without knowing why its candidate was refused.
    """
    system = pm.system("code_generation")
    contract = (
        symbol_contract_block(blueprint, files, limit_files={"main.py"})
        if blueprint else ""
    )
    # P-301: the reply must contain the declared names and the guard; a
    # deterministic skeleton keeps the model from dropping them again.
    contract = (contract or "") + _entrypoint_skeleton(blueprint, metric)
    # P-321: the first attempt must know why the current main.py is rejected;
    # otherwise a correct rewrite cannot target the actual contract gap.
    prompt_issues: list[str] | None = [
        *_entrypoint_contract_issues(files.get("main.py", ""), metric),
        *(extra_issues or []),
    ] or None
    for attempt in range(1, max_attempts + 1):
        budget = (
            ENTRYPOINT_MAX_TOKENS if attempt == 1
            else ENTRYPOINT_RETRY_MAX_TOKENS
        )
        user = build_entrypoint_prompt(
            topic=topic,
            metric=metric,
            files=files,
            exp_plan=exp_plan,
            previous_issues=prompt_issues,
            symbol_contract=contract,
        )
        issues: list[str] = []
        chosen = ""
        for _sample in range(1, max(1, int(samples)) + 1):
            _sample_t0 = time.time()
            resp = _chat_with_prompt(llm, system, user, max_tokens=budget)
            truncated = bool(getattr(resp, "truncated", False)) or (
                getattr(resp, "finish_reason", "") == "length"
            )
            if truncated and budget < ENTRYPOINT_RETRY_MAX_TOKENS:
                logger.warning(
                    "Stage 10: entrypoint attempt %d truncated — escalating to %d",
                    attempt, ENTRYPOINT_RETRY_MAX_TOKENS,
                )
                resp = _chat_with_prompt(
                    llm, system, user, max_tokens=ENTRYPOINT_RETRY_MAX_TOKENS,
                )
            # P-240: the model may answer with the repo's ``filename:main.py``
            # fence protocol.  ``_extract_code_block`` would then keep the marker
            # line as code and report "invalid syntax (line 1)" on a correct reply
            # (observed twice on the B-station run), so try the named block first.
            code = _extract_named_block(resp.content, "main.py") or _extract_code_block(
                resp.content
            )
            issues = _assess_entrypoint_sample(code, blueprint, metric)
            if issues and any("syntax error" in issue for issue in issues):
                # P-321: a leading ``main.py:`` marker is not valid Python but
                # survives the filename-line stripper; retry without it before
                # rejecting an otherwise valid reply.
                cleaned = strip_entrypoint_marker(code)
                if cleaned != code:
                    code = cleaned
                    issues = _assess_entrypoint_sample(
                        code, blueprint, metric,
                    )
            if stage_dir is not None:
                _record_repair_trace(
                    stage_dir,
                    phase="entrypoint_sample",
                    file="main.py",
                    attempt=attempt,
                    max_attempts=max_attempts,
                    response=resp.content,
                    model=str(getattr(resp, "model", "") or ""),
                    truncated=getattr(resp, "truncated", None),
                    extra={
                        "sample": _sample,
                        "samples": samples,
                        "sample_elapsed_ms": round(
                            (time.time() - _sample_t0) * 1000, 1,
                        ),
                    },
                )
            if code.strip() and not issues:
                chosen = code
                break
        if chosen:
            logger.info(
                "Stage 10: entrypoint generated on attempt %d (%d chars, "
                "%d sample(s))",
                attempt, len(chosen), _sample,
            )
            return chosen
        logger.warning(
            "Stage 10: entrypoint attempt %d rejected: %s%s",
            attempt,
            "; ".join(issues) or "empty output",
            (
                f" (first line: {code.splitlines()[0][:80]!r})"
                if code.strip() else ""
            ),
        )
        if attempt == 1:
            # B-39 M3 (P-340): the B station rejected two dedicated rewrites.
            # Prefer the deterministic driver over a second LLM round, but
            # only when it satisfies the same entrypoint/symbol contract.
            # P-342: a last-good checkpoint is the safest driver of all.
            from researchclaw.pipeline import entrypoint_checkpoint

            _loaded = (
                entrypoint_checkpoint.load(
                    stage_dir, metric=metric, blueprint=blueprint,
                )
                if stage_dir is not None else None
            )
            synthesized = (
                _loaded[0] if _loaded is not None
                else synthesize_entrypoint(files, metric)
            )
            lost = (
                missing_symbols(blueprint, "main.py", synthesized)
                if blueprint and synthesized else []
            )
            if (
                synthesized
                and not lost
                and not _entrypoint_contract_issues(synthesized, metric)
            ):
                logger.warning(
                    "Stage 10: using %s entrypoint template after "
                    "the first rejected rewrite",
                    "last-good" if _loaded is not None else "synthesized",
                )
                return synthesized
        prompt_issues = [*issues, *(extra_issues or [])] or None
    return ""


def _assess_entrypoint_sample(
    code: str,
    blueprint: dict[str, Any] | None,
    metric: str,
) -> list[str]:
    """P-342: one mechanical judge for every entrypoint sample.

    Entrypoint contract + declared symbols only.  Cross-file and introduced
    contract problems stay at the ``_ensure_entrypoint`` write gate so P-326
    can feed those reasons back to the model before deterministic recovery
    (moving them here pre-empted that retry, P-326 regression).
    """
    issues = list(_entrypoint_contract_issues(code, metric))
    if blueprint:
        # P-231 (D-2/D-4): a candidate that drops the file's own declared
        # symbols is rejected here instead of being written and repaired.
        missing = missing_symbols(blueprint, "main.py", code)
        if missing:
            issues.append(
                "main.py must define these declared names: "
                + ", ".join(missing)
            )
    return issues


def _ensure_entrypoint(
    files: dict[str, str],
    *,
    llm: LLMClient | None,
    pm: PromptManager,
    topic: str,
    metric: str,
    exp_dir: Path,
    exp_plan: str = "",
    blueprint: dict[str, Any] | None = None,
    best_of: int = 1,
    stage_dir: Path | None = None,
) -> dict[str, str]:
    """B-29: make ``main.py`` runnable without discarding what it already has.

    A truncated-but-parseable ``main.py`` (no ``__main__`` guard, no
    ``METRIC_DEF``) would otherwise only be caught by the exit gate, after the
    whole stage has already spent hours.

    P-231 (D-1): a missing guard is a structural gap, so it is patched in
    place.  Regenerating the file is the last resort: in run O the rewrite
    replaced a 362-line, symbol-complete ``main.py`` with a 101-line stub,
    turning one contract failure into a different one.
    """
    issues = _entrypoint_contract_issues(files.get("main.py", ""), metric)
    if not issues:
        return files

    # P-321: experiment/main.py is what Stage 12 executes.  p318 kept a stale
    # in-memory main.py (no guard) while the disk copy was contract-complete,
    # so the repair never targeted the real gaps.  Adopt the disk copy when it
    # is at least as complete and introduces no new contract violations.
    try:
        disk_code = (exp_dir / "main.py").read_text(encoding="utf-8")
    except OSError:
        disk_code = ""
    if disk_code and disk_code != files.get("main.py", ""):
        disk_issues = _entrypoint_contract_issues(disk_code, metric)
        adoptable = (
            not any("syntax error" in issue for issue in disk_issues)
            and len(disk_issues) <= len(issues)
        )
        if adoptable and blueprint:
            lost = (
                set(missing_symbols(blueprint, "main.py", disk_code))
                - set(missing_symbols(blueprint, "main.py", files.get("main.py", "")))
            )
            adoptable = not lost
        if adoptable:
            logger.warning(
                "Stage 10: adopting experiment/main.py from disk "
                "(%d -> %d contract issues)",
                len(issues), len(disk_issues),
            )
            files["main.py"] = disk_code
            issues = disk_issues
            if not issues:
                return files

    logger.warning(
        "Stage 10: entrypoint contract unmet (%s); repairing main.py",
        "; ".join(issues),
    )

    code = ""
    # P-321: silent handlers are a hard contract finding, but their remedy is
    # deterministic (add a WARN line), so annotate them before spending an LLM
    # round.  p318's disk main.py had exactly two such handlers.
    annotated = annotate_silent_handlers(files.get("main.py", ""))
    base_src = annotated if annotated is not None else files.get("main.py", "")
    if annotated is not None and not _entrypoint_contract_issues(annotated, metric):
        code = annotated
        logger.info("Stage 10: annotated silent exception handlers in main.py")
    if not code:
        patched = patch_entrypoint_guard(base_src, metric)
        if patched is not None and not _entrypoint_contract_issues(patched, metric):
            code = patched
            logger.info(
                "Stage 10: entrypoint patched in place (%d -> %d chars)%s",
                len(files.get("main.py", "")), len(patched),
                " after annotating silent handlers" if annotated is not None else "",
            )

    if not code and llm is not None:
        code = _generate_entrypoint(
            llm, pm, topic=topic, metric=metric, files=files,
            exp_plan=exp_plan, blueprint=blueprint,
            samples=max(1, int(best_of)),
            stage_dir=stage_dir,
        )
    if not code:
        # B-30: last resort — a thin driver over an existing entry function.
        code = synthesize_entrypoint(files, metric) or ""
        if code:
            logger.warning(
                "Stage 10: using auto-generated entrypoint driver over "
                "existing modules"
            )
        else:
            logger.error(
                "Stage 10: dedicated entrypoint generation failed and no "
                "module exposes an entry function (%s)",
                "; ".join(_entrypoint_contract_issues(
                    files.get("main.py", ""), metric,
                )),
            )
            return files

    # P-231 (D-4) / P-234: validate the candidate before writing, but only
    # reject issues the candidate *introduced*.  Run R's attempt 1 threw away
    # two valid main.py repairs because an unrelated data.py was already
    # broken, which cost 5 h 21 min.
    candidate = dict(files)
    candidate["main.py"] = code
    problems = _new_contract_issues(files, candidate, blueprint, metric)
    if problems:
        logger.error(
            "Stage 10: entrypoint candidate rejected before write (%s) — "
            "keeping the previous main.py",
            "; ".join(problems[:4]),
        )
        # P-326: the cross-file call-site check runs after generation, so the
        # model never saw why its complete-looking candidate was refused
        # (p323: ``run_evaluation(cfg=...)`` against a config-only signature).
        # Feed the rejection back once before deterministic recovery.
        if llm is not None:
            retry_code = _generate_entrypoint(
                llm, pm, topic=topic, metric=metric, files=files,
                exp_plan=exp_plan, blueprint=blueprint,
                max_attempts=1, extra_issues=problems,
            )
            retry_candidate = dict(files)
            retry_candidate["main.py"] = retry_code
            retry_problems = (
                _new_contract_issues(files, retry_candidate, blueprint, metric)
                if retry_code.strip() else problems
            )
            if retry_code.strip() and not retry_problems:
                logger.warning(
                    "Stage 10: entrypoint retry with rejection reasons "
                    "accepted (%d chars)",
                    len(retry_code),
                )
                code = retry_code
                problems = []
        if problems:
            # P-307 (C-3): the rejected candidate must not leave an entrypoint
            # the contract already rejects.  Recover deterministically before
            # giving up.
            for _label, _fallback in _entrypoint_recovery_candidates(
                files, metric, stage_dir=stage_dir,
            ):
                _recovered = dict(files)
                _recovered["main.py"] = _fallback
                if _new_contract_issues(files, _recovered, blueprint, metric):
                    continue
                files["main.py"] = _fallback
                try:
                    exp_dir.mkdir(parents=True, exist_ok=True)
                    (exp_dir / "main.py").write_text(_fallback, encoding="utf-8")
                except OSError as exc:
                    logger.warning(
                        "Stage 10: could not write recovered main.py: %s", exc,
                    )
                logger.warning(
                    "Stage 10: entrypoint recovered with a %s (%d chars)",
                    _label, len(_fallback),
                )
                return files
            return files

    files["main.py"] = code
    try:
        exp_dir.mkdir(parents=True, exist_ok=True)
        (exp_dir / "main.py").write_text(code, encoding="utf-8")
    except OSError as exc:
        logger.warning("Stage 10: could not write generated main.py: %s", exc)
    # P-342: freeze the first contract-complete entrypoint of this stage.
    if stage_dir is not None:
        try:
            from researchclaw.pipeline import entrypoint_checkpoint

            entrypoint_checkpoint.save(
                stage_dir, code, source="repair", metric=metric,
                blueprint=blueprint,
            )
        except Exception:  # noqa: BLE001 - checkpoint must never block the stage
            logger.debug("could not save entrypoint checkpoint", exc_info=True)
    try:
        _append_progress_step(
            exp_dir.parent,
            step_id="entrypoint",
            variant="stage",
            status="done",
            inputs_digest=_progress_digest(topic + "\n---\n" + metric),
            outputs={"main.py": _progress_digest(code)},
        )
    except Exception:  # noqa: BLE001 - journal is best-effort
        logger.debug("could not journal stage entrypoint", exc_info=True)
    return files


def _contract_violations_by_file(
    failures: list[Any],
) -> dict[str, list[str]]:
    """Turn symbol/signature/call failures into ``{file: [issue, ...]}``."""
    violations: dict[str, list[str]] = {}
    for failure in failures:
        code = str(getattr(failure, "code", "") or "")
        detail = str(getattr(failure, "detail", "") or "")
        if code in ("blueprint_signature_mismatch", "entrypoint_call_mismatch"):
            name, _, issue = detail.partition(":")
            if name.strip() and issue.strip():
                violations.setdefault(name.strip(), []).append(issue.strip())
            continue
        for item in detail.split(":", 1)[-1].split(","):
            name, _, symbol = item.strip().partition(":")
            if name.strip() and symbol.strip():
                violations.setdefault(name.strip(), []).append(symbol.strip())
    return violations


def _is_large_file(code: str, symbols: list[str] | None = None) -> bool:
    """P-235 (C-1): files whose whole-file round trip cannot fit one reply."""
    if len(str(code or "")) > LARGE_FILE_BYTES:
        return True
    return len(symbols or ()) >= LARGE_FILE_SYMBOLS


def _continue_truncated(
    llm: LLMClient,
    system: str,
    prompt: str,
    resp: Any,
    *,
    max_tokens: int = 32768,
) -> tuple[Any, bool]:
    """P-235 (C-4): splice a continuation onto a truncated reply.

    Returns ``(merged_response, still_truncated)``.
    """
    partial = str(getattr(resp, "content", "") or "")
    cont = _chat_continuation(
        llm, system, prompt, partial, max_tokens=max_tokens,
    )
    text = partial + str(getattr(cont, "content", "") or "")
    still = bool(getattr(cont, "truncated", False)) or (
        getattr(cont, "finish_reason", "") == "length"
    )
    merged = _ResponseView(
        content=text,
        truncated=still,
        finish_reason="length" if still else "stop",
        model=str(getattr(cont, "model", "") or ""),
        prompt_tokens=int(getattr(resp, "prompt_tokens", 0) or 0)
        + int(getattr(cont, "prompt_tokens", 0) or 0),
        completion_tokens=int(getattr(resp, "completion_tokens", 0) or 0)
        + int(getattr(cont, "completion_tokens", 0) or 0),
        total_tokens=int(getattr(resp, "total_tokens", 0) or 0)
        + int(getattr(cont, "total_tokens", 0) or 0),
    )
    merged.continuation_used = True
    return merged, still


def _entrypoint_recovery_candidates(
    files: dict[str, str], metric: str, *,
    stage_dir: Path | None = None,
) -> list[tuple[str, str]]:
    """P-307 (C-3): deterministic replacements for a rejected entrypoint.

    Order matters: patching the previous file keeps its code; synthesis is a
    fresh thin driver over the existing modules.  Both are validated by the
    caller against the same contract that rejected the candidate.
    P-342 (ADD F-6): the last-good checkpoint is also a candidate, so the
    P-326 recovery path can reach it too.
    """
    candidates: list[tuple[str, str]] = []
    previous = str(files.get("main.py") or "")
    if previous:
        patched = patch_entrypoint_guard(previous, metric)
        if patched and patched != previous:
            candidates.append(("patched previous", patched))
    synthesized = synthesize_entrypoint(files, metric)
    if synthesized and synthesized != previous:
        candidates.append(("synthesized driver", synthesized))
    if stage_dir is not None:
        from researchclaw.pipeline import entrypoint_checkpoint

        loaded = entrypoint_checkpoint.load(stage_dir, metric=metric)
        if loaded is not None and loaded[0] != previous:
            candidates.append(("last-good checkpoint", loaded[0]))
    return candidates


class _ResponseView:
    """Minimal stand-in for an LLM response after continuation splicing."""

    def __init__(self, **fields: Any) -> None:
        self.__dict__.update(fields)


def _valid_single_file(name: str, code: str, metric: str = "") -> bool:
    """Syntax + entrypoint validation for a single per-file repair reply."""
    if not str(code or "").strip():
        return False
    if not _is_parseable(code, name):
        logger.warning(
            "Stage 10 repair: ignoring syntax-invalid %s", name,
        )
        return False
    if name == "main.py":
        issues = _entrypoint_issues(code, metric=metric or None)
        if issues:
            logger.warning(
                "Stage 10 repair: ignoring main.py that breaks the entrypoint "
                "contract (%s)", "; ".join(issues),
            )
            return False
    return True


def _top_level_defs(code: str) -> list[tuple[str, int, int]]:
    """``(name, start_line, end_line)`` for insertion anchors (P-236 D-5)."""
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return []
    return [
        (node.name, int(node.lineno),
         int(getattr(node, "end_lineno", node.lineno)))
        for node in tree.body
        if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
    ]


_FENCED_PYTHON_RE = re.compile(
    r"```(?:python|py)?[ \t]*\n(.*?)```", re.DOTALL,
)


_SYMBOL_ENTRY_RE = re.compile(r"missing symbol\s+`?([A-Za-z_]\w*)`?")


def _no_new_diagnosis(previous: str, current: str) -> bool:
    """P-308 (M5): the round would start from the same diagnosis."""
    return bool(previous) and previous == current


def _repair_regressed(before_errors: int, after_errors: int) -> bool:
    """P-308 (M5): a repair that adds errors must not be accepted."""
    return after_errors > before_errors


def _is_small_file(source: str, *, max_lines: int = 120) -> bool:
    """P-308 (M2): small files are repaired whole, never via block edits."""
    text = str(source or "")
    return bool(text.strip()) and len(text.splitlines()) <= max_lines


def _symbol_names(entries: list[str]) -> list[str]:
    """P-307: turn ``missing symbol Foo`` rows into plain identifiers."""
    names: list[str] = []
    for entry in entries:
        text = str(entry)
        match = _SYMBOL_ENTRY_RE.search(text) or re.search(
            r"`([A-Za-z_]\w*)`", text,
        )
        if match is None:
            continue
        name = match.group(1)
        if name.isidentifier():
            names.append(name)
    return list(dict.fromkeys(names))


def _symbol_slice_repair(
    name: str,
    source: str,
    symbols: list[str],
    *,
    llm: LLMClient,
    pm: PromptManager,
    max_symbols: int = 4,
) -> str | None:
    """P-307 (C-3): recover a large-file symbol repair one symbol at a time.

    A truncated or protocol-violating block edit used to end the attempt.  A
    reply sized for a single definition rarely truncates, so ask per symbol
    and append only blocks that parse and define the requested name.
    """
    if not symbols:
        return None
    system = pm.system("code_generation")
    blocks: list[str] = []
    for symbol in symbols[:max_symbols]:
        prompt = (
            f"The file `{name}` is missing the top-level definition "
            f"`{symbol}`.\n"
            "Output ONLY that definition inside one ```python block.\n\n"
            "## Rules\n"
            "1. No imports, no other definitions, no explanatory prose\n"
            "2. The definition must be complete and syntactically valid\n"
            "3. Keep it self-contained (no references to undefined names)\n"
        )
        try:
            resp = _chat_with_prompt(llm, system, prompt, max_tokens=8192)
        except Exception:  # noqa: BLE001 - one bad slice must not end repair
            logger.debug("symbol slice request failed for %s", symbol, exc_info=True)
            continue
        for body in _FENCED_PYTHON_RE.findall(str(resp.content or "")):
            body = body.strip("\n")
            try:
                tree = ast.parse(body)
            except SyntaxError:
                continue
            defined = {
                node.name
                for node in tree.body
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
            }
            defined |= {
                target.id
                for node in tree.body
                if isinstance(node, ast.Assign)
                for target in node.targets
                if isinstance(target, ast.Name)
            }
            if symbol in defined:
                blocks.append(body)
                break
    if not blocks:
        return None
    merged = source.rstrip() + "\n\n\n" + "\n\n".join(blocks) + "\n"
    if not _is_parseable(merged, name):
        return None
    return merged


def _repair_large_file_for_symbols(
    name: str,
    files: dict[str, str],
    symbols: list[str],
    contract_block: str,
    *,
    stage_dir: Path,
    llm: LLMClient,
    pm: PromptManager,
    metric: str = "",
) -> str | None:
    """P-236 (D-5): add missing definitions with ``@@INSERT``, never rewrite.

    Run S's 33.9 KB monitors.py truncated on every whole-file round.  Adding
    only the missing definitions keeps the reply proportional to the fix and
    leaves every existing byte untouched.
    """
    source = files[name]
    spans = _top_level_defs(source)
    anchors = "\n".join(
        f"- {symbol}: lines {start}-{end}" for symbol, start, end in spans
    ) or "- (none — the file has no top-level definition)"
    prompt = (
        f"The file `{name}` is large. Do NOT rewrite it; add only the missing "
        "top-level definitions.\n\n"
        "## Symbol contract\n"
        f"{contract_block}\n\n"
        f"## Missing in `{name}`\n"
        f"- {name}: {', '.join(symbols)}\n\n"
        "## Current top-level definitions (pick one insertion anchor)\n"
        f"{anchors}\n\n"
        "## Output protocol (mandatory)\n"
        f"@@INSERT {name} after=<one of the names above>\n---NEW---\n"
        "<complete definition with a real implementation>\n@@END\n\n"
        "## Rules\n"
        "1. Output only @@INSERT blocks; never return the whole file\n"
        "2. Add every missing symbol with a real implementation\n"
        "3. Do not modify existing code, imports or names\n"
    )
    system = pm.system("code_generation")
    resp = _chat_with_prompt(llm, system, prompt, max_tokens=8192)
    code: str | None = None
    reason = "unusable_reply"
    edits_requested = 0
    truncated = bool(getattr(resp, "truncated", False)) or (
        getattr(resp, "finish_reason", "") == "length"
    )
    if truncated:
        reason = "truncated_after_escalation"
    else:
        clean, _preamble = patch_edit.strip_reply_protocol(resp.content)
        _kind, err, _meta = patch_edit.classify_reply(resp.content)
        if err is None and patch_edit.has_edit_markers(clean):
            try:
                specs = [
                    spec
                    for spec in patch_edit.parse_edit_reply(clean)
                    if spec.file.replace("\\", "/").split("/")[-1] == name
                ]
                edits_requested = len(specs)
                allowed_anchors = {symbol for symbol, _, _ in spans}
                specs = [spec for spec in specs if spec.after in allowed_anchors]
                if specs:
                    result = patch_edit.apply_edits(
                        source, specs, file_name=name,
                    )
                    if _valid_single_file(name, result.text, metric=metric):
                        code = result.text
                        reason = "repaired"
                else:
                    reason = "anchor_missing"
            except patch_edit.PatchError as exc:
                reason = exc.code + (
                    f": {exc.detail}" if exc.detail else ""
                )
        elif err is None:
            reason = "protocol_violation: whole file returned for a large file"
    try:
        _record_repair_trace(
            stage_dir,
            phase="symbol_contract",
            file=name,
            prompt=prompt,
            response=resp.content,
            model=str(getattr(resp, "model", "") or ""),
            truncated=getattr(resp, "truncated", None),
            accepted=[name] if code else [],
            rejected=[] if code else [name],
            reason=reason,
            extra={
                "missing": {name: symbols},
                "target_bytes": len(source),
                "large_file": True,
                "protocol": "block_edit",
                "edits_requested": edits_requested,
                "response_excerpt": patch_edit.excerpt(resp.content),
            },
        )
    except Exception:  # noqa: BLE001 - trace is best-effort
        logger.debug("could not record large symbol repair", exc_info=True)
    if code is None:
        logger.error(
            "Stage 10: large symbol repair for %s produced no usable edit (%s)",
            name, reason,
        )
        # P-307 (C-3): fall back to per-symbol slices before ending the attempt.
        _sliced = _symbol_slice_repair(
            name, source, _symbol_names(symbols), llm=llm, pm=pm,
        )
        if _sliced and _valid_single_file(name, _sliced, metric=metric):
            code = _sliced
            reason = "repaired_by_symbol_slices"
            logger.warning(
                "Stage 10: %s recovered with %d symbol slice(s)",
                name, min(len(symbols), 4),
            )
    return code


def _repair_one_file_for_symbols(
    name: str,
    files: dict[str, str],
    symbols: list[str],
    contract_block: str,
    *,
    stage_dir: Path,
    llm: LLMClient,
    pm: PromptManager,
    force_rewrite: bool = False,
    metric: str = "",
) -> str | None:
    """Ask for one complete file that satisfies the declared contract.

    One file per request keeps the reply inside the output budget: the five
    files of run O needed ~60 KB of code, which truncated at 32 768 twice per
    attempt.  A second truncation ends the attempt for this file instead of
    resending the same prompt — the same reply is the expected outcome.
    ``force_rewrite`` disables the large-file ``@@INSERT`` path because a
    signature change has to edit an existing definition, not add a new one.
    """
    violations = "\n".join(f"- {item}" for item in symbols)
    heading = (
        "Violations"
        if any(
            "signature" in item or "call passes" in item or "call misses" in item
            for item in symbols
        )
        else "Missing"
    )
    prompt = (
        "The delivered code violates the architecture blueprint contract.\n\n"
        "## Symbol contract\n"
        f"{contract_block}\n\n"
        f"## {heading} in `{name}`\n"
        f"{violations}\n\n"
        f"## Current `{name}`\n"
        f"```filename:{name}\n{files[name]}\n```\n\n"
        "## Rules\n"
        "1. Define every missing symbol with a real implementation\n"
        "2. If a symbol exists with the wrong signature, or a call passes the "
        "wrong number of arguments, change only the signature/call to match "
        "the blueprint; do not add required parameters\n"
        "3. Change nothing else — same imports, same existing classes and "
        "functions, same public names\n"
        "4. Keep the file complete and runnable\n"
        f"5. Output ONLY `{name}` as one ```filename:{name}``` block\n"
    )
    system = pm.system("code_generation")
    _large = _is_large_file(files[name], symbols) and not force_rewrite
    if _large:
        # P-236 (D-5): a large file gets @@INSERT definitions, not a rewrite.
        return _repair_large_file_for_symbols(
            name, files, symbols, contract_block,
            stage_dir=stage_dir, llm=llm, pm=pm, metric=metric,
        )
    if not force_rewrite:
        # P-286 / D-286-4: do not repeat a protocol that just failed for this
        # model. Whole-file repair can switch to block_edit; block_edit on a
        # large file cannot safely rewrite and is left to the repair budget.
        try:
            from researchclaw.experiment.isolation import select_repair_protocol
            from researchclaw.pipeline.repair_trace import load as _load_trace

            _selection = select_repair_protocol(
                _load_trace(stage_dir),
                preferred="whole_file",
                model=str(getattr(llm, "model", "") or ""),
            )
        except Exception:  # noqa: BLE001 - selection is advisory
            _selection = {"action": "keep"}
        if _selection.get("action") == "switch":
            # P-308 (M2): block edits are reserved for large files.  On a small
            # file a whole-file reply is the more reliable format (Aider
            # benchmark: 46% vs 30% for the weaker model), so a previous
            # whole-file failure is not a reason to switch here.
            if _is_small_file(files[name]):
                logger.warning(
                    "P-308: keeping whole-file repair for small file %s "
                    "(block_edit is reserved for large files)", name,
                )
            else:
                logger.warning(
                    "P-286: whole-file repair failed previously; switching to "
                    "block_edit for %s",
                    name,
                )
                return _repair_large_file_for_symbols(
                    name, files, symbols, contract_block,
                    stage_dir=stage_dir, llm=llm, pm=pm, metric=metric,
                )
        if _selection.get("action") == "abort":
            logger.error(
                "P-286: aborting repair for %s after consecutive "
                "whole-file protocol failure",
                name,
            )
            return None
    resp = _chat_with_prompt(llm, system, prompt, max_tokens=16384)
    truncated = bool(getattr(resp, "truncated", False)) or (
        getattr(resp, "finish_reason", "") == "length"
    )
    continuations = 0
    if truncated:
        # P-235 (C-4): continue the partial reply instead of resending the
        # same prompt — run S re-sent it four times and truncated each time.
        logger.warning(
            "Stage 10: symbol repair for %s truncated — continuing from %d "
            "chars", name, len(str(getattr(resp, "content", "") or "")),
        )
        resp, truncated = _continue_truncated(
            llm, system, prompt, resp, max_tokens=32768,
        )
        continuations = 1
    code = None
    if not truncated:
        # P-231: a reply without the requested ``filename:`` marker (or a
        # single block, which the extractor renames to main.py) is read back
        # as the file we asked about instead of being discarded.
        rescued = _extract_named_block(resp.content, name)
        if rescued is not None and _valid_single_file(name, rescued, metric=metric):
            code = rescued
    try:
        _record_repair_trace(
            stage_dir,
            phase="symbol_contract",
            file=name,
            prompt=prompt,
            response=resp.content,
            model=str(getattr(resp, "model", "") or ""),
            truncated=getattr(resp, "truncated", None),
            accepted=[name] if code else [],
            rejected=[] if code else [name],
            reason=(
                "truncated_after_escalation" if truncated
                else "repaired" if code
                else "unusable_reply"
            ),
            extra={
                "missing": {name: symbols},
                "target_bytes": len(files[name]),
                "large_file": _large,
                "protocol": "block_edit" if _large else "whole_file",
                "continuations": continuations,
            },
        )
    except Exception:  # noqa: BLE001 - trace is best-effort
        logger.debug("could not record symbol repair", exc_info=True)
    if code is None:
        logger.error(
            "Stage 10: symbol repair for %s produced no usable file (%s)",
            name,
            "truncated after escalation" if truncated else "reply rejected",
        )
    return code


def _ensure_symbol_contract(
    files: dict[str, str],
    *,
    stage_dir: Path,
    exp_dir: Path,
    llm: LLMClient | None,
    pm: PromptManager,
    topic: str,
    metric: str = "",
) -> dict[str, str]:
    """P-229: re-check the symbol contract after late entrypoint rewrites.

    ``_ensure_entrypoint`` and the alignment regen run *after* the earlier
    symbol checks, so run M shipped a main.py missing four declared symbols
    and only the exit gate noticed.  One targeted repair per affected file is
    attempted here; a second failure is deliberately left to the exit gate.
    """
    if llm is None:
        return files
    blueprint = load_blueprint(stage_dir)
    if not blueprint:
        return files
    failures = check_symbol_contract(blueprint, files)
    if not failures:
        return files

    violations = _contract_violations_by_file(failures)
    affected = {name for name in violations if name in files}
    if not affected:
        return files
    logger.warning(
        "Stage 10: contract broken after late rewrite: %s",
        "; ".join(
            f"{name}: {', '.join(items)}"
            for name, items in sorted(violations.items())
        ),
    )

    contract_block = symbol_contract_block(
        blueprint, files, limit_files=affected,
    )
    repaired: dict[str, str] = {}
    for name in sorted(affected):
        code = _repair_one_file_for_symbols(
            name, files, violations[name], contract_block,
            stage_dir=stage_dir, llm=llm, pm=pm,
            force_rewrite=any(
                "signature" in item or "call " in item
                for item in violations[name]
            ),
            metric=metric,
        )
        if code is not None:
            repaired[name] = code

    # P-234: accept each repaired file on its own merits.  Run R's attempt 1
    # threw away a fully repaired main.py because an unrelated data.py still
    # missed nine symbols, so no fix could ever land.
    accepted: dict[str, str] = {}
    for name, code in repaired.items():
        if file_contract_violations(blueprint, name, code):
            continue
        if name == "main.py" and _entrypoint_issues(
            code, metric=metric or None,
        ):
            continue
        accepted[name] = code

    # B-38 M3: the symbol repair is one round; accept it only when the full
    # preflight gains no new issue, otherwise restore every file in the round.
    _sym_before = validate_stage10_candidate(
        files, blueprint, metric, exp_dir=exp_dir,
    )
    _sym_candidate = _merge_repair_files(files, accepted)
    _sym_after = validate_stage10_candidate(
        _sym_candidate, blueprint, metric, exp_dir=exp_dir,
    )
    _sym_introduced = new_issue_keys(_sym_after, _sym_before)
    if _sym_introduced:
        merged = files
        try:
            _record_repair_trace(
                stage_dir,
                phase="symbol_contract",
                reason="preflight_regression",
                accepted=[],
                rejected=sorted(accepted),
                extra={
                    "introduced": sorted({
                        code for code, _, _ in _sym_introduced
                    }),
                    "before_digest": issue_digest(_sym_before),
                    "after_digest": issue_digest(_sym_after),
                },
            )
        except Exception:  # noqa: BLE001 - trace is best-effort
            logger.debug("could not record symbol rollback", exc_info=True)
    else:
        merged = _sym_candidate
    remaining = check_symbol_contract(blueprint, merged)
    if not accepted:
        detail = "; ".join(
            str(getattr(item, "detail", "")) for item in remaining
        )
        try:
            _record_repair_trace(
                stage_dir,
                phase="symbol_contract",
                reason="still_missing",
                accepted=[],
                rejected=sorted(affected),
                extra={"remaining": detail},
            )
        except Exception:  # noqa: BLE001 - trace is best-effort
            logger.debug("could not record symbol summary", exc_info=True)
        logger.error(
            "Stage 10: symbol contract still broken after one repair: %s",
            detail,
        )
        return files
    if remaining:
        detail = "; ".join(
            str(getattr(item, "detail", "")) for item in remaining
        )
        try:
            _record_repair_trace(
                stage_dir,
                phase="symbol_contract",
                reason="partially_repaired",
                accepted=sorted(accepted),
                rejected=sorted(affected - set(accepted)),
                extra={"remaining": detail},
            )
        except Exception:  # noqa: BLE001 - trace is best-effort
            logger.debug("could not record symbol summary", exc_info=True)
        logger.warning(
            "Stage 10: symbol contract partially repaired (%s); still "
            "missing elsewhere: %s",
            ", ".join(sorted(accepted)), detail,
        )
        repaired = accepted
    # P-231 (D-4): a symbol fix must not break the entrypoint contract —
    # P-234: the entrypoint contract is now checked per accepted file (above),
    # so a pre-existing main.py problem elsewhere no longer voids the write.
    for name, code in repaired.items():
        try:
            exp_dir.mkdir(parents=True, exist_ok=True)
            safe_join(exp_dir, name).write_text(code, encoding="utf-8")
        except OSError as exc:
            logger.warning(
                "Stage 10: could not write symbol repair for %s: %s", name, exc,
            )
    logger.info(
        "Stage 10: symbol contract %s by targeted repair (%s)",
        "partially restored" if remaining else "restored",
        ", ".join(sorted(repaired)),
    )
    return merged


# Improvement G: Continuous-action environments that are incompatible with DQN
_CONTINUOUS_ENVS = {
    "pendulum", "halfcheetah", "hopper", "walker2d", "ant", "humanoid",
    "swimmer", "reacher", "invertedpendulum", "inverteddoublependulum",
    "mountaincarcontinuous", "lunarlander-continuous",
}

# Deep-validation warnings that block delivery (P-220).  Kept in one place so
# the "before" and "after repair" counts cannot drift apart.
_DEEP_CRITICAL_KEYWORDS = (
    "UnboundLocalError", "unregistered", "does not exist",
    "empty or trivial subclass", "does NOT override",
    "Import-usage mismatch", "NameError",
    "was removed", "ptp()",
    "copy-paste", "identical method signatures",
    "identical AST", "NOT a real ablation",
    "shadows stdlib/pip",
    "has no return",
)


def _critical_deep(warnings: list[str]) -> list[str]:
    """Subset of deep-validation warnings that must be repaired."""
    return [
        w for w in warnings
        if any(keyword in w for keyword in _DEEP_CRITICAL_KEYWORDS)
    ]


def _deep_repair_counts(
    before: list[str], after: list[str],
) -> tuple[int, int]:
    """``(fixed, remaining)`` after one deep-repair cycle.

    A repair can *introduce* warnings (the model rewrites a file and trips a
    new check), so ``len(before) - len(after)`` went negative in run J
    (``fixed -14/3``).  ``fixed`` is clamped at 0 and ``remaining`` is
    reported separately instead of pretending the delta is a success count.
    """
    before_critical = _critical_deep(before)
    remaining = len(_critical_deep(after))
    fixed = max(0, len(before_critical) - remaining)
    return fixed, remaining


def _execute_collider_plan_generation(
    stage_dir: Path,
    run_dir: Path,
    config: RCConfig,
    adapters: AdapterBundle,
    *,
    llm: LLMClient | None = None,
    prompts: PromptManager | None = None,
) -> StageResult:
    """Stage 10 (collider_agent mode): generate a ColliderAgent physics prompt.

    Reads the experiment design plan from Stage 9 and uses the LLM to
    translate it into a detailed ColliderAgent-compatible Markdown prompt
    (similar to ``paper-reproduction/*/prompt_figure_N.md``).

    The generated prompt is saved as ``collider_plan.md`` in the stage
    directory.  Stage 12 reads this file and invokes Claude Code with the
    ColliderAgent skills to execute the full physics pipeline.
    """
    exp_plan = _read_prior_artifact(run_dir, "exp_plan.yaml") or ""
    hypothesis = _read_prior_artifact(run_dir, "hypotheses.json") or ""
    topic = config.research.topic

    # System prompt: instruct LLM to produce a ColliderAgent-style prompt
    system_prompt = (
        "You are a particle physics expert generating a detailed execution plan for "
        "the ColliderAgent framework. ColliderAgent uses Claude Code to orchestrate "
        "the full collider phenomenology pipeline:\n"
        "  1. FeynRules model generation from a Lagrangian\n"
        "  2. UFO export for MadGraph5\n"
        "  3. MadGraph5 event generation with Pythia8/Delphes\n"
        "  4. MadAnalysis5 analysis\n"
        "  5. Numerical post-processing and figure generation\n\n"
        "The execution plan must follow this Markdown structure:\n"
        "  # 1. Target\n"
        "  (what figure/result to produce)\n"
        "  # 2. Model\n"
        "  ## 2.1 Lagrangian\n"
        "  ## 2.2 Parameters\n"
        "  ## 2.3 Particles\n"
        "  # 3. Collider Process\n"
        "  ## 3.1 Signal Process\n"
        "  ## 3.2 Background Process (if any)\n"
        "  # 4. Numerical Analysis\n"
        "  (step-by-step procedure)\n\n"
        "Be as precise as possible with formulas, parameter values, and analysis steps. "
        "If the topic does not have a defined Lagrangian or specific HEP process, "
        "generate an equivalent phenomenological study appropriate for the topic. "
        "If MadGraph/Monte Carlo is not needed (pure numerical analysis), skip those steps "
        "and describe only the post-processing steps."
    )
    user_prompt = (
        f"Research topic: {topic}\n\n"
        f"Experiment design plan:\n{exp_plan}\n\n"
        f"Hypotheses:\n{hypothesis}\n\n"
        "Generate a detailed ColliderAgent execution plan as a Markdown document."
    )

    collider_plan: str
    if llm is not None:
        try:
            resp = _chat_with_prompt(llm, system_prompt, user_prompt, max_tokens=4096)
            collider_plan = resp.content.strip()
        except Exception as exc:  # noqa: BLE001
            logger.warning("Stage 10 (collider_agent): LLM call failed (%s) — using fallback plan", exc)
            collider_plan = _fallback_collider_plan(topic, exp_plan)
    else:
        collider_plan = _fallback_collider_plan(topic, exp_plan)

    # Write the plan
    plan_path = stage_dir / "collider_plan.md"
    plan_path.write_text(collider_plan, encoding="utf-8")
    logger.info("Stage 10 (collider_agent): wrote physics prompt to %s", plan_path)

    # Also write a metadata file
    import json as _json
    meta = {
        "generated": _utcnow_iso(),
        "mode": "collider_agent",
        "topic": topic,
        "plan_file": "collider_plan.md",
        "plan_length_chars": len(collider_plan),
    }
    (stage_dir / "collider_meta.json").write_text(
        _json.dumps(meta, indent=2), encoding="utf-8"
    )

    # Satisfy Stage 10 contract (output_files requires "experiment/" and
    # "experiment_spec.md").  In collider_agent mode there is no Python
    # experiment; instead we place the ColliderAgent prompt inside the
    # experiment/ directory so downstream contract validation passes.
    exp_dir = stage_dir / "experiment"
    exp_dir.mkdir(exist_ok=True)
    (exp_dir / "collider_plan.md").write_text(collider_plan, encoding="utf-8")

    spec_md = (
        f"# Experiment Specification (collider_agent mode)\n\n"
        f"**Topic:** {topic}\n\n"
        f"**Backend:** ColliderAgent — full HEP pipeline via Claude Code\n\n"
        f"**Physics plan:** `collider_plan.md`\n\n"
        f"Stage 12 will invoke the Claude Code CLI with the ColliderAgent skills\n"
        f"to execute the Lagrangian → FeynRules → UFO → MadGraph5 → Delphes →\n"
        f"MadAnalysis5 pipeline and produce publication-quality figures.\n"
    )
    (stage_dir / "experiment_spec.md").write_text(spec_md, encoding="utf-8")

    return StageResult(
        stage=Stage.CODE_GENERATION,
        status=StageStatus.DONE,
        artifacts=("collider_plan.md", "collider_meta.json", "experiment/", "experiment_spec.md"),
        evidence_refs=("stage-10/collider_plan.md",),
    )


def _fallback_collider_plan(topic: str, exp_plan: str) -> str:
    """Generate a minimal fallback ColliderAgent prompt when LLM is unavailable."""
    return f"""# 1. Target

Investigate the following physics topic using the ColliderAgent pipeline:
**{topic}**

{exp_plan or "Execute the relevant collider phenomenology analysis and generate exclusion contours or kinematic distributions as appropriate."}

---

# 2. Model

## 2.1 Lagrangian

Use the Standard Model as baseline. For beyond-SM contributions,
refer to the experiment design plan above.

## 2.2 Parameters

Use SM parameters. Scan over new-physics parameters as described in the plan.

## 2.3 Particles

Use standard SM particles.

---

# 3. Collider Process

## 3.1 Signal Process

Run the relevant signal processes at the LHC (√s = 13 TeV).

---

# 4. Numerical Analysis

## Step 1: Execute the phenomenology pipeline
Follow the experiment design plan to produce the required figures and results.

## Step 2: Generate output figures
Save all figures to output/figures/ in PDF and PNG format.
"""


def _check_rl_compatibility(code: str) -> list[str]:
    """Detect DQN + continuous-action environment mismatches.

    Returns a list of error strings if incompatible combinations are found.
    """
    errors: list[str] = []
    code_lower = code.lower()
    has_dqn = "dqn" in code_lower
    if not has_dqn:
        return errors

    for env_name in _CONTINUOUS_ENVS:
        if env_name in code_lower:
            errors.append(
                f"RL COMPATIBILITY ERROR: DQN is used with continuous-action "
                f"environment '{env_name}'. DQN only works with DISCRETE action "
                f"spaces. Use SAC, TD3, or PPO instead."
            )
    return errors


_AGENT_PLAN_SPECS: dict[str, dict[str, str]] = {
    "biology_agent": {
        "plan_file": "biology_plan.md",
        "meta_file": "biology_meta.json",
        "label": "Biology-Agent",
        "structure": (
            "# 1. Target\n(metabolic phenotype / knockout effect to quantify)\n"
            "# 2. Organism and Model\n(GEM identifier, medium, constraints)\n"
            "# 3. Perturbations\n(gene/reaction knockouts, media swaps)\n"
            "# 4. Analysis\n(FBA / pFBA / FVA / production envelope steps)\n"
            "# 5. Outputs\n(results.json schema and figures)\n"
        ),
    },
    "stat_agent": {
        "plan_file": "stat_plan.md",
        "meta_file": "stat_meta.json",
        "label": "stat_research_agent",
        "structure": (
            "# 1. Target\n(estimand / hypothesis to test)\n"
            "# 2. Data\n(dataset, variables, sample size, cleaning rules)\n"
            "# 3. Model\n(statistical test or regression specification)\n"
            "# 4. Diagnostics\n(assumption checks, sensitivity analyses)\n"
            "# 5. Outputs\n(results.json schema and tables/figures)\n"
        ),
    },
    "agentic": {
        "plan_file": "agent_plan.md",
        "meta_file": "agent_meta.json",
        "label": "coding agent",
        "structure": (
            "# 1. Target\n(metric to optimise and acceptance threshold)\n"
            "# 2. Environment\n(image, dependencies, data, hardware)\n"
            "# 3. Procedure\n(ordered steps the agent should execute)\n"
            "# 4. Deliverables\n(code, logs, results.json schema)\n"
        ),
    },
}


def _execute_agent_plan_generation(
    stage_dir: Path,
    run_dir: Path,
    config: RCConfig,
    adapters: AdapterBundle,
    *,
    mode: str,
    llm: LLMClient | None = None,
    prompts: PromptManager | None = None,
) -> StageResult:
    """Stage 10 for agent-backed experiment modes.

    These modes execute an end-to-end agent session in Stage 12 instead of
    running generated Python, so Stage 10 only has to produce a precise
    natural-language plan. No Python project is generated.
    """
    spec = _AGENT_PLAN_SPECS[mode]
    plan_file = spec["plan_file"]
    label = spec["label"]

    exp_plan = _read_prior_artifact(run_dir, "exp_plan.yaml") or ""
    hypotheses = _read_prior_artifact(run_dir, "hypotheses.md") or ""
    topic = config.research.topic

    system_prompt = (
        f"You are an expert research engineer writing an execution plan for the "
        f"{label}. The agent runs the full experiment end to end, so the plan "
        f"must be self-contained and operational.\n\n"
        f"Use exactly this Markdown structure:\n{spec['structure']}\n"
        "Be concrete about parameters, datasets, and expected outputs. "
        "The agent must write all numerical results to results.json in the "
        "workspace root."
    )
    user_prompt = (
        f"Research topic: {topic}\n\n"
        f"Experiment design plan:\n{exp_plan}\n\n"
        f"Hypotheses:\n{hypotheses}\n\n"
        f"Write the {label} execution plan."
    )

    plan_text = ""
    if llm is not None:
        try:
            resp = _chat_with_prompt(llm, system_prompt, user_prompt, max_tokens=4096)
            plan_text = resp.content.strip()
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "Stage 10 (%s): LLM call failed (%s) — using fallback plan",
                mode,
                exc,
            )
    if not plan_text:
        plan_text = (
            f"# 1. Target\n\nExecute the following research topic end to end:\n"
            f"**{topic}**\n\n{exp_plan}\n\n"
            f"# Execution\n\nFollow the experiment design plan above, run the "
            f"analysis with the {label}, and write all numerical results to "
            f"`results.json` in the workspace root.\n"
        )

    safe_join(stage_dir, plan_file).write_text(plan_text, encoding="utf-8")
    safe_join(stage_dir, spec["meta_file"]).write_text(
        json.dumps(
            {
                "generated": _utcnow_iso(),
                "mode": mode,
                "topic": topic,
                "plan_file": plan_file,
                "plan_length_chars": len(plan_text),
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    # Stage 10's contract requires experiment/ + experiment_spec.md even when
    # no Python project exists; mirror the collider_agent convention.
    exp_dir = stage_dir / "experiment"
    exp_dir.mkdir(exist_ok=True)
    safe_join(exp_dir, plan_file).write_text(plan_text, encoding="utf-8")

    (stage_dir / "experiment_spec.md").write_text(
        f"# Experiment Specification ({mode} mode)\n\n"
        f"**Topic:** {topic}\n\n"
        f"**Backend:** {label} — full session executed in Stage 12\n\n"
        f"**Plan:** `{plan_file}`\n\n"
        "Stage 12 passes this plan to the agent sandbox, which writes "
        "`results.json` in its workspace. No Python source is generated here.\n",
        encoding="utf-8",
    )

    return StageResult(
        stage=Stage.CODE_GENERATION,
        status=StageStatus.DONE,
        artifacts=(plan_file, spec["meta_file"], "experiment/", "experiment_spec.md"),
        evidence_refs=(f"stage-10/{plan_file}",),
    )


def _try_cli_code_agent(
    config: RCConfig,
    llm: Any | None,
    prompts: Any | None,
    *,
    stage_dir: Path,
    run_dir: Path,
    topic: str,
    exp_plan: str,
    metric: str,
    pkg_hint: str,
    compute_budget: str,
    extra_guidance: str,
) -> dict[str, str] | None:
    """Run the explicitly configured CLI code agent, or return None.

    ``provider == "llm"`` keeps the existing pipeline untouched. Any failure
    is logged to ``cli_agent_log.json`` and returns None so the caller can
    fall back to Beast Mode / multi-phase CodeAgent / legacy single-shot.
    """
    agent_cfg = getattr(config.experiment, "cli_agent", None)
    provider = (getattr(agent_cfg, "provider", "") or "llm").strip().lower()
    if provider == "llm":
        return None

    from researchclaw.experiment.code_agent import create_code_agent

    log: dict[str, Any] = {
        "provider": provider,
        "ok": False,
        "files": [],
        "elapsed_sec": 0.0,
        "error": None,
        "generated": _utcnow_iso(),
        # A1-9：回填本次实际使用的 provider 会话（id / resumed）。
        "session": None,
    }

    def _write_log() -> None:
        (stage_dir / "cli_agent_log.json").write_text(
            json.dumps(log, indent=2), encoding="utf-8"
        )

    try:
        agent = create_code_agent(
            config, llm=llm, prompts=prompts,
            session_ctx=(run_dir, int(Stage.CODE_GENERATION)),
        )
        result = agent.generate(
            exp_plan=exp_plan,
            topic=topic,
            metric_key=metric,
            pkg_hint=pkg_hint,
            compute_budget=compute_budget,
            extra_guidance=extra_guidance,
            workdir=stage_dir / "cli_agent_workspace",
            timeout_sec=int(getattr(agent_cfg, "timeout_sec", 600) or 600),
        )
    except Exception as exc:  # noqa: BLE001 - optional backend must not abort Stage 10
        logger.warning(
            "CLI code agent (%s) failed: %s; falling back to LLM path",
            provider,
            exc,
        )
        log["error"] = str(exc)
        _write_log()
        return None

    log.update(
        {
            "ok": bool(result.ok) and bool(result.files),
            "files": sorted(result.files),
            "elapsed_sec": round(result.elapsed_sec, 2),
            "error": result.error,
            "raw_output_tail": (result.raw_output or "")[-1000:],
            "session": getattr(result, "session_info", None),
        }
    )
    _write_log()

    if not result.ok or not result.files:
        logger.warning(
            "CLI code agent (%s) produced no usable files (%s); falling back",
            provider,
            result.error or "empty files",
        )
        return None

    logger.info(
        "CLI code agent (%s): %d files in %.1fs",
        provider,
        len(result.files),
        result.elapsed_sec,
    )
    return dict(result.files)


def _write_protocol_profile_best_effort(stage_dir: Path) -> None:
    """P-290 / D-290-1: persist the repair-protocol profile on any outcome.

    D-286-3 wrote ``protocol_profile.json`` only on the final DONE return, so
    the B-station probe failure (2026-12-04) left no per-model protocol
    evidence even though ``repair_trace.jsonl`` had 16 rows.  Profiling stays
    observational: a failure here never changes the stage result.
    """
    try:
        from researchclaw.experiment.isolation import write_protocol_profile

        write_protocol_profile(stage_dir)
    except Exception:  # noqa: BLE001 - profiling is observational
        logger.debug("P-290: could not write protocol profile", exc_info=True)


def _execute_code_generation(
    stage_dir: Path,
    run_dir: Path,
    config: RCConfig,
    adapters: AdapterBundle,
    *,
    llm: LLMClient | None = None,
    prompts: PromptManager | None = None,
) -> StageResult:
    """Stage 10 entrypoint that always records the repair-protocol profile.

    The implementation keeps its many early returns; the ``finally`` writes
    ``protocol_profile.json`` for DONE and FAILED alike (D-290-1).  Agent-backed
    modes do not generate/repair Python code, so they are skipped.
    """
    try:
        return _execute_code_generation_impl(
            stage_dir,
            run_dir,
            config,
            adapters,
            llm=llm,
            prompts=prompts,
        )
    except Exception as exc:  # noqa: BLE001 - classify only known contract errors
        from researchclaw.pipeline.code_agent import ModuleExtractionError

        if not isinstance(exc, ModuleExtractionError):
            raise
        logger.error(
            "Stage 10 module extraction failed (hard_contract): %s", exc,
        )
        return StageResult(
            stage=Stage.CODE_GENERATION,
            status=StageStatus.FAILED,
            artifacts=(),
            error=str(exc),
            decision="retry",
            exit_class="hard_contract",
        )
    finally:
        if (
            config.experiment.mode not in _AGENT_PLAN_SPECS
            and config.experiment.mode != "collider_agent"
        ):
            _write_protocol_profile_best_effort(stage_dir)


def _stage10_skills_overlay(run_dir: Path, config: RCConfig) -> str:
    """B-35 P1 (P-358): matched domain skills for Stage 10 prompts.

    Reuses the shared overlay builder so evolution lessons, MetaClaw skills and
    matched ``SkillRegistry`` skills resolve exactly as they do for every other
    stage; Stage 10 is the only stage that previously had no overlay at all.

    Returns an empty string on any failure — skills are advisory and must never
    break code generation; an empty result leaves the prompt byte-identical to
    the pre-P-358 behaviour.
    """
    if not bool(getattr(config.experiment, "stage10_skills_overlay", True)):
        return ""
    try:
        from researchclaw.pipeline._helpers import _get_evolution_overlay

        text = _get_evolution_overlay(
            run_dir,
            "code_generation",
            config=config,
            topic=str(getattr(config.research, "topic", "") or ""),
        )
    except Exception:  # noqa: BLE001 - overlay is advisory only
        logger.debug("Stage 10: skills overlay unavailable", exc_info=True)
        return ""
    if not text:
        return ""
    limit = max(
        0, int(getattr(config.experiment, "stage10_skills_max_chars", 1200) or 0)
    )
    if limit and len(text) > limit:
        text = text[:limit] + "\n… (skills overlay truncated)"
    return text


def _execute_code_generation_impl(
    stage_dir: Path,
    run_dir: Path,
    config: RCConfig,
    adapters: AdapterBundle,
    *,
    llm: LLMClient | None = None,
    prompts: PromptManager | None = None,
) -> StageResult:
    # ── ColliderAgent mode: generate a physics prompt instead of Python code ─
    if config.experiment.mode == "collider_agent":
        return _execute_collider_plan_generation(
            stage_dir, run_dir, config, adapters, llm=llm, prompts=prompts
        )
    # ── End ColliderAgent bypass ──────────────────────────────────────────────

    # ── Other agent-backed modes: generate an execution plan, not Python ─────
    if config.experiment.mode in _AGENT_PLAN_SPECS:
        return _execute_agent_plan_generation(
            stage_dir,
            run_dir,
            config,
            adapters,
            mode=config.experiment.mode,
            llm=llm,
            prompts=prompts,
        )
    # ── End agent plan bypass ─────────────────────────────────────────────────

    exp_plan = _read_prior_artifact(run_dir, "exp_plan.yaml") or ""
    # B-38 M2-A: the plan's metric is the design's real endpoint; the config
    # key is only the fallback for legacy runs.  P-348: Stage 9 records a
    # warning when neither has a real metric instead of pausing, so this branch
    # stays a migration path that is visible in the log.
    _plan_metric_name = plan_metric(exp_plan)
    metric = _plan_metric_name or config.experiment.metric_key
    if _plan_metric_name:
        logger.info(
            "Stage 10: metric %r from experiment plan (config=%r)",
            metric, config.experiment.metric_key,
        )
    else:
        logger.warning(
            "Stage 10: experiment plan declares no real metric; using config %r",
            metric,
        )
    max_repair = 5  # BUG-14: Increased from 3 to give more chances for critical bugs
    files: dict[str, str] = {}
    validation_log: list[str] = []

    # --- Detect available packages for sandbox ---
    _pm = prompts or PromptManager()

    # --- Hardware-aware package hint ---
    hw_profile = _load_hardware_profile(run_dir)
    if config.experiment.mode in ("sandbox", "docker"):
        if config.experiment.mode == "docker":
            pkg_prefix = "docker mode"
            from researchclaw.experiment.isolation import resolve_isolation_policy

            _net_policy = resolve_isolation_policy(config.experiment)["network_policy"]
            _base_pkgs = (
                ", torchvision, torchaudio, matplotlib, seaborn, scipy, "
                "tqdm, torchdiffeq, gymnasium, networkx, PyYAML, Pillow, "
                "transformers, datasets, accelerate, peft, bitsandbytes, "
                "timm, einops, torchmetrics, h5py"
            )
            if _net_policy == "none":
                pkg_extras = _base_pkgs + " (ONLY pre-installed packages — NO pip install available)"
            elif _net_policy in ("setup_only", "pip_only"):
                pkg_extras = _base_pkgs + ", and additional pip-installable packages via requirements.txt"
            else:
                pkg_extras = _base_pkgs + ", and additional pip-installable packages (auto-detected from imports)"
        else:
            pkg_prefix = "sandbox mode"
            pkg_extras = ""
        if hw_profile and hw_profile.get("has_gpu"):
            gpu_type = hw_profile.get("gpu_type", "cuda")
            gpu_name = hw_profile.get("gpu_name", "GPU")
            tier = hw_profile.get("tier", "limited")
            if tier == "high":
                device_hint = f"torch.device('{gpu_type}')"
                pkg_hint = (
                    f"\nAVAILABLE PACKAGES ({pkg_prefix}): Python stdlib, numpy, torch, sklearn, scipy, pandas{pkg_extras}.\n"
                    f"GPU: {gpu_name} ({gpu_type}). You MAY use PyTorch with GPU acceleration.\n"
                    f"Use `device = {device_hint}` for tensor operations.\n"
                )
            else:  # limited (low VRAM NVIDIA or MPS)
                device_hint = f"torch.device('{gpu_type}')"
                pkg_hint = (
                    f"\nAVAILABLE PACKAGES ({pkg_prefix}): Python stdlib, numpy, torch, sklearn, scipy, pandas{pkg_extras}.\n"
                    f"GPU: {gpu_name} ({gpu_type}) — LIMITED performance.\n"
                    f"Use `device = {device_hint}` but design LIGHTWEIGHT experiments:\n"
                    f"- Small models (<1M parameters)\n"
                    f"- Few epochs (<=20)\n"
                    f"- Small datasets (<=10K samples)\n"
                    f"- Avoid large batch sizes\n"
                )
        else:
            pkg_hint = _pm.block("pkg_hint_sandbox")
    else:
        pkg_hint = ""

    # --- Compute budget hint ---
    time_budget_sec = config.experiment.time_budget_sec
    try:
        compute_budget = _pm.block("compute_budget").replace(
            "{time_budget_sec}", str(time_budget_sec)
        )
    except Exception:  # noqa: BLE001
        compute_budget = (
            f"\n## Compute Budget Constraint\n"
            f"- Total execution time limit: {time_budget_sec} seconds\n"
            f"- Design experiments that complete within this budget\n"
            f"- Implement a time guard: stop gracefully at 80% of budget\n"
        )

    # --- Dataset guidance + setup script + HP reporting (docker/sandbox modes) ---
    extra_guidance = ""
    _net_policy = "none"
    if config.experiment.mode in ("sandbox", "docker"):
        from researchclaw.experiment.isolation import resolve_isolation_policy

        # P-286: the prompt must describe what will actually run, including
        # the explicit opt-in requirement for ``network_policy=full``.
        _net_policy = resolve_isolation_policy(config.experiment)["network_policy"]
        if _net_policy == "none":
            # Network disabled: inject strict offline-only guidance
            try:
                extra_guidance += _pm.block("network_disabled_guidance")
            except Exception:  # noqa: BLE001
                pass
        elif _net_policy == "full":
            try:
                extra_guidance += _pm.block("dataset_guidance")
                extra_guidance += _pm.block("network_full_guidance")
            except Exception:  # noqa: BLE001
                pass
        else:
            # setup_only or pip_only — existing behavior
            try:
                extra_guidance += _pm.block("dataset_guidance")
            except Exception:  # noqa: BLE001
                pass
            if config.experiment.mode == "docker":
                try:
                    extra_guidance += _pm.block("setup_script_guidance")
                except Exception:  # noqa: BLE001
                    pass
        try:
            extra_guidance += _pm.block("hp_reporting")
        except Exception:  # noqa: BLE001
            pass
        # I-06: Multi-seed enforcement for all experiments
        try:
            extra_guidance += _pm.block("multi_seed_enforcement")
        except Exception:  # noqa: BLE001
            pass

    # --- BA: Inject BenchmarkAgent plan from Stage 9 ---
    _bp_path = None
    for _s9_dir in sorted(run_dir.glob("stage-09*"), reverse=True):
        _candidate = _s9_dir / "benchmark_plan.json"
        if _candidate.exists():
            _bp_path = _candidate
            break
    if _bp_path is not None:
        try:
            import json as _json_bp
            _bp_data = _json_bp.loads(_bp_path.read_text(encoding="utf-8"))
            # Reconstruct the prompt block
            from researchclaw.agents.benchmark_agent.orchestrator import BenchmarkPlan
            _bp = BenchmarkPlan(
                selected_benchmarks=_bp_data.get("selected_benchmarks", []),
                selected_baselines=_bp_data.get("selected_baselines", []),
                data_loader_code=_bp_data.get("data_loader_code", ""),
                baseline_code=_bp_data.get("baseline_code", ""),
                experiment_notes=_bp_data.get("experiment_notes", ""),
            )
            _bp_block = _bp.to_prompt_block()
            if _bp_block:
                extra_guidance += (
                    "\n\n## BenchmarkAgent Selections (USE THESE)\n"
                    "The following datasets, baselines, and code snippets were "
                    "automatically selected and validated by the BenchmarkAgent. "
                    "You MUST use these selections in your experiment code.\n\n"
                    + _bp_block
                )
                logger.info(
                    "BA: Injected benchmark plan (%d benchmarks, %d baselines)",
                    len(_bp.selected_benchmarks), len(_bp.selected_baselines),
                )
        except Exception as _bp_exc:
            logger.debug("BA: Failed to load benchmark plan: %s", _bp_exc)

    # --- P2.2+P2.3: LLM training topic detection and guidance ---
    _llm_keywords = (
        "language model", "llm", "fine-tun", "lora", "qlora", "peft",
        "instruction tun", "rlhf", "dpo", "sft", "alignment",
        "transformer train", "causal lm", "chat model", "qwen", "llama",
        "mistral", "phi-", "gemma", "pretraining", "tokeniz",
    )
    topic_lower = config.research.topic.lower()
    is_llm_topic = any(kw in topic_lower for kw in _llm_keywords)

    # --- I-08: RL topic detection and step guidance ---
    _rl_keywords = (
        "reinforcement learning", "policy gradient", "ppo", "sac", "td3",
        "ddpg", "dqn", "a2c", "a3c", "mujoco", "locomotion", "continuous control",
        "reward shaping", "exploration", "multi-agent rl", "marl", "curriculum rl",
        "imitation learning", "inverse rl", "offline rl", "model-based rl",
        "actor-critic", "reinforce", "gym", "gymnasium",
    )
    is_rl_topic = any(kw in topic_lower for kw in _rl_keywords)
    if is_rl_topic:
        try:
            extra_guidance += _pm.block("rl_step_guidance")
        except Exception:  # noqa: BLE001
            pass

    # --- F-01: Framework API doc injection (auto-detected) ---
    try:
        from researchclaw.data import detect_frameworks, load_framework_docs
        _hypothesis_text = _read_prior_artifact(run_dir, "hypotheses.md") or ""
        _fw_ids = detect_frameworks(
            config.research.topic, _hypothesis_text, exp_plan or ""
        )
        if _fw_ids:
            _fw_docs = load_framework_docs(_fw_ids, max_chars=8000)
            if _fw_docs:
                extra_guidance += _fw_docs
                logger.info("F-01: Injected framework docs for: %s", _fw_ids)
    except Exception:  # noqa: BLE001
        logger.debug("F-01: Framework doc injection skipped", exc_info=True)

    if is_llm_topic and config.experiment.mode == "docker":
        try:
            extra_guidance += _pm.block("llm_training_guidance")
        except Exception:  # noqa: BLE001
            pass
        try:
            extra_guidance += _pm.block("llm_eval_guidance")
        except Exception:  # noqa: BLE001
            pass
        # P2.3: Warn if time budget is too short for LLM training
        if time_budget_sec < 3600:
            extra_guidance += (
                "\n## COMPUTE BUDGET WARNING\n"
                f"Current time_budget_sec={time_budget_sec} is likely TOO SHORT "
                f"for LLM fine-tuning. Typical LoRA training needs 1-4 hours. "
                f"Design a LIGHTWEIGHT experiment:\n"
                f"- Use a small dataset (<=5000 samples)\n"
                f"- Train for 1-3 epochs only\n"
                f"- Use small batch size (1-2) with gradient accumulation\n"
                f"- Use 4-bit quantization (QLoRA) to minimize memory\n"
                f"- Limit max_seq_length to 512-1024\n"
                f"- If possible, use a smaller model (<=7B parameters)\n"
            )

    # --- Domain-specific guidance injection for non-ML domains ---
    try:
        from researchclaw.domains.detector import detect_domain as _dd_s10, is_ml_domain as _is_ml_s10
        _dp = _dd_s10(topic=config.research.topic)
        if not _is_ml_s10(_dp):
            from researchclaw.domains.prompt_adapter import get_adapter as _ga
            _adapter = _ga(_dp)
            _blocks = _adapter.get_code_generation_blocks({})
            if _blocks.compute_budget:
                compute_budget = _blocks.compute_budget
            if _blocks.dataset_guidance:
                extra_guidance = _blocks.dataset_guidance + "\n" + extra_guidance
            if _blocks.code_generation_hints:
                extra_guidance += "\n" + _blocks.code_generation_hints
            if _blocks.output_format_guidance:
                extra_guidance += "\n" + _blocks.output_format_guidance
            logger.info("Injected domain-specific guidance for %s", _dp.domain_id)
    except Exception:  # noqa: BLE001
        logger.debug("Domain guidance injection skipped", exc_info=True)

    # BUG-R6-01: Add explicit implementation constraints to prevent LLM
    # from substituting unrelated DL models for lightweight algorithms.
    extra_guidance += (
        "\n\nIMPLEMENTATION CONSTRAINTS (MUST FOLLOW):\n"
        "- Implement EXACTLY the algorithm/method described in the topic.\n"
        "- Do NOT replace the stated method with a deep-learning proxy "
        "(e.g. ResNet, BERT, GPT, Gymnasium+SB3) unless the topic "
        "EXPLICITLY requires deep learning.\n"
        "- Prefer lightweight CPU-friendly libraries (numpy, scipy, "
        "sklearn, pandas) unless deep learning is inherent to the topic.\n"
        "- The experiment MUST be self-contained and runnable without GPU.\n"
    )

    # --- Code generation: explicit CLI provider → Beast Mode → CodeAgent → Legacy ---
    _code_agent_active = False
    _beast_mode_used = False
    _cli_agent_used = False
    _code_max_tokens = 8192

    # ── Explicit CLI code agent (opt-in via experiment.cli_agent.provider) ──
    _cli_files = _try_cli_code_agent(
        config,
        llm,
        prompts,
        stage_dir=stage_dir,
        run_dir=run_dir,
        topic=config.research.topic,
        exp_plan=exp_plan,
        metric=metric,
        pkg_hint=pkg_hint,
        compute_budget=compute_budget,
        extra_guidance=extra_guidance,
    )
    if _cli_files:
        files = _cli_files
        _cli_agent_used = True
        _code_agent_active = True  # Phase-5 review is LLM-specific; skip it

    # ── Beast Mode: OpenCode external agent (optional) ─────────────────
    _oc_cfg = config.experiment.opencode
    if not _cli_agent_used and _oc_cfg.enabled:
        from researchclaw.pipeline.opencode_bridge import (
            OpenCodeBridge,
            OpenCodeResult,
            count_historical_failures,
            score_complexity,
        )

        _hist_failures = count_historical_failures(run_dir)
        _cplx = score_complexity(
            exp_plan=exp_plan,
            topic=config.research.topic,
            historical_failures=_hist_failures,
            threshold=_oc_cfg.complexity_threshold,
        )

        # Persist complexity analysis
        (stage_dir / "complexity_analysis.json").write_text(
            json.dumps(
                {
                    "score": _cplx.score,
                    "signals": _cplx.signals,
                    "recommendation": _cplx.recommendation,
                    "reason": _cplx.reason,
                    "threshold": _oc_cfg.complexity_threshold,
                    "historical_failures": _hist_failures,
                },
                indent=2,
            ),
            encoding="utf-8",
        )

        if _cplx.recommendation == "beast_mode":
            _proceed = _oc_cfg.auto
            if not _proceed:
                # Non-auto mode: check for HITL adapter
                if adapters.hitl is not None:
                    try:
                        _proceed = adapters.hitl.confirm(
                            f"Beast Mode: complexity={_cplx.score:.2f} "
                            f"(threshold={_oc_cfg.complexity_threshold}). "
                            f"Route to OpenCode?"
                        )
                    except Exception:  # noqa: BLE001
                        logger.info(
                            "Beast mode: HITL adapter unavailable, skipping "
                            "(set opencode.auto=true for non-interactive runs)"
                        )
                else:
                    logger.info(
                        "Beast mode: no HITL adapter, skipping "
                        "(set opencode.auto=true for non-interactive runs)"
                    )

            if _proceed:
                _oc_model = _oc_cfg.model or config.llm.primary_model
                _bridge = OpenCodeBridge(
                    model=_oc_model,
                    llm_base_url=config.llm.base_url,
                    api_key_env=config.llm.api_key_env,
                    llm_provider=config.llm.provider,
                    timeout_sec=_oc_cfg.timeout_sec,
                    max_retries=_oc_cfg.max_retries,
                    workspace_cleanup=_oc_cfg.workspace_cleanup,
                )

                logger.info(
                    "Beast mode: ENGAGED (complexity=%.2f, model=%s)",
                    _cplx.score,
                    _oc_model,
                )

                _oc_result: OpenCodeResult = _bridge.generate(
                    stage_dir=stage_dir,
                    topic=config.research.topic,
                    exp_plan=exp_plan,
                    metric=metric,
                    pkg_hint=pkg_hint + "\n" + compute_budget,
                    extra_guidance=extra_guidance,
                    time_budget_sec=config.experiment.time_budget_sec,
                )

                # Persist beast mode log
                (stage_dir / "beast_mode_log.json").write_text(
                    json.dumps(
                        {
                            "success": _oc_result.success,
                            "elapsed_sec": _oc_result.elapsed_sec,
                            "files": list(_oc_result.files.keys()),
                            "error": _oc_result.error,
                            "complexity_score": _cplx.score,
                            "model": _oc_model,
                        },
                        indent=2,
                    ),
                    encoding="utf-8",
                )

                if _oc_result.success and _oc_result.files:
                    files = _oc_result.files
                    _beast_mode_used = True
                    _code_agent_active = True  # skip legacy path
                    logger.info(
                        "Beast mode: SUCCESS — %d files in %.1fs",
                        len(files),
                        _oc_result.elapsed_sec,
                    )
                else:
                    logger.warning(
                        "Beast mode: FAILED (%s) — falling back to CodeAgent",
                        _oc_result.error or "unknown error",
                    )
        else:
            logger.info(
                "Beast mode: complexity=%.2f (threshold=%.2f), not triggered",
                _cplx.score,
                _oc_cfg.complexity_threshold,
            )

    if (
        not _cli_agent_used
        and not _beast_mode_used
        and config.experiment.code_agent.enabled
        and llm is not None
    ):
        # ── F-02: Advanced Code Agent path ────────────────────────────────
        from researchclaw.pipeline.code_agent import CodeAgent as _CodeAgent

        _ca_cfg = config.experiment.code_agent
        # Ensure we have a proper config object
        if not hasattr(_ca_cfg, "enabled"):
            from researchclaw.pipeline.code_agent import (
                CodeAgentConfig as _CAConfig,
            )
            _ca_cfg = _CAConfig()

        # Sandbox factory (only for sandbox/docker modes)
        _sandbox_factory = None
        if config.experiment.mode in ("sandbox", "docker"):
            from researchclaw.experiment.factory import (
                create_sandbox as _csb,
            )
            _sandbox_factory = _csb

        if any(
            config.llm.primary_model.startswith(p)
            for p in ("gpt-5", "o3", "o4")
        ):
            _code_max_tokens = 16384

        # ── Domain detection + Code Search for non-ML domains ──────────
        _domain_profile = None
        _code_search_result = None
        try:
            from researchclaw.domains.detector import detect_domain as _dd
            from researchclaw.domains.detector import is_ml_domain as _is_ml
            _domain_profile = _dd(topic=config.research.topic)
            logger.info(
                "CodeAgent: domain=%s (%s)",
                _domain_profile.display_name,
                _domain_profile.domain_id,
            )
            # Run code search for non-ML domains (ML has enough built-in knowledge)
            if not _is_ml(_domain_profile):
                try:
                    from researchclaw.agents.code_searcher import CodeSearchAgent
                    _cs_agent = CodeSearchAgent(llm=llm)
                    _code_search_result = _cs_agent.search(
                        topic=config.research.topic,
                        domain=_domain_profile,
                    )
                    if _code_search_result and _code_search_result.patterns.has_content:
                        logger.info(
                            "Code search: %d patterns, %d repos found",
                            len(_code_search_result.patterns.api_patterns),
                            len(_code_search_result.repos_found),
                        )
                except Exception:  # noqa: BLE001
                    logger.debug("Code search unavailable", exc_info=True)
        except Exception:  # noqa: BLE001
            logger.debug("Domain detection unavailable", exc_info=True)

        # P-312: record and mechanically check the evidence behind the search.
        if _code_search_result is not None:
            try:
                from datetime import date as _date

                from researchclaw.pipeline.research_evidence import (
                    evidence_from_code_search,
                    write_evidence,
                )

                _evidence = evidence_from_code_search(
                    _code_search_result, today=_date.today().isoformat(),
                )
                _evidence_issues = write_evidence(
                    stage_dir / "research_evidence.json", _evidence,
                )
                if _evidence_issues:
                    logger.warning(
                        "Stage 10: research evidence has %d issue(s): %s",
                        len(_evidence_issues),
                        "; ".join(_evidence_issues[:3]),
                    )
                else:
                    logger.info("Stage 10: research evidence written")
            except Exception:  # noqa: BLE001 - evidence must not break generation
                logger.debug("Research evidence write failed", exc_info=True)

        # P-313: keyless T1/T2 tools produce claims; malformed claims now block.
        try:
            from researchclaw.agents.research_tools import collect_research_evidence
            from researchclaw.pipeline.research_evidence import (
                build_evidence,
                load_evidence,
                validate_evidence,
                write_evidence,
            )

            _existing = load_evidence(stage_dir / "research_evidence.json") or {}
            _research = collect_research_evidence(
                llm,
                system=(
                    "You are a research assistant. Use the provided tools to "
                    "ground claims in authoritative sources."
                ),
                topic=config.research.topic,
                run_dir=run_dir,
            )
            _merged = build_evidence({
                "claims": (
                    list(_existing.get("claims") or [])
                    + list(_research.get("claims") or [])
                ),
                "degradations": (
                    list(_existing.get("degradations") or [])
                    + list(_research.get("degradations") or [])
                ),
                "generated_at": _research.get("generated_at", ""),
            })
            _issues = validate_evidence(_merged)
            write_evidence(stage_dir / "research_evidence.json", _merged)
            # P-313: only the claims these tools produced are fail-closed.  The
            # P-312 code-search claim is T3-only by construction, so validating
            # the merged payload would reject every run that has repo hits.
            _new_claims = list(_research.get("claims") or [])
            if _new_claims:
                _new_issues = validate_evidence(build_evidence({
                    "claims": _new_claims,
                    "degradations": list(_research.get("degradations") or []),
                    "generated_at": _research.get("generated_at", ""),
                }))
                if _new_issues:
                    raise RuntimeError(
                        "research evidence rejected: " + "; ".join(_new_issues[:3])
                    )
            logger.info(
                "Stage 10: research evidence — %d claim(s), %d source(s), "
                "%d issue(s)",
                len(_merged["claims"]),
                sum(len(claim.get("sources") or []) for claim in _merged["claims"]),
                len(_issues),
            )
        except RuntimeError:
            raise
        except Exception:  # noqa: BLE001 - unavailable tools degrade, not crash
            logger.debug("Research tools unavailable", exc_info=True)

        _skills_overlay = _stage10_skills_overlay(run_dir, config)
        if _skills_overlay:
            logger.info(
                "Stage 10: skills overlay injected (%d chars)", len(_skills_overlay)
            )
        _agent = _CodeAgent(
            llm=llm,
            prompts=_pm,
            config=_ca_cfg,
            stage_dir=stage_dir,
            sandbox_factory=_sandbox_factory,
            experiment_config=config.experiment,
            domain_profile=_domain_profile,
            code_search_result=_code_search_result,
            skills_overlay=_skills_overlay,
        )
        # P-309: signatures of installed packages named in the plan, so the
        # generator cannot misremember an API that is already on disk.
        _dep_evidence = build_dependency_evidence(
            f"{config.research.topic}\n{exp_plan}"
        )
        _agent_result = _agent.generate(
            topic=config.research.topic,
            exp_plan=exp_plan,
            metric=metric,
            pkg_hint=(
                pkg_hint + "\n" + compute_budget + "\n" + extra_guidance
                + "\n" + _cross_run_contract_rules(run_dir)
                + _prior_success_block(run_dir, metric)
                + ("\n" + _dep_evidence if _dep_evidence else "")
            ),
            max_tokens=_code_max_tokens,
        )
        files = _agent_result.files
        _code_agent_active = True

        # Write agent artifacts
        (stage_dir / "code_agent_log.json").write_text(
            json.dumps(
                {
                    "log": _agent_result.validation_log,
                    "llm_calls": _agent_result.total_llm_calls,
                    "sandbox_runs": _agent_result.total_sandbox_runs,
                    "best_score": _agent_result.best_score,
                    "tree_nodes_explored": _agent_result.tree_nodes_explored,
                    "review_rounds": _agent_result.review_rounds,
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        # P-230 (B-1): never overwrite the canonical blueprint with the raw
        # transport copy — run N's raw YAML failed to parse at the gate.
        if _agent_result.architecture_spec and load_blueprint(stage_dir) is None:
            (stage_dir / "architecture_spec.yaml").write_text(
                _agent_result.architecture_spec, encoding="utf-8",
            )
        logger.info(
            "CodeAgent: %d LLM calls, %d sandbox runs, score=%.2f",
            _agent_result.total_llm_calls,
            _agent_result.total_sandbox_runs,
            _agent_result.best_score,
        )
    elif not _cli_agent_used and not _beast_mode_used and llm is not None:
        # ── Legacy single-shot generation ─────────────────────────────────
        topic = config.research.topic
        _md = config.experiment.metric_direction
        _md_hint = (
            f"`{_md}` — use direction={'lower' if _md == 'minimize' else 'higher'} "
            f"in METRIC_DEF. You MUST NOT use the opposite direction."
        )
        _overlay = _get_evolution_overlay(run_dir, "code_generation")
        sp = _pm.for_stage(
            "code_generation",
            evolution_overlay=_overlay,
            topic=topic,
            metric=metric,
            pkg_hint=pkg_hint + "\n" + compute_budget + "\n" + extra_guidance,
            exp_plan=exp_plan,
            metric_direction_hint=_md_hint,
        )
        # R13-3: Use higher max_tokens for reasoning models (they consume tokens
        # for internal chain-of-thought). Retry once with even higher limit on empty.
        _code_max_tokens = sp.max_tokens or 8192
        if any(config.llm.primary_model.startswith(p) for p in ("gpt-5", "o3", "o4")):
            _code_max_tokens = max(_code_max_tokens, 16384)

        resp = _chat_with_prompt(
            llm,
            sp.system,
            sp.user,
            json_mode=sp.json_mode,
            max_tokens=_code_max_tokens,
        )
        files = _extract_multi_file_blocks(resp.content)
        if not files and not resp.content.strip():
            # Empty response — retry with higher token limit
            logger.warning(
                "R13-3: Empty LLM response for code_generation (len=%d, "
                "finish_reason=%s, tokens=%d). Retrying with 32768 tokens.",
                len(resp.content),
                resp.finish_reason,
                resp.total_tokens,
            )
            resp = _chat_with_prompt(
                llm,
                sp.system,
                sp.user,
                json_mode=sp.json_mode,
                max_tokens=32768,
            )
            files = _extract_multi_file_blocks(resp.content)
        if not files:
            logger.warning(
                "R13-2: _extract_multi_file_blocks returned empty. "
                "LLM response length=%d, first 300 chars: %s",
                len(resp.content),
                resp.content[:300],
            )

    # --- Fallback: generic numerical experiment ---
    if not files:
        files = {
            "main.py": (
                "import numpy as np\n"
                "\n"
                "np.random.seed(42)\n"
                "\n"
                "# Fallback experiment: parameter sweep on a synthetic objective\n"
                "# This runs when LLM code generation fails to produce valid code.\n"
                "dim = 10\n"
                "n_conditions = 3\n"
                "results = {}\n"
                "\n"
                "for cond_idx in range(n_conditions):\n"
                "    cond_name = f'condition_{cond_idx}'\n"
                "    scores = []\n"
                "    for seed in range(3):\n"
                "        rng = np.random.RandomState(seed + cond_idx * 100)\n"
                "        x = rng.randn(dim)\n"
                "        score = float(1.0 / (1.0 + np.sum(x ** 2)))\n"
                "        scores.append(score)\n"
                "    mean_score = float(np.mean(scores))\n"
                "    results[cond_name] = mean_score\n"
                f"    print(f'condition={{cond_name}} {metric}: {{mean_score:.6f}}')\n"
                "\n"
                "best = max(results, key=results.get)\n"
                f"print(f'{metric}: {{results[best]:.6f}}')\n"
            )
        }

    # --- B-29: guarantee a runnable entrypoint before validating files ---
    # B-34 M6: the blueprint's metric is what the exit gate checks; prompting
    # the entrypoint with config.experiment.metric_key produced
    # ``metric_mismatch`` in run J.
    _blueprint_declared_metric = blueprint_metric(load_blueprint(stage_dir))
    metric = resolve_metric(stage_dir, metric)
    # B-38 M2-A: keep the resolved metric and where it came from auditable.
    _metric_source = (
        "blueprint" if _blueprint_declared_metric
        else ("plan" if _plan_metric_name else "config")
    )
    try:
        (stage_dir / "metric_source.json").write_text(
            json.dumps(
                {
                    "metric": metric,
                    "source": _metric_source,
                    "config_metric": config.experiment.metric_key,
                    "plan_metric": _plan_metric_name,
                    "blueprint_metric": _blueprint_declared_metric,
                },
                indent=2,
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
    except OSError:
        logger.debug("could not write metric_source.json", exc_info=True)
    exp_dir = stage_dir / "experiment"
    # B-39 M2 / P-342: the same failure-only budget governs entrypoint samples.
    _entry_best_of = max(1, min(3, int(getattr(
        config.experiment, "stage10_repair_best_of", 2,
    ) or 1)))
    files = _ensure_entrypoint(
        files,
        llm=llm,
        pm=_pm,
        topic=config.research.topic,
        metric=metric,
        exp_dir=stage_dir / "experiment",
        exp_plan=exp_plan,
        blueprint=load_blueprint(stage_dir),
        best_of=_entry_best_of,
        stage_dir=stage_dir,
    )
    # P-229: the entrypoint rewrite may drop declared symbols.
    files = _ensure_symbol_contract(
        files,
        stage_dir=stage_dir,
        exp_dir=stage_dir / "experiment",
        llm=llm,
        pm=_pm,
        topic=config.research.topic,
        metric=metric,
    )

    # --- Validate each file + auto-repair loop ---
    all_valid = True
    attempt = 0
    # Actual repairs performed per file; ``max_repair`` is only the limit.
    # The report used to print the limit, so an early abort (2 unusable
    # responses) was reported as "after 5 repairs".
    repair_counts: dict[str, int] = {}
    # P-308 (M5): stop a repair loop that keeps receiving the same diagnosis.
    _last_issue_digest: dict[str, str] = {}
    # P-314: standard static analysis (pylint) feeds the repair loop.  A
    # missing linter degrades; findings never join the blocking CRITICAL class.
    _static_report = _run_static_gate(files)
    if not _static_report.available:
        logger.info(
            "Stage 10: static gate unavailable (%s) — degrading",
            _static_report.reason,
        )
        validation_log.append(
            f"STATIC_GATE: unavailable ({_static_report.reason})"
        )
    elif _static_report.issues:
        logger.info(
            "Stage 10: static gate found %d issue(s) in %d file(s)",
            len(_static_report.issues),
            len({issue.file for issue in _static_report.issues}),
        )
        validation_log.append(
            "STATIC_GATE: "
            + "; ".join(issue.to_text() for issue in _static_report.issues[:5])
        )
    try:
        (stage_dir / "static_gate.json").write_text(
            json.dumps(_static_report.to_dict(), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    except OSError:
        logger.debug("Could not write static_gate.json", exc_info=True)

    # B-38 M3: the main loop repairs one file per round; the full preflight is
    # the transaction boundary so a local fix cannot introduce a new gap.
    _tx_blueprint = load_blueprint(stage_dir)
    # B-39 M2 (P-340): only failing files spend the extra samples; 1 restores
    # the pre-P-340 single-sample behaviour exactly.
    _repair_best_of = max(1, min(3, int(getattr(
        config.experiment, "stage10_repair_best_of", 2,
    ) or 1)))
    for fname, code in list(files.items()):
        # Skip non-Python files (requirements.txt, setup.py, etc.)
        if not fname.endswith(".py"):
            continue
        validation = _with_static_issues(
            validate_code(code), _static_report.for_file(fname),
        )
        repair_attempt = 0
        # B-30: give up early when the model keeps returning unparseable code
        # instead of burning every repair slot on the same failure.
        invalid_returns = 0
        while not validation.ok and llm is not None and repair_attempt < max_repair:
            repair_attempt += 1
            attempt += 1
            repair_counts[fname] = repair_attempt
            # Only send errors to the LLM — warnings don't block validation
            # and confuse the LLM into over-correcting (e.g. removing runtime imports)
            errors_only = type(validation)(
                issues=[i for i in validation.issues if i.severity == "error"]
            )
            issues_text = format_issues_for_llm(errors_only)
            # P-308 (M5): a round that starts from the same diagnosis the last
            # round already saw cannot produce new information.  Stop instead of
            # spending the remaining budget on it.
            _diagnosis = _repair_digest(issues_text)
            if _no_new_diagnosis(_last_issue_digest.get(fname, ""), _diagnosis):
                logger.warning(
                    "Repair for %s: no new diagnosis since the last round — "
                    "stopping repair for this file", fname,
                )
                _record_repair_trace(
                    stage_dir,
                    phase="repair_stalled",
                    file=fname,
                    attempt=repair_attempt,
                    max_attempts=max_repair,
                    reason="no_new_diagnosis",
                )
                break
            _last_issue_digest[fname] = _diagnosis
            _before_errors = sum(
                1 for issue in validation.issues if issue.severity == "error"
            )
            validation_log.append(
                f"File {fname} attempt {repair_attempt}: {validation.summary()}"
            )
            logger.info(
                "Code validation failed for %s (attempt %d/%d): %s",
                fname,
                repair_attempt,
                max_repair,
                validation.summary(),
            )
            _record_repair_trace(
                stage_dir,
                phase="validation_failed",
                file=fname,
                attempt=repair_attempt,
                max_attempts=max_repair,
                error_summary=validation.summary(),
                errors=validation.issues,
            )
            all_files_ctx = "\n\n".join(
                f"```filename:{f}\n{c}\n```" for f, c in files.items()
            )
            _run_lessons = _run_lessons_summary(run_dir)
            if _run_lessons:
                issues_text = f"{issues_text}\n\n{_run_lessons}"
            rp = _pm.sub_prompt(
                "code_repair",
                fname=fname,
                issues_text=issues_text,
                all_files_ctx=all_files_ctx,
            )
            _candidate = ""
            _samples_used = 0
            _accepted_meta: dict[str, Any] = {}
            for _sample in range(1, _repair_best_of + 1):
                _sample_t0 = time.time()
                resp = _request_file_repair(llm, rp)
                _repaired = _extract_code_block(resp.content)
                _samples_used = _sample
                _record_repair_trace(
                    stage_dir,
                    phase="repair_request",
                    file=fname,
                    attempt=repair_attempt,
                    max_attempts=max_repair,
                    prompt=rp.user,
                    response=resp.content,
                    model=str(getattr(resp, "model", "") or ""),
                    truncated=getattr(resp, "truncated", None),
                    extra={
                        "issues_text_sha256": _repair_digest(issues_text),
                        "issues_text_chars": len(issues_text),
                        "sample": _sample,
                        "samples": _repair_best_of,
                        "sample_elapsed_ms": round(
                            (time.time() - _sample_t0) * 1000, 1,
                        ),
                    },
                )
                # B-39 M2: the same mechanical judge decides every sample;
                # the first acceptable one wins and later samples are skipped.
                _reason, _meta = _assess_repair_candidate(
                    fname, _repaired, files, _tx_blueprint, metric, exp_dir,
                    truncated=bool(getattr(resp, "truncated", False)),
                    before_errors=_before_errors,
                )
                if not _reason:
                    _candidate = _repaired
                    _accepted_meta = _meta
                    break
                if _reason == "empty":
                    logger.warning(
                        "Repair attempt returned empty code, keeping original",
                    )
                elif _reason in ("invalid_python", "truncated"):
                    logger.warning(
                        "Repair attempt returned invalid Python for %s, "
                        "keeping original", fname,
                    )
                elif _reason == "regressed":
                    logger.warning(
                        "Repair attempt for %s increased errors (%d -> %d) — "
                        "rolling back to the previous version",
                        fname, _meta.get("before_errors", 0),
                        _meta.get("after_errors", 0),
                    )
                elif _reason == "preflight_regression":
                    logger.warning(
                        "Repair for %s introduces %d new preflight issue(s) — "
                        "rolling back to the previous version",
                        fname, len(_meta.get("introduced", [])),
                    )
                _phase = (
                    "repair_rolled_back"
                    if _reason in ("regressed", "preflight_regression")
                    else "repair_rejected"
                )
                _record_repair_trace(
                    stage_dir,
                    phase=_phase,
                    file=fname,
                    attempt=repair_attempt,
                    max_attempts=max_repair,
                    reason=_reason,
                    rejected=[fname],
                    extra={
                        "sample": _sample,
                        "samples": _repair_best_of,
                        **_meta,
                    },
                )
            if _candidate:
                files[fname] = _candidate
                invalid_returns = 0
                _record_repair_trace(
                    stage_dir,
                    phase="repair_accepted",
                    file=fname,
                    attempt=repair_attempt,
                    max_attempts=max_repair,
                    accepted=[fname],
                    extra={
                        "issue_digest": _accepted_meta.get("after_digest", ""),
                        "samples_used": _samples_used,
                    },
                )
            else:
                invalid_returns += 1
                if _samples_used > 1:
                    logger.warning(
                        "Repair for %s rejected %d mechanical sample(s); "
                        "keeping original", fname, _samples_used,
                    )
            if invalid_returns >= 2:
                logger.error(
                    "Repair aborted for %s after %d unusable response(s)",
                    fname, invalid_returns,
                )
                _record_repair_trace(
                    stage_dir,
                    phase="repair_aborted",
                    file=fname,
                    attempt=repair_attempt,
                    max_attempts=max_repair,
                    reason="unusable_responses",
                    extra={"invalid_returns": invalid_returns},
                )
                validation_log.append(
                    f"File {fname}: repair aborted after {invalid_returns} "
                    "unusable responses"
                )
                break
            validation = _with_static_issues(
                validate_code(files[fname]),
                _run_static_gate({fname: files[fname]}).for_file(fname),
            )
        if not validation.ok:
            all_valid = False
            # BUG-14: Log remaining issues prominently.  Report the repairs
            # that actually ran for this file, not the configured limit.
            logger.warning(
                "Code validation FAILED for %s after %d repair attempt(s): %s",
                fname, repair_counts.get(fname, 0), validation.summary(),
            )

    # Improvement G: RL algorithm-environment compatibility check
    for fname, code in list(files.items()):
        if not fname.endswith(".py"):
            continue
        _rl_errors = _check_rl_compatibility(code)
        if _rl_errors:
            for _rl_err in _rl_errors:
                logger.error("Stage 10: %s (in %s)", _rl_err, fname)
                validation_log.append(f"RL_COMPAT: {fname}: {_rl_err}")
            all_valid = False

    # BUG-14: Block on critical validation failures (syntax/import errors)
    if not all_valid:
        _has_critical = False
        for fname, code in files.items():
            _v = validate_code(code)
            if not _v.ok:
                for issue in _v.issues:
                    if issue.severity == "error" and issue.category in (
                        "syntax", "import",
                    ):
                        _has_critical = True
        if _has_critical:
            _performed = sum(repair_counts.values())
            logger.error(
                "Stage 10: CRITICAL validation issues remain after %d repair "
                "attempt(s) (limit %d/file). Blocking stage.",
                _performed, max_repair,
            )
            (stage_dir / "validation_report.md").write_text(
                _blocked_validation_report(repair_counts, max_repair, validation_log),
                encoding="utf-8",
            )
            return StageResult(
                stage=Stage.CODE_GENERATION,
                status=StageStatus.FAILED,
                artifacts=("validation_report.md",),
                evidence_refs=(),
            )

    # --- BUG-184: Cross-import validation — warn if a .py file imports a
    # local module that doesn't exist in the files dict.  This catches the
    # case where Beast Mode/CodeAgent produced an intermediate file that
    # got lost during repair iterations.
    _known_modules = {
        f.replace(".py", "") for f in files if f.endswith(".py")
    }
    _stdlib_and_common = {
        "os", "sys", "json", "math", "time", "copy", "re", "random",
        "pathlib", "argparse", "logging", "collections", "functools",
        "itertools", "abc", "typing", "dataclasses", "enum", "io",
        "csv", "pickle", "glob", "shutil", "subprocess", "datetime",
        "numpy", "np", "torch", "torchvision", "gymnasium", "gym",
        "sklearn", "scipy", "pandas", "matplotlib", "PIL", "tqdm",
        "einops", "timm", "transformers", "datasets", "peft",
        "stable_baselines3",
    }
    for fname, code in list(files.items()):
        if not fname.endswith(".py"):
            continue
        for _m in re.findall(
            r"^(?:from|import)\s+([a-zA-Z_][a-zA-Z0-9_]*)",
            code, re.MULTILINE,
        ):
            if (_m not in _known_modules
                    and _m not in _stdlib_and_common
                    and not _m.startswith("_")):
                logger.warning(
                    "BUG-184: %s imports '%s' which is not in generated "
                    "files — experiment may crash on import",
                    fname, _m,
                )

    # --- Write experiment directory ---
    exp_dir.mkdir(parents=True, exist_ok=True)
    # P-227 (F-1): a failed attempt must not leak modules into the delivery.
    _quarantine_stale(exp_dir, stage_dir, keep=set(files), tag="pre-attempt")
    # P-256 (R-253c): record allowed paths + content hashes before writing.
    _grant_attempt = _next_attempt_number(run_dir, int(Stage.CODE_GENERATION))
    granted_write_files(stage_dir, exp_dir, files, attempt=_grant_attempt)

    # --- Write validation report ---
    if validation_log or not all_valid:
        report_lines = ["# Code Validation Report\n"]
        if all_valid:
            report_lines.append(f"**Status**: PASSED after {attempt} total repair(s)\n")
        else:
            report_lines.append(
                f"**Status**: FAILED after {attempt} total repair attempt(s)\n"
            )
        for entry in validation_log:
            report_lines.append(f"- {entry}")
        (stage_dir / "validation_report.md").write_text(
            "\n".join(report_lines), encoding="utf-8"
        )

    # --- R10-Fix6: Code complexity and quality check ---
    from researchclaw.experiment.validator import (
        auto_fix_unbound_locals,
        check_code_complexity,
        deep_validate_files,
        fix_parameter_resets,
    )

    # --- BUG-3 fix: Programmatic auto-fix for UnboundLocalError patterns ---
    _total_ub_fixes = 0
    _total_param_resets = 0
    for fname, code in list(files.items()):
        if fname.endswith(".py"):
            fixed_code, n_fixes = auto_fix_unbound_locals(code)
            # P-344: drop ``Param = None`` lines that clobber a parameter.
            fixed_code, n_resets = fix_parameter_resets(fixed_code)
            if n_fixes or n_resets:
                files[fname] = fixed_code
                safe_join(exp_dir, fname).write_text(fixed_code, encoding="utf-8")
                _total_ub_fixes += n_fixes
                _total_param_resets += n_resets
                if n_fixes:
                    logger.info(
                        "Stage 10: auto-fixed %d UnboundLocalError risk(s) in %s",
                        n_fixes, fname,
                    )
                if n_resets:
                    logger.info(
                        "Stage 10: auto-removed %d parameter reset(s) in %s",
                        n_resets, fname,
                    )
    if _total_ub_fixes:
        logger.info(
            "Stage 10: auto-fixed %d total UnboundLocalError risks", _total_ub_fixes
        )
    if _total_param_resets:
        logger.info(
            "Stage 10: auto-removed %d total parameter reset(s)",
            _total_param_resets,
        )

    complexity_warnings: list[str] = []
    for fname, code in files.items():
        if fname.endswith(".py"):
            cw = check_code_complexity(code)
            for w in cw:
                complexity_warnings.append(f"[{fname}] {w}")
                logger.warning("Stage 10 code quality: [%s] %s", fname, w)

    # --- P1.1+P1.2: Deep quality analysis (class quality, scoping, API) ---
    # P-297: declared filenames are a blueprint contract; they must never be
    # advised to rename (the pipeline rejects undeclared files).
    blueprint_for_symbols = load_blueprint(stage_dir) or {}
    deep_warnings = deep_validate_files(
        files,
        declared_files=_blueprint_file_names(blueprint_for_symbols),
    )
    # P-262: a syntactically valid data module can still be truncated before
    # its return; make that a critical deep issue so the repair cycle rewrites
    # the file instead of letting the probe report an opaque dataset_none.
    deep_warnings.extend(check_entry_completeness(files))
    for w in deep_warnings:
        logger.warning("Stage 10 deep quality: %s", w)
    complexity_warnings.extend(deep_warnings)

    # --- P1.2: If critical deep issues found, attempt one repair cycle ---
    critical_deep = _critical_deep(deep_warnings)
    # P-227 (F-2): check the symbol contract here instead of waiting for the
    # exit gate.  Run L attempt 2 lost 7 of 9 data.py symbols during repair
    # and only failed 153 minutes later at blueprint_symbols_missing.
    for failure in check_symbol_contract(blueprint_for_symbols, files):
        critical_deep.append(f"[symbols] {failure.detail}")
    # P-296: a renamed module leaves stale imports behind (b/p294 imported
    # ``experiment_config`` while only ``config.py`` existed).
    for failure in import_resolution_issues(files):
        critical_deep.append(f"[imports] {failure}")
    # P-299: a data entry returning a local dataclass only fails at the probe
    # (dataset_shape); surface it here so a repair round runs first.
    for failure in _data_entry_return_issues(files):
        critical_deep.append(f"[data_entry] {failure}")
    if critical_deep and llm is not None:
        logger.info(
            "Stage 10: %d critical code issues found — triggering repair cycle",
            len(critical_deep),
        )
        _issues = list(critical_deep)
        _baseline = deep_warnings
        _deep_no_progress = NoProgressTracker(limit=2)
        for _round in range(1, 3):
            repair_issues = "\n".join(f"- {w}" for w in _issues)
            # P-228 (G-1): cap the stage-level repair context as well; every
            # file stays present but oversized ones keep head+tail only.
            from researchclaw.pipeline.code_agent import (
                CodeAgent as _ContextAgent,
            )
            all_code_ctx = _ContextAgent._format_files(
                files, keep_full=set(files), budget=80000,
            )
            _prev_note = (
                f"STILL NOT FIXED (previous round):\n{repair_issues}\n\n"
                if _round > 1 else ""
            )
            repair_prompt = (
                f"{_prev_note}"
                f"CRITICAL CODE QUALITY ISSUES FOUND:\n{repair_issues}\n\n"
                f"Fix ALL these issues in the code below. Return the complete "
                f"corrected files using ```filename:xxx.py format.\n\n"
                f"RULES:\n"
                f"- Preserve every declared symbol (class/function); never remove "
                f"or rename one\n"
                f"- nn.Linear/nn.Conv must be created in __init__(), not forward()\n"
                f"- Variables used after if/else must be defined before the branch\n"
                f"- Use scipy.special.erf, not np.erf\n"
                f"- Ablation/variant classes must have genuinely different logic\n"
                f"- Every class must have a real implementation, not just `pass`\n"
                f"- Ablation classes MUST override the parent method that implements "
                f"the component being ablated (e.g., if ablating attention, override "
                f"the attention method with a simpler alternative like mean pooling)\n"
                f"- IMPORT CONSISTENCY: if you write `from X import Y`, call `Y()` "
                f"directly — NOT `X.Y()`. Mixing styles causes NameError.\n"
                f"- NumPy 2.0: ndarray.ptp() was removed — use arr.max()-arr.min()\n"
                f"- NumPy 2.0: np.bool/np.int/np.float removed — use builtins\n"
                f"- Pretrained models (EfficientNet, ResNet, ViT) expect 224×224 input "
                f"— add `transforms.Resize(224)` when using CIFAR (32×32) or similar\n"
                f"- Copy-paste ablation: if two classes have identical bodies, REWRITE "
                f"the ablation to genuinely remove/reduce a component (e.g., zero out "
                f"attention weights, halve hidden dimensions, remove a loss term)\n"
                f"- KD: teacher must be frozen, add projection layers if teacher_dim != "
                f"student_dim, use temperature T=4 for soft targets\n"
                f"- FILENAME COLLISIONS: never rename a delivered file; the "
                f"filenames are part of the blueprint contract and new files "
                f"are rejected. Keep the declared name and fix the import "
                f"(e.g. `from config import Config`), never a half-rename\n\n"
                f"Current code:\n{all_code_ctx}\n"
            )
            try:
                repair_resp = _request_repair_response(
                    llm,
                    _pm.system("code_generation"),
                    repair_prompt,
                    max_tokens=_code_max_tokens,
                )
                repaired = _extract_mergeable_repair_files(
                    repair_resp.content, set(files), repair_resp,
                    metric=metric,
                )
                _repair_truncated = _repair_reply_is_truncated(repair_resp)
                _record_repair_trace(
                    stage_dir,
                    phase="project_repair",
                    prompt=repair_prompt,
                    response=repair_resp.content,
                    model=str(getattr(repair_resp, "model", "") or ""),
                    truncated=getattr(repair_resp, "truncated", None),
                    accepted=sorted(repaired),
                    rejected=sorted(set(files) - set(repaired)),
                    reason=(
                        "truncated" if _repair_truncated
                        else ("merged" if repaired else "no_valid_file")
                    ),
                    extra={"usage": {
                        "prompt_tokens": int(
                            getattr(repair_resp, "prompt_tokens", 0) or 0
                        ),
                        "completion_tokens": int(
                            getattr(repair_resp, "completion_tokens", 0) or 0
                        ),
                        "total_tokens": int(
                            getattr(repair_resp, "total_tokens", 0) or 0
                        ),
                        "finish_reason": str(
                            getattr(repair_resp, "finish_reason", "") or ""
                        ),
                    }},
                )
                if not repaired:
                    if not PROJECT_REPAIR_FALLBACK_ENABLED:
                        break
                    _fallback_targets = _deep_repair_target_files(_issues, files)
                    if not _fallback_targets:
                        break
                    files, _targeted_accepted = _run_deep_repair_targeted_fallback(
                        stage_dir=stage_dir,
                        exp_dir=exp_dir,
                        llm=llm,
                        system_prompt=_pm.system("code_generation"),
                        files=files,
                        issues=_issues,
                        blueprint=blueprint_for_symbols,
                        metric=metric,
                        round_no=_round,
                        code_max_tokens=_code_max_tokens,
                        grant_attempt=_grant_attempt,
                        trigger_reason=(
                            "project_repair_truncated" if _repair_truncated
                            else "project_repair_no_valid_file"
                        ),
                        targets=_fallback_targets,
                    )
                    if not _targeted_accepted:
                        break
                    logger.info(
                        "Stage 10 deep repair: project reply unusable; "
                        "targeted fallback accepted %d file(s): %s",
                        len(_targeted_accepted), ", ".join(_targeted_accepted),
                    )
                    _after_issues = validate_stage10_candidate(
                        files, blueprint_for_symbols, metric, exp_dir=exp_dir,
                    )
                    if _deep_no_progress.observe(issue_digest(_after_issues)):
                        _record_repair_trace(
                            stage_dir,
                            phase="repair_stalled",
                            attempt=_round,
                            max_attempts=2,
                            reason="no_progress",
                            extra={"issue_digest": issue_digest(_after_issues)},
                        )
                        logger.warning(
                            "Stage 10 deep repair: targeted fallback made no "
                            "progress on the issue set — stopping early",
                        )
                        break
                    fixed, remaining, _issues, _late_issues = (
                        _deep_repair_next_issues(
                            files,
                            baseline=_baseline,
                            blueprint=blueprint_for_symbols,
                        )
                    )
                    logger.info(
                        "Stage 10: Deep repair fixed %d of %d critical issues "
                        "(%d remain)",
                        fixed, len(critical_deep), remaining,
                    )
                    complexity_warnings.append(
                        f"[REPAIR] Deep repair fixed {fixed}/"
                        f"{len(critical_deep)} critical issues "
                        f"({remaining} remain)"
                    )
                    if not _issues:
                        break
                    if fixed == 0 and not _late_issues:
                        break
                    continue
                # B-38 M3: whole-round transaction.  The candidate is merged in
                # memory, judged by the full preflight and only then written.
                _deep_round = snapshot_round(
                    files,
                    validate_stage10_candidate(
                        files, blueprint_for_symbols, metric, exp_dir=exp_dir,
                    ),
                    round_no=_round,
                )
                _deep_candidate = _merge_repair_files(files, repaired)
                _deep_after = validate_stage10_candidate(
                    _deep_candidate, blueprint_for_symbols, metric,
                    exp_dir=exp_dir,
                )
                if not evaluate_round(_deep_round, _deep_candidate, _deep_after):
                    files = _deep_round.restore()
                    _record_repair_trace(
                        stage_dir,
                        phase="deep_repair_rolled_back",
                        attempt=_round,
                        max_attempts=2,
                        reason="preflight_regression",
                        extra={
                            "introduced": sorted({
                                issue.code for issue in _deep_round.introduced
                            }),
                            "before_digest": _deep_round.before_digest,
                            "after_digest": _deep_round.after_digest,
                        },
                    )
                    logger.warning(
                        "Stage 10 deep repair round %d introduced new "
                        "preflight issue(s) — rolled back", _round,
                    )
                    break
                files = _deep_candidate
                granted_write_files(
                    stage_dir, exp_dir, files, attempt=_grant_attempt,
                )
                logger.info(
                    "Stage 10 repair: merged %d file(s), preserved %d",
                    len(repaired), len(files) - len(repaired),
                )
                if _deep_no_progress.observe(issue_digest(_deep_after)):
                    _record_repair_trace(
                        stage_dir,
                        phase="repair_stalled",
                        attempt=_round,
                        max_attempts=2,
                        reason="no_progress",
                        extra={"issue_digest": issue_digest(_deep_after)},
                    )
                    logger.warning(
                        "Stage 10 deep repair: two rounds with the same issue "
                        "set — stopping early",
                    )
                    break
                # Re-check after repair
                fixed, remaining, _issues, _late_issues = (
                    _deep_repair_next_issues(
                        files,
                        baseline=_baseline,
                        blueprint=blueprint_for_symbols,
                    )
                )
                logger.info(
                    "Stage 10: Deep repair fixed %d of %d critical issues "
                    "(%d remain)",
                    fixed, len(critical_deep), remaining,
                )
                complexity_warnings.append(
                    f"[REPAIR] Deep repair fixed {fixed}/{len(critical_deep)} "
                    f"critical issues ({remaining} remain)"
                )
                # P-227 (F-4): feed whatever is still broken into the next
                # round; stop early when a round made no progress (Self-Refine
                # converges to the same output without new information).
                if not _issues:
                    break
                if fixed == 0 and not _late_issues:
                    break
            except Exception as exc:
                logger.debug("Deep repair failed: %s", exc)
                break

    if complexity_warnings:
        health: dict[str, Any] = {}
        health["code_complexity_warnings"] = complexity_warnings
        (stage_dir / "code_complexity.json").write_text(
            json.dumps(health, indent=2), encoding="utf-8"
        )

    # --- P1.4: LLM Code Review (Stage 10.5) ---
    # Skip when CodeAgent is active — Phase 4 review already covers this.
    if llm is not None and not _code_agent_active:
        all_code_review = "\n\n".join(
            f"# --- {fname} ---\n{code}" for fname, code in files.items()
        )
        if len(all_code_review) > 12000:
            all_code_review = all_code_review[:12000] + "\n... [truncated]"
        review_prompt = (
            f"You are a senior researcher reviewing experiment code for a "
            f"research submission.\n\n"
            f"TOPIC: {config.research.topic}\n"
            f"EXPERIMENT PLAN:\n{exp_plan[:3000]}\n\n"
            f"CODE:\n```python\n{all_code_review}\n```\n\n"
            f"Review the code and return JSON with this EXACT structure:\n"
            f'{{"score": <1-10>, "issues": ['
            f'{{"severity": "critical|major|minor", '
            f'"description": "...", "fix": "..."}}], '
            f'"verdict": "pass|needs_fix"}}\n\n'
            f"Check specifically:\n"
            f"1. Does each algorithm/method have a DISTINCT implementation? "
            f"(Not just renamed copies)\n"
            f"2. Are ablation conditions genuinely different from the main method?\n"
            f"3. Are loss functions / training loops mathematically correct?\n"
            f"4. Will the code actually run without errors? Check variable scoping, "
            f"API usage, tensor shape compatibility.\n"
            f"5. Is the code complex enough for a research paper? (Not trivial)\n"
            f"6. Are experimental conditions fairly compared (same seeds, data)?\n"
            f"7. If using pretrained models (EfficientNet, ResNet, ViT), are input "
            f"images resized to the model's expected size (e.g., 224x224)? CIFAR "
            f"images are 32x32 and MUST be resized for pretrained models.\n"
            f"8. Are imports consistent? `from X import Y` must use `Y()`, not `X.Y()`.\n"
        )
        try:
            review_resp = llm.chat(
                [{"role": "user", "content": review_prompt}],
                system="You are a meticulous ML code reviewer. Be strict.",
                max_tokens=2048,
            )
            # Extract JSON from LLM response (may be wrapped in markdown fences)
            _review_text = review_resp.content if hasattr(review_resp, "content") else str(review_resp)
            # Strip markdown JSON fences if present
            _review_text = _review_text.strip()
            if _review_text.startswith("```"):
                _lines = _review_text.splitlines()
                _start = 1 if _lines[0].strip().startswith("```") else 0
                _end = len(_lines) - 1 if _lines[-1].strip() == "```" else len(_lines)
                _review_text = "\n".join(_lines[_start:_end])
            review_data = _safe_json_loads(_review_text, {})
            if isinstance(review_data, dict):
                review_score = review_data.get("score", 0)
                review_verdict = review_data.get("verdict", "unknown")
                review_issues = review_data.get("issues", [])

                # Write review report
                review_report = {
                    "score": review_score,
                    "verdict": review_verdict,
                    "issues": review_issues,
                    "timestamp": _utcnow_iso(),
                }
                (stage_dir / "code_review.json").write_text(
                    json.dumps(review_report, indent=2), encoding="utf-8"
                )

                # If critical issues found and score low, attempt fix
                critical_issues = [
                    i for i in review_issues
                    if isinstance(i, dict)
                    and i.get("severity") == "critical"
                ]
                if critical_issues and review_score <= 4:
                    logger.warning(
                        "Stage 10 code review: score=%d, %d critical issues — "
                        "attempting fix",
                        review_score, len(critical_issues),
                    )
                    fix_descriptions = "\n".join(
                        f"- [{i.get('severity', '?')}] {i.get('description', '?')}: "
                        f"{i.get('fix', 'no fix suggested')}"
                        for i in critical_issues
                    )
                    fix_prompt = (
                        f"Code review found {len(critical_issues)} CRITICAL issues "
                        f"(score: {review_score}/10):\n{fix_descriptions}\n\n"
                        f"Fix ALL critical issues. Return complete corrected files "
                        f"using ```filename:xxx.py format.\n\n"
                        f"Current code:\n"
                        + "\n\n".join(
                            f"```filename:{f}\n{c}\n```" for f, c in files.items()
                        )
                    )
                    try:
                        fix_resp = _request_repair_response(
                            llm,
                            _pm.system("code_generation"),
                            fix_prompt,
                            max_tokens=_code_max_tokens,
                        )
                        fixed_files = _extract_mergeable_repair_files(
                            fix_resp.content, set(files), fix_resp,
                            metric=metric,
                        )
                        if fixed_files:
                            files = _merge_repair_files(files, fixed_files)
                            granted_write_files(
                                stage_dir, exp_dir, files, attempt=_grant_attempt,
                            )
                            logger.info(
                                "Stage 10 fix: merged %d file(s), preserved %d",
                                len(fixed_files), len(files) - len(fixed_files),
                            )
                            logger.info(
                                "Stage 10: Code fixed after review "
                                "(was %d/10, %d critical issues)",
                                review_score, len(critical_issues),
                            )
                    except Exception as exc:
                        logger.debug("Review-fix failed: %s", exc)
        except Exception as exc:
            logger.debug("Code review failed: %s", exc)

    # --- FIX-3: Topic-experiment alignment check ---
    # BUG-171: Previous 8000-char truncation caused false-positive misalignment
    # for multi-file experiments (30-90K chars). LLM saw "[truncated]" and
    # concluded code was incomplete. Fix: build a structured summary that
    # includes file inventory + full main.py + per-file function/class headers.
    alignment_ok = True
    alignment_note = ""
    alignment_report = None
    _alignment_bp: dict[str, Any] = {}
    if llm is not None:
        # P-249 (W3): A1 deterministic checks + A2 structural evidence +
        # A3 independent reviewer.  The calibrated verdict replaces the old
        # single-boolean judge; ``warn`` mode records without blocking.
        _alignment_bp = load_blueprint(stage_dir) or {}
        _alignment_mode = str(
            getattr(config.experiment, "stage10_alignment_judge", "warn") or "warn"
        ).strip().lower()
        if _alignment_mode not in ("warn", "hard"):
            _alignment_mode = "warn"
        if not bool(getattr(config.experiment, "stage10_gate_order_v2", True)):
            # Legacy gate order keeps the old FAILED+retry semantics; the
            # calibrated judge must not run in hard mode alongside it.
            _alignment_mode = "warn"
        _reviewer = build_reviewer_llm(config)
        _judge_independent = _reviewer is not None and _reviewer is not llm
        _judge_llm = _reviewer or llm

        def _evaluate_alignment(_files):
            return _build_alignment_report(
                config.research.topic,
                _files,
                _alignment_bp,
                exp_plan,
                _judge_llm,
                independent=_judge_independent,
                mode=_alignment_mode,
            )

        def _alignment_note_of(_report):
            if _report.hard_failures:
                return "; ".join(
                    f"{item.get('code')}: {item.get('detail')}"
                    for item in _report.hard_failures[:4]
                )
            return str(_report.judge.get("reason") or "Misaligned")

        def _alignment_suggestions_of(_report):
            if _report.hard_failures:
                return "Fix: " + "; ".join(
                    str(item.get("code")) for item in _report.hard_failures
                )
            return str(_report.judge.get("suggestions") or "")

        alignment_report = _evaluate_alignment(files)
        all_code_for_check = alignment_report.evidence_digest
        alignment_ok = alignment_report.verdict == "aligned"
        alignment_note = _alignment_note_of(alignment_report)
        suggestions = _alignment_suggestions_of(alignment_report)
        (stage_dir / "alignment_report.json").write_text(
            json.dumps(alignment_report.to_dict(), indent=2), encoding="utf-8",
        )
        _journal_alignment(
            stage_dir, "initial", "done" if alignment_ok else "misaligned",
            alignment_report.evidence_digest,
        )
        try:
            # P-250 review fix (A-1): only a ``misaligned`` verdict triggers
            # repair.  ``unknown`` is insufficient evidence — it must neither
            # repair nor block (P-246 E1-e).
            if alignment_report.verdict == "misaligned":
                logger.warning(
                    "Stage 10: Topic-experiment MISALIGNMENT detected: %s",
                    alignment_note,
                )
                # P-249 (W3): one targeted repair under v2 gate order; the
                # legacy path keeps its two-attempt loop.
                _max_regen = (
                    1
                    if bool(getattr(config.experiment, "stage10_gate_order_v2", True))
                    else 2
                )
                for _regen_attempt in range(1, _max_regen + 1):
                    logger.info(
                        "Stage 10: Alignment regen attempt %d/%d",
                        _regen_attempt, _max_regen,
                    )
                    # P-227 (F-3): anchor the regeneration to the blueprint so
                    # the model cannot replace the project with a generic
                    # harness (run L attempt 1) or drop declared symbols.
                    _bp = load_blueprint(stage_dir) or {}
                    _bp_names = _blueprint_file_names(_bp)
                    _bp_block = "\n".join(
                        f"- {name}: "
                        + (", ".join(declared_symbols(_bp, name))
                           or "(no declared symbols)")
                        for name in sorted(_bp_names)
                    ) or "- (blueprint unavailable)"
                    _monitor_guidance = _alignment_contract_guidance(alignment_report)
                    _monitor_block = (
                        f"MONITOR CONTRACT GUIDANCE:\n{_monitor_guidance}\n\n"
                        if _monitor_guidance else ""
                    )
                    regen_prompt = (
                        f"The experiment code you previously generated does NOT align "
                        f"with the research topic.\n\n"
                        f"TOPIC: {config.research.topic}\n"
                        f"MISALIGNMENT: {alignment_note}\n"
                        f"SUGGESTIONS: {suggestions}\n\n"
                        f"{_monitor_block}"
                        f"REGENERATE the experiment code to DIRECTLY test the stated "
                        f"topic. The code MUST implement the core technique described "
                        f"in the topic, not a generic proxy.\n\n"
                        f"BLUEPRINT FILES (the complete set — do not add or remove):\n"
                        f"{_bp_block}\n\n"
                        f"CRITICAL CONSTRAINTS:\n"
                        f"- You MUST implement the EXACT algorithm/method from the topic.\n"
                        f"- Do NOT substitute a deep-learning proxy (ResNet, BERT, etc.) "
                        f"when the topic describes a tabular, bandit, or game-theoretic method.\n"
                        f"- Use ONLY lightweight CPU-friendly libraries (numpy, scipy, "
                        f"sklearn) unless the topic EXPLICITLY requires deep learning.\n"
                        f"- The experiment must be self-contained and runnable without GPU.\n"
                        f"- Keep every declared symbol with the same name; do not drop "
                        f"or rename modules.\n\n"
                        f"{pkg_hint}\n{compute_budget}\n"
                        f"PLAN:\n{exp_plan}\n\n"
                        f"Return multiple files using ```filename:xxx.py format."
                    )
                    regen_resp = _chat_with_prompt(
                        llm,
                        system=_pm.system("code_generation"),
                        user=regen_prompt,
                        max_tokens=_code_max_tokens,
                    )
                    regen_files = _extract_multi_file_blocks(regen_resp.content)
                    if not regen_files or "main.py" not in regen_files:
                        logger.warning(
                            "Stage 10: Regen attempt %d produced no main.py",
                            _regen_attempt,
                        )
                        continue
                    # P-227 (F-3): keep the blueprint's file set.  Unknown
                    # modules are dropped, and a file the regen omitted keeps
                    # its previous version instead of disappearing.
                    _allowed = _bp_names | {"main.py"}
                    _kept = {
                        name: code for name, code in regen_files.items()
                        if Path(name).name in _allowed
                    }
                    _before = dict(files)
                    files = {**files, **_kept}
                    _quarantine_stale(
                        exp_dir, stage_dir, keep=set(files),
                        tag=f"regen-{_regen_attempt}",
                    )
                    granted_write_files(
                        stage_dir, exp_dir, files, attempt=_grant_attempt,
                    )
                    # P-231 (D-1/D-4): the regen may drop the guard or the
                    # declared symbols; repair in place, then validate the whole
                    # set before keeping the write.
                    files = _ensure_entrypoint(
                        files,
                        llm=llm,
                        pm=_pm,
                        topic=config.research.topic,
                        metric=metric,
                        exp_dir=exp_dir,
                        exp_plan=exp_plan,
                        blueprint=_bp,
                        best_of=_entry_best_of,
                        stage_dir=stage_dir,
                    )
                    # P-229: regen may drop declared symbols from any module.
                    files = _ensure_symbol_contract(
                        files,
                        stage_dir=stage_dir,
                        exp_dir=exp_dir,
                        llm=llm,
                        pm=_pm,
                        topic=config.research.topic,
                        metric=metric,
                    )
                    _regen_problems = _new_contract_issues(
                        _before, files, _bp, metric,
                    )
                    if _regen_problems:
                        logger.error(
                            "Stage 10: regen attempt %d rejected (%s) — "
                            "restoring the previous files",
                            _regen_attempt,
                            "; ".join(_regen_problems[:4]),
                        )
                        files = _before
                        for fname, code in files.items():
                            safe_join(exp_dir, fname).write_text(
                                code, encoding="utf-8",
                            )
                        continue
                    # P-249 (W3): re-run A1/A2/A3 on the regenerated files.
                    alignment_report = _evaluate_alignment(files)
                    (stage_dir / "alignment_report.json").write_text(
                        json.dumps(alignment_report.to_dict(), indent=2),
                        encoding="utf-8",
                    )
                    if alignment_report.verdict == "aligned":
                        alignment_ok = True
                        alignment_note = (
                            f"Regenerated after alignment check "
                            f"(attempt {_regen_attempt})"
                        )
                        _journal_alignment(
                            stage_dir, f"regen-{_regen_attempt}", "done",
                            alignment_report.evidence_digest,
                        )
                        logger.info(
                            "Stage 10: Code aligned after regen attempt %d",
                            _regen_attempt,
                        )
                        break
                    alignment_note = _alignment_note_of(alignment_report)
                    suggestions = _alignment_suggestions_of(alignment_report)
                    _journal_alignment(
                        stage_dir, f"regen-{_regen_attempt}", "misaligned",
                        alignment_report.evidence_digest,
                    )
                    logger.warning(
                        "Stage 10: Regen attempt %d still misaligned: %s",
                        _regen_attempt, alignment_note,
                    )
        except Exception as exc:
            logger.debug("Alignment check failed: %s", exc)

    # --- FIX-7: Ablation distinctness check ---
    main_code = files.get("main.py", "")
    if llm is not None and main_code and "condition" in main_code.lower():
        try:
            ablation_prompt = (
                f"Examine this experiment code:\n```python\n{main_code[:6000]}\n```\n\n"
                "Check if any experimental conditions (methods/ablations) have "
                "IDENTICAL configurations (same hyperparameters, same code paths). "
                "Answer JSON: "
                '{"has_duplicates": true/false, "details": "which conditions are identical"}'
            )
            abl_resp = llm.chat(
                [{"role": "user", "content": ablation_prompt}],
                system="You are a code reviewer checking experimental conditions.",
                max_tokens=512,
            )
            abl_data = _safe_json_loads(abl_resp.content, {})
            if isinstance(abl_data, dict) and abl_data.get("has_duplicates"):
                logger.warning(
                    "Stage 10: Duplicate ablation conditions detected: %s",
                    abl_data.get("details", ""),
                )
                (stage_dir / "ablation_warning.json").write_text(
                    json.dumps(abl_data, indent=2), encoding="utf-8"
                )
                # --- Attempt ablation repair ---
                all_code_ctx = "\n\n".join(
                    f"```filename:{f}\n{c}\n```" for f, c in files.items()
                )
                dup_details = abl_data.get("details", "unknown")
                abl_repair_prompt = (
                    f"ABLATION REPAIR REQUIRED — duplicate conditions detected:\n"
                    f"{dup_details}\n\n"
                    f"Rewrite the ablation/variant conditions so each one is "
                    f"GENUINELY DIFFERENT. Concrete strategies:\n"
                    f"- 'no_<component>': REMOVE the component entirely "
                    f"(e.g., replace attention with mean pooling, remove a loss term)\n"
                    f"- 'reduced_capacity': HALVE hidden dimensions or layers\n"
                    f"- Different conditions MUST produce different outputs on the "
                    f"same input. Add a startup assertion that runs one forward pass "
                    f"per condition on identical input and prints:\n"
                    f"  ABLATION_CHECK: <cond1> vs <cond2> outputs_differ=True\n\n"
                    f"Return ALL files using ```filename:xxx.py format.\n\n"
                    f"Current code:\n{all_code_ctx}\n"
                )
                try:
                    abl_repair_resp = _chat_with_prompt(
                        llm,
                        _pm.system("code_generation"),
                        abl_repair_prompt,
                        max_tokens=_code_max_tokens,
                    )
                    # P-267: a partial/truncated reply must never replace the
                    # whole project (run b16 lost a complete data.py here).
                    _abl_truncated = bool(
                        getattr(abl_repair_resp, "truncated", False)
                    ) or getattr(abl_repair_resp, "finish_reason", "") == "length"
                    repaired_files = _accept_ablation_repair(
                        abl_repair_resp.content,
                        files=files,
                        blueprint=load_blueprint(stage_dir) or {},
                        truncated=_abl_truncated,
                        metric=metric,
                    )
                    if repaired_files:
                        files = _merge_repair_files(files, repaired_files)
                        granted_write_files(
                            stage_dir, exp_dir, files, attempt=_grant_attempt,
                        )
                        logger.info(
                            "Stage 10: Ablation repair applied — merged %d "
                            "file(s): %s",
                            len(repaired_files),
                            ", ".join(sorted(repaired_files)),
                        )
                    else:
                        logger.warning(
                            "Stage 10: Ablation repair produced no usable file "
                            "(truncated=%s) — keeping the previous files",
                            _abl_truncated,
                        )
                    try:
                        _record_repair_trace(
                            stage_dir,
                            phase="ablation_repair",
                            file="",
                            prompt=abl_repair_prompt,
                            response=abl_repair_resp.content,
                            model=str(
                                getattr(abl_repair_resp, "model", "") or ""
                            ),
                            truncated=_abl_truncated,
                            accepted=sorted(repaired_files),
                            rejected=[],
                            reason=(
                                "truncated" if _abl_truncated
                                else "applied" if repaired_files
                                else "no_valid_file"
                            ),
                            extra={
                                "response_chars": len(
                                    abl_repair_resp.content or ""
                                ),
                            },
                        )
                    except Exception:  # noqa: BLE001 - trace is best-effort
                        logger.debug("could not record ablation repair trace",
                                     exc_info=True)
                except Exception as exc:
                    logger.debug("Ablation repair failed: %s", exc)
        except Exception as exc:
            logger.debug("Ablation validation skipped: %s", exc)

    # --- Write spec ---
    file_list = ", ".join(f"`{f}`" for f in sorted(files.keys()))
    main_validation = validate_code(files.get("main.py", ""))
    _align_status = "ALIGNED" if alignment_ok else f"MISALIGNED: {alignment_note}"
    spec = f"""# Experiment Specification

## Topic
{config.research.topic}

## Project Structure
Multi-file experiment project with {len(files)} file(s): {file_list}

## Entry Point
`main.py` \u2014 executed directly via sandbox

## Outputs
- `main.py` emits metric lines in `name: value` format
- Primary metric key: `{metric}`

## Topic-Experiment Alignment
{_align_status}

## Constraints
- Time budget per run: {config.experiment.time_budget_sec}s
- Max iterations: {config.experiment.max_iterations}
- Self-contained execution (no external data, no network)
- Validated: {main_validation.summary()}

## Generated
{_utcnow_iso()}
"""
    (stage_dir / "experiment_spec.md").write_text(spec, encoding="utf-8")

    artifacts = ["experiment/", "experiment_spec.md"]
    if (stage_dir / "validation_report.md").exists():
        artifacts.append("validation_report.md")

    # P-252 review fix (D-18): attribute every gate record to the current
    # attempt so a frame can fold gates per (stage, attempt).
    _gate_attempt = _next_attempt_number(run_dir, int(Stage.CODE_GENERATION))

    def _record_gate(*args, **kwargs):
        kwargs.setdefault("attempt", _gate_attempt)
        return _gate_record(*args, **kwargs)

    # BUG-R6-01: Fail stage if alignment check detected persistent mismatch
    # after all regen attempts, instead of silently proceeding.
    # P-247 (W1): with gate_order_v2 the LLM alignment judge is a soft signal:
    # persistent mismatch is recorded as alignment_quality and does NOT fail
    # the stage or trigger a whole-stage retry before the deterministic probe
    # and metric contract have run.
    if not alignment_ok:
        # P-250 review fixes (A-1/A-2):
        # - legacy (gate_order_v2=False) keeps the P-247 rollback contract:
        #   persistent misalignment FAILs the stage with exit_class unset so
        #   the executor's whole-stage retry behaviour is restored;
        # - under v2, blocking requires an explicit ``hard`` judge AND a
        #   ``misaligned`` verdict; ``unknown`` never blocks (P-246 E1-e).
        _alignment_judge_mode = str(
            getattr(config.experiment, "stage10_alignment_judge", "warn") or "warn"
        ).strip().lower()
        _legacy_alignment = not bool(
            getattr(config.experiment, "stage10_gate_order_v2", True)
        )
        _alignment_verdict = (
            alignment_report.verdict if alignment_report is not None else "unknown"
        )
        _alignment_extra = {
            "verdict": _alignment_verdict,
            "independent": (
                bool(alignment_report.independent)
                if alignment_report is not None else False
            ),
            "hard_failures": (
                [item.get("code") for item in alignment_report.hard_failures]
                if alignment_report is not None else []
            ),
        }
        if _legacy_alignment:
            _record_gate(
                stage_dir,
                "alignment",
                "fail",
                exit_class=None,
                reason=alignment_note,
                extra=_alignment_extra,
            )
            logger.error(
                "Stage 10: Persistent topic-experiment misalignment after all "
                "regen attempts. Failing stage. Reason: %s",
                alignment_note,
            )
            return StageResult(
                stage=Stage.CODE_GENERATION,
                status=StageStatus.FAILED,
                artifacts=tuple(artifacts),
                evidence_refs=tuple(f"stage-10/{a}" for a in artifacts),
                error=f"Topic-experiment misalignment: {alignment_note}",
            )
        if _alignment_verdict == "misaligned" and _alignment_judge_mode == "hard":
            _record_gate(
                stage_dir,
                "alignment",
                "fail",
                exit_class="alignment_quality",
                reason=alignment_note,
                extra=_alignment_extra,
            )
            logger.error(
                "Stage 10: persistent topic-experiment misalignment (hard "
                "judge): %s",
                alignment_note,
            )
            return StageResult(
                stage=Stage.CODE_GENERATION,
                status=StageStatus.FAILED,
                artifacts=tuple(artifacts),
                evidence_refs=tuple(f"stage-10/{a}" for a in artifacts),
                error=f"Topic-experiment misalignment: {alignment_note}",
                exit_class="alignment_quality",
            )
        # warn mode, or unknown under hard mode: record, never block.
        _record_gate(
            stage_dir,
            "alignment",
            "warn",
            exit_class="alignment_quality",
            reason=alignment_note,
            extra=_alignment_extra,
        )
        logger.warning(
            "Stage 10: alignment %s recorded as alignment_quality (soft "
            "gate): %s",
            _alignment_verdict, alignment_note,
        )
    else:
        _record_gate(
            stage_dir, "alignment", "pass",
            extra={
                "verdict": "aligned",
                "judge": (
                    alignment_report.judge.get("verdict")
                    if alignment_report is not None else "skipped"
                ),
            },
        )

    # B-29: repair loops can still degrade main.py; regenerate before the gate.
    metric = resolve_metric(stage_dir, metric)
    files = _ensure_entrypoint(
        files,
        llm=llm,
        pm=_pm,
        topic=config.research.topic,
        metric=metric,
        exp_dir=exp_dir,
        exp_plan=exp_plan,
        blueprint=load_blueprint(stage_dir),
        best_of=_entry_best_of,
        stage_dir=stage_dir,
    )
    # P-229: re-check after the final entrypoint regeneration (run M lost
    # evaluate_monitor/run_condition/set_seed/train_model here).
    files = _ensure_symbol_contract(
        files,
        stage_dir=stage_dir,
        exp_dir=exp_dir,
        llm=llm,
        pm=_pm,
        topic=config.research.topic,
        metric=metric,
    )

    # P-247 (W2): reject entrypoints that swallow metric failures and return a
    # constant.  Static only; runtime value validation happens in Stage 12.
    _scan_findings = _metric_scan_source(files.get("main.py", ""))
    (stage_dir / "metric_scan.json").write_text(
        json.dumps(
            [
                {
                    "line": f.line,
                    "code": f.code,
                    "severity": f.severity,
                    "detail": f.detail,
                }
                for f in _scan_findings
            ],
            indent=2,
        ),
        encoding="utf-8",
    )
    if _metric_hard_findings(_scan_findings):
        _metric_hard = bool(
            getattr(config.experiment, "stage10_metric_contract", True)
        )
        _record_gate(
            stage_dir,
            "metric_scan",
            "fail" if _metric_hard else "warn",
            exit_class="metric_invalid",
            reason="; ".join(
                f"{f.code}@{f.line}" for f in _scan_findings if f.severity == "fail"
            ),
        )
        if _metric_hard:
            logger.error("Stage 10: metric silent-failure scan failed")
            return StageResult(
                stage=Stage.CODE_GENERATION,
                status=StageStatus.FAILED,
                artifacts=tuple(artifacts),
                evidence_refs=tuple(f"stage-10/{a}" for a in artifacts),
                error=(
                    "metric silent-failure scan failed: "
                    + "; ".join(
                        f"{f.code}@{f.line}"
                        for f in _scan_findings if f.severity == "fail"
                    )
                ),
                exit_class="metric_invalid",
            )
    else:
        _record_gate(
            stage_dir, "metric_scan", "pass",
            extra={"findings": len(_scan_findings)},
        )

    # P-231 (D-5): compile + import smoke before the evidence gate.  Repairs
    # rewrite whole files, so a syntactic accident that every path accepted
    # (run O: data.py kept an unterminated string from an earlier attempt)
    # must be caught here rather than in Stage 12.
    _smoke_failures, _smoke_warnings = _smoke_modules(files, exp_dir)
    for _warning in _smoke_warnings:
        logger.warning("Stage 10: %s", _warning)
    if _smoke_failures:
        _record_gate(
            stage_dir, "smoke", "fail",
            exit_class="hard_contract",
            reason="; ".join(_smoke_failures[:3]),
        )
        logger.error(
            "Stage 10: code smoke check failed: %s", "; ".join(_smoke_failures),
        )
        return StageResult(
            stage=Stage.CODE_GENERATION,
            status=StageStatus.FAILED,
            artifacts=tuple(artifacts),
            evidence_refs=tuple(f"stage-10/{a}" for a in artifacts),
            error="Code smoke check failed: " + "; ".join(_smoke_failures[:3]),
            exit_class="hard_contract",
        )
    _record_gate(stage_dir, "smoke", "pass")

    # R-1 (P-242): the modules must run together, not just import.  Call the
    # generated data/train/monitor code directly so a None dataset, a broken
    # forward(), or a monitor that needs a window fails Stage 10 here, before
    # the evidence gate.  One repair round, one file.
    _probe_layers = str(
        getattr(config.experiment, "stage10_probe_layers", "v1") or "v1"
    ).strip().lower()
    if _probe_layers not in ("v1", "v2"):
        _probe_layers = "v1"
    # P-262: fail on a truncated data entry with the file/function named.
    # Compilation and smoke checks cannot see a function that ends early and
    # implicitly returns None; the probe would only report dataset_none.
    _probe_sources = _experiment_sources(exp_dir, files)
    _expected_monitors = _blueprint_monitor_names(blueprint_for_symbols)
    _incomplete_entries = check_entry_completeness(_probe_sources)
    if _incomplete_entries:
        _incomplete_reason = "; ".join(_incomplete_entries[:3])
        _record_gate(
            stage_dir, "entry_contract", "fail",
            exit_class="hard_contract", reason=_incomplete_reason,
        )
        logger.error(
            "Stage 10: incomplete generated entry: %s", _incomplete_reason
        )
        return StageResult(
            stage=Stage.CODE_GENERATION,
            status=StageStatus.FAILED,
            artifacts=tuple(artifacts),
            evidence_refs=tuple(f"stage-10/{a}" for a in artifacts),
            error="generated entry incomplete: " + _incomplete_reason,
            exit_class="hard_contract",
        )
    _probe = run_probe(
        exp_dir,
        timeout_sec=180,
        min_samples=config.experiment.probe_min_samples,
        layers=_probe_layers,
        expected_monitors=_expected_monitors,
    )
    write_probe_report(stage_dir, _probe)
    artifacts.append("integration_probe.json")
    _probe_hard = getattr(_probe, "layer", "hard_fail") == "hard_fail"
    _probe_alignment_hard = _alignment_hard_codes(alignment_report)
    _probe_rounds = 0
    _probe_invalid_hint = ""
    if _probe_hard:
        # P-293 (D-293-2): a repair can expose the next contract failure
        # (2026-12-05: data_entry broadcast fixed, dataset_shape mapping
        # surfaced).  Allow a second round within a fixed budget.
        while True:
            # P-262: repair targets come from disk as well as the in-memory map;
            # an entrypoint repair may have reduced ``files`` to main.py while the
            # probe failed in data.py on disk.
            _probe_targets = _next_probe_repair_round(
                _probe_rounds, _probe, _probe_sources, llm,
            )
            if not _probe_targets:
                if getattr(_probe, "layer", "hard_fail") != "hard_fail":
                    break
                if _probe_rounds >= PROBE_REPAIR_ROUNDS:
                    logger.info(
                        "Stage 10: probe repair budget exhausted after %d "
                        "round(s)", _probe_rounds,
                    )
                elif llm is None:
                    # P-261: make a skipped repair round visible; otherwise a
                    # fast stage failure looks like the probe rejected without
                    # retrying.
                    logger.warning(
                        "Stage 10: probe repair skipped — no LLM client available"
                    )
                else:
                    logger.warning(
                        "Stage 10: probe repair skipped — probe files %s not in "
                        "experiment sources %s",
                        _probe.files, sorted(_probe_sources)[:8],
                    )
                break
            _probe_rounds += 1
            # B-38 M3 (Q-2): runtime repairs are record-only — no disk rollback.
            _record_repair_trace(
                stage_dir,
                phase="probe_repair_round",
                attempt=_probe_rounds,
                max_attempts=PROBE_REPAIR_ROUNDS,
                extra={
                    "issue_digest": text_issue_digest([
                        f"{getattr(_probe, 'layer', '')}:{name}"
                        for name in (getattr(_probe, "files", None) or [])
                    ]),
                    "failed_steps": _probe_failed_steps(_probe),
                    "alignment_hard_failures": list(_probe_alignment_hard),
                },
            )
            logger.info(
                "Stage 10: probe repair round %d/%d for %s",
                _probe_rounds, PROBE_REPAIR_ROUNDS, ", ".join(_probe_targets),
            )
            _probe_ctx = "\n\n".join(
                f"```filename:{_name}\n{_code}\n```"
                for _name, _code in _probe_sources.items()
            )
            # P-300: one round repairs every failing file the probe reported.
            _probe_repaired = 0
            _probe_retryable_rejections = 0
            for _probe_target in _probe_targets:
                # P-243 (H-1): the train contract guidance is only added for a
                # missing entry; a runtime exception keeps its own error text.
                _probe_issues = _probe_repair_issues_for_target(
                    _probe, _probe_target,
                )
                _probe_issues = _probe_issues_with_alignment(
                    _probe_issues, _probe_alignment_hard,
                )
                if _probe_invalid_hint:
                    _probe_issues = _probe_issues + "\n" + _probe_invalid_hint
                _probe_source = _probe_sources.get(_probe_target, "")
                _probe_cont = False
                _probe_fixed = ""
                if _is_large_file(_probe_source):
                    # P-300 (S3): a large file is patched, never rewritten.
                    _probe_fixed = _probe_block_edit_repair(
                        llm, _pm, _probe_target, _probe_source, _probe_issues,
                    ) or ""
                if not _probe_fixed:
                    # P-311: a single failing definition fits one reply even
                    # when the file itself does not.
                    for _probe_symbol in _probe_symbols_for_target(
                        _probe, _probe_target, _probe_sources,
                    ):
                        _probe_fixed = _probe_symbol_repair(
                            llm, _pm, _probe_target, _probe_source,
                            _probe_symbol, _probe_issues,
                        ) or ""
                        if _probe_fixed:
                            logger.info(
                                "Stage 10: probe repair for %s replaced "
                                "`%s` only", _probe_target, _probe_symbol,
                            )
                            break
                if not _probe_fixed:
                    _probe_issues_text = _probe_issues
                    _probe_lessons = _run_lessons_summary(run_dir)
                    if _probe_lessons:
                        _probe_issues_text = (
                            f"{_probe_issues_text}\n\n{_probe_lessons}"
                        )
                    _probe_prompt = _pm.sub_prompt(
                        "code_repair",
                        fname=_probe_target,
                        issues_text=_probe_issues_text,
                        all_files_ctx=_probe_ctx,
                    )
                    _probe_resp = _request_repair_response(
                        llm, _probe_prompt.system, _probe_prompt.user,
                        max_tokens=_code_max_tokens,
                    )
                    _probe_cont = bool(
                        getattr(_probe_resp, "continuation_used", False)
                    )
                    # P-243 (H-4): never fall back to an arbitrary first fence —
                    # an ambiguous reply skips this file rather than corrupting
                    # it.
                    _probe_fixed = _probe_repair_code(
                        _probe_resp.content, _probe_target,
                    )
                if not _probe_fixed:
                    logger.warning(
                        "Stage 10: probe repair produced no usable change for "
                        "%s — skipping this file", _probe_target,
                    )
                    if PROBE_REPAIR_RESILIENCE_ENABLED and _probe_cont:
                        _probe_cont_reason = "continuation_invalid"
                        _probe_cont_error = (
                            "response produced no usable file block after "
                            "continuation"
                        )
                        _probe_repair_reject_trace(
                            stage_dir,
                            target=_probe_target,
                            round_no=_probe_rounds,
                            reason=_probe_cont_reason,
                            error=_probe_cont_error,
                            continuation_used=True,
                        )
                        _probe_retryable_rejections += 1
                        _probe_invalid_hint = (
                            f"Previous repair for {_probe_target} produced "
                            f"invalid output after truncation: "
                            f"{_probe_cont_error}; return a complete "
                            "syntactically valid file."
                        )
                    continue
                try:
                    compile(_probe_fixed, _probe_target, "exec")
                except SyntaxError as _probe_exc:
                    logger.warning(
                        "Stage 10: probe repair for %s did not compile: %s",
                        _probe_target, _probe_exc,
                    )
                    if PROBE_REPAIR_RESILIENCE_ENABLED:
                        _probe_compile_reason = (
                            "continuation_invalid" if _probe_cont
                            else "compile_error"
                        )
                        _probe_repair_reject_trace(
                            stage_dir,
                            target=_probe_target,
                            round_no=_probe_rounds,
                            reason=_probe_compile_reason,
                            error=str(_probe_exc),
                            continuation_used=_probe_cont,
                        )
                        _probe_retryable_rejections += 1
                        _probe_invalid_hint = (
                            f"Previous repair for {_probe_target} produced "
                            f"invalid Python: {_probe_exc}; return a complete "
                            "syntactically valid file."
                        )
                    continue
                # P-299: a probe repair must not introduce a contract
                # regression (p296: the repaired data.py went back to returning
                # a local dataclass, and the next probe failed at
                # dataset_shape).
                _probe_candidate = {
                    **_probe_sources, _probe_target: _probe_fixed,
                }
                _probe_regressions = _new_contract_issues(
                    _probe_sources, _probe_candidate, _alignment_bp, metric,
                )
                if _probe_regressions:
                    logger.warning(
                        "Stage 10: probe repair for %s rejected — introduced "
                        "contract regression: %s", _probe_target,
                        "; ".join(_probe_regressions[:2]),
                    )
                    continue
                # P-384 (G-3/G-4): transactional candidate preflight — write the
                # candidate into a temp copy, run the probe there, and commit
                # only when a previously-failing step is fixed with no
                # pass->fail regression (rejections leave exp_dir untouched).
                if PROBE_CANDIDATE_PREFLIGHT:
                    _candidate_verdict = _preflight_probe_candidate(
                        _probe_candidate,
                        stage_dir=stage_dir,
                        exp_dir=exp_dir,
                        previous_probe=_probe,
                        target=_probe_target,
                        round_no=_probe_rounds,
                        timeout_sec=PROBE_CANDIDATE_TIMEOUT_SEC,
                        min_samples=config.experiment.probe_min_samples,
                        layers=_probe_layers,
                        expected_monitors=_expected_monitors,
                        run_probe_fn=run_probe,
                    )
                    if not _candidate_verdict.accepted:
                        logger.warning(
                            "Stage 10: probe repair for %s rejected by preflight "
                            "(%s): %s", _probe_target,
                            _candidate_verdict.reason,
                            _candidate_verdict.diff_text(),
                        )
                        continue
                files[_probe_target] = _probe_fixed
                _probe_sources[_probe_target] = _probe_fixed
                _probe_path = exp_dir / _probe_target
                _probe_path.parent.mkdir(parents=True, exist_ok=True)
                _probe_path.write_text(_probe_fixed, encoding="utf-8")
                _probe_repaired += 1
            if not _probe_repaired:
                if _probe_should_retry_after_rejections(
                    0, _probe_retryable_rejections, _probe_rounds,
                ):
                    logger.info(
                        "Stage 10: probe repair candidate rejected before "
                        "preflight; retrying within budget (round %d/%d)",
                        _probe_rounds, PROBE_REPAIR_ROUNDS,
                    )
                    continue
                break
            _probe_invalid_hint = ""
            _probe = run_probe(
                exp_dir,
                timeout_sec=180,
                min_samples=config.experiment.probe_min_samples,
                layers=_probe_layers,
                expected_monitors=_expected_monitors,
            )
            write_probe_report(stage_dir, _probe)
        if getattr(_probe, "layer", "hard_fail") == "hard_fail":
            # P-290 / D-290-2: leave a machine-readable failure record naming
            # the target file, the expected contract and the declared signature
            # before the stage returns.
            _final_target = _probe_report_target(_probe, _probe_sources)
            _probe_report = write_probe_diagnostics(
                stage_dir, _probe, target=_final_target,
            )
            _probe_anchors = ["stage-10/integration_probe.json"]
            if _probe_report is not None:
                if "probe_report.json" not in artifacts:
                    artifacts.append("probe_report.json")
                _probe_anchors.insert(0, "stage-10/probe_report.json")
            # D-290-1: the file is written by the wrapper's ``finally`` even on
            # this FAILED return; list it so the evidence refs stay truthful.
            if "protocol_profile.json" not in artifacts:
                artifacts.append("protocol_profile.json")
            _record_gate(
                stage_dir, "probe", "fail",
                exit_class="probe_contract",
                reason=f"{_probe.failed_step}: {_probe.error}",
                anchors=_probe_anchors,
                extra={
                    "failed_step": _probe.failed_step,
                    "target": _final_target,
                    "repair_rounds": _probe_rounds,
                },
            )
            logger.error(
                "Stage 10: integration probe failed: %s: %s",
                _probe.failed_step, _probe.error,
            )
            return StageResult(
                stage=Stage.CODE_GENERATION,
                status=StageStatus.FAILED,
                artifacts=tuple(artifacts),
                evidence_refs=tuple(f"stage-10/{a}" for a in artifacts),
                error=(
                    f"integration probe failed: "
                    f"{_probe.failed_step}: {_probe.error}"
                ),
                exit_class="probe_contract",
            )
    _probe_layer = getattr(_probe, "layer", "hard_fail")
    if _probe_layer in ("soft_warn", "unknown"):
        _record_gate(
            stage_dir, "probe", "warn",
            exit_class="probe_contract",
            reason=f"{_probe_layer}/{_probe.code}: {_probe.error}",
        )
        logger.warning(
            "Stage 10: probe %s (%s): %s",
            _probe_layer, _probe.code, _probe.error,
        )
    else:
        _record_gate(stage_dir, "probe", "pass")

    # P-342 (U-4): the alignment report is written before probe repairs; refresh
    # its deterministic A1 checks so the shipped report matches experiment/.
    # The judge verdict is preserved (no extra LLM call), and the gate stays
    # soft — this is a reporting fix, not a new gate.
    try:
        from researchclaw.pipeline.stage10_alignment import hard_checks

        _alignment_path = stage_dir / "alignment_report.json"
        _old_alignment = (
            _safe_json_loads(_alignment_path.read_text(encoding="utf-8"))
            if _alignment_path.is_file() else None
        )
        if isinstance(_old_alignment, dict):
            _fresh_failures = hard_checks(
                config.research.topic, files, _alignment_bp, exp_plan,
            )
            _new_alignment = {
                **_old_alignment,
                "hard_failures": list(_fresh_failures),
                "verdict": "misaligned" if _fresh_failures else str(
                    (_old_alignment.get("judge") or {}).get(
                        "verdict", "unknown",
                    )
                ),
            }
            _alignment_path.write_text(
                json.dumps(_new_alignment, indent=2), encoding="utf-8",
            )
            _record_gate(
                stage_dir, "alignment",
                "warn" if _fresh_failures else "pass",
                exit_class="alignment_quality" if _fresh_failures else "",
                reason="; ".join(
                    f"{item.get('code')}: {item.get('detail')}"
                    for item in _fresh_failures[:4]
                ),
            )
            _record_repair_trace(
                stage_dir, phase="alignment_recheck", file="",
                reason="misaligned" if _fresh_failures else "aligned",
            )
    except Exception:  # noqa: BLE001 - reporting must not block the stage
        logger.debug("alignment recheck failed", exc_info=True)
        _record_repair_trace(
            stage_dir, phase="alignment_recheck_failed", file="",
        )

    # P-178: refuse to ship a non-runnable entrypoint (config-only main.py etc.)
    _mem_main = files.get("main.py", "") if isinstance(files, dict) else ""
    _disk_main = ""
    _main_path = exp_dir / "main.py"
    if _main_path.is_file():
        try:
            _disk_main = _main_path.read_text(encoding="utf-8")
        except OSError:
            _disk_main = ""
    # P-321: judge the best available copy, preferring experiment/main.py on a
    # tie because that is the file Stage 12 executes.  p318 failed here while
    # the disk copy was more complete than the stale in-memory mapping.
    _main_code = _mem_main
    if _disk_main and (
        not _mem_main
        or len(_entrypoint_issues(_disk_main, metric=metric or None))
        <= len(_entrypoint_issues(_mem_main, metric=metric or None))
    ):
        _main_code = _disk_main
        if _disk_main != _mem_main:
            logger.info("Stage 10: entrypoint gate uses experiment/main.py from disk")
    _entry_issues = _entrypoint_issues(_main_code, metric=metric or None)
    _restored_entry = False
    if _entry_issues:
        # P-342: one last chance — restore the last contract-complete entrypoint
        # (saved before review/repairs could overwrite it).  Only once.
        from researchclaw.pipeline.entrypoint_checkpoint import (
            restore as _restore_entrypoint,
        )

        _restored_entry, _restore_reason = _restore_entrypoint(
            stage_dir, files, metric=metric,
            blueprint=load_blueprint(stage_dir),
        )
        if _restored_entry:
            try:
                _main_code = (exp_dir / "main.py").read_text(encoding="utf-8")
            except OSError:
                pass
            _entry_issues = _entrypoint_issues(_main_code, metric=metric or None)
            _record_repair_trace(
                stage_dir, phase="entrypoint_restored", file="main.py",
                reason=_restore_reason,
            )
            if not _entry_issues:
                logger.warning(
                    "Stage 10: restored entrypoint from last-good checkpoint"
                )
        else:
            _record_repair_trace(
                stage_dir, phase="entrypoint_restore_skipped", file="main.py",
                reason=_restore_reason,
            )
    if _entry_issues:
        _record_gate(
            stage_dir, "entrypoint", "fail",
            exit_class="hard_contract",
            reason="; ".join(_entry_issues[:3]),
        )
        logger.error(
            "Stage 10: generated entrypoint is not runnable: %s", _entry_issues
        )
        return StageResult(
            stage=Stage.CODE_GENERATION,
            status=StageStatus.FAILED,
            artifacts=tuple(artifacts),
            evidence_refs=tuple(f"stage-10/{a}" for a in artifacts),
            error="generated entrypoint is not runnable: "
            + "; ".join(_entry_issues[:5]),
            exit_class="hard_contract",
        )
    _record_gate(
        stage_dir, "entrypoint", "pass",
        extra={"restored": True} if _restored_entry else {},
    )

    # B-32 M2: a runnable entrypoint is not enough — the delivery must also
    # match what the blueprint promised.  Failures are recorded, never repaired.
    # P-202 (N-1): judge what is actually on disk under experiment/, since that
    # is what Stage 12 runs; the in-memory mapping is only a fallback.
    # P-256 (R-253c): refresh the grant against the final files, then verify.
    granted_write_files(stage_dir, exp_dir, files, attempt=_grant_attempt)

    # B-38 M1: one unified static preflight after the repair rounds.  It does
    # not replace the evidence gate below (which stays the final authority); it
    # surfaces every remaining static gap at once with stable codes and records
    # the issue set so interception can be counted across runs.
    try:
        _preflight_issues = validate_stage10_candidate(
            files, load_blueprint(stage_dir), metric, exp_dir=exp_dir,
        )
    except Exception:  # noqa: BLE001 - a preflight crash must not kill the stage
        logger.warning("Stage 10: preflight recheck failed", exc_info=True)
        _preflight_issues = []
    try:
        write_preflight_report(stage_dir, _preflight_issues, metric=metric)
    except OSError as exc:
        logger.warning("Stage 10: could not write preflight report: %s", exc)
    if _preflight_issues:
        _preflight_codes = sorted({issue.code for issue in _preflight_issues})
        logger.warning(
            "Stage 10: preflight recheck (%d issue(s), codes=%s): %s",
            len(_preflight_issues), ",".join(_preflight_codes),
            "; ".join(issue.as_text() for issue in _preflight_issues[:6]),
        )
        try:
            _record_repair_trace(
                stage_dir,
                phase="preflight",
                reason="recheck",
                accepted=sorted(files),
                rejected=sorted({
                    issue.file for issue in _preflight_issues if issue.file
                }),
                extra={
                    "codes": _preflight_codes,
                    "issue_count": len(_preflight_issues),
                },
            )
        except Exception:  # noqa: BLE001 - trace is best-effort
            logger.debug("could not record preflight trace", exc_info=True)

    _stage_metrics = None
    for _candidate in (exp_dir / "metrics.json", stage_dir / "metrics.json"):
        if not _candidate.is_file():
            continue
        try:
            _payload = json.loads(_candidate.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if isinstance(_payload, dict):
            _inner = _payload.get("metrics")
            _stage_metrics = _inner if isinstance(_inner, dict) else _payload
            break
    _evidence = evaluate_stage10_evidence(
        stage_dir=stage_dir,
        files=files,
        metric=metric,
        delivered_dir=exp_dir,
        metrics=_stage_metrics,
        metric_direction=str(
            getattr(config.experiment, "metric_direction", "") or ""
        ),
    )
    write_evidence_report(stage_dir, _evidence)
    if _evidence.failures:
        _record_gate(
            stage_dir, "evidence", "fail",
            exit_class="hard_contract",
            reason="; ".join(f.code for f in _evidence.failures),
        )
        logger.error(
            "Stage 10: evidence gate failed: %s",
            "; ".join(f"{f.code}: {f.detail}" for f in _evidence.failures),
        )
        return StageResult(
            stage=Stage.CODE_GENERATION,
            status=StageStatus.FAILED,
            artifacts=tuple(artifacts) + ("codegen_evidence.json",),
            evidence_refs=tuple(f"stage-10/{a}" for a in artifacts),
            error="codegen evidence gate failed: "
            + "; ".join(f.code for f in _evidence.failures),
            exit_class="hard_contract",
        )
    _record_gate(stage_dir, "evidence", "pass")
    for _warning in _evidence.warnings:
        logger.warning("Stage 10 evidence warning: %s", _warning)

    # B-42 U-3: identifiability declarations (``blueprint.identifiability``, the
    # D-5=A landing point) vs the delivered code.  An absent block is a warn —
    # never a failure — because the generation side does not reliably emit it
    # yet and gating on absence would strand every run (P-348).  Only a block
    # that is present *and* violated fails the stage, as ``unidentifiable``
    # (DATA): the delivery ships, the design stays unjudgeable.
    try:
        _probe_truth = _probe_dataset_truth(_probe)
    except Exception:  # noqa: BLE001 - truth extraction is best-effort
        _probe_truth = {}
    try:
        # P-381 (E-5): pass the dataset truth the probe actually observed so the
        # E-3 checks ("calibration contains a declared changepoint" / split
        # overlap against the real test_mask range) run at Stage 10 time.
        _ident_changepoints = list(_probe_truth.get("changepoints") or ())
        _ident_eval_range = _probe_truth.get("test_mask")
        _ident = _evaluate_identifiability(
            load_blueprint(stage_dir), dict(files), _plan_conditions(exp_plan),
            changepoints=_ident_changepoints,
            evaluation_range=(
                tuple(_ident_eval_range) if _ident_eval_range else None
            ),
        )
    except Exception:  # noqa: BLE001 - an audit gate must not kill the stage
        logger.warning("Stage 10: identifiability gate crashed", exc_info=True)
        _ident = {
            "status": "undeclared", "issues": [], "codes": [],
            "detail": "identifiability gate crashed",
        }
    try:
        _write_identifiability_report(stage_dir, _ident)
    except OSError as exc:
        logger.warning("Stage 10: could not write identifiability report: %s", exc)
    if _ident["status"] == "fail":
        _record_gate(
            stage_dir, "identifiability", "fail",
            exit_class="unidentifiable",
            reason="; ".join(_ident["codes"]),
        )
        logger.error(
            "Stage 10: identifiability gate failed (%s): %s",
            ",".join(_ident["codes"]), _ident["detail"],
        )
        return StageResult(
            stage=Stage.CODE_GENERATION,
            status=StageStatus.FAILED,
            artifacts=tuple(artifacts) + ("identifiability_report.json",),
            evidence_refs=tuple(f"stage-10/{a}" for a in artifacts),
            error="identifiability gate failed: " + "; ".join(_ident["codes"]),
            exit_class="unidentifiable",
        )
    if _ident["status"] == "undeclared":
        _record_gate(
            stage_dir, "identifiability", "warn",
            exit_class="unidentifiable", reason="identifiability_undeclared",
        )
    else:
        _record_gate(stage_dir, "identifiability", "pass")

    # P-382 (E-4): evaluation-quality report and degradation diagnostics
    # (observe/warn only).  Always written; diagnostics never add a gate order
    # or change an exit class (D-2 observation phase, DESIGN §3.4 / §10).
    try:
        _eval_quality_report = _load_stage_evaluation_report(
            stage_dir, exp_dir, dict(files), load_blueprint(stage_dir),
            probe_truth=_probe_truth,
        )
        _write_evaluation_report(stage_dir, _eval_quality_report)
        artifacts.append("evaluation_report.json")
        if _eval_quality_report.get("diagnostic_codes"):
            logger.warning(
                "Stage 10: evaluation quality diagnostics (warn only): %s",
                ", ".join(_eval_quality_report["diagnostic_codes"]),
            )
    except Exception:  # noqa: BLE001 - diagnostics must not kill the stage
        logger.warning("Stage 10: evaluation report failed", exc_info=True)

    # P-256 (R-253c): post-write content check; failures are recorded as
    # ``grant_denied`` (write_grant.json + grant_denied.jsonl) and do not
    # silently pass.
    _grant_report = verify_grant(stage_dir, exp_dir)
    if _grant_report["ok"]:
        _record_gate(stage_dir, "grant", "pass")
    else:
        _record_gate(
            stage_dir, "grant", "warn",
            exit_class="hard_contract",
            reason=(
                f"missing={len(_grant_report['missing'])} "
                f"mismatches={len(_grant_report['mismatches'])}"
            ),
            anchors=["stage-10/grant_denied.jsonl"],
        )
        logger.warning(
            "Stage 10: write grant drift (missing=%s, mismatches=%s)",
            _grant_report["missing"],
            [item["path"] for item in _grant_report["mismatches"]],
        )

    # P-286 / D-286-3: per-model edit-protocol / whole-file success profile.
    # P-290 / D-290-1: the wrapper's ``finally`` writes the file for DONE and
    # FAILED alike; only the artifact name is recorded here.
    artifacts.append("protocol_profile.json")

    # P-347 U-3: success fingerprint (metadata only) so a later run of the
    # same project+topic can reuse the contract shape.  Best-effort.
    try:
        from researchclaw.memory.lesson_index import memory_store_dir
        from researchclaw.pipeline.stage_fingerprint import (
            build_fingerprint,
            upsert_success_index,
            write_fingerprint,
        )

        _fingerprint = build_fingerprint(stage_dir, run_dir, metric=metric)
        if write_fingerprint(stage_dir, _fingerprint) is not None:
            # P-347 audit P1: write must anchor at the same root the reader
            # (_prior_success_block) uses, else cross-run recall silently misses.
            upsert_success_index(
                run_dir, _fingerprint, store_dir=memory_store_dir(run_dir)
            )
            artifacts.append("stage_fingerprint.json")
    except Exception:  # noqa: BLE001 - fingerprint must not break the stage
        logger.warning("stage10 fingerprint write failed", exc_info=True)

    return StageResult(
        stage=Stage.CODE_GENERATION,
        status=StageStatus.DONE,
        artifacts=tuple(artifacts) + ("codegen_evidence.json",),
        evidence_refs=tuple(f"stage-10/{a}" for a in artifacts),
    )


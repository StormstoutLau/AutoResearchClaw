"""Review-driven backflow (P-273).

Turns the structured Stage 18 review panel into a point-by-point revision
plan, classifies each issue into the stage that can actually fix it, and
decides whether a controlled rollback is warranted.

The module is intentionally side-effect free except for the two small
persistence helpers at the bottom, so the classification and convergence
rules can be unit-tested without an LLM or a pipeline run.
"""

from __future__ import annotations

import json
import re
import shutil
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from researchclaw.pipeline.stages import Stage

# Severities that block convergence.  ``critical`` and ``major`` both require
# action; ``minor`` / ``info`` are recorded but never trigger a rollback.
BLOCKING_SEVERITIES: frozenset[str] = frozenset({"critical", "major"})

# D-273-1: five issue categories.
ISSUE_CATEGORIES: tuple[str, ...] = (
    "literature",
    "hypothesis",
    "experiment",
    "analysis",
    "paper",
)

# D-273-3: controlled rollback targets.  Literature issues are classified but
# deliberately not rolled back automatically (re-collection is gated); Stage 19
# addresses them while revising the paper.
CATEGORY_TARGETS: dict[str, Stage] = {
    "literature": Stage.LITERATURE_COLLECT,
    "hypothesis": Stage.HYPOTHESIS_GEN,
    "experiment": Stage.EXPERIMENT_RUN,
    "analysis": Stage.RESULT_ANALYSIS,
    "paper": Stage.PAPER_OUTLINE,
}
ROLLBACK_CATEGORIES: tuple[str, ...] = (
    "hypothesis",
    "experiment",
    "analysis",
    "paper",
)

# Keyword scoring order also breaks ties: earlier categories win.
_CATEGORY_PATTERNS: dict[str, re.Pattern[str]] = {
    "experiment": re.compile(
        r"experiment|baseline|ablation|dataset|data leakage|train(?:ing)?"
        r"|test split|implementation|hyperparameter|runtime|reproduc"
        r"|实验|基线|数据|训练|实现|超参|复现",
        re.IGNORECASE,
    ),
    "analysis": re.compile(
        r"statistic|significan|p[- ]?value|confidence interval|effect size"
        r"|metric|result|error bar|variance|统计|显著性|置信|效应量|结果|误差|方差",
        re.IGNORECASE,
    ),
    "hypothesis": re.compile(
        r"hypothesis|falsif|research question|novelty|contribution|claim"
        r"|motivation|假设|新颖|研究问题|主张|贡献|动机",
        re.IGNORECASE,
    ),
    "literature": re.compile(
        r"literature|related work|citation|reference|prior work|survey"
        r"|benchmark comparison|文献|综述|引用|参考文献",
        re.IGNORECASE,
    ),
    "paper": re.compile(
        r"clarity|writing|language|grammar|format|figure|table|abstract"
        r"|introduction|conclusion|structure|typo|readab"
        r"|表述|写作|语言|格式|结构|摘要|结论|图表",
        re.IGNORECASE,
    ),
}


def _utcnow_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def classify_issue(issue: dict[str, Any]) -> str:
    """Classify a review issue into one of :data:`ISSUE_CATEGORIES`.

    Each category scores how many of its keywords occur in the issue text
    (section + problem + required action).  Highest score wins; ties resolve
    in category order, and an issue with no signal defaults to ``paper``.
    """
    text = " ".join(
        str(issue.get(key) or "")
        for key in ("section", "problem", "required_action", "title")
    )
    best_category = "paper"
    best_score = 0
    for category in ISSUE_CATEGORIES:
        matches = {
            match.group(0).lower()
            for match in _CATEGORY_PATTERNS[category].finditer(text)
        }
        if len(matches) > best_score:
            best_category = category
            best_score = len(matches)
    return best_category


def _iter_issues(panel: dict[str, Any] | None) -> Iterable[tuple[dict[str, Any], dict[str, Any]]]:
    if not isinstance(panel, dict):
        return
    reports = panel.get("reports")
    if not isinstance(reports, list):
        return
    for report in reports:
        if not isinstance(report, dict):
            continue
        issues = report.get("issues")
        if not isinstance(issues, list):
            continue
        for issue in issues:
            if isinstance(issue, dict):
                yield report, issue


def _severity(issue: dict[str, Any]) -> str:
    return str(issue.get("severity") or "major").strip().lower()


def is_blocking(issue: dict[str, Any]) -> bool:
    return _severity(issue) in BLOCKING_SEVERITIES


def issue_key(issue: dict[str, Any], report: dict[str, Any] | None = None) -> str:
    """Stable identity for convergence: id + normalized problem text."""
    reviewer = str((report or {}).get("reviewer_id") or "")
    identifier = str(issue.get("id") or "?")
    problem = re.sub(r"\s+", " ", str(issue.get("problem") or "")).strip().lower()
    return f"{reviewer}:{identifier}:{problem}"


def _blocking_keys(panel: dict[str, Any] | None) -> set[str]:
    return {
        issue_key(issue, report)
        for report, issue in _iter_issues(panel)
        if is_blocking(issue)
    }


def assess_convergence(
    previous_panel: dict[str, Any] | None,
    current_panel: dict[str, Any] | None,
) -> dict[str, Any]:
    """D-273-5: no new major issue *and* fewer majors than last round."""
    previous = _blocking_keys(previous_panel)
    current = _blocking_keys(current_panel)
    new = current - previous
    if not current:
        converged = True
    elif previous_panel is None:
        converged = False
    else:
        converged = not new and len(current) < len(previous)
    return {
        "converged": converged,
        "previous_major": len(previous),
        "current_major": len(current),
        "new_major": len(new),
    }


def build_revision_plan(
    panel: dict[str, Any] | None,
    *,
    round_no: int,
    max_rounds: int = 2,
    enabled: bool = True,
    convergence: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build the point-by-point plan and the rollback decision (D-273-2..5)."""
    entries: list[dict[str, Any]] = []
    counts: Counter[str] = Counter()
    major_entries: list[dict[str, Any]] = []

    for report, issue in _iter_issues(panel):
        category = classify_issue(issue)
        target = CATEGORY_TARGETS[category]
        entry = {
            "id": str(issue.get("id") or "?"),
            "reviewer": str(report.get("reviewer_id") or ""),
            "severity": _severity(issue),
            "category": category,
            "target_stage": int(target),
            "target_stage_name": target.name,
            "rollback_allowed": category in ROLLBACK_CATEGORIES,
            "section": str(issue.get("section") or ""),
            "problem": str(issue.get("problem") or ""),
            "required_action": str(issue.get("required_action") or ""),
        }
        entries.append(entry)
        counts[category] += 1
        if entry["severity"] in BLOCKING_SEVERITIES:
            major_entries.append(entry)

    convergence = convergence or {
        "converged": not major_entries,
        "previous_major": 0,
        "current_major": len(major_entries),
        "new_major": len(major_entries),
    }

    rollback_entries = [
        entry for entry in major_entries if entry["rollback_allowed"]
    ]
    target_entry = (
        min(rollback_entries, key=lambda item: item["target_stage"])
        if rollback_entries
        else None
    )

    allowed = enabled and not convergence["converged"] and bool(major_entries)
    if allowed and target_entry is None:
        allowed = False
    if allowed and round_no > max_rounds:
        allowed = False

    if convergence["converged"]:
        reason = "converged"
    elif not major_entries:
        reason = "no_major_issues"
    elif not enabled:
        reason = "disabled"
    elif target_entry is None:
        reason = "no_rollback_target"
    elif round_no > max_rounds:
        reason = "max_rounds_exhausted"
    else:
        reason = "major_issues"

    return {
        "schema_version": 1,
        "round": int(round_no),
        "max_rounds": int(max_rounds),
        "generated": _utcnow_iso(),
        "panel_decision": str((panel or {}).get("decision") or "unknown"),
        "issue_count": len(entries),
        "major_count": len(major_entries),
        "counts_by_category": dict(counts),
        "convergence": convergence,
        "issues": entries,
        "rollback": {
            "allowed": allowed,
            "target_stage": (
                int(target_entry["target_stage"]) if target_entry else None
            ),
            "target_name": (
                target_entry["target_stage_name"] if target_entry else None
            ),
            "reason": reason,
        },
    }


def render_revision_plan(plan: dict[str, Any] | None) -> str:
    """Render the plan as markdown for the Stage 19 revision prompt."""
    if not isinstance(plan, dict):
        return ""
    lines = [
        f"## Review Revision Plan (round {plan.get('round', 1)}"
        f"/{plan.get('max_rounds', 2)})",
        f"Panel decision: {plan.get('panel_decision', 'unknown')}; "
        f"major issues: {plan.get('major_count', 0)}.",
        "",
    ]
    for entry in plan.get("issues") or []:
        if not isinstance(entry, dict):
            continue
        lines.append(
            f"- [{entry.get('severity')}][{entry.get('category')} → "
            f"{entry.get('target_stage_name')}] {entry.get('id')}: "
            f"{entry.get('problem')} Required action: "
            f"{entry.get('required_action')}"
        )
    rollback = plan.get("rollback") or {}
    if rollback.get("target_name"):
        lines.append(
            f"\nRollback decision: {rollback['target_name']} "
            f"({rollback.get('reason')})."
        )
    else:
        lines.append(f"\nRollback decision: none ({rollback.get('reason')}).")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Persistence helpers
# ---------------------------------------------------------------------------

def load_review_panel(
    run_dir: Path, *, version: int | None = None
) -> dict[str, Any] | None:
    stage_dir = (
        Path(run_dir) / f"stage-18_v{version}"
        if version is not None
        else Path(run_dir) / "stage-18"
    )
    path = stage_dir / "review_panel.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def read_revision_plan(run_dir: Path) -> dict[str, Any] | None:
    path = Path(run_dir) / "revision_plan.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def write_revision_plan(run_dir: Path, plan: dict[str, Any]) -> None:
    (Path(run_dir) / "revision_plan.json").write_text(
        json.dumps(plan, indent=2, ensure_ascii=False), encoding="utf-8"
    )


def read_revision_history(run_dir: Path) -> list[dict[str, Any]]:
    path = Path(run_dir) / "revision_history.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    return data if isinstance(data, list) else []


def write_revision_history(run_dir: Path, history: list[dict[str, Any]]) -> None:
    (Path(run_dir) / "revision_history.json").write_text(
        json.dumps(history, indent=2, ensure_ascii=False), encoding="utf-8"
    )


def version_review_round(run_dir: Path, round_no: int) -> None:
    """D-273-4: keep ``stage-18_vN`` / ``stage-19_vN`` before re-running."""
    for name in ("stage-18", "stage-19"):
        source = Path(run_dir) / name
        if not source.exists():
            continue
        target = Path(run_dir) / f"{name}_v{int(round_no)}"
        if target.exists():
            shutil.rmtree(target)
        source.rename(target)

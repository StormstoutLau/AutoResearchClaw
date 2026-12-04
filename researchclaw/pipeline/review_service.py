"""Reusable peer-review core shared by Stage 18 and the MCP server."""

from __future__ import annotations

import json
import logging
import os
import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from researchclaw.config import RCConfig
from researchclaw.pipeline._helpers import (
    _chat_with_prompt,
    _get_evolution_overlay,
    _read_prior_artifact,
    _safe_json_loads,
)
from researchclaw.prompts import PromptManager

logger = logging.getLogger(__name__)


class ReviewConfigError(RuntimeError):
    """Raised when no usable LLM configuration is available for review."""


@dataclass(frozen=True)
class ReviewResult:
    """Outcome of a single peer-review generation."""

    review_markdown: str
    model: str
    independent: bool
    tokens: int


def has_llm_config(config: RCConfig | None) -> bool:
    """Return True when *config* carries enough information to call an LLM."""
    if config is None:
        return False
    llm = getattr(config, "llm", None)
    if llm is None:
        return False
    if getattr(llm, "provider", "") == "acp":
        return True

    base_url = str(getattr(llm, "base_url", "") or "")
    if not base_url:
        try:
            from researchclaw.llm import PROVIDER_PRESETS

            preset = PROVIDER_PRESETS.get(getattr(llm, "provider", ""), {})
            base_url = str(preset.get("base_url") or "")
        except Exception:  # noqa: BLE001 - preset table is optional
            base_url = ""

    api_key = str(getattr(llm, "api_key", "") or "")
    if not api_key:
        api_key = os.environ.get(str(getattr(llm, "api_key_env", "") or ""), "")
    return bool(base_url and api_key)


def collect_experiment_evidence(run_dir: Path) -> str:
    """Collect actual experiment parameters and results for peer review."""
    evidence_parts: list[str] = []

    # 1. Read experiment code to find actual trial count, methods used
    exp_dir = _read_prior_artifact(run_dir, "experiment/")
    if exp_dir and Path(exp_dir).is_dir():
        main_py = Path(exp_dir) / "main.py"
        if main_py.exists():
            code = main_py.read_text(encoding="utf-8")
            evidence_parts.append(
                f"### Actual Experiment Code (main.py)\n```python\n{code[:3000]}\n```"
            )

    # 2. Read sandbox run results (actual metrics, runtime, stderr)
    runs_text = _read_prior_artifact(run_dir, "runs/")
    if runs_text and Path(runs_text).is_dir():
        for run_file in sorted(Path(runs_text).glob("*.json"))[:5]:
            payload = _safe_json_loads(run_file.read_text(encoding="utf-8"), {})
            if isinstance(payload, dict):
                summary = {
                    "metrics": payload.get("metrics"),
                    "elapsed_sec": payload.get("elapsed_sec"),
                    "timed_out": payload.get("timed_out"),
                }
                stderr = payload.get("stderr", "")
                if stderr:
                    summary["stderr_excerpt"] = stderr[:500]
                evidence_parts.append(
                    f"### Run Result: {run_file.name}\n```json\n"
                    f"{json.dumps(summary, indent=2)}\n```"
                )

    # 3. Read refinement log for actual iteration count
    refine_log_text = _read_prior_artifact(run_dir, "refinement_log.json")
    if refine_log_text:
        try:
            rlog = json.loads(refine_log_text)
            summary = {
                "iterations_executed": len(rlog.get("iterations", [])),
                "converged": rlog.get("converged"),
                "stop_reason": rlog.get("stop_reason"),
                "best_metric": rlog.get("best_metric"),
            }
            evidence_parts.append(
                f"### Refinement Summary\n```json\n{json.dumps(summary, indent=2)}\n```"
            )
        except (json.JSONDecodeError, TypeError):
            pass

    # 4. Count actual number of experiment runs
    actual_run_count = 0
    for stage_subdir in sorted(run_dir.glob("stage-*/runs")):
        for rf in stage_subdir.glob("*.json"):
            if rf.name != "results.json":
                actual_run_count += 1
    if actual_run_count > 0:
        evidence_parts.append(
            f"### Actual Trial Count\n"
            f"**The experiment was executed {actual_run_count} time(s).** "
            "If the paper claims a different number of trials, this is a CRITICAL discrepancy."
        )

    if not evidence_parts:
        return ""

    return (
        "\n\n## Actual Experiment Evidence\n"
        "Use the evidence below to verify the paper's methodology claims.\n\n"
        + "\n\n".join(evidence_parts)
    )


def review_paper_text(
    paper_text: str,
    *,
    config: RCConfig | None,
    llm: Any | None,
    prompts: PromptManager | None = None,
    run_dir: Path | None = None,
    topic: str = "",
    experiment_evidence: str | None = None,
    quality_warnings: Sequence[str] = (),
    author_model: str = "",
    judge_model: str = "",
) -> ReviewResult:
    """Run the Stage 18 peer-review prompt over arbitrary paper text.

    Raises:
        ReviewConfigError: when *llm* or *config* is missing.
    """
    if llm is None or config is None:
        raise ReviewConfigError(
            "LLM configuration is required for paper review "
            "(set llm.base_url and the API key environment variable)"
        )

    if experiment_evidence is None:
        experiment_evidence = (
            collect_experiment_evidence(run_dir) if run_dir is not None else ""
        )

    suffix = ""
    if quality_warnings:
        suffix = (
            "\n\nAUTOMATED QUALITY ISSUES (flag these in your review):\n"
            + "\n".join(f"- {warning}" for warning in quality_warnings)
            + "\n"
        )

    prompt_manager = prompts or PromptManager()
    overlay = _get_evolution_overlay(run_dir, "peer_review") if run_dir else ""
    rendered = prompt_manager.for_stage(
        "peer_review",
        evolution_overlay=overlay,
        topic=topic or config.research.topic,
        draft=paper_text,
        experiment_evidence=experiment_evidence,
    )

    response = _chat_with_prompt(
        llm,
        rendered.system,
        rendered.user + suffix,
        json_mode=rendered.json_mode,
        max_tokens=rendered.max_tokens,
    )

    resolved_judge = (
        judge_model
        or getattr(getattr(llm, "config", None), "primary_model", "")
        or ""
    )
    independent = bool(author_model and resolved_judge and author_model != resolved_judge)

    return ReviewResult(
        review_markdown=str(getattr(response, "content", "") or ""),
        model=str(getattr(response, "model", "") or resolved_judge),
        independent=independent,
        tokens=int(getattr(response, "total_tokens", 0) or 0),
    )


# ---------------------------------------------------------------------------
# P-272: tri-role review panel with a structured rubric
# ---------------------------------------------------------------------------

SCORE_KEYS = ("soundness", "novelty", "reproducibility", "statistics", "clarity")
SEVERITIES = ("critical", "major", "minor", "info")
_RECOMMENDATIONS = ("reject", "major_revision", "minor_revision", "accept")
_REC_RANK = {name: rank for rank, name in enumerate(_RECOMMENDATIONS)}

_ROLE_SPECS = (
    ("A", "methodology", "experimental design, baselines, ablations, causal inference, internal validity"),
    ("B", "domain", "domain contribution, novelty, literature positioning, external validity"),
    ("C", "statistics", "statistical testing, uncertainty, reproducibility, data and code availability"),
)

_PANEL_SYSTEM = """You are Reviewer {reviewer_id}, a {role} expert reviewing a
scientific paper. Review independently: do not assume other reviewers exist.
Return ONLY a valid JSON object with this schema:
{{
  "scores": {{
    "soundness": 0-10, "novelty": 0-10, "reproducibility": 0-10,
    "statistics": 0-10, "clarity": 0-10
  }},
  "overall": 0-10,
  "recommendation": "reject" | "major_revision" | "minor_revision" | "accept",
  "strengths": ["..."],
  "weaknesses": ["..."],
  "issues": [
    {{
      "id": "{reviewer_id}-1",
      "severity": "critical" | "major" | "minor" | "info",
      "section": "...",
      "problem": "...",
      "required_action": "..."
    }}
  ]
}}
Be specific and evidence-based; every major issue needs a required_action."""

_PANEL_USER = """## Paper Draft

{draft}

## Actual Experiment Evidence

{evidence}

## Automated Quality Issues

{warnings}

Produce your independent review as JSON now."""


@dataclass(frozen=True)
class ReviewIssue:
    """One actionable issue from a reviewer."""

    id: str
    severity: str
    section: str
    problem: str
    required_action: str

    def to_dict(self) -> dict[str, str]:
        return {
            "id": self.id,
            "severity": self.severity,
            "section": self.section,
            "problem": self.problem,
            "required_action": self.required_action,
        }


@dataclass(frozen=True)
class ReviewerReport:
    """Structured output of one reviewer (D-272-2)."""

    reviewer_id: str
    role: str
    model: str
    independent: bool
    scores: dict[str, float] = field(default_factory=dict)
    overall: float = 0.0
    recommendation: str = ""
    strengths: tuple[str, ...] = ()
    weaknesses: tuple[str, ...] = ()
    issues: tuple[ReviewIssue, ...] = ()
    parse_error: str = ""
    raw: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "reviewer_id": self.reviewer_id,
            "role": self.role,
            "model": self.model,
            "independent": self.independent,
            "scores": dict(self.scores),
            "overall": self.overall,
            "recommendation": self.recommendation,
            "strengths": list(self.strengths),
            "weaknesses": list(self.weaknesses),
            "issues": [issue.to_dict() for issue in self.issues],
            "parse_error": self.parse_error,
            "raw": self.raw[:8000],
        }


@dataclass(frozen=True)
class ReviewPanelResult:
    """Aggregate of the three independent reviews (D-272-5)."""

    reports: tuple[ReviewerReport, ...]
    decision: str
    independent: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": 1,
            "decision": self.decision,
            "independent": self.independent,
            "reports": [report.to_dict() for report in self.reports],
        }


def _coerce_score(value: Any) -> float:
    try:
        return max(0.0, min(10.0, round(float(value), 2)))
    except (TypeError, ValueError):
        return 0.0


def _normalize_recommendation(value: Any) -> str:
    text = re.sub(r"[\s-]+", "_", str(value or "").strip().lower())
    aliases = {
        "major": "major_revision",
        "minor": "minor_revision",
        "revise": "minor_revision",
        "accept_paper": "accept",
    }
    text = aliases.get(text, text)
    return text if text in _REC_RANK else ""


def _normalize_severity(value: Any) -> str:
    text = str(value or "").strip().lower()
    return text if text in SEVERITIES else "major"


def _parse_issues(raw: Any) -> tuple[ReviewIssue, ...]:
    issues: list[ReviewIssue] = []
    if not isinstance(raw, list):
        return ()
    for index, item in enumerate(raw, start=1):
        if not isinstance(item, dict):
            continue
        issues.append(ReviewIssue(
            id=str(item.get("id") or f"issue-{index}"),
            severity=_normalize_severity(item.get("severity")),
            section=str(item.get("section") or ""),
            problem=str(item.get("problem") or ""),
            required_action=str(item.get("required_action") or ""),
        ))
    return tuple(issues)


def _extract_json(text: str) -> dict[str, Any] | None:
    cleaned = str(text or "").strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```[a-zA-Z]*\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    start, end = cleaned.find("{"), cleaned.rfind("}")
    if start < 0 or end <= start:
        return None
    payload = _safe_json_loads(cleaned[start:end + 1], None)
    return payload if isinstance(payload, dict) else None


def parse_reviewer_report(
    text: str,
    *,
    reviewer_id: str,
    role: str,
    model: str,
    author_model: str,
) -> ReviewerReport:
    """Parse one reviewer JSON payload; invalid output degrades, never raises."""
    payload = _extract_json(text)
    independent = bool(author_model and model and author_model != model)
    if payload is None:
        return ReviewerReport(
            reviewer_id=reviewer_id,
            role=role,
            model=model,
            independent=independent,
            parse_error="invalid review JSON",
            raw=str(text or ""),
        )
    scores_raw = payload.get("scores")
    scores = {
        key: _coerce_score(scores_raw.get(key))
        for key in SCORE_KEYS
    } if isinstance(scores_raw, dict) else {}
    overall = _coerce_score(payload.get("overall"))
    if not overall and scores:
        overall = round(sum(scores.values()) / len(scores), 2)
    return ReviewerReport(
        reviewer_id=reviewer_id,
        role=role,
        model=model,
        independent=independent,
        scores=scores,
        overall=overall,
        recommendation=_normalize_recommendation(payload.get("recommendation")),
        strengths=tuple(str(x) for x in (payload.get("strengths") or ()) if str(x)),
        weaknesses=tuple(str(x) for x in (payload.get("weaknesses") or ()) if str(x)),
        issues=_parse_issues(payload.get("issues")),
        raw=str(text or ""),
    )


def aggregate_recommendation(reports: Sequence[ReviewerReport]) -> str:
    """D-272-5: reject > major_revision > minor_revision > accept."""
    recs = [report.recommendation for report in reports if report.recommendation]
    if not recs:
        return "unknown"
    if "reject" in recs:
        return "reject"
    if "major_revision" in recs:
        return "major_revision"
    if "minor_revision" in recs:
        return "minor_revision"
    return "accept"


def _review_role(
    llm: Any,
    reviewer_id: str,
    role: str,
    description: str,
    *,
    draft: str,
    evidence: str,
    warnings: Sequence[str],
    author_model: str,
) -> ReviewerReport:
    model = str(getattr(getattr(llm, "config", None), "primary_model", "") or "")
    system = _PANEL_SYSTEM.format(reviewer_id=reviewer_id, role=description)
    user = _PANEL_USER.format(
        draft=draft,
        evidence=evidence or "(none provided)",
        warnings="\n".join(f"- {item}" for item in warnings) or "(none)",
    )
    try:
        response = _chat_with_prompt(
            llm, system, user, json_mode=True, max_tokens=2400,
        )
        text = str(getattr(response, "content", "") or "")
        model = str(getattr(response, "model", "") or model)
    except Exception as exc:  # noqa: BLE001 - one reviewer failure is isolated
        return ReviewerReport(
            reviewer_id=reviewer_id,
            role=role,
            model=model,
            independent=bool(author_model and model and author_model != model),
            parse_error=f"review call failed: {exc}",
        )
    return parse_reviewer_report(
        text,
        reviewer_id=reviewer_id,
        role=role,
        model=model,
        author_model=author_model,
    )


def run_review_panel(
    paper_text: str,
    *,
    config: RCConfig | None,
    llms: Sequence[Any],
    run_dir: Path | None = None,
    topic: str = "",
    experiment_evidence: str | None = None,
    quality_warnings: Sequence[str] = (),
    author_model: str = "",
) -> ReviewPanelResult:
    """Run the three reviewers independently and aggregate (P-272)."""
    _ = config, topic  # reserved for per-role model policy
    if experiment_evidence is None:
        experiment_evidence = (
            collect_experiment_evidence(run_dir) if run_dir is not None else ""
        )
    usable = [llm for llm in llms if llm is not None]
    reports: list[ReviewerReport] = []
    if not usable:
        for reviewer_id, role, _description in _ROLE_SPECS:
            reports.append(ReviewerReport(
                reviewer_id=reviewer_id,
                role=role,
                model="",
                independent=False,
                parse_error="no LLM available for review",
            ))
        return ReviewPanelResult(
            reports=tuple(reports), decision="unknown", independent=False,
        )
    for index, (reviewer_id, role, description) in enumerate(_ROLE_SPECS):
        llm = usable[index % len(usable)]
        reports.append(_review_role(
            llm,
            reviewer_id,
            role,
            description,
            draft=paper_text,
            evidence=experiment_evidence,
            warnings=quality_warnings,
            author_model=author_model,
        ))
    panel = tuple(reports)
    return ReviewPanelResult(
        reports=panel,
        decision=aggregate_recommendation(panel),
        independent=bool(panel) and all(report.independent for report in panel),
    )


def render_panel_markdown(panel: ReviewPanelResult) -> str:
    """Render ``reviews.md`` in a shape Stage 19 can consume unchanged."""
    lines = [
        "# Reviews",
        "",
        "## Panel Decision",
        f"- decision: {panel.decision}",
        f"- independent: {'yes' if panel.independent else 'no'}",
        f"- models: {', '.join(sorted({r.model for r in panel.reports if r.model})) or 'unknown'}",
        "",
    ]
    for report in panel.reports:
        lines.extend([
            f"## Reviewer {report.reviewer_id} — {report.role}",
            f"- model: {report.model or 'unknown'}",
            f"- independent: {'yes' if report.independent else 'no'}",
            f"- recommendation: {report.recommendation or 'unknown'}",
            f"- overall: {report.overall:.1f}/10",
        ])
        if report.parse_error:
            lines.append(f"- parse_error: {report.parse_error}")
        if report.scores:
            lines.append(
                "- scores: " + ", ".join(
                    f"{key}={report.scores.get(key, 0.0):.1f}"
                    for key in SCORE_KEYS
                )
            )
        if report.strengths:
            lines.append("### Strengths")
            lines.extend(f"- {item}" for item in report.strengths)
        if report.weaknesses:
            lines.append("### Weaknesses")
            lines.extend(f"- {item}" for item in report.weaknesses)
        if report.issues:
            lines.append("### Issues")
            for issue in report.issues:
                lines.append(
                    f"- [{issue.severity}] {issue.section}: {issue.problem} "
                    f"Required action: {issue.required_action}"
                )
        lines.append("")
    return "\n".join(lines)

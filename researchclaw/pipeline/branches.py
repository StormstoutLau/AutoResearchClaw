"""Hypothesis branch exploration (P-274).

Each hypothesis candidate runs through Stage 10-13 inside its own
``branches/<id>/`` sandbox, so code generation, resource planning, experiment
execution and iterative refinement stay isolated from one another.  A selector
then ranks the branches by primary metric, quality and cost, and only the
winner's artifacts are merged back into the run directory for Stage 14.

``branches.enabled`` defaults to false: the module is never called and the
pipeline keeps its existing behaviour.
"""

from __future__ import annotations

import json
import os
import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterator

from researchclaw.pipeline.stages import Stage
from researchclaw.utils.paths import safe_join

# D-274-2: Stage 10-13 are re-used inside every branch.
BRANCH_STAGES: tuple[Stage, ...] = (
    Stage.CODE_GENERATION,
    Stage.RESOURCE_PLANNING,
    Stage.EXPERIMENT_RUN,
    Stage.ITERATIVE_REFINE,
)
BRANCH_STAGE_NUMS: frozenset[int] = frozenset(int(s) for s in BRANCH_STAGES)

_H2_HEADING = re.compile(r"^##\s+(.+?)\s*$", re.MULTILINE)
_ANY_HEADING = re.compile(r"^#{2,3}\s+(.+?)\s*$", re.MULTILINE)
_NUMBERED = re.compile(r"^\s*\d+[.)]\s+(.+?)\s*$", re.MULTILINE)
_STAGE_DIR = re.compile(r"^stage-(\d{2})(?:_v(\d+))?$")
_SKIP_HEADINGS = {"generated", "hypotheses", "hypothesis"}


@dataclass
class BranchCandidate:
    """One hypothesis that will be explored in its own branch directory."""

    branch_id: str
    hypothesis: str


@dataclass
class BranchRecord:
    """Bookkeeping for one branch: inputs, outputs, metrics and score."""

    branch_id: str
    hypothesis: str
    directory: str
    status: str = "pending"
    stages_done: list[int] = field(default_factory=list)
    metrics: dict[str, float] = field(default_factory=dict)
    primary_metric: float | None = None
    quality_score: float = 0.0
    cost_usd: float = 0.0
    score: float = 0.0
    error: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "branch_id": self.branch_id,
            "hypothesis": self.hypothesis,
            "directory": self.directory,
            "status": self.status,
            "stages_done": list(self.stages_done),
            "metrics": dict(self.metrics),
            "primary_metric": self.primary_metric,
            "quality_score": round(self.quality_score, 6),
            "cost_usd": round(self.cost_usd, 6),
            "score": round(self.score, 6),
            "error": self.error,
        }


# ---------------------------------------------------------------------------
# Hypothesis parsing
# ---------------------------------------------------------------------------

def _split_by_headings(text: str, pattern: re.Pattern[str]) -> list[tuple[str, str]]:
    matches = list(pattern.finditer(text))
    sections: list[tuple[str, str]] = []
    for index, match in enumerate(matches):
        start = match.end()
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        body = text[start:end].strip()
        if not body:
            continue
        sections.append((match.group(1).strip(), body))
    return sections


def parse_hypotheses(text: str, *, max_branches: int = 2) -> list[BranchCandidate]:
    """D-274-1: turn ``hypotheses.md`` into at most *max_branches* candidates.

    Supports the ``## H1`` style used by the default hypothesis generator and
    falls back to ``###`` headings or a numbered list when needed.
    """
    limit = max(1, int(max_branches))
    raw = (text or "").strip()
    if not raw:
        return []

    sections = _split_by_headings(raw, _H2_HEADING)
    if not sections:
        sections = _split_by_headings(raw, _ANY_HEADING)

    if not sections:
        sections = [
            (match.group(1).strip(), "")
            for match in _NUMBERED.finditer(raw)
            if match.group(1).strip()
        ]

    candidates: list[BranchCandidate] = []
    for title, body in sections:
        if title.lower() in _SKIP_HEADINGS and not body:
            continue
        if title.lower() in _SKIP_HEADINGS and body and len(body) < 40:
            # ``## Generated`` is a timestamp, not a hypothesis.
            continue
        hypothesis = f"{title}\n{body}".strip() if body else title
        candidates.append(
            BranchCandidate(branch_id=f"b{len(candidates) + 1}", hypothesis=hypothesis)
        )
        if len(candidates) >= limit:
            break
    return candidates


def _read_hypotheses_text(run_dir: Path) -> str:
    for stage_dir in sorted(Path(run_dir).glob("stage-08*"), reverse=True):
        path = stage_dir / "hypotheses.md"
        if path.is_file():
            try:
                return path.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                continue
    return ""


# ---------------------------------------------------------------------------
# Branch sandbox preparation
# ---------------------------------------------------------------------------

def _link_or_copy(source: str, target: str) -> str:
    """Hard-link when possible so branches stay cheap; fall back to a copy."""
    try:
        os.link(source, target)
        return target
    except OSError:
        return shutil.copy2(source, target)


def _prior_stage_dirs(run_dir: Path) -> Iterator[Path]:
    for stage_dir in sorted(run_dir.glob("stage-*")):
        if not stage_dir.is_dir():
            continue
        match = _STAGE_DIR.match(stage_dir.name)
        if match is None:
            continue
        if int(match.group(1)) >= int(Stage.CODE_GENERATION):
            continue
        yield stage_dir


def prepare_branch_dir(run_dir: Path, candidate: BranchCandidate) -> Path:
    """Create ``branches/<id>/`` with the Stage 1-9 inputs and one hypothesis."""
    root = run_dir / "branches"
    root.mkdir(parents=True, exist_ok=True)
    branch_dir = root / candidate.branch_id
    if branch_dir.exists():
        shutil.rmtree(branch_dir)
    branch_dir.mkdir(parents=True)

    for stage_dir in _prior_stage_dirs(run_dir):
        shutil.copytree(
            stage_dir,
            safe_join(branch_dir, stage_dir.name),
            copy_function=_link_or_copy,
        )

    hypotheses_dir = branch_dir / "stage-08"
    hypotheses_dir.mkdir(parents=True, exist_ok=True)
    hypotheses_path = hypotheses_dir / "hypotheses.md"
    # Break the hard link before writing: the branch must never mutate the
    # main run's hypothesis file.
    hypotheses_path.unlink(missing_ok=True)
    hypotheses_path.write_text(
        f"# Hypotheses\n\n## {candidate.branch_id}\n{candidate.hypothesis}\n",
        encoding="utf-8",
    )
    return branch_dir


# ---------------------------------------------------------------------------
# Metrics and selection
# ---------------------------------------------------------------------------

def _as_float(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, dict):
        for key in ("mean", "value", "score", "best"):
            if key in value:
                return _as_float(value[key])
        numbers = [_as_float(item) for item in value.values()]
        clean = [item for item in numbers if item is not None]
        return sum(clean) / len(clean) if clean else None
    if isinstance(value, list):
        numbers = [_as_float(item) for item in value]
        clean = [item for item in numbers if item is not None]
        return sum(clean) / len(clean) if clean else None
    return None


def _extract_metrics(payload: dict[str, Any]) -> dict[str, float]:
    raw = payload.get("metrics")
    if not isinstance(raw, dict):
        raw = payload
    metrics: dict[str, float] = {}
    for key, value in raw.items():
        number = _as_float(value)
        if number is not None:
            metrics[str(key)] = number
    return metrics


def _results_paths(branch_dir: Path) -> Iterator[Path]:
    root = branch_dir / "results.json"
    if root.is_file():
        yield root
    versioned = sorted(
        branch_dir.glob("stage-12*/runs/results.json"),
        key=lambda path: (path.parent.parent.name == "stage-12", path.parent.parent.name),
        reverse=True,
    )
    for path in versioned:
        if path.is_file():
            yield path


def read_branch_metrics(
    branch_dir: Path, metric_key: str = "primary_metric"
) -> tuple[dict[str, float], float | None]:
    """Read the branch's own results.json and locate the primary metric."""
    metrics: dict[str, float] = {}
    for path in _results_paths(branch_dir):
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(payload, dict):
            continue
        metrics = _extract_metrics(payload)
        if metrics:
            break

    primary: float | None = None
    if metric_key in metrics:
        primary = metrics[metric_key]
    else:
        for key, value in metrics.items():
            if metric_key and metric_key in key:
                primary = value
                break
    return metrics, primary


def _metric_scores(
    records: list[BranchRecord], direction: str
) -> dict[str, float]:
    values = {
        record.branch_id: record.primary_metric
        for record in records
        if record.primary_metric is not None
    }
    if not values:
        return {record.branch_id: 0.0 for record in records}
    best = max(values.values()) if direction != "minimize" else min(values.values())
    worst = min(values.values()) if direction != "minimize" else max(values.values())
    span = abs(best - worst)
    scores: dict[str, float] = {}
    for record in records:
        value = values.get(record.branch_id)
        if value is None:
            scores[record.branch_id] = 0.0
        elif span == 0:
            scores[record.branch_id] = 1.0
        else:
            scores[record.branch_id] = abs(value - worst) / span
    return scores


def score_branches(
    records: list[BranchRecord],
    *,
    metric_direction: str = "maximize",
    metric_weight: float = 0.7,
    quality_weight: float = 0.2,
    cost_weight: float = 0.1,
) -> list[BranchRecord]:
    """D-274-3: rank by primary metric, quality score and cost."""
    metric_scores = _metric_scores(records, metric_direction)
    max_cost = max((record.cost_usd for record in records), default=0.0)
    for record in records:
        cost_norm = (record.cost_usd / max_cost) if max_cost > 0 else 0.0
        record.score = (
            metric_weight * metric_scores.get(record.branch_id, 0.0)
            + quality_weight * record.quality_score
            - cost_weight * cost_norm
        )
    return sorted(records, key=lambda record: record.score, reverse=True)


def select_winner(
    records: list[BranchRecord],
    *,
    manual_branch: str = "",
    metric_direction: str = "maximize",
    metric_weight: float = 0.7,
    quality_weight: float = 0.2,
    cost_weight: float = 0.1,
) -> BranchRecord | None:
    """Return the winning branch, honouring a manual override when valid."""
    if not records:
        return None
    if manual_branch:
        for record in records:
            if record.branch_id == manual_branch:
                return record
    ranked = score_branches(
        records,
        metric_direction=metric_direction,
        metric_weight=metric_weight,
        quality_weight=quality_weight,
        cost_weight=cost_weight,
    )
    return ranked[0] if ranked else None


# ---------------------------------------------------------------------------
# Orchestration
# ---------------------------------------------------------------------------

def _branch_cost(tracker: Any) -> float:
    try:
        total = getattr(tracker, "total_cost_usd", None)
        return float(total() if callable(total) else total or 0.0)
    except Exception:  # noqa: BLE001 - accounting must never break a branch
        return 0.0


def _run_single_branch(
    *,
    branch_dir: Path,
    candidate: BranchCandidate,
    run_id: str,
    config: Any,
    adapters: Any,
    execute: Callable[..., Any],
) -> BranchRecord:
    record = BranchRecord(
        branch_id=candidate.branch_id,
        hypothesis=candidate.hypothesis,
        directory=str(branch_dir),
    )
    for stage in BRANCH_STAGES:
        try:
            result = execute(
                stage,
                run_dir=branch_dir,
                run_id=f"{run_id}-{candidate.branch_id}",
                config=config,
                adapters=adapters,
                auto_approve_gates=True,
            )
        except Exception as exc:  # noqa: BLE001 - a branch failure is local
            record.status = "failed"
            record.error = f"{stage.name}: {exc}"
            break
        status = getattr(getattr(result, "status", None), "value", result.status)
        if status != "done":
            record.status = "failed"
            record.error = f"{stage.name}: {getattr(result, 'error', '') or status}"
            break
        record.stages_done.append(int(stage))
    else:
        record.status = "done"

    if record.status != "done" and record.stages_done:
        record.status = "partial"
    record.quality_score = len(record.stages_done) / len(BRANCH_STAGES)
    record.metrics, record.primary_metric = read_branch_metrics(
        branch_dir,
        getattr(getattr(config, "experiment", None), "metric_key", "") or "primary_metric",
    )
    return record


def _merge_winner(run_dir: Path, winner: BranchRecord) -> None:
    """D-274-5: copy only the winning branch's artifacts, never code diffs."""
    source = Path(winner.directory)
    if not source.is_dir():
        return
    for stage in BRANCH_STAGES:
        for stage_dir in sorted(source.glob(f"stage-{int(stage):02d}*")):
            if not stage_dir.is_dir():
                continue
            target = run_dir / stage_dir.name
            if target.exists():
                shutil.rmtree(target)
            shutil.copytree(stage_dir, target)
    root_results = source / "results.json"
    if root_results.is_file():
        shutil.copy2(root_results, run_dir / "results.json")


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8"
    )


def run_branches(
    *,
    run_dir: Path,
    run_id: str,
    config: Any,
    adapters: Any,
    execute: Callable[..., Any],
    cost_tracker: Any = None,
    logger: Any = None,
) -> dict[str, Any] | None:
    """Run every candidate branch, select a winner and merge it.

    Returns the selection payload, or ``None`` when branching is disabled,
    cannot be set up, or no branch reached Stage 12.  ``None`` lets the caller
    fall back to the ordinary single-path pipeline.
    """
    settings = getattr(config, "branches", None)
    if settings is None or not bool(getattr(settings, "enabled", False)):
        return None

    max_branches = max(1, int(getattr(settings, "max_branches", 2) or 2))
    candidates = parse_hypotheses(
        _read_hypotheses_text(run_dir), max_branches=max_branches
    )
    if not candidates:
        if logger is not None:
            logger.warning("P-274 branches enabled but no hypotheses found; skipping")
        return None

    budget = float(getattr(settings, "budget_usd", 0.0) or 0.0)
    start_cost = _branch_cost(cost_tracker)
    records: list[BranchRecord] = []

    for candidate in candidates:
        spent = _branch_cost(cost_tracker) - start_cost
        if budget > 0 and spent >= budget:
            records.append(
                BranchRecord(
                    branch_id=candidate.branch_id,
                    hypothesis=candidate.hypothesis,
                    directory=str(run_dir / "branches" / candidate.branch_id),
                    status="budget_skipped",
                    error="branch budget exhausted",
                )
            )
            continue
        branch_dir = prepare_branch_dir(run_dir, candidate)
        before = _branch_cost(cost_tracker)
        record = _run_single_branch(
            branch_dir=branch_dir,
            candidate=candidate,
            run_id=run_id,
            config=config,
            adapters=adapters,
            execute=execute,
        )
        record.cost_usd = max(0.0, _branch_cost(cost_tracker) - before)
        records.append(record)

    experiment = getattr(config, "experiment", None)
    winner = select_winner(
        records,
        manual_branch=str(getattr(settings, "manual_branch", "") or ""),
        metric_direction=str(
            getattr(experiment, "metric_direction", "maximize") or "maximize"
        ),
        metric_weight=float(getattr(settings, "metric_weight", 0.7) or 0.7),
        quality_weight=float(getattr(settings, "quality_weight", 0.2) or 0.2),
        cost_weight=float(getattr(settings, "cost_weight", 0.1) or 0.1),
    )

    viable = winner is not None and int(Stage.EXPERIMENT_RUN) in winner.stages_done
    selection = {
        "schema_version": 1,
        "winner": winner.branch_id if viable else None,
        "manual": bool(getattr(settings, "manual_branch", "") or ""),
        "metric_key": str(getattr(experiment, "metric_key", "") or "primary_metric"),
        "metric_direction": str(
            getattr(experiment, "metric_direction", "maximize") or "maximize"
        ),
        "budget_usd": budget,
        "branches": [record.to_dict() for record in records],
    }
    _write_json(run_dir / "branches" / "registry.json", selection)
    if not viable:
        if logger is not None:
            logger.warning(
                "P-274: no branch reached Stage 12; falling back to the main path"
            )
        return None

    _merge_winner(run_dir, winner)  # type: ignore[arg-type]
    selection["merged"] = True
    _write_json(run_dir / "branches" / "selection.json", selection)
    if logger is not None:
        logger.info(
            "P-274: branch %s selected (metric=%s score=%.4f)",
            winner.branch_id,  # type: ignore[union-attr]
            winner.primary_metric,  # type: ignore[union-attr]
            winner.score,  # type: ignore[union-attr]
        )
    return selection

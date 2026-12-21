"""Stages 11-13: Resource planning, experiment execution, and iterative refinement."""

from __future__ import annotations

import json
import logging
import math
import re
import time as _time
from pathlib import Path
from typing import Any

from researchclaw.adapters import AdapterBundle
from researchclaw.config import RCConfig
from researchclaw.experiment.validator import (
    CodeValidation,
    format_issues_for_llm,
    validate_code,
)
from researchclaw.llm.client import LLMClient
from researchclaw.pipeline._domain import _detect_domain
from researchclaw.pipeline._helpers import (
    StageResult,
    _chat_with_prompt,
    _detect_runtime_issues,
    _ensure_sandbox_deps,
    _extract_code_block,
    _extract_multi_file_blocks,
    _get_evolution_overlay,
    _load_hardware_profile,
    _parse_metrics_from_stdout,
    _read_prior_artifact,
    _safe_filename,
    _safe_json_loads,
    _utcnow_iso,
    _write_stage_meta,
)
from researchclaw.pipeline.metric_contract import (
    LayerSelection,
    MetricContractResult,
    MetricIssue,
    is_placeholder_metric,
    load_metric_expectation,
    metric_values,
    metric_values_tagged,
    normalize_metric,
    resolve_contract_direction,
    resolve_contract_metric,
    select_layer,
    validate_metrics as _validate_metrics,
    write_metric_expectation,
)
from researchclaw.pipeline.stage10_gates import record_gate as _gate_record
from researchclaw.runtime.attempt import next_attempt_number as _next_attempt_number
from researchclaw.pipeline.stages import Stage, StageStatus
from researchclaw.prompts import PromptManager
from researchclaw.utils.paths import safe_join

logger = logging.getLogger(__name__)

# U-5: Stage 13 CLI refinement is repair/tuning, not a redesign. The boundary
# is advisory (prompt-level) and recorded as `refinement_log.cli_agent.boundary`.
_STAGE13_CLI_BOUNDARY = (
    "STAGE 13 BOUNDARY: This is a repair/tuning pass, not a redesign. "
    "Do NOT change the experimental design, conditions, dataset, model family, "
    "or evaluation protocol. Preserve every condition name from the plan. "
    "Only fix bugs, improve robustness, and tune existing parameters."
)

# P-398: Stage 11 output-budget + truncation recovery + degradation visibility.
RESOURCE_PLANNING_TRUNCATION_RECOVERY_ENABLED = True
RESOURCE_PLANNING_DEFAULT_MAX_TOKENS = 8192
RESOURCE_PLANNING_RECOVERY_MAX_TOKENS = 16384
RESOURCE_PLANNING_MAX_CALL_ATTEMPTS = 2
RESOURCE_PLANNING_DEGRADED_MARKER_ENABLED = True


def _resource_planning_response_fields(resp: Any) -> tuple[str, bool, int]:
    finish_reason = str(getattr(resp, "finish_reason", "") or "")
    truncated = bool(getattr(resp, "truncated", False))
    raw_completion = getattr(resp, "completion_tokens", 0)
    try:
        completion_tokens = int(raw_completion or 0)
    except (TypeError, ValueError):
        completion_tokens = 0
    return finish_reason, truncated, completion_tokens


def _classify_resource_planning_failure(
    parsed: Any, truncated: bool, finish_reason: str,
) -> str:
    if truncated or finish_reason == "length":
        return "truncated"
    if not isinstance(parsed, dict) or not parsed:
        return "invalid_json"
    return "missing_tasks"


def _execute_resource_planning(
    stage_dir: Path,
    run_dir: Path,
    config: RCConfig,
    adapters: AdapterBundle,
    *,
    llm: LLMClient | None = None,
    prompts: PromptManager | None = None,
) -> StageResult:
    exp_plan = _read_prior_artifact(run_dir, "exp_plan.yaml") or ""
    # P-256 (R-253d): Stage 11 independently parses the plan's metric contract
    # once; Stage 12 consumes it instead of re-deriving baseline/canary.
    write_metric_expectation(stage_dir, exp_plan)
    schedule: dict[str, Any] | None = None
    schedule_source = "template"
    degraded = False
    fallback_reason = ""
    attempt_records: list[dict[str, Any]] = []
    last_finish_reason = ""
    last_truncated = False
    last_completion_tokens = 0
    if llm is not None:
        _pm = prompts or PromptManager()
        _overlay = _get_evolution_overlay(run_dir, "resource_planning")
        sp = _pm.for_stage("resource_planning", evolution_overlay=_overlay, exp_plan=exp_plan)
        if RESOURCE_PLANNING_TRUNCATION_RECOVERY_ENABLED:
            max_attempts = max(1, int(RESOURCE_PLANNING_MAX_CALL_ATTEMPTS))
            for attempt_index in range(max_attempts):
                if attempt_index == 0:
                    max_tokens_try = max(
                        int(sp.max_tokens or 0),
                        RESOURCE_PLANNING_DEFAULT_MAX_TOKENS,
                    )
                else:
                    if attempt_records[-1]["max_tokens"] >= RESOURCE_PLANNING_RECOVERY_MAX_TOKENS:
                        break
                    max_tokens_try = RESOURCE_PLANNING_RECOVERY_MAX_TOKENS
                resp = _chat_with_prompt(
                    llm,
                    sp.system,
                    sp.user,
                    json_mode=sp.json_mode,
                    max_tokens=max_tokens_try,
                )
                finish_reason, truncated_flag, completion_tokens = (
                    _resource_planning_response_fields(resp)
                )
                parsed = _safe_json_loads(resp.content, {})
                tasks = parsed.get("tasks") if isinstance(parsed, dict) else None
                tasks_ok = isinstance(tasks, list) and len(tasks) > 0
                is_truncated = truncated_flag or finish_reason == "length"
                attempt_records.append({
                    "max_tokens": max_tokens_try,
                    "finish_reason": finish_reason,
                    "truncated": truncated_flag,
                    "completion_tokens": completion_tokens,
                    "parsed_ok": tasks_ok,
                })
                last_finish_reason = finish_reason
                last_truncated = truncated_flag
                last_completion_tokens = completion_tokens
                if tasks_ok and not is_truncated:
                    schedule = parsed
                    schedule_source = "model"
                    fallback_reason = ""
                    break
                fallback_reason = _classify_resource_planning_failure(
                    parsed, truncated_flag, finish_reason,
                )
                logger.warning(
                    "Stage 11: resource planning attempt %d/%d failed (%s) "
                    "max_tokens=%d finish_reason=%s truncated=%s "
                    "completion_tokens=%d parsed_keys=%s",
                    attempt_index + 1,
                    max_attempts,
                    fallback_reason,
                    max_tokens_try,
                    finish_reason or "unknown",
                    str(truncated_flag).lower(),
                    completion_tokens,
                    sorted(parsed.keys()) if isinstance(parsed, dict) else [],
                )
            if schedule is None:
                degraded = True
        else:
            resp = _chat_with_prompt(
                llm,
                sp.system,
                sp.user,
                json_mode=sp.json_mode,
                max_tokens=sp.max_tokens,
            )
            finish_reason, truncated_flag, completion_tokens = (
                _resource_planning_response_fields(resp)
            )
            parsed = _safe_json_loads(resp.content, {})
            tasks = parsed.get("tasks") if isinstance(parsed, dict) else None
            tasks_ok = isinstance(tasks, list) and len(tasks) > 0
            attempt_records.append({
                "max_tokens": sp.max_tokens,
                "finish_reason": finish_reason,
                "truncated": truncated_flag,
                "completion_tokens": completion_tokens,
                "parsed_ok": tasks_ok,
            })
            last_finish_reason = finish_reason
            last_truncated = truncated_flag
            last_completion_tokens = completion_tokens
            if tasks_ok:
                schedule = parsed
                schedule_source = "model"
            else:
                degraded = True
                fallback_reason = _classify_resource_planning_failure(
                    parsed, truncated_flag, finish_reason,
                )
                if isinstance(parsed, dict):
                    logger.warning(
                        "Stage 11: model response missing/empty 'tasks' list "
                        "(received keys: %s); falling back to template",
                        sorted(parsed.keys()),
                    )
    if schedule is None:
        schedule = {
            "tasks": [
                {
                    "id": "baseline",
                    "name": "Run baseline",
                    "depends_on": [],
                    "gpu_count": 1,
                    "estimated_minutes": 20,
                    "priority": "high",
                },
                {
                    "id": "proposed",
                    "name": "Run proposed method",
                    "depends_on": ["baseline"],
                    "gpu_count": 1,
                    "estimated_minutes": 30,
                    "priority": "high",
                },
            ],
            "total_gpu_budget": 1,
            "generated": _utcnow_iso(),
        }
    schedule.setdefault("generated", _utcnow_iso())
    if RESOURCE_PLANNING_DEGRADED_MARKER_ENABLED:
        max_tokens_tried = [record["max_tokens"] for record in attempt_records]
        if llm is None:
            meta: dict[str, Any] = {
                "source": schedule_source,
                "degraded": False,
                "fallback_reason": "llm_unavailable",
                "attempts": 0,
                "max_tokens_tried": [],
                "finish_reason": "",
                "truncated": False,
                "completion_tokens": 0,
            }
        elif degraded:
            meta = {
                "source": schedule_source,
                "degraded": True,
                "fallback_reason": fallback_reason,
                "attempts": len(attempt_records),
                "max_tokens_tried": max_tokens_tried,
                "finish_reason": last_finish_reason,
                "truncated": last_truncated,
                "completion_tokens": last_completion_tokens,
            }
            logger.error(
                "Stage 11: resource planning fell back to template (%s); "
                "attempts=%d, max_tokens=%s, finish_reason=%s, truncated=%s, "
                "completion_tokens=%d",
                fallback_reason,
                len(attempt_records),
                max_tokens_tried,
                last_finish_reason or "unknown",
                str(last_truncated).lower(),
                last_completion_tokens,
            )
        else:
            meta = {
                "source": schedule_source,
                "degraded": False,
                "fallback_reason": "",
                "attempts": len(attempt_records),
                "max_tokens_tried": max_tokens_tried,
                "finish_reason": last_finish_reason,
                "truncated": last_truncated,
                "completion_tokens": last_completion_tokens,
            }
        schedule["_meta"] = meta
    else:
        schedule["_meta"] = {"source": schedule_source}
    (stage_dir / "schedule.json").write_text(
        json.dumps(schedule, indent=2), encoding="utf-8"
    )
    return StageResult(
        stage=Stage.RESOURCE_PLANNING,
        status=StageStatus.DONE,
        artifacts=("schedule.json",),
        evidence_refs=("stage-11/schedule.json",),
    )


def _payload_number(payload: Any, *names: str) -> float | None:
    """Read the first finite numeric field from structured results (W2)."""
    if not isinstance(payload, dict):
        return None
    for name in names:
        raw = payload.get(name)
        if isinstance(raw, bool) or not isinstance(raw, (int, float)):
            continue
        value = float(raw)
        if math.isfinite(value):
            return value
    return None


def _estimate_stage12_footprint_bytes(run_dir: Path) -> int:
    """Sum the on-disk size of stage-12 and any stage-12_v* siblings."""
    total = 0
    for d in run_dir.glob("stage-12*"):
        if not d.is_dir():
            continue
        for p in d.rglob("*"):
            try:
                if p.is_file():
                    total += p.stat().st_size
            except OSError:
                continue
    return total


_AGENT_EXPERIMENT_SPECS: dict[str, dict[str, str]] = {
    "biology_agent": {
        "plan_file": "biology_plan.md",
        "workspace": "biology",
        "label": "Biology-Agent",
    },
    "stat_agent": {
        "plan_file": "stat_plan.md",
        "workspace": "stat",
        "label": "stat_research_agent",
    },
    "agentic": {
        "plan_file": "agent_plan.md",
        "workspace": "agentic",
        "label": "coding agent",
    },
}


def _build_run_payload(
    *,
    mode: str,
    status: str,
    metrics: dict[str, Any],
    elapsed_sec: float,
    returncode: int,
    timed_out: bool,
    stdout: str,
    stderr: str,
    **extra: Any,
) -> dict[str, Any]:
    """Build the run-1.json payload (single writer for H-1)."""
    payload: dict[str, Any] = {
        "schema_version": 1,
        "mode": mode,
        "run_id": "run-1",
        "task_id": f"{mode}-main" if mode != "sandbox" else "sandbox-main",
        "status": status,
        "returncode": returncode,
        "elapsed_sec": elapsed_sec,
        "timed_out": timed_out,
        "metrics": metrics,
        "stdout": stdout,
        "stderr": stderr,
        "timestamp": _utcnow_iso(),
    }
    payload.update(extra)
    return payload


def _write_agent_run_payload(
    stage_dir: Path,
    runs_dir: Path,
    *,
    mode: str,
    workspace: Path,
    status: str,
    metrics: dict[str, Any],
    elapsed_sec: float,
    returncode: int,
    timed_out: bool,
    stdout: str,
    stderr: str,
) -> dict[str, Any]:
    """Write the agent run JSON (schema v1) plus results.json for downstream."""
    payload = _build_run_payload(
        mode=mode,
        status=status,
        metrics=metrics,
        elapsed_sec=elapsed_sec,
        returncode=returncode,
        timed_out=timed_out,
        stdout=stdout[:4000],
        stderr=stderr[:2000],
        workspace=workspace.relative_to(stage_dir).as_posix()
        if workspace.is_relative_to(stage_dir)
        else workspace.name,
    )
    (runs_dir / "run-1.json").write_text(
        json.dumps(payload, indent=2), encoding="utf-8"
    )

    # Downstream stages read runs/results.json; copy the agent's own file
    # verbatim when present, otherwise derive it from parsed metrics.
    source = workspace / "results.json"
    target = runs_dir / "results.json"
    if source.is_file():
        try:
            target.write_text(source.read_text(encoding="utf-8"), encoding="utf-8")
        except OSError as exc:
            logger.warning("Stage 12 (%s): cannot copy results.json: %s", mode, exc)
    elif metrics:
        target.write_text(
            json.dumps({"source": "agent_metrics", "metrics": metrics}, indent=2),
            encoding="utf-8",
        )
    return payload


def _execute_agent_experiment(
    stage_dir: Path,
    run_dir: Path,
    config: RCConfig,
    *,
    mode: str,
) -> StageResult:
    """Run a biology/stat/agentic session from the Stage 10 plan."""
    spec = _AGENT_EXPERIMENT_SPECS[mode]
    plan_file = spec["plan_file"]
    plan_text = _read_prior_artifact(run_dir, plan_file) or ""
    if not plan_text:
        plan_text = _read_prior_artifact(run_dir, "exp_plan.yaml") or ""
    if not plan_text:
        logger.error("Stage 12 (%s): no %s and no exp_plan.yaml", mode, plan_file)
        return StageResult(
            stage=Stage.EXPERIMENT_RUN,
            status=StageStatus.FAILED,
            artifacts=(),
            error=f"Missing {plan_file} from Stage 10 — cannot run {spec['label']}",
            decision="upstream_blocked",
        )

    runs_dir = stage_dir / "runs"
    runs_dir.mkdir(parents=True, exist_ok=True)
    workspace = runs_dir / spec["workspace"]
    workspace.mkdir(parents=True, exist_ok=True)

    try:
        if mode == "agentic":
            from researchclaw.experiment.factory import create_agentic_sandbox

            sandbox = create_agentic_sandbox(config.experiment, workspace)
            session = sandbox.run_agent_session(
                plan_text,
                workspace,
                timeout_sec=config.experiment.agentic.timeout_sec,
            )
            result = sandbox.to_sandbox_result(session)
        else:
            from researchclaw.experiment.factory import create_sandbox

            cfg = (
                config.experiment.biology_agent
                if mode == "biology_agent"
                else config.experiment.stat_agent
            )
            sandbox = create_sandbox(config.experiment, workspace)
            result = sandbox.run(plan_text, timeout_sec=cfg.timeout_sec)
    except Exception as exc:  # noqa: BLE001 - surface as an actionable failure
        logger.exception("Stage 12 (%s): sandbox launch failed", mode)
        return StageResult(
            stage=Stage.EXPERIMENT_RUN,
            status=StageStatus.FAILED,
            artifacts=("runs/",),
            error=f"{spec['label']} sandbox failed to start: {exc}",
            decision="retry",
        )

    metrics = {
        key: value
        for key, value in (result.metrics or {}).items()
        if isinstance(value, (int, float)) and not math.isnan(value) and not math.isinf(value)
    }

    if result.returncode == 0 and not result.timed_out:
        status = "completed"
    elif result.timed_out and metrics:
        status = "partial"
    elif result.timed_out:
        status = "timed_out"
    else:
        status = "failed"

    payload = _write_agent_run_payload(
        stage_dir,
        runs_dir,
        mode=mode,
        workspace=workspace,
        status=status,
        metrics=metrics,
        elapsed_sec=result.elapsed_sec,
        returncode=result.returncode,
        timed_out=result.timed_out,
        stdout=result.stdout or "",
        stderr=result.stderr or "",
    )

    if status in ("failed", "timed_out") and not metrics:
        # Never fabricate metrics; report the failure so the pipeline stops.
        return StageResult(
            stage=Stage.EXPERIMENT_RUN,
            status=StageStatus.FAILED,
            artifacts=("runs/", "runs/run-1.json"),
            error=(
                f"{spec['label']} produced no usable metrics "
                f"(status={payload['status']}, rc={result.returncode}, "
                f"elapsed={result.elapsed_sec:.1f}s)"
            ),
            decision="retry",
        )

    return StageResult(
        stage=Stage.EXPERIMENT_RUN,
        status=StageStatus.DONE,
        artifacts=("runs/",),
        evidence_refs=("stage-12/runs/",),
    )


_CHANCE_METRIC = 0.5
_FALLBACK_WARNING_MARKERS = (
    "WARN: train_model:",
    "WARN: fit_calibration:",
    "WARN: score:",
)


def _metrics_json_payload(stdout: str) -> dict[str, Any] | None:
    """Read the machine-readable ``METRICS_JSON:`` line from experiment stdout."""
    for line in str(stdout or "").splitlines():
        if not line.startswith("METRICS_JSON:"):
            continue
        try:
            payload = json.loads(line.split(":", 1)[1].strip())
        except (json.JSONDecodeError, IndexError):
            return None
        return payload if isinstance(payload, dict) else None
    return None


def _write_metric_declaration(
    stage_dir: Path,
    *,
    metric: str,
    direction: str,
    source: str,
    aggregation: str | None,
) -> None:
    """P-402: persist Stage 12's declaration after the contract passes."""
    payload: dict[str, Any] = {
        "stage": "12",
        "metric": metric,
        "direction": direction,
        "source": source,
    }
    if aggregation:
        payload["aggregation"] = aggregation
    try:
        (stage_dir / "metric_declaration.json").write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    except OSError as exc:
        logger.warning(
            "Stage 12: could not write metric_declaration.json (%s)", exc,
        )


def _resolve_sandbox_project_dir(sandbox: Any, runs_dir: Path) -> Path | None:
    """P-402: locate this call's sandbox project dir without guessing.

    Prefer the exact directory exposed by the sandbox backend.  Fall back to a
    unique ``_project_*`` directory only when no interface attribute exists;
    multiple directories must never be guessed.
    """
    project = getattr(sandbox, "last_project_dir", None)
    if isinstance(project, (str, Path)) and str(project).strip():
        return Path(project)
    sandbox_root = Path(runs_dir) / "sandbox"
    if not sandbox_root.is_dir():
        return None
    matches = sorted(
        p for p in sandbox_root.glob("_project_*") if p.is_dir()
    )
    if len(matches) == 1:
        return matches[0]
    if len(matches) > 1:
        logger.warning(
            "Stage 12: multiple sandbox project dirs found (%d); refusing to "
            "guess structured results path",
            len(matches),
        )
    return None


def degenerate_metric_reason(
    *,
    stdout: str,
    metrics: dict[str, Any],
    structured_results: dict[str, Any] | None,
    stderr: str,
) -> str | None:
    """P-270: reject a run whose conditions are indistinguishable.

    A harness that falls back after a signature/indexing failure reports the
    same value for every condition (B-station b18: three monitors, all 0.5).
    A finite metric alone is not evidence that the experiment actually ran.
    """
    payload = (
        structured_results
        if isinstance(structured_results, dict)
        else _metrics_json_payload(stdout)
    )
    per_condition = payload.get("per_condition") if isinstance(payload, dict) else None
    values: list[float] = []
    if isinstance(per_condition, dict):
        for value in per_condition.values():
            if isinstance(value, (int, float)) and math.isfinite(float(value)):
                values.append(float(value))
    if len(values) >= 2 and max(values) - min(values) <= 1e-9:
        return (
            f"metric_degenerate: all {len(values)} conditions produced "
            f"{values[0]:.6g}"
        )

    primary = None
    for value in (metrics or {}).values():
        if isinstance(value, (int, float)) and math.isfinite(float(value)):
            primary = float(value)
            break
    if primary is not None and abs(primary - _CHANCE_METRIC) <= 1e-9:
        hits = sum(
            1 for marker in _FALLBACK_WARNING_MARKERS
            if marker in str(stderr or "")
        )
        if hits >= 2:
            return (
                "metric_fallback: primary metric is exactly 0.5 while "
                "training/scoring fallback warnings were emitted"
            )
    return None


def _execute_experiment_run(
    stage_dir: Path,
    run_dir: Path,
    config: RCConfig,
    adapters: AdapterBundle,
    *,
    llm: LLMClient | None = None,
    prompts: PromptManager | None = None,
) -> StageResult:
    from researchclaw.experiment.factory import create_sandbox
    from researchclaw.experiment.runner import ExperimentRunner

    schedule_text = _read_prior_artifact(run_dir, "schedule.json") or "{}"
    # Try multi-file experiment directory first, fall back to single file
    exp_dir_path = _read_prior_artifact(run_dir, "experiment/")
    code_text = ""
    if exp_dir_path and Path(exp_dir_path).is_dir():
        main_path = Path(exp_dir_path) / "main.py"
        if main_path.exists():
            try:
                code_text = main_path.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                code_text = ""
    if not code_text:
        code_text = _read_prior_artifact(run_dir, "experiment.py") or ""

    runs_dir = stage_dir / "runs"
    runs_dir.mkdir(parents=True, exist_ok=True)
    mode = config.experiment.mode

    # ── ColliderAgent physics mode ─────────────────────────────────────
    if mode == "collider_agent":
        from researchclaw.experiment.collider_agent_sandbox import ColliderAgentSandbox

        # Read physics prompt from Stage 10 artifact (collider_plan.md)
        # or fall back to the experiment design plan
        prompt_text = _read_prior_artifact(run_dir, "collider_plan.md") or ""
        if not prompt_text:
            # Try exp_plan.yaml as fallback — Stage 9 artifact
            prompt_text = _read_prior_artifact(run_dir, "exp_plan.yaml") or ""
        if not prompt_text:
            logger.warning(
                "Stage 12 (collider_agent): no collider_plan.md found — "
                "using generic placeholder prompt"
            )
            prompt_text = (
                "# Physics Analysis Task\n\n"
                "Run the collider physics pipeline for the configured topic.\n"
                "Generate exclusion contours and output figures to output/figures/.\n"
            )

        ca_cfg = config.experiment.collider_agent
        workspace = runs_dir / (ca_cfg.working_dir or "collider_workspace")

        # Incremental re-entry: snapshot prior workspace under stage-12_v{N}
        # BEFORE the sandbox prepares the new prompt, so the merge step can
        # recover the previous results.json. Only fires when prior workspace
        # is non-empty (models/ or events/ contain artifacts).
        if (
            getattr(ca_cfg, "incremental", False)
            and workspace.is_dir()
            and (
                ((workspace / "models").is_dir() and any((workspace / "models").iterdir()))
                or ((workspace / "events").is_dir() and any((workspace / "events").iterdir()))
            )
        ):
            import shutil as _shutil_inc

            existing_versions = sorted(
                p for p in run_dir.glob("stage-12_v*")
                if p.is_dir() and p.name.replace("stage-12_v", "").isdigit()
            )
            next_v = (
                int(existing_versions[-1].name.replace("stage-12_v", "")) + 1
                if existing_versions
                else 1
            )
            snap_dir = run_dir / f"stage-12_v{next_v}"
            try:
                _shutil_inc.copytree(stage_dir, snap_dir, symlinks=False)
                logger.info(
                    "Incremental snapshot: %s → %s",
                    stage_dir.name,
                    snap_dir.name,
                )
            except OSError as _snap_err:
                logger.warning(
                    "Incremental snapshot failed: %s — proceeding without history",
                    _snap_err,
                )
            else:
                _summary_lines = [
                    f"timestamp: {_utcnow_iso()}",
                    "trigger: incremental re-entry",
                ]
                _prev_results = runs_dir / "results.json"
                if _prev_results.is_file():
                    try:
                        _pr = json.loads(_prev_results.read_text(encoding="utf-8"))
                        _summary_lines.append(
                            f"prior_metrics: {json.dumps(_pr.get('metrics', {}))[:300]}"
                        )
                    except (OSError, json.JSONDecodeError):
                        pass
                (snap_dir / "INCREMENTAL_SNAPSHOT.txt").write_text(
                    "\n".join(_summary_lines) + "\n", encoding="utf-8"
                )
                # Disk-guard: warn (do not abort) when cumulative footprint > 20 GB
                _footprint = _estimate_stage12_footprint_bytes(run_dir)
                _GB = 1024 * 1024 * 1024
                if _footprint > 20 * _GB:
                    logger.warning(
                        "Incremental footprint cumulative across stage-12*/ is "
                        "%.1f GB. Consider `rm -rf %s/stage-12_v*` to reclaim space.",
                        _footprint / _GB,
                        run_dir,
                    )

        workspace.mkdir(parents=True, exist_ok=True)

        sandbox = ColliderAgentSandbox(ca_cfg, workspace)
        result = sandbox.run(prompt_text, timeout_sec=ca_cfg.timeout_sec)

        # Read structured results.json written by ColliderAgentSandbox
        structured_results = None
        results_json_path = workspace / "results.json"
        if results_json_path.exists():
            try:
                import json as _json
                structured_results = _json.loads(results_json_path.read_text(encoding="utf-8"))
                # Copy to runs dir for easy access
                (runs_dir / "results.json").write_text(
                    results_json_path.read_text(encoding="utf-8"), encoding="utf-8"
                )
            except Exception:  # noqa: BLE001
                structured_results = None

        if result.returncode == 0 and not result.timed_out:
            run_status = "completed"
        elif result.timed_out and result.metrics:
            run_status = "partial"
        else:
            run_status = "failed"

        run_payload: dict[str, Any] = {
            "run_id": "run-1",
            "task_id": "collider-agent-main",
            "status": run_status,
            "metrics": result.metrics,
            "elapsed_sec": result.elapsed_sec,
            "stdout": result.stdout[:4000] if result.stdout else "",
            "stderr": result.stderr[:2000] if result.stderr else "",
            "timed_out": result.timed_out,
            "completed_at": _utcnow_iso(),
        }
        if structured_results is not None:
            run_payload["structured_results"] = structured_results

        import json as _json_io
        (runs_dir / "run-1.json").write_text(
            _json_io.dumps(run_payload, indent=2), encoding="utf-8"
        )

        return StageResult(
            stage=Stage.EXPERIMENT_RUN,
            status=StageStatus.DONE,
            artifacts=("runs/",),
            evidence_refs=("stage-12/runs/",),
        )
    # ── End ColliderAgent mode ──────────────────────────────────────────

    # ── Biology-Agent / stat_research_agent / agentic modes ──────────────
    # These backends execute a full session from a Stage 10 plan instead of
    # running generated Python, so they must not fall through to the generic
    # ExperimentRunner (which would treat the plan text as source code).
    if mode in _AGENT_EXPERIMENT_SPECS or mode == "agentic":
        return _execute_agent_experiment(
            stage_dir,
            run_dir,
            config,
            mode=mode,
        )
    # ── End agent-backed modes ───────────────────────────────────────────

    if mode in ("sandbox", "docker"):
        # P7: Auto-install missing dependencies before subprocess sandbox
        if mode == "sandbox":
            _all_code = code_text
            if exp_dir_path and Path(exp_dir_path).is_dir():
                for _pyf in Path(exp_dir_path).glob("*.py"):
                    try:
                        _all_code += "\n" + _pyf.read_text(encoding="utf-8")
                    except (OSError, UnicodeDecodeError):
                        pass
            _ensure_sandbox_deps(_all_code, config.experiment.sandbox.python_path)

        # P-286 / D-286-1: per-attempt workspace snapshot, fail-closed policy.
        from researchclaw.experiment.isolation import (
            resolve_isolation_policy,
            restore_snapshot,
            snapshot_workspace,
            write_isolation_report,
        )

        _iso_policy = resolve_isolation_policy(config.experiment)
        _attempt_workspace = (
            Path(exp_dir_path)
            if exp_dir_path and Path(exp_dir_path).is_dir()
            else None
        )
        _attempt_snapshot = None
        if _attempt_workspace is not None and _iso_policy["snapshot_per_attempt"]:
            _attempt_snapshot = snapshot_workspace(
                _attempt_workspace, runs_dir / "attempts" / "attempt-1"
            )
        if _iso_policy["downgraded"]:
            logger.warning(
                "P-286: network_policy=full requested without "
                "allow_network_full; downgraded to %s",
                _iso_policy["network_policy"],
            )

        sandbox = create_sandbox(config.experiment, runs_dir / "sandbox")
        # Use run_project for multi-file, run for single-file.
        # run_id ties the container to this run (rc.run label + TTL scope).
        if exp_dir_path and Path(exp_dir_path).is_dir():
            result = sandbox.run_project(
                Path(exp_dir_path),
                timeout_sec=config.experiment.time_budget_sec,
                run_id=runs_dir.name,
            )
        else:
            result = sandbox.run(
                code_text,
                timeout_sec=config.experiment.time_budget_sec,
                run_id=runs_dir.name,
            )
        # Try to read structured results.json from this call's sandbox project dir.
        structured_results: dict[str, Any] | None = None
        sandbox_project = _resolve_sandbox_project_dir(sandbox, runs_dir)
        results_json_path = (
            sandbox_project / "results.json" if sandbox_project else None
        )
        if results_json_path is not None and results_json_path.exists():
            try:
                raw_results_json = results_json_path.read_text(encoding="utf-8")
                structured_results = json.loads(raw_results_json)
                # Keep the structured file (including nested ``conditions``).
                (runs_dir / "results.json").write_text(
                    raw_results_json,
                    encoding="utf-8",
                )
            except (json.JSONDecodeError, OSError):
                structured_results = None

        # If sandbox metrics are empty, try to parse from stdout
        effective_metrics = result.metrics
        if not effective_metrics and result.stdout:
            effective_metrics = _parse_metrics_from_stdout(result.stdout)
        if structured_results is None and effective_metrics:
            logger.warning(
                "Stage 12: structured results.json not found; falling back to "
                "stdout_parsed metrics",
            )
        # P-256 (R-253d): keep a second, independent parse for recomputation.
        stdout_metrics = (
            _parse_metrics_from_stdout(result.stdout) if result.stdout else {}
        )

        # Determine run status: completed / partial (timed out with data) / failed
        # R6-2: Detect stdout failure signals even when exit code is 0
        _stdout_has_failure = bool(
            result.stdout
            and not effective_metrics
            and any(
                sig in result.stdout
                for sig in ("FAIL:", "NaN/divergence", "Traceback (most recent")
            )
        )
        if result.returncode == 0 and not result.timed_out and not _stdout_has_failure:
            run_status = "completed"
        elif result.timed_out and effective_metrics:
            run_status = "partial"
            logger.warning(
                "Experiment timed out but captured %d partial metrics",
                len(effective_metrics),
            )
        else:
            run_status = "failed"
            if _stdout_has_failure:
                logger.warning(
                    "Experiment exited cleanly but stdout contains failure signals"
                )

        # P-286 / D-286-1: restore the pre-attempt snapshot on failure so a
        # crashed attempt cannot leave mutated sources behind.
        _attempt_restored = False
        if _attempt_snapshot is not None and run_status == "failed":
            _attempt_restored = restore_snapshot(
                _attempt_snapshot, _attempt_workspace
            )
        try:
            write_isolation_report(
                runs_dir,
                policy=_iso_policy,
                snapshot=_attempt_snapshot,
                restored=_attempt_restored,
                source="stage-12",
            )
        except Exception:  # noqa: BLE001 - reporting is best-effort
            logger.debug("P-286: could not write isolation report", exc_info=True)

        # P1: Warn if experiment completed suspiciously fast (trivially easy benchmark)
        if run_status == "completed" and result.elapsed_sec and result.elapsed_sec < 5.0:
            logger.warning(
                "Stage 12: Experiment completed in %.2fs — benchmark may be trivially easy. "
                "Consider increasing task difficulty.",
                result.elapsed_sec,
            )

        run_payload = _build_run_payload(
            mode="sandbox",
            status=run_status,
            metrics=effective_metrics,
            elapsed_sec=result.elapsed_sec,
            returncode=result.returncode,
            timed_out=result.timed_out,
            stdout=result.stdout,
            stderr=result.stderr,
            completed_at=_utcnow_iso(),
        )
        if structured_results is not None:
            run_payload["structured_results"] = structured_results
        # Auto-generate results.json from parsed metrics if sandbox didn't produce one
        if structured_results is None and effective_metrics:
            auto_results = {"source": "stdout_parsed", "metrics": effective_metrics}
            (runs_dir / "results.json").write_text(
                json.dumps(auto_results, indent=2), encoding="utf-8"
            )
            logger.info("Stage 12: Auto-generated results.json from stdout metrics (%d keys)", len(effective_metrics))
        (runs_dir / "run-1.json").write_text(
            json.dumps(run_payload, indent=2), encoding="utf-8"
        )

        # R11-6: Time budget adequacy check
        if result.timed_out or (result.elapsed_sec and result.elapsed_sec > config.experiment.time_budget_sec * 0.9):
            # Parse stdout to estimate how many conditions/seeds completed
            _stdout = result.stdout or ""
            _completed_conditions = set()
            _completed_seeds = 0
            for _line in _stdout.splitlines():
                if "condition=" in _line and "seed=" in _line:
                    _completed_seeds += 1
                    _cond_match = re.match(r".*condition=(\S+)", _line)
                    if _cond_match:
                        _completed_conditions.add(_cond_match.group(1))
            _time_budget_warning = {
                "timed_out": result.timed_out,
                "elapsed_sec": result.elapsed_sec,
                "budget_sec": config.experiment.time_budget_sec,
                "conditions_completed": sorted(_completed_conditions),
                "total_seed_runs": _completed_seeds,
                "warning": (
                    f"Experiment used {result.elapsed_sec:.0f}s of "
                    f"{config.experiment.time_budget_sec}s budget. "
                    f"Only {len(_completed_conditions)} conditions completed "
                    f"({_completed_seeds} seed-runs). Consider increasing "
                    f"time_budget_sec for more complete results."
                ),
            }
            logger.warning(
                "Stage 12: %s", _time_budget_warning["warning"]
            )
            (stage_dir / "time_budget_warning.json").write_text(
                json.dumps(_time_budget_warning, indent=2), encoding="utf-8"
            )

        # FIX-8: Validate seed count from structured results
        if structured_results and isinstance(structured_results, dict):
            _sr_conditions = structured_results.get("conditions", structured_results.get("per_condition", {}))
            if isinstance(_sr_conditions, dict):
                for _cname, _cdata in _sr_conditions.items():
                    if isinstance(_cdata, dict):
                        _seeds_run = _cdata.get("seeds_run", _cdata.get("n_seeds", 0))
                        if isinstance(_seeds_run, (int, float)) and 0 < _seeds_run < 3:
                            logger.warning(
                                "Stage 12: Condition '%s' ran only %d seed(s) — "
                                "minimum 3 required for statistical validity",
                                _cname, int(_seeds_run),
                            )

    elif mode == "simulated":
        schedule = _safe_json_loads(schedule_text, {})
        tasks = schedule.get("tasks", []) if isinstance(schedule, dict) else []
        if not isinstance(tasks, list):
            tasks = []
        for idx, task in enumerate(tasks or [{"id": "task-1", "name": "simulated"}]):
            task_id = (
                str(task.get("id", f"task-{idx + 1}"))
                if isinstance(task, dict)
                else f"task-{idx + 1}"
            )
            payload = {
                "run_id": f"run-{idx + 1}",
                "task_id": task_id,
                "status": "simulated",
                "key_metrics": {
                    config.experiment.metric_key: round(0.3 + idx * 0.03, 4),
                    "secondary_metric": round(0.6 - idx * 0.04, 4),
                },
                "notes": "Simulated run result",
                "completed_at": _utcnow_iso(),
            }
            run_id = str(payload["run_id"])
            safe_join(runs_dir, f"{_safe_filename(run_id)}.json").write_text(
                json.dumps(payload, indent=2), encoding="utf-8"
            )
    else:
        runner = ExperimentRunner(config.experiment, runs_dir / "workspace")
        history = runner.run_loop(code_text, run_id=f"exp-{run_dir.name}", llm=llm)
        runner.save_history(stage_dir / "experiment_history.json")
        for item in history.results:
            payload = {
                "run_id": f"run-{item.iteration}",
                "task_id": item.run_id,
                "status": "completed" if item.error is None else "failed",
                "metrics": item.metrics,
                "primary_metric": item.primary_metric,
                "improved": item.improved,
                "kept": item.kept,
                "elapsed_sec": item.elapsed_sec,
                "error": item.error,
                "completed_at": _utcnow_iso(),
            }
            run_id = str(payload["run_id"])
            safe_join(runs_dir, f"{_safe_filename(run_id)}.json").write_text(
                json.dumps(payload, indent=2), encoding="utf-8"
            )
    # ---- Hard guard: block pipeline when experiment produced no real data ----
    # Issue #165 / fabrication-guard: An experiment that completes in seconds
    # with zero metrics (or only noise) must NOT proceed to paper writing.
    # The old code always returned DONE, which let fabricated papers through.
    _has_real_metrics = False
    if mode in ("sandbox", "docker"):
        # Check that we have at least one non-trivial float metric
        _real_metric_count = sum(
            1 for k, v in (effective_metrics or {}).items()
            if isinstance(v, (int, float)) and not math.isnan(v) and not math.isinf(v)
        )
        _has_real_metrics = _real_metric_count > 0
        if not _has_real_metrics and run_status == "failed":
            logger.error(
                "Stage 12: Experiment FAILED and produced zero real metrics. "
                "Refusing to mark as DONE to prevent fabricated results downstream."
            )
            return StageResult(
                stage=Stage.EXPERIMENT_RUN,
                status=StageStatus.FAILED,
                artifacts=("runs/",),
                evidence_refs=("stage-12/runs/",),
                error=(
                    f"Experiment failed with zero real metrics "
                    f"(status={run_status}, elapsed={result.elapsed_sec:.1f}s). "
                    f"Pipeline must not proceed to paper writing without experiment data."
                ),
            )
        if not _has_real_metrics and _stdout_has_failure:
            logger.error(
                "Stage 12: Experiment crashed (failure signals in stdout) with zero "
                "real metrics. Refusing to mark as DONE."
            )
            return StageResult(
                stage=Stage.EXPERIMENT_RUN,
                status=StageStatus.FAILED,
                artifacts=("runs/",),
                evidence_refs=("stage-12/runs/",),
                error=(
                    f"Experiment crashed with failure signals in stdout and zero "
                    f"real metrics (elapsed={result.elapsed_sec:.1f}s). "
                    f"Pipeline must not proceed without experiment data."
                ),
            )
        # Anomaly detection: suspiciously fast completion with empty metrics
        if (
            run_status == "completed"
            and not _has_real_metrics
            and result.elapsed_sec is not None
            and result.elapsed_sec < 30.0
        ):
            logger.error(
                "Stage 12: Experiment 'completed' in %.1fs with zero real metrics "
                "(time_budget=%ds). This is almost certainly a crash that was "
                "misclassified. Refusing to mark as DONE.",
                result.elapsed_sec,
                config.experiment.time_budget_sec,
            )
            return StageResult(
                stage=Stage.EXPERIMENT_RUN,
                status=StageStatus.FAILED,
                artifacts=("runs/",),
                evidence_refs=("stage-12/runs/",),
                error=(
                    f"Experiment 'completed' in {result.elapsed_sec:.1f}s with zero "
                    f"real metrics (budget was {config.experiment.time_budget_sec}s). "
                    f"Likely a misclassified crash. Pipeline must not proceed "
                    f"without experiment data."
                ),
            )

        # P-247 (W2): value-level metric contract.  Stage 10 can only scan for
        # swallowed exceptions; a real zero and an exception swallowed in
        # main() look identical in results.json.  Validate the value, sample
        # count and provenance of what Stage 12 actually produced.
        _gate_attempt = _next_attempt_number(run_dir, int(Stage.EXPERIMENT_RUN))

        def _record_gate(*args, **kwargs):
            kwargs.setdefault("attempt", _gate_attempt)
            return _gate_record(*args, **kwargs)

        # P-270: a finite metric is not enough — reject runs whose conditions
        # are indistinguishable (fallback produced the same value everywhere).
        _degenerate = degenerate_metric_reason(
            stdout=result.stdout or "",
            metrics=effective_metrics or {},
            structured_results=structured_results,
            stderr=result.stderr or "",
        )
        if _degenerate:
            _record_gate(
                stage_dir, "metric_quality", "fail",
                exit_class="metric_invalid",
                reason=_degenerate,
                anchors=["stage-12/runs/run-1.json"],
            )
            logger.error("Stage 12: metric quality gate failed: %s", _degenerate)
            return StageResult(
                stage=Stage.EXPERIMENT_RUN,
                status=StageStatus.FAILED,
                artifacts=("runs/",),
                evidence_refs=("stage-12/runs/",),
                error=f"Metric quality gate failed: {_degenerate}",
                exit_class="metric_invalid",
            )

        _expectation = load_metric_expectation(run_dir)
        _metrics_json = _metrics_json_payload(result.stdout or "")
        _payload_aggregation = None
        if isinstance(structured_results, dict):
            _structured_aggregation = structured_results.get("aggregation")
            if (
                isinstance(_structured_aggregation, str)
                and _structured_aggregation.strip()
            ):
                _payload_aggregation = _structured_aggregation.strip().lower()
        _contract_n_eval = _payload_number(structured_results, "n_eval", "n_seeds")
        _contract_baseline = _payload_number(
            structured_results, "baseline", "baseline_metric",
        )
        if _contract_baseline is None and _expectation.get("baseline") is not None:
            _contract_baseline = float(_expectation["baseline"])
        _contract_canary = _payload_number(
            structured_results, "canary", "canary_metric",
        )
        if _contract_canary is None and _expectation.get("canary") is not None:
            _contract_canary = float(_expectation["canary"])
        _per_condition = None
        if isinstance(structured_results, dict):
            for _key in ("per_condition", "conditions"):
                if isinstance(structured_results.get(_key), dict):
                    _per_condition = structured_results[_key]
                    break
        _effective = effective_metrics or {}
        _metrics_json_exact = False
        _direction = ""
        _direction_source = ""
        # P-348 (U-1..U-3): the config key used to be the only source, so a
        # blueprint-declared name never matched the short result keys and the
        # default placeholder failed as ``metric_missing``.  Resolve through
        # metric_source > exp_plan > expectation > config, then normalise the
        # name shapes and keep only the highest layer.
        _resolution = resolve_contract_metric(run_dir, config)
        _selection = LayerSelection("", "", ())
        if not _resolution.key:
            _config_metric = str(
                getattr(config.experiment, "metric_key", "") or "",
            )
            if _resolution.placeholder_seen or is_placeholder_metric(_config_metric):
                _contract = MetricContractResult(
                    False,
                    [MetricIssue(
                        "metric_placeholder",
                        "no real metric declared; config metric_key="
                        f"{_config_metric!r} is the placeholder",
                    )],
                )
            else:
                _contract = MetricContractResult(
                    False,
                    [MetricIssue(
                        "metric_declaration_missing",
                        "no usable metric in metric_source/exp_plan/expectation/config"
                        f" (config metric_key={_config_metric!r})",
                    )],
                )
            _contract_metrics = {}
            _metric_key = ""
        else:
            if isinstance(_metrics_json, dict):
                _payload_metric = str(_metrics_json.get("metric", "") or "").strip()
                _payload_value = _metrics_json.get("value")
                if _payload_metric and (
                    normalize_metric(_payload_metric)
                    == normalize_metric(_resolution.key)
                ):
                    if (
                        isinstance(_payload_value, (int, float))
                        and not isinstance(_payload_value, bool)
                        and math.isfinite(float(_payload_value))
                    ):
                        _effective = dict(_effective)
                        _effective[_resolution.key] = float(_payload_value)
                        _metrics_json_exact = True
                        if _contract_n_eval is None:
                            _contract_n_eval = _payload_number(
                                _metrics_json, "n_eval",
                            )
                        if _per_condition is None:
                            for _key in ("per_condition", "conditions"):
                                if isinstance(_metrics_json.get(_key), dict):
                                    _per_condition = _metrics_json[_key]
                                    break
                        if _payload_aggregation is None:
                            _raw_aggregation = _metrics_json.get("aggregation")
                            if (
                                isinstance(_raw_aggregation, str)
                                and _raw_aggregation.strip()
                            ):
                                _payload_aggregation = (
                                    _raw_aggregation.strip().lower()
                                )
                            else:
                                _payload_aggregation = "mean"
                    else:
                        logger.warning(
                            "Stage 12: METRICS_JSON value %r is not a finite "
                            "number; ignoring payload",
                            _payload_value,
                        )
                elif _payload_metric:
                    logger.warning(
                        "Stage 12: METRICS_JSON metric %r does not match "
                        "resolved metric %r; ignoring payload",
                        _payload_metric,
                        _resolution.key,
                    )
            _tagged = metric_values_tagged(_effective, _resolution.candidates)
            _groups: dict[str, set[float]] = {}
            for _candidate, _layer_name, _value in _tagged:
                _groups.setdefault(_candidate, set()).add(_value)
            if len({frozenset(values) for values in _groups.values()}) > 1:
                # EH-2: two candidates hit with different values — never pick
                # the first one silently (I-1/I-2).
                _contract = MetricContractResult(
                    False,
                    [MetricIssue(
                        "metric_ambiguous",
                        "candidates matched different values: "
                        + "; ".join(
                            f"{key}={sorted(values)}"
                            for key, values in _groups.items()
                        ),
                    )],
                )
                _contract_metrics = {}
                _metric_key = ""
            else:
                if _groups:
                    _first = next(
                        candidate for candidate in _resolution.candidates
                        if candidate in _groups
                    )
                    _tagged = [row for row in _tagged if row[0] == _first]
                _selection = select_layer(_tagged)
                _metric_key = _selection.matched_key or _resolution.key
                # Keep only the selected layer so a degenerate top-level ``0.0``
                # can never pollute the per-condition values (U-3).
                _contract_metrics = (
                    {
                        f"{index}/{_selection.matched_key}": value
                        for index, value in enumerate(_selection.values)
                    }
                    if _selection.matched_key
                    else _effective
                )
                _direction, _direction_source = resolve_contract_direction(
                    run_dir, config,
                )
                _contract = _validate_metrics(
                    _contract_metrics,
                    metric_key=_metric_key,
                    direction=_direction,
                    source=(
                        "stdout_parsed"
                        if (effective_metrics or _metrics_json_exact)
                        else "unknown"
                    ),
                    n_eval=(
                        int(_contract_n_eval)
                        if _contract_n_eval is not None else None
                    ),
                    baseline=_contract_baseline,
                    canary=_contract_canary,
                    expected_conditions=_expectation.get("expected_conditions"),
                    per_condition=_per_condition,
                )
                if (
                    _selection.layer == "top"
                    and _selection.values
                    and all(abs(v) <= 1e-12 for v in _selection.values)
                    and "n_predictions" in _effective
                ):
                    # EH-5: zeroed top-level key next to real per-condition
                    # results means the evaluation never ran (D-348-5).
                    _contract.failures.append(MetricIssue(
                        "metric_top_level_degenerate",
                        "top-level metric is all zero while n_predictions exists; "
                        "the evaluation did not run",
                    ))
                    _contract.ok = False
        # P-256 (R-253d): independent recomputation from a second parse path.
        # Both sides use the same resolved key, otherwise the check compares
        # ``f1`` against the ``primary_metric`` literal again.  Only the layer
        # the contract validated is cross-checked: a stdout that never printed
        # that layer gives nothing to compare, and comparing it against another
        # layer would fabricate a mismatch (ADD audit P2-6).
        _primary_values = metric_values(_contract_metrics, _metric_key)
        if _selection.layer:
            _recomputed_values = [
                value
                for _, _layer_name, value in metric_values_tagged(
                    stdout_metrics or {}, [_metric_key],
                )
                if _layer_name == _selection.layer
            ]
        else:
            _recomputed_values = metric_values(stdout_metrics, _metric_key)
        if _primary_values and _recomputed_values:
            _primary_max = max(_primary_values)
            _recomputed_max = max(_recomputed_values)
            _scale = max(abs(_primary_max), abs(_recomputed_max), 1e-12)
            if abs(_primary_max - _recomputed_max) / _scale > 1e-6:
                _contract.failures.append(MetricIssue(
                    "metric_recompute_mismatch",
                    f"metrics={_primary_max:.6g} vs "
                    f"stdout={_recomputed_max:.6g}",
                ))
                _contract.ok = False
        _contract_payload = _contract.to_dict()
        _contract_payload.update({
            "resolved_key": _resolution.key,
            "resolved_source": _resolution.source,
            "layer": _selection.layer,
            "matched_candidate": _selection.matched_key,
            "placeholder_seen": _resolution.placeholder_seen,
            "n_eval": (
                int(_contract_n_eval) if _contract_n_eval is not None else None
            ),
            "per_condition_count": (
                len(_per_condition) if isinstance(_per_condition, dict) else 0
            ),
            "aggregation": _payload_aggregation,
        })
        (stage_dir / "metric_contract.json").write_text(
            json.dumps(_contract_payload, indent=2), encoding="utf-8",
        )
        if not _contract.ok:
            _contract_reason = "; ".join(
                f"{issue.code}: {issue.detail}" for issue in _contract.failures
            )
            if bool(getattr(config.experiment, "stage10_metric_contract", True)):
                _record_gate(
                    stage_dir, "metric_contract", "fail",
                    exit_class="metric_invalid",
                    reason=_contract_reason,
                    anchors=["stage-12/metric_contract.json"],
                )
                logger.error(
                    "Stage 12: metric contract failed: %s", _contract_reason,
                )
                return StageResult(
                    stage=Stage.EXPERIMENT_RUN,
                    status=StageStatus.FAILED,
                    artifacts=("runs/",),
                    evidence_refs=("stage-12/runs/",),
                    error=f"Metric contract failed: {_contract_reason}",
                    exit_class="metric_invalid",
                )
            _record_gate(
                stage_dir, "metric_contract", "warn",
                exit_class="metric_invalid",
                reason=_contract_reason,
                anchors=["stage-12/metric_contract.json"],
            )
            logger.warning(
                "Stage 12: metric contract failed (warn-only mode): %s",
                _contract_reason,
            )
        else:
            if _direction and _direction_source != "config_fallback":
                _write_metric_declaration(
                    stage_dir,
                    metric=_resolution.key,
                    direction=_direction,
                    source=_direction_source,
                    aggregation=_payload_aggregation,
                )
            _record_gate(
                stage_dir, "metric_contract", "pass",
                extra={
                    "values": len(_contract.values),
                    "warnings": [i.code for i in _contract.warnings],
                },
            )
    return StageResult(
        stage=Stage.EXPERIMENT_RUN,
        status=StageStatus.DONE,
        artifacts=("runs/",),
        evidence_refs=("stage-12/runs/",),
    )


def _try_agent_refine(
    agent: Any | None,
    *,
    current_files: dict[str, str],
    run_summaries: list[str],
    metric_key: str,
    metric_direction: str,
    topic: str,
    extra_hints: str,
    workdir: Path,
    timeout_sec: int,
) -> Any | None:
    """Use the configured CLI agent for Stage 13 refinement, if available.

    Returns the full ``CodeAgentResult`` (not just files) so the caller can
    record the provider session used by this attempt (A1-9).
    """
    if agent is None:
        return None
    try:
        result = agent.refine(
            current_files=current_files,
            run_summaries=run_summaries,
            metric_key=metric_key,
            metric_direction=metric_direction,
            topic=topic,
            extra_hints=extra_hints,
            workdir=workdir,
            timeout_sec=timeout_sec,
        )
    except Exception as exc:  # noqa: BLE001 - optional backend must not abort Stage 13
        logger.warning("Stage 13: CLI refine failed (%s); falling back to LLM", exc)
        return None
    if not result.ok or not result.files:
        logger.warning(
            "Stage 13: CLI refine produced no usable files (%s); falling back to LLM",
            result.error or "empty files",
        )
        return None
    return result


def _try_agent_repair(
    agent: Any | None,
    *,
    files: dict[str, str],
    issues: str,
    workdir: Path,
    timeout_sec: int,
) -> Any | None:
    """Use the configured CLI agent to repair Stage 13 files, if available."""
    if agent is None:
        return None
    try:
        result = agent.repair(
            files=files,
            issues=issues,
            workdir=workdir,
            timeout_sec=timeout_sec,
        )
    except Exception as exc:  # noqa: BLE001 - optional backend must not abort Stage 13
        logger.warning("Stage 13: CLI repair failed (%s); falling back to LLM", exc)
        return None
    if not result.ok or not result.files:
        logger.warning(
            "Stage 13: CLI repair produced no usable files (%s); falling back to LLM",
            result.error or "empty files",
        )
        return None
    return result


def _execute_iterative_refine(
    stage_dir: Path,
    run_dir: Path,
    config: RCConfig,
    adapters: AdapterBundle,
    *,
    llm: LLMClient | None = None,
    prompts: PromptManager | None = None,
) -> StageResult:
    from researchclaw.experiment.factory import create_sandbox

    def _to_float(value: Any) -> float | None:
        try:
            if value is None:
                return None
            f = float(value)
            # BUG-EX-01: NaN/Inf block all future improvement detection
            if math.isnan(f) or math.isinf(f):
                return None
            return f
        except (TypeError, ValueError):
            return None

    # Agent-based modes (collider_agent, biology_agent, stat_agent): no Python
    # refinement loop — the agent handled the full pipeline atomically in
    # Stage 12 and wrote a canonical results.json.  "Refining" python
    # source files that were never executed is wasted work; the only
    # meaningful refinement option is re-invoking the agent (which the
    # repair loop in pipeline/runner.py handles separately).  Create
    # placeholder artifacts and exit so downstream stages see a non-empty
    # experiment_final/.
    if config.experiment.mode in (
        "collider_agent",
        "biology_agent",
        "stat_agent",
        "agentic",
    ):
        agent_label = config.experiment.mode
        agent_pretty = {
            "collider_agent": "ColliderAgent",
            "biology_agent": "Biology-Agent",
            "stat_agent": "stat_research_agent",
            "agentic": "coding agent",
        }.get(agent_label, agent_label)
        logger.info(
            "Stage 13: Skipping iterative refinement in %s mode "
            "(%s pipeline completed in Stage 12)",
            agent_label, agent_pretty,
        )
        import shutil as _shutil

        final_dir = stage_dir / "experiment_final"
        final_dir.mkdir(exist_ok=True)

        # Copy Stage 12 run artifacts into experiment_final/ for downstream stages
        runs_artifact = _read_prior_artifact(run_dir, "runs/")
        if runs_artifact and Path(runs_artifact).is_dir():
            for _item in Path(runs_artifact).iterdir():
                _dst = final_dir / _item.name
                if _item.is_file():
                    _shutil.copy2(_item, _dst)
        else:
            safe_join(final_dir, f"{agent_label}_results.md").write_text(
                f"# {agent_pretty} Results\n\nExperiment executed via {agent_pretty} in Stage 12.\n",
                encoding="utf-8",
            )

        log: dict[str, Any] = {
            "generated": _utcnow_iso(),
            "mode": agent_label,
            "skipped": True,
            "skip_reason": (
                f"Iterative refinement not applicable in {agent_label} mode — "
                f"{agent_pretty} ran the full pipeline in Stage 12"
            ),
            "metric_key": config.experiment.metric_key,
        }
        (stage_dir / "refinement_log.json").write_text(
            json.dumps(log, indent=2), encoding="utf-8"
        )
        return StageResult(
            stage=Stage.ITERATIVE_REFINE,
            status=StageStatus.DONE,
            artifacts=("refinement_log.json", "experiment_final/"),
            evidence_refs=("stage-13/refinement_log.json",),
        )

    # R10-Fix3: Skip iterative refinement in simulated mode (no real execution)
    if config.experiment.mode == "simulated":
        logger.info(
            "Stage 13: Skipping iterative refinement in simulated mode "
            "(no real code execution available)"
        )
        import shutil

        final_dir = stage_dir / "experiment_final"
        # Copy latest experiment code as final (directory or single file)
        copied = False
        for stage_num in (12, 10):
            src_dir = run_dir / f"stage-{stage_num:02d}" / "experiment"
            if src_dir.is_dir():
                if final_dir.exists():
                    shutil.rmtree(final_dir)
                shutil.copytree(src_dir, final_dir)
                copied = True
                break
            # Also check for single experiment.py
            src_file = run_dir / f"stage-{stage_num:02d}" / "experiment.py"
            if src_file.is_file():
                (stage_dir / "experiment_final.py").write_text(
                    src_file.read_text(encoding="utf-8"), encoding="utf-8"
                )
                copied = True
                break

        log: dict[str, Any] = {
            "generated": _utcnow_iso(),
            "mode": "simulated",
            "skipped": True,
            "skip_reason": "Iterative refinement not meaningful in simulated mode",
            "metric_key": config.experiment.metric_key,
        }
        (stage_dir / "refinement_log.json").write_text(
            json.dumps(log, indent=2), encoding="utf-8"
        )
        return StageResult(
            stage=Stage.ITERATIVE_REFINE,
            status=StageStatus.DONE,
            artifacts=("refinement_log.json",),
            evidence_refs=(),
        )

    metric_key = config.experiment.metric_key
    metric_direction = config.experiment.metric_direction

    # P9: Detect metric direction mismatch between config and experiment code.
    # The code-gen stage instructs experiments to print a line like:
    #   METRIC_DEF: primary_metric | direction=higher | desc=...
    # Log a warning if mismatch is detected, but trust the config value
    # (BUG-06 fix: no longer auto-override, since Stage 9 and 12 now
    # explicitly enforce config.metric_direction in prompts).
    _runs_dir_detect = _read_prior_artifact(run_dir, "runs/")
    if _runs_dir_detect and Path(_runs_dir_detect).is_dir():
        import re as _re_detect

        for _rf in sorted(Path(_runs_dir_detect).glob("*.json"))[:5]:
            try:
                _rp = _safe_json_loads(_rf.read_text(encoding="utf-8"), {})
                _stdout = _rp.get("stdout", "") if isinstance(_rp, dict) else ""
                _match = _re_detect.search(
                    r"METRIC_DEF:.*direction\s*=\s*(higher|lower)", _stdout
                )
                if _match:
                    _detected = _match.group(1)
                    _detected_dir = "maximize" if _detected == "higher" else "minimize"
                    if _detected_dir != metric_direction:
                        logger.warning(
                            "P9: Metric direction mismatch — config says '%s' but "
                            "experiment code declares 'direction=%s'. "
                            "Keeping config value '%s'. Code will be "
                            "corrected in next refinement cycle.",
                            metric_direction,
                            _detected,
                            metric_direction,
                        )
                    break
            except OSError:
                pass

    maximize = metric_direction == "maximize"

    def _is_better(candidate: float | None, current: float | None) -> bool:
        if candidate is None:
            return False
        if current is None:
            return True
        return candidate > current if maximize else candidate < current

    def _find_metric(metrics: dict[str, object], key: str) -> float | None:
        """R13-4: Find metric value with fuzzy key matching.

        Tries exact match first, then looks for aggregate keys that contain
        the metric name (e.g. 'primary_metric_mean' when key='primary_metric').
        """
        # Exact match
        val = _to_float(metrics.get(key))
        if val is not None:
            return val
        # Try aggregate/mean keys containing the metric name
        # Prefer keys ending with the metric name or containing '_mean'
        candidates: list[tuple[str, float]] = []
        for mk, mv in metrics.items():
            fv = _to_float(mv)
            if fv is None:
                continue
            if mk == key or mk.endswith(f"/{key}"):
                return fv  # Exact match via condition prefix
            if key in mk and ("mean" in mk or "avg" in mk):
                candidates.append((mk, fv))
            elif mk.endswith(f"_{key}") or mk.endswith(f"/{key}_mean"):
                candidates.append((mk, fv))
        if candidates:
            # Take the aggregate mean if available, otherwise first match
            for ck, cv in candidates:
                if "mean" in ck:
                    return cv
            return candidates[0][1]
        # Last resort: if there's an "overall" or root-level aggregate
        for mk, mv in metrics.items():
            fv = _to_float(mv)
            if fv is not None and key in mk and "/" not in mk and "seed" not in mk:
                return fv
        return None

    requested_iterations = int(getattr(config.experiment, "max_iterations", 10) or 10)
    max_iterations = max(1, min(requested_iterations, 10))

    # BUG-57: Wall-clock time cap for the entire refinement stage.
    # Default: 3× the per-iteration time budget (e.g., 2400s → 7200s = 2h).
    import time as _time_bug57
    _refine_start_time = _time_bug57.monotonic()
    _per_iter_budget = int(getattr(config.experiment, "time_budget_sec", 2400) or 2400)
    _max_refine_wall_sec = int(
        getattr(config.experiment, "max_refine_duration_sec", 0) or 0
    ) or int(_per_iter_budget * 1.5)

    # --- Collect baseline metrics from prior runs ---
    runs_dir_path: Path | None = None
    runs_dir_text = _read_prior_artifact(run_dir, "runs/")
    if runs_dir_text:
        runs_dir_path = Path(runs_dir_text)

    run_summaries: list[str] = []
    baseline_metric: float | None = None
    if runs_dir_path is not None:
        for run_file in sorted(runs_dir_path.glob("*.json"))[:40]:
            payload = _safe_json_loads(run_file.read_text(encoding="utf-8"), {})
            if not isinstance(payload, dict):
                continue
            # R5-5: Truncate stdout/stderr for context efficiency
            summary = dict(payload)
            if "stdout" in summary and isinstance(summary["stdout"], str):
                lines = summary["stdout"].splitlines()
                if len(lines) > 30:
                    summary["stdout"] = (
                        f"[...truncated {len(lines) - 30} lines...]\n"
                        + "\n".join(lines[-30:])
                    )
                if len(summary["stdout"]) > 2000:
                    summary["stdout"] = summary["stdout"][-2000:]
            if "stderr" in summary and isinstance(summary["stderr"], str):
                lines = summary["stderr"].splitlines()
                if len(lines) > 50:
                    summary["stderr"] = "\n".join(lines[-50:])
                if len(summary["stderr"]) > 2000:
                    summary["stderr"] = summary["stderr"][-2000:]
            run_summaries.append(json.dumps(summary, ensure_ascii=False))
            metrics = payload.get("metrics")
            if not isinstance(metrics, dict):
                metrics = (
                    payload.get("key_metrics")
                    if isinstance(payload.get("key_metrics"), dict)
                    else {}
                )
            metric_val = (
                _find_metric(metrics, metric_key)
                if isinstance(metrics, dict)
                else None
            )
            if metric_val is None:
                metric_val = _to_float(payload.get("primary_metric"))
            if _is_better(metric_val, baseline_metric):
                baseline_metric = metric_val

    # --- Read experiment project (multi-file or single-file) ---
    # BUG-58: When PIVOT rolls back to Stage 13, prefer the best refined code
    # from a previous cycle (stage-13_vX/experiment_final/) over the original
    # unrefined code (stage-12/experiment/ or stage-10/experiment/).
    # Enhanced: try ALL versioned directories (latest first) with fallback chain.
    exp_dir_text: str | None = None
    _prev_refine_dirs = sorted(
        run_dir.glob("stage-13_v*/experiment_final"),
        key=lambda p: p.parent.name,
        reverse=True,  # latest version first
    )
    # BUG-58 fix: Find the best version across ALL cycles (not just latest)
    _best_prev_metric: float | None = None
    _best_prev_dir: Path | None = None
    for _prd in _prev_refine_dirs:
        if not _prd.is_dir():
            continue
        _prd_log = _prd.parent / "refinement_log.json"
        if _prd_log.is_file():
            _prd_data = _safe_json_loads(
                _prd_log.read_text(encoding="utf-8"), {}
            )
            _prd_metric = _prd_data.get("best_metric") if isinstance(_prd_data, dict) else None
            if isinstance(_prd_metric, (int, float)) and _is_better(_prd_metric, _best_prev_metric):
                _best_prev_metric = _prd_metric
                _best_prev_dir = _prd
        elif _best_prev_dir is None:
            # No log but directory exists — use as fallback
            _best_prev_dir = _prd
    if _best_prev_dir is not None:
        exp_dir_text = str(_best_prev_dir)
        logger.info(
            "BUG-58: Recovered best refined code from PIVOT cycle: %s (metric=%s)",
            _best_prev_dir.parent.name,
            f"{_best_prev_metric:.4f}" if _best_prev_metric is not None else "N/A",
        )
    if not exp_dir_text:
        exp_dir_text = _read_prior_artifact(run_dir, "experiment/")
    best_files: dict[str, str] = {}
    if exp_dir_text and Path(exp_dir_text).is_dir():
        # BUG-EX-02: Load ALL text files (not just .py) — requirements.txt,
        # setup.py, config files are needed for Docker sandbox phases.
        for src_file in sorted(Path(exp_dir_text).iterdir()):
            if src_file.is_file() and src_file.suffix in (
                ".py", ".txt", ".yaml", ".yml", ".json", ".cfg", ".ini", ".sh",
            ):
                try:
                    best_files[src_file.name] = src_file.read_text(encoding="utf-8")
                except UnicodeDecodeError:
                    pass  # skip binary files
    if not best_files:
        # Backward compat: single experiment.py
        original_code = _read_prior_artifact(run_dir, "experiment.py") or ""
        if original_code:
            best_files = {"main.py": original_code}

    # --- Detect if prior experiment timed out ---
    prior_timed_out = False
    prior_time_budget = config.experiment.time_budget_sec
    if runs_dir_path is not None:
        for run_file in sorted(runs_dir_path.glob("*.json"))[:5]:
            try:
                payload = _safe_json_loads(run_file.read_text(encoding="utf-8"), {})
                if isinstance(payload, dict) and payload.get("timed_out"):
                    prior_timed_out = True
                    break
            except OSError:
                pass

    best_metric = baseline_metric
    best_version = "experiment/"
    # BUG-58: Recover best_metric from best previous PIVOT cycle
    if _best_prev_metric is not None and _is_better(_best_prev_metric, best_metric):
        best_metric = _best_prev_metric
        logger.info(
            "BUG-58: Recovered best_metric=%.4f from previous PIVOT",
            best_metric,
        )
    no_improve_streak = 0
    consecutive_no_metrics = 0

    log: dict[str, Any] = {
        "generated": _utcnow_iso(),
        "mode": config.experiment.mode,
        "metric_key": metric_key,
        "metric_direction": metric_direction,
        "max_iterations_requested": requested_iterations,
        "max_iterations_executed": max_iterations,
        "baseline_metric": baseline_metric,
        "project_files": list(best_files.keys()),
        "iterations": [],
        "converged": False,
        "stop_reason": "max_iterations_reached",
    }

    # --- Helper: write files to a directory ---
    def _write_project(target_dir: Path, project_files: dict[str, str]) -> None:
        target_dir.mkdir(parents=True, exist_ok=True)
        for fname, code in project_files.items():
            safe_join(target_dir, fname).write_text(code, encoding="utf-8")

    # --- Helper: format all files for LLM context ---
    def _files_to_context(project_files: dict[str, str]) -> str:
        parts = []
        for fname, code in sorted(project_files.items()):
            parts.append(f"```filename:{fname}\n{code}\n```")
        return "\n\n".join(parts)

    def _write_refinement_log() -> None:
        (stage_dir / "refinement_log.json").write_text(
            json.dumps(log, indent=2), encoding="utf-8"
        )

    def _pause_refinement(
        *,
        reason: str,
        stop_reason: str,
        iteration: int | None = None,
    ) -> StageResult:
        log.update(
            {
                "paused": True,
                "converged": False,
                "stop_reason": stop_reason,
                "pause_reason": reason,
                "best_metric": best_metric,
                "best_version": best_version,
                "iterations_completed": len(log["iterations"]),
            }
        )
        if iteration is not None:
            log["pause_iteration"] = iteration
        _write_refinement_log()
        artifacts = ("refinement_log.json",)
        return StageResult(
            stage=Stage.ITERATIVE_REFINE,
            status=StageStatus.PAUSED,
            artifacts=artifacts,
            error=reason,
            decision="resume",
            evidence_refs=tuple(f"stage-13/{a}" for a in artifacts),
        )

    if llm is None:
        logger.info("Stage 13: LLM unavailable, saving original experiment as final")
        final_dir = stage_dir / "experiment_final"
        _write_project(final_dir, best_files)
        # Backward compat
        if "main.py" in best_files:
            (stage_dir / "experiment_final.py").write_text(
                best_files["main.py"], encoding="utf-8"
            )
        log.update(
            {
                "converged": True,
                "stop_reason": "llm_unavailable",
                "best_metric": best_metric,
                "best_version": "experiment_final/",
                "iterations": [
                    {
                        "iteration": 0,
                        "version_dir": "experiment_final/",
                        "source": "fallback_original",
                        "metric": best_metric,
                    }
                ],
            }
        )
        _write_refinement_log()
        artifacts = ("refinement_log.json", "experiment_final/")
        return StageResult(
            stage=Stage.ITERATIVE_REFINE,
            status=StageStatus.DONE,
            artifacts=artifacts,
            evidence_refs=tuple(f"stage-13/{a}" for a in artifacts),
        )

    _pm = prompts or PromptManager()

    # ── Explicit CLI code agent (opt-in via experiment.cli_agent.provider) ──
    _agent_cfg = getattr(config.experiment, "cli_agent", None)
    _agent_provider = (
        getattr(_agent_cfg, "provider", "") or "llm"
    ).strip().lower()
    _refine_agent = None
    if _agent_provider != "llm":
        try:
            from researchclaw.experiment.code_agent import create_code_agent

            _refine_agent = create_code_agent(
                config, llm=llm, prompts=_pm,
                session_ctx=(run_dir, int(Stage.ITERATIVE_REFINE)),
            )
        except Exception as exc:  # noqa: BLE001 - fall back to LLM refinement
            logger.warning(
                "Stage 13: CLI code agent unavailable (%s); using LLM refinement",
                exc,
            )
    log["cli_agent"] = {
        "provider": _agent_provider,
        "enabled": _refine_agent is not None,
        "boundary": "repair_and_tune",
        "refine_calls": 0,
        "repair_calls": 0,
        # A1-9：最近一次 CLI 调用实际使用的 provider 会话（id / resumed）。
        "session": None,
    }
    _agent_timeout = int(
        getattr(_agent_cfg, "timeout_sec", 600) or 600
    )

    timeout_refine_attempts = 0

    # R7-3: Read experiment plan to detect condition coverage gaps
    _exp_plan_text = _read_prior_artifact(run_dir, "exp_plan.yaml") or ""
    _condition_coverage_hint = ""
    if _exp_plan_text and run_summaries:
        # Check if stdout contains condition labels
        _all_stdout = " ".join(run_summaries)
        _has_condition_labels = "condition=" in _all_stdout
        if not _has_condition_labels and _exp_plan_text.strip():
            _condition_coverage_hint = (
                "\nCONDITION COVERAGE GAP DETECTED:\n"
                "The experiment plan specifies multiple conditions/treatments, "
                "but the output contains NO condition labels (no 'condition=...' in stdout).\n"
                "You MUST:\n"
                "1. Run ALL conditions/treatments from the experiment plan independently\n"
                "2. Label each metric output: `condition=<name> {metric_key}: <value>`\n"
                "3. Print a SUMMARY line comparing all conditions after completion\n"
                "This is the MOST IMPORTANT improvement — a single unlabeled metric stream "
                "cannot support any comparative conclusions.\n\n"
            )
            logger.info(
                "Stage 13: condition coverage gap detected, injecting multi-condition hint"
            )

    # P1: Track metrics history for saturation detection
    _metrics_history: list[float | None] = [baseline_metric]

    for iteration in range(1, max_iterations + 1):
        # BUG-57: Check wall-clock time before starting a new iteration
        _elapsed = _time_bug57.monotonic() - _refine_start_time
        if _elapsed > _max_refine_wall_sec:
            logger.warning(
                "Stage 13: Wall-clock time cap reached (%.0fs > %ds). "
                "Stopping refinement after %d iterations.",
                _elapsed, _max_refine_wall_sec, iteration - 1,
            )
            log["stop_reason"] = "wall_clock_time_cap"
            break
        logger.info("Stage 13: refinement iteration %d/%d (%.0fs elapsed, cap %ds)",
                    iteration, max_iterations, _elapsed, _max_refine_wall_sec)

        # P1: Detect metric saturation and inject difficulty upgrade hint
        _saturation_hint = ""
        _valid_metrics = [m for m in _metrics_history if m is not None]
        if len(_valid_metrics) >= 2:
            _last_two = _valid_metrics[-2:]
            _saturated = False
            # Use relative change rate instead of hard-coded thresholds
            _change_rate = abs(_last_two[-1] - _last_two[-2]) / max(abs(_last_two[-2]), 1e-8)
            if metric_direction == "minimize":
                _saturated = all(m <= 0.001 for m in _last_two) or (
                    _change_rate < 0.001 and _last_two[-1] < 0.01
                )
            else:
                _saturated = all(m >= 0.999 for m in _last_two) or (
                    _change_rate < 0.001 and _last_two[-1] > 0.99
                )
            if _saturated:
                _saturation_hint = (
                    "\n\nWARNING — BENCHMARK SATURATION DETECTED:\n"
                    "All methods achieve near-perfect scores, making the task too easy "
                    "to discriminate between methods.\n"
                    "YOU MUST increase benchmark difficulty in this iteration:\n"
                    "1. Increase the number of actions/decisions from 8 to at least 20\n"
                    "2. Increase the horizon from 12-18 to at least 50-100 steps\n"
                    "3. Increase noise level to at least 0.3-0.5\n"
                    "4. Add partial observability (agent cannot see full state)\n"
                    "5. Add delayed rewards (reward only at episode end)\n"
                    "6. Ensure random search achieves < 50% success rate\n"
                    "Without this change, the experiment produces meaningless results.\n"
                )
                logger.warning("Stage 13: metric saturation detected, injecting difficulty upgrade hint")

        files_context = _files_to_context(best_files)
        # BUG-10 fix: anchor refinement to original experiment plan
        _exp_plan_anchor = ""
        if _exp_plan_text.strip():
            _exp_plan_anchor = (
                "Original experiment plan (exp_plan.yaml):\n"
                "```yaml\n" + _exp_plan_text[:4000] + "\n```\n"
                "You MUST preserve ALL condition names from this plan.\n\n"
            )
        ip = _pm.sub_prompt(
            "iterative_improve",
            metric_key=metric_key,
            metric_direction=metric_direction,
            files_context=files_context,
            run_summaries=chr(10).join(run_summaries[:20]),
            condition_coverage_hint=_condition_coverage_hint,
            topic=config.research.topic,
            exp_plan_anchor=_exp_plan_anchor,
        )

        # --- Timeout-aware prompt injection ---
        user_prompt = ip.user + _saturation_hint
        timeout_hint = ""
        if prior_timed_out and baseline_metric is None:
            timeout_refine_attempts += 1
            timeout_hint = (
                f"\n\nCRITICAL: The experiment TIMED OUT after {prior_time_budget}s "
                f"with NO results. You MUST drastically reduce the experiment scale:\n"
                f"- Reduce total runs to ≤50\n"
                f"- Reduce steps per run to ≤2000\n"
                f"- Remove conditions that are not essential\n"
                f"- Add time.time() checks to stop gracefully before timeout\n"
                f"- Print intermediate metrics frequently so partial data is captured\n"
                f"- Time budget is {prior_time_budget}s — design for ≤{int(prior_time_budget * 0.7)}s\n"
            )
            user_prompt = user_prompt + timeout_hint
            logger.warning(
                "Stage 13: injecting timeout-aware prompt (attempt %d)",
                timeout_refine_attempts,
            )

        extracted_files: dict[str, str] = {}
        _agent_refine = _try_agent_refine(
            _refine_agent,
            current_files=best_files,
            run_summaries=run_summaries,
            metric_key=metric_key,
            metric_direction=metric_direction,
            topic=config.research.topic,
            extra_hints=(
                _STAGE13_CLI_BOUNDARY
                + "\n\n"
                + _exp_plan_anchor
                + _condition_coverage_hint
                + _saturation_hint
                + timeout_hint
            ).strip(),
            workdir=stage_dir / f"agent_refine_v{iteration}",
            timeout_sec=_agent_timeout,
        )
        if _agent_refine is not None:
            log["cli_agent"]["refine_calls"] += 1
            log["cli_agent"]["session"] = getattr(_agent_refine, "session_info", None)
            extracted_files = dict(_agent_refine.files)
        else:
            try:
                response = _chat_with_prompt(
                    llm,
                    ip.system,
                    user_prompt,
                    max_tokens=ip.max_tokens or 8192,
                )
            except RuntimeError as exc:
                if "ACP prompt timed out after" in str(exc):
                    logger.warning(
                        "Stage 13: ACP prompt timed out during iteration %d; pausing for resume",
                        iteration,
                    )
                    return _pause_refinement(
                        reason=str(exc),
                        stop_reason="acp_prompt_timeout",
                        iteration=iteration,
                    )
                raise
            extracted_files = _extract_multi_file_blocks(response.content)
            # If LLM returns only single block, treat as main.py update
            if not extracted_files:
                single_code = _extract_code_block(response.content)
                if single_code.strip():
                    extracted_files = {"main.py": single_code}
        # R8-2: Merge with best_files to preserve supporting modules
        # (e.g., graphs.py, game.py) that the LLM didn't rewrite
        candidate_files = dict(best_files)
        if extracted_files:
            candidate_files.update(extracted_files)
        # If LLM returned nothing at all, candidate_files == best_files (unchanged)

        # BUG-R6-02: Preserve entry point when LLM strips main() function.
        # The LLM often returns only class/function improvements without the
        # main() entry point, causing the script to exit with no output.
        _new_main = candidate_files.get("main.py", "")
        _old_main = best_files.get("main.py", "")
        if (
            _new_main
            and _old_main
            and "if __name__" not in _new_main
            and "if __name__" in _old_main
        ):
            # Extract the entry-point block from original main.py
            _ep_idx = _old_main.rfind("\ndef main(")
            if _ep_idx == -1:
                _ep_idx = _old_main.rfind("\nif __name__")
            if _ep_idx != -1:
                _entry_block = _old_main[_ep_idx:]
                candidate_files["main.py"] = _new_main.rstrip() + "\n\n" + _entry_block
                logger.info(
                    "Stage 13 iter %d: restored entry point stripped by LLM "
                    "(%d chars appended from original main.py)",
                    iteration,
                    len(_entry_block),
                )

        # Validate main.py
        main_code = candidate_files.get("main.py", "")
        validation = validate_code(main_code)
        issue_text = ""
        repaired = False

        if not validation.ok:
            issue_text = format_issues_for_llm(validation)
            logger.info(
                "Stage 13 iteration %d validation failed: %s",
                iteration,
                validation.summary(),
            )
            _agent_repaired = _try_agent_repair(
                _refine_agent,
                files=candidate_files,
                issues=issue_text,
                workdir=stage_dir / f"agent_repair_v{iteration}",
                timeout_sec=_agent_timeout,
            )
            if _agent_repaired is not None:
                log["cli_agent"]["repair_calls"] += 1
                log["cli_agent"]["session"] = getattr(_agent_repaired, "session_info", None)
                candidate_files.update(_agent_repaired.files)
                validation = validate_code(candidate_files.get("main.py", ""))
                repaired = True
            else:
                irp = _pm.sub_prompt(
                    "iterative_repair",
                    issue_text=issue_text,
                    all_files_ctx=_files_to_context(candidate_files),
                )
                try:
                    repair_response = _chat_with_prompt(llm, irp.system, irp.user)
                except RuntimeError as exc:
                    if "ACP prompt timed out after" in str(exc):
                        logger.warning(
                            "Stage 13: ACP repair prompt timed out during iteration %d; pausing for resume",
                            iteration,
                        )
                        return _pause_refinement(
                            reason=str(exc),
                            stop_reason="acp_prompt_timeout",
                            iteration=iteration,
                        )
                    raise
                candidate_files["main.py"] = _extract_code_block(repair_response.content)
                validation = validate_code(candidate_files["main.py"])
                repaired = True

        # Save version directory
        version_dir = stage_dir / f"experiment_v{iteration}"
        _write_project(version_dir, candidate_files)

        iter_record: dict[str, Any] = {
            "iteration": iteration,
            "version_dir": f"experiment_v{iteration}/",
            "files": list(candidate_files.keys()),
            "validation_ok": validation.ok,
            "validation_summary": validation.summary(),
            "repaired": repaired,
            "metric": None,
            "improved": False,
        }
        if issue_text:
            iter_record["validation_issues"] = issue_text

        metric_val = None  # R6-3: initialize before conditional block
        if validation.ok and config.experiment.mode in ("sandbox", "docker"):
            # P7: Ensure deps for refined code (subprocess sandbox only)
            if config.experiment.mode == "sandbox":
                _refine_code = "\n".join(candidate_files.values())
                _ensure_sandbox_deps(_refine_code, config.experiment.sandbox.python_path)

            sandbox = create_sandbox(
                config.experiment,
                stage_dir / f"refine_sandbox_v{iteration}",
            )
            rerun = sandbox.run_project(
                version_dir,
                timeout_sec=config.experiment.time_budget_sec,
                run_id=stage_dir.name,
            )
            metric_val = _find_metric(rerun.metrics, metric_key)
            # R19-1: Store stdout (capped) so PAIRED lines survive for Stage 14
            _stdout_cap = rerun.stdout[:50000] if rerun.stdout else ""
            iter_record["sandbox"] = {
                "returncode": rerun.returncode,
                "metrics": rerun.metrics,
                "elapsed_sec": rerun.elapsed_sec,
                "timed_out": rerun.timed_out,
                "stderr": rerun.stderr[:2000] if rerun.stderr else "",
                "stdout": _stdout_cap,
            }
            iter_record["metric"] = metric_val

            # BUG-110: Parse ABLATION_CHECK lines from stdout
            if rerun.stdout:
                import re as _re_ablation
                _ablation_checks = _re_ablation.findall(
                    r"ABLATION_CHECK:\s*(\S+)\s+vs\s+(\S+)\s+outputs_differ=(True|False)",
                    rerun.stdout,
                )
                if _ablation_checks:
                    _identical_pairs = [
                        (c1, c2) for c1, c2, diff in _ablation_checks if diff == "False"
                    ]
                    iter_record["ablation_checks"] = [
                        {"cond1": c1, "cond2": c2, "differ": diff == "True"}
                        for c1, c2, diff in _ablation_checks
                    ]
                    if _identical_pairs:
                        _pairs_str = ", ".join(f"{c1} vs {c2}" for c1, c2 in _identical_pairs)
                        logger.warning(
                            "BUG-110: Identical ablation outputs detected: %s. "
                            "Ablation conditions may not be wired correctly.",
                            _pairs_str,
                        )
                        iter_record["ablation_identical"] = True

            # --- Track timeout in refine sandbox ---
            if rerun.timed_out:
                prior_timed_out = True
                timeout_refine_attempts += 1
                logger.warning(
                    "Stage 13 iteration %d: sandbox timed out after %.1fs",
                    iteration,
                    rerun.elapsed_sec,
                )
                # If still no metrics after timeout, use partial stdout metrics
                if not rerun.metrics and rerun.stdout:
                    from researchclaw.experiment.sandbox import parse_metrics as _parse_sb_metrics
                    partial = _parse_sb_metrics(rerun.stdout)
                    if partial:
                        iter_record["sandbox"]["metrics"] = partial
                        metric_val = _find_metric(partial, metric_key)
                        iter_record["metric"] = metric_val
                        logger.info(
                            "Stage 13 iteration %d: recovered %d partial metrics from timeout stdout",
                            iteration,
                            len(partial),
                        )

            # --- Detect runtime issues (NaN/Inf, stderr warnings) ---
            runtime_issues = _detect_runtime_issues(rerun)
            if runtime_issues:
                iter_record["runtime_issues"] = runtime_issues
                logger.info(
                    "Stage 13 iteration %d: runtime issues detected: %s",
                    iteration,
                    runtime_issues[:200],
                )
                # Attempt configured CLI agent first, then LLM repair
                repaired_files: dict[str, str] = {}
                _agent_runtime_fix = _try_agent_repair(
                    _refine_agent,
                    files=candidate_files,
                    issues=runtime_issues,
                    workdir=stage_dir / f"agent_runtime_repair_v{iteration}",
                    timeout_sec=_agent_timeout,
                )
                if _agent_runtime_fix is not None:
                    log["cli_agent"]["repair_calls"] += 1
                    log["cli_agent"]["session"] = getattr(
                        _agent_runtime_fix, "session_info", None)
                    repaired_files = dict(_agent_runtime_fix.files)
                else:
                    rrp = _pm.sub_prompt(
                        "iterative_repair",
                        issue_text=runtime_issues,
                        all_files_ctx=_files_to_context(candidate_files),
                    )
                    try:
                        repair_resp = _chat_with_prompt(llm, rrp.system, rrp.user)
                    except RuntimeError as exc:
                        if "ACP prompt timed out after" in str(exc):
                            logger.warning(
                                "Stage 13: ACP runtime-repair prompt timed out during iteration %d; pausing for resume",
                                iteration,
                            )
                            return _pause_refinement(
                                reason=str(exc),
                                stop_reason="acp_prompt_timeout",
                                iteration=iteration,
                            )
                        raise
                    repaired_files = _extract_multi_file_blocks(repair_resp.content)
                    if not repaired_files:
                        single = _extract_code_block(repair_resp.content)
                        if single.strip():
                            repaired_files = dict(candidate_files)
                            repaired_files["main.py"] = single
                if repaired_files:
                    # BUG-106 fix: merge instead of replace to preserve
                    # supporting modules (trainers.py, utils.py, etc.)
                    merged = dict(candidate_files)
                    merged.update(repaired_files)
                    candidate_files = merged
                    _write_project(version_dir, candidate_files)
                    # Re-run after runtime fix
                    sandbox2 = create_sandbox(
                        config.experiment,
                        stage_dir / f"refine_sandbox_v{iteration}_fix",
                    )
                    rerun2 = sandbox2.run_project(
                        version_dir,
                        timeout_sec=config.experiment.time_budget_sec,
                        run_id=stage_dir.name,
                    )
                    metric_val = _find_metric(rerun2.metrics, metric_key)
                    iter_record["sandbox_after_fix"] = {
                        "returncode": rerun2.returncode,
                        "metrics": rerun2.metrics,
                        "elapsed_sec": rerun2.elapsed_sec,
                        "timed_out": rerun2.timed_out,
                    }
                    iter_record["metric"] = metric_val
                    iter_record["runtime_repaired"] = True

            if metric_val is not None:
                consecutive_no_metrics = 0
                # R6-1: Only count toward no_improve_streak when we have real metrics
                if _is_better(metric_val, best_metric):
                    best_metric = metric_val
                    best_files = dict(candidate_files)
                    best_version = f"experiment_v{iteration}/"
                    iter_record["improved"] = True
                    no_improve_streak = 0
                else:
                    no_improve_streak += 1
            else:
                consecutive_no_metrics += 1
        elif validation.ok and best_version == "experiment/":
            best_files = dict(candidate_files)
            best_version = f"experiment_v{iteration}/"

        # P1: Track metric for saturation detection
        _metrics_history.append(metric_val)

        log["iterations"].append(iter_record)

        if consecutive_no_metrics >= 3:
            log["stop_reason"] = "consecutive_no_metrics"
            logger.warning("Stage 13: Aborting after %d consecutive iterations without metrics", consecutive_no_metrics)
            break

        if no_improve_streak >= 2:
            log["converged"] = True
            log["stop_reason"] = "no_improvement_for_2_iterations"
            logger.info(
                "Stage 13 converged after %d iterations (no improvement streak=%d)",
                iteration,
                no_improve_streak,
            )
            break

    # Write final experiment directory
    final_dir = stage_dir / "experiment_final"
    _write_project(final_dir, best_files)
    # Backward compat: also write experiment_final.py (copy of main.py)
    if "main.py" in best_files:
        (stage_dir / "experiment_final.py").write_text(
            best_files["main.py"], encoding="utf-8"
        )

    log["best_metric"] = best_metric
    log["best_version"] = best_version
    log["final_version"] = "experiment_final/"
    # BUG-110: Aggregate ablation check results across iterations
    _all_ablation_identical = any(
        iter_rec.get("ablation_identical", False)
        for iter_rec in log.get("iterations", [])
        if isinstance(iter_rec, dict)
    )
    if _all_ablation_identical:
        log["ablation_identical_warning"] = True
    _write_refinement_log()

    artifacts = ["refinement_log.json", "experiment_final/"]
    artifacts.extend(
        entry["version_dir"]
        for entry in log["iterations"]
        if isinstance(entry, dict) and isinstance(entry.get("version_dir"), str)
    )
    return StageResult(
        stage=Stage.ITERATIVE_REFINE,
        status=StageStatus.DONE,
        artifacts=tuple(artifacts),
        evidence_refs=tuple(f"stage-13/{a}" for a in artifacts),
    )

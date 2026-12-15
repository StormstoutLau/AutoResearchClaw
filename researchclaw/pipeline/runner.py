from __future__ import annotations

import atexit
import json
import importlib
import logging
import math
import os
import shutil
import tempfile
import threading
import time as _time
from pathlib import Path

from researchclaw.adapters import AdapterBundle
from researchclaw.config import RCConfig
from researchclaw.evolution import (
    EvolutionStore,
    extract_lessons,
    flush_run_lessons,
    record_stage_lesson,
)
from researchclaw.knowledge.base import write_stage_to_kb
from researchclaw.pipeline.stage_snapshot import SNAPSHOT_STAGES, snapshot_stage
from researchclaw.pipeline.executor import StageResult, execute_stage
from researchclaw.pipeline.branches import (
    BRANCH_STAGE_NUMS,
    run_branches,
)
from researchclaw.pipeline.review_backflow import (
    assess_convergence,
    build_revision_plan,
    load_review_panel,
    read_revision_history,
    version_review_round,
    write_revision_history,
    write_revision_plan,
)
from researchclaw.pipeline.stages import (
    DECISION_ROLLBACK,
    MAX_DECISION_PIVOTS,
    NONCRITICAL_STAGES,
    STAGE_SEQUENCE,
    Stage,
    StageStatus,
)
from researchclaw.utils.paths import safe_join


def _utcnow_iso() -> str:
    from datetime import datetime, timezone

    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# G3 M2 (P-078): stages whose repeated no-progress rounds trip the loop guard.
_LOOP_TRACKED_STAGES = frozenset(
    {int(Stage.LITERATURE_COLLECT), int(Stage.LITERATURE_SCREEN)}
)

# P-276: paper stages that append a paper_versions/vNNNN entry when DONE.
_PAPER_VERSION_STAGES = frozenset(
    {
        int(Stage.PAPER_DRAFT),
        int(Stage.PAPER_REVISION),
        int(Stage.QUALITY_GATE),
        int(Stage.EXPORT_PUBLISH),
    }
)


def _resolve_data_origin(run_dir: Path, config: RCConfig | None) -> str:
    """Classify experiment provenance for ``pipeline_summary.data_origin``."""
    try:
        from researchclaw.pipeline._helpers import detect_data_origin

        return detect_data_origin(run_dir, config)
    except Exception:  # noqa: BLE001 - summary must never fail the run
        return "unknown"


def _should_start(stage: Stage, from_stage: Stage, started: bool) -> bool:
    if started:
        return True
    return stage == from_stage


def _retrieval_degraded(run_dir: Path | None) -> bool:
    """Read the Stage 4 degradation marker (A3-5); missing -> False."""
    if run_dir is None:
        return False
    for path in sorted(
        Path(run_dir).glob("stage-04*/retrieval_status.json"), reverse=True
    ):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return False
        return bool(data.get("retrieval_degraded")) if isinstance(data, dict) else False
    return False


def _build_pipeline_summary(
    *,
    run_id: str,
    results: list[StageResult],
    from_stage: Stage,
    run_dir: Path | None = None,
    data_origin: str = "unknown",
) -> dict[str, object]:
    summary: dict[str, object] = {
        "run_id": run_id,
        "stages_executed": len(results),
        "stages_done": sum(1 for item in results if item.status == StageStatus.DONE),
        "stages_paused": sum(
            1 for item in results if item.status == StageStatus.PAUSED
        ),
        "stages_blocked": sum(
            1 for item in results if item.status == StageStatus.BLOCKED_APPROVAL
        ),
        "stages_failed": sum(
            1 for item in results if item.status == StageStatus.FAILED
        ),
        "degraded": any(r.decision == "degraded" for r in results),
        "from_stage": int(from_stage),
        "final_stage": int(results[-1].stage) if results else int(from_stage),
        "final_status": results[-1].status.value if results else "no_stages",
        "generated": _utcnow_iso(),
        "data_origin": data_origin,
        "retrieval_degraded": _retrieval_degraded(run_dir),
        "content_metrics": _collect_content_metrics(run_dir),
    }
    return summary


def _write_pipeline_summary(run_dir: Path, summary: dict[str, object]) -> None:
    from researchclaw.evidence.summary_check import write_summary

    write_summary(run_dir, summary)


def _emit_summary_anchor(
    run_dir: Path, summary: dict[str, object], log: object, owns: bool
) -> None:
    """Append the ``pipeline.summary`` event anchor (M2, top-level execution only).

    Nested PIVOT/REFINE calls reuse the outer event log; anchoring there would
    put two anchors in one execution segment and defeat the D-2 check.
    """
    if log is None or not owns:
        return
    try:
        from researchclaw.tools.invoker import emit_orphan_markers

        emit_orphan_markers(log)
    except Exception:  # noqa: BLE001 - orphan scan must not break the run
        logger.warning("tool orphan scan failed", exc_info=True)
    try:
        from researchclaw.evidence.summary_check import append_summary_event

        append_summary_event(run_dir, summary, log)
    except Exception:  # noqa: BLE001 - anchoring must not break the run
        logger.warning("pipeline.summary anchor append failed", exc_info=True)


def _apply_handback_guard(
    run_dir: Path,
    stage_num: int,
    result: StageResult,
    mandate: object | None,
) -> StageResult:
    """G3 M4/M5: validate a paused/blocked stage handback (A3-8)."""
    if mandate is None or result.status not in (
        StageStatus.PAUSED,
        StageStatus.BLOCKED_APPROVAL,
    ):
        return result
    try:
        from researchclaw.runtime.mandate import (
            HandbackScopeError,
            read_handback,
            validate_handback,
        )

        handback = read_handback(run_dir / f"stage-{stage_num:02d}")
        if handback is not None:
            validate_handback(handback, mandate)  # type: ignore[arg-type]
    except HandbackScopeError as exc:
        logger.error("Stage %s handback out of scope: %s", result.stage.name, exc)
        return StageResult(
            stage=result.stage,
            status=StageStatus.FAILED,
            artifacts=result.artifacts,
            error=str(exc),
            decision="handback_scope",
        )
    except Exception:  # noqa: BLE001 - validation must not break the run
        logger.warning("stage handback validation failed", exc_info=True)
    return result


def _replace_with_retry(tmp_path, target, *, attempts: int = 5,
                        delay: float = 0.05) -> None:
    """Replace a checkpoint/heartbeat file, tolerating transient Windows sharing.

    A concurrent reader (dashboard, soak verifier) can hold the destination
    without FILE_SHARE_DELETE, making ``os.replace`` raise PermissionError.
    A short retry prevents a read-only observer from crashing a stage.
    """
    last: PermissionError | None = None
    for _ in range(attempts):
        try:
            Path(tmp_path).replace(target)
            return
        except PermissionError as exc:
            last = exc
            _time.sleep(delay)
    if last is not None:
        raise last


def _write_checkpoint(
    run_dir: Path, stage: Stage, run_id: str,
    adapters: "AdapterBundle | None" = None,
) -> None:
    """Write checkpoint atomically via temp file + rename to prevent corruption."""
    checkpoint: dict[str, object] = {
        "last_completed_stage": int(stage),
        "last_completed_name": stage.name,
        "run_id": run_id,
        "timestamp": _utcnow_iso(),
    }

    # Embed HITL session data if available
    if adapters is not None:
        hitl_session = getattr(adapters, "hitl", None)
        if hitl_session is not None:
            try:
                checkpoint["hitl"] = hitl_session.hitl_checkpoint_data()
            except Exception:
                pass
    target = run_dir / "checkpoint.json"
    fd, tmp_path = tempfile.mkstemp(dir=run_dir, suffix=".tmp", prefix="checkpoint_")
    os.close(fd)
    try:
        with open(tmp_path, "w", encoding="utf-8") as fh:
            fh.write(json.dumps(checkpoint, indent=2))
        _replace_with_retry(tmp_path, target)
    except BaseException:
        Path(tmp_path).unlink(missing_ok=True)
        raise


def _write_stage_start(run_dir: Path, stage: Stage, run_id: str) -> None:
    """Mark *stage* as in progress so ``--resume`` re-enters it (B-33 L0).

    ``checkpoint.json`` only advanced on stage completion, so a run killed
    mid-stage resumed at the *next* stage and silently skipped the unfinished
    one.  ``in_progress_stage`` closes that hole; ``_write_checkpoint`` clears
    it implicitly by rewriting the file on completion.
    """
    target = run_dir / "checkpoint.json"
    payload: dict[str, object] = {}
    try:
        existing = json.loads(target.read_text(encoding="utf-8"))
        if isinstance(existing, dict):
            payload = existing
    except (OSError, json.JSONDecodeError):
        payload = {}
    payload.setdefault("run_id", run_id)
    payload["in_progress_stage"] = int(stage)
    payload["in_progress_name"] = stage.name
    payload["in_progress_at"] = _utcnow_iso()
    fd, tmp_path = tempfile.mkstemp(dir=run_dir, suffix=".tmp", prefix="checkpoint_")
    os.close(fd)
    try:
        with open(tmp_path, "w", encoding="utf-8") as fh:
            fh.write(json.dumps(payload, indent=2))
        _replace_with_retry(tmp_path, target)
    except BaseException:
        Path(tmp_path).unlink(missing_ok=True)
        raise


def _write_heartbeat(run_dir: Path, stage: Stage, run_id: str) -> None:
    """Write heartbeat file for sentinel watchdog monitoring (atomic, P-027).

    B-31b: the in-stage ``ProgressKeeper`` writes the same file every 30 s;
    this completion write flips ``status`` to ``done`` and keeps ``timestamp``
    for older readers.
    """
    import os

    now = _utcnow_iso()
    heartbeat = {
        "pid": os.getpid(),
        "last_stage": int(stage),
        "last_stage_name": stage.name,
        "stage": int(stage),
        "stage_name": stage.name,
        "status": "done",
        "run_id": run_id,
        "updated_at": now,
        "timestamp": now,
    }
    target = run_dir / "heartbeat.json"
    fd, tmp_path = tempfile.mkstemp(dir=run_dir, suffix=".tmp", prefix="heartbeat_")
    os.close(fd)
    try:
        with open(tmp_path, "w", encoding="utf-8") as fh:
            fh.write(json.dumps(heartbeat, indent=2))
        _replace_with_retry(tmp_path, target)
    except BaseException:
        Path(tmp_path).unlink(missing_ok=True)
        raise


# ---------------------------------------------------------------- runtime G1a
# 事件日志与租约（P-027）。同一 run 的递归 PIVOT/REFINE 复用外层 log，
# 不重复 run.started / 不提前释放租约。
_ACTIVE_EVENT_LOGS: dict[str, object] = {}
_ACTIVE_KEEPERS: dict[str, object] = {}
_LEASE_LOST: set[str] = set()


def _runtime_enabled() -> bool:
    return os.environ.get("ARC_EVENTS_DISABLED", "") != "1"


def _runtime_begin(run_dir: Path, run_id: str, payload: dict) -> tuple[object, object, bool]:
    """返回 (event_log|None, lease|None, owns)。"""
    if not _runtime_enabled():
        return None, None, False
    existing = _ACTIVE_EVENT_LOGS.get(run_id)
    if existing is not None:
        return existing, None, False
    try:
        from researchclaw.runtime.lease import acquire
        from researchclaw.runtime.event_log import EventLog
        from researchclaw.runtime.orphan import reconcile_orphans
        from researchclaw.runtime.ready import write_ready_proof
    except Exception:  # noqa: BLE001 - runtime layer missing is a hard error at import time
        raise
    # P-251 (W5): record a stale lease as orphaned before a new worker tries
    # to take it over.  Reconciliation never rewrites StageStatus.
    try:
        reconcile_orphans(run_dir)
    except Exception:  # noqa: BLE001 - diagnostic only
        logger.debug("orphan reconciliation skipped", exc_info=True)
    lease = acquire(run_dir, ttl=600)
    log = EventLog(run_dir, run_id, fencing=lease.fencing)
    _ACTIVE_EVENT_LOGS[run_id] = log
    # P-251 (W5): a port being open is not a ready proof; the worker writes
    # this only after the lease is held and the runtime is initialized.
    try:
        write_ready_proof(run_dir, stage=0, attempt=1)
    except Exception:  # noqa: BLE001 - ready proof is diagnostic
        logger.debug("ready proof write skipped", exc_info=True)
    # R-3（P-030）：长 Stage 会超过租约 TTL，必须后台续期，否则可被第二写者接管。
    try:
        from researchclaw.runtime.lease import LeaseKeeper
        _ACTIVE_KEEPERS[run_id] = LeaseKeeper(
            run_dir, lease, ttl=600,
            on_lost=lambda: _LEASE_LOST.add(run_id),
        ).start()
    except Exception:  # noqa: BLE001 - keeper is a safety net; log and continue
        logger.warning("lease keeper failed to start", exc_info=True)
    log.append("run.started", payload)
    # U-1（P-027）：未捕获异常时也要释放租约，避免残留到 TTL。
    try:
        import atexit
        atexit.register(_atexit_release, run_dir, lease)
    except Exception:  # noqa: BLE001
        pass
    return log, lease, True


def _atexit_release(run_dir, lease) -> None:
    try:
        from researchclaw.runtime.lease import release
        release(run_dir, lease)
    except Exception:  # noqa: BLE001 - shutdown path must never raise
        pass


def _runtime_end(log, lease, owns: bool, status: str, payload: dict) -> None:
    if log is None or not owns:
        return
    from researchclaw.runtime.lease import release
    keeper = _ACTIVE_KEEPERS.pop(getattr(log, "run_id", ""), None)
    if keeper is not None:
        try:
            keeper.stop()
        except Exception:  # noqa: BLE001
            pass
    try:
        log.append(status, payload)
        log.write_summary()
    finally:
        if lease is not None:
            release(getattr(log, "run_dir"), lease)
        _ACTIVE_EVENT_LOGS.pop(getattr(log, "run_id", ""), None)
        _LEASE_LOST.discard(getattr(log, "run_id", ""))


def _record_attempt(run_dir: Path, stage: Stage, result, started_at: str) -> None:
    """A1-9/A1-11/A1-12：写 attempt 记录，但**不迁移 Stage 状态**。"""
    try:
        from researchclaw.runtime.attempt import (
            AttemptRecord, build_resume_note, list_artifacts,
            next_attempt_number, read_session_telemetry, write_attempt,
        )
        from researchclaw.runtime.exit_codes import classify_results, class_name
    except Exception:  # noqa: BLE001
        return
    try:
        stage_num = int(stage)
        attempt = next_attempt_number(run_dir, stage_num)
        done = result.status == StageStatus.DONE
        artifacts = list_artifacts(run_dir / ("stage-%02d" % stage_num))
        code = classify_results([result])
        # A1-9：会话真值取自本次 stage 自己写下的 CLI 日志，而不是策略推断。
        session_id, resumed = read_session_telemetry(
            run_dir / ("stage-%02d" % stage_num), since=started_at)
        note = "" if done else build_resume_note(
            stage=stage_num, stage_name=stage.name, attempt=attempt,
            last_error=result.error, artifacts=artifacts, exit_code=code)
        write_attempt(run_dir, AttemptRecord(
            stage=stage_num, stage_name=stage.name, attempt=attempt,
            started_at=started_at, ended_at=_utcnow_iso(),
            exit_class=class_name(code), exit_code=code,
            session_id=session_id, context_replayed=not resumed,
            resume_note=note, artifacts=artifacts,
        ))
    except Exception:  # noqa: BLE001 - records are diagnostic, never fatal
        logger.debug("attempt record skipped", exc_info=True)


def _emit(log, event_type: str, payload: dict | None = None,
          *, stage: int | None = None, attempt: int | None = None) -> None:
    if log is None:
        return
    if getattr(log, "run_id", "") in _LEASE_LOST:
        raise RuntimeError("lease lost for run %s — refusing to write events"
                           % getattr(log, "run_id", ""))
    log.append(event_type, payload or {}, stage=stage, attempt=attempt)



def read_checkpoint(run_dir: Path) -> Stage | None:
    """Read checkpoint and return the NEXT stage to execute, or None if no checkpoint.

    B-33 L0: when ``in_progress_stage`` is present, that stage wins — an
    interrupted stage must be re-entered rather than skipped.

    A1-5: when ``checkpoint.json`` is missing or corrupt, rebuild it from the
    event log and persist the recovered payload (``recovered: true``).
    """
    cp_path = run_dir / "checkpoint.json"
    usable = False
    data: dict[str, object] = {}
    if cp_path.exists():
        try:
            data = json.loads(cp_path.read_text(encoding="utf-8"))
            usable = data.get("last_completed_stage") is not None
        except (json.JSONDecodeError, TypeError, ValueError, OSError):
            usable = False
    if not usable:
        data = _recover_checkpoint_from_events(run_dir) or {}
        if not data:
            return None
    in_progress = data.get("in_progress_stage")
    if isinstance(in_progress, int) and not isinstance(in_progress, bool):
        for stage in STAGE_SEQUENCE:
            if int(stage) == in_progress:
                return stage
    try:
        last_num = data.get("last_completed_stage")
        if last_num is None:
            return None
        for i, stage in enumerate(STAGE_SEQUENCE):
            if int(stage) == last_num:
                if i + 1 < len(STAGE_SEQUENCE):
                    return STAGE_SEQUENCE[i + 1]
                return None
        return None
    except (TypeError, ValueError):
        return None


def _recover_checkpoint_from_events(run_dir: Path) -> dict | None:
    """A1-5 recovery path: rebuild checkpoint from ``events.jsonl`` and persist it."""
    events_path = run_dir / "events.jsonl"
    # F-2（P-160）：轮转后 active 可能为空/不存在；只要任一轮转段存在就尝试恢复。
    if not events_path.exists() and not any(run_dir.glob("events.*.jsonl*")):
        return None
    try:
        from researchclaw.runtime.event_log import EventLog, rebuild_checkpoint
        events = EventLog(run_dir, run_dir.name).read_all()
        payload = rebuild_checkpoint(events)
    except Exception:  # noqa: BLE001 - recovery is best effort; fall back to None
        logger.warning("checkpoint recovery from events failed", exc_info=True)
        return None
    if not payload or not payload.get("last_completed_stage"):
        return None
    _write_recovered_checkpoint(run_dir, payload)
    return payload


def _write_recovered_checkpoint(run_dir: Path, payload: dict) -> None:
    target = run_dir / "checkpoint.json"
    fd, tmp_path = tempfile.mkstemp(dir=run_dir, suffix=".tmp", prefix="checkpoint_")
    os.close(fd)
    try:
        with open(tmp_path, "w", encoding="utf-8") as fh:
            fh.write(json.dumps(payload, indent=2))
        _replace_with_retry(tmp_path, target)
    except BaseException:
        Path(tmp_path).unlink(missing_ok=True)
        raise


def resume_from_checkpoint(
    run_dir: Path, default_stage: Stage = Stage.TOPIC_INIT
) -> Stage:
    """Resolve the stage to resume from using checkpoint metadata."""
    next_stage = read_checkpoint(run_dir)
    return next_stage if next_stage is not None else default_stage


def _collect_content_metrics(run_dir: Path | None) -> dict[str, object]:
    """Collect content authenticity metrics from stage outputs."""
    metrics: dict[str, object] = {
        "template_ratio": None,
        "citation_verify_score": None,
        "total_citations": None,
        "verified_citations": None,
        "degraded_sources": [],
    }
    if run_dir is None:
        return metrics

    draft_path = run_dir / "stage-17" / "paper_draft.md"
    if draft_path.exists():
        try:
            quality_module = importlib.import_module("researchclaw.quality")
            compute_template_ratio = quality_module.compute_template_ratio
            text = draft_path.read_text(encoding="utf-8")
            metrics["template_ratio"] = round(compute_template_ratio(text), 4)
        except (
            AttributeError,
            ModuleNotFoundError,
            UnicodeDecodeError,
            OSError,
            ValueError,
            TypeError,
        ):
            pass

    verify_path = run_dir / "stage-23" / "verification_report.json"
    if verify_path.exists():
        try:
            vdata = json.loads(verify_path.read_text(encoding="utf-8"))
            if isinstance(vdata, dict):
                summary = vdata.get("summary", vdata)
                total = summary.get("total", 0) if isinstance(summary, dict) else None
                verified = summary.get("verified", 0) if isinstance(summary, dict) else None
                if isinstance(total, int | float) and isinstance(verified, int | float):
                    total_num = int(total)
                    verified_num = int(verified)
                    metrics["total_citations"] = total_num
                    metrics["verified_citations"] = verified_num
                    if total_num > 0:
                        metrics["citation_verify_score"] = round(
                            verified_num / total_num, 4
                        )
        except (json.JSONDecodeError, OSError, TypeError, ValueError):
            pass

    return metrics


logger = logging.getLogger(__name__)


def _run_experiment_diagnosis(run_dir: Path, config: RCConfig, run_id: str) -> None:
    """Run experiment diagnosis after Stage 14 and save reports.

    Produces:
    - ``run_dir/experiment_diagnosis.json`` — structured diagnosis + quality assessment
    - ``run_dir/repair_prompt.txt`` — repair instructions (if quality is insufficient)
    """
    try:
        from researchclaw.pipeline.experiment_diagnosis import (
            diagnose_experiment,
            assess_experiment_quality,
        )

        # Find the most recent stage-14 experiment_summary.json
        summary_path = None
        for candidate in sorted(run_dir.glob("stage-14*/experiment_summary.json")):
            summary_path = candidate
        if not summary_path or not summary_path.exists():
            return

        summary = json.loads(summary_path.read_text(encoding="utf-8"))

        # Collect stdout/stderr from experiment runs
        # Look in stage-12 (EXPERIMENT_RUN) and stage-13 (ITERATIVE_REFINE), not stage-14
        stdout, stderr = "", ""
        runs_dir = None
        for _candidate_runs in sorted(run_dir.glob("stage-1[23]*/runs"), reverse=True):
            if _candidate_runs.is_dir():
                runs_dir = _candidate_runs
                break
        if runs_dir is None:
            runs_dir = summary_path.parent / "runs"
        if runs_dir.is_dir():
            for run_file in sorted(runs_dir.glob("*.json"))[:5]:
                try:
                    run_data = json.loads(run_file.read_text(encoding="utf-8"))
                    if isinstance(run_data, dict):
                        stdout += run_data.get("stdout", "") + "\n"
                        stderr += run_data.get("stderr", "") + "\n"
                except (json.JSONDecodeError, OSError):
                    continue

        # Load experiment plan from stage-09
        plan = None
        for candidate in sorted(run_dir.glob("stage-09*/exp_plan.yaml")):
            try:
                import yaml as _yaml_diag
                plan = _yaml_diag.safe_load(candidate.read_text(encoding="utf-8"))
            except Exception:
                pass
        if plan is None:
            for candidate in sorted(run_dir.glob("stage-09*/experiment_design.json")):
                try:
                    plan = json.loads(candidate.read_text(encoding="utf-8"))
                except (json.JSONDecodeError, OSError):
                    pass

        # Load refinement log if available
        ref_log = None
        for candidate in sorted(run_dir.glob("stage-13*/refinement_log.json")):
            try:
                ref_log = json.loads(candidate.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError):
                pass

        # B-42 U-4: the Stage 10 blueprint declares how the run stays judgeable
        # (D-5=A landing point: ``blueprint.identifiability``).  A missing
        # declaration leaves the draft undetermined — it never invents a verdict.
        identifiability = None
        for candidate in sorted(run_dir.glob("stage-10*/architecture_spec.json")):
            try:
                blueprint = json.loads(candidate.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError):
                continue
            if isinstance(blueprint, dict) and isinstance(
                blueprint.get("identifiability"), dict,
            ):
                identifiability = blueprint["identifiability"]
                break

        # Run diagnosis
        diag = diagnose_experiment(
            experiment_summary=summary,
            experiment_plan=plan,
            refinement_log=ref_log,
            stdout=stdout.strip(),
            stderr=stderr.strip(),
            identifiability=identifiability,
        )

        # Run quality assessment
        qa = assess_experiment_quality(summary, ref_log)

        # Save diagnosis report
        diag_report = {
            "diagnosis": diag.to_dict(),
            "quality_assessment": {
                "mode": qa.mode.value,
                "sufficient": qa.sufficient,
                "repair_possible": qa.repair_possible,
                "deficiency_types": [d.type.value for d in qa.deficiencies],
            },
            "repair_needed": not qa.sufficient,
            "generated": _utcnow_iso(),
        }
        (run_dir / "experiment_diagnosis.json").write_text(
            json.dumps(diag_report, indent=2), encoding="utf-8"
        )

        if not qa.sufficient:
            # Generate repair prompt for the REFINE loop
            from researchclaw.pipeline.experiment_repair import build_repair_prompt

            code: dict[str, str] = {}
            # Try refined code first, then stage-10 experiment dir, then raw stage-10
            for _glob_pat in (
                "stage-13*/experiment_final/*.py",
                "stage-10*/experiment/*.py",
                "stage-10*/*.py",
            ):
                for candidate in sorted(run_dir.glob(_glob_pat)):
                    try:
                        code[candidate.name] = candidate.read_text(encoding="utf-8")
                    except (OSError, UnicodeDecodeError):
                        pass
                if code:
                    break

            repair_prompt = build_repair_prompt(
                diag, code, time_budget_sec=config.experiment.time_budget_sec
            )
            (run_dir / "repair_prompt.txt").write_text(
                repair_prompt, encoding="utf-8"
            )
            logger.info(
                "[%s] Experiment diagnosis: mode=%s, deficiencies=%d — repair prompt saved",
                run_id, qa.mode.value, len(diag.deficiencies),
            )
            print(
                f"[{run_id}] Experiment diagnosis: {qa.mode.value} "
                f"({len(diag.deficiencies)} issues found, repair needed)"
            )
        else:
            logger.info(
                "[%s] Experiment diagnosis: mode=%s, sufficient=True — quality OK",
                run_id, qa.mode.value,
            )
            print(f"[{run_id}] Experiment diagnosis: {qa.mode.value} — quality OK")

    except Exception as exc:
        logger.warning("Experiment diagnosis failed: %s", exc)


def _run_experiment_repair(run_dir: Path, config: RCConfig, run_id: str) -> None:
    """Execute the experiment repair loop when diagnosis finds quality issues.

    Calls the repair loop from ``experiment_repair.py`` which:
    1. Loads experiment code and diagnosis
    2. Gets fixes from LLM or OpenCode
    3. Re-runs experiment in sandbox
    4. Re-assesses quality
    5. Repeats up to max_cycles
    """
    try:
        from researchclaw.pipeline.experiment_repair import run_repair_loop

        repair_result = run_repair_loop(
            run_dir=run_dir,
            config=config,
            run_id=run_id,
        )

        # Save repair result
        (run_dir / "experiment_repair_result.json").write_text(
            json.dumps(repair_result.to_dict(), indent=2), encoding="utf-8"
        )

        # BUG-186: Promote best experiment summary to stage-14/ so
        # downstream stages (sanitizer, paper_verifier) see it.
        # BUG-198: Only promote if the repair summary is RICHER than
        # the existing stage-14 summary.  The repair loop can produce
        # empty summaries (metrics: {}, 0 conditions) which would
        # overwrite enriched data from the analysis stage.
        if repair_result.best_experiment_summary:
            from researchclaw.pipeline.experiment_repair import (
                _summary_quality_score,
            )

            best_path = run_dir / "stage-14" / "experiment_summary.json"
            existing_score = 0.0
            if best_path.exists():
                try:
                    existing = json.loads(
                        best_path.read_text(encoding="utf-8")
                    )
                    existing_score = _summary_quality_score(existing)
                except (json.JSONDecodeError, OSError):
                    pass

            repair_score = _summary_quality_score(
                repair_result.best_experiment_summary
            )

            if repair_score > existing_score:
                best_path.write_text(
                    json.dumps(
                        repair_result.best_experiment_summary, indent=2
                    ),
                    encoding="utf-8",
                )
                logger.info(
                    "[%s] Promoted repair results to stage-14 "
                    "(score %.1f > %.1f, success=%s)",
                    run_id, repair_score, existing_score,
                    repair_result.success,
                )
            else:
                logger.info(
                    "[%s] Kept existing stage-14 summary (score %.1f >= "
                    "repair score %.1f)",
                    run_id, existing_score, repair_score,
                )

        if repair_result.success:
            # Re-run diagnosis with updated results
            _run_experiment_diagnosis(run_dir, config, run_id)
        else:
            logger.info(
                "[%s] Repair loop completed without reaching full_paper quality "
                "(best mode: %s, %d cycles)",
                run_id, repair_result.final_mode.value, repair_result.total_cycles,
            )

    except Exception as exc:
        logger.warning("[%s] Experiment repair failed: %s", run_id, exc)
        print(f"[{run_id}] Experiment repair failed: {exc}")


def execute_pipeline(
    *,
    run_dir: Path,
    run_id: str,
    config: RCConfig,
    adapters: AdapterBundle,
    from_stage: Stage = Stage.TOPIC_INIT,
    to_stage: Stage | None = None,
    auto_approve_gates: bool = False,
    stop_on_gate: bool = False,
    skip_noncritical: bool = False,
    kb_root: Path | None = None,
    cancel_event: "threading.Event | None" = None,
) -> list[StageResult]:
    """Execute pipeline stages sequentially from *from_stage* to *to_stage* (inclusive)."""

    results: list[StageResult] = []
    # P-347 U-4: a partial results list is visible to this handler, so an
    # abnormal interpreter exit still leaves a run summary and missing lessons.
    _flush_cb = None
    _memory_mode = str(
        getattr(getattr(config, "memory", None), "cross_run_lessons", "project_topic")
    ).lower()
    if _memory_mode != "off":
        def _atexit_flush() -> None:
            try:
                flush_run_lessons(
                    run_dir, results, error="run did not finish cleanly"
                )
            except Exception:  # noqa: BLE001 - exit-time bookkeeping only
                logger.debug("atexit lesson flush failed", exc_info=True)

        _flush_cb = _atexit_flush
        atexit.register(_flush_cb)
    started = False
    # P-274: branch exploration replaces Stage 10-13 when enabled and successful.
    _branches_evaluated = False
    _branches_merged = False
    total_stages = len(STAGE_SEQUENCE)
    _log, _lease, _owns = _runtime_begin(
        run_dir, run_id,
        {"from_stage": int(from_stage),
         "to_stage": int(to_stage) if to_stage is not None else None},
    )

    # G3 M4: the mandate is written once and never mutated (A3-6).
    mandate = None
    try:
        from researchclaw.runtime.mandate import ensure_run_mandate

        mandate = ensure_run_mandate(run_dir, run_id=run_id)
    except Exception:  # noqa: BLE001 - governance writes must not break the run
        logger.warning("run mandate initialisation failed", exc_info=True)

    # P-285 (D-285-1/2): record the deployed code identity once per run and
    # refuse to resume a run produced by a different generator.
    manifest = None
    try:
        from researchclaw.pipeline.repro_manifest import ensure_manifest

        manifest = ensure_manifest(
            run_dir,
            config,
            resume=from_stage != Stage.TOPIC_INIT,
            from_stage=int(from_stage),
        )
    except Exception as exc:  # noqa: BLE001 - identity must never be implicit
        from researchclaw.pipeline.repro_manifest import CodeVersionMismatch

        if isinstance(exc, CodeVersionMismatch):
            raise
        logger.warning("deploy manifest initialisation failed", exc_info=True)

    # P-287: lifecycle hook bus.  Disabled by default; ``emit`` is a no-op
    # and writes nothing when disabled, so behaviour is unchanged.
    hook_bus = None
    try:
        from researchclaw.pipeline.hook_runtime import HookRuntime

        hook_bus = HookRuntime.from_manifest(run_dir, run_id, config, manifest)
        hook_bus.emit(
            "run.start",
            status="running",
            extra={"from_stage": int(from_stage)},
        )
    except Exception:  # noqa: BLE001 - hooks must never break a run
        logger.warning("hook bus initialisation failed", exc_info=True)

    # Force the domain detector to honor a deployed profile (if any) so
    # every stage picks the same adapter.  Safe no-op when empty.
    try:
        from researchclaw.domains.detector import set_forced_profile
        forced = getattr(config.project, "profile", "") or ""
        set_forced_profile(forced)
    except Exception:  # noqa: BLE001
        pass

    # ── Integration hooks: ExperimentMemory, CostTracker ──
    exp_memory = None
    try:
        from researchclaw.memory.experiment_memory import ExperimentMemory
        _mem_dir = run_dir / "experiment_memory"
        _mem_dir.mkdir(parents=True, exist_ok=True)
        exp_memory = ExperimentMemory(store_dir=str(_mem_dir))
    except Exception:
        logger.debug("Experiment memory initialisation skipped")

    cost_budget = getattr(config.experiment.cli_agent, "max_budget_usd", 0.0) or 0.0

    # Cost accounting: idempotent for the same run_id so recursive PIVOT/REFINE
    # calls keep accumulating into the same cost_log.jsonl.
    tracker = None
    try:
        from researchclaw.cost_tracker import get_global_tracker

        tracker = get_global_tracker()
        tracker.begin_run(run_dir=run_dir, run_id=run_id)
    except Exception:  # noqa: BLE001 - accounting is best-effort
        tracker = None
        logger.debug("Cost tracker initialisation skipped")

    for stage in STAGE_SEQUENCE:
        started = _should_start(stage, from_stage, started)
        if not started:
            continue

        # ── Check for cancellation before each stage ──
        if cancel_event is not None and cancel_event.is_set():
            logger.info("[%s] Pipeline cancelled before stage %s", run_id, stage.name)
            print(f"[{run_id}] Pipeline cancelled by user.")
            break

        # P-347 U-2: snapshot the stage directory before a re-entry so the
        # previous attempt stays recoverable (--restore-snapshot).  Best-effort.
        if stage in SNAPSHOT_STAGES:
            _snap_keep = int(
                getattr(config.experiment, "stage10_snapshot_keep", 3) or 0
            )
            if _snap_keep > 0:
                try:
                    _snap = snapshot_stage(
                        run_dir, stage, reason="pre_rerun", keep=_snap_keep
                    )
                    if _snap is not None:
                        logger.info(
                            "[%s] %s snapshotted → v%d (pre_rerun)",
                            run_id, stage.name, _snap.version,
                        )
                except Exception:  # noqa: BLE001 - snapshot must not break a run
                    logger.warning("stage snapshot skipped", exc_info=True)

        stage_num = int(stage)
        prefix = f"[{run_id}] Stage {stage_num:02d}/{total_stages}"
        # B-31a: mirror the stage banner into the logging channel so a
        # configured logger (INFO and below) shows progress on disk.
        logger.info("%s %s — running...", prefix, stage.name)
        print(f"{prefix} {stage.name} — running...")
        _emit(_log, "stage.started", {"name": stage.name}, stage=stage_num)
        stage_start_seq = getattr(_log, "last_seq", None)
        # B-33 L0: record the in-progress stage so a kill mid-stage is resumed
        # here instead of being skipped by the next-stage checkpoint semantics.
        try:
            _write_stage_start(run_dir, stage, run_id)
        except Exception:  # noqa: BLE001 - observability must not break a run
            logger.warning("could not mark stage %s in progress", stage.name)

        # ── Cost budget check ──
        if cost_budget > 0 and tracker is not None:
            if not tracker.check_budget(cost_budget):
                logger.warning(
                    "Cost budget $%.2f exceeded — pausing pipeline", cost_budget
                )
                print(f"{prefix} BUDGET EXCEEDED (${cost_budget:.2f}) — stopping")
                break

        # Attribute subsequent LLM spend to this stage.
        if tracker is not None:
            tracker.set_stage(stage.name)

        # BUG-218: Ensure the best stage-14 experiment data is promoted
        # BEFORE paper writing begins.  Without this, the recursive REFINE
        # path writes the paper using the latest (potentially worse)
        # iteration's data, because the post-recursion promotion at line
        # ~547 runs only after the recursive call—i.e. after the paper
        # has already been written.
        if stage == Stage.PAPER_OUTLINE:
            _promote_best_stage14(run_dir, config)

        # P-274: explore hypothesis branches once, before Stage 10 runs.
        if stage == Stage.CODE_GENERATION and not _branches_evaluated:
            _branches_evaluated = True
            if _branches_already_merged(run_dir):
                _branches_merged = True
            else:
                _branches_merged = _run_branch_exploration(
                    run_dir, run_id, config, adapters, tracker
                )

        t0 = _time.monotonic()
        _stage_started_at = _utcnow_iso()

        # B-31b: keep heartbeat.json fresh while the stage runs; without this
        # the file only changed on DONE and a healthy long stage looked dead.
        progress_keeper = None
        try:
            from researchclaw.runtime.progress import ProgressKeeper

            progress_keeper = ProgressKeeper(
                run_dir, run_id, stage, stage.name,
                stage_dir=run_dir / f"stage-{stage_num:02d}",
            ).start()
        except Exception:  # noqa: BLE001 - observability must not break a run
            logger.warning("progress keeper failed to start", exc_info=True)

        try:
            try:
                if _branches_merged and stage_num in BRANCH_STAGE_NUMS:
                    # P-274: the winning branch already produced this stage.
                    result = StageResult(
                        stage=stage,
                        status=StageStatus.DONE,
                        artifacts=_stage_dir_artifacts(run_dir, stage),
                        decision="branches",
                    )
                else:
                    result = execute_stage(
                        stage,
                        run_dir=run_dir,
                        run_id=run_id,
                        config=config,
                        adapters=adapters,
                        auto_approve_gates=auto_approve_gates,
                        hooks=hook_bus,
                    )
            except Exception as exc:
                if hook_bus is not None:
                    try:
                        hook_bus.emit(
                            "stage.error",
                            stage=stage_num,
                            stage_name=stage.name,
                            status="failed",
                            error=str(exc),
                        )
                    except Exception:  # noqa: BLE001 - never mask the original
                        logger.warning("stage.error hook dispatch failed")
                raise
        finally:
            if progress_keeper is not None:
                try:
                    progress_keeper.stop()
                except Exception:  # noqa: BLE001 - never mask the stage result
                    logger.debug("progress keeper stop failed", exc_info=True)
        elapsed = _time.monotonic() - t0

        # G3 M4: a paused/blocked stage may hand back, but never widen scope (A3-8).
        result = _apply_handback_guard(run_dir, stage_num, result, mandate)

        # ── G3 M2: literature loop guard (FC-1..FC-3) ──
        # Evaluated before the DONE side effects so a paused round neither
        # advances the checkpoint nor registers artifacts.
        if result.status == StageStatus.DONE and stage_num in _LOOP_TRACKED_STAGES:
            try:
                from researchclaw.runtime.stage_events import record_stage_progress

                loop = record_stage_progress(
                    run_dir, stage_num, stage.name, config=config
                )
                if loop.get("action") == "warn":
                    logger.warning(
                        "[%s] Stage %s loop warning: %d identical rounds without progress",
                        run_id, stage.name, loop.get("consecutive", 0),
                    )
                    print(
                        f"{prefix} {stage.name} — LOOP WARNING "
                        f"({loop.get('consecutive')} identical rounds)"
                    )
                elif loop.get("action") == "pause":
                    result = StageResult(
                        stage=stage,
                        status=StageStatus.PAUSED,
                        artifacts=result.artifacts,
                        error="E_LOOP_DETECTED",
                        decision="loop_detected",
                    )
                    print(
                        f"{prefix} {stage.name} — PAUSED — E_LOOP_DETECTED "
                        f"({loop.get('consecutive')} identical rounds)"
                    )
            except Exception:  # noqa: BLE001 - guard must not break the run
                logger.warning(
                    "Stage loop guard failed for %s", stage.name, exc_info=True
                )

        # ── ExperimentSpec: validate results against the Stage 10 spec ──
        # (Stage 10 owns generation; duplicating it here produced an empty
        # stage-09/experiment_spec.md that shadowed the real one.)
        if stage == Stage.RESULT_ANALYSIS and result.status == StageStatus.DONE:
            try:
                from researchclaw.pipeline.experiment_spec import parse_spec, validate_results_against_spec
                spec_path = next(
                    iter(sorted(run_dir.glob("stage-10*/experiment_spec.md"), reverse=True)),
                    None,
                )
                if spec_path is not None and spec_path.is_file():
                    spec = parse_spec(spec_path.read_text(encoding="utf-8"))
                    results_path = run_dir / "results.json"
                    exp_results = {}
                    if results_path.exists():
                        exp_results = json.loads(results_path.read_text(encoding="utf-8"))
                    violations = validate_results_against_spec(spec, exp_results)
                    if violations:
                        logger.warning("Spec violations: %s", violations)
                        (run_dir / f"stage-{int(stage):02d}" / "spec_violations.json").write_text(
                            json.dumps(violations, indent=2), encoding="utf-8"
                        )
            except Exception:
                logger.debug("Experiment spec validation skipped")

        # ── Experiment memory: record outcome after experiment stages ──
        if stage in (Stage.EXPERIMENT_RUN, Stage.ITERATIVE_REFINE) and result.status == StageStatus.DONE and exp_memory:
            try:
                from researchclaw.memory.experiment_memory import ExperimentOutcome
                import time as _time_mod
                results_path = run_dir / "results.json"
                metric_val = 0.0
                if results_path.exists():
                    rdata = json.loads(results_path.read_text(encoding="utf-8"))
                    metric_val = rdata.get(config.experiment.metric_key, 0.0)
                exp_memory.record_outcome(ExperimentOutcome(
                    run_id=run_id, stage=stage.name,
                    hypothesis=config.research.topic, config={},
                    metric_name=config.experiment.metric_key,
                    metric_value=float(metric_val) if metric_val else 0.0,
                    baseline_value=0.0, improvement=0.0,
                    success=result.status == StageStatus.DONE,
                    failure_mode=result.error,
                    packages_used=[], hyperparameters={},
                    timestamp=_time_mod.time(), duration_sec=elapsed,
                ))
            except Exception:
                logger.debug("Experiment memory recording skipped")

        if result.status == StageStatus.DONE:
            arts = ", ".join(result.artifacts) if result.artifacts else "none"
            if result.decision == "degraded":
                logger.info(
                    "%s %s — DEGRADED (%.1fs) → %s",
                    prefix, stage.name, elapsed, arts,
                )
                print(
                    f"{prefix} {stage.name} — DEGRADED ({elapsed:.1f}s) "
                    f"— continuing with sanitization → {arts}"
                )
            else:
                logger.info(
                    "%s %s — done (%.1fs) → %s",
                    prefix, stage.name, elapsed, arts,
                )
                print(f"{prefix} {stage.name} — done ({elapsed:.1f}s) → {arts}")
        elif result.status == StageStatus.FAILED:
            err = result.error or "unknown error"
            logger.error(
                "%s %s — FAILED (%.1fs) — %s",
                prefix, stage.name, elapsed, err,
            )
            print(f"{prefix} {stage.name} — FAILED ({elapsed:.1f}s) — {err}")
            # P-306 (B-1): a failed or aborted stage must still leave a lesson.
            try:
                record_stage_lesson(
                    run_dir,
                    stage_num=int(stage),
                    status="failed",
                    error=str(err),
                    repair_action="stage_failed",
                )
            except Exception:  # never let bookkeeping fail the pipeline
                logger.debug("lesson recording failed", exc_info=True)
        elif result.status == StageStatus.BLOCKED_APPROVAL:
            print(f"{prefix} {stage.name} — blocked (awaiting approval)")
            try:
                record_stage_lesson(
                    run_dir,
                    stage_num=int(stage),
                    status="blocked",
                    error=str(result.error or "blocked awaiting approval"),
                    repair_action="await_approval",
                )
            except Exception:
                logger.debug("lesson recording failed", exc_info=True)
        elif result.status == StageStatus.PAUSED:
            err = result.error or "paused"
            print(f"{prefix} {stage.name} -- PAUSED ({elapsed:.1f}s) -- {err}")
        results.append(result)

        if kb_root is not None and result.status == StageStatus.DONE:
            try:
                stage_dir = run_dir / f"stage-{int(stage):02d}"
                write_stage_to_kb(
                    kb_root,
                    stage_id=int(stage),
                    stage_name=stage.name.lower(),
                    run_id=run_id,
                    artifacts=list(result.artifacts),
                    stage_dir=stage_dir,
                    backend=config.knowledge_base.backend,
                    topic=config.research.topic,
                )
            except Exception:  # noqa: BLE001
                pass

        if result.status == StageStatus.DONE:
            lineage_policy = "warn"
            try:
                from researchclaw.evidence.lineage import normalize_policy

                lineage_policy = normalize_policy(
                    getattr(getattr(config, "lineage", None), "policy", "warn")
                )
            except Exception:  # noqa: BLE001 - default stays warn
                pass
            try:
                from researchclaw.runtime.attempt import next_attempt_number

                lineage_attempt = next_attempt_number(run_dir, stage_num)
            except Exception:  # noqa: BLE001 - attempt is diagnostic
                lineage_attempt = 1
            lineage_ok = True
            try:
                from researchclaw.evidence.lineage import register_stage_lineage

                lineage_report = register_stage_lineage(
                    run_dir,
                    run_id=run_id,
                    stage=stage_num,
                    stage_name=stage.name,
                    artifacts=result.artifacts,
                    attempt=lineage_attempt,
                    policy=lineage_policy,
                    event_seq_start=stage_start_seq,
                    event_seq_end=getattr(_log, "last_seq", None),
                )
                lineage_ok = bool(lineage_report.get("ok", True))
            except Exception:  # noqa: BLE001 - registration must not break the run
                logger.warning(
                    "Stage lineage registration failed for %s",
                    stage.name,
                    exc_info=True,
                )
            if not lineage_ok and lineage_policy == "strict":
                # D-277-7: strict policy turns a lineage failure into a block.
                result = StageResult(
                    stage=stage,
                    status=StageStatus.FAILED,
                    artifacts=result.artifacts,
                    error="E_ARTIFACT_REGISTER",
                    decision="artifact_register",
                )
                print(
                    f"{prefix} {stage.name} — FAILED — E_ARTIFACT_REGISTER "
                    "(lineage.strict)"
                )
            else:
                if stage_num in _PAPER_VERSION_STAGES:
                    try:
                        from researchclaw.pipeline.paper_versions import (
                            register_after_stage,
                        )

                        register_after_stage(run_dir, stage)
                    except Exception:  # noqa: BLE001 - versioning is advisory
                        logger.warning(
                            "P-276 paper version registration failed for %s",
                            stage.name,
                            exc_info=True,
                        )
                _write_checkpoint(run_dir, stage, run_id, adapters=adapters)
                _emit(_log, "stage.completed",
                      {"name": stage.name, "artifacts": len(result.artifacts or ())},
                      stage=stage_num)
        else:
            _emit(_log, "stage.failed",
                  {"name": stage.name, "status": str(result.status),
                   "error": (result.error or "")[:500]},
                  stage=stage_num)
        _record_attempt(run_dir, stage, result, _stage_started_at)
        # P-285 (D-285-3): one verdict per finished stage, aggregating gates,
        # attempts, accepted/rejected files, root cause and cost.
        try:
            from researchclaw.pipeline.stage_verdict import write_stage_verdict

            write_stage_verdict(
                run_dir, stage, result, elapsed_sec=elapsed,
            )
        except Exception:  # noqa: BLE001 - diagnosis must not break a run
            logger.warning("stage verdict write failed for %s", stage.name)

        # P-287: gate + post-stage lifecycle records (no-op when disabled).
        if hook_bus is not None:
            try:
                hook_bus.emit_gate_decisions(
                    run_dir / f"stage-{stage_num:02d}",
                    stage=stage_num,
                    stage_name=stage.name,
                )
                hook_bus.emit(
                    "stage.post",
                    stage=stage_num,
                    stage_name=stage.name,
                    status=str(getattr(result.status, "value", result.status)),
                    exit_class=str(getattr(result, "exit_class", "") or ""),
                    error=str(result.error or ""),
                    artifacts=list(result.artifacts or ()),
                    extra={
                        "decision": str(result.decision or ""),
                        "elapsed_sec": round(elapsed, 3),
                    },
                )
            except Exception:  # noqa: BLE001 - hooks must never break a run
                logger.warning("stage.post hook dispatch failed", exc_info=True)

        # ── Stop after to_stage if specified ──
        if to_stage is not None and stage == to_stage:
            logger.info("[%s] Reached --to-stage %s, stopping.", run_id, stage.name)
            print(f"[{run_id}] Reached --to-stage {stage.name}, stopping pipeline.")
            break

        # --- Experiment diagnosis + repair after Stage 14 (result_analysis) ---
        if (
            stage == Stage.RESULT_ANALYSIS
            and result.status == StageStatus.DONE
            and config.experiment.repair.enabled
            # Agent-based sandboxes (collider_agent / biology_agent / stat_agent)
            # write a canonical results.json atomically in stage 12.  Stage-14
            # repair would just iterate on python source files that the agent
            # never executed, then call sandbox.run_project() — which for agent
            # sandboxes redundantly re-spawns the whole agent.  Skip the
            # python-code repair loop entirely; the proceed-or-reject decision
            # belongs in stage 15 RESEARCH_DECISION.
            and config.experiment.mode not in ("collider_agent", "biology_agent", "stat_agent")
        ):
            _run_experiment_diagnosis(run_dir, config, run_id)

            # Check if repair loop should run
            _diag_path = run_dir / "experiment_diagnosis.json"
            if _diag_path.exists():
                try:
                    _diag_data = json.loads(_diag_path.read_text(encoding="utf-8"))
                    if _diag_data.get("repair_needed"):
                        _run_experiment_repair(run_dir, config, run_id)
                except (json.JSONDecodeError, OSError):
                    pass

        # --- Heartbeat for sentinel watchdog ---
        if result.status == StageStatus.DONE:
            _write_heartbeat(run_dir, stage, run_id)

        # --- P-273: review-driven controlled backflow ---
        if stage == Stage.PEER_REVIEW and result.status == StageStatus.DONE:
            backflow_plan = _plan_review_backflow(run_dir, config) or {}
            rollback = backflow_plan.get("rollback") or {}
            if rollback.get("allowed") and rollback.get("target_stage") is not None:
                target = Stage(int(rollback["target_stage"]))
                round_no = int(backflow_plan.get("round") or 1)
                version_review_round(run_dir, round_no)
                logger.info(
                    "P-273 backflow round %d: rolling back to %s",
                    round_no,
                    target.name,
                )
                print(
                    f"[{run_id}] Review backflow round {round_no}: "
                    f"rollback to {target.name}"
                )
                backflow_results = execute_pipeline(
                    run_dir=run_dir,
                    run_id=run_id,
                    config=config,
                    adapters=adapters,
                    from_stage=target,
                    auto_approve_gates=auto_approve_gates,
                    stop_on_gate=stop_on_gate,
                    skip_noncritical=skip_noncritical,
                    kb_root=kb_root,
                    cancel_event=cancel_event,
                )
                results.extend(backflow_results)
                break

        # --- PIVOT/REFINE decision handling ---
        if (
            stage == Stage.RESEARCH_DECISION
            and result.status == StageStatus.DONE
            and result.decision in DECISION_ROLLBACK
        ):
            pivot_count = _read_pivot_count(run_dir)
            # R6-4: Skip REFINE if experiment metrics are empty for consecutive cycles
            if pivot_count > 0 and _consecutive_empty_metrics(run_dir, pivot_count):
                logger.warning(
                    "Consecutive REFINE cycles produced empty metrics — forcing PROCEED"
                )
                print(
                    f"[{run_id}] Consecutive empty metrics across REFINE cycles — forcing PROCEED"
                )
                # BUG-211: Promote best stage-14 before proceeding with
                # empty data — an earlier iteration may have real metrics.
                _promote_best_stage14(run_dir, config)
            elif pivot_count < MAX_DECISION_PIVOTS:
                rollback_target = DECISION_ROLLBACK[result.decision]
                # Agent-based modes: REFINE means re-run the agent atomically.
                # Stage 13 ITERATIVE_REFINE is a no-op for these modes (it
                # would refine python files the agent never executed), so
                # routing REFINE there wastes a pipeline cycle.  Send REFINE
                # straight back to EXPERIMENT_RUN so the sandbox re-spawns
                # claude with the REPAIR_PROMPT.md the requirements gate
                # just wrote.
                if (
                    config.experiment.mode in ("collider_agent", "biology_agent", "stat_agent")
                    and result.decision == "refine"
                ):
                    rollback_target = Stage.EXPERIMENT_RUN
                _record_decision_history(
                    run_dir, result.decision, rollback_target, pivot_count + 1
                )
                logger.info(
                    "Decision %s: rolling back to %s (attempt %d/%d)",
                    result.decision.upper(),
                    rollback_target.name,
                    pivot_count + 1,
                    MAX_DECISION_PIVOTS,
                )
                print(
                    f"[{run_id}] Decision: {result.decision.upper()} → "
                    f"rollback to {rollback_target.name} "
                    f"(attempt {pivot_count + 1}/{MAX_DECISION_PIVOTS})"
                )
                # Version existing stage directories before overwriting.
                # Agent-mode REFINE preserves the stage-12 workspace via
                # incremental snapshot (copytree, not rename) so the
                # rerunning sandbox can read prior model files / CSVs / KO
                # tables instead of starting from a blank workspace.  This
                # is what makes the requirements-gate retry usefully
                # incremental rather than just a stochastic resample.
                _agent_refine = (
                    config.experiment.mode in ("collider_agent", "biology_agent", "stat_agent")
                    and result.decision == "refine"
                )
                _version_rollback_stages(
                    run_dir, rollback_target, pivot_count + 1,
                    incremental=_agent_refine,
                )
                # Recurse from rollback target
                pivot_results = execute_pipeline(
                    run_dir=run_dir,
                    run_id=run_id,
                    config=config,
                    adapters=adapters,
                    from_stage=rollback_target,
                    auto_approve_gates=auto_approve_gates,
                    stop_on_gate=stop_on_gate,
                    skip_noncritical=skip_noncritical,
                    kb_root=kb_root,
                    cancel_event=cancel_event,
                )
                results.extend(pivot_results)
                # BUG-211: Promote best stage-14 after REFINE completes so
                # downstream stages use the best data, not just the latest.
                _promote_best_stage14(run_dir, config)
                break  # Exit current loop; recursive call handles the rest
            else:
                # Quality gate: check if experiment results are actually usable
                _quality_ok, _quality_msg = _check_experiment_quality(
                    run_dir, pivot_count
                )
                if not _quality_ok:
                    logger.warning(
                        "Max pivot attempts (%d) reached — forcing PROCEED "
                        "with quality warning: %s",
                        MAX_DECISION_PIVOTS,
                        _quality_msg,
                    )
                    print(
                        f"[{run_id}] QUALITY WARNING: {_quality_msg}"
                    )
                    # Write quality warning to run directory
                    _qw_path = run_dir / "quality_warning.txt"
                    _qw_path.write_text(
                        f"Max pivots ({MAX_DECISION_PIVOTS}) reached.\n"
                        f"Quality gate failed: {_quality_msg}\n"
                        f"Paper will be written but may have significant issues.\n",
                        encoding="utf-8",
                    )
                else:
                    logger.warning(
                        "Max pivot attempts (%d) reached — forcing PROCEED",
                        MAX_DECISION_PIVOTS,
                    )
                print(
                    f"[{run_id}] Max pivot attempts reached — forcing PROCEED"
                )

                # BUG-205: After forced PROCEED, promote the BEST stage-14
                # experiment summary across all REFINE iterations.
                _promote_best_stage14(run_dir, config)

        # --- HITL: Handle abort decision ---
        if result.decision == "abort":
            logger.info("[%s] Pipeline aborted by user at stage %s", run_id, stage.name)
            print(f"[{run_id}] Pipeline aborted by user at {stage.name}")
            break

        if result.status == StageStatus.FAILED:
            if skip_noncritical and stage in NONCRITICAL_STAGES:
                logger.warning("Noncritical stage %s failed - skipping", stage.name)
            else:
                break

        if result.status == StageStatus.PAUSED:
            logger.warning(
                "[%s] Pipeline paused at %s: %s",
                run_id,
                stage.name,
                result.error or result.decision,
            )
            break

        # --- HITL: Handle rejected stage (from HITL review) ---
        if result.status == StageStatus.REJECTED:
            logger.info(
                "[%s] Stage %s rejected by reviewer — pipeline stopped",
                run_id, stage.name,
            )
            print(f"[{run_id}] Stage {stage.name} rejected — pipeline stopped")
            break

        if result.status == StageStatus.BLOCKED_APPROVAL and stop_on_gate:
            break

    summary = _build_pipeline_summary(
        run_id=run_id,
        results=results,
        from_stage=from_stage,
        run_dir=run_dir,
        data_origin=_resolve_data_origin(run_dir, config),
    )
    _write_pipeline_summary(run_dir, summary)
    _emit_summary_anchor(run_dir, summary, _log, _owns)

    # --- Runtime event closure (P-027): run.completed / run.failed ---
    _final_status = "run.completed"
    _final_reason = ""
    if not results:
        _final_status, _final_reason = "run.failed", "no_stages"
    elif results[-1].status != StageStatus.DONE:
        _final_status = "run.failed"
        _final_reason = str(results[-1].status)
    _runtime_end(_log, _lease, _owns, _final_status, {
        "stages_run": len(results),
        "last_stage": int(results[-1].stage) if results else 0,
        "reason": _final_reason,
    })

    # --- Evolution: extract and store lessons ---
    lessons: list[object] = []
    try:
        lessons = extract_lessons(results, run_id=run_id, run_dir=run_dir)
        if lessons:
            store = EvolutionStore(run_dir / "evolution")
            store.append_many(lessons)
            logger.info("Extracted %d lessons from pipeline run", len(lessons))
    except Exception:  # noqa: BLE001
        logger.warning("Evolution lesson extraction failed (non-blocking)")

    # --- MetaClaw bridge: convert high-severity lessons to skills ---
    try:
        _metaclaw_post_pipeline(config, results, lessons, run_id, run_dir)
    except Exception:  # noqa: BLE001
        logger.warning("MetaClaw post-pipeline hook failed (non-blocking)")

    # --- Package deliverables into a single folder ---
    try:
        deliverables_dir = _package_deliverables(run_dir, run_id, config)
        if deliverables_dir is not None:
            print(f"[{run_id}] Deliverables packaged → {deliverables_dir}")
    except Exception:  # noqa: BLE001
        logger.warning("Deliverables packaging failed (non-blocking)")

    # --- HITL: Finalize session state ---
    try:
        hitl_session = getattr(adapters, "hitl", None)
        if hitl_session is not None:
            has_abort = any(
                r.decision == "abort" for r in results
            )
            has_failure = any(
                r.status == StageStatus.FAILED for r in results
            )
            if has_abort:
                hitl_session.abort()
            elif has_failure:
                hitl_session.abort()
            else:
                hitl_session.complete()
    except Exception:  # noqa: BLE001
        logger.debug("HITL session finalization failed (non-blocking)")

    # P-287: close the lifecycle record (no-op when hooks are disabled).
    if hook_bus is not None:
        try:
            hook_bus.emit(
                "run.end",
                status=_final_status,
                error=_final_reason,
                extra={"stages_run": len(results)},
            )
        except Exception:  # noqa: BLE001 - hooks must never break a run
            logger.warning("run.end hook dispatch failed", exc_info=True)

    if _flush_cb is not None:
        try:
            atexit.unregister(_flush_cb)
        except Exception:  # noqa: BLE001
            logger.debug("atexit flush unregister failed", exc_info=True)
    try:
        flush_run_lessons(run_dir, results)
    except Exception:  # noqa: BLE001 - bookkeeping must not break a run
        logger.warning("run lesson flush failed", exc_info=True)

    return results


def _package_deliverables(
    run_dir: Path,
    run_id: str,
    config: RCConfig,
) -> Path | None:
    """Collect all final user-facing deliverables into a single ``deliverables/`` folder.

    Returns the deliverables directory path, or None if nothing was packaged.

    Packaged artifacts (best-available version selected automatically):
    - paper_final.md          — Final paper (Markdown)
    - paper.tex               — Conference-ready LaTeX
    - references.bib          — BibTeX bibliography
    - code/                   — Experiment code package
    - verification_report.json — Citation verification report (if available)
    """
    dest = run_dir / "deliverables"
    dest.mkdir(parents=True, exist_ok=True)

    packaged: list[str] = []

    # --- 0. Resolve effective conference template ---
    # Mirrors the stage-22 domain-aware override: when the topic belongs to a
    # non-ML domain (hep_ph, etc.) and the user has left the default
    # neurips_2025, swap in the domain's preferred physics template so the
    # bundled .sty, regenerated .tex, and manifest are all consistent.
    effective_conf = config.export.target_conference
    try:
        from researchclaw.domains.detector import detect_domain as _dd_detect
        from researchclaw.domains.prompt_adapter import get_adapter as _dd_adapter

        _dd_dom = _dd_detect(topic=config.research.topic)
        _dd_blocks = _dd_adapter(_dd_dom).get_export_publish_blocks(
            {"topic": config.research.topic}
        )
        _pref_tpl = (_dd_blocks.preferred_template or "").strip()
        if _pref_tpl and effective_conf == "neurips_2025":
            effective_conf = _pref_tpl
            logger.info(
                "Deliverables: domain=%s — overriding target_conference "
                "'neurips_2025' → '%s'.",
                getattr(_dd_dom, "domain_id", "?"),
                effective_conf,
            )
    except Exception:  # noqa: BLE001
        logger.debug("Deliverables: domain-aware template override skipped")

    # --- 1. Final paper (Markdown) ---
    # Prefer verified version (stage 23) over base version (stage 22)
    paper_md = None
    for candidate in [
        run_dir / "stage-23" / "paper_final_verified.md",
        run_dir / "stage-22" / "paper_final.md",
    ]:
        if candidate.exists() and candidate.stat().st_size > 0:
            paper_md = candidate
            break
    if paper_md is not None:
        shutil.copy2(paper_md, dest / "paper_final.md")
        packaged.append("paper_final.md")

    # --- 2. LaTeX paper ---
    # BUG-183: Stage 22's paper.tex has been sanitized (fabricated numbers
    # replaced with ---).  Regenerating from Markdown would undo this because
    # the Markdown was never sanitized.  Prefer Stage-22 paper.tex when a
    # sanitization report exists.  Only regenerate from verified Markdown if
    # no sanitization was performed (i.e., the run was clean).
    tex_regenerated = False
    _sanitization_report = run_dir / "stage-22" / "sanitization_report.json"
    _was_sanitized = _sanitization_report.exists()
    verified_md = run_dir / "stage-23" / "paper_final_verified.md"
    if (
        not _was_sanitized
        and paper_md is not None
        and paper_md == verified_md
        and verified_md.exists()
        and verified_md.stat().st_size > 0
    ):
        try:
            from researchclaw.templates import get_template, markdown_to_latex
            from researchclaw.pipeline.executor import _extract_paper_title

            tpl = get_template(effective_conf)
            v_text = verified_md.read_text(encoding="utf-8")
            tex_content = markdown_to_latex(
                v_text,
                tpl,
                title=_extract_paper_title(v_text),
                authors=config.export.authors,
                bib_file=config.export.bib_file,
            )
            # IMP-17: Quality check — ensure regenerated LaTeX has
            # proper structure (abstract, multiple sections)
            _has_abstract = (
                "\\begin{abstract}" in tex_content
                and tex_content.split("\\begin{abstract}")[1]
                .split("\\end{abstract}")[0]
                .strip()
            )
            _section_count = tex_content.count("\\section{")
            if _has_abstract and _section_count >= 3:
                (dest / "paper.tex").write_text(tex_content, encoding="utf-8")
                packaged.append("paper.tex")
                tex_regenerated = True
                logger.info(
                    "Deliverables: regenerated paper.tex from verified markdown"
                )
            else:
                logger.warning(
                    "Regenerated paper.tex has poor structure "
                    "(abstract=%s, sections=%d) — using Stage 22 version",
                    bool(_has_abstract),
                    _section_count,
                )
        except Exception:  # noqa: BLE001
            logger.debug("paper.tex regeneration from verified md failed")
    elif _was_sanitized:
        logger.info(
            "Deliverables: using Stage 22 paper.tex (sanitized) — "
            "skipping markdown regeneration to preserve sanitization"
        )

    if not tex_regenerated:
        tex_src = run_dir / "stage-22" / "paper.tex"
        if tex_src.exists() and tex_src.stat().st_size > 0:
            shutil.copy2(tex_src, dest / "paper.tex")
            packaged.append("paper.tex")

    # --- 3. References (BibTeX) ---
    # Prefer verified bib (stage 23) over base bib (stage 22)
    bib_src = None
    for candidate in [
        run_dir / "stage-23" / "references_verified.bib",
        run_dir / "stage-22" / "references.bib",
    ]:
        if candidate.exists() and candidate.stat().st_size > 0:
            bib_src = candidate
            break
    if bib_src is not None:
        shutil.copy2(bib_src, dest / "references.bib")
        packaged.append("references.bib")

    # --- 4. Experiment code package ---
    code_src = run_dir / "stage-22" / "code"
    if code_src.is_dir():
        code_dest = dest / "code"
        if code_dest.exists():
            shutil.rmtree(code_dest)
        shutil.copytree(code_src, code_dest)
        packaged.append("code/")

    # --- 5. Verification report (optional) ---
    verify_src = run_dir / "stage-23" / "verification_report.json"
    if verify_src.exists() and verify_src.stat().st_size > 0:
        shutil.copy2(verify_src, dest / "verification_report.json")
        packaged.append("verification_report.json")

    # --- 5b. Sanitization report (degraded mode) ---
    san_src = run_dir / "stage-22" / "sanitization_report.json"
    if san_src.exists() and san_src.stat().st_size > 0:
        shutil.copy2(san_src, dest / "sanitization_report.json")
        packaged.append("sanitization_report.json")

    # --- 6. Charts (optional) ---
    charts_src = run_dir / "stage-22" / "charts"
    if charts_src.is_dir() and any(charts_src.iterdir()):
        charts_dest = dest / "charts"
        if charts_dest.exists():
            shutil.rmtree(charts_dest)
        shutil.copytree(charts_src, charts_dest)
        packaged.append("charts/")

    # --- 7. Conference style files (.sty, .bst) ---
    try:
        from researchclaw.templates import get_template

        tpl = get_template(effective_conf)
        style_files = tpl.get_style_files()
        for sf in style_files:
            shutil.copy2(sf, safe_join(dest, sf.name))
            packaged.append(sf.name)
        if style_files:
            logger.info(
                "Deliverables: bundled %d style files for %s",
                len(style_files),
                tpl.display_name,
            )
    except Exception:  # noqa: BLE001
        logger.debug("Style file bundling skipped (template lookup failed)")

    # --- 8. Verify & repair cite key coverage (IMP-12 + IMP-14) ---
    tex_path = dest / "paper.tex"
    bib_path = dest / "references.bib"
    if tex_path.exists() and bib_path.exists():
        try:
            tex_text = tex_path.read_text(encoding="utf-8")
            bib_text = bib_path.read_text(encoding="utf-8")
            import re as _re

            # IMP-15: Deduplicate .bib entries
            _seen_bib_keys: set[str] = set()
            _deduped_entries: list[str] = []
            for _bm in _re.finditer(
                r"(@\w+\{([^,]+),.*?\n\})", bib_text, _re.DOTALL
            ):
                _bkey = _bm.group(2).strip()
                if _bkey not in _seen_bib_keys:
                    _seen_bib_keys.add(_bkey)
                    _deduped_entries.append(_bm.group(1))
            if len(_deduped_entries) < len(
                list(_re.finditer(r"@\w+\{", bib_text))
            ):
                bib_text = "\n\n".join(_deduped_entries) + "\n"
                bib_path.write_text(bib_text, encoding="utf-8")
                logger.info(
                    "Deliverables: deduplicated .bib → %d entries",
                    len(_deduped_entries),
                )

            # Collect all cite keys from \cite{key1, key2}
            all_cite_keys: set[str] = set()
            for cm in _re.finditer(r"\\cite\{([^}]+)\}", tex_text):
                all_cite_keys.update(k.strip() for k in cm.group(1).split(","))
            bib_keys = set(_re.findall(r"@\w+\{([^,]+),", bib_text))
            missing = all_cite_keys - bib_keys

            # IMP-14: Strip orphaned \cite{key} from paper.tex
            if missing:
                logger.warning(
                    "Deliverables: stripping %d orphaned cite keys from "
                    "paper.tex: %s",
                    len(missing),
                    sorted(missing)[:10],
                )

                def _filter_cite(m: _re.Match[str]) -> str:
                    keys = [k.strip() for k in m.group(1).split(",")]
                    kept = [k for k in keys if k not in missing]
                    if not kept:
                        return ""
                    return "\\cite{" + ", ".join(kept) + "}"

                tex_text = _re.sub(r"\\cite\{([^}]+)\}", _filter_cite, tex_text)
                # Clean up whitespace artifacts: double spaces, space before period
                tex_text = _re.sub(r"  +", " ", tex_text)
                tex_text = _re.sub(r" ([.,;:)])", r"\1", tex_text)
                tex_path.write_text(tex_text, encoding="utf-8")
                logger.info(
                    "Deliverables: paper.tex repaired — all remaining cite "
                    "keys verified"
                )

                # IMP-14b: Also strip orphan cites from paper_final.md so the
                # markdown deliverable stays consistent with references.bib.
                # The .md uses [key1, key2] markdown-style citations rather
                # than \cite{...}; we conservatively only touch brackets whose
                # entire content matches a comma-separated list of cite-key-
                # shaped tokens (lowercase-author + 4-digit-year + suffix), so
                # markdown links like [text](url) and other brackets are left
                # untouched.
                md_path = dest / "paper_final.md"
                if md_path.exists():
                    md_text = md_path.read_text(encoding="utf-8")
                    _MD_CITE_KEY_RE = _re.compile(
                        r"^[a-z][a-z]+\d{4}[a-z][a-z0-9]*$"
                    )

                    def _is_md_citation_block(content: str) -> bool:
                        keys = [k.strip() for k in content.split(",")]
                        keys = [k for k in keys if k]
                        return bool(keys) and all(
                            _MD_CITE_KEY_RE.match(k) for k in keys
                        )

                    def _filter_md_cite(m: _re.Match[str]) -> str:
                        content = m.group(1)
                        if not _is_md_citation_block(content):
                            return m.group(0)  # not a citation block — leave it
                        keys = [k.strip() for k in content.split(",")]
                        kept = [k for k in keys if k not in missing]
                        if not kept:
                            return ""
                        return "[" + ", ".join(kept) + "]"

                    new_md = _re.sub(
                        r"\[([^\[\]]+)\]", _filter_md_cite, md_text
                    )
                    if new_md != md_text:
                        new_md = _re.sub(r"  +", " ", new_md)
                        new_md = _re.sub(r" ([.,;:)])", r"\1", new_md)
                        md_path.write_text(new_md, encoding="utf-8")
                        logger.info(
                            "Deliverables: paper_final.md repaired — orphan "
                            "cite keys removed (mirroring paper.tex)"
                        )
            else:
                logger.info(
                    "Deliverables: all %d cite keys verified in references.bib",
                    len(all_cite_keys),
                )
        except Exception:  # noqa: BLE001
            logger.debug("Cite key verification/repair skipped")

    # --- 9. IMP-18: Compile LaTeX to verify paper.tex ---
    if tex_path.exists() and bib_path.exists():
        try:
            from researchclaw.templates.compiler import compile_latex

            compile_result = compile_latex(tex_path, max_attempts=3, timeout=120)
            if compile_result.success:
                logger.info("IMP-18: paper.tex compiles successfully")
                # Keep the generated PDF
                pdf_path = dest / tex_path.stem
                pdf_file = dest / (tex_path.stem + ".pdf")
                if pdf_file.exists():
                    packaged.append(f"{tex_path.stem}.pdf")
            else:
                logger.warning(
                    "IMP-18: paper.tex compilation failed after %d attempts: %s",
                    compile_result.attempts,
                    compile_result.errors[:3],
                )
            if compile_result.fixes_applied:
                logger.info(
                    "IMP-18: Applied %d auto-fixes: %s",
                    len(compile_result.fixes_applied),
                    compile_result.fixes_applied,
                )
        except Exception:  # noqa: BLE001
            logger.debug("IMP-18: LaTeX compilation skipped (non-blocking)")

    if not packaged:
        # Nothing to package — remove empty dir
        dest.rmdir()
        return None

    # --- Write manifest ---
    manifest = {
        "run_id": run_id,
        "target_conference": effective_conf,
        "files": packaged,
        "generated": _utcnow_iso(),
        "notes": {
            "paper_final.md": "Final paper in Markdown format",
            "paper.tex": f"Conference-ready LaTeX ({effective_conf})",
            "references.bib": "BibTeX bibliography (verified citations only)",
            "code/": "Experiment source code with requirements.txt",
            "verification_report.json": "Citation integrity & relevance verification",
            "charts/": "Result visualizations",
        },
    }
    (dest / "manifest.json").write_text(
        json.dumps(manifest, indent=2), encoding="utf-8"
    )

    logger.info(
        "Deliverables packaged: %s (%d items)",
        dest,
        len(packaged),
    )
    return dest


def _version_rollback_stages(
    run_dir: Path,
    rollback_target: Stage,
    attempt: int,
    *,
    incremental: bool = False,
) -> None:
    """Snapshot stage directories that will be re-executed by a PIVOT/REFINE
    or by an explicit incremental re-entry.

    Default behavior renames ``stage-NN/`` to ``stage-NN_v{attempt}/`` so the
    next run starts from a clean slate.

    When ``incremental=True``, directories whose number is >= EXPERIMENT_RUN (12)
    are *copied* via ``shutil.copytree`` instead of renamed, so the live
    stage-12 workspace persists across re-entries. Stages before EXPERIMENT_RUN
    in the rollback range are still renamed.
    """
    import shutil

    rollback_num = int(rollback_target)
    decision_num = int(Stage.RESEARCH_DECISION)
    exp_run_num = int(Stage.EXPERIMENT_RUN)

    for stage_num in range(rollback_num, decision_num + 1):
        stage_dir = run_dir / f"stage-{stage_num:02d}"
        if not stage_dir.exists():
            continue
        version_dir = run_dir / f"stage-{stage_num:02d}_v{attempt}"
        if version_dir.exists():
            shutil.rmtree(version_dir)
        if incremental and stage_num >= exp_run_num:
            shutil.copytree(stage_dir, version_dir, symlinks=False)
            logger.debug(
                "Snapshotted (copytree) %s → %s (incremental)",
                stage_dir.name,
                version_dir.name,
            )
        else:
            stage_dir.rename(version_dir)
            logger.debug(
                "Versioned (rename) %s → %s", stage_dir.name, version_dir.name
            )


def _consecutive_empty_metrics(run_dir: Path, pivot_count: int) -> bool:
    """R6-4: Check if the current and previous REFINE cycles both produced empty metrics."""
    # Check the most recent experiment_summary.json (stage-14) and its versioned predecessor.
    # BUG-215: When stage-14/ doesn't exist (renamed to stage-14_v{N} without
    # promotion), fall back to the latest versioned directory as "current".
    current = run_dir / "stage-14" / "experiment_summary.json"
    if not current.exists():
        # Try the latest versioned directory
        for _v in range(pivot_count + 1, 0, -1):
            alt = run_dir / f"stage-14_v{_v}" / "experiment_summary.json"
            if alt.exists():
                current = alt
                break
    prev = run_dir / f"stage-14_v{pivot_count}" / "experiment_summary.json"
    for path in (current, prev):
        if not path.exists():
            return False
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            # Check all possible metric locations
            has_metrics = False
            ms = data.get("metrics_summary", {})
            if isinstance(ms, dict) and ms:
                has_metrics = True
            br = data.get("best_run", {})
            if isinstance(br, dict) and br.get("metrics"):
                has_metrics = True
            if has_metrics:
                return False  # At least one cycle had real metrics
        except (json.JSONDecodeError, OSError, AttributeError):
            return False
    return True  # Both cycles had empty metrics


def _promote_best_stage14(run_dir: Path, config: RCConfig) -> None:
    """BUG-205: After forced PROCEED, promote the best stage-14 experiment.

    Scans all ``stage-14*`` directories, scores them by primary metric,
    and copies the best experiment_summary.json into ``stage-14/`` if the
    current ``stage-14/`` is not already the best.
    """
    import shutil

    metric_key = config.experiment.metric_key or "primary_metric"
    metric_dir = config.experiment.metric_direction or "maximize"

    candidates: list[tuple[float, Path]] = []
    for d in sorted(run_dir.glob("stage-14*")):
        summary_path = d / "experiment_summary.json"
        if not summary_path.exists():
            continue
        try:
            data = json.loads(summary_path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            continue
        ms = data.get("metrics_summary", {})
        pm_val: float | None = None
        # BUG-DA8-03: Exact match first, then substring fallback
        # (avoids "accuracy" matching "balanced_accuracy")
        if metric_key in ms:
            _v = ms[metric_key]
            try:
                pm_val = float(_v["mean"] if isinstance(_v, dict) else _v)
            except (TypeError, ValueError, KeyError):
                pass
        if pm_val is None:
            for k, v in ms.items():
                if metric_key in k:
                    try:
                        pm_val = float(v["mean"] if isinstance(v, dict) else v)
                    except (TypeError, ValueError, KeyError):
                        pass
                    break
        if pm_val is not None:
            if math.isnan(pm_val):
                continue
            candidates.append((pm_val, d))

    if not candidates:
        return  # nothing to promote

    current_dir = run_dir / "stage-14"

    # Sort: best first
    candidates.sort(key=lambda x: x[0], reverse=(metric_dir == "maximize"))

    # BUG-226: Detect degenerate near-zero metrics (broken normalization or
    # collapsed training).  When minimising, a value >1000x smaller than the
    # second-best almost certainly comes from a degenerate iteration.
    if metric_dir == "minimize" and len(candidates) > 1:
        _bv, _bd = candidates[0]
        _sv = candidates[1][0]
        if 0 < _bv < _sv * 1e-3:
            logger.warning(
                "BUG-226: Degenerate best value %.6g is >1000× smaller than "
                "second-best %.6g — skipping degenerate iteration %s",
                _bv, _sv, _bd.name,
            )
            candidates.pop(0)

    best_val, best_dir = candidates[0]

    # BUG-223: Always write canonical best summary at run root BEFORE any
    # early return, so downstream consumers (Stage 17, Stage 20, Stage 22,
    # VerifiedRegistry) always find experiment_summary_best.json.
    _best_src = best_dir / "experiment_summary.json"
    if _best_src.exists():
        shutil.copy2(_best_src, run_dir / "experiment_summary_best.json")
        logger.info(
            "BUG-223: Wrote experiment_summary_best.json from %s (%.4f)",
            best_dir.name, best_val,
        )
        # BUG-225: Also copy analysis.md from the best iteration so Stage 17
        # doesn't read stale analysis from a degenerate non-versioned stage-14.
        _best_analysis = best_dir / "analysis.md"
        if _best_analysis.exists():
            shutil.copy2(_best_analysis, run_dir / "analysis_best.md")

    if best_dir == current_dir:
        logger.info("BUG-205: stage-14/ already has the best result (%.4f)", best_val)
        return

    # Promote: copy best summary into stage-14/
    current_summary = current_dir / "experiment_summary.json"
    best_summary = best_dir / "experiment_summary.json"
    # BUG-213: Also promote when stage-14/ is missing or empty
    if best_summary.exists():
        current_dir.mkdir(parents=True, exist_ok=True)
        logger.warning(
            "BUG-205: Promoting %s (%.4f) over stage-14/",
            best_dir.name, best_val,
        )
        shutil.copy2(best_summary, current_summary)
        # Also copy charts, analysis, and figure plans if they exist
        for fname in [
            "analysis.md",
            "results_table.tex",
            "figure_plan.json",           # BUG-213: must travel with metrics
            "figure_plan_final.json",     # BUG-213: ditto
        ]:
            src = best_dir / fname
            if src.exists():
                shutil.copy2(src, current_dir / fname)
        # Copy charts directory
        best_charts = best_dir / "charts"
        current_charts = current_dir / "charts"
        if best_charts.is_dir():
            if current_charts.is_dir():
                shutil.rmtree(current_charts)
            shutil.copytree(best_charts, current_charts)


def _check_experiment_quality(
    run_dir: Path, pivot_count: int
) -> tuple[bool, str]:
    """Quality gate before forced PROCEED.

    Returns (ok, message). ok=False means experiment results have critical
    quality issues and the forced-PROCEED paper will likely be poor.
    """
    # BUG-DA8-18: Check experiment_summary_best.json first (repair-promoted)
    summary_path = run_dir / "experiment_summary_best.json"
    if not summary_path.exists():
        summary_path = run_dir / "stage-14" / "experiment_summary.json"
    if not summary_path.exists():
        for v in range(pivot_count, 0, -1):
            alt = run_dir / f"stage-14_v{v}" / "experiment_summary.json"
            if alt.exists():
                summary_path = alt
                break

    if not summary_path.exists():
        return False, "No experiment_summary.json found — no metrics produced"

    try:
        data = json.loads(summary_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return False, "experiment_summary.json is malformed"

    # Check 1: Are all metrics zero?
    ms = data.get("metrics_summary", {})
    if isinstance(ms, dict):
        values: list[float] = []
        for k, v in ms.items():
            if isinstance(v, (int, float)):
                values.append(float(v))
            # BUG-212: metrics_summary values are often dicts {min,max,mean,count}
            elif isinstance(v, dict) and "mean" in v:
                _mv = v["mean"]
                if isinstance(_mv, (int, float)):
                    values.append(float(_mv))
        if values and all(v == 0.0 for v in values):
            return False, "All experiment metrics are zero — experiments likely failed"

    # Check 2: Zero variance across conditions (R13-1)
    # Look for ablation_warnings or condition comparison data
    ablation_warnings = data.get("ablation_warnings", [])
    # BUG-212: Key is "condition_summaries", not "conditions"
    conditions = data.get(
        "condition_summaries", data.get("condition_metrics", {})
    )
    if isinstance(conditions, dict) and len(conditions) >= 2:
        primary_values: list[float] = []
        for cond_name, cond_data in conditions.items():
            if isinstance(cond_data, dict):
                # BUG-212: Primary metric lives inside cond_data["metrics"]
                _metrics = cond_data.get("metrics", cond_data)
                pm = _metrics.get(
                    "primary_metric",
                    _metrics.get("primary_metric_mean"),
                )
                if isinstance(pm, (int, float)):
                    primary_values.append(float(pm))
        if len(primary_values) >= 2 and len(set(primary_values)) == 1:
            return False, (
                f"All {len(primary_values)} conditions have identical primary_metric "
                f"({primary_values[0]}) — condition implementations are likely broken"
            )

    # Check 3: Too many ablation warnings
    if isinstance(ablation_warnings, list) and len(ablation_warnings) >= 3:
        return False, (
            f"{len(ablation_warnings)} ablation warnings — most conditions "
            f"produce identical results"
        )

    # Check 4: Analysis quality score (if available)
    quality = data.get("analysis_quality", data.get("quality_score"))
    if isinstance(quality, (int, float)) and quality < 3.0:
        return False, f"Analysis quality score {quality}/10 — below minimum threshold"

    return True, "Quality checks passed"


def _read_pivot_count(run_dir: Path) -> int:
    """Read how many PIVOT/REFINE decisions have been made so far."""
    history_path = run_dir / "decision_history.json"
    if not history_path.exists():
        return 0
    try:
        data = json.loads(history_path.read_text(encoding="utf-8"))
        if isinstance(data, list):
            return len(data)
    except (json.JSONDecodeError, OSError):
        pass
    return 0


def _record_decision_history(
    run_dir: Path, decision: str, rollback_target: Stage, attempt: int
) -> None:
    """Append a decision event to the history log."""
    history_path = run_dir / "decision_history.json"
    history: list[dict[str, object]] = []
    if history_path.exists():
        try:
            data = json.loads(history_path.read_text(encoding="utf-8"))
            if isinstance(data, list):
                history = data
        except (json.JSONDecodeError, OSError):
            pass
    history.append({
        "decision": decision,
        "rollback_target": rollback_target.name,
        "rollback_stage_num": int(rollback_target),
        "attempt": attempt,
        "timestamp": _utcnow_iso(),
    })
    history_path.write_text(
        json.dumps(history, indent=2), encoding="utf-8"
    )



def _run_branch_exploration(
    run_dir: Path,
    run_id: str,
    config: RCConfig,
    adapters: AdapterBundle,
    tracker: object | None,
) -> bool:
    """P-274: run candidate branches and merge the winner.

    Returns True when the branch phase produced a usable winner whose
    ``stage-10..13`` artifacts now live in *run_dir*.  Any failure returns
    False so the caller executes the ordinary single-path stages instead.
    """
    settings = getattr(config, "branches", None)
    if settings is None or not bool(getattr(settings, "enabled", False)):
        return False
    try:
        selection = run_branches(
            run_dir=run_dir,
            run_id=run_id,
            config=config,
            adapters=adapters,
            execute=execute_stage,
            cost_tracker=tracker,
            logger=logger,
        )
    except Exception:  # noqa: BLE001 - branching must not break the run
        logger.warning("P-274 branch exploration failed; using main path", exc_info=True)
        return False
    return selection is not None


def _branches_already_merged(run_dir: Path) -> bool:
    """Resume path: a previous call already merged the winning branch."""
    return (run_dir / "branches" / "selection.json").is_file() and (
        run_dir / "stage-12"
    ).is_dir()


def _stage_dir_artifacts(run_dir: Path, stage: Stage) -> tuple[str, ...]:
    stage_dir = run_dir / f"stage-{int(stage):02d}"
    if not stage_dir.is_dir():
        return ()
    return tuple(sorted(item.name for item in stage_dir.iterdir()))


def _review_backflow_policy(config: object) -> tuple[bool, int]:
    """Read the P-273 switch; missing config keeps the feature off."""
    settings = getattr(config, "review_backflow", None)
    enabled = bool(getattr(settings, "enabled", False))
    max_rounds = max(1, int(getattr(settings, "max_rounds", 2) or 2))
    return enabled, max_rounds


def _plan_review_backflow(
    run_dir: Path, config: object
) -> dict[str, object] | None:
    """Build and persist the revision plan; return the rollback decision."""
    panel = load_review_panel(run_dir)
    if panel is None:
        return None
    enabled, max_rounds = _review_backflow_policy(config)
    history = read_revision_history(run_dir)
    round_no = len(history) + 1
    previous_panel = (
        load_review_panel(run_dir, version=round_no - 1)
        if enabled and round_no > 1
        else None
    )
    convergence = assess_convergence(previous_panel, panel)
    plan = build_revision_plan(
        panel,
        round_no=round_no,
        max_rounds=max_rounds,
        enabled=enabled,
        convergence=convergence,
    )
    write_revision_plan(run_dir, plan)
    if enabled:
        rollback = plan.get("rollback") or {}
        history.append({
            "round": round_no,
            "decision": plan.get("panel_decision"),
            "major_count": plan.get("major_count"),
            "previous_major": convergence.get("previous_major"),
            "new_major": convergence.get("new_major"),
            "converged": convergence.get("converged"),
            "status": (
                "converged"
                if convergence.get("converged")
                else "rollback"
                if rollback.get("allowed")
                else "non_converged"
            ),
            "target": rollback.get("target_name"),
            "target_stage": rollback.get("target_stage"),
            "timestamp": _utcnow_iso(),
        })
        write_revision_history(run_dir, history)
    return plan


def _read_quality_score(run_dir: Path) -> float | None:
    """Extract quality score from the most recent quality_report.json."""
    report_path = run_dir / "stage-20" / "quality_report.json"
    if not report_path.exists():
        return None
    try:
        data = json.loads(report_path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            # Try common keys: score_1_to_10, score, quality_score
            for key in ("score_1_to_10", "score", "quality_score", "overall_score"):
                if key in data:
                    return float(data[key])
    except (json.JSONDecodeError, ValueError, TypeError):
        pass
    return None


def _write_iteration_context(
    run_dir: Path, iteration: int, reviews: str, quality_score: float | None
) -> None:
    """Write iteration feedback file so next round can read it."""
    ctx = {
        "iteration": iteration,
        "quality_score": quality_score,
        "reviews_excerpt": reviews[:3000] if reviews else "",
        "generated": _utcnow_iso(),
    }
    (run_dir / "iteration_context.json").write_text(
        json.dumps(ctx, indent=2), encoding="utf-8"
    )


def execute_iterative_pipeline(
    *,
    run_dir: Path,
    run_id: str,
    config: RCConfig,
    adapters: AdapterBundle,
    auto_approve_gates: bool = False,
    kb_root: Path | None = None,
    max_iterations: int = 3,
    quality_threshold: float = 7.0,
    convergence_rounds: int = 2,
) -> dict[str, object]:
    """Run the full pipeline with iterative quality improvement.

    After the first full pass (stages 1-22), if the quality gate score is below
    *quality_threshold*, re-run stages 16-22 (paper writing + finalization) with
    review feedback injected.  Stop when:
      - Score >= quality_threshold, OR
      - Score hasn't improved for *convergence_rounds* consecutive iterations, OR
      - *max_iterations* reached.

    Returns a summary dict with iteration history.
    """
    iteration_scores: list[float | None] = []
    all_results: list[list[StageResult]] = []

    # --- First full pass ---
    logger.info("Iteration 1/%d: running full pipeline (stages 1-22)", max_iterations)
    results = execute_pipeline(
        run_dir=run_dir,
        run_id=f"{run_id}-iter1",
        config=config,
        adapters=adapters,
        auto_approve_gates=auto_approve_gates,
        kb_root=kb_root,
    )
    all_results.append(results)
    score = _read_quality_score(run_dir)
    iteration_scores.append(score)
    logger.info("Iteration 1 score: %s", score)

    # --- Iterative improvement ---
    for iteration in range(2, max_iterations + 1):
        # Check if we've met quality threshold
        if score is not None and score >= quality_threshold:
            logger.info(
                "Quality threshold %.1f met (score=%.1f). Stopping.",
                quality_threshold,
                score,
            )
            break

        # Check convergence (score hasn't improved)
        if len(iteration_scores) >= convergence_rounds:
            recent = iteration_scores[-convergence_rounds:]
            if all(s is not None for s in recent):
                recent_scores = [float(s) for s in recent if s is not None]
                if max(recent_scores) - min(recent_scores) < 0.5:
                    logger.info(
                        "Convergence detected: scores %s unchanged for %d rounds. Stopping.",
                        recent,
                        convergence_rounds,
                    )
                    break

        # Write iteration context with feedback from reviews
        reviews_text = ""
        reviews_path = run_dir / "stage-18" / "reviews.md"
        if reviews_path.exists():
            reviews_text = reviews_path.read_text(encoding="utf-8")
        _write_iteration_context(run_dir, iteration, reviews_text, score)

        # Re-run from PAPER_OUTLINE (stage 16) through EXPORT_PUBLISH (stage 22)
        logger.info(
            "Iteration %d/%d: re-running stages 16-22 with feedback",
            iteration,
            max_iterations,
        )
        results = execute_pipeline(
            run_dir=run_dir,
            run_id=f"{run_id}-iter{iteration}",
            config=config,
            adapters=adapters,
            from_stage=Stage.PAPER_OUTLINE,
            auto_approve_gates=auto_approve_gates,
            kb_root=kb_root,
        )
        all_results.append(results)
        score = _read_quality_score(run_dir)
        iteration_scores.append(score)
        logger.info("Iteration %d score: %s", iteration, score)

    # --- Build iterative summary ---
    converged = False
    if len(iteration_scores) >= convergence_rounds:
        recent_window = iteration_scores[-convergence_rounds:]
        if all(s is not None for s in recent_window):
            recent_scores = [float(s) for s in recent_window if s is not None]
            converged = max(recent_scores) - min(recent_scores) < 0.5

    summary: dict[str, object] = {
        "run_id": run_id,
        "total_iterations": len(iteration_scores),
        "iteration_scores": iteration_scores,
        "quality_threshold": quality_threshold,
        "converged": converged,
        "final_score": iteration_scores[-1] if iteration_scores else None,
        "met_threshold": score is not None and score >= quality_threshold,
        "stages_per_iteration": [len(r) for r in all_results],
        "generated": _utcnow_iso(),
    }
    (run_dir / "iteration_summary.json").write_text(
        json.dumps(summary, indent=2, default=str), encoding="utf-8"
    )

    # --- Package deliverables into a single folder ---
    try:
        deliverables_dir = _package_deliverables(run_dir, run_id, config)
        if deliverables_dir is not None:
            print(f"[{run_id}] Deliverables packaged →{deliverables_dir}")
    except Exception:  # noqa: BLE001
        logger.warning("Deliverables packaging failed (non-blocking)")

    return summary


def _metaclaw_post_pipeline(
    config: RCConfig,
    results: list[StageResult],
    lessons: list[object],
    run_id: str,
    run_dir: Path,
) -> None:
    """MetaClaw bridge: post-pipeline hook.

    1. Convert high-severity lessons into MetaClaw skills.
    2. Record skill effectiveness feedback.
    3. Signal session end to MetaClaw proxy.
    """
    bridge = getattr(config, "metaclaw_bridge", None)
    if not bridge or not getattr(bridge, "enabled", False):
        return

    from researchclaw.llm.client import LLMClient

    # 1. Lesson-to-skill conversion
    l2s = getattr(bridge, "lesson_to_skill", None)
    if l2s and getattr(l2s, "enabled", False) and lessons:
        try:
            from researchclaw.metaclaw_bridge.lesson_to_skill import (
                convert_lessons_to_skills,
            )

            min_sev = getattr(l2s, "min_severity", "warning")
            llm = LLMClient.from_rc_config(config)
            new_skills = convert_lessons_to_skills(
                lessons,
                llm,
                getattr(bridge, "skills_dir", "~/.metaclaw/skills"),
                min_severity=min_sev,
                max_skills=getattr(l2s, "max_skills_per_run", 3),
            )
            if new_skills:
                logger.info(
                    "MetaClaw: generated %d new skills from lessons: %s",
                    len(new_skills),
                    new_skills,
                )
        except Exception:  # noqa: BLE001
            logger.warning("MetaClaw lesson-to-skill conversion failed", exc_info=True)

    # 2. Skill effectiveness feedback
    try:
        from researchclaw.metaclaw_bridge.skill_feedback import (
            SkillFeedbackStore,
            record_stage_skills,
        )
        from researchclaw.metaclaw_bridge.stage_skill_map import get_stage_config

        feedback_store = SkillFeedbackStore(run_dir / "evolution" / "skill_effectiveness.jsonl")
        for result in results:
            stage_num = int(getattr(result, "stage", 0))
            stage_name = {
                1: "topic_init", 2: "problem_decompose", 3: "search_strategy",
                4: "literature_collect", 5: "literature_screen", 6: "knowledge_extract",
                7: "synthesis", 8: "hypothesis_gen", 9: "experiment_design",
                10: "code_generation", 11: "resource_planning", 12: "experiment_run",
                13: "iterative_refine", 14: "result_analysis", 15: "research_decision",
                16: "paper_outline", 17: "paper_draft", 18: "peer_review",
                19: "paper_revision", 20: "quality_gate", 21: "knowledge_archive",
                22: "export_publish", 23: "citation_verify",
            }.get(stage_num, "")
            if not stage_name:
                continue

            stage_config = get_stage_config(stage_name)
            active_skills = stage_config.get("skills", [])
            status = str(getattr(result, "status", ""))
            success = "done" in status.lower()

            if active_skills:
                record_stage_skills(
                    feedback_store,
                    stage_name,
                    run_id,
                    success,
                    active_skills,
                )
    except Exception:  # noqa: BLE001
        logger.warning("MetaClaw skill feedback recording failed")

    # 3. Signal session end (fire-and-forget)
    try:
        from researchclaw.metaclaw_bridge.session import MetaClawSession
        import json as _json
        import urllib.request as _urllib_req

        session = MetaClawSession(run_id)
        end_headers = session.end()
        # Send a minimal request to signal session end
        proxy_url = getattr(bridge, "proxy_url", "http://localhost:30000")
        url = f"{proxy_url.rstrip('/')}/v1/chat/completions"
        body = _json.dumps({
            "model": "session-end",
            "messages": [{"role": "user", "content": "session complete"}],
            "max_tokens": 1,
        }).encode("utf-8")
        headers = {"Content-Type": "application/json"}
        headers.update(end_headers)
        req = _urllib_req.Request(url, data=body, headers=headers)
        try:
            _urllib_req.urlopen(req, timeout=5)
        except Exception:  # noqa: BLE001
            pass  # Best-effort signal
    except Exception:  # noqa: BLE001
        pass

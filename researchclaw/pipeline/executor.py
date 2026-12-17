from __future__ import annotations

import json
import logging
import math
import re
import time as _time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

import yaml

from researchclaw.adapters import AdapterBundle
from researchclaw.config import RCConfig
from researchclaw.hardware import HardwareProfile, detect_hardware, ensure_torch_available, is_metric_name
from researchclaw.llm import create_llm_client
from researchclaw.llm.client import LLMClient
from researchclaw.prompts import PromptManager
from researchclaw.pipeline.stages import (
    NEXT_STAGE,
    Stage,
    StageStatus,
    TransitionEvent,
    TransitionOutcome,
    advance,
    gate_required,
)
from researchclaw.pipeline.contracts import CONTRACTS, StageContract
from researchclaw.pipeline.handoff import write_handoff
from researchclaw.experiment.validator import (
    CodeValidation,
    format_issues_for_llm,
    validate_code,
)

logger = logging.getLogger(__name__)


def _select_output_files(contract, config) -> tuple[str, ...]:
    """Pick the contract's collider-mode outputs when running collider_agent."""
    if contract is None:
        return ()
    mode = getattr(getattr(config, "experiment", None), "mode", "") or ""
    alt = getattr(contract, "collider_output_files", ()) or ()
    if mode == "collider_agent" and alt:
        return tuple(alt)
    return tuple(contract.output_files)

# ---------------------------------------------------------------------------
# Domain detection (extracted to _domain.py)
# ---------------------------------------------------------------------------
from researchclaw.pipeline._domain import (  # noqa: E402
    _detect_domain,
    _is_ml_domain,
    _prompt_bank_domain_from_config,
)


# ---------------------------------------------------------------------------
# Shared helpers (extracted to _helpers.py)
# ---------------------------------------------------------------------------
from researchclaw.pipeline._helpers import (  # noqa: E402
    StageResult,
    _METACLAW_SKILLS_DIR,
    _SANDBOX_SAFE_PACKAGES,
    _STOP_WORDS,
    _build_context_preamble,
    _build_fallback_queries,
    _chat_with_prompt,
    _collect_experiment_results,
    _collect_json_context,
    _default_hypotheses,
    _default_paper_outline,
    _default_quality_report,
    _detect_runtime_issues,
    _ensure_sandbox_deps,
    _extract_code_block,
    _extract_multi_file_blocks,
    _extract_paper_title,
    _extract_topic_keywords,
    _extract_yaml_block,
    _find_prior_file,
    _generate_framework_diagram_prompt,
    _generate_neurips_checklist,
    _get_evolution_overlay,
    _load_hardware_profile,
    _multi_perspective_generate,
    _parse_jsonl_rows,
    _parse_metrics_from_stdout,
    _read_prior_artifact,
    _safe_filename,
    _safe_json_loads,
    _synthesize_perspectives,
    _topic_constraint_block,
    _utcnow_iso,
    _write_jsonl,
    _write_stage_meta,
    reconcile_figure_refs,
)

# ---------------------------------------------------------------------------
# Stages 1-2 (extracted to stage_impls/_topic.py)
# ---------------------------------------------------------------------------
from researchclaw.pipeline.stage_impls._topic import (  # noqa: E402
    _execute_topic_init,
    _execute_problem_decompose,
)

# ---------------------------------------------------------------------------
# Stages 3-6 (extracted to stage_impls/_literature.py)
# ---------------------------------------------------------------------------
from researchclaw.pipeline.stage_impls._literature import (  # noqa: E402
    _execute_search_strategy,
    _execute_literature_collect,
    _execute_literature_screen,
    _execute_knowledge_extract,
    _expand_search_queries,
)

# ---------------------------------------------------------------------------
# Stages 7-8 (extracted to stage_impls/_synthesis.py)
# ---------------------------------------------------------------------------
from researchclaw.pipeline.stage_impls._synthesis import (  # noqa: E402
    _execute_synthesis,
    _execute_hypothesis_gen,
)

# ---------------------------------------------------------------------------
# Stage 9 (extracted to stage_impls/_experiment_design.py)
# ---------------------------------------------------------------------------
from researchclaw.pipeline.stage_impls._experiment_design import (  # noqa: E402
    _execute_experiment_design,
)

# ---------------------------------------------------------------------------
# Stage 10 (extracted to stage_impls/_code_generation.py)
# ---------------------------------------------------------------------------
from researchclaw.pipeline.stage_impls._code_generation import (  # noqa: E402
    _execute_code_generation,
)
from researchclaw.pipeline.stage10_gates import should_retry  # noqa: E402

# ---------------------------------------------------------------------------
# Stages 11-13 (extracted to stage_impls/_execution.py)
# ---------------------------------------------------------------------------
from researchclaw.pipeline.stage_impls._execution import (  # noqa: E402
    _execute_resource_planning,
    _execute_experiment_run,
    _execute_iterative_refine,
)

# ---------------------------------------------------------------------------
# Stages 14-15 (extracted to stage_impls/_analysis.py)
# ---------------------------------------------------------------------------
from researchclaw.pipeline.stage_impls._analysis import (  # noqa: E402
    _execute_result_analysis,
    _parse_decision,
    _execute_research_decision,
)

# ---------------------------------------------------------------------------
# Stages 16-17 (extracted to stage_impls/_paper_writing.py)
# ---------------------------------------------------------------------------
from researchclaw.pipeline.stage_impls._paper_writing import (  # noqa: E402
    _execute_paper_outline,
    _execute_paper_draft,
    _collect_raw_experiment_metrics,
    _write_paper_sections,
    _validate_draft_quality,
    _review_compiled_pdf,
    _check_ablation_effectiveness,
    _detect_result_contradictions,
    _BULLET_LENIENT_SECTIONS,
    _BALANCE_SECTIONS,
)

# ---------------------------------------------------------------------------
# Stages 18-23 (extracted to stage_impls/_review_publish.py)
# ---------------------------------------------------------------------------
from researchclaw.pipeline.stage_impls._review_publish import (  # noqa: E402
    _execute_peer_review,
    _execute_paper_revision,
    _execute_quality_gate,
    _execute_knowledge_archive,
    _execute_export_publish,
    _execute_citation_verify,
    _sanitize_fabricated_data,
    _check_citation_relevance,
    _remove_bibtex_entries,
    _remove_citations_from_text,
)


def _get_hitl_session(adapters: AdapterBundle) -> Any:
    """Retrieve the HITLSession from the adapter bundle (if any)."""
    return getattr(adapters, "hitl", None)


def _notify_safely(
    adapters: AdapterBundle, channel: str, subject: str, body: str
) -> None:
    """Send a notification; a failing adapter must never break a stage."""
    try:
        adapters.message.notify(channel, subject, body)
    except Exception as exc:  # noqa: BLE001
        logger.warning("message adapter failed (%s): %s", subject, exc)


def _remember_safely(
    adapters: AdapterBundle, namespace: str, content: str
) -> None:
    """Record a memory entry; a failing adapter must never break a stage."""
    try:
        adapters.memory.append(namespace, content)
    except Exception as exc:  # noqa: BLE001
        logger.warning("memory adapter failed (%s): %s", namespace, exc)


def _run_hitl_pre_stage(
    stage: Stage, run_dir: Path, adapters: AdapterBundle,
    config: RCConfig | None = None,
) -> StageResult | None:
    """HITL pre-stage hook: pause before execution if policy requires.

    Returns a StageResult to skip the stage, or None to proceed normally.
    """
    session = _get_hitl_session(adapters)
    if session is None:
        return None

    stage_num = int(stage)
    if not session.should_pause_before(stage_num):
        return None

    from researchclaw.hitl.intervention import HumanAction, PauseReason

    # Collect output file names from contract (mode-aware: collider_agent → collider_plan.md)
    contract = CONTRACTS.get(stage)
    output_files = _select_output_files(contract, config)

    session.pause(
        stage_num,
        stage.name,
        PauseReason.PRE_STAGE,
        context_summary=f"About to execute {stage.name}",
        output_files=output_files,
    )
    human_input = session.wait_for_human()

    if human_input.action == HumanAction.SKIP:
        return StageResult(
            stage=stage,
            status=StageStatus.DONE,
            artifacts=(),
            decision="proceed",
        )
    if human_input.action == HumanAction.ABORT:
        return StageResult(
            stage=stage,
            status=StageStatus.FAILED,
            artifacts=(),
            error="Aborted by user",
            decision="abort",
        )

    # Inject guidance if provided
    if human_input.guidance:
        stage_dir = run_dir / f"stage-{stage_num:02d}"
        stage_dir.mkdir(parents=True, exist_ok=True)
        guidance_file = stage_dir / "hitl_guidance.md"
        guidance_file.write_text(human_input.guidance, encoding="utf-8")

    return None  # Proceed with execution


def _run_hitl_post_stage(
    stage: Stage, result: StageResult, run_dir: Path, adapters: AdapterBundle,
    config: RCConfig | None = None,
) -> StageResult:
    """HITL post-stage hook: pause after execution for review.

    Returns the (possibly modified) StageResult.
    """
    session = _get_hitl_session(adapters)
    if session is None:
        return result

    # --- CostGuard: check budget thresholds ---
    stage_num = int(stage)
    try:
        from researchclaw.hitl.cost_guard import CostGuard

        budget = 0.0
        if hasattr(session, "config") and session.config:
            budget = getattr(session.config, "cost_budget_usd", 0.0) or 0.0
        guard = CostGuard(budget_usd=budget)
        if budget > 0 and guard.should_pause(run_dir):
            from researchclaw.hitl.intervention import HumanAction, PauseReason

            session.pause(
                stage_num,
                stage.name,
                PauseReason.COST_BUDGET_EXCEEDED,
                context_summary=f"Cost budget alert: {guard.format_display(run_dir)}",
            )
            human_input = session.wait_for_human()
            if human_input.action == HumanAction.ABORT:
                return StageResult(
                    stage=stage,
                    status=StageStatus.FAILED,
                    artifacts=result.artifacts,
                    error="Aborted due to cost",
                    decision="abort",
                )
    except Exception as _cg_exc:
        logger.debug("CostGuard check skipped: %s", _cg_exc)

    _smart_pause_triggered = False
    if not session.should_pause_after(stage_num):
        # Policy doesn't require pause, but SmartPause might
        try:
            from researchclaw.hitl.smart_pause import SmartPause

            sp = SmartPause(threshold=0.7, run_dir=run_dir)
            q_score = None
            stage_dir = run_dir / f"stage-{stage_num:02d}"
            prm_file = stage_dir / "prm_score.json"
            if prm_file.exists():
                import json as _sp_json

                prm_data = _sp_json.loads(prm_file.read_text(encoding="utf-8"))
                q_score = prm_data.get("prm_score")
            should_smart_pause, _signal = sp.should_pause(
                stage_num, stage.name, quality_score=q_score
            )
            if not should_smart_pause:
                return result
            # SmartPause triggered — fall through to pause logic
            _smart_pause_triggered = True
        except Exception as _sp_exc:
            logger.debug("SmartPause check skipped: %s", _sp_exc)
            return result

    from researchclaw.hitl.intervention import HumanAction, PauseReason

    # Determine pause reason
    reason = PauseReason.CONFIDENCE_LOW if _smart_pause_triggered else PauseReason.POST_STAGE
    policy = session.get_policy(stage_num)
    if policy.require_approval:
        reason = PauseReason.GATE_APPROVAL
    if (
        policy.min_quality_score > 0
        and result.status == StageStatus.DONE
    ):
        # Check quality score from stage health
        stage_dir = run_dir / f"stage-{stage_num:02d}"
        try:
            import json as _json_mod
            health_file = stage_dir / "stage_health.json"
            if health_file.exists():
                health = _json_mod.loads(health_file.read_text(encoding="utf-8"))
                prm_file = stage_dir / "prm_score.json"
                if prm_file.exists():
                    prm = _json_mod.loads(prm_file.read_text(encoding="utf-8"))
                    score = prm.get("prm_score", 1.0)
                    if score < policy.min_quality_score:
                        reason = PauseReason.QUALITY_BELOW_THRESHOLD
        except (OSError, ValueError):
            pass

    # Build context summary from stage artifacts
    contract = CONTRACTS.get(stage)
    output_files = _select_output_files(contract, config)
    context_lines = [
        f"Stage {stage_num} ({stage.name}) completed: {result.status.value}",
    ]
    if result.artifacts:
        context_lines.append(f"Artifacts: {', '.join(result.artifacts)}")
    if result.error:
        context_lines.append(f"Error: {result.error}")

    # Read first 500 chars of key output files for summary
    stage_dir = run_dir / f"stage-{stage_num:02d}"
    for fname in output_files[:3]:
        fpath = stage_dir / fname
        if fpath.is_file():
            try:
                text = fpath.read_text(encoding="utf-8")[:500]
                context_lines.append(f"\n--- {fname} ---\n{text}")
            except (OSError, UnicodeDecodeError):
                pass

    session.pause(
        stage_num,
        stage.name,
        reason,
        context_summary="\n".join(context_lines),
        output_files=output_files,
    )
    human_input = session.wait_for_human()

    if human_input.action == HumanAction.APPROVE:
        return result

    if human_input.action == HumanAction.REJECT:
        return StageResult(
            stage=stage,
            status=StageStatus.REJECTED,
            artifacts=result.artifacts,
            error=human_input.message or "Rejected by human reviewer",
            decision="pivot",
            evidence_refs=result.evidence_refs,
        )

    if human_input.action == HumanAction.EDIT:
        # Human already edited files via the adapter
        return result

    if human_input.action == HumanAction.SKIP:
        return StageResult(
            stage=stage,
            status=StageStatus.DONE,
            artifacts=result.artifacts,
            decision="proceed",
            evidence_refs=result.evidence_refs,
        )

    if human_input.action == HumanAction.ABORT:
        return StageResult(
            stage=stage,
            status=StageStatus.FAILED,
            artifacts=result.artifacts,
            error="Aborted by user",
            decision="abort",
            evidence_refs=result.evidence_refs,
        )

    if human_input.action == HumanAction.COLLABORATE:
        session.enter_collaboration(stage_num, stage.name)
        try:
            result = _run_collaboration_loop(
                stage, result, run_dir, adapters, session, config=config
            )
        except Exception as _collab_exc:
            logger.warning("Collaboration failed: %s", _collab_exc)
        session.exit_collaboration()
        return result

    if human_input.action == HumanAction.INJECT:
        # Save guidance for potential re-run
        if human_input.guidance:
            guidance_file = stage_dir / "hitl_guidance.md"
            guidance_file.write_text(human_input.guidance, encoding="utf-8")
        return result

    return result


def _run_collaboration_loop(
    stage: Stage,
    result: StageResult,
    run_dir: Path,
    adapters: AdapterBundle,
    session: Any,
    *,
    config: RCConfig | None = None,
) -> StageResult:
    """Run an interactive collaboration loop for a stage.

    The human and AI take turns discussing and refining the stage output.
    The loop continues until the human approves or aborts.
    """
    from researchclaw.hitl.collaboration import CollaborationSession
    from researchclaw.hitl.intervention import HumanAction, PauseReason

    stage_num = int(stage)
    contract = CONTRACTS.get(stage)
    output_files = _select_output_files(contract, config)

    collab = CollaborationSession(run_dir=run_dir)

    # Try to get LLM client and topic
    llm_client = None
    topic = ""
    try:
        if config is not None:
            from researchclaw.llm import create_llm_client
            llm_client = create_llm_client(config)
            topic_obj = getattr(config, "research", None)
            topic = topic_obj.topic if topic_obj else "Research"
        else:
            topic = "Research"
    except Exception:
        topic = "Research"

    collab.initialize(
        stage_num, stage.name, topic, run_dir, artifacts=output_files,
    )

    print(f"\n  Entering collaboration mode for Stage {stage_num} ({stage.name})")
    print("  Commands: 'done' finalize | 'abort' cancel | 'show <file>' view | 'edit <file>' edit | 'files' list")
    print("  Or type a message to chat with AI.\n")

    # Simple collaboration loop via stdin
    while True:
        try:
            user_input = input("  You > ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break

        if not user_input:
            continue

        lower = user_input.lower()

        if lower in ("done", "approve", "finalize"):
            collab.finalize()
            print("  Collaboration finalized.")
            break

        if lower in ("abort", "quit", "cancel"):
            print("  Collaboration cancelled.")
            break

        # List available artifacts
        if lower == "files":
            for fname in collab.shared_artifacts:
                mod = " [modified]" if fname in collab._modified_artifacts else ""
                print(f"    {fname}{mod}")
            continue

        # Show artifact content
        if lower.startswith("show "):
            fname = user_input[5:].strip()
            if fname in collab.shared_artifacts:
                content = collab.shared_artifacts[fname]
                print(f"\n  --- {fname} ({len(content)} chars) ---")
                print(content[:3000])
                if len(content) > 3000:
                    print(f"  ... ({len(content) - 3000} chars truncated)")
                print(f"  --- end {fname} ---\n")
            else:
                print(f"  File not found: {fname}. Use 'files' to list available artifacts.")
            continue

        # Interactive edit: read from stdin until <<<END>>>
        if lower.startswith("edit "):
            fname = user_input[5:].strip()
            if fname not in collab.shared_artifacts:
                print(f"  File not found: {fname}. Use 'files' to list available artifacts.")
                continue
            print(f"  Editing {fname}. Paste new content, then type <<<END>>> on its own line:")
            lines = []
            while True:
                try:
                    line = input()
                except (EOFError, KeyboardInterrupt):
                    break
                if line.strip() == "<<<END>>>":
                    break
                lines.append(line)
            new_content = "\n".join(lines)
            collab.human_edits_artifact(fname, new_content)
            print(f"  [{fname} updated — {len(new_content)} chars written]")
            continue

        # Regular chat message
        collab.human_says(user_input)

        # Get AI response
        if llm_client is not None:
            rev_before = len(collab.revision_history)
            response = collab.ai_responds(llm_client)
            print(f"\n  AI > {response}\n")
            # Report any artifact edits the AI made
            for rev in collab.revision_history[rev_before:]:
                if rev.get("action") == "ai_proposal":
                    print(f"  [AI edited: {rev['file']}]")
        else:
            print("  AI > [LLM not available for chat — your input is recorded]\n")

    return result


_STAGE_EXECUTORS: dict[Stage, Callable[..., StageResult]] = {
    Stage.TOPIC_INIT: _execute_topic_init,
    Stage.PROBLEM_DECOMPOSE: _execute_problem_decompose,
    Stage.SEARCH_STRATEGY: _execute_search_strategy,
    Stage.LITERATURE_COLLECT: _execute_literature_collect,
    Stage.LITERATURE_SCREEN: _execute_literature_screen,
    Stage.KNOWLEDGE_EXTRACT: _execute_knowledge_extract,
    Stage.SYNTHESIS: _execute_synthesis,
    Stage.HYPOTHESIS_GEN: _execute_hypothesis_gen,
    Stage.EXPERIMENT_DESIGN: _execute_experiment_design,
    Stage.CODE_GENERATION: _execute_code_generation,
    Stage.RESOURCE_PLANNING: _execute_resource_planning,
    Stage.EXPERIMENT_RUN: _execute_experiment_run,
    Stage.ITERATIVE_REFINE: _execute_iterative_refine,
    Stage.RESULT_ANALYSIS: _execute_result_analysis,
    Stage.RESEARCH_DECISION: _execute_research_decision,
    Stage.PAPER_OUTLINE: _execute_paper_outline,
    Stage.PAPER_DRAFT: _execute_paper_draft,
    Stage.PEER_REVIEW: _execute_peer_review,
    Stage.PAPER_REVISION: _execute_paper_revision,
    Stage.QUALITY_GATE: _execute_quality_gate,
    Stage.KNOWLEDGE_ARCHIVE: _execute_knowledge_archive,
    Stage.EXPORT_PUBLISH: _execute_export_publish,
    Stage.CITATION_VERIFY: _execute_citation_verify,
}


# P-387 (S-4): exception names treated as transient infrastructure failures.
# Matched by class name across MRO (stdlib + common LLM/HTTP clients) so no
# new third-party import is needed.
_TRANSIENT_EXCEPTION_NAMES = frozenset({
    "TimeoutException",
    "ConnectError",
    "ReadTimeout",
    "ConnectTimeout",
    "WriteTimeout",
    "PoolTimeout",
    "RemoteProtocolError",
    "APITimeoutError",
    "APIConnectionError",
    "RateLimitError",
    "OverloadedError",
    "ServiceUnavailableError",
    "InternalServerError",
})


def _exception_exit_class(exc: BaseException) -> str:
    """Classify an exception into a StageResult exit_class (P-387 S-4).

    Explicit ``exit_class`` attributes win; known transient network/timeout/LLM
    client errors map to ``infra`` (retryable); everything else is conservative
    ``hard_contract`` (never retried).
    """
    explicit = getattr(exc, "exit_class", None)
    if isinstance(explicit, str) and explicit.strip():
        return explicit.strip().lower()
    if isinstance(exc, (TimeoutError, ConnectionError)):
        return "infra"
    for cls in type(exc).__mro__:
        if cls.__name__ in _TRANSIENT_EXCEPTION_NAMES:
            return "infra"
    return "hard_contract"


def _call_with_retries(call: Callable[[], StageResult], max_retries: int, stage: Stage) -> StageResult:
    """Invoke a stage executor up to ``max_retries + 1`` times (H-2).

    P-387 (S-4): exceptions raised by the executor are converted to a failed
    ``StageResult`` with an explicit ``exit_class`` before the retry decision,
    so transient errors retry while deterministic ones (``ModuleExtractionError``
    and unknown errors) fail closed without burning another full stage.
    """
    attempts = max(1, int(max_retries) + 1)
    result: StageResult | None = None
    for attempt in range(attempts):
        try:
            result = call()
        except Exception as exc:  # noqa: BLE001 - classified + logged below
            exit_class = _exception_exit_class(exc)
            logger.warning(
                "Stage %s raised %s (%s) — exit_class=%s",
                stage.name,
                type(exc).__name__,
                exc,
                exit_class,
                exc_info=True,
            )
            result = StageResult(
                stage=stage,
                status=StageStatus.FAILED,
                artifacts=(),
                error=str(exc),
                decision="retry",
                exit_class=exit_class,
            )
        if result.status is not StageStatus.FAILED:
            return result
        if not should_retry(result.exit_class):
            logger.warning(
                "Stage %s failed with exit_class=%s — not retrying",
                stage.name, result.exit_class,
            )
            return result
        if attempt + 1 < attempts:
            logger.warning(
                "Stage %s failed (attempt %d/%d) — retrying",
                stage.name,
                attempt + 1,
                attempts,
            )
    assert result is not None
    return result


def execute_stage(
    stage: Stage,
    *,
    run_dir: Path,
    run_id: str,
    config: RCConfig,
    adapters: AdapterBundle,
    auto_approve_gates: bool = False,
    hooks: Any = None,
) -> StageResult:
    """Execute one pipeline stage, validate outputs, and apply gate logic."""

    # --- HITL pre-stage hook ---
    hitl_result = _run_hitl_pre_stage(stage, run_dir, adapters, config=config)
    if hitl_result is not None:
        return hitl_result

    # P-287: lifecycle hook after the HITL pre-stage decision, before work.
    if hooks is not None:
        try:
            hooks.emit(
                "stage.pre",
                stage=int(stage),
                stage_name=stage.name,
                status="running",
            )
        except Exception as exc:  # noqa: BLE001 - hooks never break a stage
            from researchclaw.pipeline.hook_runtime import HookBlocked

            if isinstance(exc, HookBlocked):
                return StageResult(
                    stage=stage,
                    status=StageStatus.FAILED,
                    artifacts=(),
                    error=str(exc),
                    decision="retry",
                    exit_class="hook_blocked",
                )
            logger.warning("stage.pre hook dispatch failed", exc_info=True)

    stage_dir = run_dir / f"stage-{int(stage):02d}"
    stage_dir.mkdir(parents=True, exist_ok=True)
    _t_health_start = _time.monotonic()
    contract: StageContract = CONTRACTS[stage]

    if contract.input_files:
        for input_file in contract.input_files:
            found = _read_prior_artifact(run_dir, input_file)
            if found is None:
                result = StageResult(
                    stage=stage,
                    status=StageStatus.FAILED,
                    artifacts=(),
                    error=f"Missing input: {input_file} (required by {stage.name})",
                    decision="retry",
                )
                _write_stage_meta(stage_dir, stage, run_id, result)
                return result

    bridge = config.openclaw_bridge
    if bridge.use_message and config.notifications.on_stage_start:
        _notify_safely(
            adapters,
            config.notifications.channel,
            f"stage-{int(stage):02d}-start",
            f"Starting {stage.name}",
        )
    if bridge.use_memory:
        _remember_safely(adapters, "stages", f"{run_id}:{int(stage)}:running")

    llm = None
    try:
        if config.llm.provider == "acp":
            # P-319: scope the agent session to this run and keep tool writes
            # inside the run directory.
            llm = create_llm_client(config, run_id=run_id, cwd=str(run_dir))
        else:
            candidate = LLMClient.from_rc_config(config)
            if candidate.config.base_url and candidate.config.api_key:
                llm = candidate
    except Exception as _llm_exc:  # noqa: BLE001
        logger.warning("LLM client creation failed: %s", _llm_exc)
        llm = None

    # P-277 (D-277-2): record digest-only prompt/response pairs for lineage.
    if llm is not None:
        try:
            from researchclaw.evidence.llm_trace import TracingLLM

            llm = TracingLLM(llm, stage_dir)
        except Exception:  # noqa: BLE001 - tracing must not break a stage
            logger.debug("LLM trace wrapper unavailable", exc_info=True)

    try:
        _ = advance(stage, StageStatus.PENDING, TransitionEvent.START)
        executor = _STAGE_EXECUTORS[stage]
        prompts = PromptManager(
            config.prompts.custom_file or None,  # type: ignore[attr-defined]
            domain=_prompt_bank_domain_from_config(config),
            extra_prompts={
                stage_key: path_or_text
                for stage_key, path_or_text in getattr(config.prompts, "extra_prompts", ())  # type: ignore[attr-defined]
            } or None,
        )
        def _invoke() -> StageResult:
            try:
                return executor(
                    stage_dir, run_dir, config, adapters, llm=llm, prompts=prompts
                )
            except TypeError as exc:
                if "unexpected keyword argument 'prompts'" not in str(exc):
                    raise
                return executor(stage_dir, run_dir, config, adapters, llm=llm)

        result = _call_with_retries(_invoke, contract.max_retries, stage)
    except Exception as exc:  # noqa: BLE001
        logger.exception("Stage %s failed", stage.name)
        result = StageResult(
            stage=stage,
            status=StageStatus.FAILED,
            artifacts=(),
            error=str(exc),
            decision="retry",
            exit_class=_exception_exit_class(exc),
        )

    if result.status == StageStatus.DONE:
        for output_file in _select_output_files(contract, config):
            if output_file.endswith("/"):
                path = stage_dir / output_file.rstrip("/")
                if not path.is_dir() or not any(path.iterdir()):
                    result = StageResult(
                        stage=stage,
                        status=StageStatus.FAILED,
                        artifacts=result.artifacts,
                        error=f"Missing output directory: {output_file}",
                        decision="retry",
                        evidence_refs=result.evidence_refs,
                    )
                    break
            else:
                path = stage_dir / output_file
                if not path.exists() or path.stat().st_size == 0:
                    result = StageResult(
                        stage=stage,
                        status=StageStatus.FAILED,
                        artifacts=result.artifacts,
                        error=f"Missing or empty output: {output_file}",
                        decision="retry",
                        evidence_refs=result.evidence_refs,
                    )
                    break

    # --- MetaClaw PRM quality gate evaluation ---
    try:
        mc_bridge = getattr(config, "metaclaw_bridge", None)
        if (
            mc_bridge
            and getattr(mc_bridge, "enabled", False)
            and result.status == StageStatus.DONE
        ):
            mc_prm = getattr(mc_bridge, "prm", None)
            if mc_prm and getattr(mc_prm, "enabled", False):
                prm_stages = getattr(mc_prm, "gate_stages", (5, 9, 15, 20))
                if int(stage) in prm_stages:
                    from researchclaw.metaclaw_bridge.prm_gate import ResearchPRMGate

                    prm_gate = ResearchPRMGate.from_bridge_config(mc_prm)
                    if prm_gate is not None:
                        # Read stage output for PRM evaluation
                        output_text = ""
                        for art in result.artifacts:
                            art_path = stage_dir / art
                            if art_path.exists() and art_path.is_file():
                                try:
                                    output_text += art_path.read_text(encoding="utf-8")[:4000]
                                except (UnicodeDecodeError, OSError):
                                    pass
                        if output_text:
                            prm_score = prm_gate.evaluate_stage(int(stage), output_text)
                            logger.info(
                                "MetaClaw PRM score for stage %d: %.1f",
                                int(stage),
                                prm_score,
                            )
                            # Write PRM score to stage health
                            import json as _prm_json

                            prm_report = {
                                "stage": int(stage),
                                "prm_score": prm_score,
                                "model": prm_gate.model,
                                "votes": prm_gate.votes,
                            }
                            (stage_dir / "prm_score.json").write_text(
                                _prm_json.dumps(prm_report, indent=2),
                                encoding="utf-8",
                            )
                            # If PRM score is -1 (fail), mark stage as failed
                            if prm_score == -1.0:
                                logger.warning(
                                    "MetaClaw PRM rejected stage %d output",
                                    int(stage),
                                )
                                result = StageResult(
                                    stage=result.stage,
                                    status=StageStatus.FAILED,
                                    artifacts=result.artifacts,
                                    error="PRM quality gate: output below quality threshold",
                                    decision="retry",
                                    evidence_refs=result.evidence_refs,
                                )
    except Exception:  # noqa: BLE001
        logger.warning("MetaClaw PRM evaluation failed (non-blocking)")

    profile_name = (
        getattr(getattr(config, "project", None), "profile", None) or None
    )
    if gate_required(
        stage,
        config.security.hitl_required_stages,
        profile=profile_name,
    ):
        if auto_approve_gates:
            if bridge.use_memory:
                _remember_safely(
                    adapters, "gates", f"{run_id}:{int(stage)}:auto-approved"
                )
        else:
            result = StageResult(
                stage=result.stage,
                status=StageStatus.BLOCKED_APPROVAL,
                artifacts=result.artifacts,
                error=result.error,
                decision="block",
                evidence_refs=result.evidence_refs,
            )
            if bridge.use_message and config.notifications.on_gate_required:
                _notify_safely(
                    adapters,
                    config.notifications.channel,
                    f"gate-{int(stage):02d}",
                    f"Approval required for {stage.name}",
                )

    if bridge.use_memory:
        _remember_safely(
            adapters, "stages", f"{run_id}:{int(stage)}:{result.status.value}"
        )

    _write_stage_meta(stage_dir, stage, run_id, result)

    _t_health_end = _time.monotonic()
    stage_health = {
        "stage_id": f"{int(stage):02d}-{stage.name.lower()}",
        "run_id": run_id,
        "duration_sec": round(_t_health_end - _t_health_start, 2),
        "status": result.status.value,
        "artifacts_count": len(result.artifacts),
        "error": result.error,
        "timestamp": _utcnow_iso(),
    }
    try:
        (stage_dir / "stage_health.json").write_text(
            json.dumps(stage_health, indent=2), encoding="utf-8"
        )
    except OSError:
        pass

    # P-266: Stage 10 derives a resume handoff so a retry can be briefed with
    # facts (completed/pending modules, last round) instead of replaying the
    # journal.  Other stages do not resume mid-flight, so skip them.
    if stage == Stage.CODE_GENERATION:
        write_handoff(
            stage_dir,
            stage_id=stage_health["stage_id"],
            status=result.status.value,
            artifacts=result.artifacts,
        )

    # --- HITL post-stage hook ---
    result = _run_hitl_post_stage(stage, result, run_dir, adapters, config=config)

    return result

"""Stage 9: Experiment design."""

from __future__ import annotations

import json
import logging
import re
from pathlib import Path
from typing import Any

import yaml

from researchclaw.adapters import AdapterBundle
from researchclaw.config import RCConfig
from researchclaw.llm.client import LLMClient
from researchclaw.pipeline._helpers import (
    StageResult,
    _build_context_preamble,
    _chat_with_prompt,
    _extract_yaml_block,
    _get_evolution_overlay,
    _load_hardware_profile,
    _read_prior_artifact,
    _safe_json_loads,
    _utcnow_iso,
)
from researchclaw.pipeline.codegen_evidence import is_placeholder_metric
from researchclaw.pipeline.metric_contract import validate_metric_definition
from researchclaw.pipeline.stages import Stage, StageStatus
from researchclaw.prompts import PromptManager

logger = logging.getLogger(__name__)

# P-401 (U-1..U-4): Stage 09 experiment-plan truncation recovery and diagnostics.
EXPERIMENT_DESIGN_TRUNCATION_RECOVERY_ENABLED = True
EXPERIMENT_DESIGN_DEFAULT_MAX_TOKENS = 16384
EXPERIMENT_DESIGN_RECOVERY_MAX_TOKENS = 32768
EXPERIMENT_DESIGN_MAX_CALL_ATTEMPTS = 2


def _is_truncated_response(resp: Any) -> bool:
    """P-401: detect a truncated Stage 09 plan response."""
    return bool(getattr(resp, "truncated", False)) or (
        getattr(resp, "finish_reason", None) == "length"
    )


def _write_plan_meta(stage_dir: Path, payload: dict[str, Any]) -> None:
    (stage_dir / "plan_meta.json").write_text(
        json.dumps(payload, indent=2),
        encoding="utf-8",
    )


def _write_plan_search_report(
    run_dir: Path, plan: Any, budget_usd: float
) -> dict | None:
    """G8b: write a budget-bounded candidate report for the experiment nodes.

    This is read-only with respect to ``exp_plan.yaml``: it never drops a
    condition, it only records what fits in the plan budget.
    """
    try:
        if not isinstance(plan, dict):
            return None
        from researchclaw.plan import search_experiment_candidates
        from researchclaw.plan.store import plan_dir

        nodes = [
            node
            for node in (plan.get("nodes") or [])
            if isinstance(node, dict) and node.get("type") == "experiment"
        ]
        candidates = [
            {
                "id": str(node.get("id")),
                "estimated_usd": float(
                    (node.get("budget") or {}).get("usd", 0.0) or 0.0
                ),
                "score": 1.0 / (index + 1),
            }
            for index, node in enumerate(nodes)
        ]
        report = search_experiment_candidates(
            candidates, budget_usd=float(budget_usd or 0.0)
        )
        report["generated_at"] = _utcnow_iso()
        path = plan_dir(run_dir) / "search.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(report, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        return report
    except Exception:  # noqa: BLE001 - planning must not break the stage
        logger.warning("ResearchPlan search report failed at Stage 9", exc_info=True)
        return None


def _normalize_plan_field(value: Any) -> list:
    """Normalize a plan field (baselines, proposed_methods, ablations, datasets)
    from any shape the LLM might produce into a flat list of items.

    Handles: list[str], list[dict], dict[str, Any], str, None.
    When the input is a dict, we preserve the full structure by converting each
    key-value pair into a dict item (with at least a 'name' key), rather than
    discarding either keys or values.
    """
    if value is None:
        return []
    if isinstance(value, str):
        return [value] if value.strip() else []
    if isinstance(value, dict):
        result = []
        for k, v in value.items():
            if isinstance(v, dict):
                # e.g. {"baseline_1": {"params": ...}} -> {"name": "baseline_1", "params": ...}
                item = dict(v)
                item.setdefault("name", str(k))
                result.append(item)
            else:
                # e.g. {"baseline_1": "description"} -> {"name": "baseline_1", "description": str(v)}
                result.append({"name": str(k), "description": str(v) if v else ""})
        return result
    if isinstance(value, list):
        return list(value)
    return [value]


def _plan_field_names(items: list) -> list[str]:
    """Extract string names from a normalized plan field for display/dedup."""
    result = []
    for item in items:
        if isinstance(item, dict):
            result.append(item.get("name", str(item)))
        else:
            result.append(str(item))
    return result


def _metric_contract_gap(plan: Any) -> str:
    """Metric-contract gap in an experiment plan (B-38 M2-A).

    ``metrics_missing`` means the plan never declared one; ``metrics_placeholder``
    means it only declared the generic config default.  Both must pause Stage 9
    before a placeholder reaches the entrypoint and the evidence gate.
    """
    if not isinstance(plan, dict):
        return "metrics_missing"
    names = [
        str(name).strip()
        for name in _plan_field_names(_normalize_plan_field(plan.get("metrics")))
        if str(name).strip()
    ]
    if any(not is_placeholder_metric(name) for name in names):
        return ""
    return "metrics_placeholder" if names else "metrics_missing"


def _non_empty(value: Any) -> bool:
    """True when a control/ground-truth slot actually carries content."""
    if value is None:
        return False
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, (list, tuple, dict)):
        return bool(value)
    return True


def _ground_truth_blocks(plan: dict[str, Any]) -> list[dict[str, Any]]:
    """收集真值声明：顶层 ``ground_truth`` + 每个 dataset 的嵌套块。

    B-42 P-372：现场两个 run（p346 / p343）都把真值写在
    ``datasets[].ground_truth``（键为 ``true_changepoint_time`` 这类），只读
    顶层会把「已声明」误判成「缺失」。
    """
    blocks: list[dict[str, Any]] = []
    top = plan.get("ground_truth")
    if isinstance(top, dict):
        blocks.append(top)
    datasets = plan.get("datasets")
    if isinstance(datasets, (list, tuple)):
        for item in datasets:
            if not isinstance(item, dict):
                continue
            nested = item.get("ground_truth")
            if isinstance(nested, dict):
                blocks.append(nested)
    return blocks


def _ground_truth_defined(plan: dict[str, Any]) -> bool:
    """顶层必须给 ``definition``；嵌套形态只要求任一非空条目（键名随域而定）。"""
    top = plan.get("ground_truth")
    if isinstance(top, dict) and str(top.get("definition") or "").strip():
        return True
    datasets = plan.get("datasets")
    if isinstance(datasets, (list, tuple)):
        for item in datasets:
            if not isinstance(item, dict):
                continue
            nested = item.get("ground_truth")
            if isinstance(nested, dict) and any(
                _non_empty(value) for value in nested.values()
            ):
                return True
    return False


def identifiability_gaps(plan: Any) -> tuple[list[str], list[str]]:
    """B-42 U-1 (P-363, revised P-372): split missing declarations.

    Returns ``(unrecoverable, recoverable)``:

    * **unrecoverable** — a null result would be uninterpretable: a missing
      positive/negative control, a missing baseline, or no ground-truth
      declaration at all (neither top-level nor any ``datasets[].ground_truth``).
      The caller **pauses**; a human must add the control or disable the gate.
    * **recoverable** — seeds, the metric tolerance and the ground-truth
      ambiguity rule can be settled at analysis time without changing the
      design, so the caller records a warning instead of blocking (P-348
      precedent: never gate on a declaration the generation side does not
      reliably produce).

    P-372 moved ``ambiguity_rule`` from unrecoverable to recoverable and made
    the ground-truth check shape-tolerant: both field plans declare the truth
    as ``datasets[].ground_truth`` and neither declares a near-miss rule.

    Pure function over the parsed ``exp_plan`` mapping.
    """
    unrecoverable: list[str] = []
    recoverable: list[str] = []
    if not isinstance(plan, dict):
        return (["plan"], recoverable)

    controls = plan.get("controls")
    controls = controls if isinstance(controls, dict) else {}
    for key in ("positive", "negative"):
        if not _non_empty(controls.get(key)):
            unrecoverable.append(f"controls.{key}")

    if not _normalize_plan_field(plan.get("baselines")):
        unrecoverable.append("baselines")

    truth_blocks = _ground_truth_blocks(plan)
    if not _ground_truth_defined(plan):
        unrecoverable.append("ground_truth.definition")
    elif not any(str(block.get("ambiguity_rule") or "").strip() for block in truth_blocks):
        recoverable.append("ground_truth.ambiguity_rule")

    power = plan.get("power")
    power = power if isinstance(power, dict) else {}
    if not _non_empty(power.get("seeds")):
        recoverable.append("power.seeds")

    metric_definition = plan.get("metric_definition")
    metric_definition = (
        metric_definition if isinstance(metric_definition, dict) else {}
    )
    if not _non_empty(metric_definition.get("tolerance")):
        recoverable.append("metric_definition.tolerance")

    return (unrecoverable, recoverable)


def _strict_yaml_retry_prompt(topic: str) -> str:
    """BUG-12 strict retry prompt — must keep the B-42 identifiability keys.

    The primary prompt asks for ``controls`` / ``ground_truth`` in addition to
    the eight classic keys.  The retry used to ask for those eight
    list-of-strings keys only, so any run that fell back to it produced a plan
    without controls and was paused by the Stage 09 identifiability gate
    (P-374: C-station field run — primary reply truncated at 4096 tokens,
    retry returned the eight-key skeleton, U-1 paused on ``controls``).
    """
    return (
        "Output ONLY valid YAML. No prose, no markdown fences, no explanation.\n"
        f"Topic: {topic}\n"
        "Required keys: baselines, proposed_methods, ablations, datasets, "
        "metrics, objectives, risks, compute_budget, controls, ground_truth, "
        "metric_definition, power.\n"
        "- baselines, proposed_methods, ablations, datasets, metrics, "
        "objectives, risks: list of strings.\n"
        "- compute_budget: object.\n"
        "- controls: object with positive and negative sub-objects, each "
        "shaped {condition_ref: a name that also appears in baselines/"
        "proposed_methods/ablations, expected_direction: increase|no_effect}.\n"
        "- ground_truth: object with definition (how the label is produced) "
        "and ambiguity_rule (how near misses are judged).\n"
        "- metric_definition: object with primary_metric (must exactly match "
        "one entry in metrics), direction (maximize|minimize), optional "
        "baseline/canary (numbers), name (string) and tolerance (number).\n"
        "- power: object with seeds (integer).\n"
    )


def _execute_experiment_design(
    stage_dir: Path,
    run_dir: Path,
    config: RCConfig,
    adapters: AdapterBundle,
    *,
    llm: LLMClient | None = None,
    prompts: PromptManager | None = None,
) -> StageResult:
    hypotheses = _read_prior_artifact(run_dir, "hypotheses.md") or ""
    preamble = _build_context_preamble(
        config, run_dir, include_goal=True, include_hypotheses=True
    )
    plan: dict[str, Any] | None = None
    # P-372: 计划来源。BUG-12 兜底 plan 是占位设计（无 controls / 真值），
    # 对它跑可识别性门只会把「LLM 输出 YAML 失败」升级成一次暂停，因此
    # 兜底路径只留痕、不判档（判档只针对模型自己生成的计划）。
    _plan_source = "llm"
    # P-401: generation diagnostics (only populated on the LLM path when the
    # truncation-recovery switch is enabled).
    _generation_meta: dict[str, Any] = {}

    # ── Domain detection ──────────────────────────────────────────────────
    # Detect the research domain early so we can adapt experiment design
    # and code generation. For ML domains, existing behavior is unchanged.
    _domain_profile = None
    try:
        from researchclaw.domains.detector import detect_domain as _detect_domain_adv
        _domain_profile = _detect_domain_adv(
            topic=config.research.topic,
            hypotheses=hypotheses,
        )
        logger.info(
            "Domain detected: %s (%s)",
            _domain_profile.display_name,
            _domain_profile.domain_id,
        )
        # Persist domain profile for Stage 10
        import json as _json_dd
        (stage_dir / "domain_profile.json").write_text(
            _json_dd.dumps({
                "domain_id": _domain_profile.domain_id,
                "display_name": _domain_profile.display_name,
                "experiment_paradigm": _domain_profile.experiment_paradigm,
                "core_libraries": _domain_profile.core_libraries,
                "gpu_required": _domain_profile.gpu_required,
            }, indent=2),
            encoding="utf-8",
        )
    except Exception:  # noqa: BLE001
        logger.debug("Domain detection unavailable", exc_info=True)

    # --- Domain-specific experiment design context (YAML-driven overlay) ---
    # For ML and HEP, the active prompt bank is already domain-native so we
    # leave this empty. For other profiles (biology, physics, economics, …)
    # the GenericPromptAdapter injects YAML-defined guidance here.
    _domain_design_context = ""
    if _domain_profile is not None:
        try:
            from researchclaw.domains.prompt_adapter import get_adapter as _get_prompt_adapter
            _adapter = _get_prompt_adapter(_domain_profile)
            _design_blocks = _adapter.get_experiment_design_blocks(
                {"topic": config.research.topic}
            )
            if _design_blocks.experiment_design_context:
                _domain_design_context = (
                    "## Domain-Specific Experiment Guidelines\n"
                    + _design_blocks.experiment_design_context
                    + "\n\n"
                )
                if _design_blocks.statistical_test_guidance:
                    _domain_design_context += (
                        "## Statistical Analysis Guidance\n"
                        + _design_blocks.statistical_test_guidance + "\n\n"
                    )
                logger.info(
                    "ExperimentDesign: injecting YAML-driven domain context for %s",
                    _domain_profile.domain_id,
                )
        except Exception:  # noqa: BLE001
            logger.debug("Domain experiment design context unavailable", exc_info=True)

    if llm is not None:
        _pm = prompts or PromptManager()
        # Pass dataset_guidance block for experiment design
        try:
            _dg_block = _pm.block("dataset_guidance")
        except (KeyError, Exception):  # noqa: BLE001
            _dg_block = ""
        # I-08: Inject RL step guidance for RL topics
        _rl_kws = ("reinforcement learning", "ppo", "sac", "td3", "ddpg",
                    "dqn", "mujoco", "continuous control", "actor-critic",
                    "policy gradient", "exploration bonus")
        _is_rl_topic = any(kw in config.research.topic.lower() for kw in _rl_kws)
        if _is_rl_topic:
            try:
                _dg_block += _pm.block("rl_step_guidance")
            except Exception:  # noqa: BLE001
                pass
            # Improvement G: For RL with short budget, constrain to classic control
            if config.experiment.time_budget_sec <= 3600:
                _dg_block += (
                    "\n\n## RL TIME CONSTRAINT (MANDATORY):\n"
                    f"Your time budget is {config.experiment.time_budget_sec}s (≤ 3600s).\n"
                    "You MUST use ONLY classic control environments: "
                    "CartPole-v1, Pendulum-v1, MountainCar-v0, Acrobot-v1, LunarLander-v3.\n"
                    "Do NOT use MuJoCo (HalfCheetah, Hopper, Walker2d, Ant, Humanoid) — "
                    "they require >5000s for meaningful training.\n"
                )
            if config.experiment.time_budget_sec <= 1800:
                _dg_block += (
                    "Time budget ≤ 1800s: use ONLY CartPole-v1 or Pendulum-v1 "
                    "(the simplest environments).\n"
                )
        # F-01: Inject framework docs for experiment design
        try:
            from researchclaw.data import detect_frameworks, load_framework_docs
            _fw_ids = detect_frameworks(config.research.topic, hypotheses)
            if _fw_ids:
                _fw_docs = load_framework_docs(_fw_ids, max_chars=4000)
                if _fw_docs:
                    _dg_block += _fw_docs
        except Exception:  # noqa: BLE001
            pass
        # Improvement A: Compute hardware profile + per-condition budget
        _hw_profile_str = (
            "- GPU: NVIDIA RTX 6000 Ada (49140 MB VRAM)\n"
            "- GPU count: 1\n"
            "- CPU: shared server"
        )
        _per_condition_sec = int(config.experiment.time_budget_sec * 0.7 / 6)
        _tier1 = "CIFAR-10, CIFAR-100, MNIST, FashionMNIST, STL-10, SVHN"

        _overlay = _get_evolution_overlay(run_dir, "experiment_design")
        sp = _pm.for_stage(
            "experiment_design",
            evolution_overlay=_overlay,
            preamble=preamble,
            hypotheses=hypotheses,
            dataset_guidance=_dg_block,
            domain_design_context=_domain_design_context,
            time_budget_sec=config.experiment.time_budget_sec,
            metric_key=config.experiment.metric_key,
            metric_direction=config.experiment.metric_direction,
            hardware_profile=_hw_profile_str,
            per_condition_budget_sec=_per_condition_sec,
            available_tier1_datasets=_tier1,
        )
        _recovery_enabled = bool(EXPERIMENT_DESIGN_TRUNCATION_RECOVERY_ENABLED)
        _attempt_max_tokens = (
            max(int(sp.max_tokens or 0), EXPERIMENT_DESIGN_DEFAULT_MAX_TOKENS)
            if _recovery_enabled
            else sp.max_tokens
        )
        _plan_attempts = 0
        _max_tokens_tried: list[int] = []
        if _recovery_enabled:
            _generation_meta = {
                "attempts": 0,
                "max_tokens_tried": [],
                "finish_reason": None,
                "truncated": False,
                "completion_tokens": 0,
                "truncation_detected": False,
                "truncation_recovered": False,
            }

        def _record_plan_response(response: Any) -> None:
            if not _recovery_enabled:
                return
            _generation_meta["finish_reason"] = (
                getattr(response, "finish_reason", None) or None
            )
            _generation_meta["truncated"] = _is_truncated_response(response)
            _generation_meta["completion_tokens"] = int(
                getattr(response, "completion_tokens", 0) or 0
            )

        def _truncated_exhausted_result(stage_dir: Path, detail: str) -> StageResult:
            payload = {
                "outcome": "truncated_exhausted",
                "error_code": "E_PLAN_TRUNCATED",
                "attempts": _plan_attempts,
                "max_tokens_tried": list(_max_tokens_tried),
                "finish_reason": _generation_meta.get("finish_reason"),
                "truncated": True,
                "completion_tokens": _generation_meta.get("completion_tokens", 0),
                "truncation_detected": True,
                "truncation_recovered": False,
                "next_action": (
                    "Retry Stage 09 after checking output budget/provider limits; "
                    "a truncated plan is never passed to the identifiability or "
                    "metric_contract gates."
                ),
            }
            _write_plan_meta(stage_dir, payload)
            logger.error(
                "Stage 09: experiment plan output truncated (attempts=%d, "
                "max_tokens_tried=%s, finish_reason=%s, completion_tokens=%s) — %s",
                _plan_attempts,
                _max_tokens_tried,
                _generation_meta.get("finish_reason"),
                _generation_meta.get("completion_tokens", 0),
                detail,
            )
            return StageResult(
                stage=Stage.EXPERIMENT_DESIGN,
                status=StageStatus.PAUSED,
                artifacts=("plan_meta.json",),
                error=(
                    "E_PLAN_TRUNCATED: experiment plan output was truncated "
                    f"({detail}); attempts={_plan_attempts}, "
                    f"max_tokens_tried={_max_tokens_tried}, "
                    f"finish_reason={_generation_meta.get('finish_reason')!r}"
                ),
                evidence_refs=("stage-09/plan_meta.json",),
                decision="plan_truncated",
            )

        resp = _chat_with_prompt(
            llm,
            sp.system,
            sp.user,
            json_mode=sp.json_mode,
            max_tokens=_attempt_max_tokens,
        )
        _plan_attempts += 1
        _max_tokens_tried.append(_attempt_max_tokens)
        _record_plan_response(resp)
        if _recovery_enabled and _is_truncated_response(resp):
            _generation_meta["truncation_detected"] = True
            while (
                _plan_attempts < EXPERIMENT_DESIGN_MAX_CALL_ATTEMPTS
                and int(_attempt_max_tokens or 0) < EXPERIMENT_DESIGN_RECOVERY_MAX_TOKENS
            ):
                logger.warning(
                    "Stage 09: experiment plan output truncated (attempt %d/%d, "
                    "max_tokens=%s, finish_reason=%s, completion_tokens=%s) — "
                    "retrying with max_tokens=%d",
                    _plan_attempts,
                    EXPERIMENT_DESIGN_MAX_CALL_ATTEMPTS,
                    _attempt_max_tokens,
                    _generation_meta.get("finish_reason"),
                    _generation_meta.get("completion_tokens", 0),
                    EXPERIMENT_DESIGN_RECOVERY_MAX_TOKENS,
                )
                _attempt_max_tokens = EXPERIMENT_DESIGN_RECOVERY_MAX_TOKENS
                try:
                    resp = _chat_with_prompt(
                        llm,
                        sp.system,
                        sp.user,
                        json_mode=sp.json_mode,
                        max_tokens=_attempt_max_tokens,
                    )
                except Exception as exc:  # noqa: BLE001
                    _write_plan_meta(
                        stage_dir,
                        {
                            "outcome": "truncated_retry_error",
                            "error_code": "E_PLAN_TRUNCATED",
                            "attempts": _plan_attempts,
                            "max_tokens_tried": list(_max_tokens_tried)
                            + [_attempt_max_tokens],
                            "finish_reason": _generation_meta.get("finish_reason"),
                            "truncated": True,
                            "completion_tokens": _generation_meta.get(
                                "completion_tokens", 0
                            ),
                            "truncation_detected": True,
                            "truncation_recovered": False,
                            "retry_error": str(exc),
                        },
                    )
                    logger.error(
                        "Stage 09: truncation recovery call failed: %s", exc
                    )
                    return StageResult(
                        stage=Stage.EXPERIMENT_DESIGN,
                        status=StageStatus.PAUSED,
                        artifacts=("plan_meta.json",),
                        error=(
                            "E_PLAN_TRUNCATED: truncation recovery call failed: "
                            f"{exc}"
                        ),
                        evidence_refs=("stage-09/plan_meta.json",),
                        decision="plan_truncated",
                    )
                _plan_attempts += 1
                _max_tokens_tried.append(_attempt_max_tokens)
                _record_plan_response(resp)
                if not _is_truncated_response(resp):
                    _generation_meta["truncation_recovered"] = True
                    break
        if _recovery_enabled:
            _generation_meta["attempts"] = _plan_attempts
            _generation_meta["max_tokens_tried"] = list(_max_tokens_tried)
        if _recovery_enabled and _is_truncated_response(resp):
            return _truncated_exhausted_result(
                stage_dir,
                "retry ladder exhausted",
            )
        raw_yaml = _extract_yaml_block(resp.content)
        try:
            parsed = yaml.safe_load(raw_yaml)
        except yaml.YAMLError:
            parsed = None
        # Fallback: reasoning models sometimes emit the YAML without fences
        # or wrapped in prose. Try parsing the whole response as YAML.
        if not isinstance(parsed, dict):
            try:
                parsed = yaml.safe_load(resp.content)
            except yaml.YAMLError:
                pass
        # Last fallback: try to find any YAML-like dict in the response
        if not isinstance(parsed, dict):
            import re as _re_yaml

            # Look for lines starting with known keys
            _yaml_lines = []
            _capturing = False
            for line in resp.content.splitlines():
                if _re_yaml.match(
                    r"^(baselines|proposed_methods|ablations|datasets|"
                    r"metrics|objectives|risks|compute_budget)\s*:",
                    line,
                ):
                    _capturing = True
                if _capturing:
                    if line.strip() == "" or line.startswith("```"):
                        continue
                    if line.startswith("#") or line.startswith("**"):
                        continue
                    _yaml_lines.append(line)
            if _yaml_lines:
                try:
                    parsed = yaml.safe_load("\n".join(_yaml_lines))
                except yaml.YAMLError:
                    pass
        if isinstance(parsed, dict):
            plan = parsed
            # P-177: a dict without proposed_methods is a contract violation,
            # not a parse failure; repair before the consistency check.
            try:
                from researchclaw.plan.exp_plan import ensure_methods

                plan = ensure_methods(
                    plan,
                    llm=llm,
                    topic=config.research.topic,
                    hypotheses=hypotheses,
                )
            except Exception:  # noqa: BLE001 - repair must not break the stage
                logger.warning(
                    "Stage 09: exp_plan contract repair failed", exc_info=True
                )
        else:
            logger.warning(
                "Stage 09: LLM response could not be parsed as YAML "
                "(len=%d, first 200 chars: %s). Content extraction method "
                "returned: %s",
                len(resp.content),
                resp.content[:200],
                raw_yaml[:200] if raw_yaml else "<empty>",
            )
            # BUG-12: Retry with a stricter, shorter prompt
            if llm is not None:
                logger.info("Stage 09: Retrying with strict YAML-only prompt...")
                _retry_prompt = _strict_yaml_retry_prompt(config.research.topic)
                _strict_budget = (
                    EXPERIMENT_DESIGN_DEFAULT_MAX_TOKENS
                    if _recovery_enabled
                    else 8192
                )
                _retry_resp = _chat_with_prompt(
                    llm,
                    "You output ONLY valid YAML. Nothing else.",
                    _retry_prompt,
                    max_tokens=_strict_budget,
                )
                if _recovery_enabled and _is_truncated_response(_retry_resp):
                    _record_plan_response(_retry_resp)
                    _generation_meta["truncation_detected"] = True
                    _generation_meta["truncation_recovered"] = False
                    _generation_meta["attempts"] = _plan_attempts
                    _generation_meta["max_tokens_tried"] = list(_max_tokens_tried)
                    return _truncated_exhausted_result(
                        stage_dir,
                        "strict YAML retry also truncated",
                    )
                try:
                    _retry_parsed = yaml.safe_load(_retry_resp.content)
                    if isinstance(_retry_parsed, dict):
                        plan = _retry_parsed
                        logger.info("Stage 09: Strict YAML retry succeeded.")
                except yaml.YAMLError:
                    pass

    # BUG-12: Fallback 4 — extract method/baseline names from Stage 8 hypotheses
    if plan is None:
        _hyp_text = _read_prior_artifact(run_dir, "hypotheses.md") or ""
        if _hyp_text:
            import re as _re_hyp
            # Extract method-like names from hypothesis text
            _method_candidates = _re_hyp.findall(
                r"(?:proposed|our|novel|new)\s+(?:method|approach|algorithm|framework|model)[:\s]+[\"']?([A-Za-z][\w-]+)",
                _hyp_text, _re_hyp.IGNORECASE,
            )
            _baseline_candidates = _re_hyp.findall(
                r"(?:baseline|compare|existing|standard|traditional)\s+(?:method|approach|model)?[:\s]+[\"']?([A-Za-z][\w-]+)",
                _hyp_text, _re_hyp.IGNORECASE,
            )
            if _method_candidates or _baseline_candidates:
                logger.info(
                    "Stage 09: Extracted names from hypotheses: methods=%s, baselines=%s",
                    _method_candidates[:3], _baseline_candidates[:3],
                )
                plan = {
                    "topic": config.research.topic,
                    "generated": _utcnow_iso(),
                    "objectives": ["Evaluate hypotheses with controlled experiments"],
                    "datasets": ["primary_dataset"],
                    "baselines": _baseline_candidates[:3] or ["baseline_1", "baseline_2"],
                    "proposed_methods": _method_candidates[:3] or ["proposed_method"],
                    "ablations": ["without_key_component", "simplified_version"],
                    "metrics": [config.experiment.metric_key, "secondary_metric"],
                    "risks": ["validity threats", "confounding variables"],
                    "compute_budget": {"max_gpu": 1, "max_hours": 4},
                }
                _plan_source = "fallback_hypotheses"

    if plan is None:
        # BUG-12: Use domain-aware names instead of fully generic placeholders
        _topic_prefix = config.research.topic.split()[0] if config.research.topic else "method"
        logger.warning(
            "Stage 09: LLM failed to produce valid experiment plan YAML. "
            "Using topic-derived fallback."
        )
        plan = {
            "topic": config.research.topic,
            "generated": _utcnow_iso(),
            "objectives": ["Evaluate hypotheses with controlled experiments"],
            "datasets": ["primary_dataset", "secondary_dataset"],
            "baselines": [f"{_topic_prefix}_baseline_1", f"{_topic_prefix}_baseline_2"],
            "proposed_methods": [f"{_topic_prefix}_proposed", f"{_topic_prefix}_variant"],
            "ablations": ["without_key_component", "simplified_version"],
            "metrics": [config.experiment.metric_key, "secondary_metric"],
            "risks": ["validity threats", "confounding variables"],
            "compute_budget": {"max_gpu": 1, "max_hours": 4},
        }
        _plan_source = "fallback_topic"

    # Schema-deficit guard: when the LLM returned a parseable dict that
    # bypassed every fallback cascade (because plan was never None) but
    # lacks any actual experiment content, pause rather than silently
    # advancing a content-empty plan to code generation.  Use
    # _normalize_plan_field so the guard accepts every shape the rest of
    # this file already supports (str, dict, list[str], list[dict]).
    _required_any = ("baselines", "proposed_methods", "ablations")
    _normalized = {k: _normalize_plan_field(plan.get(k)) for k in _required_any}
    # B-38 M2-A: a plan without a real metric is a gap.  P-348 (Q1 = option 2)
    # downgraded it from PAUSE to a recorded warning — the design prompt never
    # asks for a primary metric, so pausing here would strand every future run.
    _metric_gap = _metric_contract_gap(plan)
    if not any(_normalized.values()):
        _missing = [k for k in _required_any if not _normalized[k]]
        if _metric_gap:
            _missing.append("metrics")
        (stage_dir / "plan_meta.json").write_text(
            json.dumps(
                {
                    **_generation_meta,
                    "outcome": "model_response_schema_deficient",
                    "missing_required_keys": _missing,
                    "metric_gap": _metric_gap,
                    "received_keys": sorted(plan.keys()),
                    "note": (
                        "Experiment plan parsed but lacked baselines, proposed_methods, "
                        "ablations, or a real metric. Pipeline paused; refine the "
                        "prompt or rerun stage."
                    ),
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        logger.warning(
            "Stage 9: model plan parsed but missing required content or metric — "
            "pausing pipeline (metric_gap=%s)",
            _metric_gap or "none",
        )
        return StageResult(
            stage=Stage.EXPERIMENT_DESIGN,
            status=StageStatus.PAUSED,
            artifacts=("plan_meta.json",),
            error=(
                "Experiment plan missing baselines/proposed_methods/ablations"
                + ("/metrics" if _metric_gap else "")
            ),
            evidence_refs=("stage-09/plan_meta.json",),
            decision="schema_deficient",
        )

    # ── B-42 U-1 (P-363, revised P-372): identifiability tiers ────────────
    # A: nothing to add (the schema-deficit guard above already paused).
    # B: no positive/negative control, no baseline, or no ground truth at all
    #    ⇒ PAUSED.  P-363 returned FAILED here; the field run showed 2/2 real
    #    plans (p346 / p343) carry no `controls`, so FAILED turned "the plan
    #    predates the prompt" into "the run is lost".  A pause keeps the
    #    refusal to proceed but lets an operator add the control — or set
    #    `experiment.identifiability_gate=false` — and resume.
    # C: seeds / tolerance / ambiguity rule are recoverable — warn and go on
    #    (P-348 precedent: never gate on what the generator may not emit).
    #
    # BUG-12 fallback plans are placeholder designs by construction.  Gating
    # them would turn "the LLM failed to emit YAML" into a pause and defeat the
    # fallback, so they are only recorded (provenance) and never judged.
    _ident_gate = bool(getattr(config.experiment, "identifiability_gate", True))
    if _ident_gate and _plan_source == "llm":
        # P-400 / D-399-2 + A2: an explicit but invalid metric_definition
        # declaration is a hard contract error (pause), never a silent
        # fallback to metrics[0]. Missing declarations stay legacy-compatible.
        _metric_contract_errors = validate_metric_definition(plan)
        if _metric_contract_errors:
            (stage_dir / "plan_meta.json").write_text(
                json.dumps(
                    {
                        **_generation_meta,
                        "outcome": "metric_contract_invalid",
                        "metric_contract_errors": _metric_contract_errors,
                        "received_keys": sorted(plan.keys()),
                        "next_action": (
                            "Fix metric_definition.primary_metric (must be one of "
                            "metrics), use a single direction (maximize|minimize), "
                            "or set experiment.identifiability_gate=false and "
                            "resume stage 09."
                        ),
                    },
                    indent=2,
                ),
                encoding="utf-8",
            )
            logger.warning(
                "Stage 9: metric_definition contract invalid (%s) — pausing",
                "; ".join(_metric_contract_errors),
            )
            return StageResult(
                stage=Stage.EXPERIMENT_DESIGN,
                status=StageStatus.PAUSED,
                artifacts=("plan_meta.json",),
                error=(
                    "E_METRIC_CONTRACT_INVALID: "
                    + "; ".join(_metric_contract_errors)
                ),
                evidence_refs=("stage-09/plan_meta.json",),
                decision="metric_contract_invalid",
            )
        _unrecoverable, _recoverable = identifiability_gaps(plan)
        if _unrecoverable:
            (stage_dir / "plan_meta.json").write_text(
                json.dumps(
                    {
                        **_generation_meta,
                        "outcome": "unidentifiable_design",
                        "missing_unrecoverable": _unrecoverable,
                        "missing_recoverable": _recoverable,
                        "received_keys": sorted(plan.keys()),
                        "next_action": (
                            "Add controls.positive / controls.negative (or set "
                            "experiment.identifiability_gate=false), then resume "
                            "stage 09. A null result without a control cannot be "
                            "told apart from a broken experiment."
                        ),
                        "note": (
                            "Plan lacks a positive/negative control, a baseline, "
                            "or any ground-truth declaration. The pipeline paused "
                            "instead of running an uninterpretable design."
                        ),
                    },
                    indent=2,
                ),
                encoding="utf-8",
            )
            logger.warning(
                "Stage 9: plan is not identifiable (missing %s) — pausing for "
                "controls instead of failing the run",
                ", ".join(_unrecoverable),
            )
            return StageResult(
                stage=Stage.EXPERIMENT_DESIGN,
                status=StageStatus.PAUSED,
                artifacts=("plan_meta.json",),
                error=(
                    "E_IDENTIFIABILITY_GAPS: experiment plan is not identifiable: "
                    "missing " + ", ".join(_unrecoverable)
                ),
                evidence_refs=("stage-09/plan_meta.json",),
                decision="unidentifiable_design",
            )
        if _recoverable:
            (stage_dir / "identifiability_gaps.json").write_text(
                json.dumps(
                    {"missing_recoverable": _recoverable, "policy": "warn"},
                    indent=2,
                ),
                encoding="utf-8",
            )
            logger.warning(
                "Stage 9: identifiability gaps recorded as WARN: %s",
                ", ".join(_recoverable),
            )
    elif _ident_gate:
        (stage_dir / "plan_meta.json").write_text(
            json.dumps(
                {
                    **_generation_meta,
                    "outcome": "identifiability_not_gated",
                    "plan_source": _plan_source,
                    "received_keys": sorted(plan.keys()),
                    "note": (
                        "Plan was synthesized by the BUG-12 fallback cascade, so "
                        "it is a placeholder design: the identifiability gate is "
                        "skipped and the run stays on the degraded path."
                    ),
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        logger.warning(
            "Stage 9: identifiability gate skipped for %s plan", _plan_source,
        )

    if _plan_source == "llm" and _generation_meta:
        _success_meta = dict(_generation_meta)
        _success_meta["outcome"] = (
            "truncated_recovered"
            if _success_meta.get("truncation_detected")
            else "ok"
        )
        _success_meta["received_keys"] = (
            sorted(plan.keys()) if isinstance(plan, dict) else []
        )
        _write_plan_meta(stage_dir, _success_meta)

    if _metric_gap:
        # P-348 (Q1 = option 2): the experiment-design prompt never asks the
        # model for a primary metric, so pausing here would strand every future
        # run.  Record the missing declaration in its own file and continue;        # the blueprint (Stage 10) or the placeholder gate (Stage 12) decides.
        # ``stage_health.json`` is written by the executor afterwards and would
        # erase this entry, hence the dedicated file.
        (stage_dir / "metric_declaration.json").write_text(
            json.dumps(
                {
                    "metric_declaration_missing": "warn",
                    "gap": _metric_gap,
                    "detail": "experiment plan declares no real metric",
                    "stage": "09",
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        logger.warning(
            "Stage 9: %s — recorded metric_declaration.json and continuing",
            _metric_gap,
        )
    # ── BA: BenchmarkAgent — intelligent dataset/baseline selection ──────
    _benchmark_plan = None
    # BUG-40: Skip BenchmarkAgent for non-ML domains — it has no relevant
    # benchmarks for physics/chemistry/mathematics/etc. and would inject
    # wrong datasets (e.g., CIFAR-10 for PDE topics).
    _ba_domain_profile = _domain_profile
    if _ba_domain_profile is None:
        try:
            from researchclaw.domains.detector import detect_domain as _detect_domain_adv
            _ba_domain_profile = _detect_domain_adv(
                topic=config.research.topic,
                hypotheses=hypotheses,
            )
        except Exception:  # noqa: BLE001
            logger.debug("BenchmarkAgent domain detection unavailable", exc_info=True)
    _ba_domain_id = (
        _ba_domain_profile.domain_id
        if _ba_domain_profile is not None
        else "generic"
    )
    _ba_domain_ok = _ba_domain_id.startswith("ml_")
    if not _ba_domain_ok:
        logger.info(
            "BenchmarkAgent skipped: domain profile '%s' is not an ML profile (topic: %s)",
            _ba_domain_id, config.research.topic[:80],
        )
    if (
        _ba_domain_ok
        and config.experiment.benchmark_agent.enabled
        and config.experiment.mode in ("sandbox", "docker")
        and llm is not None
    ):
        try:
            from researchclaw.agents.benchmark_agent import BenchmarkOrchestrator
            from researchclaw.agents.benchmark_agent.orchestrator import (
                BenchmarkAgentConfig as _BACfg,
            )

            _ba_cfg_raw = config.experiment.benchmark_agent
            _ba_cfg = _BACfg(
                enabled=_ba_cfg_raw.enabled,
                enable_hf_search=_ba_cfg_raw.enable_hf_search,
                max_hf_results=_ba_cfg_raw.max_hf_results,
                enable_web_search=_ba_cfg_raw.enable_web_search,
                max_web_results=_ba_cfg_raw.max_web_results,
                web_search_min_local=_ba_cfg_raw.web_search_min_local,
                tier_limit=_ba_cfg_raw.tier_limit,
                min_benchmarks=_ba_cfg_raw.min_benchmarks,
                min_baselines=_ba_cfg_raw.min_baselines,
                prefer_cached=_ba_cfg_raw.prefer_cached,
                max_iterations=_ba_cfg_raw.max_iterations,
            )

            _hw = _load_hardware_profile(run_dir)
            _ba = BenchmarkOrchestrator(
                llm,
                config=_ba_cfg,
                gpu_memory_mb=(
                    _hw.get("gpu_memory_mb", 49000) if _hw else 49000
                ),
                time_budget_sec=config.experiment.time_budget_sec,
                network_policy=(
                    config.experiment.docker.network_policy
                    if config.experiment.mode == "docker"
                    else "full"
                ),
                stage_dir=stage_dir / "benchmark_agent",
            )
            _benchmark_plan = _ba.orchestrate({
                "topic": config.research.topic,
                "hypothesis": hypotheses,
                "experiment_plan": plan.get("objectives", "") if isinstance(plan, dict) else "",
            })

            # Inject BenchmarkAgent selections into experiment plan
            if isinstance(plan, dict) and _benchmark_plan.selected_benchmarks:
                plan["datasets"] = [
                    b.get("name", "Unknown") for b in _benchmark_plan.selected_benchmarks
                ]
                # Normalize existing baselines — LLM may emit dict, list of
                # dicts, or list of strings.
                _baselines_from_plan = _plan_field_names(
                    _normalize_plan_field(plan.get("baselines", []))
                )
                plan["baselines"] = [
                    bl.get("name", "Unknown") for bl in _benchmark_plan.selected_baselines
                ] + _baselines_from_plan
                # Deduplicate baselines
                plan["baselines"] = list(dict.fromkeys(plan["baselines"]))

            logger.info(
                "BenchmarkAgent: %d benchmarks, %d baselines selected (%d LLM calls, %.1fs)",
                len(_benchmark_plan.selected_benchmarks),
                len(_benchmark_plan.selected_baselines),
                _benchmark_plan.total_llm_calls,
                _benchmark_plan.elapsed_sec,
            )
        except Exception as _ba_exc:
            logger.warning("BenchmarkAgent failed (non-fatal): %s", _ba_exc)

    # Save benchmark plan for code_generation stage
    if _benchmark_plan is not None:
        try:
            (stage_dir / "benchmark_plan.json").write_text(
                json.dumps(_benchmark_plan.to_dict(), indent=2, ensure_ascii=False),
                encoding="utf-8",
            )
        except Exception:  # noqa: BLE001
            pass

    plan.setdefault("topic", config.research.topic)

    # BUG-R41-09: Enforce condition count limit based on time budget.
    # Too many conditions (30+) guarantee timeouts and wasted compute.
    _time_budget = getattr(
        getattr(config, "experiment", None), "time_budget_sec", 3600
    )
    _max_conditions = 8  # default for budgets ≤ 3600s
    if _time_budget > 3600:
        _max_conditions = 12
    if _time_budget > 7200:
        _max_conditions = 20

    _baselines = _normalize_plan_field(plan.get("baselines", []))
    _proposed = _normalize_plan_field(plan.get("proposed_methods", []))
    _ablations = _normalize_plan_field(plan.get("ablations", []))
    _total = len(_baselines) + len(_proposed) + len(_ablations)

    if _total > _max_conditions:
        logger.warning(
            "Stage 9: Plan has %d conditions (limit %d for %ds budget). "
            "Trimming to fit.",
            _total, _max_conditions, _time_budget,
        )
        # Keep all proposed methods (up to max), trim baselines and ablations
        _proposed_count = min(len(_proposed), max(1, _max_conditions - 4))
        _remaining = max(0, _max_conditions - _proposed_count)
        _baseline_budget = max(1, _remaining // 2)
        _ablation_budget = max(0, _remaining - _baseline_budget)
        if len(_proposed) > _proposed_count:
            plan["proposed_methods"] = _proposed[:_proposed_count]
            logger.info(
                "Stage 9: Trimmed proposed methods %d → %d",
                len(_proposed), _proposed_count,
            )

        if len(_baselines) > _baseline_budget:
            plan["baselines"] = _baselines[:_baseline_budget]
            logger.info(
                "Stage 9: Trimmed baselines %d → %d",
                len(_baselines), _baseline_budget,
            )
        if len(_ablations) > _ablation_budget:
            plan["ablations"] = _ablations[:_ablation_budget]
            logger.info(
                "Stage 9: Trimmed ablations %d → %d",
                len(_ablations), _ablation_budget,
            )

    # --- HITL: Read human guidance if available ---
    guidance_file = stage_dir / "hitl_guidance.md"
    if guidance_file.exists():
        try:
            guidance = guidance_file.read_text(encoding="utf-8").strip()
            if guidance and llm is not None and isinstance(plan, dict):
                logger.info("Applying HITL guidance to experiment design")
                resp = llm.chat(
                    [{"role": "user", "content": (
                        f"The human researcher provided this guidance for "
                        f"the experiment design:\n\n{guidance}\n\n"
                        f"Current experiment plan:\n"
                        f"```yaml\n{yaml.dump(plan, default_flow_style=False)}\n```\n\n"
                        f"Update the YAML plan to incorporate the guidance. "
                        f"Return ONLY the updated YAML."
                    )}],
                    max_tokens=4096,
                )
                updated = _extract_yaml_block(resp.content)
                try:
                    parsed_update = yaml.safe_load(updated)
                    if isinstance(parsed_update, dict):
                        plan = parsed_update
                except yaml.YAMLError:
                    pass
        except Exception:
            logger.debug("HITL guidance application failed (non-blocking)")

    # --- HITL: Baseline Navigator data persistence ---
    try:
        from researchclaw.hitl.workshops.baseline import BaselineNavigator, BaselineCandidate

        nav = BaselineNavigator(run_dir, llm_client=llm)
        if isinstance(plan, dict):
            baselines = plan.get("baselines", [])
            if isinstance(baselines, list):
                for b in baselines:
                    if isinstance(b, dict):
                        nav.baselines.append(BaselineCandidate(
                            name=b.get("name", str(b)),
                            description=b.get("description", ""),
                        ))
                    elif isinstance(b, str):
                        nav.baselines.append(BaselineCandidate(name=b))
            metrics = plan.get("metrics", [])
            if isinstance(metrics, list):
                nav.metrics = [str(m) for m in metrics]
        nav.save()
    except Exception:
        pass

    _claim_artifacts: tuple[str, ...] = ()
    try:
        from researchclaw.evidence.stage_hooks import write_stage9_claims

        _claim_artifacts = write_stage9_claims(
            stage_dir, hypotheses, plan if isinstance(plan, dict) else None
        )
    except Exception:  # noqa: BLE001 - claim extraction must not break experiment design
        logger.warning("Stage 9 claim records unavailable", exc_info=True)

    (stage_dir / "exp_plan.yaml").write_text(
        yaml.dump(plan, default_flow_style=False, allow_unicode=True),
        encoding="utf-8",
    )

    # G8a / P-152: experiment nodes bound to exp_plan.yaml, two-way checked.
    try:
        from researchclaw.plan import (
            add_experiment_nodes,
            check_experiment_plan_consistency,
            load_plan,
            update_plan,
            validate_plan,
        )

        _research_plan = load_plan(run_dir)
        if _research_plan is not None:
            _exp_dict = plan if isinstance(plan, dict) else {}
            _updated = add_experiment_nodes(_research_plan, _exp_dict)
            _mismatches = check_experiment_plan_consistency(_updated, _exp_dict)
            if _mismatches:
                return StageResult(
                    stage=Stage.EXPERIMENT_DESIGN,
                    status=StageStatus.FAILED,
                    artifacts=(),
                    error="research plan / exp_plan mismatch: "
                    + "; ".join(_mismatches[:5]),
                )
            _plan_budget = float(getattr(config.experiment, "max_budget_usd", 5.0))
            _violations = validate_plan(_updated, run_budget_usd=_plan_budget)
            if _violations:
                return StageResult(
                    stage=Stage.EXPERIMENT_DESIGN,
                    status=StageStatus.FAILED,
                    artifacts=(),
                    error="invalid research plan after Stage 9: "
                    + "; ".join(item.message for item in _violations[:5]),
                )
            update_plan(run_dir, _updated, stage=9)
            _write_plan_search_report(run_dir, _updated, _plan_budget)
    except Exception:  # noqa: BLE001 - planning must not break the stage
        logger.warning("ResearchPlan update failed at Stage 9", exc_info=True)

    return StageResult(
        stage=Stage.EXPERIMENT_DESIGN,
        status=StageStatus.DONE,
        artifacts=("exp_plan.yaml",) + _claim_artifacts,
        evidence_refs=("stage-09/exp_plan.yaml",)
        + tuple(f"stage-09/{name}" for name in _claim_artifacts),
    )

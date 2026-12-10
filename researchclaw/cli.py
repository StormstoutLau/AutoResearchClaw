"""ResearchClaw CLI — run the 23-stage autonomous research pipeline."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from collections.abc import Mapping
from typing import Any, cast

from researchclaw.adapters import AdapterBundle
from researchclaw.config import (
    CONFIG_SEARCH_ORDER,
    EXAMPLE_CONFIG,
    RCConfig,
    resolve_config_path,
)
from researchclaw.health import print_doctor_report, run_doctor, write_doctor_report


# ---------------------------------------------------------------------------
# OpenCode installation helpers
# ---------------------------------------------------------------------------

def _is_opencode_installed() -> bool:
    """Check if the ``opencode`` CLI is available on PATH."""
    opencode_cmd = shutil.which("opencode")
    if opencode_cmd is None:
        return False
    try:
        r = subprocess.run(
            [opencode_cmd, "--version"],
            capture_output=True, text=True, timeout=15,
        )
        return r.returncode == 0
    except Exception:  # noqa: BLE001
        return False


def _is_npm_installed() -> bool:
    """Check if ``npm`` is available on PATH."""
    return shutil.which("npm") is not None


def _install_opencode() -> bool:
    """Install OpenCode globally via npm.  Returns True on success."""
    print("  Installing opencode-ai (this may take a minute)...")
    npm_cmd = shutil.which("npm")
    if not npm_cmd:
        print("  npm is not installed. Cannot install OpenCode.")
        return False
    try:
        r = subprocess.run(
            [npm_cmd, "i", "-g", "opencode-ai@latest"],
            capture_output=True, text=True, timeout=120,
        )
        if r.returncode == 0:
            print("  OpenCode installed successfully!")
            return True
        else:
            print(f"  Installation failed (exit {r.returncode}):")
            if r.stderr:
                for line in r.stderr.strip().splitlines()[:5]:
                    print(f"    {line}")
            return False
    except subprocess.TimeoutExpired:
        print("  Installation timed out.")
        return False
    except Exception as exc:  # noqa: BLE001
        print(f"  Installation failed: {exc}")
        return False


def _prompt_opencode_install() -> bool:
    """Interactively prompt the user to install OpenCode.

    Returns True if OpenCode is now available (already installed or
    just installed successfully).  Returns False otherwise.
    """
    if _is_opencode_installed():
        return True

    if not sys.stdin.isatty():
        return False

    print()
    print("=" * 60)
    print("  OpenCode Beast Mode  (Recommended)")
    print("=" * 60)
    print()
    print("  OpenCode is an AI coding agent that dramatically improves")
    print("  experiment code generation for complex research tasks.")
    print()
    print("  With OpenCode enabled, ResearchClaw can generate multi-file")
    print("  experiment projects with custom architectures, training")
    print("  loops, and ablation studies — far beyond single-file limits.")
    print()

    if not _is_npm_installed():
        print("  Node.js/npm is required but not installed.")
        print("  To install OpenCode later:")
        print("    1. Install Node.js: https://nodejs.org/")
        print("    2. Run: npm i -g opencode-ai@latest")
        print("    — or: researchclaw setup")
        print()
        return False

    try:
        answer = input("  Install OpenCode now? [Y/n]: ").strip().lower()
    except (EOFError, KeyboardInterrupt):
        print()
        return False

    if answer in ("", "y", "yes"):
        success = _install_opencode()
        if not success:
            print("  You can retry later with: researchclaw setup")
        return success
    else:
        print("  Skipped. You can install later with: researchclaw setup")
        return False


def _resolve_config_or_exit(args: argparse.Namespace) -> Path | None:
    """Resolve config path from args, printing helpful errors on failure.

    Returns the resolved Path on success, or None if the config cannot be found
    (after printing an error message to stderr).
    """
    path = resolve_config_path(getattr(args, "config", None))
    if path is not None and not path.exists():
        print(f"Error: config file not found: {path}", file=sys.stderr)
        return None
    if path is None:
        search_list = ", ".join(CONFIG_SEARCH_ORDER)
        print(
            f"Error: no config file found (searched: {search_list}).\n"
            f"Run 'researchclaw init' to create one from the example template.",
            file=sys.stderr,
        )
        return None
    return path


def _generate_run_id(topic: str) -> str:
    ts = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    topic_hash = hashlib.sha256(topic.encode()).hexdigest()[:6]
    return f"rc-{ts}-{topic_hash}"


def cmd_run(args: argparse.Namespace) -> int:
    # B-31a: configure logging before anything else so config/preflight
    # failures are visible too, and make redirected output flush per line.
    from researchclaw.runtime.logging_setup import (
        configure_logging,
        force_line_buffering,
    )

    configure_logging(
        getattr(args, "log_level", "INFO"),
        getattr(args, "log_file", None),
    )
    force_line_buffering()

    resolved = _resolve_config_or_exit(args)
    if resolved is None:
        return 1
    config_path = resolved
    topic = cast(str | None, args.topic)
    output = cast(str | None, args.output)
    from_stage_name = cast(str | None, args.from_stage)
    restore_snapshot_arg = cast(str | None, getattr(args, "restore_snapshot", None))
    to_stage_name = cast(str | None, getattr(args, "to_stage", None))
    auto_approve = cast(bool, args.auto_approve)
    incremental_experiment = cast(bool, getattr(args, "incremental_experiment", False))
    skip_preflight = cast(bool, args.skip_preflight)
    resume = cast(bool, args.resume)
    skip_noncritical = cast(bool, args.skip_noncritical_stage)
    no_graceful_degradation = cast(bool, args.no_graceful_degradation)
    hitl_mode = cast(str | None, getattr(args, "mode", None))

    kb_root_path = None
    profile_override = cast(str | None, getattr(args, "profile", None))
    config = RCConfig.load(
        config_path, check_paths=False, profile_override=profile_override
    )

    # If the user deployed a profile, force every detector call to agree
    # with it — otherwise Stage 10/18/22 may keyword-detect a different
    # domain from the topic and mix prompt styles.
    if config.project.profile:
        try:
            from researchclaw.domains.detector import set_forced_profile
            set_forced_profile(config.project.profile)
        except Exception:  # noqa: BLE001
            pass

    # Override incremental_experiment if CLI flag is set
    if incremental_experiment:
        import dataclasses

        config = dataclasses.replace(
            config,
            experiment=dataclasses.replace(
                config.experiment,
                collider_agent=dataclasses.replace(
                    config.experiment.collider_agent, incremental=True
                ),
            ),
        )

    # Override graceful_degradation if CLI flag is set
    if no_graceful_degradation:
        import dataclasses as _dc_gd

        new_research = _dc_gd.replace(config.research, graceful_degradation=False)
        config = _dc_gd.replace(config, research=new_research)

    # Derive gate behavior from project.mode (CLI --auto-approve overrides)
    mode = config.project.mode.lower()
    if auto_approve:
        # Explicit CLI flag takes precedence over config mode
        stop_on_gate = False
    elif mode == "full-auto":
        auto_approve = True
        stop_on_gate = False
    else:
        # "semi-auto" and "docs-first" should block on gates
        stop_on_gate = True

    if topic:
        import dataclasses

        new_research = dataclasses.replace(config.research, topic=topic)
        config = dataclasses.replace(config, research=new_research)

    # --- LLM Preflight ---
    if not skip_preflight:
        from researchclaw.llm import create_llm_client

        client = create_llm_client(config)
        print("Preflight check...", end=" ", flush=True)
        ok, msg = client.preflight()
        if ok:
            print(msg)
        else:
            print(f"FAILED — {msg}", file=sys.stderr)
            return 1

    run_id = _generate_run_id(config.research.topic)
    run_dir = Path(output or f"artifacts/{run_id}")
    # P-173: an explicit run directory is the stable identity across restarts.
    # Without this, every `run --output <dir> --resume` minted a new run_id,
    # so events/mandate/verify_run disagreed with the directory name.
    if output:
        run_id = run_dir.name

    # BUG-119 / BUG-216: When --resume or --from-stage is used without
    # --output, search for the most recent existing run directory that
    # matches the topic.  Without this, --from-stage creates a new empty
    # directory that has no prior stage artifacts.
    if (resume or from_stage_name) and not output:
        topic_hash = hashlib.sha256(config.research.topic.encode()).hexdigest()[:6]
        artifacts_root = Path("artifacts")
        if artifacts_root.is_dir():
            candidates = sorted(
                (
                    d for d in artifacts_root.iterdir()
                    if d.is_dir()
                    and d.name.startswith("rc-")
                    and d.name.endswith(f"-{topic_hash}")
                    and (d / "checkpoint.json").exists()
                ),
                key=lambda d: d.name,
                reverse=True,  # newest first (timestamp in name)
            )
            if candidates:
                run_dir = candidates[0]
                run_id = run_dir.name
                print(f"Found existing run: {run_dir}")
            elif from_stage_name:
                print(
                    f"Error: --from-stage {from_stage_name} requires prior "
                    f"stage artifacts, but no existing run found for topic "
                    f"hash '{topic_hash}'. Use --output to specify the run "
                    f"directory containing prior artifacts.",
                    file=sys.stderr,
                )
                return 1
            else:
                print(
                    "Warning: --resume specified but no checkpoint found "
                    f"for topic hash '{topic_hash}'. Starting new run.",
                    file=sys.stderr,
                )

    run_dir.mkdir(parents=True, exist_ok=True)

    # Config snapshot — copy the active YAML into the run directory so each
    # task's run_dir is self-describing (profile, topic, experiment mode,
    # LLM provider). On resume, snapshot under a timestamped name to avoid
    # overwriting the original.
    try:
        snapshot_path = run_dir / "config.yaml"
        if snapshot_path.exists():
            ts = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
            snapshot_path = run_dir / f"config.resumed-{ts}.yaml"
        shutil.copy2(config_path, snapshot_path)
    except Exception as _snap_exc:  # noqa: BLE001
        print(f"Warning: config snapshot failed: {_snap_exc}", file=sys.stderr)

    if config.knowledge_base.root:
        kb_root_path = Path(config.knowledge_base.root)
        kb_root_path.mkdir(parents=True, exist_ok=True)

    adapters = AdapterBundle()

    # --- HITL session setup ---
    hitl_session = None
    try:
        from researchclaw.hitl.config import HITLConfig
        from researchclaw.hitl.session import HITLSession
        from researchclaw.hitl.presets import get_preset

        hitl_config = None
        if hitl_mode:
            # CLI --mode flag takes precedence
            hitl_config = get_preset(hitl_mode)
            if hitl_config is None:
                hitl_config = HITLConfig(enabled=True, mode=hitl_mode)
        elif hasattr(config, "hitl") and config.hitl is not None:
            hitl_config = config.hitl
        # If HITL is enabled, auto_approve should be False
        if hitl_config and hitl_config.enabled:
            auto_approve = False
            stop_on_gate = False  # HITL handles gates directly
    except ImportError:
        hitl_config = None

    from researchclaw.pipeline.runner import execute_pipeline, read_checkpoint
    from researchclaw.pipeline.stages import Stage

    # --- Determine start stage ---
    from_stage = Stage.TOPIC_INIT
    if from_stage_name:
        try:
            from_stage = Stage[from_stage_name.upper()]
        except KeyError:
            valid = ", ".join(s.name for s in Stage)
            print(
                f"Error: unknown stage '{from_stage_name}'. "
                f"Valid stages: {valid}",
                file=sys.stderr,
            )
            return 1
    elif resume:
        resumed = read_checkpoint(run_dir)
        if resumed is not None:
            from_stage = resumed
            print(f"Resuming from checkpoint: Stage {int(from_stage)}: {from_stage.name}")

    # --- Determine stop stage ---
    to_stage: Stage | None = None
    if to_stage_name:
        try:
            to_stage = Stage[to_stage_name.upper()]
        except KeyError:
            valid = ", ".join(s.name for s in Stage)
            print(
                f"Error: unknown stage '{to_stage_name}'. "
                f"Valid stages: {valid}",
                file=sys.stderr,
            )
            return 1
        if int(to_stage) < int(from_stage):
            print(
                f"Error: --to-stage {to_stage.name} (stage {int(to_stage)}) "
                f"must be >= --from-stage {from_stage.name} (stage {int(from_stage)})",
                file=sys.stderr,
            )
            return 1

    # --- P-347 U-2: optional explicit snapshot restore (non-destructive) ---
    if restore_snapshot_arg:
        from researchclaw.pipeline.stage_snapshot import (
            parse_snapshot_arg,
            restore_snapshot,
        )

        try:
            _r_stage, _r_version = parse_snapshot_arg(restore_snapshot_arg)
            _r_info = restore_snapshot(run_dir, _r_stage, _r_version)
            print(
                f"Restored {_r_stage.name} from snapshot v{_r_version} "
                f"(was_completed={_r_info.was_completed}, "
                f"verdict={_r_info.verdict_status or 'n/a'})"
            )
        except ValueError as exc:
            print(
                f"Error: --restore-snapshot {restore_snapshot_arg}: {exc}",
                file=sys.stderr,
            )
            return 2
        except Exception as exc:  # noqa: BLE001 - restore must fail loudly
            print(f"Error: snapshot restore failed: {exc}", file=sys.stderr)
            return 1

    # --- Create HITL session and wire to adapters ---
    if hitl_config and hitl_config.enabled:
        try:
            hitl_session = HITLSession(
                run_id=run_id,
                config=hitl_config,
                run_dir=run_dir,
            )
            # Check for scripted intervention file (env var or CLI flag)
            interventions_file = os.environ.get("HITL_INTERVENTIONS_FILE", "")
            if not interventions_file:
                interventions_file = getattr(args, "interventions", None) or ""
            if interventions_file and Path(interventions_file).is_file():
                from researchclaw.hitl.adapters.scripted_adapter import (
                    ScriptedHITLAdapter,
                )

                scripted = ScriptedHITLAdapter.from_file(interventions_file)
                hitl_session.set_input_callback(scripted.collect_input)
                print(f"  HITL:    scripted ({len(scripted.pending_stages)} interventions)")
            else:
                # Wire CLI adapter for interactive input
                from researchclaw.hitl.adapters.cli_adapter import CLIAdapter

                cli_adapter = CLIAdapter(run_dir=run_dir)
                hitl_session.set_input_callback(cli_adapter.collect_input)
            adapters.hitl = hitl_session
        except Exception as _hitl_exc:
            import logging
            logging.getLogger(__name__).warning(
                "HITL session setup failed: %s", _hitl_exc
            )

    from researchclaw import __version__
    print(f"ResearchClaw v{__version__} — Starting pipeline")
    print(f"  Run ID:  {run_id}")
    print(f"  Topic:   {config.research.topic}")
    print(f"  Output:  {run_dir}")
    print(f"  Mode:    {config.project.mode}")
    if hitl_config and hitl_config.enabled:
        print(f"  HITL:    {hitl_config.mode}")
    if config.project.profile:
        print(f"  Profile: {config.project.profile}")
    print(f"  From:    Stage {int(from_stage)}: {from_stage.name}")
    if to_stage:
        print(f"  To:      Stage {int(to_stage)}: {to_stage.name}")

    # Simulated runs fabricate metrics: make that impossible to miss, and say
    # up front whether the resulting paper would be blocked at Stage 20.
    if getattr(config.experiment, "mode", "") == "simulated":
        print()
        print("  !! FAKE DATA: experiment.mode='simulated' — metrics are")
        print("     placeholders, not measurements.")
        if getattr(config.research, "allow_simulated_paper", False):
            print("     research.allow_simulated_paper=true → paper will be")
            print("     watermarked 'SIMULATED DATA — NOT FOR SUBMISSION'.")
        else:
            print("     Stage 20 will BLOCK the paper (E20_SIMULATED_DATA).")
            print("     Set research.allow_simulated_paper=true for a demo run.")

    # Hint: OpenCode beast mode
    exp_cfg = getattr(config, "experiment", None)
    oc_cfg = getattr(exp_cfg, "opencode", None)
    if oc_cfg and getattr(oc_cfg, "enabled", False) and not _is_opencode_installed():
        print()
        print("  Hint: OpenCode beast mode is enabled but not installed.")
        print("        Run 'researchclaw setup' to install for better code generation.")

    print()

    # P-347 U-4: SIGTERM becomes SystemExit so the lesson flush below runs.
    _memory_mode = str(
        getattr(getattr(config, "memory", None), "cross_run_lessons", "project_topic")
    ).lower()
    if _memory_mode != "off":
        try:
            import signal

            def _handle_sigterm(signum, _frame):
                raise SystemExit(128 + int(signum))

            signal.signal(signal.SIGTERM, _handle_sigterm)
        except (ImportError, ValueError, OSError):
            pass

    try:
        results = execute_pipeline(
            run_dir=run_dir,
            run_id=run_id,
            config=config,
            adapters=adapters,
            from_stage=from_stage,
            to_stage=to_stage,
            auto_approve_gates=auto_approve,
            stop_on_gate=stop_on_gate,
            skip_noncritical=skip_noncritical,
            kb_root=kb_root_path,
        )
    except (KeyboardInterrupt, SystemExit) as exc:
        try:
            from researchclaw.evolution import flush_run_lessons

            flush_run_lessons(run_dir, [], error=f"run interrupted: {exc}")
        except Exception:  # noqa: BLE001 - interrupted runs still report
            pass
        if isinstance(exc, KeyboardInterrupt):
            print("\nInterrupted.", file=sys.stderr)
            return 130
        raise
    except Exception as exc:  # noqa: BLE001
        from researchclaw.pipeline.repro_manifest import CodeVersionMismatch

        if isinstance(exc, CodeVersionMismatch):
            print(f"[{run_id}] resume refused: {exc}", file=sys.stderr)
            return 1
        try:
            from researchclaw.evolution import flush_run_lessons

            flush_run_lessons(run_dir, [], error=str(exc))
        except Exception:  # noqa: BLE001
            pass
        raise

    done = sum(1 for r in results if r.status.value == "done")
    paused = sum(1 for r in results if r.status.value == "paused")
    failed = sum(1 for r in results if r.status.value == "failed")

    # --- Complete HITL session ---
    if hitl_session is not None:
        hitl_session.complete()
        if hitl_session.interventions_count > 0:
            print(
                f"  HITL: {hitl_session.interventions_count} interventions, "
                f"{hitl_session.total_human_time_sec:.0f}s human time"
            )

    if paused:
        print(
            f"\nPipeline paused: {done}/{len(results)} stages done, "
            f"{paused} paused, {failed} failed"
        )
    else:
        print(f"\nPipeline complete: {done}/{len(results)} stages done, {failed} failed")
    # A1-7（P-029）：0 ok / 65 data / 75 retryable / 77 revoked / 78 config / 85 paused
    from researchclaw.runtime.exit_codes import classify_results
    return classify_results(results)


def cmd_supervisor(args: argparse.Namespace) -> int:
    """Supervise a resumable run: restart only retryable exits (A1-3)."""
    from pathlib import Path as _Path

    from researchclaw.runtime.supervisor import Supervisor, default_worker_cmd

    run_dir = _Path(cast(str, args.output))
    if not (run_dir / "checkpoint.json").exists() and not (run_dir / "events.jsonl").exists():
        print(f"Error: no resumable run at {run_dir}", file=sys.stderr)
        return 65

    # G7 A7-6/A7-7: attempt admission is opt-in via multi_project.enabled.
    admission = None
    slot_class = "normal"
    run_budget_usd = 0.0
    admission_timeout = 0.0
    config_path = cast(str | None, getattr(args, "config", None))
    if config_path:
        try:
            from researchclaw.config import RCConfig
            from researchclaw.runtime.admission import SlotRegistry

            cfg = RCConfig.load(config_path, check_paths=False)
            mp = cfg.multi_project
            if mp.enabled and mp.max_concurrent_attempts > 0:
                admission = SlotRegistry(
                    mp.slot_root,
                    max_attempts=mp.max_concurrent_attempts,
                    hitl_priority_slots=mp.hitl_priority_slots,
                )
                run_budget_usd = float(cfg.model_policy.run_budget_usd or 0.0)
                admission_timeout = float(mp.queue_timeout_sec or 0.0)
                if getattr(args, "hitl_priority", False):
                    slot_class = "hitl"
        except Exception as exc:  # noqa: BLE001 - admission must never break resume
            print(f"[supervisor] admission disabled: {exc}", file=sys.stderr)

    supervisor = Supervisor(
        run_id=run_dir.name,
        run_dir=run_dir,
        worker_cmd=default_worker_cmd(run_dir, config_path),
        max_restarts=int(args.max_restarts),
        max_wall_seconds=float(args.max_wall_seconds),
        admission=admission,
        slot_class=slot_class,
        run_budget_usd=run_budget_usd,
        admission_timeout=admission_timeout,
    )
    result = supervisor.run()
    suffix = " queued=true" if result.queued else ""
    print(
        f"[supervisor] exit={result.exit_code} restarts={result.restarts} "
        f"elapsed={result.elapsed:.0f}s exhausted={result.exhausted}{suffix}"
    )
    return result.exit_code


def cmd_plan(args: argparse.Namespace) -> int:
    """ResearchPlan maintenance (P-177): rebuild from stage artifacts."""
    from pathlib import Path as _Path

    from researchclaw.plan.rebuild import rebuild_plan

    run_dir = _Path(cast(str, args.run_dir))
    if not run_dir.exists():
        print(f"Error: run directory not found: {run_dir}", file=sys.stderr)
        return 78
    result = rebuild_plan(run_dir, stage=int(getattr(args, "stage", 9)))
    if getattr(args, "json", False):
        print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
    else:
        print(
            f"[plan] rebuild nodes={result['nodes']} depth={result['depth']} "
            f"fanout={result['fanout']} persisted={result['persisted']}"
        )
        for item in result["violations"]:
            print(f"  violation: {item}")
    return 0 if not result["violations"] else 65


def cmd_ops(args: argparse.Namespace) -> int:
    """G7 A7-5: read-only operational view across runs."""
    from researchclaw.runtime.ops import build_ops_view

    view = build_ops_view(cast(str, args.runs_root))
    if getattr(args, "json", False):
        print(json.dumps(view, ensure_ascii=False, indent=2))
        return 0
    totals = view["totals"]
    print(
        f"runs={totals['runs']} restarts={totals['restarts']} "
        f"failures={totals['failures']} recovery_seconds={totals['recovery_seconds']}"
    )
    for row in view["runs"]:
        stages = ",".join(
            f"{stage}x{count}" for stage, count in sorted(row["failure_stages"].items())
        ) or "-"
        print(
            f"  {row['run_id']}: status={row['status']} last_stage={row['last_stage']} "
            f"restarts={row['restarts']} failures={stages} events={row['events']}"
        )
    return 0


def cmd_frame(args: argparse.Namespace) -> int:
    """P-252 (W6): build or verify one ``(stage, attempt)`` frame."""
    from researchclaw.runtime.frame import build_frame, verify_frame

    run_dir = Path(cast(str, args.run_dir))
    stage = int(args.stage)
    attempt = getattr(args, "attempt", None)
    if args.frame_command == "verify":
        ok = verify_frame(run_dir, stage, attempt)
        print(
            "frame verify: %s (stage=%d attempt=%s)"
            % ("ok" if ok else "MISMATCH", stage, attempt or "latest")
        )
        return 0 if ok else 1
    frame = build_frame(run_dir, stage, attempt)
    print(json.dumps(frame, ensure_ascii=False, indent=2))
    return 0


# ---------------------------------------------------------------------------
# G7 soak toolchain (P-160)
# ---------------------------------------------------------------------------

_DURATION_RE = re.compile(r"^(\d+(?:\.\d+)?)([smh]?)$")


def parse_duration(text: str) -> float:
    """Parse ``72h`` / ``90m`` / ``5s`` / ``7`` into seconds (>0)."""
    match = _DURATION_RE.match(str(text).strip().lower())
    if match is None:
        raise ValueError("invalid duration: %r" % text)
    value = float(match.group(1))
    unit = match.group(2) or "s"
    seconds = value * {"s": 1, "m": 60, "h": 3600}[unit]
    if seconds <= 0:
        raise ValueError("duration must be greater than zero")
    return seconds


def _parse_stages(text: str) -> tuple[int, ...]:
    parts = [part.strip() for part in str(text or "").split(",") if part.strip()]
    stages: list[int] = []
    for part in parts:
        try:
            stage = int(part)
        except ValueError as exc:
            raise ValueError("invalid stage: %r" % part) from exc
        if stage <= 0:
            raise ValueError("stage must be positive: %r" % part)
        stages.append(stage)
    return tuple(stages)


def cmd_soak(args: argparse.Namespace) -> int:
    command = cast(str, getattr(args, "soak_command", ""))
    if command == "run":
        return cmd_soak_run(args)
    if command == "verify":
        return cmd_soak_verify(args)
    if command == "report":
        return cmd_soak_report(args)
    print("Error: unknown soak command", file=sys.stderr)
    return 2


def cmd_soak_run(args: argparse.Namespace) -> int:
    from researchclaw.runtime.supervisor import default_worker_cmd
    from researchclaw.soak.driver import SoakConfig, SoakDriver
    from researchclaw.soak.report import build_report, write_report

    run_dir = Path(cast(str, args.output))
    try:
        duration = parse_duration(cast(str, args.duration))
        stages = _parse_stages(cast(str, args.inject_at_stages))
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    if not run_dir.is_dir():
        print(f"Error: run directory not found: {run_dir}", file=sys.stderr)
        return 65

    config_path = cast(str | None, args.config)
    reference = cast(str | None, getattr(args, "reference_run", None))
    repo_root = Path(__file__).resolve().parents[1]
    worker_cwd = repo_root if (repo_root / "researchclaw").is_dir() else Path.cwd()
    config = SoakConfig(
        run_dir=run_dir,
        worker_cmd=tuple(default_worker_cmd(run_dir, config_path)),
        duration_seconds=duration,
        max_restarts=int(args.max_restarts),
        inject_at_stages=stages,
        poll_seconds=float(args.poll_seconds),
        worker_cwd=worker_cwd,
        reference_run_dir=Path(reference) if reference else None,
        config_path=config_path,
    )
    driver = SoakDriver(config)
    result = driver.run()
    report = build_report(result, driver.session, config)
    json_path, markdown_path = write_report(run_dir, report)

    if bool(getattr(args, "json", False)):
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        print(
            f"[soak] status={result.status} restarts={len(result.restarts)} "
            f"wall={result.wall_seconds:.1f}s converged={result.verification.converged} "
            f"report={json_path} ({markdown_path.name})"
        )
    return 0 if result.status == "passed" else 1


def cmd_soak_verify(args: argparse.Namespace) -> int:
    from dataclasses import asdict

    from researchclaw.soak.verifier import verify_run

    run_dir = Path(cast(str, args.output))
    if not run_dir.is_dir():
        print(f"Error: run directory not found: {run_dir}", file=sys.stderr)
        return 2
    reference = cast(str | None, getattr(args, "reference_run", None))
    verification = verify_run(
        run_dir,
        reference_run_dir=Path(reference) if reference else None,
    )
    if bool(getattr(args, "json", False)):
        print(json.dumps(asdict(verification), indent=2, ensure_ascii=False))
    else:
        print(
            f"[soak verify] ok={verification.ok} "
            f"converged={verification.converged} "
            f"chain_ok={verification.chain_ok} "
            f"seq={verification.first_seq}..{verification.last_seq} "
            f"problems={list(verification.problems)}"
        )
    ok = verification.ok and (
        reference is None or verification.converged)
    return 0 if ok else 1


def cmd_soak_report(args: argparse.Namespace) -> int:
    from researchclaw.soak.report import render_markdown, write_report

    run_dir = Path(cast(str, args.output))
    report_path = run_dir / "soak_report.json"
    if not report_path.is_file():
        print(f"Error: no soak_report.json at {run_dir}", file=sys.stderr)
        return 2
    try:
        report = json.loads(report_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"Error: unreadable soak_report.json: {exc}", file=sys.stderr)
        return 2
    if not isinstance(report, dict):
        print("Error: soak_report.json is not an object", file=sys.stderr)
        return 2
    json_path, markdown_path = write_report(run_dir, report)
    if bool(getattr(args, "json", False)):
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        print(render_markdown(report).splitlines()[0])
        print(f"[soak report] {json_path} / {markdown_path}")
    return 0


def cmd_validate(args: argparse.Namespace) -> int:
    from researchclaw.config import validate_config
    import yaml

    resolved = _resolve_config_or_exit(args)
    if resolved is None:
        return 1
    config_path = resolved
    no_check_paths = cast(bool, args.no_check_paths)

    with config_path.open(encoding="utf-8") as f:
        loaded = cast(object, yaml.safe_load(f))

    if loaded is None:
        data: dict[str, object] = {}
    elif isinstance(loaded, dict):
        loaded_map = cast(Mapping[object, object], loaded)
        data = {str(key): value for key, value in loaded_map.items()}
    else:
        print("Config validation FAILED:")
        print("  Error: Config root must be a mapping")
        return 1

    result = validate_config(data, check_paths=not no_check_paths)
    if result.ok:
        print("Config validation passed")
        for w in result.warnings:
            print(f"  Warning: {w}")
        return 0
    else:
        print("Config validation FAILED:")
        for e in result.errors:
            print(f"  Error: {e}")
        return 1


def cmd_doctor(args: argparse.Namespace) -> int:
    resolved = _resolve_config_or_exit(args)
    if resolved is None:
        return 1
    config_path = resolved
    output = cast(str | None, args.output)

    report = run_doctor(config_path, acp_probe=bool(args.acp_probe))
    print_doctor_report(report)
    if output:
        write_doctor_report(report, Path(output))
    return 0 if report.overall == "pass" else 1


def cmd_info(args: argparse.Namespace) -> int:
    """Summarise resolved config: profile, prompt bank, stages, extras."""
    from researchclaw.pipeline._domain import _prompt_bank_domain_from_config
    from researchclaw.prompts import PromptManager

    resolved = _resolve_config_or_exit(args)
    if resolved is None:
        return 1
    config_path = resolved
    profile_override = cast(str | None, getattr(args, "profile", None))
    try:
        config = RCConfig.load(
            config_path,
            check_paths=False,
            profile_override=profile_override,
        )
    except Exception as exc:  # noqa: BLE001
        print(f"Error loading config: {exc}", file=sys.stderr)
        return 1

    bank = _prompt_bank_domain_from_config(config)
    profile_id = str(getattr(config.project, "profile", "") or "").strip() or "(none)"
    topic = str(getattr(config.research, "topic", "") or "").strip() or "(unset)"
    domains_raw = getattr(config.research, "domains", ()) or ()
    domains = ", ".join(str(d) for d in domains_raw) or "(none)"

    extras_cfg = getattr(config.prompts, "extra_prompts", ()) or ()
    extras_pairs: dict[str, str] = {}
    for item in extras_cfg:
        try:
            stage_key, value = item
        except (TypeError, ValueError):
            continue
        extras_pairs[str(stage_key)] = str(value)

    pm = PromptManager(
        config.prompts.custom_file or None,
        domain=bank,
        extra_prompts=extras_pairs or None,
    )
    resolved_extras = pm.extra_prompts()
    hyp_roles = sorted(pm.debate_roles_hypothesis().keys())
    ana_roles = sorted(pm.debate_roles_analysis().keys())

    bank_label = {"ml": "ML (machine learning)", "hep_ph": "HEP-ph (particle phenomenology)"}.get(bank, bank)

    print("=" * 68)
    print("ResearchClaw configuration summary")
    print("=" * 68)
    print(f"  Config file      : {config_path}")
    print(f"  Project profile  : {profile_id}")
    print(f"  Research topic   : {topic}")
    print(f"  Declared domains : {domains}")
    print(f"  Resolved bank    : {bank}  [{bank_label}]")
    if config.prompts.custom_file:
        print(f"  Prompt overrides : {config.prompts.custom_file}")
    print()
    print("  Debate roles (hypothesis): " + ", ".join(hyp_roles))
    print("  Debate roles (analysis)  : " + ", ".join(ana_roles))
    print()
    print("Pipeline stages  (mark [EXTRA] = prompts.extra_prompts configured)")
    print("-" * 68)
    for stage in pm.stage_names():
        marker = " [EXTRA]" if stage in resolved_extras else ""
        print(f"  - {stage}{marker}")
    if resolved_extras:
        print()
        print("Configured extra prompts")
        print("-" * 68)
        for stage, text in resolved_extras.items():
            preview = text.replace("\n", " ")
            if len(preview) > 72:
                preview = preview[:72] + "..."
            print(f"  {stage}: {preview}")
    else:
        print()
        print("  (no prompts.extra_prompts configured — any stage above can")
        print("   receive custom guidance via config.yaml -> prompts.extra_prompts)")
    print("=" * 68)
    return 0


def cmd_project(args: argparse.Namespace) -> int:
    """C1: Multi-project management commands."""
    from researchclaw.project.manager import ProjectManager

    action = cast(str, args.project_action)
    config_path = Path(cast(str, args.config))
    config = RCConfig.load(config_path, check_paths=False)
    pm = ProjectManager(Path(config.multi_project.projects_dir))

    if action == "list":
        projects = pm.list_all()
        if not projects:
            print("No projects found.")
        for p in projects:
            marker = " *" if pm.active and pm.active.name == p.name else ""
            print(f"  {p.name} [{p.status}]{marker}")
        return 0
    elif action == "status":
        status = pm.get_status()
        print(f"Total projects: {status['total']}")
        print(f"Active: {status.get('active', 'none')}")
        return 0
    elif action == "create":
        name = cast(str, args.name)
        topic = cast(str | None, getattr(args, "topic", None))
        proj = pm.create(name, str(config_path), topic=topic or "")
        print(f"Created project: {proj.name}")
        return 0
    elif action == "switch":
        name = cast(str, args.name)
        pm.switch(name)
        print(f"Switched to project: {name}")
        return 0
    elif action == "compare":
        names = cast(list[str], args.names)
        if len(names) != 2:
            print("Error: compare requires exactly 2 project names", file=sys.stderr)
            return 1
        result = pm.compare(names[0], names[1])
        print(f"Comparing {names[0]} vs {names[1]}:")
        for k, v in result.get("metric_diff", {}).items():
            print(f"  {k}: delta={v['delta']:.4f}")
        return 0
    else:
        print(f"Unknown project action: {action}", file=sys.stderr)
        return 1


def cmd_mcp(args: argparse.Namespace) -> int:
    """C3: MCP integration commands."""
    import asyncio

    start = cast(bool, args.start)
    if start:
        from researchclaw.mcp.server import ResearchClawMCPServer

        config = None
        config_path = resolve_config_path(cast(str | None, getattr(args, "config", None)))
        if config_path is not None and config_path.is_file():
            config = RCConfig.load(config_path, check_paths=False)

        server = ResearchClawMCPServer(config=config)
        # stdout is reserved for the MCP protocol; diagnostics go to stderr.
        print("Starting MCP server (stdio)...", file=sys.stderr)
        try:
            asyncio.run(
                server.start(transport=cast(str, getattr(args, "transport", "stdio")))
            )
        except KeyboardInterrupt:
            print("\nMCP server stopped.", file=sys.stderr)
        return 0
    else:
        from researchclaw.mcp.tools import list_tool_names

        names = list_tool_names()
        print("Available MCP tools:")
        for name in names:
            print(f"  {name}")
        return 0


def cmd_overleaf(args: argparse.Namespace) -> int:
    """C4: Overleaf sync commands."""
    config_path = Path(cast(str, args.config))
    config = RCConfig.load(config_path, check_paths=False)

    if not config.overleaf.enabled:
        print("Overleaf sync is not enabled in config.", file=sys.stderr)
        return 1

    from researchclaw.overleaf.sync import OverleafSync

    sync = OverleafSync(
        git_url=config.overleaf.git_url,
        branch=config.overleaf.branch,
    )

    do_sync = cast(bool, args.sync)
    do_status = cast(bool, args.status)

    if do_status:
        status = sync.get_status()
        for k, v in status.items():
            print(f"  {k}: {v}")
        return 0
    elif do_sync:
        run_dir = Path(cast(str, args.run_dir))
        if not run_dir.exists():
            print(f"Error: run_dir not found: {run_dir}", file=sys.stderr)
            return 1
        sync.setup(run_dir)
        sync.pull_changes()
        print("Overleaf sync complete.")
        return 0
    else:
        print("Use --sync or --status", file=sys.stderr)
        return 1


def cmd_serve(args: argparse.Namespace) -> int:
    """Start the FastAPI web server."""
    config_path = Path(cast(str, args.config))
    if not config_path.exists():
        print(f"Error: config file not found: {config_path}", file=sys.stderr)
        return 1

    config = RCConfig.load(config_path, check_paths=False)
    host = cast(str, args.host) or config.server.host
    port = int(cast(int, args.port) or config.server.port)

    try:
        from researchclaw.server.app import create_app
        import uvicorn
    except ImportError as exc:
        print(
            f"Error: server dependencies not installed — pip install researchclaw[server]\n{exc}",
            file=sys.stderr,
        )
        return 1

    app = create_app(config, monitor_dir=args.monitor_dir)
    uvicorn.run(app, host=host, port=port)
    return 0


def cmd_dashboard(args: argparse.Namespace) -> int:
    """Start dashboard-only server (no pipeline control)."""
    config_path = Path(cast(str, args.config))
    if not config_path.exists():
        print(f"Error: config file not found: {config_path}", file=sys.stderr)
        return 1

    config = RCConfig.load(config_path, check_paths=False)
    host = cast(str, args.host) or config.server.host
    port = int(cast(int, args.port) or config.server.port)

    try:
        from researchclaw.server.app import create_app
        import uvicorn
    except ImportError as exc:
        print(
            f"Error: server dependencies not installed — pip install researchclaw[server]\n{exc}",
            file=sys.stderr,
        )
        return 1

    app = create_app(config, dashboard_only=True, monitor_dir=args.monitor_dir)
    uvicorn.run(app, host=host, port=port)
    return 0


def cmd_wizard(args: argparse.Namespace) -> int:
    """Run the interactive setup wizard."""
    from researchclaw.wizard.quickstart import QuickStartWizard

    wizard = QuickStartWizard()
    output = cast(str | None, args.output)

    import yaml

    config = wizard.run_interactive()
    if output:
        Path(output).write_text(yaml.dump(config, default_flow_style=False))
        print(f"Config written to {output}")
    else:
        print(yaml.dump(config, default_flow_style=False))
    return 0


_PROVIDER_CHOICES = {
    "1": ("openai", "OPENAI_API_KEY"),
    "2": ("openrouter", "OPENROUTER_API_KEY"),
    "3": ("deepseek", "DEEPSEEK_API_KEY"),
    "4": ("minimax", "MINIMAX_API_KEY"),
    "5": ("acp", ""),
    "6": ("ollama", ""),
    "7": ("minimax-global", "MINIMAX_API_KEY"),
    "8": ("minimax-anthropic", "MINIMAX_API_KEY"),
    "9": ("minimax-anthropic-cn", "MINIMAX_API_KEY"),
    "10": ("atlascloud", "ATLASCLOUD_API_KEY"),
    "11": ("b-station", "BSTATION_API_KEY"),
}

_PROVIDER_URLS = {
    "openai": "https://api.openai.com/v1",
    "openrouter": "https://openrouter.ai/api/v1",
    "deepseek": "https://api.deepseek.com/v1",
    "minimax": "https://api.minimaxi.com/v1",
    "minimax-global": "https://api.minimax.io/v1",
    "minimax-anthropic": "https://api.minimax.io/anthropic",
    "minimax-anthropic-cn": "https://api.minimaxi.com/anthropic",
    "ollama": "http://localhost:11434/v1",
    "atlascloud": "https://api.atlascloud.ai/v1",
}

_MINIMAX_MODELS = (
    "MiniMax-M3",
    ["MiniMax-M2.7"],
)

_PROVIDER_MODELS = {
    "openai": ("gpt-4o", ["gpt-4.1", "gpt-4o-mini"]),
    "openrouter": (
        "anthropic/claude-3.5-sonnet",
        ["google/gemini-pro-1.5", "meta-llama/llama-3.1-70b-instruct"],
    ),
    "deepseek": ("deepseek-chat", ["deepseek-reasoner"]),
    "minimax": _MINIMAX_MODELS,
    "minimax-global": _MINIMAX_MODELS,
    "minimax-anthropic": _MINIMAX_MODELS,
    "minimax-anthropic-cn": _MINIMAX_MODELS,
    "ollama": ("llama3.2", ["mistral", "qwen2.5:7b"]),
    "atlascloud": (
        "deepseek-ai/deepseek-v4-pro",
        ["deepseek-ai/deepseek-v4-flash"],
    ),
    "b-station": ("qwen3.8-flash-next", []),
}


def cmd_init(args: argparse.Namespace) -> int:
    force = cast(bool, args.force)
    dest = Path("config.arc.yaml")

    if dest.exists() and not force:
        print(f"{dest} already exists. Use --force to overwrite.", file=sys.stderr)
        return 1

    # Look for the example config: first in repo root (relative to package),
    # then in CWD (for development), then bundled in the package data dir.
    _candidates = [
        Path(__file__).resolve().parent.parent / EXAMPLE_CONFIG,  # repo root
        Path.cwd() / EXAMPLE_CONFIG,                              # cwd fallback
        Path(__file__).resolve().parent / "data" / EXAMPLE_CONFIG, # packaged
    ]
    example = next((p for p in _candidates if p.exists()), None)
    if example is None:
        print(
            f"Error: example config not found.\n"
            f"Searched: {', '.join(str(c) for c in _candidates)}",
            file=sys.stderr,
        )
        return 1

    # Interactive provider prompt (TTY only, else default to openai)
    choice = "1"
    if sys.stdin.isatty():
        print("Select LLM provider:")
        print("  1) openai       (requires OPENAI_API_KEY)")
        print("  2) openrouter   (requires OPENROUTER_API_KEY)")
        print("  3) deepseek     (requires DEEPSEEK_API_KEY)")
        print("  4) minimax-cn-openai        (requires MINIMAX_API_KEY)")
        print("  5) acp          (local AI agent — no API key needed)")
        print("  6) ollama       (local Ollama server — no API key needed)")
        print("  7) minimax-global-openai    (requires MINIMAX_API_KEY)")
        print("  8) minimax-global-anthropic (requires MINIMAX_API_KEY)")
        print("  9) minimax-cn-anthropic     (requires MINIMAX_API_KEY)")
        print(" 10) atlascloud   (requires ATLASCLOUD_API_KEY)")
        try:
            raw = input("Choice [1]: ").strip()
        except (EOFError, KeyboardInterrupt):
            raw = ""
        if raw in _PROVIDER_CHOICES:
            choice = raw

    provider, api_key_env = _PROVIDER_CHOICES[choice]

    content = example.read_text(encoding="utf-8")

    # String-based replacement to preserve YAML comments
    content = content.replace(
        'provider: "openai-compatible"', f'provider: "{provider}"'
    )

    if provider == "acp":
        # ACP doesn't need base_url or api_key
        content = content.replace(
            'base_url: "https://api.openai.com/v1"', 'base_url: ""'
        )
        content = content.replace('api_key_env: "OPENAI_API_KEY"', 'api_key_env: ""')
        # Beast Mode is incompatible with ACP (opencode_bridge prepends "openai/")
        content = content.replace(
            '    enabled: true                # Master switch (default: true)',
            '    enabled: false               # Master switch (disabled for ACP)',
        )
    elif provider == "ollama":
        # Ollama runs locally — set base_url, clear api_key_env, set dummy key
        base_url = _PROVIDER_URLS["ollama"]
        content = content.replace(
            'base_url: "https://api.openai.com/v1"', f'base_url: "{base_url}"'
        )
        content = content.replace('api_key_env: "OPENAI_API_KEY"', 'api_key_env: ""')
        content = content.replace('api_key: ""', 'api_key: "ollama"')
    elif provider == "b-station":
        # Private infrastructure: never bake an address into the template.
        content = content.replace(
            'base_url: "https://api.openai.com/v1"',
            'base_url: ""  # set to your tunnel endpoint, e.g. http://127.0.0.1:<port>/v1',
        )
        content = content.replace(
            'api_key_env: "OPENAI_API_KEY"', 'api_key_env: "BSTATION_API_KEY"'
        )
        content = content.replace('api_key: ""', 'api_key: "local-halogen"')
    else:
        base_url = _PROVIDER_URLS.get(provider, "https://api.openai.com/v1")
        content = content.replace(
            'base_url: "https://api.openai.com/v1"', f'base_url: "{base_url}"'
        )
        if api_key_env:
            content = content.replace(
                'api_key_env: "OPENAI_API_KEY"', f'api_key_env: "{api_key_env}"'
            )

    if provider in _PROVIDER_MODELS:
        primary, fallbacks = _PROVIDER_MODELS[provider]
        content = content.replace('primary_model: "gpt-4o"', f'primary_model: "{primary}"')
        # Replace fallback models block
        old_fallbacks = '  fallback_models:\n    - "gpt-4.1"\n    - "gpt-4o-mini"'
        new_fallbacks = "  fallback_models:\n" + "".join(
            f'    - "{m}"\n' for m in fallbacks
        )
        content = content.replace(old_fallbacks, new_fallbacks.rstrip("\n"))

    dest.write_text(content, encoding="utf-8")
    print(f"Created {dest} (provider: {provider})")

    if provider == "acp":
        print("\nNext steps:")
        print("  1. Ensure your ACP agent is installed and on PATH")
        print("  2. Edit config.arc.yaml to set llm.acp.agent if needed")
        print("  3. Run: researchclaw doctor")
    elif provider == "ollama":
        print("\nNext steps:")
        print("  1. Ensure Ollama is running: ollama serve")
        print("  2. Pull your model: ollama pull llama3.2")
        print("  3. Edit config.arc.yaml to set llm.primary_model to your model name")
        print("  4. Run: researchclaw doctor")
    elif provider == "b-station":
        print("\nNext steps:")
        print("  1. Start your tunnel (address is local infrastructure, not committed):")
        print("     ssh -N -L 127.0.0.1:<TUNNEL_PORT>:127.0.0.1:<API_PORT> <user>@<B_STATION_HOST>")
        print("  2. Set llm.base_url (or RESEARCHCLAW_LLM_BASE_URL) to that tunnel endpoint")
        print("  3. 'b-station' is node B of the A/B/C inference cluster")
        print("  4. The engine does not validate keys — any placeholder api_key works")
        print("  5. 1M context tier caps output at 16384 tokens")
        print("  6. Run: researchclaw doctor")
    elif provider in ("minimax-anthropic", "minimax-anthropic-cn"):
        print("\nNext steps:")
        print('  1. Install the adapter: pip install "researchclaw[anthropic]"')
        print("  2. Export your API key: export MINIMAX_API_KEY=...")
        print("  3. Edit config.arc.yaml to customize your settings")
        print("  4. Run: researchclaw doctor")
    else:
        env_var = api_key_env or "OPENAI_API_KEY"
        print(f"\nNext steps:")
        print(f"  1. Export your API key: export {env_var}=sk-...")
        print("  2. Edit config.arc.yaml to customize your settings")
        print("  3. Run: researchclaw doctor")

    # Offer OpenCode installation
    _prompt_opencode_install()

    return 0


def cmd_setup(args: argparse.Namespace) -> int:
    """Post-install setup — check and install optional tools."""
    print("ResearchClaw — Environment Setup\n")

    # 1. OpenCode
    if _is_opencode_installed():
        try:
            opencode_cmd = shutil.which("opencode") or "opencode"
            r = subprocess.run(
                [opencode_cmd, "--version"],
                capture_output=True, text=True, timeout=15,
            )
            ver = r.stdout.strip() or "unknown"
        except Exception:  # noqa: BLE001
            ver = "unknown"
        print(f"  [OK] OpenCode is installed (version: {ver})")
    else:
        installed = _prompt_opencode_install()
        if installed:
            print("  [OK] OpenCode is now available")
        else:
            print("  [--] OpenCode not installed (beast mode will be unavailable)")

    # 2. Docker (informational)
    print()
    if shutil.which("docker"):
        print("  [OK] Docker is available (sandbox execution enabled)")
    else:
        print("  [--] Docker not found (experiment sandbox unavailable)")
        print("       Install: https://docs.docker.com/get-docker/")

    # 3. LaTeX (informational)
    if shutil.which("pdflatex"):
        print("  [OK] LaTeX is available (PDF paper compilation enabled)")
    else:
        print("  [--] LaTeX not found (paper will be exported as .tex only)")
        print("       Install: sudo apt install texlive-full  (or equivalent)")

    print()
    print("Run 'researchclaw doctor' for a full environment health check.")
    return 0


def cmd_report(args: argparse.Namespace) -> int:
    from researchclaw.report import generate_report, write_report

    run_dir = Path(cast(str, args.run_dir))
    output = cast(str | None, args.output)

    try:
        report = generate_report(run_dir)
    except (FileNotFoundError, ValueError) as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1

    print(report)
    if output:
        write_report(run_dir, Path(output))
        print(f"\nReport written to {output}")
    return 0


# ── G2 M5 (P-064): offline dual-plane claim audit ─────────────────


def cmd_audit_lineage(args: argparse.Namespace) -> int:
    """P-277: read-only lineage audit (manifest / nodes / ledger / events)."""
    import json

    from researchclaw.evidence.lineage import audit_lineage

    run_dir = Path(cast(str, args.run_dir))
    if not run_dir.is_dir():
        print(
            f"audit lineage: run directory does not exist: {run_dir}",
            file=sys.stderr,
        )
        return 2
    try:
        report = audit_lineage(run_dir)
    except Exception as exc:  # noqa: BLE001 - unusable input
        print(f"audit lineage: cannot audit run: {exc}", file=sys.stderr)
        return 2

    if getattr(args, "output", None):
        try:
            Path(cast(str, args.output)).write_text(
                json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
            )
        except OSError as exc:
            print(f"audit lineage: cannot write report: {exc}", file=sys.stderr)
            return 2

    if getattr(args, "json", False):
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        verdict = "CONSISTENT" if report["consistent"] else "DRIFT"
        checked = report["checked"]
        print(
            f"audit lineage: {verdict}  stages={checked['stages']}  "
            f"manifests={checked['manifests']}  nodes={checked['nodes']}  "
            f"actions={checked['actions']}  events={checked['events']}  "
            f"diffs={len(report['diffs'])}"
        )
        for diff in report["diffs"][:20]:
            target = diff.get("file") or diff.get("stage") or diff.get("node_id", "")
            print(f"  - {diff['kind']} {target}: {diff.get('reason', '')}")
        if len(report["diffs"]) > 20:
            print(f"  ... and {len(report['diffs']) - 20} more")
    return 0 if report["consistent"] else 1


def cmd_audit(args: argparse.Namespace) -> int:
    """Audit a finished run's claim decisions without running the pipeline.

    Exit codes: 0 consistent (or vacuously: no claims / no production gate),
    1 drift or policy-version mismatch, 2 unusable input (missing run dir,
    corrupt claim/gate artifacts, invalid --policy-version, unwritable output).
    """
    import json

    if getattr(args, "what", "claims") == "lineage":
        return cmd_audit_lineage(args)

    from researchclaw.evidence.claim_policy import CURRENT_POLICY_VERSION
    from researchclaw.evidence.offline_audit import run_offline_audit, write_audit_report
    from researchclaw.evidence.stage_hooks import ClaimStreamError

    run_dir = Path(cast(str, args.run_dir))
    if not run_dir.is_dir():
        print(f"audit: run directory does not exist: {run_dir}", file=sys.stderr)
        return 2

    expected = args.policy_version
    if expected is None:
        expected = CURRENT_POLICY_VERSION
    elif expected < 1:
        print("audit: --policy-version must be >= 1", file=sys.stderr)
        return 2
    try:
        report = run_offline_audit(run_dir, expected_policy_version=expected)
    except ClaimStreamError as exc:
        print(f"audit: claim artifacts unreadable: {exc}", file=sys.stderr)
        return 2

    if args.output:
        try:
            out = write_audit_report(report, Path(cast(str, args.output)))
        except OSError as exc:
            print(f"audit: cannot write report: {exc}", file=sys.stderr)
            return 2
        print(f"audit: report written to {out}", file=sys.stderr)

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        verdict = "CONSISTENT" if report["consistent"] else "DRIFT"
        print(
            f"audit: {verdict}  checked={report['checked']}  "
            f"diffs={len(report['diffs'])}  expected_policy_version={report['expected_policy_version']}"
        )
        if report.get("skipped"):
            print(f"audit: skipped={report['skipped']}")
        for diff in report["diffs"][:10]:
            print(
                f"  - {diff['claim_id']}: {diff['reason']}"
                f" production={diff.get('production')} audit={diff.get('audit')}"
            )
        if len(report["diffs"]) > 10:
            print(f"  ... and {len(report['diffs']) - 10} more")

    return 0 if report["consistent"] else 1


def cmd_explain(args: argparse.Namespace) -> int:
    """Read-only run explanation: manifest + per-stage verdicts (P-285)."""
    import json

    from researchclaw.pipeline.stage_verdict import explain_run

    try:
        report = explain_run(Path(cast(str, args.run_dir)))
    except FileNotFoundError as exc:
        print(f"explain: {exc}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
        return 0
    manifest = report.get("manifest") or {}
    code = manifest.get("code") or {}
    print(f"run: {report['run_dir']}")
    print(
        "code: {version}+{commit}{legacy}".format(
            version=code.get("version") or "?",
            commit=(code.get("commit") or "nogit")[:12],
            legacy=" (legacy: no manifest)" if not manifest else "",
        )
    )
    for stage in report["stages"]:
        gates = len(stage.get("gates") or ())
        cost = stage.get("cost_usd")
        elapsed = stage.get("elapsed_sec")
        hook_info = stage.get("hooks") or {}
        hook_note = ""
        if hook_info.get("executions"):
            hook_note += f" hooks={hook_info['executions']}"
        if hook_info.get("failures"):
            hook_note += f" hook_fail={hook_info['failures']}"
        if hook_info.get("blocked"):
            hook_note += " hook_blocked"
        print(
            "  {stage:>2} {name:<22} {verdict:<7} gates={gates}"
            " attempts={attempts} {elapsed} {cost}{hooks}".format(
                stage=int(stage.get("stage") or 0),
                name=str(stage.get("stage_name") or ""),
                verdict=str(stage.get("verdict") or "unknown"),
                gates=gates,
                attempts=int(stage.get("attempts") or 0),
                elapsed=("-" if elapsed is None else f"{float(elapsed):.1f}s"),
                cost=("" if cost is None else f"${float(cost):.4f}"),
                hooks=hook_note,
            )
        )
    summary = report["summary"]
    print(
        "summary: {pass_} pass, {fail} fail, {unknown} unknown "
        "({stages} stage dirs)".format(
            pass_=summary["pass"], fail=summary["fail"],
            unknown=summary["unknown"], stages=summary["stages"],
        )
    )
    return 0


def cmd_replay(args: argparse.Namespace) -> int:
    """Replay deterministic Stage 10 gates without LLM/sandbox (P-281)."""
    import json

    from researchclaw.replay import ReplayError, replay_path

    try:
        report = replay_path(
            Path(cast(str, args.path)),
            repeats=max(1, int(getattr(args, "repeat", 1) or 1)),
            warmup=max(0, int(getattr(args, "warmup", 0) or 0)),
        )
    except ReplayError as exc:
        print(f"replay: {exc}", file=sys.stderr)
        return 2
    if args.output:
        try:
            Path(cast(str, args.output)).write_text(
                json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
        except OSError as exc:
            print(f"replay: cannot write report: {exc}", file=sys.stderr)
            return 2
    if args.precision_output and report.get("precision"):
        try:
            Path(cast(str, args.precision_output)).write_text(
                json.dumps(report["precision"], ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
        except OSError as exc:
            print(f"replay: cannot write precision report: {exc}", file=sys.stderr)
            return 2
    if args.shadow_output and report.get("shadow"):
        try:
            lines = "".join(
                json.dumps(row, ensure_ascii=False) + "\n"
                for row in report["shadow"]
            )
            Path(cast(str, args.shadow_output)).write_text(
                lines, encoding="utf-8",
            )
        except OSError as exc:
            print(f"replay: cannot write shadow report: {exc}", file=sys.stderr)
            return 2
    if getattr(args, "metrics_output", None) and report.get("metrics"):
        try:
            Path(cast(str, args.metrics_output)).write_text(
                json.dumps(report["metrics"], ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
        except OSError as exc:
            print(f"replay: cannot write metrics report: {exc}", file=sys.stderr)
            return 2
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        if report.get("corpus"):
            print(f"replay: {len(report['cases'])} case(s)")
            for case in report["cases"]:
                verdict = "MATCH" if case["matched"] else "MISMATCH"
                print(f"  {case['case']}: {verdict} policy_ok={case['policy_ok']}")
        for name, gate in report.get("gates", {}).items():
            print(
                f"  {name}: {'PASS' if gate['ok'] else 'FAIL'} "
                f"({len(gate['findings'])} finding(s))"
            )
            for finding in gate["findings"][:5]:
                print(f"    - {finding}")
        precision = report.get("precision") or {}
        for name, metrics in precision.items():
            if metrics.get("precision") is None:
                continue
            print(
                f"  precision[{name}]: {metrics['precision']:.3f} "
                f"mode={metrics['mode']} (tp={metrics['tp']}, fp={metrics['fp']}, "
                f"fn={metrics['fn']}, unknown={metrics['unknown']})"
            )
        gate_metrics = (report.get("metrics") or {}).get("gates") or {}
        if gate_metrics:
            interception = (gate_metrics.get("interception") or {}).get("overall") or {}
            rollback = gate_metrics.get("rollback") or {}
            no_progress = gate_metrics.get("no_progress") or {}
            duration = (
                (gate_metrics.get("saved_duration") or {}).get("avoided_seconds") or {}
            )
            replay_ms = (
                (gate_metrics.get("saved_duration") or {}).get("replay_elapsed_ms") or {}
            )
            print(
                "  metrics: intercept=%s (%s/%s), rollback=%s, "
                "no_progress=%s, avoided_median=%s (%s sample(s), %s unmeasured), "
                "replay_median_ms=%s" % (
                    interception.get("rate"), interception.get("detected"),
                    interception.get("expected"), rollback.get("rate"),
                    no_progress.get("rate"), duration.get("median"),
                    duration.get("samples"), duration.get("unmeasurable"),
                    replay_ms.get("median"),
                )
            )
        if getattr(args, "baseline", False) and report.get("comparison"):
            comparison = report["comparison"]
            print(
                "  baseline(no preflight): codes_added=%s, new_blocking=%s"
                % (comparison.get("codes_added"), comparison.get("cases_with_new_blocking"))
            )
        if "matched" in report:
            print(f"replay: {'MATCH' if report['matched'] else 'MISMATCH'}")
        else:
            print(f"replay: {'PASS' if report['ok'] else 'FAIL'}")
    if "matched" in report:
        return 0 if report["matched"] else 1
    return 0 if report["ok"] else 1


def cmd_actions(args: argparse.Namespace) -> int:
    """Query the run's action ledger (P-147). Exit 0 ok, 2 unusable input."""
    import json

    from researchclaw.runtime.action_ledger import query_actions

    run_dir = Path(cast(str, args.run_dir))
    if not run_dir.is_dir():
        print(f"actions: run directory does not exist: {run_dir}", file=sys.stderr)
        return 2
    try:
        rows = query_actions(
            run_dir,
            tool=args.tool,
            status=args.status,
            limit=args.limit,
        )
    except (OSError, ValueError) as exc:
        print(f"actions: ledger unreadable: {exc}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(rows, ensure_ascii=False, indent=2))
        return 0
    if not rows:
        return 0
    for r in rows:
        print(
            f"#{r.get('seq')} {r.get('tool')} status={r.get('status')}"
            f" approver={r.get('approver') or '-'}"
            f" in={len(r.get('inputs') or {})} out={len(r.get('outputs') or {})}"
        )
    return 0


def cmd_pipeline_skill(args: argparse.Namespace) -> int:
    """Verify a pipeline skill against its run (P-147) or emit a reuse plan
    (P-148). Exit 0 ok, 1 drift, 2 unusable input."""
    import json

    from researchclaw.skills.pipeline_manifest import load_pipeline_skill
    from researchclaw.skills.reproducibility import verify_reproducibility

    if getattr(args, "ps_command", "verify") == "plan":
        return _cmd_pipeline_plan(args)

    skill_dir = Path(cast(str, args.skill_dir))
    run_dir = Path(cast(str, args.run_dir))
    if not skill_dir.is_dir():
        print(f"pipeline-skill: skill directory does not exist: {skill_dir}", file=sys.stderr)
        return 2
    if not run_dir.is_dir():
        print(f"pipeline-skill: run directory does not exist: {run_dir}", file=sys.stderr)
        return 2
    manifest, errors = load_pipeline_skill(skill_dir)
    if manifest is None:
        print("pipeline-skill: manifest unusable: " + "; ".join(errors), file=sys.stderr)
        return 2
    try:
        report = verify_reproducibility(manifest, run_dir)
    except (OSError, ValueError) as exc:
        print(f"pipeline-skill: verification failed: {exc}", file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        verdict = "REPRODUCIBLE" if report["reproducible"] else "DRIFT"
        print(
            f"pipeline-skill: {verdict}  checks={report['checks']}"
            f" chain_ok={report['chain_ok']}"
            f" missing={len(report['missing_outputs'])}"
            f" mismatched={len(report['hash_mismatches'])}"
            f" unresolved={len(report['unresolved_actions'])}"
        )
        for item in report["missing_outputs"]:
            print(f"  - missing output: {item}")
        for item in report["hash_mismatches"]:
            print(f"  - HASH MISMATCH: {item['path']} expected={item['expected']} actual={item['actual']}")
        for item in report["unresolved_actions"]:
            print(f"  - unresolved action: {item}")
        for item in report["readpoint_failures"]:
            print(f"  - readpoint {item['reason']}: {item['artifact']}")
    return 0 if report["reproducible"] else 1


def _cmd_pipeline_plan(args: argparse.Namespace) -> int:
    """Emit a reuse plan from a v2 manifest (sanitized config snapshot)."""
    import json

    from researchclaw.skills.pipeline_manifest import load_pipeline_skill

    skill_dir = Path(cast(str, args.skill_dir))
    if not skill_dir.is_dir():
        print(f"pipeline-skill: skill directory does not exist: {skill_dir}", file=sys.stderr)
        return 2
    manifest, errors = load_pipeline_skill(skill_dir)
    if manifest is None:
        print("pipeline-skill: manifest unusable: " + "; ".join(errors), file=sys.stderr)
        return 2
    if manifest.get("manifest_version") != 2:
        print("pipeline-skill: manifest has no config snapshot; "
              "re-export with config_path to enable a reuse plan", file=sys.stderr)
        return 2

    config = manifest.get("config") or {}
    snapshot = skill_dir / str(config.get("pointer", ""))
    command = f'researchclaw run --config "{snapshot}" --topic "<your topic>"'
    redacted = config.get("redacted_keys") or []
    plan = {
        "command": command,
        "config_snapshot": str(snapshot),
        "stages": [node.get("stage") for node in manifest.get("stages") or []],
        "tools": [tool.get("name") for tool in manifest.get("tools") or []],
        "redacted_keys": redacted,
        "needs_manual_fill": bool(redacted),
        "note": "Redacted placeholders must be filled before running; nothing executes from this command.",
    }
    if args.json:
        print(json.dumps(plan, ensure_ascii=False, indent=2))
        return 0
    print(f"plan: {command}")
    print(f"plan: stages={plan['stages']} tools={plan['tools']}")
    if redacted:
        print("plan: redacted keys (fill manually):")
        for key in redacted:
            print(f"  - {key}")
    return 0


def cmd_runs_compare(args: argparse.Namespace) -> int:
    """Compare two runs for deterministic equivalence (P-149).

    Exit 0 equivalent, 1 different, 2 unusable input.
    """
    import json

    from researchclaw.evidence.run_equivalence import compare_runs

    left = Path(cast(str, args.left))
    right = Path(cast(str, args.right))
    for path in (left, right):
        if not path.is_dir():
            print(f"runs: run directory does not exist: {path}", file=sys.stderr)
            return 2
    try:
        report = compare_runs(left, right)
    except (OSError, ValueError) as exc:
        print(f"runs: comparison failed: {exc}", file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        verdict = "EQUIVALENT" if report["equivalent"] else "DIFFERENT"
        print(
            f"runs: {verdict}  checks={report['checks']}"
            f" differences={len(report['differences'])}"
        )
        for item in report["differences"]:
            if item["kind"] == "artifacts":
                print(
                    f"  - artifacts: changed={item['changed']}"
                    f" missing_in_left={item['missing_in_left']}"
                    f" missing_in_right={item['missing_in_right']}"
                )
            else:
                print(f"  - {item['kind']}: {item}")
    return 0 if report["equivalent"] else 1


# ── Research Enhancement commands (Agent D) ───────────────────────


def cmd_trends(args: argparse.Namespace) -> int:
    """Research trend tracking commands."""
    config_path = Path(cast(str, args.config))
    if not config_path.exists():
        print(f"Error: config file not found: {config_path}", file=sys.stderr)
        return 1

    config = RCConfig.load(config_path, check_paths=False)

    import asyncio

    from researchclaw.trends.feeds import FeedManager
    from researchclaw.trends.trend_analyzer import TrendAnalyzer

    domains = cast(list[str] | None, args.domains) or list(config.research.domains)
    if not domains:
        domains = ["machine learning"]

    feed_manager = FeedManager(
        sources=config.trends.sources,
        s2_api_key=config.llm.s2_api_key,
    )

    if cast(bool, args.digest):
        from researchclaw.trends.daily_digest import DailyDigest

        digest = DailyDigest(feed_manager)
        result = asyncio.run(digest.generate(domains, config.trends.max_papers_per_day))
        print(result)
        return 0

    if cast(bool, args.analyze):
        papers = feed_manager.fetch_recent_papers(domains, max_papers=50)
        analyzer = TrendAnalyzer()
        analysis = analyzer.analyze(papers, config.trends.trend_window_days)
        print(analyzer.generate_trend_report(analysis))
        return 0

    if cast(bool, args.suggest_topics):
        from researchclaw.trends.auto_topic import AutoTopicGenerator
        from researchclaw.trends.opportunity_finder import OpportunityFinder

        papers = feed_manager.fetch_recent_papers(domains, max_papers=50)
        analyzer = TrendAnalyzer()
        finder = OpportunityFinder()
        generator = AutoTopicGenerator(analyzer, finder)
        candidates = asyncio.run(generator.generate_candidates(domains, papers))
        print(generator.format_candidates(candidates))
        return 0

    print("Usage: researchclaw trends --digest|--analyze|--suggest-topics")
    return 0


def cmd_calendar(args: argparse.Namespace) -> int:
    """Conference deadline calendar commands."""
    from researchclaw.calendar.deadlines import ConferenceCalendar
    from researchclaw.calendar.planner import SubmissionPlanner

    calendar = ConferenceCalendar.load_builtin()
    domains = cast(list[str] | None, args.domains)

    if cast(bool, args.upcoming):
        print(calendar.format_upcoming(domains=domains))
        return 0

    plan_venue = cast(str | None, args.plan)
    if plan_venue:
        planner = SubmissionPlanner(calendar)
        print(planner.format_plan(plan_venue))
        return 0

    print("Usage: researchclaw calendar --upcoming|--plan <venue>")
    return 0


def cmd_skills(args: argparse.Namespace) -> int:
    """List, validate, or install skills."""
    from researchclaw.skills.loader import load_skill_from_skillmd, load_skills_from_directory
    from researchclaw.skills.registry import SkillRegistry

    action = args.skills_action or "list"
    user_dir = Path.home() / ".researchclaw" / "skills"

    if action == "list":
        # Build full registry to show all available skills
        custom_dirs: list[str] = []
        if user_dir.is_dir():
            custom_dirs.append(str(user_dir))
        project_skills = Path.cwd() / ".claude" / "skills"
        if project_skills.is_dir():
            custom_dirs.append(str(project_skills))

        registry = SkillRegistry(custom_dirs=custom_dirs)
        skills = registry.list_all()
        if not skills:
            print("No skills loaded.")
            return 0

        # Group by category
        by_cat: dict[str, list] = {}
        for s in skills:
            by_cat.setdefault(s.category, []).append(s)
        for cat in sorted(by_cat):
            print(f"\n[{cat}]")
            for s in sorted(by_cat[cat], key=lambda x: x.name):
                stages = ",".join(str(x) for x in s.applicable_stages) if s.applicable_stages else "all"
                src = "builtin"
                if s.source_dir:
                    sd = str(s.source_dir)
                    if ".researchclaw" in sd:
                        src = "user"
                    elif ".claude" in sd:
                        src = "project"
                    elif ".metaclaw" in sd:
                        src = "metaclaw"
                print(f"  {s.name:<35} stages={stages:<12} ({src})")

        print(f"\nTotal: {len(skills)} skills")
        print(f"\nSkill directories:")
        print(f"  builtin:  researchclaw/skills/builtin/")
        print(f"  user:     {user_dir}/")
        print(f"  project:  .claude/skills/")
        return 0

    elif action == "install":
        # Install a skill from a directory or URL
        source = getattr(args, "source", None)
        if not source:
            print("Usage: researchclaw skills install <path-to-skill-dir>")
            return 1
        source_path = Path(source).expanduser().resolve()
        skill_md = source_path / "SKILL.md"
        if not skill_md.exists():
            # Maybe the path IS the SKILL.md
            if source_path.name == "SKILL.md" and source_path.exists():
                source_path = source_path.parent
                skill_md = source_path / "SKILL.md"
            else:
                print(f"Error: no SKILL.md found in {source_path}")
                return 1

        skill = load_skill_from_skillmd(skill_md)
        if not skill:
            print(f"Error: failed to parse {skill_md}")
            return 1

        # Copy to user skills directory
        target = user_dir / skill.name
        target.mkdir(parents=True, exist_ok=True)
        shutil.copytree(source_path, target, dirs_exist_ok=True)
        print(f"Installed skill '{skill.name}' -> {target}")
        return 0

    elif action == "validate":
        source = getattr(args, "source", None)
        if not source:
            print("Usage: researchclaw skills validate <path-to-SKILL.md>")
            return 1
        path = Path(source).expanduser().resolve()
        if path.is_dir():
            path = path / "SKILL.md"
        if not path.exists():
            print(f"Error: {path} not found")
            return 1
        skill = load_skill_from_skillmd(path)
        if not skill:
            print(f"FAIL: Could not parse {path}")
            return 1
        print(f"OK: {skill.name}")
        print(f"  description: {skill.description[:80]}")
        print(f"  category:    {skill.category}")
        print(f"  stages:      {skill.applicable_stages or 'all'}")
        print(f"  keywords:    {skill.trigger_keywords[:5]}")
        print(f"  body:        {len(skill.body)} chars")
        return 0

    print("Usage: researchclaw skills [list|install|validate]")
    return 1


def cmd_approvals(args: argparse.Namespace) -> int:
    """G4-M3 (D-Q3): grant a run-scoped tool approval (writes approvals.json)."""
    from researchclaw.tools.approvals import grant

    if getattr(args, "approvals_command", None) != "grant":
        print("usage: researchclaw approvals grant --run-id <id> "
              "--tool <name> --by <who>", file=sys.stderr)
        return 2
    run_id = str(args.run_id)
    if not __import__("re").fullmatch(r"rc-\d{8}-\d{6}-[a-f0-9]{6,64}", run_id):
        print(f"invalid run_id: {run_id!r}", file=sys.stderr)
        return 2
    run_dir = Path(args.artifacts_dir) / run_id
    if not run_dir.is_dir():
        print(f"run not found: {run_dir}", file=sys.stderr)
        return 2
    path = grant(run_dir, str(args.tool), by=str(args.by))
    print(json.dumps({
        "success": True,
        "run_id": run_id,
        "tool": str(args.tool),
        "path": str(path),
    }, ensure_ascii=False))
    return 0


def cmd_paper(args: argparse.Namespace) -> int:
    """P-276: list/diff/rollback paper versions (read-only history)."""
    from researchclaw.pipeline.paper_versions import (
        diff_versions,
        list_versions,
        rollback,
    )

    run_dir = Path(args.run_dir)
    command = getattr(args, "paper_command", None)
    if command == "versions":
        rows = list_versions(run_dir)
        if getattr(args, "json", False):
            print(json.dumps(rows, ensure_ascii=False, indent=2))
            return 0
        if not rows:
            print("no paper versions")
            return 0
        for row in rows:
            print(
                f"v{int(row['version']):04d}  stage {row['source_stage']}  "
                f"parent {row['parent']}  {row['created']}"
            )
        return 0
    if command == "diff":
        try:
            print(
                diff_versions(
                    run_dir,
                    int(str(args.v1).lstrip("vV")),
                    int(str(args.v2).lstrip("vV")),
                )
            )
        except FileNotFoundError as exc:
            print(str(exc), file=sys.stderr)
            return 2
        return 0
    if command == "rollback":
        target = rollback(
            run_dir,
            int(str(args.version).lstrip("vV")),
            dry_run=bool(getattr(args, "dry_run", False)),
        )
        if target is None:
            print("paper version not found", file=sys.stderr)
            return 2
        prefix = "would restore" if getattr(args, "dry_run", False) else "restored"
        print(f"{prefix} {target}")
        return 0
    print("usage: researchclaw paper {versions|diff|rollback}", file=sys.stderr)
    return 2


def build_parser() -> argparse.ArgumentParser:
    """Construct and return the top-level argument parser (without parsing)."""
    parser = argparse.ArgumentParser(
        prog="researchclaw",
        description="ResearchClaw — Autonomous Research Pipeline",
    )
    sub = parser.add_subparsers(dest="command")

    run_p = sub.add_parser("run", help="Run the 23-stage research pipeline")
    _ = run_p.add_argument("--topic", "-t", help="Override research topic")
    _ = run_p.add_argument(
        "--config", "-c", default=None,
        help="Config file (default: auto-detect config.arc.yaml or config.yaml)",
    )
    _ = run_p.add_argument("--output", "-o", help="Output directory")
    _ = run_p.add_argument(
        "--from-stage", help="Start from a specific stage (e.g. PAPER_OUTLINE)"
    )
    _ = run_p.add_argument(
        "--restore-snapshot",
        default=None,
        help=(
            "Restore a stage snapshot before running, as STAGE_NAME:VERSION "
            "(e.g. CODE_GENERATION:2); non-destructive, current state is "
            "snapshotted as pre_restore first"
        ),
    )
    _ = run_p.add_argument(
        "--to-stage", help="Stop after this stage completes (e.g. EXPERIMENT_DESIGN)"
    )
    _ = run_p.add_argument(
        "--auto-approve", action="store_true", help="Auto-approve gate stages"
    )
    _ = run_p.add_argument(
        "--incremental-experiment",
        action="store_true",
        help=(
            "Enable non-destructive Stage 12 re-entry for hep-ph collider runs: "
            "snapshot the existing collider_workspace, treat the new "
            "collider_plan.md as a delta, and merge new results.json into "
            "the prior one. Use with --from-stage CODE_GENERATION or "
            "--from-stage EXPERIMENT_RUN."
        ),
    )
    _ = run_p.add_argument(
        "--mode", "-m",
        choices=["full-auto", "gate-only", "checkpoint", "step-by-step",
                 "co-pilot", "express", "thorough", "learning"],
        default=None,
        help="HITL intervention mode (overrides config)",
    )
    _ = run_p.add_argument(
        "--skip-preflight", action="store_true", help="Skip LLM preflight check"
    )
    _ = run_p.add_argument(
        "--resume", action="store_true", help="Resume from last checkpoint"
    )
    _ = run_p.add_argument(
        "--skip-noncritical-stage", action="store_true",
        help="Skip noncritical stages on failure instead of aborting"
    )
    _ = run_p.add_argument(
        "--no-graceful-degradation", action="store_true",
        help="Disable graceful degradation: fail pipeline on quality gate failure"
    )
    _ = run_p.add_argument(
        "--interventions",
        default=None,
        help="Path to scripted HITL interventions JSON file",
    )
    _ = run_p.add_argument(
        "--profile", "-p",
        default=None,
        help=(
            "Domain profile id to deploy (e.g. hep_ph, ml_vision). The profile "
            "supplies config-level defaults (experiment.mode, export.target_conference, "
            "pip_packages, ...) and forces the domain adapter. Run `researchclaw "
            "profile list` to see available profiles. Overrides project.profile."
        ),
    )
    _ = run_p.add_argument(
        "--log-level", default="INFO", type=str.upper,
        choices=["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"],
        help=(
            "Console log level (default: INFO). Before B-31a no root logger "
            "was configured, so INFO progress lines were dropped."
        ),
    )
    _ = run_p.add_argument(
        "--log-file", default=None,
        help="Also append logs to this file (UTF-8) for long unattended runs",
    )
    val_p = sub.add_parser("validate", help="Validate config file")
    _ = val_p.add_argument(
        "--config", "-c", default=None,
        help="Config file (default: auto-detect config.arc.yaml or config.yaml)",
    )
    _ = val_p.add_argument(
        "--no-check-paths", action="store_true", help="Skip path existence checks"
    )

    doc_p = sub.add_parser("doctor", help="Check environment and configuration health")
    _ = doc_p.add_argument(
        "--config", "-c", default=None,
        help="Config file (default: auto-detect config.arc.yaml or config.yaml)",
    )
    _ = doc_p.add_argument("--output", "-o", help="Write JSON report to file")
    _ = doc_p.add_argument(
        "--acp-probe", action="store_true",
        help="ACP only: run one live round-trip to verify authentication",
    )

    init_p = sub.add_parser("init", help="Create config.arc.yaml from example template")
    _ = init_p.add_argument(
        "--force", action="store_true", help="Overwrite existing config.arc.yaml"
    )

    _ = sub.add_parser("setup", help="Check and install optional tools (OpenCode, etc.)")

    # Introspection: show resolved domain / prompt bank / stage extras
    info_p = sub.add_parser(
        "info",
        help="Show resolved config: profile, prompt bank, stage list, extras",
        description=(
            "Summarise the current run configuration — project profile, research "
            "topic, resolved prompt bank (ml or hep_ph), debate role roster, and "
            "the full pipeline stage list with [EXTRA] markers for any stages "
            "that have custom guidance configured via prompts.extra_prompts."
        ),
    )
    _ = info_p.add_argument(
        "--config", "-c", default=None,
        help="Config file (default: auto-detect config.arc.yaml or config.yaml)",
    )
    _ = info_p.add_argument(
        "--profile", "-p", default=None,
        help="Override project.profile for this invocation",
    )

    rpt_p = sub.add_parser("report", help="Generate human-readable run report")
    _ = rpt_p.add_argument(
        "--run-dir", required=True, help="Path to run artifacts directory"
    )
    _ = rpt_p.add_argument("--output", "-o", help="Write report to file")

    # G4-M3 (D-Q3): run-scoped tool approvals
    appr_p = sub.add_parser("approvals", help="Manage run-scoped tool approvals")
    appr_sub = appr_p.add_subparsers(dest="approvals_command")
    grant_p = appr_sub.add_parser("grant", help="Grant approval for one tool")
    _ = grant_p.add_argument("--run-id", required=True, help="Pipeline run ID")
    _ = grant_p.add_argument("--tool", required=True, help="Tool name")
    _ = grant_p.add_argument("--by", required=True, help="Approver identity")
    _ = grant_p.add_argument(
        "--artifacts-dir", default="artifacts",
        help="Artifacts root (default: artifacts)",
    )

    # G2 M5 (P-064): offline dual-plane claim audit
    audit_p = sub.add_parser(
        "audit", help="Offline claim or lineage audit for a finished run"
    )
    _ = audit_p.add_argument(
        "what",
        nargs="?",
        choices=("claims", "lineage"),
        default="claims",
        help="Audit kind: claims (default) or lineage (P-277, read-only)",
    )
    _ = audit_p.add_argument(
        "--run-dir", required=True, help="Path to finished run artifacts directory"
    )
    _ = audit_p.add_argument(
        "--json", action="store_true", help="Print the full audit report as JSON"
    )
    _ = audit_p.add_argument(
        "--policy-version",
        type=int,
        default=None,
        help=(
            "Expected claim policy_version to audit against "
            "(default: the kernel's current policy version)"
        ),
    )
    _ = audit_p.add_argument(
        "--output", "-o", help="Write the audit report JSON to this path"
    )

    # P-281: deterministic Stage 10 gate replay
    replay_p = sub.add_parser(
        "replay", help="Replay deterministic Stage 10 gates (case or run dir)"
    )
    _ = replay_p.add_argument(
        "path", help="Case directory (with expected.json) or run directory"
    )
    _ = replay_p.add_argument(
        "--gates-only", action="store_true",
        help="Run deterministic gates only (currently always the case)",
    )
    _ = replay_p.add_argument("--json", action="store_true", help="Print JSON report")
    _ = replay_p.add_argument("--output", "-o", help="Write JSON report to this path")
    _ = replay_p.add_argument(
        "--precision-output",
        help="Write per-gate precision metrics to this JSON path",
    )
    _ = replay_p.add_argument(
        "--shadow-output",
        help="Write shadow-mode observations as JSONL to this path",
    )
    _ = replay_p.add_argument(
        "--metrics-output",
        help="Write G-1..G-5 replay metrics to this JSON path",
    )
    _ = replay_p.add_argument(
        "--baseline", action="store_true",
        help="Print the legacy-gates-only comparison (A-5)",
    )
    _ = replay_p.add_argument(
        "--repeat", type=int, default=1,
        help="Measured corpus repetitions for replay_elapsed_ms (default: 1)",
    )
    _ = replay_p.add_argument(
        "--warmup", type=int, default=0,
        help="Discarded warmup corpus runs before timing (default: 0)",
    )

    # P-285: read-only run explanation
    explain_p = sub.add_parser(
        "explain", help="Explain a finished run from its verdicts (read-only)"
    )
    _ = explain_p.add_argument("run_dir", help="Run artifacts directory")
    _ = explain_p.add_argument("--json", action="store_true", help="Print JSON")

    # P-147: ledger query + pipeline-skill reproducibility verification
    act_p = sub.add_parser(
        "actions", help="Query the action ledger of a finished run (read-only)"
    )
    _ = act_p.add_argument("--run-dir", required=True, help="Path to run artifacts directory")
    _ = act_p.add_argument("--tool", default=None, help="Filter by tool name")
    _ = act_p.add_argument("--status", default=None, help="Filter by status (ok/error)")
    _ = act_p.add_argument("--limit", type=int, default=None, help="Max rows to show")
    _ = act_p.add_argument("--json", action="store_true", help="Print full records as JSON")

    ps_p = sub.add_parser(
        "pipeline-skill", help="Verify an exported pipeline skill against its run"
    )
    ps_sub = ps_p.add_subparsers(dest="ps_command", required=True)
    psv_p = ps_sub.add_parser("verify", help="Check artifacts/actions/chain still intact")
    psv_p.add_argument("--skill-dir", required=True, help="Exported skill directory")
    _ = psv_p.add_argument("--run-dir", required=True, help="Run artifacts directory")
    _ = psv_p.add_argument("--json", action="store_true", help="Print the report as JSON")

    psp_p = ps_sub.add_parser("plan", help="Emit a reuse plan from the sanitized config")
    _ = psp_p.add_argument("--skill-dir", required=True, help="Exported skill directory")
    _ = psp_p.add_argument("--json", action="store_true", help="Print the plan as JSON")

    # P-149: deterministic rerun equivalence comparison
    runs_p = sub.add_parser("runs", help="Compare two finished runs (read-only)")
    runs_sub = runs_p.add_subparsers(dest="runs_command", required=True)
    cmp_p = runs_sub.add_parser("compare", help="Check two runs for deterministic equivalence")
    _ = cmp_p.add_argument("--left", required=True, help="Left run artifacts directory")
    _ = cmp_p.add_argument("--right", required=True, help="Right run artifacts directory")
    _ = cmp_p.add_argument("--json", action="store_true", help="Print the report as JSON")

    # G1b: supervisor（A1-3）
    sup_p = sub.add_parser("supervisor", help="Supervise a run and restart retryable failures")
    _ = sup_p.add_argument("--output", "-o", required=True,
                           help="Run directory to supervise")
    _ = sup_p.add_argument("--config", "-c", default=None, help="Config file path")
    _ = sup_p.add_argument("--max-restarts", type=int, default=5)
    _ = sup_p.add_argument("--max-wall-seconds", type=float, default=1800)
    _ = sup_p.add_argument(
        "--hitl-priority", action="store_true",
        help="Use the HITL lane when multi_project admission is enabled",
    )

    # G7: cross-run operational view（P-172）
    ops_p = sub.add_parser("ops", help="Read-only operational view across runs")
    _ = ops_p.add_argument("--runs-root", default="artifacts",
                           help="Directory containing run directories")
    _ = ops_p.add_argument("--json", action="store_true",
                           help="Print the view as JSON")

    # P-177: ResearchPlan maintenance (rebuild from stage artifacts)
    plan_p = sub.add_parser("plan", help="ResearchPlan maintenance")
    plan_sub = plan_p.add_subparsers(dest="plan_command", required=True)
    plan_rb = plan_sub.add_parser("rebuild", help="Rebuild plan from stage artifacts")
    _ = plan_rb.add_argument("--run-dir", required=True,
                             help="Run artifacts directory")
    _ = plan_rb.add_argument("--stage", type=int, default=9,
                             help="Stage to record the plan update against")
    _ = plan_rb.add_argument("--json", action="store_true",
                             help="Print the result as JSON")

    # P-276: paper version registry
    paper_p = sub.add_parser("paper", help="Paper version registry (list/diff/rollback)")
    paper_sub = paper_p.add_subparsers(dest="paper_command", required=True)
    pv_p = paper_sub.add_parser("versions", help="List registered paper versions")
    _ = pv_p.add_argument("--run-dir", required=True, help="Run artifacts directory")
    _ = pv_p.add_argument("--json", action="store_true", help="Print as JSON")
    pd_p = paper_sub.add_parser("diff", help="Unified diff between two versions")
    _ = pd_p.add_argument("--run-dir", required=True, help="Run artifacts directory")
    _ = pd_p.add_argument("v1", help="Old version (e.g. 2 or v0002)")
    _ = pd_p.add_argument("v2", help="New version (e.g. 3 or v0003)")
    pr_p = paper_sub.add_parser("rollback", help="Restore a version to run_dir/paper.md")
    _ = pr_p.add_argument("--run-dir", required=True, help="Run artifacts directory")
    _ = pr_p.add_argument("version", help="Version to restore (e.g. 2 or v0002)")
    _ = pr_p.add_argument("--dry-run", action="store_true", help="Only print the target")

    # G7: soak toolchain（P-160）
    soak_p = sub.add_parser("soak", help="Run/verify long-running soak sessions")
    soak_sub = soak_p.add_subparsers(dest="soak_command", required=True)
    soak_run_p = soak_sub.add_parser("run", help="Run a resumable run with injected restarts")
    _ = soak_run_p.add_argument("--output", "-o", required=True, help="Run directory")
    _ = soak_run_p.add_argument("--config", "-c", default=None, help="Config file path")
    _ = soak_run_p.add_argument("--duration", default="72h",
                                help="Wall-clock limit (e.g. 72h, 90m, 5s)")
    _ = soak_run_p.add_argument("--max-restarts", type=int, default=3)
    _ = soak_run_p.add_argument("--inject-at-stages", default="3,7,11",
                                help="Comma-separated stage numbers for hard-kill injection")
    _ = soak_run_p.add_argument("--poll-seconds", type=float, default=5.0)
    _ = soak_run_p.add_argument("--reference-run", default=None,
                                help="Baseline run directory for convergence comparison")
    _ = soak_run_p.add_argument("--json", action="store_true", help="Print the report as JSON")

    soak_verify_p = soak_sub.add_parser("verify", help="Verify event replay and convergence")
    _ = soak_verify_p.add_argument("--output", "-o", required=True, help="Run directory")
    _ = soak_verify_p.add_argument("--reference-run", default=None,
                                   help="Baseline run directory for convergence comparison")
    _ = soak_verify_p.add_argument("--json", action="store_true", help="Print the report as JSON")

    soak_report_p = soak_sub.add_parser("report", help="Re-render an existing soak report")
    _ = soak_report_p.add_argument("--output", "-o", required=True, help="Run directory")
    _ = soak_report_p.add_argument("--json", action="store_true", help="Print the report as JSON")

    # A: Web platform
    srv_p = sub.add_parser("serve", help="Start the web server")
    _ = srv_p.add_argument("--config", "-c", default="config.yaml", help="Config file path")
    _ = srv_p.add_argument("--host", default="", help="Host to bind (default from config)")
    _ = srv_p.add_argument("--port", type=int, default=0, help="Port (default from config)")
    _ = srv_p.add_argument("--monitor-dir", help="Artifacts dir to monitor")

    dash_p = sub.add_parser("dashboard", help="Start dashboard-only server")
    _ = dash_p.add_argument("--config", "-c", default="config.yaml", help="Config file path")
    _ = dash_p.add_argument("--host", default="", help="Host to bind")
    _ = dash_p.add_argument("--port", type=int, default=0, help="Port")
    _ = dash_p.add_argument("--monitor-dir", help="Artifacts dir to monitor")

    wiz_p = sub.add_parser("wizard", help="Run the setup wizard")
    _ = wiz_p.add_argument("--output", "-o", help="Write config to file")

    # C1: Multi-project management
    proj_p = sub.add_parser("project", help="Multi-project management")
    _ = proj_p.add_argument(
        "project_action",
        choices=["list", "status", "create", "switch", "compare"],
        help="Project action",
    )
    _ = proj_p.add_argument("--name", "-n", help="Project name")
    _ = proj_p.add_argument("--names", nargs="*", help="Project names (for compare)")
    _ = proj_p.add_argument("--topic", "-t", help="Research topic")
    _ = proj_p.add_argument(
        "--config", "-c", default="config.yaml", help="Config file path"
    )

    # C3: MCP integration
    mcp_p = sub.add_parser("mcp", help="MCP integration")
    _ = mcp_p.add_argument(
        "--start", action="store_true", help="Start MCP server"
    )
    _ = mcp_p.add_argument(
        "--config", "-c", default=None, help="Config file path (optional)"
    )
    _ = mcp_p.add_argument(
        "--transport",
        default="stdio",
        choices=["stdio"],
        help="MCP transport (only stdio is implemented)",
    )

    # C4: Overleaf sync
    ovl_p = sub.add_parser("overleaf", help="Overleaf bidirectional sync")
    _ = ovl_p.add_argument("--sync", action="store_true", help="Run sync")
    _ = ovl_p.add_argument("--status", action="store_true", help="Show status")
    _ = ovl_p.add_argument("--run-dir", help="Run artifacts directory")
    _ = ovl_p.add_argument(
        "--config", "-c", default="config.yaml", help="Config file path"
    )

    # D1: Research trend tracking
    trends_p = sub.add_parser("trends", help="Research trend tracking")
    _ = trends_p.add_argument("--digest", action="store_true", help="Generate daily digest")
    _ = trends_p.add_argument("--analyze", action="store_true", help="Analyze trends")
    _ = trends_p.add_argument(
        "--suggest-topics", action="store_true", help="Suggest research topics"
    )
    _ = trends_p.add_argument("--config", "-c", default="config.yaml", help="Config file path")
    _ = trends_p.add_argument("--domains", nargs="+", help="Override domains")

    # Domain profiles (deployable — bundle prompts + infra defaults per domain)
    prof_p = sub.add_parser(
        "profile",
        help="List, inspect, create, validate, edit, or delete domain profiles",
        description=(
            "Manage domain profiles (hep_ph, ml_vision, ...). Profiles bundle "
            "prompt specialisations and deployment defaults (experiment mode, "
            "target conference, Docker image, pip packages). `create` launches "
            "an interactive wizard with autocomplete suggestions."
        ),
    )
    _ = prof_p.add_argument(
        "profile_action",
        nargs="?",
        default="list",
        choices=[
            "list", "show", "path", "dirs", "schema",
            "create", "validate", "edit", "delete",
        ],
        help=(
            "Action — list: show all profiles; show: print a profile's YAML; "
            "path: print a profile's file path; dirs: list search directories; "
            "schema: dump autocomplete vocabularies (JSON); create: interactive "
            "wizard; validate: check a profile for errors; edit: open profile "
            "in $EDITOR; delete: remove a user-created profile (default: list)"
        ),
    )
    _ = prof_p.add_argument(
        "profile_id",
        nargs="?",
        default=None,
        help="Profile id (required for show/path/validate/edit/delete; "
             "optional for create — wizard will ask)",
    )
    # `create` wizard + non-interactive path
    _ = prof_p.add_argument(
        "--from-yaml",
        default=None,
        metavar="FILE",
        help="create: read profile spec from YAML/JSON file (non-interactive)",
    )
    _ = prof_p.add_argument(
        "--target-dir",
        default=None,
        metavar="DIR",
        help="create: write the new profile into this directory "
             "(default: ~/.researchclaw/profiles/)",
    )
    _ = prof_p.add_argument(
        "--force", "-f",
        action="store_true",
        help="create/delete: overwrite existing or skip confirmation",
    )
    _ = prof_p.add_argument(
        "--yes", "-y",
        action="store_true",
        help="delete: skip the confirmation prompt",
    )
    _ = prof_p.add_argument(
        "--json",
        action="store_true",
        help="schema/list: emit machine-readable JSON",
    )
    _ = prof_p.add_argument(
        "--non-interactive",
        action="store_true",
        help="create: fail instead of prompting (requires --from-yaml or flags)",
    )
    # Direct spec flags for scripted `create` (alternative to --from-yaml)
    _ = prof_p.add_argument("--display-name", default=None)
    _ = prof_p.add_argument("--parent", default=None,
                             help="Parent domain (ml, hep_ph, physics, ...)")
    _ = prof_p.add_argument("--mode", default=None,
                             help="preferred_experiment_mode")
    _ = prof_p.add_argument("--project-mode", default=None,
                             help="preferred_project_mode (docs-first | semi-auto | full-auto)")
    _ = prof_p.add_argument("--venue", default=None,
                             help="preferred_target_conference (e.g. jhep, neurips_2025)")
    _ = prof_p.add_argument("--metric-key", default=None)
    _ = prof_p.add_argument("--metric-direction", default=None,
                             choices=[None, "maximize", "minimize"])
    _ = prof_p.add_argument("--docker-image", default=None)
    _ = prof_p.add_argument("--gpu", action="store_true", default=None,
                             help="Mark gpu_required: true")
    _ = prof_p.add_argument("--time-budget", type=int, default=None,
                             dest="time_budget", metavar="SECS")
    _ = prof_p.add_argument("--max-iter", type=int, default=None,
                             dest="max_iter")
    _ = prof_p.add_argument("--paradigm", default=None,
                             help="experiment_paradigm (comparison, simulation, ...)")
    _ = prof_p.add_argument("--entry-point", default=None,
                             dest="entry_point")
    _ = prof_p.add_argument("--pip", action="append", default=None,
                             metavar="PKG",
                             help="Add a pip package (repeatable)")
    _ = prof_p.add_argument("--library", action="append", default=None,
                             metavar="LIB", dest="libraries",
                             help="Add a core library (repeatable)")
    _ = prof_p.add_argument("--keyword", action="append", default=None,
                             metavar="KW", dest="keywords",
                             help="Add a paper keyword (repeatable)")

    # Skills management
    sk_p = sub.add_parser("skills", help="List, install, or validate skills")
    _ = sk_p.add_argument("skills_action", nargs="?", default="list",
                          choices=["list", "install", "validate"],
                          help="Action to perform (default: list)")
    _ = sk_p.add_argument("source", nargs="?", default=None,
                          help="Path for install/validate")

    # D4: Conference deadline calendar
    cal_p = sub.add_parser("calendar", help="Conference deadline calendar")
    _ = cal_p.add_argument("--upcoming", action="store_true", help="Show upcoming deadlines")
    _ = cal_p.add_argument("--plan", help="Generate submission timeline for a venue")
    _ = cal_p.add_argument("--domains", nargs="+", help="Filter by domain")

    # HITL: Attach to running pipeline
    attach_p = sub.add_parser("attach", help="Attach to a running/paused pipeline for HITL interaction")
    _ = attach_p.add_argument("run_dir", help="Path to run artifacts directory")

    # HITL: Check pipeline status
    status_p = sub.add_parser("status", help="Show pipeline and HITL status")
    _ = status_p.add_argument("run_dir", help="Path to run artifacts directory")

    # HITL: Approve a gate
    approve_p = sub.add_parser("approve", help="Approve the current HITL gate")
    _ = approve_p.add_argument("run_dir", help="Path to run artifacts directory")
    _ = approve_p.add_argument("--message", "-m", default="", help="Approval note")

    # HITL: Reject a gate
    reject_p = sub.add_parser("reject", help="Reject the current HITL gate")
    _ = reject_p.add_argument("run_dir", help="Path to run artifacts directory")
    _ = reject_p.add_argument("--reason", "-r", default="", help="Rejection reason")

    # HITL: Inject guidance
    guide_p = sub.add_parser("guide", help="Inject guidance for a pipeline stage")
    _ = guide_p.add_argument("run_dir", help="Path to run artifacts directory")
    _ = guide_p.add_argument("--stage", "-s", type=int, required=True, help="Target stage number")
    _ = guide_p.add_argument("--message", "-m", required=True, help="Guidance text")

    # P-252 (W6): run frame projection / verification
    frame_p = sub.add_parser("frame", help="Run frame projection (P-252)")
    frame_sub = frame_p.add_subparsers(dest="frame_command", required=True)
    frame_build = frame_sub.add_parser("build", help="Build and persist one frame")
    for _frame_parser in (frame_build,):
        _ = _frame_parser.add_argument("--run-dir", required=True)
        _ = _frame_parser.add_argument("--stage", type=int, required=True)
        _ = _frame_parser.add_argument("--attempt", type=int, default=None)
    frame_verify = frame_sub.add_parser("verify", help="Verify one frame digest")
    _ = frame_verify.add_argument("--run-dir", required=True)
    _ = frame_verify.add_argument("--stage", type=int, required=True)
    _ = frame_verify.add_argument("--attempt", type=int, default=None)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    command = cast(str | None, args.command)

    if command == "run":
        return cmd_run(args)
    elif command == "supervisor":
        return cmd_supervisor(args)
    elif command == "ops":
        return cmd_ops(args)
    elif command == "plan":
        return cmd_plan(args)
    elif command == "paper":
        return cmd_paper(args)
    elif command == "soak":
        return cmd_soak(args)
    elif command == "validate":
        return cmd_validate(args)
    elif command == "doctor":
        return cmd_doctor(args)
    elif command == "init":
        return cmd_init(args)
    elif command == "setup":
        return cmd_setup(args)
    elif command == "info":
        return cmd_info(args)
    elif command == "report":
        return cmd_report(args)
    elif command == "approvals":
        return cmd_approvals(args)
    elif command == "audit":
        return cmd_audit(args)
    elif command == "replay":
        return cmd_replay(args)
    elif command == "explain":
        return cmd_explain(args)
    elif command == "actions":
        return cmd_actions(args)
    elif command == "pipeline-skill":
        return cmd_pipeline_skill(args)
    elif command == "frame":
        return cmd_frame(args)
    elif command == "runs":
        return cmd_runs_compare(args)
    elif command == "serve":
        return cmd_serve(args)
    elif command == "dashboard":
        return cmd_dashboard(args)
    elif command == "wizard":
        return cmd_wizard(args)
    elif command == "project":
        return cmd_project(args)
    elif command == "mcp":
        return cmd_mcp(args)
    elif command == "overleaf":
        return cmd_overleaf(args)
    elif command == "trends":
        return cmd_trends(args)
    elif command == "calendar":
        return cmd_calendar(args)
    elif command == "skills":
        return cmd_skills(args)
    elif command == "profile":
        return cmd_profile(args)
    elif command == "attach":
        return cmd_attach(args)
    elif command == "status":
        return cmd_status(args)
    elif command == "approve":
        return cmd_hitl_approve(args)
    elif command == "reject":
        return cmd_hitl_reject(args)
    elif command == "guide":
        return cmd_hitl_guide(args)
    else:
        parser.print_help()
        return 0


# ---------------------------------------------------------------------------
# Profile subcommand
# ---------------------------------------------------------------------------


# ---- Wizard helpers (TTY prompts + autocomplete pick-lists) ---------------

def _is_tty() -> bool:
    try:
        return sys.stdin.isatty() and sys.stdout.isatty()
    except Exception:  # noqa: BLE001
        return False


def _prompt_str(label: str, *, default: str = "", example: str = "") -> str:
    hint_parts: list[str] = []
    if default:
        hint_parts.append(f"default: {default}")
    if example:
        hint_parts.append(f"e.g. {example}")
    hint = f" [{' | '.join(hint_parts)}]" if hint_parts else ""
    try:
        raw = input(f"{label}{hint}: ").strip()
    except EOFError:
        raw = ""
    return raw or default


def _prompt_int(label: str, *, default: int = 0, example: str = "") -> int:
    while True:
        raw = _prompt_str(label, default=str(default) if default else "", example=example)
        if not raw:
            return default
        try:
            return int(raw)
        except ValueError:
            print(f"  ! '{raw}' is not an integer. Try again.")


def _prompt_bool(label: str, *, default: bool = False) -> bool:
    suffix = "[Y/n]" if default else "[y/N]"
    raw = _prompt_str(f"{label} {suffix}").lower()
    if not raw:
        return default
    return raw in ("y", "yes", "true", "1")


def _prompt_choice(
    label: str,
    choices: list[str],
    *,
    default: str = "",
    allow_custom: bool = False,
) -> str:
    """Numbered pick-list. Accepts 1-based number, the value itself, or blank for default."""
    print(f"{label}:")
    for idx, val in enumerate(choices, start=1):
        marker = "*" if val == default else " "
        print(f"  {marker} {idx:>2}. {val}")
    tail = "  (press Enter for default"
    if default:
        tail += f" '{default}'"
    tail += "; type a value not on the list" if allow_custom else ""
    tail += ")"
    print(tail)
    while True:
        raw = _prompt_str("  >").strip()
        if not raw:
            return default
        if raw.isdigit():
            i = int(raw)
            if 1 <= i <= len(choices):
                return choices[i - 1]
            print(f"  ! pick 1..{len(choices)}")
            continue
        if raw in choices:
            return raw
        if allow_custom:
            return raw
        print(f"  ! '{raw}' is not one of the listed options. Try again.")


def _prompt_multi_select(
    label: str,
    choices: list[str],
    *,
    default_selected: list[str] | None = None,
    allow_custom: bool = True,
) -> list[str]:
    """Numbered multi-select. Type '1,2,5' to pick, '+torch,numpy' to add custom."""
    default_selected = list(default_selected or [])
    print(f"{label}:")
    for idx, val in enumerate(choices, start=1):
        marker = "*" if val in default_selected else " "
        print(f"  {marker} {idx:>2}. {val}")
    print(
        "  (comma-separated numbers or names; prefix with '+' to add custom; "
        "Enter = keep the marked defaults; '-' = clear all)"
    )
    raw = _prompt_str("  >").strip()
    if not raw:
        return default_selected
    if raw == "-":
        return []
    selected: list[str] = list(default_selected)
    for tok in (t.strip() for t in raw.split(",") if t.strip()):
        if tok.startswith("+") and allow_custom:
            custom = tok[1:].strip()
            if custom and custom not in selected:
                selected.append(custom)
            continue
        if tok.isdigit():
            i = int(tok)
            if 1 <= i <= len(choices):
                val = choices[i - 1]
                if val not in selected:
                    selected.append(val)
            continue
        if tok in choices:
            if tok not in selected:
                selected.append(tok)
        elif allow_custom:
            if tok not in selected:
                selected.append(tok)
    return selected


_PARENT_DEFAULT_HINTS: dict[str, dict[str, Any]] = {
    "ml": {
        "mode": "docker", "venue": "neurips_2025",
        "metric_key": "accuracy", "metric_dir": "maximize",
        "docker_image": "researchclaw/sandbox-ml:latest",
        "gpu": True, "time_budget": 1800, "max_iter": 5,
    },
    "hep_ph": {
        "mode": "collider_agent", "venue": "jhep",
        "metric_key": "exclusion_95cl", "metric_dir": "maximize",
        "docker_image": "", "gpu": False,
        "time_budget": 7200, "max_iter": 5,
    },
    "physics": {
        "mode": "docker", "venue": "prd",
        "metric_key": "primary_metric", "metric_dir": "maximize",
        "docker_image": "researchclaw/sandbox-generic:latest",
        "gpu": False, "time_budget": 3600, "max_iter": 5,
    },
}


def _wizard_build_spec(initial_id: str = "") -> dict[str, Any]:
    """Interactive profile wizard. Returns a spec dict ready for create_profile."""
    from researchclaw.domains.deploy import (
        keyword_suggestions,
        library_suggestions,
        schema_vocabularies,
        validate_profile_id,
    )

    vocab = schema_vocabularies()
    print("\n=== Create domain profile (interactive) ===")
    print("Press Ctrl+C at any time to abort. Every field has a default or can be left blank.\n")

    # Profile id
    pid = initial_id.strip()
    while True:
        pid = _prompt_str("Profile id (lowercase, digits, underscore)",
                          default=pid, example="my_domain, hep_dark_matter")
        err = validate_profile_id(pid)
        if err is None:
            break
        print(f"  ! {err}")
        pid = ""

    display = _prompt_str(
        "Display name", default=pid.replace("_", " ").title(),
        example="Dark Matter Phenomenology",
    )

    parent = _prompt_choice(
        "Parent domain",
        vocab["parent_domains"],
        default="ml",
        allow_custom=True,
    )
    hints = _PARENT_DEFAULT_HINTS.get(parent, _PARENT_DEFAULT_HINTS["ml"])

    mode = _prompt_choice(
        "Preferred experiment mode (fills experiment.mode)",
        vocab["experiment_modes"],
        default=hints["mode"],
    )
    pmode = _prompt_choice(
        "Preferred project mode (fills project.mode)",
        vocab["project_modes"],
        default="full-auto",
    )
    venue = _prompt_choice(
        "Preferred target conference (fills export.target_conference)",
        vocab["target_conferences"],
        default=hints["venue"],
    )

    tbudget = _prompt_int(
        "Default time budget in seconds (0 = leave unset)",
        default=int(hints["time_budget"]),
        example="1800 for quick ML, 7200 for HEP runs",
    )
    max_iter = _prompt_int(
        "Default max pipeline iterations (0 = leave unset)",
        default=int(hints["max_iter"]),
        example="3, 5, 10",
    )
    metric_key = _prompt_str(
        "Default metric key", default=hints["metric_key"],
        example="accuracy, f1, exclusion_95cl, chi2",
    )
    metric_dir = _prompt_choice(
        "Metric direction",
        vocab["metric_directions"],
        default=hints["metric_dir"],
    )

    docker_image = _prompt_choice(
        "Docker image (blank = no default)",
        vocab["docker_images"] + [""],
        default=hints["docker_image"],
        allow_custom=True,
    )
    gpu_required = _prompt_bool("Require GPU?", default=bool(hints["gpu"]))

    paradigm = _prompt_choice(
        "Experiment paradigm",
        vocab["paradigms"],
        default="comparison",
    )

    pip_packages = _prompt_multi_select(
        "Pip packages pre-installed in sandbox",
        library_suggestions(parent),
        default_selected=library_suggestions(parent)[:5],
    )
    core_libs = _prompt_multi_select(
        "Core libraries (documented in the profile for prompts)",
        library_suggestions(parent),
        default_selected=pip_packages[:4],
    )
    keywords = _prompt_multi_select(
        "Paper keywords (help the detector + LLM)",
        keyword_suggestions(parent),
        default_selected=keyword_suggestions(parent)[:3],
    )

    entry_point = _prompt_str("Entry point filename", default="main.py",
                              example="main.py, run.py, experiment.py")

    spec: dict[str, Any] = {
        "domain_id": pid,
        "display_name": display,
        "parent_domain": parent,
        "preferred_experiment_mode": mode,
        "preferred_project_mode": pmode,
        "preferred_target_conference": venue,
        "default_time_budget_sec": tbudget,
        "default_max_iterations": max_iter,
        "default_metric_key": metric_key,
        "default_metric_direction": metric_dir,
        "docker_image": docker_image,
        "gpu_required": gpu_required,
        "pip_packages": pip_packages,
        "core_libraries": core_libs,
        "paper_keywords": keywords,
        "experiment_paradigm": paradigm,
        "entry_point": entry_point,
    }
    return spec


def _spec_from_flags(args: argparse.Namespace) -> dict[str, Any]:
    """Build a partial spec dict from CLI flags (scripted / non-interactive)."""
    spec: dict[str, Any] = {}
    pid = cast(str | None, args.profile_id)
    if pid:
        spec["domain_id"] = pid
    mapping = {
        "display_name": args.display_name,
        "parent_domain": args.parent,
        "preferred_experiment_mode": args.mode,
        "preferred_project_mode": args.project_mode,
        "preferred_target_conference": args.venue,
        "default_metric_key": args.metric_key,
        "default_metric_direction": args.metric_direction,
        "docker_image": args.docker_image,
        "default_time_budget_sec": args.time_budget,
        "default_max_iterations": args.max_iter,
        "experiment_paradigm": args.paradigm,
        "entry_point": args.entry_point,
    }
    for key, val in mapping.items():
        if val is not None and val != "":
            spec[key] = val
    if args.gpu is True:
        spec["gpu_required"] = True
    if args.pip:
        spec["pip_packages"] = list(args.pip)
    if args.libraries:
        spec["core_libraries"] = list(args.libraries)
    if args.keywords:
        spec["paper_keywords"] = list(args.keywords)
    return spec


# ---- Main dispatcher -------------------------------------------------------


def cmd_profile(args: argparse.Namespace) -> int:
    """List / show / locate / create / validate / edit / delete domain profiles."""
    from researchclaw.domains.deploy import (
        create_profile,
        default_user_profile_dir,
        delete_profile,
        describe_profile,
        is_package_profile,
        list_deployable_profiles,
        profile_search_dirs,
        resolve_profile_path,
        schema_vocabularies,
        validate_profile_data,
        validate_profile_id,
        writable_profile_dirs,
    )

    action = cast(str, args.profile_action or "list")
    profile_id = cast(str | None, args.profile_id)

    # ---- list ---------------------------------------------------------------
    if action == "list":
        entries = list_deployable_profiles()
        if getattr(args, "json", False):
            import json as _json
            print(_json.dumps(entries, indent=2))
            return 0
        if not entries:
            print("No profiles found.")
            return 0
        width = max(len(e["profile_id"]) for e in entries)
        for entry in entries:
            mode = entry.get("preferred_experiment_mode") or "—"
            venue = entry.get("preferred_target_conference") or "—"
            print(
                f"  {entry['profile_id']:<{width}}  "
                f"{entry['display_name']:<40}  mode={mode:<16} venue={venue}"
            )
        print(f"\nTotal: {len(entries)} profiles")
        print(
            "\nDeploy with:\n"
            "  researchclaw run --profile <id>\n"
            "or set project.profile in config.yaml\n"
            "\nCreate a new profile:\n"
            "  researchclaw profile create                # interactive wizard\n"
            "  researchclaw profile create my_id --from-yaml spec.yaml\n"
            "\nAdd a new domain by dropping <id>.yaml into:\n"
            "  ./profiles/                          (project-local)\n"
            "  ~/.researchclaw/profiles/            (user-wide)\n"
            "  researchclaw/domains/profiles/       (package — read-only)"
        )
        return 0

    # ---- dirs ---------------------------------------------------------------
    if action == "dirs":
        search = profile_search_dirs()
        writable = [p.resolve() for p in writable_profile_dirs()]
        print("Profile search directories (first hit wins):")
        for idx, d in enumerate(search, 1):
            flag = "writable" if d.resolve() in writable else "read-only"
            present = "exists" if d.is_dir() else "missing"
            print(f"  {idx}. {d}   [{flag}, {present}]")
        print("\nDefault target for `profile create`:")
        print(f"  {default_user_profile_dir()}")
        print("\nOverride with RESEARCHCLAW_PROFILES_DIR, or pass --target-dir.")
        return 0

    # ---- schema -------------------------------------------------------------
    if action == "schema":
        vocab = schema_vocabularies()
        if getattr(args, "json", False):
            import json as _json
            print(_json.dumps(vocab, indent=2))
            return 0
        print("Accepted values for profile fields:\n")
        for key, val in vocab.items():
            if isinstance(val, list):
                print(f"{key}:")
                for v in val:
                    print(f"  - {v}")
            elif isinstance(val, dict):
                print(f"{key} (by parent_domain):")
                for parent, items in val.items():
                    print(f"  {parent}: {', '.join(items)}")
            print()
        return 0

    # ---- create -------------------------------------------------------------
    if action == "create":
        spec_source = cast(str | None, args.from_yaml)
        target_dir = (
            Path(cast(str, args.target_dir)).expanduser().resolve()
            if args.target_dir else None
        )

        if spec_source:
            spec_path = Path(spec_source).expanduser().resolve()
            if not spec_path.is_file():
                print(f"Error: --from-yaml file not found: {spec_path}", file=sys.stderr)
                return 1
            try:
                import yaml as _yaml
                spec = _yaml.safe_load(spec_path.read_text(encoding="utf-8")) or {}
            except Exception as exc:  # noqa: BLE001
                print(f"Error: could not parse {spec_path}: {exc}", file=sys.stderr)
                return 1
            if not isinstance(spec, dict):
                print(f"Error: {spec_path} must be a YAML/JSON mapping.", file=sys.stderr)
                return 1
            if profile_id and not spec.get("domain_id"):
                spec["domain_id"] = profile_id
        else:
            spec = _spec_from_flags(args)
            need_wizard = not args.non_interactive
            have_enough = bool(spec.get("domain_id"))
            if need_wizard and _is_tty():
                try:
                    spec = _wizard_build_spec(initial_id=spec.get("domain_id", ""))
                except (KeyboardInterrupt, EOFError):
                    print("\nAborted.")
                    return 130
            elif not have_enough:
                print(
                    "Error: profile create needs either --from-yaml, a TTY for "
                    "the interactive wizard, or at least --id/profile_id + "
                    "--display-name via flags.",
                    file=sys.stderr,
                )
                return 1

        # Validate before writing.
        errors = validate_profile_data(spec)
        if errors:
            print("Profile data failed validation:", file=sys.stderr)
            for e in errors:
                print(f"  - {e}", file=sys.stderr)
            return 1

        # Show summary + confirm if interactive.
        pid = spec["domain_id"]
        dest = target_dir or default_user_profile_dir()
        print("\n=== Profile summary ===")
        for key in (
            "domain_id", "display_name", "parent_domain",
            "preferred_experiment_mode", "preferred_project_mode",
            "preferred_target_conference",
            "default_time_budget_sec", "default_max_iterations",
            "default_metric_key", "default_metric_direction",
            "docker_image", "gpu_required", "experiment_paradigm",
            "entry_point",
        ):
            val = spec.get(key, "")
            if val in (None, "", 0, False):
                continue
            print(f"  {key}: {val}")
        for key in ("pip_packages", "core_libraries", "paper_keywords"):
            vals = spec.get(key) or []
            if vals:
                print(f"  {key}: {', '.join(vals)}")
        print(f"  -> will write to: {dest / (pid + '.yaml')}")

        if _is_tty() and not args.force and not args.non_interactive:
            if not _prompt_bool("Write profile?", default=True):
                print("Aborted.")
                return 0

        try:
            written = create_profile(spec, target_dir=target_dir, force=args.force)
        except FileExistsError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            print("Tip: pass --force to overwrite, or pick a different id.",
                  file=sys.stderr)
            return 2
        except ValueError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1

        print(f"\n✓ Created profile '{pid}' at {written}")
        print("\nNext steps:")
        print(f"  researchclaw profile show {pid}")
        print(f"  researchclaw run --profile {pid}")
        print("  (or set project.profile: " + pid + " in config.yaml)")
        return 0

    # ---- validate -----------------------------------------------------------
    if action == "validate":
        if not profile_id:
            print("Error: 'profile validate' requires a profile id.", file=sys.stderr)
            return 1
        try:
            from researchclaw.domains.deploy import load_profile_yaml
            data = load_profile_yaml(profile_id)
        except FileNotFoundError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1
        errors = validate_profile_data(data)
        if errors:
            print(f"✗ Profile '{profile_id}' has {len(errors)} issue(s):")
            for e in errors:
                print(f"  - {e}")
            return 1
        print(f"✓ Profile '{profile_id}' is valid.")
        return 0

    # ---- edit ---------------------------------------------------------------
    if action == "edit":
        if not profile_id:
            print("Error: 'profile edit' requires a profile id.", file=sys.stderr)
            return 1
        path = resolve_profile_path(profile_id)
        if path is None:
            print(f"Error: profile '{profile_id}' not found.", file=sys.stderr)
            return 1
        if is_package_profile(profile_id):
            print(
                f"Note: {path} is a bundled profile (read-only). Copy it into "
                f"{default_user_profile_dir()} first to override.",
                file=sys.stderr,
            )
        editor = os.environ.get("EDITOR", "").strip()
        if not editor:
            print(f"$EDITOR not set — open the file manually:\n  {path}")
            return 0
        import subprocess
        rc = subprocess.call([editor, str(path)])
        return rc

    # ---- delete -------------------------------------------------------------
    if action == "delete":
        if not profile_id:
            print("Error: 'profile delete' requires a profile id.", file=sys.stderr)
            return 1
        err = validate_profile_id(profile_id)
        if err:
            print(f"Error: {err}", file=sys.stderr)
            return 1
        path = resolve_profile_path(profile_id)
        if path is None:
            print(f"Error: profile '{profile_id}' not found.", file=sys.stderr)
            return 1
        if is_package_profile(profile_id):
            print(
                f"Refusing to delete bundled profile at {path}.\n"
                f"To hide it, drop a shadowing <id>.yaml into "
                f"{default_user_profile_dir()} or ./profiles/.",
                file=sys.stderr,
            )
            return 1
        if not args.yes and not args.force and _is_tty():
            if not _prompt_bool(f"Delete profile '{profile_id}' at {path}?",
                                default=False):
                print("Aborted.")
                return 0
        try:
            removed = delete_profile(profile_id)
        except (PermissionError, ValueError, FileNotFoundError) as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1
        print(f"✓ Deleted {removed}")
        return 0

    # ---- show / path (need profile_id) --------------------------------------
    if not profile_id:
        print(
            f"Error: 'profile {action}' requires a profile id.\n"
            "Run 'researchclaw profile list' to see available profiles.",
            file=sys.stderr,
        )
        return 1

    path = resolve_profile_path(profile_id)
    if path is None:
        print(f"Error: profile '{profile_id}' not found.", file=sys.stderr)
        return 1

    if action == "path":
        print(path)
        return 0

    if action == "show":
        info = describe_profile(profile_id)
        print(f"# Profile: {info['display_name']} ({info['profile_id']})")
        print(f"# Source:  {info['source_path']}")
        bundle = " [bundled, read-only]" if is_package_profile(profile_id) else ""
        print(f"# Status:  {'user-created' if not bundle else 'bundled'}{bundle}\n")
        print("# Deployment summary:")
        print(f"#   experiment.mode          = {info['preferred_experiment_mode'] or '(unset)'}")
        print(f"#   project.mode             = {info['preferred_project_mode'] or '(unset)'}")
        print(f"#   export.target_conference = {info['preferred_target_conference'] or '(unset)'}")
        print(f"#   docker.image             = {info['docker_image'] or '(unset)'}")
        print(f"#   docker.gpu_enabled       = {info['gpu_required']}")
        if info["pip_packages"]:
            print(f"#   pip_pre_install          = {', '.join(info['pip_packages'])}")
        print("\n# --- raw YAML ---")
        print(path.read_text(encoding="utf-8").rstrip())
        return 0

    print(f"Unknown profile action: {action}", file=sys.stderr)
    return 1


# ---------------------------------------------------------------------------
# HITL subcommands
# ---------------------------------------------------------------------------


def cmd_attach(args: argparse.Namespace) -> int:
    """Attach to a running/paused pipeline for interactive HITL."""
    run_dir = Path(cast(str, args.run_dir))
    if not run_dir.is_dir():
        print(f"Error: run directory not found: {run_dir}", file=sys.stderr)
        return 1

    from researchclaw.hitl.store import HITLStore
    from researchclaw.hitl.tui.panel import show_pipeline_status, show_intervention_log

    store = HITLStore(run_dir)
    waiting = store.load_waiting()

    # Show current status
    session_data = store.load_session()
    mode = session_data.get("mode", "unknown") if session_data else "unknown"
    show_pipeline_status(run_dir, mode=mode)
    print()

    if waiting is None:
        print("  Pipeline is not waiting for input.")
        print("  Use 'researchclaw status' for full details.")
        return 0

    # Pipeline is waiting — enter interactive mode
    print(f"  Pipeline is paused at Stage {waiting['stage']} ({waiting.get('stage_name', '?')})")
    print(f"  Reason: {waiting.get('reason', '?')}")
    print()

    from researchclaw.hitl.intervention import WaitingState, PauseReason
    from researchclaw.hitl.adapters.cli_adapter import CLIAdapter

    ws = WaitingState.from_dict(waiting)
    adapter = CLIAdapter(run_dir=run_dir)
    human_input = adapter.collect_input(ws)

    # Write response for the pipeline process to pick up
    import json

    response_path = run_dir / "hitl" / "response.json"
    response_path.parent.mkdir(parents=True, exist_ok=True)
    response_path.write_text(
        json.dumps(human_input.to_dict(), indent=2), encoding="utf-8"
    )
    print(f"\n  Response saved. Pipeline will pick it up automatically.")
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    """Show pipeline and HITL status."""
    run_dir = Path(cast(str, args.run_dir))
    if not run_dir.is_dir():
        print(f"Error: run directory not found: {run_dir}", file=sys.stderr)
        return 1

    from researchclaw.hitl.store import HITLStore
    from researchclaw.hitl.tui.panel import show_pipeline_status, show_intervention_log

    store = HITLStore(run_dir)
    session_data = store.load_session()
    mode = session_data.get("mode", "unknown") if session_data else "N/A"

    show_pipeline_status(run_dir, mode=mode)
    print()

    summary = store.get_summary()
    print(f"  HITL interventions: {summary['intervention_count']}")
    print(f"  Chat sessions: stages {summary['chat_stages']}")
    print(f"  Guidance injected: stages {summary['guidance_stages']}")
    print(f"  Snapshots: {summary['snapshot_count']}")

    if store.is_waiting():
        waiting = store.load_waiting()
        if waiting:
            print(f"\n  ⚠ WAITING for input at Stage {waiting['stage']}")
            print(f"    Reason: {waiting.get('reason', '?')}")
            print(f"    Since: {waiting.get('since', '?')}")
            print(f"    Use 'researchclaw attach {run_dir}' to respond.")

    print()
    show_intervention_log(run_dir)
    return 0


def cmd_hitl_approve(args: argparse.Namespace) -> int:
    """Approve the current HITL gate (non-interactive)."""
    run_dir = Path(cast(str, args.run_dir))
    message = cast(str, args.message)

    import json

    response = {"action": "approve", "message": message}
    response_path = run_dir / "hitl" / "response.json"
    response_path.parent.mkdir(parents=True, exist_ok=True)
    response_path.write_text(
        json.dumps(response, indent=2), encoding="utf-8"
    )
    print(f"  Approved. Response saved to {response_path}")
    return 0


def cmd_hitl_reject(args: argparse.Namespace) -> int:
    """Reject the current HITL gate (non-interactive)."""
    run_dir = Path(cast(str, args.run_dir))
    reason = cast(str, args.reason)

    import json

    response = {"action": "reject", "message": reason}
    response_path = run_dir / "hitl" / "response.json"
    response_path.parent.mkdir(parents=True, exist_ok=True)
    response_path.write_text(
        json.dumps(response, indent=2), encoding="utf-8"
    )
    print(f"  Rejected. Response saved to {response_path}")
    return 0


def cmd_hitl_guide(args: argparse.Namespace) -> int:
    """Inject guidance for a pipeline stage."""
    run_dir = Path(cast(str, args.run_dir))
    stage = cast(int, args.stage)
    message = cast(str, args.message)

    from researchclaw.hitl.store import HITLStore

    store = HITLStore(run_dir)
    store.save_guidance(stage, message)

    # Also write to stage dir
    stage_dir = run_dir / f"stage-{stage:02d}"
    stage_dir.mkdir(parents=True, exist_ok=True)
    (stage_dir / "hitl_guidance.md").write_text(message, encoding="utf-8")

    print(f"  Guidance saved for Stage {stage} ({len(message)} chars)")
    return 0


if __name__ == "__main__":
    sys.exit(main())

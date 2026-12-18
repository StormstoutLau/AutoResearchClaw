"""G-3 / G-4 (P-384): transactional probe candidate preflight and regression tracking.

Probe repair candidates are written into a temporary copy of ``experiment/`` and
re-run through the integration probe before they may touch the delivered
directory.  A candidate is accepted only when it fixes at least one
previously-failing step **and** does not turn any previously-passing step into
a failure.  Regressions, no-progress candidates, timeouts and runner errors are
rejected (the original files stay untouched) and recorded as a
``probe_candidate_preflight`` row in ``repair_trace.jsonl``.

Zero new dependencies; stdlib only.
"""
from __future__ import annotations

import hashlib
import shutil
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Mapping

from researchclaw.utils.paths import safe_join


def probe_step_status(probe: Any) -> dict[str, bool]:
    """Map ``step name -> ok`` for every recorded probe step."""
    out: dict[str, bool] = {}
    steps = getattr(probe, "steps", None) or []
    for step in steps:
        if not isinstance(step, Mapping):
            continue
        name = str(step.get("step") or "").strip()
        if not name:
            continue
        out[name] = bool(step.get("ok", True))
    return out


def probe_failed_steps(probe: Any) -> list[str]:
    """Sorted names of failed probe steps (includes ``failed_step``)."""
    status = probe_step_status(probe)
    failed = {name for name, ok in status.items() if not ok}
    if getattr(probe, "ok", True) is False:
        failed_step = str(getattr(probe, "failed_step", "") or "").strip()
        if failed_step:
            failed.add(failed_step)
    return sorted(failed)


def step_regressions(previous_probe: Any, candidate_probe: Any) -> list[str]:
    """Steps that passed before and now fail (or disappeared)."""
    before = probe_step_status(previous_probe)
    after = probe_step_status(candidate_probe)
    return sorted(
        name for name, ok in before.items()
        if ok and not after.get(name, False)
    )


def step_fixes(previous_probe: Any, candidate_probe: Any) -> list[str]:
    """Previously failing steps that now pass in the candidate probe."""
    after_status = probe_step_status(candidate_probe)
    return sorted(
        name for name in probe_failed_steps(previous_probe)
        if after_status.get(name) is True
    )


# P-391 (S-4): rollback switch for coarse->granular monitor progression.
MONITOR_PREFLIGHT_PROGRESS_ENABLED = True

_MONITOR_FINE_PREFIXES = ("monitor:", "monitor_inputs:", "monitor_repeat:")


def monitor_contract_progress(previous_probe: Any, candidate_probe: Any) -> list[str]:
    """P-391 (S-4): accept a candidate that refines a ``monitors`` failure.

    p389 candidate round 1 replaced the coarse ``monitors`` contract-unmet
    failure with a granular ``monitor:DriftMonitor`` runtime failure.  The old
    exact-name diff saw ``fixed=[]`` and rejected it as ``no_progress``, burning
    the repair budget at round 1/3.  Progress here requires:

    * ``previous_probe`` actually failed the ``monitors`` step;
    * the candidate no longer reports ``monitors`` as failed;
    * the candidate probe reached at least one ``monitor:*`` (or
      ``monitor_inputs:*`` / ``monitor_repeat:*``) step;
    * every remaining failed step belongs to the monitor domain (foreign new
      failures remain no-progress; regressions are checked separately).
    """
    if not MONITOR_PREFLIGHT_PROGRESS_ENABLED:
        return []
    before_failed = set(probe_failed_steps(previous_probe))
    if "monitors" not in before_failed:
        return []
    after_status = probe_step_status(candidate_probe)
    if after_status.get("monitors") is False:
        return []
    if str(getattr(candidate_probe, "failed_step", "") or "") == "monitors":
        return []
    steps = getattr(candidate_probe, "steps", None) or []
    reached_monitor = False
    for step in steps:
        if not isinstance(step, Mapping):
            continue
        name = str(step.get("step") or "")
        if name.startswith(_MONITOR_FINE_PREFIXES):
            reached_monitor = True
            break
    if not reached_monitor:
        return []
    after_failed = probe_failed_steps(candidate_probe)
    if any(
        not name.startswith(("monitor:", "monitor_inputs:", "monitor_repeat:"))
        for name in after_failed
    ):
        return []
    return ["monitors->monitor_discovery"]


def candidate_digest(files: Mapping[str, str]) -> str:
    """Stable digest of the candidate file map (no bodies stored in trace)."""
    payload = "\n".join(f"{name}\0{code}" for name, code in sorted(files.items()))
    return "sha256:" + hashlib.sha256(payload.encode("utf-8")).hexdigest()


def alignment_hard_codes(report: Any) -> list[str]:
    """Stable codes of alignment hard failures (e.g. ``core_monitor_missing``)."""
    failures = getattr(report, "hard_failures", None) or []
    codes: list[str] = []
    for item in failures:
        if not isinstance(item, Mapping):
            continue
        code = str(item.get("code") or "").strip()
        if code and code not in codes:
            codes.append(code)
    return codes


@dataclass
class CandidateVerdict:
    """G-3/G-4 verdict for one probe repair candidate."""

    accepted: bool
    reason: str = ""  # "" | regression | no_progress | timeout | probe_error
    regressions: list[str] = field(default_factory=list)
    fixed: list[str] = field(default_factory=list)
    progressed: list[str] = field(default_factory=list)
    steps_before: dict[str, bool] = field(default_factory=dict)
    steps_after: dict[str, bool] = field(default_factory=dict)
    failed_before: list[str] = field(default_factory=list)
    failed_after: list[str] = field(default_factory=list)
    candidate_digest: str = ""
    elapsed_sec: float = 0.0
    error: str = ""
    probe: Any = None

    def diff_text(self) -> str:
        parts: list[str] = []
        if self.regressions:
            parts.append("regressed: " + ", ".join(self.regressions))
        if self.fixed:
            parts.append("fixed: " + ", ".join(self.fixed))
        if self.progressed:
            parts.append("progressed: " + ", ".join(self.progressed))
        if not parts:
            parts.append(
                "failed_steps: " + (", ".join(self.failed_after) or "none"),
            )
        return "; ".join(parts)

    def as_dict(self) -> dict[str, Any]:
        # Keys avoid colliding with repair_trace record fields
        # (accepted/rejected/reason/file/attempt are written by record()).
        return {
            "verdict": "accepted" if self.accepted else (self.reason or "rejected"),
            "verdict_accepted": self.accepted,
            "verdict_reason": self.reason,
            "regressions": list(self.regressions),
            "fixed": list(self.fixed),
            "progressed": list(self.progressed),
            "steps_before": dict(self.steps_before),
            "steps_after": dict(self.steps_after),
            "failed_before": list(self.failed_before),
            "failed_after": list(self.failed_after),
            "diff": self.diff_text(),
            "candidate_digest": self.candidate_digest,
            "elapsed_sec": round(float(self.elapsed_sec), 3),
            "error": str(self.error or "")[:300],
        }


def _default_runner() -> Callable[..., Any]:
    from researchclaw.pipeline.integration_probe import run_probe

    return run_probe


def validate_probe_candidate(
    files: Mapping[str, str],
    *,
    exp_dir: str | Path,
    previous_probe: Any = None,
    run_probe_fn: Callable[..., Any] | None = None,
    timeout_sec: int = 180,
    min_samples: int = 64,
    layers: str = "v1",
    expected_monitors: list[str] | None = None,
) -> CandidateVerdict:
    """Write the candidate into a temp copy of ``exp_dir`` and probe it there.

    The delivered ``exp_dir`` is never written; acceptance/rejection is judged
    only from the step-level diff against ``previous_probe``.
    """
    started = time.monotonic()
    source = Path(exp_dir)
    digest = candidate_digest(files)
    before_status = probe_step_status(previous_probe)
    before_failed = probe_failed_steps(previous_probe)
    runner = run_probe_fn or _default_runner()
    try:
        with tempfile.TemporaryDirectory(prefix="arc-probe-candidate-") as td:
            candidate_dir = Path(td) / "experiment"
            if source.is_dir():
                shutil.copytree(
                    source,
                    candidate_dir,
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
                )
            else:
                candidate_dir.mkdir(parents=True, exist_ok=True)
            for name, code in files.items():
                dest = safe_join(candidate_dir, str(name))
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_text(str(code), encoding="utf-8")
            kwargs: dict[str, Any] = {
                "timeout_sec": timeout_sec,
                "min_samples": min_samples,
                "layers": layers,
            }
            if expected_monitors:
                kwargs["expected_monitors"] = list(expected_monitors)
            candidate_probe = runner(candidate_dir, **kwargs)
    except Exception as exc:  # noqa: BLE001 - preflight must never crash repair
        elapsed = time.monotonic() - started
        return CandidateVerdict(
            accepted=False,
            reason="probe_error",
            steps_before=before_status,
            failed_before=before_failed,
            candidate_digest=digest,
            elapsed_sec=elapsed,
            error=f"{type(exc).__name__}: {exc}",
        )
    elapsed = time.monotonic() - started
    after_status = probe_step_status(candidate_probe)
    after_failed = probe_failed_steps(candidate_probe)
    regressions = step_regressions(previous_probe, candidate_probe)
    fixed = step_fixes(previous_probe, candidate_probe)
    progressed = monitor_contract_progress(previous_probe, candidate_probe)
    failed_step = str(getattr(candidate_probe, "failed_step", "") or "")
    verdict = CandidateVerdict(
        accepted=False,
        regressions=regressions,
        fixed=fixed,
        progressed=progressed,
        steps_before=before_status,
        steps_after=after_status,
        failed_before=before_failed,
        failed_after=after_failed,
        candidate_digest=digest,
        elapsed_sec=elapsed,
        probe=candidate_probe,
        error=str(getattr(candidate_probe, "error", "") or ""),
    )
    if failed_step == "timeout" or getattr(candidate_probe, "code", "") == "timeout":
        verdict.reason = "timeout"
    elif regressions:
        verdict.reason = "regression"
    elif not fixed and not progressed:
        verdict.reason = "no_progress"
    else:
        verdict.accepted = True
        verdict.reason = ""
    return verdict

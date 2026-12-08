"""B-38 M4: replay metrics for Stage 10 contract preflight and repair rounds.

The P-281 replay runner answers "do the legacy gates still match their
fixtures?".  It cannot answer the M4 question: how much did M1/M3 intercept,
roll back or escape, and what did that save?  This module adds those readings
without calling an LLM, executing generated code, or touching a run directory.

Boundary: this is a measurement layer.  It never repairs, never blocks, and
never changes Stage 10.  Missing evidence is reported as ``null`` /
``unmeasured`` -- never as zero.
"""
from __future__ import annotations

import copy
import hashlib
import json
import math
from collections import Counter
from statistics import median
from typing import Any, Iterable, Mapping, Sequence

from researchclaw.pipeline.stage10_preflight import (
    CODES,
    validate_stage10_candidate,
)

METRICS_SCHEMA_VERSION = 1
PREFLIGHT_UNAVAILABLE = "preflight_unavailable"
DURATION_SOURCES = frozenset({"attempt_record", "run_log"})
ROLLED_BACK_PHASES = frozenset({
    "repair_rolled_back",
    "deep_repair_rolled_back",
    "symbol_repair_rolled_back",
})
ACCEPTED_PHASE = "repair_accepted"
STALLED_PHASE = "repair_stalled"


def _round_rate(value: float | None) -> float | None:
    return None if value is None else round(value, 4)


def _percentile(values: Sequence[float], q: float) -> float | None:
    if not values:
        return None
    ordered = sorted(float(value) for value in values)
    if len(ordered) == 1:
        return ordered[0]
    index = max(0, min(len(ordered) - 1, math.ceil(q * len(ordered)) - 1))
    return ordered[index]


def _summary(values: Sequence[float]) -> dict[str, Any]:
    return {
        "samples": len(values),
        "median": median(values) if values else None,
        "p95": _percentile(values, 0.95),
    }


def _reports(value: Any) -> list[Mapping[str, Any]]:
    """Accept a single report, a corpus report, or a list of reports."""
    if isinstance(value, Mapping):
        cases = value.get("cases")
        if isinstance(cases, list):
            return [case for case in cases if isinstance(case, Mapping)]
        return [value]
    return [item for item in value or () if isinstance(item, Mapping)]


def _row_value(row: Mapping[str, Any], key: str) -> Any:
    """Trace rows flatten ``extra`` into the top level; accept both shapes."""
    if key in row:
        return row.get(key)
    extra = row.get("extra")
    return extra.get(key) if isinstance(extra, Mapping) else None


def preflight_gate(
    files: Mapping[str, str],
    blueprint: Mapping[str, Any] | None,
    metric: str = "",
    project: str | None = None,
) -> dict[str, Any]:
    """Run the M1 14-code preflight as one replay gate.

    ``project`` is accepted for call-site symmetry but not read: the replay
    runner already holds the complete file map.  Any validator failure degrades
    to ``preflight_unavailable`` instead of crashing the replay.
    """
    del project
    try:
        issues = validate_stage10_candidate(files, blueprint, metric)
    except Exception as exc:  # noqa: BLE001 - a replay must not crash
        return {
            "ok": False,
            "findings": [f"{PREFLIGHT_UNAVAILABLE}: {exc}"],
            "codes": {PREFLIGHT_UNAVAILABLE: 1},
            "issues": [{
                "code": PREFLIGHT_UNAVAILABLE,
                "file": "",
                "detail": str(exc),
            }],
        }
    codes = Counter(issue.code for issue in issues)
    return {
        "ok": not issues,
        "findings": [issue.as_text() for issue in issues],
        "codes": dict(sorted(codes.items())),
        "issues": [issue.as_dict() for issue in issues],
    }


def normalize_report(report: Mapping[str, Any]) -> dict[str, Any]:
    """Copy a report with machine-specific and timing fields removed.

    A-2 compares two runs across machines, so absolute ``path``/``project``/
    ``case`` values and every timing field must not participate.
    """
    data = copy.deepcopy(dict(report))
    for key in ("path", "project", "timing", "case_timing", "corpus_hash",
                "report_digest", "attempt_seconds", "trace_rows"):
        data.pop(key, None)
    metrics = data.get("metrics")
    gates = metrics.get("gates") if isinstance(metrics, Mapping) else None
    saved = gates.get("saved_duration") if isinstance(gates, Mapping) else None
    if isinstance(saved, Mapping):
        saved.pop("replay_elapsed_ms", None)
        saved.pop("attempt_seconds", None)
    for case in data.get("cases") or ():
        if isinstance(case, dict):
            case.pop("case", None)
            case.pop("timing", None)
            case.pop("case_timing", None)
    return data


def report_digest(report: Mapping[str, Any]) -> str:
    """Stable sha256 of a normalized report."""
    payload = json.dumps(
        normalize_report(report), sort_keys=True, ensure_ascii=False,
        separators=(",", ":"),
    )
    return "sha256:" + hashlib.sha256(payload.encode("utf-8")).hexdigest()


def interception_metrics(case_reports: Any) -> dict[str, Any]:
    """G-1: per-code detected / expected, using ``expected_preflight_codes``."""
    reports = _reports(case_reports)
    by_code: dict[str, dict[str, Any]] = {
        code: {"detected": 0, "expected": 0, "applicable": 0, "rate": None}
        for code in sorted(CODES)
    }
    for report in reports:
        expected = report.get("expected_preflight_codes") or []
        if not isinstance(expected, (list, tuple, set)):
            expected = []
        actual = (
            report.get("gates", {})
            .get("preflight", {})
            .get("codes", {})
        )
        actual_codes = set(actual) if isinstance(actual, Mapping) else set()
        for code in sorted({str(item) for item in expected if str(item)}):
            entry = by_code.setdefault(
                code, {"detected": 0, "expected": 0, "applicable": 0, "rate": None},
            )
            entry["expected"] += 1
            entry["applicable"] += 1
            if code in actual_codes:
                entry["detected"] += 1
    detected_total = 0
    expected_total = 0
    for entry in by_code.values():
        if entry["expected"]:
            entry["rate"] = _round_rate(entry["detected"] / entry["expected"])
        detected_total += entry["detected"]
        expected_total += entry["expected"]
    return {
        "by_code": by_code,
        "overall": {
            "detected": detected_total,
            "expected": expected_total,
            "applicable": expected_total,
            "rate": _round_rate(
                detected_total / expected_total if expected_total else None,
            ),
        },
    }


def repair_metrics(trace_rows: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    """G-2/G-3/G-5 from ``repair_trace.jsonl`` rows (read-only)."""
    rows = [row for row in trace_rows or () if isinstance(row, Mapping)]
    accepted = sum(1 for row in rows if row.get("phase") == ACCEPTED_PHASE)
    rolled_back = sum(1 for row in rows if row.get("phase") in ROLLED_BACK_PHASES)
    stalled = sum(1 for row in rows if row.get("phase") == STALLED_PHASE)
    transactions = accepted + rolled_back
    rounds = transactions + stalled

    introduced: Counter[str] = Counter()
    unchanged = 0
    changed = 0
    for row in rows:
        codes = _row_value(row, "introduced") or []
        if isinstance(codes, (list, tuple, set)):
            introduced.update(str(code) for code in codes if str(code))
        before = _row_value(row, "before_digest")
        after = _row_value(row, "after_digest")
        if before and after:
            if before == after:
                unchanged += 1
            else:
                changed += 1

    return {
        "rollback": {
            "rolled_back": rolled_back,
            "accepted": accepted,
            "rate": _round_rate(
                rolled_back / transactions if transactions else None,
            ),
        },
        "no_progress": {
            "stalled": stalled,
            "rounds": rounds,
            "rate": _round_rate(stalled / rounds if rounds else None),
        },
        "issue_delta": {
            "new": sum(introduced.values()),
            "new_codes": dict(sorted(introduced.items())),
            "unchanged": unchanged,
            "changed": changed,
            "closed": None,
            "source": "repair_trace",
        },
    }


def saved_duration_metrics(
    case_reports: Any,
    trace_rows: Iterable[Mapping[str, Any]] = (),
    attempt_seconds: Iterable[float] = (),
) -> dict[str, Any]:
    """G-4: measured replay time plus counterfactual avoided time.

    ``replay_elapsed_ms`` is measured by the runner.  ``avoided_seconds`` is
    only accepted from an explicit ``case_timing`` block with a known
    ``duration_source``; everything else is ``unmeasured`` (never zero).
    ``attempt_seconds`` is observed time from attempt records and is reported
    separately -- it is not renamed into a saving.
    """
    del trace_rows  # reserved for attempt-record fallback; no invented data
    value = case_reports
    corpus_timing = {}
    if isinstance(value, Mapping) and isinstance(value.get("timing"), Mapping):
        corpus_timing = value["timing"].get("replay_elapsed_ms") or {}
    reports = _reports(value)
    avoided: list[float] = []
    unmeasurable = 0
    sources: Counter[str] = Counter()
    for report in reports:
        timing = report.get("case_timing")
        if not isinstance(timing, Mapping):
            unmeasurable += 1
            continue
        source = str(timing.get("duration_source") or "")
        seconds = timing.get("avoided_seconds")
        if source not in DURATION_SOURCES or not isinstance(seconds, (int, float)):
            unmeasurable += 1
            continue
        if float(seconds) < 0:
            unmeasurable += 1
            continue
        avoided.append(float(seconds))
        sources[source] += 1
    replay_block = {
        "samples": int(corpus_timing.get("samples") or 0),
        "median": corpus_timing.get("median"),
        "p95": corpus_timing.get("p95"),
    }
    avoided_block = {
        "samples": len(avoided),
        "median": median(avoided) if avoided else None,
        "p95": _percentile(avoided, 0.95),
        "unmeasurable": unmeasurable,
        "sources": dict(sorted(sources.items())),
    }
    observed = [
        float(value) for value in attempt_seconds
        if isinstance(value, (int, float)) and float(value) >= 0
    ]
    attempt_block = {
        "samples": len(observed),
        "median": median(observed) if observed else None,
        "p95": _percentile(observed, 0.95),
        "total": round(sum(observed), 3) if observed else None,
    }
    return {
        "replay_elapsed_ms": replay_block,
        "avoided_seconds": avoided_block,
        "attempt_seconds": attempt_block,
    }


def _corpus_issue_delta(case_reports: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    closed = 0
    new = 0
    unchanged = 0
    applicable = 0
    for report in case_reports:
        expected = report.get("expected_preflight_codes") or []
        if not isinstance(expected, (list, tuple, set)) or not expected:
            continue
        applicable += 1
        actual = report.get("gates", {}).get("preflight", {}).get("codes", {})
        expected_codes = {str(code) for code in expected if str(code)}
        actual_codes = {str(code) for code in actual} if isinstance(actual, Mapping) else set()
        closed += len(expected_codes - actual_codes)
        new += len(actual_codes - expected_codes)
        unchanged += len(expected_codes & actual_codes)
    return {
        "closed": closed if applicable else None,
        "new": new if applicable else None,
        "unchanged": unchanged if applicable else None,
        "applicable": applicable,
        "source": "corpus",
    }


def build_metrics(
    case_reports: Any,
    trace_rows: Iterable[Mapping[str, Any]] = (),
    attempt_seconds: Iterable[float] = (),
) -> dict[str, Any]:
    """G-1..G-5 with explicit denominators; one block never crashes another."""
    reports = _reports(case_reports)
    repair = repair_metrics(trace_rows)
    return {
        "schema_version": METRICS_SCHEMA_VERSION,
        "gates": {
            "interception": interception_metrics(reports),
            "rollback": repair["rollback"],
            "no_progress": repair["no_progress"],
            "saved_duration": saved_duration_metrics(
                case_reports, trace_rows, attempt_seconds,
            ),
            "issue_delta": {
                "corpus": _corpus_issue_delta(reports),
                "trace": repair["issue_delta"],
            },
        },
    }


def baseline_view(case_reports: Any) -> dict[str, Any]:
    """Legacy-gates-only view (M1 preflight removed) for A-5 comparison."""
    reports = _reports(case_reports)
    cases = []
    for report in reports:
        gates = {
            name: value
            for name, value in (report.get("gates") or {}).items()
            if name != "preflight"
        }
        cases.append({
            "case": report.get("case") or report.get("path") or "",
            "gates": gates,
            "ok": all(bool(gate.get("ok")) for gate in gates.values()),
        })
    return {
        "preflight": False,
        "cases": cases,
        "ok": all(case["ok"] for case in cases),
    }


def compare_views(
    current: Mapping[str, Any], baseline: Mapping[str, Any],
) -> dict[str, Any]:
    """A-5: what the M1 preflight adds over the legacy-gate baseline."""
    current_cases = {
        str(case.get("case", "")): case
        for case in (current.get("cases") or [])
        if isinstance(case, Mapping)
    }
    baseline_cases = {
        str(case.get("case", "")): case
        for case in (baseline.get("cases") or [])
        if isinstance(case, Mapping)
    }
    codes_added: Counter[str] = Counter()
    for case in current_cases.values():
        codes = (
            case.get("gates", {})
            .get("preflight", {})
            .get("codes", {})
        )
        if isinstance(codes, Mapping):
            codes_added.update({str(code): int(count) for code, count in codes.items()})
    new_blocking = 0
    for name, case in current_cases.items():
        other = baseline_cases.get(name)
        if not isinstance(other, Mapping):
            continue
        current_failed = not case.get("ok") or case.get("preflight_ok") is False
        baseline_ok = bool(other.get("ok"))
        if current_failed and baseline_ok:
            new_blocking += 1
    return {
        "baseline_preflight": False,
        "codes_added": dict(sorted(codes_added.items())),
        "codes_removed": {},
        "cases_with_new_blocking": new_blocking,
    }


def corpus_hash(case_reports: Any) -> str:
    """Content hash of the normalized cases, independent of paths and timing."""
    payloads = [
        json.dumps(
            normalize_report(report), sort_keys=True, ensure_ascii=False,
            separators=(",", ":"),
        )
        for report in _reports(case_reports)
    ]
    payloads.sort()
    return "sha256:" + hashlib.sha256(
        "\n".join(payloads).encode("utf-8"),
    ).hexdigest()

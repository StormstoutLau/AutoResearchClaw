"""E1 calibration harness for the Stage 10 alignment judge (P-254 / R-253a).

Computes the confusion matrix and FPR/FNR/unknown rates of the alignment
pipeline against 20 labelled products.  Two modes:

* ``hard`` (default): A1 hard checks only.  Recorded as a baseline; it can
  never certify E1 because the A3 judge is not exercised.
* ``judge``: A1 + A3 via ``build_report``; requires a configured reviewer
  model.  Exit 0 only when FPR <= 10%, FNR <= 20% and unknown <= 20%.

``stage10_alignment_judge`` must stay ``warn`` until this harness reports
``e1_eligible=true``.

Usage:
    python tools/alignment_calib/run_calibration.py --json-out <path>
    python tools/alignment_calib/run_calibration.py --judge --config <yaml> \
        --json-out <path>
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

_HERE = Path(__file__).resolve().parent
_ROOT = _HERE.parents[1]
for _path in (_ROOT, _HERE):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from calib_cases import CASES, CalibCase  # noqa: E402
from researchclaw.pipeline.stage10_alignment import (  # noqa: E402
    RUBRIC_VERSION,
    build_report,
    hard_checks,
)

POSITIVE = "misaligned"
DEFAULT_THRESHOLDS = {"fpr_max": 0.10, "fnr_max": 0.20, "unknown_max": 0.20}


def _load_reviewer(config_path: str | Path):
    """Build the independent reviewer client; ``None`` means unconfigured."""
    from researchclaw.config import load_config
    from researchclaw.llm import build_reviewer_llm

    config = load_config(config_path, check_paths=False)
    return build_reviewer_llm(config)


def evaluate_case(
    case: CalibCase,
    *,
    use_judge: bool,
    reviewer_llm=None,
) -> dict:
    """Run one case and return its row (id/label/verdict/failures)."""
    failures = hard_checks(case.topic, case.files, case.blueprint, case.plan)
    judge: dict = {}
    digest = ""
    if use_judge:
        report = build_report(
            case.topic,
            case.files,
            case.blueprint,
            case.plan,
            reviewer_llm,
        )
        verdict = report.verdict
        failures = report.hard_failures
        judge = report.judge
        digest = report.evidence_digest
    else:
        verdict = POSITIVE if failures else "aligned"
    return {
        "id": case.id,
        "label": case.label,
        "category": case.category,
        "verdict": verdict,
        "hard_failure_codes": [item.get("code", "") for item in failures],
        "judge_verdict": str(judge.get("verdict", "")),
        "judge_anchors": list(judge.get("anchors", []) or []),
        "evidence_digest": digest,
    }


def compute_metrics(rows: list[dict], thresholds: dict | None = None) -> dict:
    """Confusion matrix and rates; ``misaligned`` is the positive class."""
    limits = dict(DEFAULT_THRESHOLDS if thresholds is None else thresholds)
    tp = fn = fp = tn = unknown = 0
    for row in rows:
        label, verdict = row["label"], row["verdict"]
        if verdict == "unknown":
            unknown += 1
        elif label == POSITIVE and verdict == POSITIVE:
            tp += 1
        elif label == POSITIVE and verdict == "aligned":
            fn += 1
        elif label == "aligned" and verdict == POSITIVE:
            fp += 1
        elif label == "aligned" and verdict == "aligned":
            tn += 1
    total = len(rows)
    fpr = fp / (fp + tn) if (fp + tn) else 0.0
    fnr = fn / (fn + tp) if (fn + tp) else 0.0
    unknown_rate = unknown / total if total else 0.0
    breaches: list[dict] = []
    if fpr > limits["fpr_max"]:
        breaches.append({"metric": "fpr", "value": round(fpr, 6),
                         "limit": limits["fpr_max"]})
    if fnr > limits["fnr_max"]:
        breaches.append({"metric": "fnr", "value": round(fnr, 6),
                         "limit": limits["fnr_max"]})
    if unknown_rate > limits["unknown_max"]:
        breaches.append({"metric": "unknown", "value": round(unknown_rate, 6),
                         "limit": limits["unknown_max"]})
    return {
        "total": total,
        "tp": tp,
        "fn": fn,
        "fp": fp,
        "tn": tn,
        "unknown": unknown,
        "fpr": round(fpr, 6),
        "fnr": round(fnr, 6),
        "unknown_rate": round(unknown_rate, 6),
        "passed": not breaches,
        "breaches": breaches,
    }


def run_calibration(
    cases: list[CalibCase] | tuple[CalibCase, ...] | None = None,
    *,
    use_judge: bool = False,
    reviewer_llm=None,
    thresholds: dict | None = None,
) -> dict:
    """Evaluate all cases and return a JSON-serialisable result."""
    selected = list(CASES if cases is None else cases)
    rows = [
        evaluate_case(case, use_judge=use_judge, reviewer_llm=reviewer_llm)
        for case in selected
    ]
    metrics = compute_metrics(rows, thresholds)
    if not use_judge:
        status = "baseline-only"
    elif reviewer_llm is None:
        status = "pending"
    elif metrics["passed"]:
        status = "calibrated"
    else:
        status = "failed"
    return {
        "schema": "alignment-e1-calibration/v1",
        "rubric_version": RUBRIC_VERSION,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "mode": "judge" if use_judge else "hard",
        "status": status,
        "e1_eligible": bool(use_judge and reviewer_llm is not None
                            and metrics["passed"]),
        "thresholds": dict(DEFAULT_THRESHOLDS if thresholds is None else thresholds),
        "metrics": metrics,
        "rows": rows,
    }


def _write_json(result: dict, path: str | Path) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def _print_summary(result: dict) -> None:
    metrics = result["metrics"]
    print(
        "mode={mode} status={status} total={total} "
        "tp={tp} fn={fn} fp={fp} tn={tn} unknown={unknown}".format(
            mode=result["mode"], status=result["status"], **metrics
        )
    )
    print(
        "FPR={fpr:.2%} FNR={fnr:.2%} unknown={unknown_rate:.2%} "
        "passed={passed}".format(**metrics)
    )
    for breach in metrics["breaches"]:
        print(
            "BREACH {metric}={value:.2%} > {limit:.0%}".format(**breach)
        )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run the E1 alignment calibration set (P-254)."
    )
    parser.add_argument(
        "--judge",
        action="store_true",
        help="run the A3 rubric judge (requires --config with reviewer_model)",
    )
    parser.add_argument("--config", help="config yaml used to build the reviewer")
    parser.add_argument("--json-out", help="write the full result as JSON")
    parser.add_argument(
        "--allow-pending",
        action="store_true",
        help="exit 0 when the judge is unconfigured (calibration pending)",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="hard baseline exits 1 when a threshold is breached",
    )
    args = parser.parse_args(argv)

    if args.config and not args.judge:
        parser.error("--config requires --judge")

    reviewer = None
    if args.judge:
        if not args.config:
            parser.error("--judge requires --config")
        reviewer = _load_reviewer(args.config)
        if reviewer is None:
            result = run_calibration(use_judge=True, reviewer_llm=None)
            if args.json_out:
                _write_json(result, args.json_out)
            _print_summary(result)
            print("judge unavailable: llm.reviewer_model is unset; E1 pending")
            return 0 if args.allow_pending else 2

    result = run_calibration(use_judge=args.judge, reviewer_llm=reviewer)
    if args.json_out:
        _write_json(result, args.json_out)
    _print_summary(result)
    if args.judge:
        return 0 if result["e1_eligible"] else 1
    if args.strict and not result["metrics"]["passed"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""B-38 M4 replay metrics (P-337)."""

from __future__ import annotations

import json
from pathlib import Path

from researchclaw.replay import replay_corpus, replay_path
from researchclaw.replay_metrics import (
    build_metrics,
    compare_views,
    normalize_report,
    preflight_gate,
    repair_metrics,
    report_digest,
    saved_duration_metrics,
)

CORPUS = Path(__file__).resolve().parents[1] / "tools" / "gate_replay" / "corpus"
CLEAN_MAIN = '''\
def main():
    print("METRIC_DEF: primary_metric")


if __name__ == "__main__":
    main()
'''


def _case(
    root: Path,
    *,
    main: str = CLEAN_MAIN,
    blueprint: dict | None = None,
    expected: dict | None = None,
    extra_files: dict[str, str] | None = None,
) -> Path:
    case = root / "case"
    (case / "files").mkdir(parents=True)
    (case / "architecture_spec.json").write_text(
        json.dumps(blueprint or {"files": []}), encoding="utf-8",
    )
    (case / "files" / "main.py").write_text(main, encoding="utf-8")
    for name, code in (extra_files or {}).items():
        (case / "files" / name).write_text(code, encoding="utf-8")
    if expected is not None:
        (case / "expected.json").write_text(
            json.dumps(expected), encoding="utf-8",
        )
    return case


def test_preflight_gate_reports_stable_codes(tmp_path: Path) -> None:
    main = "def main():\n    print('METRIC_DEF: primary_metric')\n"
    gate = preflight_gate({"main.py": main}, {"files": []})

    assert gate["ok"] is False
    assert gate["codes"]
    assert all(isinstance(code, str) for code in gate["codes"])
    assert gate["issues"][0]["code"] in gate["codes"]


def test_preflight_gate_agrees_with_validator_vocabulary() -> None:
    from researchclaw.pipeline.stage10_preflight import CODES

    report = replay_path(CORPUS / "signature-drift")
    codes = set(report["gates"]["preflight"]["codes"])

    assert codes
    assert codes <= CODES


def test_interception_rate_uses_expected_codes() -> None:
    report = replay_corpus(CORPUS)
    by_code = report["metrics"]["gates"]["interception"]["by_code"]

    assert by_code["signature_mismatch"]["expected"] == 1
    assert by_code["signature_mismatch"]["detected"] == 1
    assert by_code["signature_mismatch"]["rate"] == 1.0


def test_interception_rate_marks_a_miss(tmp_path: Path) -> None:
    case = _case(
        tmp_path,
        expected={"gates": {"preflight": True}, "expected_preflight_codes": ["symbol_missing"]},
    )
    report = replay_path(case)
    by_code = build_metrics([report])["gates"]["interception"]["by_code"]

    assert by_code["symbol_missing"]["expected"] == 1
    assert by_code["symbol_missing"]["detected"] == 0
    assert by_code["symbol_missing"]["rate"] == 0.0


def test_normalized_report_is_path_independent(tmp_path: Path) -> None:
    first = _case(tmp_path / "a")
    second = _case(tmp_path / "b")
    one = replay_path(first)
    two = replay_path(second)

    assert normalize_report(one) == normalize_report(two)
    assert report_digest(one) == report_digest(two)


def test_report_digest_ignores_timing(tmp_path: Path) -> None:
    case = _case(tmp_path)
    report = replay_path(case)
    report["timing"] = {"replay_elapsed_ms": 1.0}
    report["metrics"]["gates"]["saved_duration"]["attempt_seconds"] = {
        "samples": 1, "median": 2.0, "p95": 2.0, "total": 2.0,
    }

    assert report_digest(report) == report_digest(
        {key: value for key, value in report.items() if key != "timing"},
    )


def test_timing_reports_median_and_sample_count() -> None:
    report = replay_corpus(CORPUS, repeats=3, warmup=1)
    timing = report["timing"]["replay_elapsed_ms"]

    assert timing["samples"] == 3
    assert timing["median"] >= 0
    assert timing["p95"] >= timing["median"]


def test_saved_duration_is_unmeasured_without_timing() -> None:
    report = replay_corpus(CORPUS)
    duration = report["metrics"]["gates"]["saved_duration"]["avoided_seconds"]

    assert duration["median"] is None
    assert duration["unmeasurable"] == len(report["cases"])


def test_saved_duration_reads_case_timing(tmp_path: Path) -> None:
    case = _case(
        tmp_path,
        expected={
            "gates": {"preflight": True},
            "timing": {"duration_source": "run_log", "avoided_seconds": 12.5},
        },
    )
    report = replay_path(case)
    duration = saved_duration_metrics([report])["avoided_seconds"]

    assert duration["samples"] == 1
    assert duration["median"] == 12.5


def test_repair_metrics_from_trace(tmp_path: Path) -> None:
    rows = [
        {"phase": "repair_accepted", "extra": {"issue_digest": "a"}},
        {"phase": "repair_rolled_back", "extra": {"introduced": ["symbol_missing"]}},
        {"phase": "deep_repair_rolled_back", "extra": {"introduced": ["sig"]}},
        {"phase": "repair_stalled", "reason": "no_new_diagnosis"},
    ]
    metrics = repair_metrics(rows)

    assert metrics["rollback"]["rolled_back"] == 2
    assert metrics["rollback"]["accepted"] == 1
    assert metrics["rollback"]["rate"] == round(2 / 3, 4)
    assert metrics["no_progress"]["stalled"] == 1
    assert metrics["issue_delta"]["new"] == 2


def test_baseline_comparison_excludes_preflight() -> None:
    report = replay_corpus(CORPUS)
    comparison = compare_views(report, report["baseline"])

    assert all("preflight" not in case["gates"] for case in report["baseline"]["cases"])
    assert comparison["codes_added"]
    assert comparison["baseline_preflight"] is False


def test_corpus_stays_within_size_bounds() -> None:
    files = [path for path in CORPUS.rglob("*") if path.is_file()]
    total = sum(path.stat().st_size for path in files)

    assert total <= 1024 * 1024
    assert max(path.stat().st_size for path in files) <= 50 * 1024


def test_report_has_corpus_hash_and_schema() -> None:
    report = replay_corpus(CORPUS)

    assert report["corpus_hash"].startswith("sha256:")
    assert report["metrics_schema_version"] == 1
    assert "unmeasurable" in report["metrics"]["gates"]["saved_duration"]["avoided_seconds"]


def test_replay_does_not_write_the_run_dir(tmp_path: Path) -> None:
    case = _case(tmp_path)
    before = sorted(path.name for path in (case / "files").iterdir())
    replay_path(case)
    after = sorted(path.name for path in (case / "files").iterdir())

    assert before == after
    assert not (case / "stage-10").exists()


def test_preflight_can_be_disabled(tmp_path: Path) -> None:
    case = _case(tmp_path)
    report = replay_path(case, preflight=False)

    assert "preflight" not in report["gates"]
    assert report["ok"] is True
    assert report["preflight_ok"] is None


def test_repair_metrics_from_run_dir(tmp_path: Path) -> None:
    stage = tmp_path / "stage-10"
    (stage / "experiment").mkdir(parents=True)
    (stage / "architecture_spec.json").write_text('{"files": []}', encoding="utf-8")
    (stage / "experiment" / "main.py").write_text(CLEAN_MAIN, encoding="utf-8")
    (stage / "repair_trace.jsonl").write_text(
        "\n".join([
            json.dumps({"phase": "repair_accepted", "extra": {"issue_digest": "a"}}),
            json.dumps({"phase": "repair_rolled_back", "introduced": ["symbol_missing"]}),
            json.dumps({"phase": "repair_stalled", "reason": "no_new_diagnosis"}),
        ]) + "\n",
        encoding="utf-8",
    )

    report = replay_path(tmp_path)

    assert report["metrics"]["gates"]["rollback"]["rolled_back"] == 1
    assert report["metrics"]["gates"]["rollback"]["accepted"] == 1
    assert report["metrics"]["gates"]["no_progress"]["stalled"] == 1
    assert report["metrics"]["gates"]["issue_delta"]["trace"]["new"] == 1


def test_attempt_seconds_from_run_dir(tmp_path: Path) -> None:
    stage = tmp_path / "stage-10"
    (stage / "experiment").mkdir(parents=True)
    (stage / "architecture_spec.json").write_text('{"files": []}', encoding="utf-8")
    (stage / "experiment" / "main.py").write_text(CLEAN_MAIN, encoding="utf-8")
    attempts = tmp_path / "attempts" / "stage-10"
    attempts.mkdir(parents=True)
    (attempts / "attempt-1.json").write_text(
        json.dumps({
            "started_at": "2026-12-08T10:00:00+00:00",
            "ended_at": "2026-12-08T10:01:00+00:00",
        }),
        encoding="utf-8",
    )

    report = replay_path(tmp_path)
    attempt = report["metrics"]["gates"]["saved_duration"]["attempt_seconds"]

    assert attempt["samples"] == 1
    assert attempt["total"] == 60.0

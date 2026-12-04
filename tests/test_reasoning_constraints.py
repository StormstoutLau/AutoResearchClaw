"""Tests for P-275 reasoning constraints and body-level paper claims."""

from __future__ import annotations

import json
from pathlib import Path

from researchclaw.evidence.paper_claims import (
    build_paper_claim_report,
    build_reasoning_constraints_report,
    extract_claim_evidence_table,
    extract_paper_claims,
    write_stage17_reports,
)

_CLAIM_ID = "c-0123abcd"


def _codes(report: dict) -> set[str]:
    return {warning["code"] for warning in report["warnings"]}


def _draft(
    *,
    table: bool = True,
    stats_before: bool = True,
    confirmatory_stats: bool = True,
    falsifier: bool = False,
) -> str:
    table_block = (
        "| Claim | Source ID | Locator | Evidence type |\n"
        "| --- | --- | --- | --- |\n"
        f"| Main gain | [{_CLAIM_ID}] | Results | experiment |\n\n"
        if table
        else ""
    )
    stats = "## Statistical protocol\nEstimator: mean; sample size n=30; threshold 0.05.\n\n"
    results = (
        "## Results\n"
        f"The method improves accuracy [confirmatory] [{_CLAIM_ID}]"
        + (" sample size n=30, threshold 0.05." if confirmatory_stats else ".")
        + (" Falsifier: a regression on the holdout set would refute it." if falsifier else "")
        + "\n"
    )
    return "# Draft\n\n" + table_block + (stats + results if stats_before else results + stats)


# ---------------------------------------------------------------------------
# Reasoning constraints
# ---------------------------------------------------------------------------

def test_missing_claim_table_warns() -> None:
    report = build_reasoning_constraints_report(_draft(table=False))
    assert "RC-01" in _codes(report)
    assert report["checks"]["claim_evidence_table"] is False


def test_stats_block_must_precede_results() -> None:
    good = build_reasoning_constraints_report(_draft(stats_before=True))
    bad = build_reasoning_constraints_report(_draft(stats_before=False))
    assert "RC-02" not in _codes(good)
    assert "RC-02" in _codes(bad)


def test_confirmatory_claim_requires_stats_and_falsifier() -> None:
    report = build_reasoning_constraints_report(
        _draft(confirmatory_stats=False, falsifier=False)
    )
    codes = _codes(report)
    assert "RC-03" in codes
    assert "RC-04" in codes


def test_confirmatory_claim_with_stats_and_falsifier_passes() -> None:
    report = build_reasoning_constraints_report(
        _draft(confirmatory_stats=True, falsifier=True)
    )
    assert "RC-03" not in _codes(report)
    assert "RC-04" not in _codes(report)


def test_exploratory_label_satisfies_label_requirement() -> None:
    draft = (
        "# Draft\n\n"
        "## Results\n"
        f"An exploratory probe suggests a trend [{_CLAIM_ID}].\n"
    )
    assert "RC-05" not in _codes(build_reasoning_constraints_report(draft))


# ---------------------------------------------------------------------------
# Body-level claim extraction
# ---------------------------------------------------------------------------

def test_extract_table_and_markers() -> None:
    draft = _draft()
    table = extract_claim_evidence_table(draft)
    assert table and table[0]["claim"] == "Main gain"
    claims = extract_paper_claims(draft)
    assert any(claim["origin"] == "table" for claim in claims)
    assert any(claim["origin"] == "marker" for claim in claims)


def test_unknown_marker_is_reported() -> None:
    draft = f"# Draft\n\n## Results\nA claim [{_CLAIM_ID}].\n"
    report = build_paper_claim_report(draft, stage9_claims=[])
    assert report["unknown_markers"] == [_CLAIM_ID]
    assert "PC-01" in _codes(report)


def test_undelivered_claim_is_reported() -> None:
    draft = f"# Draft\n\n## Results\nA claim [{_CLAIM_ID}].\n"
    stage9 = [{"claim_id": _CLAIM_ID, "status": "rejected", "statement": "x"}]
    report = build_paper_claim_report(draft, stage9_claims=stage9)
    assert report["undelivered_markers"] == [_CLAIM_ID]
    assert "PC-02" in _codes(report)


def test_confirmatory_body_claim_missing_stats_hits_ar02() -> None:
    draft = (
        "# Draft\n\n"
        "## Results\n"
        f"This is a confirmatory claim [{_CLAIM_ID}].\n"
    )
    stage9 = [
        {
            "claim_id": _CLAIM_ID,
            "claim_class": "C",
            "claim_type": "exploratory",
            "statement": "This is a confirmatory claim.",
            "evidence": [],
            "reasoning_chain": [],
            "stats_protocol": None,
            "falsifier": {"condition": "", "test_ref": ""},
            "formality": {"status": "formal", "reason": None},
            "status": "speculation",
        }
    ]
    report = build_paper_claim_report(draft, stage9_claims=stage9)
    assert any(item["code"] == "AR-02" for item in report["ar_findings"])


def test_write_stage17_reports(tmp_path: Path) -> None:
    stage_dir = tmp_path / "stage-17"
    stage_dir.mkdir()
    (stage_dir / "paper_draft.md").write_text(_draft(), encoding="utf-8")
    artifacts = write_stage17_reports(
        stage_dir, _draft(), [], prompt_version="v1"
    )
    assert set(artifacts) == {
        "paper_claims.jsonl",
        "reasoning_constraints_report.json",
        "paper_claim_report.json",
    }
    lines = (stage_dir / "paper_claims.jsonl").read_text(encoding="utf-8").splitlines()
    assert lines and json.loads(lines[0])["origin"] == "table"
    report = json.loads(
        (stage_dir / "paper_claim_report.json").read_text(encoding="utf-8")
    )
    assert report["prompt_version"] == "v1"

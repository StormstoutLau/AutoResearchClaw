"""P-278: fail-closed integrity gates.

Covers the four registered gaps:
- missing/empty claim stream at Stage 20 and Stage 23,
- hallucinated citations at Stage 23 (block vs warn),
- fabrication REJECT at Stage 22 (block vs sanitize),
- degraded statistical validity at Stage 14 (strict vs default).
"""
from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

from researchclaw.adapters import AdapterBundle
from researchclaw.config import RCConfig
from researchclaw.evidence.stage_hooks import run_stage20_gate
from researchclaw.pipeline.stages import StageStatus


def _config(kb_root: Path, **sections) -> RCConfig:
    data = {
        "project": {"name": "gate-fail-closed"},
        "research": {"topic": "fail-closed gates"},
        "runtime": {"timezone": "UTC"},
        "notifications": {"channel": "console"},
        "knowledge_base": {"root": str(kb_root)},
        "llm": {
            "provider": "openai-compatible",
            "base_url": "https://example.invalid/v1",
            "api_key_env": "OPENAI_API_KEY",
        },
    }
    data.update(sections)
    return RCConfig.from_dict(data, check_paths=False)


def _claim() -> dict:
    return {
        "claim_id": "c-11111111",
        "claim_class": "A",
        "claim_type": "exploratory",
        "statement": "Table 3 reports a 1.3% deviation from the baseline.",
        "formal_statement": "Theorem 1",
        "formality": {"status": "formal", "reason": None},
        "assumptions": [],
        "evidence": [
            {
                "evidence_id": "e-001",
                "source_layer": "T1",
                "tier": "E1",
                "kind": "pointer",
                "source_id": "arXiv:1706.03762",
                "locator": "Table 3",
                "quote": "deviation 1.3%",
                "digest": "sha256:" + "a" * 64,
                "independent": True,
                "replay_cmd": None,
            }
        ],
        "reasoning_chain": [],
        "stats_protocol": None,
        "falsifier": {"condition": "deviation > 2%", "test_ref": "e-001"},
        "verification_depth": "stage1",
        "status": "numerically_verified",
        "policy_version": 2,
    }


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _passing_gate(run_dir: Path) -> dict:
    _write(
        run_dir / "stage-09" / "claims.jsonl",
        json.dumps(_claim(), ensure_ascii=False) + "\n",
    )
    _write(
        run_dir / "annotations.json",
        json.dumps({"c-11111111": "n=5 seeds, 95% CI"}),
    )
    stage20 = run_dir / "stage-20"
    stage20.mkdir(parents=True, exist_ok=True)
    gate = run_stage20_gate(stage20, run_dir)
    assert gate["blocked"] is False
    return gate


def _write_claim_export(run_dir: Path) -> None:
    gate = json.loads(
        (run_dir / "stage-20" / "claim_gate.json").read_text(encoding="utf-8")
    )
    export = {
        claim_id: {
            "status": decision.get("status"),
            "citation_label": decision.get("status"),
            "paragraph_refs": [],
            "deliverable": True,
            "cap_reasons": list(decision.get("cap_reasons") or []),
        }
        for claim_id, decision in gate["decisions"].items()
    }
    _write(
        run_dir / "stage-22" / "claim_export.json",
        json.dumps(export),
    )


def _gate_report(stage_dir: Path) -> dict:
    return json.loads((stage_dir / "gate_report.json").read_text(encoding="utf-8"))


# ── D-278-1: claim stream ───────────────────────────────────────


def test_stage20_missing_claim_stream_blocks(tmp_path: Path) -> None:
    from researchclaw.pipeline.stage_impls._review_publish import (
        _execute_quality_gate,
    )

    run_dir = tmp_path / "run"
    stage20 = run_dir / "stage-20"
    stage20.mkdir(parents=True)
    result = _execute_quality_gate(
        stage20,
        run_dir,
        _config(tmp_path / "kb"),
        AdapterBundle(),
        llm=None,
    )
    assert result.status == StageStatus.FAILED
    assert "E20_CLAIM_STREAM_MISSING" in (result.error or "")
    report = _gate_report(stage20)
    assert report["exit_class"] == "fail_closed"
    assert report["anchor"] == "stage-20/claim_gate.json"


def test_stage20_optional_policy_records_skipped(tmp_path: Path) -> None:
    run_dir = tmp_path / "run"
    stage20 = run_dir / "stage-20"
    stage20.mkdir(parents=True)
    gate = run_stage20_gate(stage20, run_dir, policy="optional")
    assert gate["blocked"] is False
    assert gate["verdict"] == "skipped"
    assert gate["payload"]["claim_stream_missing"] is True
    assert gate["payload"]["skipped"] is True


def test_stage23_missing_claim_stream_blocks(tmp_path: Path) -> None:
    from researchclaw.pipeline.stage_impls._review_publish import (
        _execute_citation_verify,
    )

    run_dir = tmp_path / "run"
    stage23 = run_dir / "stage-23"
    stage23.mkdir(parents=True)
    result = _execute_citation_verify(
        stage23,
        run_dir,
        _config(tmp_path / "kb"),
        AdapterBundle(),
        llm=None,
    )
    assert result.status == StageStatus.FAILED
    assert "E23_CLAIM_STREAM_MISSING" in (result.error or "")
    assert _gate_report(stage23)["anchor"] == "stage-23/claim_consistency.json"


# ── D-278-2: hallucinated citations ────────────────────────────


def _citation_run(tmp_path: Path) -> Path:
    run_dir = tmp_path / "run"
    _passing_gate(run_dir)
    paper = "## Results\n\nPlain text.\n"
    _write(run_dir / "stage-22" / "paper_final.md", paper)
    _write_claim_export(run_dir)
    _write(
        run_dir / "stage-04" / "references.bib",
        "@article{smith2024,\n  title={Test Paper},\n  author={Smith, John},\n"
        "  year={2024}\n}\n",
    )
    return run_dir


def _patch_citations(monkeypatch, *, hallucinated: int, integrity: float) -> None:
    report = SimpleNamespace(
        total=1,
        verified=1 - hallucinated,
        suspicious=0,
        hallucinated=hallucinated,
        skipped=0,
        integrity_score=integrity,
        results=[],
        to_dict=lambda: {"summary": {"hallucinated": hallucinated}, "results": []},
    )
    monkeypatch.setattr(
        "researchclaw.literature.verify.verify_citations",
        lambda bib_text, s2_api_key="": report,
    )
    monkeypatch.setattr(
        "researchclaw.literature.verify.filter_verified_bibtex",
        lambda bib_text, report, include_suspicious=True: bib_text,
    )
    monkeypatch.setattr(
        "researchclaw.literature.verify.annotate_paper_hallucinations",
        lambda paper_text, report: paper_text,
    )


def test_stage23_hallucinated_citation_blocks(tmp_path: Path, monkeypatch) -> None:
    from researchclaw.pipeline.stage_impls._review_publish import (
        _execute_citation_verify,
    )

    run_dir = _citation_run(tmp_path)
    _patch_citations(monkeypatch, hallucinated=1, integrity=0.5)
    stage23 = run_dir / "stage-23"
    stage23.mkdir(parents=True)
    result = _execute_citation_verify(
        stage23,
        run_dir,
        _config(tmp_path / "kb"),
        AdapterBundle(),
        llm=None,
    )
    assert result.status == StageStatus.FAILED
    assert "E23_HALLUCINATED_CITATION" in (result.error or "")
    assert (stage23 / "references_verified.bib").is_file()
    assert (stage23 / "paper_final_verified.md").is_file()
    assert _gate_report(stage23)["exit_class"] == "fail_closed"


def test_stage23_hallucinated_citation_warn_allows(
    tmp_path: Path, monkeypatch
) -> None:
    from researchclaw.pipeline.stage_impls._review_publish import (
        _execute_citation_verify,
    )

    run_dir = _citation_run(tmp_path)
    _patch_citations(monkeypatch, hallucinated=1, integrity=0.5)
    stage23 = run_dir / "stage-23"
    stage23.mkdir(parents=True)
    result = _execute_citation_verify(
        stage23,
        run_dir,
        _config(tmp_path / "kb", citation_verify={"policy": "warn"}),
        AdapterBundle(),
        llm=None,
    )
    assert result.status == StageStatus.DONE
    assert "E23_HALLUCINATED_CITATION" not in (result.error or "")


# ── D-278-3: fabrication REJECT ────────────────────────────────


def _patch_verifier(monkeypatch) -> None:
    from researchclaw.pipeline.verified_registry import VerifiedRegistry

    rejected = SimpleNamespace(
        passed=False,
        severity="REJECT",
        total_numbers_checked=1,
        total_numbers_verified=0,
        strict_violations=1,
        lenient_violations=0,
        fabrication_rate=1.0,
        unverified_numbers=[],
        fabricated_conditions=[],
        config_warnings=[],
        summary="rejected",
    )
    monkeypatch.setattr(
        "researchclaw.pipeline.paper_verifier.verify_paper",
        lambda tex, registry: rejected,
    )
    monkeypatch.setattr(
        VerifiedRegistry,
        "from_run_dir",
        classmethod(lambda cls, run_dir, **kwargs: SimpleNamespace(values={1.0: "t"})),
    )


def test_stage22_fabrication_reject_blocks(tmp_path: Path, monkeypatch) -> None:
    from researchclaw.pipeline.stage_impls._review_publish import (
        _execute_export_publish,
    )

    run_dir = tmp_path / "run"
    _write(run_dir / "stage-19" / "paper_revised.md", "## Results\n\nPlain text.\n")
    _patch_verifier(monkeypatch)
    stage22 = run_dir / "stage-22"
    stage22.mkdir(parents=True)
    result = _execute_export_publish(
        stage22,
        run_dir,
        _config(tmp_path / "kb"),
        AdapterBundle(),
        llm=None,
    )
    assert result.status == StageStatus.FAILED
    assert "E22_FABRICATION_REJECT" in (result.error or "")
    assert (stage22 / "paper_verification.json").is_file()
    assert _gate_report(stage22)["anchor"] == "stage-22/paper_verification.json"


def test_stage22_fabrication_reject_sanitize_allows(
    tmp_path: Path, monkeypatch
) -> None:
    from researchclaw.pipeline.stage_impls._review_publish import (
        _execute_export_publish,
    )

    run_dir = tmp_path / "run"
    _write(run_dir / "stage-19" / "paper_revised.md", "## Results\n\nPlain text.\n")
    _patch_verifier(monkeypatch)
    stage22 = run_dir / "stage-22"
    stage22.mkdir(parents=True)
    result = _execute_export_publish(
        stage22,
        run_dir,
        _config(tmp_path / "kb", paper_verification={"policy": "sanitize"}),
        AdapterBundle(),
        llm=None,
    )
    assert result.status == StageStatus.DONE
    assert "E22_FABRICATION_REJECT" not in (result.error or "")


# ── D-278-4: statistical validity ──────────────────────────────


def test_stage14_strict_stats_blocks_without_seeds(tmp_path: Path) -> None:
    from researchclaw.pipeline.stage_impls._analysis import (
        _execute_result_analysis,
    )

    run_dir = tmp_path / "run"
    stage14 = run_dir / "stage-14"
    stage14.mkdir(parents=True)
    result = _execute_result_analysis(
        stage14,
        run_dir,
        _config(tmp_path / "kb", analysis={"strict_stats": True}),
        AdapterBundle(),
        llm=None,
    )
    assert result.status == StageStatus.FAILED
    assert "E14_STATISTICS_INVALID" in (result.error or "")
    summary = json.loads(
        (stage14 / "experiment_summary.json").read_text(encoding="utf-8")
    )
    assert summary["statistics_validity"]["degraded"] is True
    assert _gate_report(stage14)["exit_class"] == "fail_closed"


def test_stage14_default_records_degraded_without_blocking(tmp_path: Path) -> None:
    from researchclaw.pipeline.stage_impls._analysis import (
        _execute_result_analysis,
    )

    run_dir = tmp_path / "run"
    stage14 = run_dir / "stage-14"
    stage14.mkdir(parents=True)
    result = _execute_result_analysis(
        stage14,
        run_dir,
        _config(tmp_path / "kb"),
        AdapterBundle(),
        llm=None,
    )
    assert result.status == StageStatus.DONE
    summary = json.loads(
        (stage14 / "experiment_summary.json").read_text(encoding="utf-8")
    )
    assert summary["statistics_validity"]["degraded"] is True
    assert summary["statistics_validity"]["min_seeds"] == 0

"""P-312: research evidence contract validation."""

from __future__ import annotations

from types import SimpleNamespace

from researchclaw.pipeline.research_evidence import (
    evidence_from_code_search,
    load_evidence,
    validate_evidence,
    write_evidence,
)


def _source(ref: str = "https://example.org/a", layer: str = "T1", **kwargs) -> dict:
    return {
        "ref": ref,
        "layer": layer,
        "date": "2026-12-07",
        "version": "1.0",
        "verified": True,
        **kwargs,
    }


def _claim(sources: list[dict]) -> dict:
    return {"statement": "claim", "sources": sources}


def test_valid_evidence_is_accepted() -> None:
    payload = {
        "claims": [_claim([
            _source(),
            _source("https://example.org/b", layer="T2"),
        ])],
        "degradations": [],
    }
    assert validate_evidence(payload) == []


def test_claim_needs_two_independent_sources() -> None:
    issues = validate_evidence({"claims": [_claim([_source()])]})
    assert any(">=2 independent sources" in issue for issue in issues)


def test_claim_needs_a_t1_source() -> None:
    issues = validate_evidence({
        "claims": [_claim([
            _source("https://a", layer="T2"),
            _source("https://b", layer="T3"),
        ])],
    })
    assert any(">=1 T1 source" in issue for issue in issues)


def test_source_requires_date_and_verification() -> None:
    issues = validate_evidence({
        "claims": [_claim([
            _source(date="2026/12/07"),
            _source("https://b", verified=False),
        ])],
    })
    assert any("date must be YYYY-MM-DD" in issue for issue in issues)
    assert any("existence-verified" in issue for issue in issues)


def test_source_accepts_explicit_existence_flag() -> None:
    """Q-3′ S1: the explicit flag replaces the overloaded ``verified``."""
    source = _source()
    source.pop("verified")
    source["existence_verified"] = True
    payload = {"claims": [_claim([source, _source("https://b", layer="T2")])]}
    assert validate_evidence(payload) == []


def test_source_requires_existence_flag_when_alias_absent() -> None:
    source = _source()
    source.pop("verified")
    issues = validate_evidence({"claims": [_claim([source, _source("https://b")])]})
    assert any("existence-verified" in issue for issue in issues)


def test_content_verified_is_not_required_by_existence_check() -> None:
    """S1 only splits the fields; content support is not yet a gate."""
    source = _source()                       # legacy alias only, no content flag
    assert "content_verified" not in source
    payload = {"claims": [_claim([source, _source("https://b", layer="T2")])]}
    assert validate_evidence(payload) == []


def test_empty_evidence_fails_closed() -> None:
    issues = validate_evidence({"claims": [], "degradations": []})
    assert any("fails closed" in issue for issue in issues)


def test_degradation_requires_all_fields() -> None:
    issues = validate_evidence({
        "claims": [],
        "degradations": [{"tool": "code_search", "reason": "no token"}],
    })
    assert any("missing fallback" in issue for issue in issues)


def test_evidence_from_code_search_marks_repositories_as_t3() -> None:
    result = SimpleNamespace(
        repos_found=[
            SimpleNamespace(
                full_name="owner/repo",
                html_url="https://github.com/owner/repo",
                updated_at="2026-11-30",
            ),
        ],
        degradation=["code_search_skipped_no_token"],
    )
    payload = evidence_from_code_search(result, today="2026-12-07")
    issues = validate_evidence(payload)
    assert any(">=1 T1 source" in issue for issue in issues)
    assert payload["degradations"][0]["fallback"] == "dependency_evidence"


def test_write_and_load_roundtrip(tmp_path) -> None:
    path = tmp_path / "research_evidence.json"
    payload = {
        "claims": [_claim([
            _source(),
            _source("https://example.org/b", layer="T2"),
        ])],
        "degradations": [],
        "generated_at": "2026-12-07",
    }
    assert write_evidence(path, payload) == []
    assert load_evidence(path)["claims"][0]["statement"] == "claim"
    assert load_evidence(tmp_path / "missing.json") is None

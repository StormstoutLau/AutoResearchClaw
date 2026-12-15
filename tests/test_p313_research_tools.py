"""P-313: keyless research tools and evidence aggregation."""

from __future__ import annotations

import json

import pytest

from researchclaw.agents import research_tools as rt
from researchclaw.agents.tool_loop import ToolCallRecord, ToolLoopResult
from researchclaw.pipeline.research_evidence import validate_evidence

ATOM = b"""<?xml version="1.0"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <entry><id>http://arxiv.org/abs/2401.00001</id><title>A  paper</title>
    <published>2024-01-02T00:00:00Z</published></entry>
  <entry><id>http://arxiv.org/abs/2401.00002</id><title>B  paper</title>
    <published>2024-02-03T00:00:00Z</published></entry>
</feed>"""

OPENALEX = json.dumps({
    "results": [
        {"doi": "https://doi.org/10.1000/a", "title": "A", "publication_date": "2023-05-06"},
        {"doi": "https://doi.org/10.1000/b", "title": "B", "publication_date": "2023-07-08"},
    ],
}).encode()

CROSSREF = json.dumps({
    "message": {"DOI": "10.1000/a", "title": ["A"], "issued": {"date-parts": [[2023]]}},
}).encode()


@pytest.mark.parametrize("url", [
    "http://arxiv.org/abs/1",
    "https://localhost/x",
    "https://127.0.0.1/x",
    "https://10.0.0.5/x",  # private-config: allow
    "https://192.168.1.9/x",  # private-config: allow
])
def test_safe_url_rejects_unsafe_targets(url: str) -> None:
    with pytest.raises(rt.UnsafeUrlError):
        rt._safe_url(url)


def test_safe_url_accepts_public_https() -> None:
    assert rt._safe_url("https://arxiv.org/abs/2401.00001").startswith("https://")


def test_search_arxiv_parses_atom(monkeypatch) -> None:
    monkeypatch.setattr(rt, "_http_get", lambda url, accept="": ATOM)
    payload = rt.search_arxiv("kl divergence")
    assert payload["success"] is True
    assert len(payload["results"]) == 2
    assert payload["results"][0]["layer"] == "T1"
    assert payload["results"][0]["date"] == "2024-01-02"


def test_search_openalex_parses_works(monkeypatch) -> None:
    monkeypatch.setattr(rt, "_http_get", lambda url, accept="": OPENALEX)
    payload = rt.search_openalex("lnn")
    assert payload["success"] is True
    assert payload["results"][1]["ref"] == "https://doi.org/10.1000/b"


def test_lookup_crossref_requires_doi(monkeypatch) -> None:
    monkeypatch.setattr(rt, "_http_get", lambda url, accept="": CROSSREF)
    assert rt.lookup_crossref("")["success"] is False
    payload = rt.lookup_crossref("10.1000/a")
    assert payload["success"] is True
    assert payload["results"][0]["layer"] == "T2"


def test_fetch_url_strips_markup(monkeypatch) -> None:
    monkeypatch.setattr(
        rt, "_http_get",
        lambda url, accept="": b"<html><style>x{}</style><body><p>Hello</p></body></html>",
    )
    payload = rt.fetch_url("https://example.org/paper")
    assert payload["success"] is True
    assert "Hello" in payload["content"]


def test_execute_tool_unknown_name() -> None:
    assert rt.execute_tool("nope", {})["success"] is False


def _record(name: str, result: dict) -> ToolCallRecord:
    return ToolCallRecord(name=name, arguments={}, ok=True, result=result)


def test_claims_aggregate_two_sources_and_pass_validation() -> None:
    calls = [
        _record("search_arxiv", {"success": True, "results": [
            {"ref": "https://arxiv.org/abs/1", "date": "2024-01-02", "layer": "T1"},
            {"ref": "https://arxiv.org/abs/2", "date": "2024-02-03", "layer": "T1"},
        ]}),
    ]
    payload = rt.claims_from_tool_calls(calls, today="2026-12-07")
    assert len(payload["claims"]) == 1
    assert validate_evidence(payload) == []


def test_single_source_becomes_degradation_not_claim() -> None:
    calls = [
        _record("search_arxiv", {"success": True, "results": [
            {"ref": "https://arxiv.org/abs/1", "date": "2024-01-02", "layer": "T1"},
        ]}),
    ]
    payload = rt.claims_from_tool_calls(calls, today="2026-12-07")
    assert payload["claims"] == []
    assert payload["degradations"]


def test_collect_records_no_call_degradation(monkeypatch) -> None:
    monkeypatch.setattr(
        rt, "run_tool_loop",
        lambda *a, **k: ToolLoopResult(text="no tools", calls=[]),
    )
    payload = rt.collect_research_evidence(object(), system="s", topic="t")
    assert payload["claims"] == []
    assert payload["degradations"][0]["tool"] == "research_tools"


# ---------------------------------------------------------------- R-1 (B-42 §9.2)
# The evidence layer describes the indexed object, not the retrieval tool.


def _crossref_payload(object_type: str) -> bytes:
    message: dict = {
        "DOI": "10.1000/a", "title": ["A"], "issued": {"date-parts": [[2023]]},
    }
    if object_type:
        message["type"] = object_type
    return json.dumps({"message": message}).encode()


def _openalex_payload(object_type: str) -> bytes:
    work: dict = {
        "doi": "https://doi.org/10.1000/a", "title": "A",
        "publication_date": "2023-05-06",
    }
    if object_type:
        work["type"] = object_type
    return json.dumps({"results": [work]}).encode()


@pytest.mark.parametrize("object_type", [
    "journal-article", "proceedings-article", "book-chapter", "posted-content",
])
def test_crossref_primary_types_are_t1(monkeypatch, object_type: str) -> None:
    """R1-1: a primary publication reached through Crossref must stay T1."""
    monkeypatch.setattr(rt, "_http_get", lambda url, accept="": _crossref_payload(object_type))
    result = rt.lookup_crossref("10.1000/a")["results"][0]
    assert result["layer"] == "T1"
    assert result["type"] == object_type


@pytest.mark.parametrize("object_type", ["dataset", "peer-review", "reference-entry"])
def test_crossref_non_primary_types_are_t2(monkeypatch, object_type: str) -> None:
    """R1-1: everything else is T2 — never promoted to primary evidence."""
    monkeypatch.setattr(rt, "_http_get", lambda url, accept="": _crossref_payload(object_type))
    assert rt.lookup_crossref("10.1000/a")["results"][0]["layer"] == "T2"


def test_crossref_missing_type_keeps_legacy_t2(monkeypatch) -> None:
    """A metadata gap must not silently promote a source (zero regression)."""
    monkeypatch.setattr(rt, "_http_get", lambda url, accept="": _crossref_payload(""))
    result = rt.lookup_crossref("10.1000/a")["results"][0]
    assert result["layer"] == "T2"
    assert result["type"] == ""


@pytest.mark.parametrize("object_type", [
    "dataset", "peer-review", "supplementary-materials",
])
def test_openalex_non_primary_types_are_t2(monkeypatch, object_type: str) -> None:
    """R1-2: OpenAlex demotes only explicitly non-primary object types."""
    monkeypatch.setattr(rt, "_http_get", lambda url, accept="": _openalex_payload(object_type))
    assert rt.search_openalex("x")["results"][0]["layer"] == "T2"


@pytest.mark.parametrize("object_type", ["article", "preprint", ""])
def test_openalex_primary_and_missing_types_stay_t1(monkeypatch, object_type: str) -> None:
    """R1-2: primary objects and metadata gaps keep the historical T1 layer."""
    monkeypatch.setattr(rt, "_http_get", lambda url, accept="": _openalex_payload(object_type))
    assert rt.search_openalex("x")["results"][0]["layer"] == "T1"


def test_claims_carry_object_type() -> None:
    """The derived object type must survive aggregation for audit."""
    calls = [_record("lookup_crossref", {"success": True, "results": [
        {"ref": "https://doi.org/10.1000/a", "date": "2023-01-01",
         "layer": "T1", "type": "journal-article"},
        {"ref": "https://doi.org/10.1000/b", "date": "2023-01-01",
         "layer": "T1", "type": "journal-article"},
    ]})]
    payload = rt.claims_from_tool_calls(calls, today="2026-12-15")
    assert payload["claims"][0]["sources"][0]["type"] == "journal-article"
    assert validate_evidence(payload) == []


def test_claims_split_existence_and_content_flags() -> None:
    """Q-3′ S1: metadata search confirms existence, never content."""
    calls = [_record("search_arxiv", {"success": True, "results": [
        {"ref": "https://arxiv.org/abs/1", "date": "2024-01-02", "layer": "T1"},
        {"ref": "https://arxiv.org/abs/2", "date": "2024-02-03", "layer": "T1"},
    ]})]
    payload = rt.claims_from_tool_calls(calls, today="2026-12-15")
    source = payload["claims"][0]["sources"][0]
    assert source["existence_verified"] is True
    assert source["content_verified"] is False
    assert source["verified"] is True      # legacy alias kept for consumers
    assert validate_evidence(payload) == []

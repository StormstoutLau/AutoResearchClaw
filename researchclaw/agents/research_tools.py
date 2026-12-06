"""P-313: keyless research tools and T1 evidence production.

arXiv, OpenAlex and Crossref expose free REST APIs with stable identifiers, so
the stage can ground its claims in T1/T2 sources without any API key.  WebFetch
is deliberately restricted: https only, public hosts only, bounded body size.

Every tool returns a dict with ``success`` so a failure becomes an explicit
degradation instead of a silent gap.
"""

from __future__ import annotations

import ipaddress
import json
import logging
import re
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import date
from typing import Any, Callable

from researchclaw.agents.tool_loop import ToolSpec, run_tool_loop

logger = logging.getLogger(__name__)

HTTP_TIMEOUT = 8
MAX_BODY_BYTES = 2_000_000
MAX_FETCH_CHARS = 8000
_ATOM = "{http://www.w3.org/2005/Atom}"
_ALLOWED_SCHEMES = {"https"}
_BLOCKED_HOST_SUFFIXES = (".local", ".internal", ".localhost")
_BLOCKED_HOSTS = {"localhost", "metadata.google.internal"}


class UnsafeUrlError(ValueError):
    """The URL is not allowed to be fetched."""


def _safe_url(url: str) -> str:
    parsed = urllib.parse.urlparse(str(url or "").strip())
    if parsed.scheme not in _ALLOWED_SCHEMES:
        raise UnsafeUrlError("only https URLs are allowed")
    host = (parsed.hostname or "").lower()
    if not host or host in _BLOCKED_HOSTS or host.endswith(_BLOCKED_HOST_SUFFIXES):
        raise UnsafeUrlError("private or reserved host")
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        address = None
    if address is not None and (
        address.is_private or address.is_loopback or address.is_reserved
    ):
        raise UnsafeUrlError("private or reserved address")
    return parsed.geturl()


def _http_get(url: str, *, accept: str = "application/json") -> bytes:
    request = urllib.request.Request(
        _safe_url(url),
        headers={"User-Agent": "AutoResearchClaw/0.5 research-tools", "Accept": accept},
    )
    with urllib.request.urlopen(request, timeout=HTTP_TIMEOUT) as response:  # noqa: S310
        return response.read(MAX_BODY_BYTES)


def search_arxiv(query: str, *, limit: int = 5) -> dict[str, Any]:
    params = urllib.parse.urlencode({
        "search_query": f"all:{query}",
        "start": 0,
        "max_results": max(1, min(int(limit or 5), 10)),
    })
    try:
        body = _http_get(f"https://export.arxiv.org/api/query?{params}", accept="application/atom+xml")
        root = ET.fromstring(body)
    except Exception as exc:  # noqa: BLE001
        return {"success": False, "error": str(exc)}
    results = []
    for entry in root.findall(f"{_ATOM}entry"):
        published = (entry.findtext(f"{_ATOM}published") or "")[:10]
        results.append({
            "ref": entry.findtext(f"{_ATOM}id") or "",
            "title": " ".join((entry.findtext(f"{_ATOM}title") or "").split()),
            "date": published,
            "layer": "T1",
        })
    return {"success": True, "results": results}


def search_openalex(query: str, *, limit: int = 5) -> dict[str, Any]:
    params = urllib.parse.urlencode({
        "search": query,
        "per-page": max(1, min(int(limit or 5), 10)),
        "mailto": "researchclaw@example.org",
    })
    try:
        payload = json.loads(_http_get(f"https://api.openalex.org/works?{params}"))
    except Exception as exc:  # noqa: BLE001
        return {"success": False, "error": str(exc)}
    results = []
    for work in payload.get("results") or []:
        results.append({
            "ref": work.get("doi") or work.get("id") or "",
            "title": work.get("title") or "",
            "date": str(work.get("publication_date") or "")[:10],
            "layer": "T1",
        })
    return {"success": True, "results": results}


def lookup_crossref(doi: str) -> dict[str, Any]:
    doi = str(doi or "").strip().removeprefix("https://doi.org/")
    if not doi:
        return {"success": False, "error": "missing DOI"}
    try:
        payload = json.loads(
            _http_get("https://api.crossref.org/works/" + urllib.parse.quote(doi))
        )
    except Exception as exc:  # noqa: BLE001
        return {"success": False, "error": str(exc)}
    message = payload.get("message") or {}
    return {
        "success": True,
        "results": [{
            "ref": message.get("DOI") or doi,
            "title": " ".join((message.get("title") or [""])[0].split()),
            "date": str(
                (message.get("issued") or {}).get("date-parts", [[""]])[0][0] or ""
            ),
            "layer": "T2",
        }],
    }


def _html_to_text(raw: str) -> str:
    raw = re.sub(r"(?is)<(script|style|nav|footer|header)[^>]*>.*?</\1>", " ", raw)
    text = re.sub(r"(?s)<[^>]+>", " ", raw)
    return re.sub(r"\s+", " ", text).strip()


def fetch_url(url: str, *, max_chars: int = MAX_FETCH_CHARS) -> dict[str, Any]:
    try:
        body = _http_get(url, accept="text/html,text/plain")
    except Exception as exc:  # noqa: BLE001
        return {"success": False, "error": str(exc)}
    text = _html_to_text(body.decode("utf-8", errors="ignore"))
    return {
        "success": True,
        "url": url,
        "content": text[:max(1, max_chars)],
    }


def tool_specs() -> list[ToolSpec]:
    return [
        ToolSpec(
            "search_arxiv",
            "Search arXiv (T1 preprints). arguments: {query, limit}",
            {"query": "str", "limit": "int"},
        ),
        ToolSpec(
            "search_openalex",
            "Search OpenAlex (T1 journal/conference works). arguments: {query, limit}",
            {"query": "str", "limit": "int"},
        ),
        ToolSpec(
            "lookup_crossref",
            "Resolve a DOI to T2 metadata. arguments: {doi}",
            {"doi": "str"},
        ),
        ToolSpec(
            "fetch_url",
            "Fetch an https page as plain text. arguments: {url}",
            {"url": "str"},
        ),
    ]


def execute_tool(name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    handlers: dict[str, Callable[..., dict[str, Any]]] = {
        "search_arxiv": lambda **kw: search_arxiv(kw.get("query", ""), limit=kw.get("limit", 5)),
        "search_openalex": lambda **kw: search_openalex(kw.get("query", ""), limit=kw.get("limit", 5)),
        "lookup_crossref": lambda **kw: lookup_crossref(kw.get("doi", "")),
        "fetch_url": lambda **kw: fetch_url(kw.get("url", "")),
    }
    handler = handlers.get(name)
    if handler is None:
        return {"success": False, "error": f"unknown tool: {name}"}
    try:
        return handler(**(arguments or {}))
    except TypeError as exc:
        return {"success": False, "error": f"bad arguments: {exc}"}


def claims_from_tool_calls(calls: list[Any], *, today: str) -> dict[str, Any]:
    """Aggregate successful tool results into evidence-contract claims."""
    sources: list[dict[str, Any]] = []
    degradations: list[dict[str, Any]] = []
    for call in calls:
        payload = getattr(call, "result", {}) or {}
        name = getattr(call, "name", "tool")
        if not payload.get("success"):
            degradations.append({
                "tool": name,
                "reason": str(payload.get("error") or "tool failed"),
                "fallback": "code_search",
            })
            continue
        found = [
            {
                "ref": item.get("ref", ""),
                "layer": item.get("layer", "T3"),
                "date": item.get("date") or today,
                "version": item.get("date") or "unknown",
                "verified": bool(item.get("ref")),
            }
            for item in payload.get("results") or []
            if item.get("ref")
        ]
        if found:
            sources.extend(found)
        else:
            degradations.append({
                "tool": name,
                "reason": "no usable sources",
                "fallback": "code_search",
            })
    unique: dict[str, dict[str, Any]] = {}
    for source in sources:
        unique.setdefault(source["ref"], source)
    claims = [{
        "statement": "evidence gathered with research tools",
        "sources": list(unique.values()),
    }] if len(unique) >= 2 else []
    if sources and not claims:
        degradations.append({
            "tool": "research_tools",
            "reason": "fewer than two independent sources",
            "fallback": "code_search",
        })
    return {"claims": claims, "degradations": degradations, "generated_at": today}


def collect_research_evidence(
    llm: Any,
    *,
    system: str,
    topic: str,
    today: str | None = None,
) -> dict[str, Any]:
    """Run one bounded research loop and return an evidence payload."""
    day = today or date.today().isoformat()
    result = run_tool_loop(
        llm,
        system=system,
        user=(
            f"Research topic: {topic}\n"
            "Collect at least two independent sources for the key claims. "
            "Prefer search_arxiv and search_openalex; use lookup_crossref to "
            "resolve DOIs, fetch_url only for a specific page you must read."
        ),
        tools=tool_specs(),
        executor=execute_tool,
        max_rounds=2,
        max_calls=4,
        max_tokens=2048,
    )
    payload = claims_from_tool_calls(result.calls, today=day)
    if not result.calls:
        payload["degradations"].append({
            "tool": "research_tools",
            "reason": "model made no tool call",
            "fallback": "code_search",
        })
    return payload

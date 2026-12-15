"""P-312: research evidence contract and mechanical validation.

Spec-workflow rule: evidence must be checkable by code, never by the model
that produced it.  A claim is only accepted when it carries at least two
independent sources, at least one of them T1, each source dated and marked
verified.  When a retrieval tool fails, the failure must be recorded with its
fallback; an empty result with no recorded degradation fails closed.

Q-3′ S1 (B-42 §9.2): ``verified`` was a single flag meaning "the tool returned
this ref", yet it was read as "the claim is supported by this source".  Sources
now carry two explicit flags — ``existence_verified`` (identifier came back
from a tool) and ``content_verified`` (the source body was read and actually
supports the statement).  ``verified`` stays accepted as a legacy alias of the
former so stored payloads keep validating; nothing in this module sets
``content_verified`` — only a read-back of the source body may do that.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

SOURCE_LAYERS = {"T1", "T2", "T3"}
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
MAX_ISSUES = 40


def _source_flag(source: dict, *keys: str) -> bool:
    """True when any of ``keys`` is truthy.

    Used for the existence check so both the explicit ``existence_verified``
    and the legacy ``verified`` alias are accepted (Q-3′ S1).
    """
    return any(bool(source.get(key)) for key in keys)


def _validate_source(index: int, source: Any) -> list[str]:
    label = f"claim sources[{index}]"
    if not isinstance(source, dict):
        return [f"{label}: must be an object"]
    issues: list[str] = []
    if not str(source.get("ref") or "").strip():
        issues.append(f"{label}: missing ref")
    if source.get("layer") not in SOURCE_LAYERS:
        issues.append(f"{label}: layer must be one of {sorted(SOURCE_LAYERS)}")
    if not _DATE_RE.match(str(source.get("date") or "")):
        issues.append(f"{label}: date must be YYYY-MM-DD")
    if not _source_flag(source, "existence_verified", "verified"):
        issues.append(
            f"{label}: source not existence-verified "
            "(set existence_verified, or the legacy alias verified)"
        )
    return issues


def validate_evidence(payload: Any) -> list[str]:
    """Return every contract violation; empty list means accepted."""
    if not isinstance(payload, dict):
        return ["evidence payload must be an object"]
    claims = payload.get("claims")
    degradations = payload.get("degradations") or []
    if not isinstance(claims, list):
        return ["claims must be a list"]
    if not isinstance(degradations, list):
        return ["degradations must be a list"]

    issues: list[str] = []
    if not claims and not degradations:
        issues.append(
            "no claims and no recorded degradation — evidence fails closed"
        )
    for claim_index, claim in enumerate(claims):
        label = f"claims[{claim_index}]"
        if not isinstance(claim, dict):
            issues.append(f"{label}: must be an object")
            continue
        if not str(claim.get("statement") or "").strip():
            issues.append(f"{label}: missing statement")
        sources = claim.get("sources") or []
        if not isinstance(sources, list):
            issues.append(f"{label}: sources must be a list")
            continue
        refs = {
            str(source.get("ref")).strip()
            for source in sources
            if isinstance(source, dict) and str(source.get("ref") or "").strip()
        }
        if len(refs) < 2:
            issues.append(
                f"{label}: needs >=2 independent sources, got {len(refs)}"
            )
        if not any(
            isinstance(source, dict) and source.get("layer") == "T1"
            for source in sources
        ):
            issues.append(f"{label}: needs >=1 T1 source")
        for source_index, source in enumerate(sources):
            issues.extend(_validate_source(source_index, source))
    for degradation_index, entry in enumerate(degradations):
        label = f"degradations[{degradation_index}]"
        if not isinstance(entry, dict):
            issues.append(f"{label}: must be an object")
            continue
        for key in ("tool", "reason", "fallback"):
            if not str(entry.get(key) or "").strip():
                issues.append(f"{label}: missing {key}")
    return issues[:MAX_ISSUES]


def build_evidence(payload: dict[str, Any]) -> dict[str, Any]:
    """Normalize a payload into the evidence contract shape."""
    return {
        "claims": list(payload.get("claims") or []),
        "degradations": list(payload.get("degradations") or []),
        "generated_at": str(payload.get("generated_at") or ""),
    }


def evidence_from_code_search(result: Any, *, today: str) -> dict[str, Any]:
    """Best-effort T3 evidence from repository search results."""
    repos = list(getattr(result, "repos_found", None) or [])
    sources = [
        {
            "ref": getattr(repo, "html_url", "")
            or getattr(repo, "full_name", ""),
            "layer": "T3",
            "date": today,
            "version": getattr(repo, "updated_at", "") or "unknown",
            # Q-3′ S1: repo search returns an identifier, not the repo body, so
            # existence is confirmed while content support is not.
            "existence_verified": bool(
                getattr(repo, "html_url", "") or getattr(repo, "full_name", "")
            ),
            "content_verified": False,
            "verified": bool(
                getattr(repo, "html_url", "") or getattr(repo, "full_name", "")
            ),
        }
        for repo in repos
    ]
    sources = [source for source in sources if source["ref"]]
    claims: list[dict[str, Any]] = []
    if sources:
        claims.append({
            "statement": "open-source implementations relevant to the task",
            "sources": sources,
        })
    degradations = [
        {
            "tool": "code_search",
            "reason": str(reason),
            "fallback": "dependency_evidence",
        }
        for reason in (getattr(result, "degradation", None) or [])
    ]
    return build_evidence({
        "claims": claims,
        "degradations": degradations,
        "generated_at": today,
    })


def write_evidence(path: Path, payload: dict[str, Any]) -> list[str]:
    """Validate and write; the returned issues are advisory for the caller."""
    issues = validate_evidence(payload)
    try:
        Path(path).write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    except OSError:
        return issues + ["could not write evidence file"]
    return issues


def load_evidence(path: Path) -> dict[str, Any] | None:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None

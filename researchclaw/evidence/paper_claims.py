"""Body-level claim extraction and reasoning-constraint checks (P-275).

Stage 17 writes three advisory artifacts:

* ``paper_claims.jsonl`` — claims recovered from the claim-evidence table and
  ``[c-xxxxxxxx]`` markers in the draft;
* ``reasoning_constraints_report.json`` — missing table / labels / falsifier /
  statistics-block warnings (D-275-1..4);
* ``paper_claim_report.json`` — marker-to-ClaimRecord resolution and AR-01..08
  findings over body-level claims (D-275-6..8).

Everything here is warning-only: nothing blocks Stage 17 or later stages.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Iterable, Mapping

from researchclaw.evidence.ar_checks import check_claim

CLAIM_MARKER_RE = re.compile(r"\[(c-[0-9a-f]{8})\]", re.IGNORECASE)
_HEADING_RE = re.compile(r"^(#{1,3})\s+(.+?)\s*$", re.MULTILINE)
_CONFIRMATORY_RE = re.compile(r"confirmatory|确证", re.IGNORECASE)
_EXPLORATORY_RE = re.compile(r"exploratory|探索", re.IGNORECASE)
_FALSIFIER_RE = re.compile(
    r"falsif|counter[- ]?example|refut|失效条件|反例|可证伪", re.IGNORECASE
)
_STATS_RE = re.compile(
    r"sample size|sample_size|n\s*=\s*\d|estimator|估计量|样本量|统计口径"
    r"|missing[- ]data|缺失处理|significance|显著性",
    re.IGNORECASE,
)
_RESULTS_HEADING_RE = re.compile(r"results|结果", re.IGNORECASE)
_STATS_HEADING_RE = re.compile(
    r"statistic|statistical|analysis plan|统计", re.IGNORECASE
)

UNDELIVERABLE_STATUSES = frozenset(
    {"rejected", "retracted", "unsupported", "invalid", "withdrawn"}
)

_CLAIM_TABLE_HEADER_HINTS = ("claim", "主张", "声明")
_SOURCE_HEADER_HINTS = ("source", "来源", "evidence", "证据")


def _strip_cell(cell: str) -> str:
    return cell.strip().strip("`").strip()


def _iter_blocks(text: str) -> list[tuple[str, str]]:
    """Split Markdown into ``(heading, body)`` blocks; preamble uses ''."""
    matches = list(_HEADING_RE.finditer(text))
    blocks: list[tuple[str, str]] = []
    if not matches:
        return [("", text)]
    if matches[0].start() > 0:
        preamble = text[: matches[0].start()].strip()
        if preamble:
            blocks.append(("", preamble))
    for index, match in enumerate(matches):
        start = match.end()
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        blocks.append((match.group(2).strip(), text[start:end].strip()))
    return blocks


def _locator_for(text: str, position: int) -> str:
    heading = ""
    for match in _HEADING_RE.finditer(text):
        if match.start() > position:
            break
        heading = match.group(2).strip()
    return heading


def _split_row(line: str) -> list[str]:
    return [_strip_cell(cell) for cell in line.strip().strip("|").split("|")]


def _is_separator(cells: Iterable[str]) -> bool:
    return all(re.fullmatch(r":?-{2,}:?", cell.strip()) for cell in cells if cell)


def extract_claim_evidence_table(text: str) -> list[dict[str, Any]]:
    """D-275-1: parse Markdown claim-evidence tables."""
    rows: list[dict[str, Any]] = []
    lines = text.splitlines()
    index = 0
    while index < len(lines):
        line = lines[index].strip()
        if not line.startswith("|") or index + 1 >= len(lines):
            index += 1
            continue
        header = [cell.lower() for cell in _split_row(line)]
        has_claim = any(
            hint in cell for cell in header for hint in _CLAIM_TABLE_HEADER_HINTS
        )
        has_source = any(
            hint in cell for cell in header for hint in _SOURCE_HEADER_HINTS
        )
        if not (has_claim and has_source):
            index += 1
            continue
        index += 1
        if index < len(lines) and _is_separator(_split_row(lines[index])):
            index += 1
        while index < len(lines) and lines[index].strip().startswith("|"):
            cells = _split_row(lines[index])
            if cells and not _is_separator(cells):
                record: dict[str, Any] = {}
                for column, cell in zip(header, cells):
                    for hint in _CLAIM_TABLE_HEADER_HINTS:
                        if hint in column:
                            record["claim"] = cell
                            break
                    for hint in _SOURCE_HEADER_HINTS:
                        if hint in column:
                            record.setdefault("source_id", cell)
                            break
                    if "locat" in column or "定位" in column:
                        record["locator"] = cell
                    if "evidence type" in column or "证据类型" in column:
                        record["evidence_type"] = cell
                if record.get("claim"):
                    record.setdefault("locator", _locator_for(text, 0))
                    record.setdefault("source_id", "")
                    record.setdefault("evidence_type", "")
                    rows.append(record)
            index += 1
    return rows


def _marker_entries(text: str) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    seen: set[tuple[str, int]] = set()
    for match in CLAIM_MARKER_RE.finditer(text):
        claim_id = match.group(1).lower()
        if (claim_id, match.start()) in seen:
            continue
        seen.add((claim_id, match.start()))
        start = text.rfind("\n", 0, match.start())
        end = text.find("\n", match.end())
        sentence = text[start + 1 : end if end != -1 else len(text)].strip()
        entries.append(
            {
                "claim_id": claim_id,
                "statement": sentence,
                "locator": _locator_for(text, match.start()),
                "source_id": claim_id,
                "evidence_type": "in_text_marker",
                "origin": "marker",
            }
        )
    return entries


def _claim_id_from_source(source_id: str) -> str:
    match = CLAIM_MARKER_RE.search(source_id or "")
    if match:
        return match.group(1).lower()
    value = (source_id or "").strip().strip("[]")
    return value.lower() if value.startswith("c-") else ""


def extract_paper_claims(text: str) -> list[dict[str, Any]]:
    """Recover body claims from the table plus every in-text marker."""
    claims: list[dict[str, Any]] = []
    covered: set[str] = set()
    for row in extract_claim_evidence_table(text):
        claim_id = _claim_id_from_source(row.get("source_id", ""))
        entry = {
            "claim_id": claim_id,
            "statement": row.get("claim", ""),
            "locator": row.get("locator", ""),
            "source_id": row.get("source_id", ""),
            "evidence_type": row.get("evidence_type", ""),
            "origin": "table",
        }
        claims.append(entry)
        if claim_id:
            covered.add(claim_id)
    for entry in _marker_entries(text):
        claims.append(entry)
    return claims


# ---------------------------------------------------------------------------
# Reasoning constraints (D-275-1..4)
# ---------------------------------------------------------------------------

def _warn(code: str, message: str, locator: str = "") -> dict[str, str]:
    return {"code": code, "message": message, "locator": locator}


def _stats_block_before_results(text: str) -> bool:
    results_pos = None
    for match in _HEADING_RE.finditer(text):
        if _RESULTS_HEADING_RE.search(match.group(2)):
            results_pos = match.start()
            break
    if results_pos is None:
        return False
    for match in _HEADING_RE.finditer(text):
        if match.start() >= results_pos:
            break
        if _STATS_HEADING_RE.search(match.group(2)):
            return True
    return bool(_STATS_RE.search(text[:results_pos]))


def build_reasoning_constraints_report(text: str) -> dict[str, Any]:
    """Warn (never fail) on missing claim table, labels, falsifier or stats block."""
    warnings: list[dict[str, str]] = []
    blocks = _iter_blocks(text)
    table = extract_claim_evidence_table(text)
    markers = _marker_entries(text)

    if not table:
        warnings.append(
            _warn(
                "RC-01",
                "缺少 claim-evidence 表（claim / 来源 ID / 定位 / 证据类型）",
            )
        )

    stats_before_results = _stats_block_before_results(text)
    if not stats_before_results:
        warnings.append(
            _warn(
                "RC-02",
                "统计口径块缺失或未放在 Results 之前（估计量/样本/缺失处理/阈值）",
            )
        )

    for heading, body in blocks:
        if not body:
            continue
        has_marker = bool(CLAIM_MARKER_RE.search(body))
        confirmatory = bool(_CONFIRMATORY_RE.search(body))
        exploratory = bool(_EXPLORATORY_RE.search(body))
        if (confirmatory or has_marker) and not (confirmatory or exploratory):
            warnings.append(
                _warn(
                    "RC-05",
                    "断言未标注 exploratory / confirmatory",
                    heading,
                )
            )
        if confirmatory:
            if not _STATS_RE.search(body):
                warnings.append(
                    _warn(
                        "RC-03",
                        "确证性断言缺少样本量/统计口径/判定阈值",
                        heading,
                    )
                )
            if not _FALSIFIER_RE.search(body):
                warnings.append(
                    _warn(
                        "RC-04",
                        "确证性断言缺少失效条件（反例义务）",
                        heading,
                    )
                )

    return {
        "schema_version": 1,
        "checks": {
            "claim_evidence_table": bool(table),
            "stats_block_before_results": stats_before_results,
            "claim_count": len(table) + len(markers),
        },
        "warnings": warnings,
    }


# ---------------------------------------------------------------------------
# Marker resolution + AR checks (D-275-6..8)
# ---------------------------------------------------------------------------

def _as_record(
    entry: Mapping[str, Any],
    base: Mapping[str, Any] | None,
    block_text: str = "",
) -> dict[str, Any]:
    record = dict(base) if isinstance(base, Mapping) else {}
    record.setdefault("claim_class", "C")
    record.setdefault("claim_type", "exploratory")
    blob = " ".join(
        str(part or "") for part in (entry.get("statement"), entry.get("evidence_type"), block_text)
    )
    if _CONFIRMATORY_RE.search(blob):
        record["claim_type"] = "confirmatory"
    elif _EXPLORATORY_RE.search(blob):
        record["claim_type"] = "exploratory"
    record.setdefault("formal_statement", None)
    record.setdefault("formality", {"status": "formal", "reason": None})
    record.setdefault("assumptions", [])
    record.setdefault("reasoning_chain", [])
    record.setdefault("stats_protocol", None)
    record.setdefault("falsifier", {"condition": "", "test_ref": ""})
    record.setdefault("verification_depth", "stage1")
    record.setdefault("status", "speculation")
    record["statement"] = str(entry.get("statement") or record.get("statement") or "")
    if entry.get("claim_id"):
        record["claim_id"] = entry["claim_id"]
    evidence = list(record.get("evidence") or [])
    source_id = str(entry.get("source_id") or "")
    locator = str(entry.get("locator") or "")
    if source_id or locator:
        evidence.append(
            {
                "source_id": source_id,
                "locator": locator,
                "evidence_type": str(entry.get("evidence_type") or ""),
            }
        )
    record["evidence"] = evidence
    return record


def build_paper_claim_report(
    text: str,
    stage9_claims: Iterable[Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    """Resolve body markers against Stage 9 ClaimRecords and run AR-01..08."""
    known = {
        str(claim.get("claim_id")).lower(): claim
        for claim in (stage9_claims or [])
        if claim.get("claim_id")
    }
    paper_claims = extract_paper_claims(text)

    markers = sorted(
        {
            match.group(1).lower()
            for match in CLAIM_MARKER_RE.finditer(text)
        }
    )
    unknown_markers = [marker for marker in markers if marker not in known]
    undelivered_markers = [
        marker
        for marker in markers
        if marker in known
        and str(known[marker].get("status", "")).lower()
        in UNDELIVERABLE_STATUSES
    ]

    ar_findings: list[dict[str, str]] = []
    blocks = {heading: body for heading, body in _iter_blocks(text)}
    for entry in paper_claims:
        claim_id = str(entry.get("claim_id") or "")
        record = _as_record(
            entry,
            known.get(claim_id.lower()),
            blocks.get(str(entry.get("locator") or ""), ""),
        )
        for finding in check_claim(record):
            ar_findings.append(
                {
                    "claim_id": claim_id,
                    "code": finding.code,
                    "severity": finding.severity,
                    "message": finding.message,
                    "field": finding.field,
                }
            )

    warnings: list[dict[str, str]] = []
    for marker in unknown_markers:
        warnings.append(
            _warn(
                "PC-01",
                f"未知 claim 标记 {marker}（不在 Stage 9 ClaimRecord 中）",
            )
        )
    for marker in undelivered_markers:
        warnings.append(
            _warn(
                "PC-02",
                f"未交付 claim 标记 {marker}（状态不可交付）",
            )
        )
    for finding in ar_findings:
        warnings.append(
            _warn(
                f"AR-{finding['code'].split('-')[-1]}" if finding["code"] else "AR",
                f"{finding['claim_id'] or '<body>'}: {finding['message']}",
            )
        )

    return {
        "schema_version": 1,
        "claim_count": len(paper_claims),
        "marker_count": len(markers),
        "unknown_markers": unknown_markers,
        "undelivered_markers": undelivered_markers,
        "ar_findings": ar_findings,
        "warnings": warnings,
    }


# ---------------------------------------------------------------------------
# Persistence
# ---------------------------------------------------------------------------

def write_stage17_reports(
    stage_dir: Path,
    draft_text: str,
    stage9_claims: Iterable[Mapping[str, Any]] | None = None,
    *,
    prompt_version: str = "",
) -> tuple[str, ...]:
    """Write the three P-275 artifacts; return their artifact names."""
    stage_dir = Path(stage_dir)
    claims = extract_paper_claims(draft_text)
    reasoning = build_reasoning_constraints_report(draft_text)
    claim_report = build_paper_claim_report(draft_text, stage9_claims)
    if prompt_version:
        claim_report["prompt_version"] = prompt_version

    (stage_dir / "paper_claims.jsonl").write_text(
        "".join(json.dumps(claim, ensure_ascii=False) + "\n" for claim in claims),
        encoding="utf-8",
    )
    (stage_dir / "reasoning_constraints_report.json").write_text(
        json.dumps(reasoning, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (stage_dir / "paper_claim_report.json").write_text(
        json.dumps(claim_report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return (
        "paper_claims.jsonl",
        "reasoning_constraints_report.json",
        "paper_claim_report.json",
    )

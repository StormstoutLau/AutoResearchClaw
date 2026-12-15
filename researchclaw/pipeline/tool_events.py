"""工具事件账本（B-42 Q-4 / P-361）。

Q-4 裁决：工具调用审计要**独立**于 `steps.jsonl`（后者是阶段步骤账本，
B-33 已裁决只在 Stage 10 试点、不推广），因为审计跨 Stage 02–15，且语义是
「谁调了什么工具、结果如何」而不是「阶段进度走到哪」。

与 `step_journal` 共享三条纪律（不同源）：
  I-1 append-only；``seq`` 严格单调
  I-2 payload 只带 **digest**，不写 prompt、不写工具返回正文
  I-3 单行写盘在排他锁内完成并 fsync，崩溃后尾部残行按「丢弃」处理

字段（Q-4 规定）：``seq / tool / query / status / hits / elapsed_ms /
result_digest / ts``。

门禁若要复核某次调用，应比对 ``result_digest`` 而不是相信任何自述文本。
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping

from researchclaw.runtime.filelock import exclusive_lock
from researchclaw.utils.paths import safe_join

logger = logging.getLogger(__name__)

TOOL_EVENTS_NAME = "tool_events.jsonl"
TOOL_EVENTS_LOCK = ".tool_events.lock"
_QUERY_MAX_CHARS = 200


def _utcnow_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _digest(payload: Any) -> str:
    """Stable digest of a tool result; the body itself is never persisted."""
    try:
        text = json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str)
    except (TypeError, ValueError):
        text = repr(payload)
    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


def _query_of(arguments: Mapping[str, Any] | None) -> str:
    """Pick the human-meaningful query from tool arguments, else a short dump."""
    if not isinstance(arguments, Mapping):
        return ""
    for key in ("query", "q", "doi", "url", "topic"):
        value = arguments.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()[:_QUERY_MAX_CHARS]
    try:
        text = json.dumps(dict(arguments), ensure_ascii=False, sort_keys=True)
    except (TypeError, ValueError):
        text = repr(arguments)
    return text[:_QUERY_MAX_CHARS]


def _hits_of(result: Any) -> int:
    """Number of returned items, if the tool reports a list."""
    if not isinstance(result, Mapping):
        return 0
    for key in ("results", "papers", "entries", "works", "items", "data"):
        value = result.get(key)
        if isinstance(value, list):
            return len(value)
    return 0


def load_events(run_dir: str | Path) -> list[dict[str, Any]]:
    """Read the ledger; a torn tail (crash mid-write) is dropped, not raised."""
    path = safe_join(Path(run_dir), TOOL_EVENTS_NAME)
    if not path.is_file():
        return []
    rows: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            logger.debug("tool_events: dropped torn tail")
            break
        if isinstance(row, dict):
            rows.append(row)
    return rows


def append_event(
    run_dir: str | Path,
    *,
    tool: str,
    query: str = "",
    status: str = "ok",
    hits: int = 0,
    elapsed_ms: float = 0.0,
    result: Any = None,
    result_digest: str = "",
    ts: str | None = None,
) -> dict[str, Any]:
    """Append one tool event under an advisory lock; returns the record."""
    run_dir = Path(run_dir)
    run_dir.mkdir(parents=True, exist_ok=True)
    payload = {
        "ts": ts or _utcnow_iso(),
        "tool": str(tool or "unknown"),
        "query": str(query or "")[:_QUERY_MAX_CHARS],
        "status": str(status or "ok"),
        "hits": int(hits or 0),
        "elapsed_ms": round(float(elapsed_ms or 0.0), 3),
        "result_digest": result_digest or _digest(result),
    }
    with exclusive_lock(run_dir / TOOL_EVENTS_LOCK):
        existing = load_events(run_dir)
        payload["seq"] = (int(existing[-1].get("seq") or 0) + 1) if existing else 1
        with safe_join(run_dir, TOOL_EVENTS_NAME).open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(payload, ensure_ascii=False) + "\n")
            fh.flush()
            os.fsync(fh.fileno())
    return payload


def append_tool_calls(
    run_dir: str | Path, calls: Iterable[Any], *, ts: str | None = None,
) -> list[dict[str, Any]]:
    """Record every ``ToolCallRecord``-like object; failures never propagate.

    The loop already degrades with a recorded reason, so an unwritable ledger
    must not turn an advisory audit trail into a pipeline failure.
    """
    written: list[dict[str, Any]] = []
    for call in calls or []:
        try:
            written.append(append_event(
                run_dir,
                tool=str(getattr(call, "name", "") or "unknown"),
                query=_query_of(getattr(call, "arguments", None)),
                status="ok" if getattr(call, "ok", False) else "failed",
                hits=_hits_of(getattr(call, "result", None)),
                elapsed_ms=float(getattr(call, "elapsed_ms", 0.0) or 0.0),
                result=getattr(call, "result", None),
                ts=ts,
            ))
        except Exception:  # noqa: BLE001 - audit trail is advisory
            logger.debug("tool_events: append failed", exc_info=True)
    return written

"""Digest-only LLM call trace used by the stage lineage ledger (P-277 D-277-2).

The pipeline never stores raw prompts or responses here: each line keeps the
model id, the SHA256 of the canonical prompt payload and the SHA256 of the
response content.  Trace failures are swallowed so observability can never
change a stage's success semantics.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

TRACE_NAME = "llm_calls.jsonl"


def _sha256_text(text: str) -> str:
    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def prompt_digest(messages: Any, system: str | None = None) -> str:
    return _sha256_text(_canonical({"messages": messages, "system": system or ""}))


def response_digest(content: str | None) -> str:
    return _sha256_text(content or "")


def record_llm_call(stage_dir: Path, row: dict) -> None:
    path = Path(stage_dir) / TRACE_NAME
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(_canonical(row) + "\n")


class TracingLLM:
    """Transparent proxy that records prompt/response digests per call."""

    def __init__(self, inner: Any, stage_dir: Path) -> None:
        self._inner = inner
        self._stage_dir = Path(stage_dir)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._inner, name)

    def chat(self, messages: Any, **kwargs: Any) -> Any:
        digest = prompt_digest(messages, kwargs.get("system"))
        response = self._inner.chat(messages, **kwargs)
        try:
            row: dict[str, Any] = {
                "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "model": getattr(response, "model", ""),
                "prompt_sha256": digest,
                "response_sha256": response_digest(
                    getattr(response, "content", "")
                ),
                "status": "ok",
            }
            # P-319: ACP has no token usage; record characters and latency so
            # budget/audit checks have a measurable quantity.
            for key in ("prompt_chars", "response_chars", "elapsed_sec"):
                value = getattr(response, key, 0)
                if value:
                    row[key] = value
            record_llm_call(self._stage_dir, row)
        except Exception:  # noqa: BLE001 - trace is advisory only
            pass
        return response

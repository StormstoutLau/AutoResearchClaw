"""P-310: bounded research tool loop over a text protocol.

The configured local model endpoint does not guarantee OpenAI-style
``tool_calls`` support, so the loop uses a text protocol: the model emits one
fenced JSON object, the harness validates and executes it, then feeds the
result back.  This mirrors ``patch_edit``'s ``@@EDIT`` protocol, which already
proved workable on the same endpoint.

Bounds are structural (rounds and calls), not model self-reported.
"""

from __future__ import annotations

import json
import logging
import re
import time
from dataclasses import dataclass, field
from typing import Any, Callable

logger = logging.getLogger(__name__)

TOOL_PROTOCOL = (
    "## Tool protocol\n"
    "You may call at most one tool per reply. To call a tool, output ONLY a "
    "fenced ```json block shaped like:\n"
    '{"tool": "<tool name>", "arguments": {<arguments>}}\n'
    "When you have enough information, answer in plain prose with NO tool block.\n"
    "Do not invent tool names or arguments; use only the catalog above."
)

_FENCED_JSON_RE = re.compile(r"```(?:json)?[ \t]*\n(.*?)```", re.DOTALL)


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str = ""
    input_schema: dict[str, Any] = field(default_factory=dict)


@dataclass
class ToolCallRecord:
    name: str
    arguments: dict[str, Any]
    ok: bool
    result: dict[str, Any]
    # P-361 (B-42 Q-4): wall time per tool call, recorded in tool_events.jsonl.
    elapsed_ms: float = 0.0


@dataclass
class ToolLoopResult:
    text: str
    calls: list[ToolCallRecord] = field(default_factory=list)
    exhausted: bool = False

    @property
    def tool_trace(self) -> list[dict[str, Any]]:
        return [
            {"name": call.name, "arguments": call.arguments, "ok": call.ok}
            for call in self.calls
        ]


def _parse_candidate(payload: Any) -> tuple[str, dict[str, Any]] | None:
    if not isinstance(payload, dict):
        return None
    name = payload.get("tool") or payload.get("name")
    if not isinstance(name, str) or not name.strip():
        return None
    arguments = payload.get("arguments", payload.get("args", {}))
    if not isinstance(arguments, dict):
        arguments = {}
    return name.strip(), arguments


def parse_tool_request(text: str) -> tuple[str, dict[str, Any]] | None:
    """Extract ``(tool, arguments)`` from a reply, or ``None`` for prose."""
    raw = str(text or "")
    for block in _FENCED_JSON_RE.findall(raw):
        try:
            parsed = json.loads(block)
        except json.JSONDecodeError:
            continue
        candidate = _parse_candidate(parsed)
        if candidate:
            return candidate
    stripped = raw.strip()
    if stripped.startswith("{"):
        try:
            candidate = _parse_candidate(json.loads(stripped))
        except json.JSONDecodeError:
            candidate = None
        if candidate:
            return candidate
    return None


def _catalog(tools: list[ToolSpec]) -> str:
    lines = ["## Available tools"]
    for tool in tools:
        lines.append(f"- {tool.name}: {tool.description}".rstrip())
        if tool.input_schema:
            lines.append(f"  arguments: {json.dumps(tool.input_schema, ensure_ascii=False)}")
    return "\n".join(lines)


def run_tool_loop(
    llm: Any,
    *,
    system: str,
    user: str,
    tools: list[ToolSpec],
    executor: Callable[[str, dict[str, Any]], dict[str, Any]],
    max_rounds: int = 3,
    max_calls: int = 5,
    max_tokens: int = 4096,
) -> ToolLoopResult:
    """Run a bounded tool loop and return the final prose answer."""
    messages: list[dict[str, str]] = [{
        "role": "user",
        "content": f"{user}\n\n{_catalog(tools)}\n\n{TOOL_PROTOCOL}",
    }]
    calls: list[ToolCallRecord] = []
    last_text = ""
    for _round in range(max(1, max_rounds)):
        try:
            response = llm.chat(
                messages, system=system, max_tokens=max_tokens,
                strip_thinking=True,
            )
        except Exception as exc:  # noqa: BLE001 - loop must end cleanly
            logger.warning("tool loop request failed: %s", exc)
            return ToolLoopResult(text=last_text, calls=calls, exhausted=True)
        last_text = str(getattr(response, "content", "") or "")
        request = parse_tool_request(last_text)
        if request is None:
            return ToolLoopResult(text=last_text, calls=calls)
        if len(calls) >= max_calls:
            logger.warning("tool loop call budget (%d) exhausted", max_calls)
            break
        name, arguments = request
        _started = time.monotonic()
        try:
            payload = executor(name, arguments)
            ok = True
        except Exception as exc:  # noqa: BLE001
            payload = {"success": False, "error": str(exc)}
            ok = False
        calls.append(
            ToolCallRecord(
                name=name,
                arguments=arguments,
                ok=ok,
                result=payload,
                elapsed_ms=round((time.monotonic() - _started) * 1000.0, 3),
            )
        )
        messages.append({"role": "assistant", "content": last_text})
        messages.append({
            "role": "user",
            "content": "TOOL_RESULT " + json.dumps(payload, ensure_ascii=False),
        })
    return ToolLoopResult(text=last_text, calls=calls, exhausted=True)

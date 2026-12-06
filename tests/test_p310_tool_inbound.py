"""P-310: bounded tool loop and inbound MCP wiring."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

from researchclaw.agents.tool_loop import (
    ToolSpec,
    parse_tool_request,
    run_tool_loop,
)
from researchclaw.mcp.inbound import (
    call_external_tool,
    connect_external_servers,
    list_external_tools,
)


class _FakeLLM:
    def __init__(self, replies: list[str]) -> None:
        self.replies = list(replies)
        self.calls = 0

    def chat(self, _messages, **_kwargs):
        self.calls += 1
        content = self.replies.pop(0) if self.replies else ""
        return SimpleNamespace(content=content)


TOOLS = [ToolSpec("search_literature", "search papers", {"query": "str"})]


def test_parse_fenced_tool_request() -> None:
    text = 'thinking...\n```json\n{"tool": "search_literature", "arguments": {"query": "kl"}}\n```'
    assert parse_tool_request(text) == ("search_literature", {"query": "kl"})


def test_parse_bare_tool_request() -> None:
    assert parse_tool_request('{"name": "search_literature", "args": {}}') == (
        "search_literature", {},
    )


def test_prose_is_not_a_tool_request() -> None:
    assert parse_tool_request("Here is my analysis: ...") is None
    assert parse_tool_request('```json\n{"foo": 1}\n```') is None


def test_loop_executes_tool_and_returns_answer() -> None:
    llm = _FakeLLM([
        '```json\n{"tool": "search_literature", "arguments": {"query": "kl"}}\n```',
        "The literature says ...",
    ])
    executed: list[tuple[str, dict]] = []

    def executor(name: str, arguments: dict) -> dict:
        executed.append((name, arguments))
        return {"success": True, "results": ["paper-a"]}

    result = run_tool_loop(
        llm, system="sys", user="research", tools=TOOLS, executor=executor,
    )
    assert result.text == "The literature says ..."
    assert executed == [("search_literature", {"query": "kl"})]
    assert result.tool_trace == [
        {"name": "search_literature", "arguments": {"query": "kl"}, "ok": True},
    ]
    assert result.exhausted is False


def test_loop_stops_at_round_budget() -> None:
    llm = _FakeLLM([
        '```json\n{"tool": "search_literature", "arguments": {}}\n```'
        for _ in range(5)
    ])
    result = run_tool_loop(
        llm, system="sys", user="research", tools=TOOLS,
        executor=lambda name, arguments: {"success": True},
        max_rounds=2,
    )
    assert result.exhausted is True
    assert len(result.calls) == 2


def test_loop_records_executor_failure() -> None:
    llm = _FakeLLM([
        '```json\n{"tool": "search_literature", "arguments": {}}\n```',
        "fallback answer",
    ])

    def executor(name: str, arguments: dict) -> dict:
        raise RuntimeError("network down")

    result = run_tool_loop(
        llm, system="sys", user="research", tools=TOOLS, executor=executor,
    )
    assert result.text == "fallback answer"
    assert result.calls[0].ok is False
    assert "network down" in result.calls[0].result["error"]


class _FakeClient:
    async def list_tools(self):
        return [{"name": "search_literature", "description": "d", "inputSchema": {"q": "str"}}]

    async def call_tool(self, name: str, arguments: dict):
        return {"success": True, "name": name, "arguments": arguments}


class _FakeRegistry:
    def __init__(self) -> None:
        self.client = _FakeClient()

    def list_all(self):
        return [{"name": "research"}]

    def get(self, name: str):
        return self.client if name == "research" else None


def test_list_external_tools_flattens_specs() -> None:
    tools = asyncio.run(list_external_tools(_FakeRegistry()))
    assert tools == [{
        "server": "research",
        "name": "search_literature",
        "description": "d",
        "input_schema": {"q": "str"},
    }]


def test_call_external_tool_dispatches_and_unknown_server() -> None:
    payload = asyncio.run(
        call_external_tool(_FakeRegistry(), "research", "search_literature", {"q": "kl"})
    )
    assert payload["success"] is True
    assert payload["arguments"] == {"q": "kl"}
    missing = asyncio.run(
        call_external_tool(_FakeRegistry(), "nope", "search_literature", {})
    )
    assert missing["success"] is False


def test_connect_external_servers_skips_bad_entries() -> None:
    registry = asyncio.run(connect_external_servers([
        {"name": "missing-command"},
        "not-a-dict",
    ]))
    assert registry.count == 0

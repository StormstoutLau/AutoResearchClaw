"""P-310: inbound MCP wiring.

``mcp.external_servers`` was parsed by config but had no consumer: ARC could
serve MCP tools but never call an external server.  These helpers connect the
configured servers, expose their tools as flat specs, and dispatch calls.

Connections are best-effort: a broken server is logged and skipped, matching
the spec-workflow rule that tool failures must be explicit rather than silent.
"""

from __future__ import annotations

import logging
from typing import Any

from researchclaw.mcp.registry import MCPServerRegistry

logger = logging.getLogger(__name__)


async def connect_external_servers(
    configs: list[dict[str, Any]] | None,
) -> MCPServerRegistry:
    """Connect every configured external server; return the live registry."""
    registry = MCPServerRegistry()
    for entry in configs or []:
        if not isinstance(entry, dict):
            continue
        name = str(entry.get("name") or "").strip()
        command = entry.get("command") or entry.get("uri") or entry.get("url")
        if not name or not command:
            logger.warning("MCP server entry skipped (missing name or command)")
            continue
        try:
            await registry.register(
                name, command, transport=str(entry.get("transport") or "stdio"),
            )
        except Exception as exc:  # noqa: BLE001 - one server must not break the run
            logger.warning("MCP server %s unavailable: %s", name, exc)
    return registry


async def list_external_tools(registry: Any) -> list[dict[str, Any]]:
    """Flat tool specs across connected servers."""
    tools: list[dict[str, Any]] = []
    for entry in registry.list_all():
        server = entry.get("name", "")
        client = registry.get(server)
        if client is None:
            continue
        try:
            remote = await client.list_tools()
        except Exception as exc:  # noqa: BLE001
            logger.warning("MCP server %s list_tools failed: %s", server, exc)
            continue
        for tool in remote:
            tools.append({
                "server": server,
                "name": str(tool.get("name") or ""),
                "description": str(tool.get("description") or ""),
                "input_schema": (
                    tool.get("inputSchema")
                    or tool.get("input_schema")
                    or {}
                ),
            })
    return tools


async def call_external_tool(
    registry: Any, server: str, tool: str, arguments: dict[str, Any],
) -> dict[str, Any]:
    """Dispatch one tool call; never raises, always returns a payload."""
    client = registry.get(server)
    if client is None:
        return {"success": False, "error": f"unknown MCP server: {server}"}
    try:
        payload = await client.call_tool(tool, dict(arguments or {}))
    except Exception as exc:  # noqa: BLE001 - surface as data, not a crash
        logger.warning("MCP tool %s/%s failed: %s", server, tool, exc)
        return {"success": False, "error": str(exc)}
    if not isinstance(payload, dict):
        return {"success": True, "content": payload}
    payload.setdefault("success", not payload.get("error"))
    return payload

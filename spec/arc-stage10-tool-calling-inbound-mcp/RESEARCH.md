---
id: arc-stage10-tool-calling-inbound-mcp-RESEARCH
type: design
version: 1.0
status: verified
date: 2026-12-07
depends: []
upstream: null
---

# 调研：工具调用与 MCP 入站（P-310）

## 1. 问题（P-305 缺口 A-1..A-4）

1. `LLMClient.chat()` 没有 `tools`/`tool_calls`，agent 无法自主调用任何工具；
2. `mcp.external_servers` 被 config 解析但全仓无消费者；
3. `MCPClient` / `MCPServerRegistry` 只出现在测试里；
4. 调研是硬编码流程，模型不决定「查什么、再查一次」。

## 2. 证据

- 本仓 `mcp/server.py` 已实现 6 个出站工具（含 `search_literature`），`MCPClient` 已支持 `list_tools`/`call_tool`，缺的只是入站编排。
- B 站模型 `halogen-qwen3.8-flash-next` 走 `127.0.0.1:8080`，端点是否支持 OpenAI `tools` 未验证；强制依赖会导致不可用。
- `patch_edit` 的 `@@EDIT` 文本协议在同一端点上已验证可用（P-300 起多次实际生效），说明「文本协议 + 宿主执行」是可行路线。
- SWE-agent（arXiv:2405.15793）与 spec workflow 的共同约束：工具失败必须显式、循环必须有硬上限。

## 3. 约束

- 不修改 `LLMClient.chat` 的签名，避免影响全部既有调用。
- 工具循环必须有轮数与调用数上限，且执行异常不得中断 run。
- MCP 连接失败必须记录并跳过，不能静默。

## 4. 验收

| ID | 判据 |
|---|---|
| R-1 | 能从回复中解析工具调用（fenced JSON 与裸 JSON） |
| R-2 | 循环最多 `max_rounds` 轮、`max_calls` 次工具调用 |
| R-3 | 工具执行异常被记录为失败结果，循环继续或正常结束 |
| R-4 | 外部 MCP server 的工具能列成扁平 spec 并调用 |
| R-5 | 连接失败/无效配置被跳过且不影响其他 server |

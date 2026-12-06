---
id: arc-stage10-tool-calling-inbound-mcp-IMPLEMENTATION
type: design
version: 1.0
status: verified
date: 2026-12-07
depends: [arc-stage10-tool-calling-inbound-mcp-DESIGN]
upstream: arc-stage10-tool-calling-inbound-mcp-DESIGN
---

# 实施：P-310 改动清单

## 1. 代码

| 文件 | 内容 |
|---|---|
| `researchclaw/agents/tool_loop.py`（新增） | `TOOL_PROTOCOL`、`ToolSpec`、`ToolCallRecord`、`ToolLoopResult`、`parse_tool_request`、`run_tool_loop` |
| `researchclaw/mcp/inbound.py`（新增） | `connect_external_servers`、`list_external_tools`、`call_external_tool` |

## 2. 测试

`tests/test_p310_tool_inbound.py`（9 例）：

- fenced JSON / 裸 JSON / 散文三种解析；
- 工具执行后返回最终答案并记录 trace；
- 轮数上限触发 `exhausted`；
- 执行器异常记录为失败；
- 外部工具扁平化、未知 server 返回失败、无效配置被跳过。

## 3. 验证

- 定向 9 passed；相关回归 63 passed。
- 门禁：dc / step-gate / verify-anchor / backflow / step_enforce / console / repo_stats / pre-commit。

## 4. 边界

- 不修改 `LLMClient`、不新增依赖。
- 不接入流水线主路径（P-311 负责）。

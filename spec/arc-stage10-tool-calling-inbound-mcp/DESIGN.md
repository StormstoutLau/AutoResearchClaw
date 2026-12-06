---
id: arc-stage10-tool-calling-inbound-mcp-DESIGN
type: design
version: 1.0
status: verified
date: 2026-12-07
depends: [arc-stage10-tool-calling-inbound-mcp-RESEARCH]
upstream: arc-stage10-tool-calling-inbound-mcp-RESEARCH
---

# 设计：文本协议工具循环 + MCP 入站（P-310）

## 1. 决策

| ID | 决策 | 理由 |
|---|---|---|
| D-310-1 | 采用文本协议而非 provider `tool_calls` | 端点能力未验证；`@@EDIT` 已证明同端点可行 |
| D-310-2 | `run_tool_loop` 每次只允许一个工具调用 | 简化解析与回灌，降低失控风险 |
| D-310-3 | 轮数（3）与调用数（5）双上限，结构强制 | 不依赖模型自述 |
| D-310-4 | 执行器异常转成 `{"success": false}` 结果回灌 | 工具失败显式可见 |
| D-310-5 | `mcp/inbound.py` 负责连接、列工具、派发 | 补齐 `external_servers` 的消费者 |
| D-310-6 | 连接失败仅告警并跳过 | 单 server 故障不阻断 run |

## 2. 协议

模型回复：
```json
{"tool": "search_literature", "arguments": {"query": "kl divergence"}}
```
宿主回灌：
```
TOOL_RESULT {"success": true, "results": [...]}
```

## 3. 组件

| 组件 | 职责 |
|---|---|
| `agents/tool_loop.py` | `ToolSpec`、`parse_tool_request`、`run_tool_loop` |
| `mcp/inbound.py` | `connect_external_servers`、`list_external_tools`、`call_external_tool` |

## 4. 边界

- 本批不把循环接入 Stage 10 主流程；接入与调研门禁一起放在 P-311，避免同时改动生成路径。
- 不支持并行工具调用。
- 不新增沙箱 profile，联网工具沿用 MCP server 所在进程的权限。

## 5. 验收

见 [CHECKLIST](./CHECKLIST.md)。

---
id: arc-stage10-tool-calling-inbound-mcp-CHECKLIST
type: design
version: 1.0
status: accepted
date: 2026-12-07
depends: [arc-stage10-tool-calling-inbound-mcp-IMPLEMENTATION]
upstream: arc-stage10-tool-calling-inbound-mcp-IMPLEMENTATION
---

# 检查表：P-310

## 1. 功能

| ID | 检查项 | 判据 | 结果 |
|---|---|---|---|
| C-1 | 工具解析 | fenced/裸 JSON 可解析，散文返回 None | ✅ |
| C-2 | 有界循环 | 轮数与调用数双上限生效 | ✅ |
| C-3 | 失败可见 | 执行异常记录为 `success=False` 并继续 | ✅ |
| C-4 | 入站列工具 | 多 server 工具扁平化为 spec | ✅ |
| C-5 | 派发与容错 | 未知 server 返回失败；坏配置跳过 | ✅ |

## 2. 测试

| 套件 | 结果 |
|---|---|
| `tests/test_p310_tool_inbound.py` | 9 passed |
| 相关回归（mcp/tool_loop/agents） | 63 passed |

## 3. 门禁

| 门禁 | 结果 |
|---|---|
| dc_validator | 待运行 |
| step-gate | 待运行 |
| verify-anchor | 待运行 |
| backflow-audit | 待运行 |
| step_enforce | 待运行 |
| console_gen | 待运行 |
| repo_stats | 待运行 |
| pre-commit | 待运行 |

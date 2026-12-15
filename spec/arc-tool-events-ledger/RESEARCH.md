---
id: arc-tool-events-ledger-RESEARCH
type: design
version: 1.0
status: verified
date: 2026-12-16
depends: [arc-identifiability-corpus-CHECKLIST]
upstream: arc-identifiability-gates-and-forced-tooling-RESEARCH
---

# 调研：工具事件账本 `tool_events.jsonl`（B-42 Q-4）

> **Spec 步骤**：T1（新增运行时模块 + 接线 + 测试）。
> **来源**：[B-42 §9.2 Q-4 / §9 表](../arc-identifiability-gates-and-forced-tooling/RESEARCH.md#9-裁决记录q-1q-52026-12-15)、[findings §8.5](../arc-identifiability-preflight-findings/RESEARCH.md#85-e-a5-账本落点)。
> **任务**：P-361。

## 1. 问题

Q-4 裁决要求「工具事件入**独立** `tool_events.jsonl`」，理由是 `steps.jsonl` 只在 Stage 10 试点（B-33 裁决不推广），而工具审计跨 Stage 02–15、语义不同。

findings §8.5 已核：`ToolLoopResult.tool_trace` 产出 `[{name, arguments, ok}]`，但**全仓零消费者**；`collect_research_evidence` 只把 `calls` 转成 claims，**工具元数据不落盘**。因此 M-1/M-2 的「外部断言须绑 tool event」缺载体。

## 2. 已核事实

| 事实 | 锚点 |
|---|---|
| `ToolCallRecord` 只有 name / arguments / ok / result，**无耗时** | `tool_loop.py` L42-46 |
| `collect_research_evidence` 已由 Stage 10 调用（P-313） | `_code_generation.py` L3217-3225 |
| `step_journal.append_step` 提供 append-only + seq 单调 + 排他锁 + fsync 的成熟模式 | `step_journal.py` L180-221 |
| `attempt_ledger` 是轮次账本（最近 20 轮），语义不同 | `attempt_ledger.py` L3-15 |

## 3. 字段口径（Q-4）

`seq / tool / query / status / hits / elapsed_ms / result_digest / ts`

| 字段 | 取值来源 | 约束 |
|---|---|---|
| `seq` | 读末行 + 1，锁内计算 | 严格单调 |
| `tool` | `ToolCallRecord.name` | 缺失记 `unknown` |
| `query` | 参数中 `query`/`q`/`doi`/`url`/`topic` 首个非空串，否则参数 JSON 截断 | ≤200 字符 |
| `status` | `ok` / `failed` | 二值 |
| `hits` | 结果中 `results`/`papers`/`entries`/`works`/`items`/`data` 的数组长度 | ≥0 |
| `elapsed_ms` | 新增：`run_tool_loop` 对每次调用计时 | 毫秒，3 位小数 |
| `result_digest` | 结果 JSON 的 sha256 | **只存摘要，不存正文** |
| `ts` | UTC ISO | — |

## 4. 外部依据

| # | 来源 | Layer | 用途 |
|---|---|---|---|
| S-1 | [B-42 §9.2 Q-4](../arc-identifiability-gates-and-forced-tooling/RESEARCH.md#92-q-3--r-1--r-3-裁决2026-12-15-第二轮修订p-353-取证后) | T1（仓内） | 独立账本、字段表、`result_digest` 复核 |
| S-2 | [findings §8.5](../arc-identifiability-preflight-findings/RESEARCH.md#85-e-a5-账本落点) | T1（仓内） | `tool_trace` 零消费者、语义差异 |
| S-3 | ReAct（arXiv:2210.03629） | T1 | 工具轨迹是可解释性与可审计性的基础 |

## 5. 非目标

- 不实现门禁读取账本（M-2 属 B-42 实施批）。
- 不改 `steps.jsonl` 语义与试点范围。
- 不做跨 run 聚合或保留期策略（Q9 的保留期只覆盖事件日志，不覆盖本账本）。
- 不把工具正文写入账本。

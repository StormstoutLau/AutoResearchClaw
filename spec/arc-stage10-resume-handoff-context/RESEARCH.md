---
id: arc-stage10-resume-handoff-context-RESEARCH
type: design
version: 1.0
status: verified
date: 2026-12-03
depends: [arc-stage10-monitor-constructor-names-IMPLEMENTATION]
upstream: arc-stage10-monitor-constructor-names-IMPLEMENTATION
---

# 调研：Stage 10 上下文压缩与结构化续跑（P-266）

## 1. 问题

用户要求核查「Claude Code 是压缩而非硬截断」，并评估 ARC 现有上下文机制能否
在不依赖基础模型指令遵循的前提下，用结构化落档弥补 qwen3.8-flash-next 的短板。

## 2. 外部事实

| 事实 | 来源 |
|---|---|
| Claude Code 接近上下文上限时自动 compact 为摘要，保留用户请求与关键代码片段；早期详细指令可能丢失；单文件/工具输出过大会触发 thrashing 并停止自动 compact | [外部·How Claude Code works](https://code.claude.com/docs/en/how-claude-code-works) |
| 持久规则放 CLAUDE.md；可用 `/compact focus on ...` 指定保留内容；subagent 独立上下文、只回传摘要 | 同上 |
| OpenHands Condenser 提供 `keep_first/max_size/max_events/attention_window`；策略含 RecentEvents、AmortizedForgetting、ObservationMasking（旧工具输出换占位符）、LLMSummarizingCondenser、PipelineCondenser | [外部·OpenHands Condenser](https://docs.openhands.dev/sdk/arch/condenser) |
| 8 种压缩策略 × 60 任务 × 6 领域 × 480 次评估：LLM 摘要类反而增加总 token 24–94%，ObservationMasking 净省 8.6%（verbose 领域最多 52%），最优策略随领域变化 | [外部·arXiv 2605.18854](https://arxiv.org/abs/2605.18854) |
| 提示压缩可以在不改模型的前提下降低输入长度，但压缩率过高会损伤下游任务 | [外部·LLMLingua](https://arxiv.org/abs/2310.05736) |
| 长期对话需要分层记忆与按需检索，而不是把所有历史塞进窗口 | [外部·MemGPT](https://arxiv.org/abs/2310.08560) |

## 3. ARC 现状（代码证据）

| 事实 | 证据 |
|---|---|
| 每个模块的 prompt 由 blueprint + 依赖代码 + CodeMem 摘要从磁盘/内存重建，不存在跨文件累积的长会话 | [code_agent.py](../../researchclaw/pipeline/code_agent.py#L1572) |
| 输出侧已有预算阶梯（截断则升档），不是硬截断 | [code_agent.py](../../researchclaw/pipeline/code_agent.py#L3270) |
| 输入侧只有静态预算 `input_budget_tokens` / `prompt_budget_chars`，没有利用率阈值触发 | [limits.py](../../researchclaw/llm/limits.py#L36) |
| `step_journal` 已记录每文件 `generate_file` 的 inputs/outputs 摘要与 `code_version`，但全仓没有任何 `should_skip` 消费点 | [step_journal.py](../../researchclaw/pipeline/step_journal.py#L196) |
| 修复轮账本只记录 round/files/outcome，且明确拒绝把旧失败文本回放注入提示（P-236 研究结论） | [attempt_ledger.py](../../researchclaw/pipeline/attempt_ledger.py#L1) |
| 阶段末在 `stage_health.json` 处有统一落盘点，适合派生续跑文档 | [executor.py](../../researchclaw/pipeline/executor.py#L856) |

## 4. 结论

1. Claude Code 的「压缩而非截断」在 ARC 中对应的是**输入侧确定性压缩 + 输出侧阶梯**，
   而不是长会话摘要；ARC 的逐文件重建本身已经避免了会话膨胀。
2. 真正缺失的是**压缩触发**与**已完成工作的复用**：`steps.jsonl` 只写不读，
   阶段失败重跑会重做全部模块，既慢又重复消耗上下文。
3. 学术证据不支持默认引入 LLM 摘要（token 反而增加），应优先确定性压缩
   （签名/摘要/占位符），并把「压缩后仍超限」显式失败，避免 thrashing。
4. 续跑信息必须是**事实**（已完成/待生成文件、上一轮 phase/outcome），
   不得回放原始报错文本（P-236）。

## 5. 非目标

- 不引入 LLM 摘要 condenser，不做跨阶段对话记忆。
- 不改输出侧阶梯与三参/参数名构造契约。
- 不在本批重跑完整 Stage 10-12。

## 6. 验收

| ID | 判据 |
|---|---|
| A-1 | Stage 10 结束时派生 `handoff.json`，只含事实字段，不含 issue 原文 |
| A-2 | `handoff.json` 可由 `steps.jsonl` 无损重建（删除后可再生） |
| A-3 | 续跑时命中 `generate_file` 的 done 记录且磁盘摘要一致，则复用该模块、不调用模型 |
| A-4 | blueprint/prompt/code_version 任一变化即为 cache miss |
| A-5 | 单模块 prompt 超过 `0.7 × prompt_budget_chars` 时依赖代码降级为签名摘要，并写 `context_budget.json` |
| A-6 | 压缩后仍超预算时显式失败，不发送被截断的请求 |
| A-7 | 定向与相关回归全绿 |

---
id: arc-stage10-context-limits-compaction-RESEARCH
type: design
version: 1.0
status: verified
date: 2026-11-30
depends: [arc-stage10-context-budget-compaction-RESEARCH]
upstream: arc-stage10-context-budget-compaction-DESIGN
---

# 调研：Claude 的上下文压缩机制与 ARC 的落地形态（P-240）

> **上游**：P-239 给出机制与探针（[RESEARCH](../arc-stage10-context-budget-compaction/RESEARCH.md)、[DESIGN](../arc-stage10-context-budget-compaction/DESIGN.md)），本批只做"分析 Claude → 选定落地形态 → 实现 W-1/W-2/W-3/W-4/W-5"。
> **用户裁决**：W-4 只落盘 ledger，不注入 prompt；范围 W-1/W-2/W-3/W-5 + W-4。

## 1. 问题

P-239 的探针已经证明：截断发生在**输出侧**（蓝图 2/3、模块 3/3 在 32,768 截断，65,536 为 0/3），而输入侧在 14.5 万 tokens 仍不被拒绝。要落地就必须回答两个问题：

1. Claude 的压缩机制里，哪些是"对话历史"专用、哪些是普适的上下文工程？
2. 普适部分映射到 ARC 后，压缩应该作用在哪里？

## 2. Claude 的机制（官方文档）

### 2.1 三种动作

| 动作 | 触发 | 产物 | 是否生成摘要 |
|---|---|---|---|
| 按需压缩 `compact-2026-09-04` | 应用发请求 | 摘要块替换旧轮次，放在 `messages` 首位 | 是 |
| 阈值压缩 | 输入达到 `compaction` 阈值 | 同上，在普通请求内部完成 | 是 |
| 上下文编辑 | 规则/阈值 | 清旧 `tool_result`、清旧 thinking | 否 |

来源：[Compaction overview](https://platform.claude.com/docs/en/build-with-claude/compaction)、[Context editing](https://platform.claude.com/docs/en/build-with-claude/context-editing)。

### 2.2 压缩后保留什么

Claude Code 的实测口径（[Explore the context window](https://code.claude.com/docs/en/context-window)）：

- 最近轮次**逐字保留**；摘要只覆盖更旧的轮次。
- 系统提示、`CLAUDE.md`、auto memory、plan mode 的 plan、git status **从磁盘重新注入**，不靠摘要记住。
- 会话中读过/改过的文件，压缩后**重读最近修改的最多 5 个**；单文件 >5k tokens 只留路径引用。
- 被调用的 skill 正文按 **5k/skill、25k 总量**回注，超出丢最旧。
- 带 `paths:` 的规则与子目录 `CLAUDE.md` 会被摘要掉 → 要跨压缩存活必须放根级。

### 2.3 代价

- 压缩替换历史 → **前缀缓存失效**（[Prompt caching](https://code.claude.com/docs/en/prompt-caching)）。
- 早期细节与未落盘的决策会丢；摘要会漂移。
- 多一次摘要调用；阈值压缩期间无法暂停。

结论：Claude 能长跑，不是因为"摘要得好"，而是因为**状态在磁盘、上下文只是缓存**，并且压缩后能按需重建最小高信号集（[Effective context engineering](https://www.anthropic.com/engineering/effective-context-engineering-for-ai-agents)）。

## 3. 映射到 ARC

| Claude 机制 | ARC 现状 | 本批动作 |
|---|---|---|
| 压缩旧轮次为摘要 | Stage 独立进程，prompt 每轮从产物重建；`_format_files` 已把非目标文件换成 CodeMem AST 摘要 | 预算 token 化（W-3） |
| 最近轮次逐字 | 目标文件永远全文 | 保留 |
| 压缩后重读 ≤5 文件 | 每阶段本来就从磁盘读 | 无需实现 |
| 输出上限与窗口分离 | 8,192→32,768，无 65,536 | 输出阶梯（W-2） |
| 限额来自模型元数据 | 常量散落 `code_agent.py` / `entrypoint_contract.py` | 限额注册表（W-1） |
| 用量可观测 | 只有 `cost_log.jsonl`（金额/总量） | `llm_calls.jsonl`（W-5） |
| 摘要承载历史 | 修复 prompt **不含历史**，只有当前文件与问题 | ledger 落盘，不注入（W-4） |

关键差异：ARC 没有持续增长的对话；真正增长的是**依赖全文**与**修复轮次**。因此"压缩"在 ARC 的正确形态是**预算 + 分层选择**，而不是"让模型总结对话"。

## 4. 本地事实

| # | 事实 | 锚点 |
|---|---|---|
| L-1 | 端点 `/v1/models` 自报 1,048,576 / 65,536 / 8,192 | P-239 探针记录 |
| L-2 | 蓝图与模块只升到 32,768；65,536 只在入口重试里出现 | [code_agent.py](../../researchclaw/pipeline/code_agent.py)、[entrypoint_contract.py](../../researchclaw/pipeline/entrypoint_contract.py) |
| L-3 | 修复 prompt 用 140,000 字符硬上限；文件上下文另有 60,000 字符预算 | `_repair_critical_issues` / `_format_files` |
| L-4 | 非目标文件已被 CodeMem（AST）摘要替代——已是"压缩"的确定性形态 | [code_agent.py](../../researchclaw/pipeline/code_agent.py) |
| L-5 | 修复轮之间不携带历史；`repair_trace.jsonl` 只做诊断 | [repair_trace.py](../../researchclaw/pipeline/repair_trace.py) |
| L-6 | 调用级只有 `cost_log.jsonl`，没有 `finish_reason` / `max_tokens` | [cost_tracker.py](../../researchclaw/cost_tracker.py) |
| L-7 | 全仓没有模型限额注册表 | P-239 L-7 复核 |
| L-8 | 修复侧 16,384→32,768→按文件拆分是 P-231 的既定阶梯 | `test_generation_budget_contract.py`、`test_context_budget.py` |

## 5. 结论

1. 照搬"服务端压缩"或"摘要注入"没有收益：ARC 每轮已重建，且失败历史注入有反噬风险（P-236 调研的 *Feedback That Backfires*）。
2. 必须做的是三件确定性工作：**限额来自端点**、**输出按端点上限升级**、**输入按 token 预算分层**；外加**可观测**与**可诊断的 ledger**。
3. 修复链的 16k→32k→按文件拆分**不改**：P-231 已证明"同 prompt 第三次重发"无效，而大文件已走 P-236 块编辑；65,536 只用于首次生成与蓝图。

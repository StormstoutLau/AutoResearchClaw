---
id: arc-stage10-context-budget-compaction-RESEARCH
type: design
version: 1.0
status: verified
date: 2026-11-30
depends: [arc-stage10-blueprint-size-budget]
upstream: arc-master-roadmap
---

# 调研：长上下文预算与压缩机制（P-239）

> **档位**：S2 设计型（外部案例 22 项 + 仓内 10 项事实）。本批只出调研，不改代码、不跑探针。
> **触发**：B 站模型标称 1M 上下文；Stage 10 仍在蓝图/模块生成上撞 `finish_reason=length`；想知道能否"给足上下文"消掉截断，以及 Claude Code 的 auto-compact 能否复现。

## 1. 问题与边界

两个问题必须分开：

1. **截断**是单次响应的**输出上限**问题，还是**输入窗口**问题？
2. Claude Code 能长时间自主运行，靠的是模型能力还是 harness 的**上下文工程**？ARC 能复现到什么程度？

本批不实现"1M 全量灌入"，也不照搬聊天式压缩；只给出机制、阈值、优先级和探针设计，供下一批 DESIGN 决策。

## 2. 本地事实

| # | 事实 | 锚点 |
|---|---|---|
| L-1 | B 端点自报 `max_model_len=context_length=1,048,576`，`max_tokens_cap=65,536`，`max_tokens_default=8,192` | `GET http://127.0.0.1:8080/v1/models`（B 站，2026-11-30） |
| L-2 | 蓝图生成首档 8,192，`length` 时升 32,768 | [code_agent.py#L633-L639](../../researchclaw/pipeline/code_agent.py#L633-L639) |
| L-3 | 单文件生成同样 8,192 → 32,768 | [code_agent.py#L1400-L1408](../../researchclaw/pipeline/code_agent.py#L1400-L1408) |
| L-4 | 修复生成 16,384，截断后续写仍用 32,768 | [code_agent.py#L2093-L2116](../../researchclaw/pipeline/code_agent.py#L2093-L2116) |
| L-5 | 入口文件重试已用 **65,536**（`ENTRYPOINT_RETRY_MAX_TOKENS`），说明该上限在本端点可用 | [entrypoint_contract.py#L21-L24](../../researchclaw/pipeline/entrypoint_contract.py#L21-L24)、[code_agent.py#L1594-L1613](../../researchclaw/pipeline/code_agent.py#L1594-L1613) |
| L-6 | 修复 prompt 用 **140,000 字符**硬上限，超限退化为摘要；异常含 prompt/context 时同样退化 | [code_agent.py#L2083-L2106](../../researchclaw/pipeline/code_agent.py#L2083-L2106) |
| L-7 | 全仓没有模型上下文/输出上限注册表，也没有 token 估算；`max_tokens` 默认 4,096 由调用点各自覆盖 | [client.py#L82](../../researchclaw/llm/client.py#L82) |
| L-8 | 生成侧每阶段是独立进程：prompt 从产物（蓝图/契约/文件/问题）重建，不携带聊天历史 | `_phase1_blueprint` / `_phase2_sequential_generate` |
| L-9 | 已有外部化状态：`steps.jsonl`、`repair_trace.jsonl`、`codegen_evidence.json`、`blueprint_size.json`、checkpoint/lease | [code_agent.py#L1051](../../researchclaw/pipeline/code_agent.py#L1051) 等 |
| L-10 | HITL 侧已有滑窗 + 抽取式摘要（`ContextManager`），但未接入 Stage 10 | [context_manager.py#L31-L195](../../researchclaw/hitl/context_manager.py#L31-L195) |
| L-11 | 现场：P-238 运行 03:08 蓝图在 8,192 截断，正在 32,768 重试（输入远未到 1M） | `~/arc-runs/g7-baseline/p238-stage10.log` |

## 3. 社区案例

### 3.1 协议语义：上下文窗口 ≠ 输出上限

| # | 来源 | 结论 | 对 ARC 的含义 |
|---|---|---|---|
| S-1 | [vLLM Engine Args](https://docs.vllm.ai/en/latest/configuration/engine_args.html) | `max_model_len` 是 prompt+output 的总窗口；`max_new_tokens` 是服务端全局输出上限 | 1M 是总窗口，不保证单次能输出 1M |
| S-2 | [vLLM SamplingParams](https://docs.vllm.ai/en/latest/api/vllm/sampling_params/) | `max_tokens` = 每条输出序列的最大生成 token | 截断看 `max_tokens`，不看 `context_length` |
| S-3 | [OpenAI: 控制响应长度](https://help.openai.com/zh-hant/articles/5072518-controlling-the-length-of-openai-model-responses) | Chat Completions 用 `max_tokens`/`max_completion_tokens`；Responses 用 `max_output_tokens`；服务端 `compaction_trigger` 请求要求 `≥20000` 输出预算 | 行业已把"压缩"与"输出上限"做成显式参数 |

### 3.2 长上下文会退化：不能"给足 1M 就完事"

| # | 来源 | 结论 |
|---|---|---|
| S-4 | [Anthropic: Effective context engineering](https://www.anthropic.com/engineering/effective-context-engineering-for-ai-agents)（2025-09-29） | 目标是"最小的高信号 token 集"；长上下文存在注意力预算与 context rot；给出 compaction / 结构化笔记 / 多代理三条路径 |
| S-5 | [Chroma: Context Rot](https://research.trychroma.com/context-rot)（2025） | 18 个模型、194,480 次调用，输入变长后**所有**模型都退化，且发生在窗口填满之前 |
| S-6 | [Lost in the Middle](https://arxiv.org/abs/2307.03172)（Liu et al., 2023） | 相关信息在中部时性能显著下降，首尾更好 |
| S-7 | [Positional Failures in Long-Context LLMs](https://arxiv.org/pdf/2605.23170)（2026） | 64K 下部分模型中部准确率可掉到 8%（单模型 88pp）；新模型改善但不消失 |
| S-8 | [Distractor-Aware Truncation](https://arxiv.org/pdf/2608.03297)（2026） | "去掉中间"式朴素截断会把长度效应与信号丢失混在一起，截断必须按相关性 |

### 3.3 Claude Code / 同类 harness 怎么做到长跑

| # | 来源 | 机制 |
|---|---|---|
| S-9 | [Claude Code: Explore the context window](https://code.claude.com/docs/en/context-window) | 会话接近上限时把历史换成结构化摘要；压缩后**重读最多 5 个最近修改文件**；skill 体按 5k/25k token 封顶回注；子代理在独立窗口读取大文件，只回摘要 |
| S-10 | [Claude Code: How it works](https://code.claude.com/docs/en/how-claude-code-works) | 自动压缩保留请求与关键代码片段，早期细节会丢；持久规则应放 `CLAUDE.md` 而非历史 |
| S-11 | [Claude Code: Prompt caching](https://code.claude.com/docs/en/prompt-caching) | 压缩会替换消息历史并**使会话层缓存失效**，下一次请求需重建前缀 |
| S-12 | [Anthropic: Compaction overview](https://platform.claude.com/docs/en/build-with-claude/compaction) | 服务端压缩分"按需"与"按阈值"；可保留最近若干轮原文；`compact` 由 API 生成摘要 |
| S-13 | [Anthropic: Context editing](https://platform.claude.com/docs/en/build-with-claude/context-editing) | `clear_tool_uses_20250919` 按阈值清理最旧工具结果；`clear_thinking_20251015` 清思考块；客户端 SDK 亦可压缩 |
| S-14 | [Claude Cookbook: memory/compaction/tool clearing](https://platform.claude.com/cookbook/tool-use-context-engineering-context-engineering-tools) | 清理 `tool_result` 但保留 `tool_use` 记录；最便宜的原语，无推理成本 |
| S-15 | [explainx: /compact vs /clear](https://www.explainx.ai/blog/claude-code-context-window-limit-management-2026)（社区） | 接近上限时暂停、摘要早期对话（决策、文件路径、模式、结论），再继续 |
| S-16 | [kevinwelter: Claude Code 上下文](https://kevinwelter.com/en/blog/claude-code-kontext)（社区） | 1M 模型默认约 **967,000** token 触发压缩；压缩/清理/新会话是三种不同动作 |
| S-17 | [Codex CLI 压缩架构](https://codex.danielvaughan.com/2026/03/31/codex-cli-context-compaction-architecture)（社区） | 两条路径：本地模型用"交接摘要"；OpenAI 托管走 `POST /v1/responses/compact` 返回不透明压缩块，客户端不解析 |
| S-18 | [OpenHands Condenser](https://docs.openhands.dev/sdk/arch/condenser) | 阈值触发的历史压缩，`LLMSummarizingCondenser` 生成目标/进展/剩余工作/关键文件/失败测试的摘要；只在超阈值时压，不是每轮 |
| S-19 | [Cline Auto Compact](https://docs.cline.bot/features/auto-compact) | 自动摘要替换历史；"智能截断"始终保留第一条任务消息；Memory Bank 持久化项目知识 |
| S-20 | [Aider Repository map](https://aider.chat/docs/repomap.html) | 用 tree-sitter 抽签名级 repo map，默认 **1k token** 预算，无文件在聊天中时动态放大；只放最常被引用的标识符 |
| S-21 | [LLMLingua](https://arxiv.org/abs/2310.05736)（EMNLP 2023） | 粗到细的 prompt 压缩，最高 20x 且性能损失小；说明"压缩"本身可独立于摘要 |
| S-22 | [Evaluating Memory Condensation for Coding Agents](https://arxiv.org/html/2605.18854)（2026） | 在 OpenHands 上系统比较冷凝策略；冷凝是编码代理可复现的独立变量 |

## 4. 分析

### 4.1 1M 上下文不能消除截断

把三个数放在一起就清楚了：

- 当前修复 prompt 上限 140k 字符 ≈ **35k tokens**，只占 1M 的 3.3%；
- 单模块目标 400 行 ≈ **12k 输出 tokens**；32,768 输出 ≈ 130k 字符 ≈ 2,000–3,000 行；
- 模型输出上限 65,536 ≈ 260k 字符，理论上足够 4,000+ 行。

所以现场截断的因果链是：**单次 `max_tokens` 不够 + 单文件承诺过大**，而不是"输入塞不下"。给到 1M 输入只会让 prompt 更长、更慢、更容易 context rot，不会让 `finish_reason` 从 `length` 变成 `stop`。

反过来，1M 输入确实带来两个可用空间：
1. **修复时可以把相关依赖给全**，不必急着摘要；但必须按相关性裁剪（S-4/S-8），不能整仓灌入。
2. **可以把固定的 140k 字符上限换成按模型窗口比例计算的 token 预算**，并对超限做优先级裁剪。

### 4.2 Claude Code 的长跑不是模型能力

把 S-9..S-19 拆开，机制只有五类：

| 机制 | 作用 | 代价/风险 |
|---|---|---|
| 阈值触发压缩 | 把历史换成结构化摘要，重开窗口 | 早期细节丢失；缓存失效（S-11） |
| 最近内容原文保留 | 压缩时保留最近轮次/最近 5 个文件 | 预算占用 |
| 工具结果清理 | 旧 `tool_result` 换占位符，保留调用记录 | 需要模型的工具协议配合 |
| 子代理隔离 | 大文件读取发生在另一个窗口，只回摘要 | 多一次调用、状态同步 |
| 状态外部化 | CLAUDE.md / plan / todo / git / 会话落盘 | 需要一致性与恢复设计 |

共同点是：**上下文是缓存，状态在磁盘**。因此"长跑"的上限不是窗口大小，而是"能否把当前状态压缩成下一轮仍可用的最小集合"。

### 4.3 ARC 的差异：压缩的收益点不在聊天

ARC 的 Stage 是独立进程，prompt 每轮从产物重建（L-8）。这已经等价于"每轮都做一次压缩"，只是压缩器是**确定性的产物选择**而不是 LLM 摘要。于是：

- 照搬 Claude Code 的"总结对话"收益很低——没有持续增长的对话；
- 真正会增长的是：**修复轮次的历史**、**依赖文件的全文**、**同类尝试的重复错误**；
- 真正的长跑阻塞是：输出截断、修复循环、契约门失败——不是上下文膨胀。

因此 P-239 的范围应聚焦"**输出预算 + 输入优先级 + 尝试摘要**"，而不是"聊天压缩 UI"。

## 5. 细化范围（供 DESIGN 决策，不在本批实现）

| ID | 工作项 | 细化 | 优先级 |
|---|---|---|---|
| W-1 | 模型限额注册表 | 启动时读 `/v1/models`，缓存 `{context_length, max_tokens_cap, max_tokens_default}`；配置可覆盖；阶段头打印一次 | P0 |
| W-2 | 输出升级阶梯 | 蓝图/模块/修复统一为 `default → 32768 → 65536`，仅在 `finish_reason=length` 时升级，且不超过 `max_tokens_cap`；入口维持现状（已是 65536） | P0 |
| W-3 | token 化输入预算 | `budget = min(0.25 × context_length, 250k)` tokens；按"系统 > 契约 > 目标文件 > 依赖全文 > 依赖摘要 > 历史摘要 > 问题列表"分层，超限从最低层丢；保留 140k 字符兜底 | P1 |
| W-4 | 尝试摘要（compaction 的等价物） | 每轮修复后写 `attempt_summary.json`：目标/已改文件/错误签名/已试方案/被拒方案/未决/下一步/不可破坏的契约；prompt = 摘要 + 最近 2 轮原文；摘要 ≤2k tokens | P1 |
| W-5 | 调用级遥测 | `llm_calls.jsonl`：`prompt_tokens/completion_tokens/finish_reason/max_tokens/budget/compacted/truncated/elapsed`；阶段汇总 | P1 |
| W-6 | 依赖签名图（repo-map 等价物） | 复用 `_top_level_spans` 生成签名级摘要，1k–4k token 预算，只在依赖全文超预算时使用 | P2 |
| W-7 | 可恢复上下文快照 | resume 时用"摘要 + 产物引用"重建，而不是重放全量日志；与现有 checkpoint 对齐 | P2 |

### W-2 细化

```text
attempt 1: 8192 (model default)
if finish_reason == "length": attempt 2: 32768
if finish_reason == "length": attempt 3: 65536
if still length: continuation (P-235) / split (P-238) / fail-fast (B-34)
```

只在 `length` 上升级；超时、空响应、解析失败不升级。每次升级记录 `attempt/max_tokens/completion_tokens/latency`。上限取 `min(65536, max_tokens_cap)`。

### W-3 细化

```text
input_budget_tokens = min(floor(context_length * 0.25), 250_000)
ladder = [system(8k), contract(8k), target_file(full),
          deps_full(≤40% budget), deps_digest(≤10%),
          repair_summary(≤10%), issues(≤10%)]
drop lowest tier first; never drop system/contract
```

### W-4 细化

摘要只做"有损但不丢契约"的压缩：**机器可校验的契约块永远原文注入**，摘要只承载叙述性历史（尝试过什么、为什么失败）。这样即使摘要漂移，符号/签名门仍能兜底。

## 6. 探针与验收建议（下一批执行）

| 探针 | 做法 | 指标 |
|---|---|---|
| A 输出上限 | 用同一蓝图 prompt，32,768 vs 65,536 各 3 次 | 截断率、输出 token、耗时、解析成功率 |
| B 输入预算 | 同一修复轮，140k 字符 vs 250k vs 400k | prompt-too-long 率、修复成功率、输入 token |
| C 压缩等价物 | 5 轮模拟修复：全历史 vs 摘要+最近 2 轮 | 输入 token、修复成功率、符号丢失数 |
| D 长上下文位置 | 同一依赖放头部/中部/尾部（约 100k token） | 引用正确率（验证 context rot 是否已影响 B 模型） |
| E 1M 实用边界 | 100k/300k/600k 输入的单次调用 | 首 token 延迟、总耗时、显存/并发 |

验收门槛建议：A 的 65,536 档若把截断率从 ≥1/3 降到 0 且成功率不降，才考虑把 32,768 升为"仅超长文件"的默认；否则维持 32,768 + 续写 + 拆分。任何输入预算调整都必须以 B/D 不劣化为前提。

## 7. 风险与非目标

**风险**

- 65,536 输出可能触发端点超时（当前 `timeout=600s`）或长输出质量下降（重复、跑题）。
- 1M 是标称窗口；KV cache/并发可能让实际可用长度远低于标称。
- 压缩使前缀缓存失效，成本可能上升（S-11）。
- LLM 摘要会丢精确签名/常量；必须让机器契约优先（W-4）。
- token 估算（`chars/4`）对中文和长行有偏差，应优先使用响应里的 `usage`。

**非目标**

- 不把 1M 当默认输入预算，不整仓灌入。
- 不引入服务端压缩 API 依赖（B 端点是本地 OpenAI 兼容层，S-12/S-13 的能力不保证存在）。
- 不替代 P-238 拆分、P-235 续写、P-236 块编辑；它们仍是首选。
- 不做聊天 UI / `/compact` 命令。

## 8. 未决问题

| # | 问题 | 影响 |
|---|---|---|
| Q-1 | B 后端对 chat completions 是否稳定接受 65,536（入口已用，但只覆盖单文件） | 决定 W-2 是否可行 |
| Q-2 | tokenizer 是否为 Qwen 系，`chars/4` 误差多大 | 决定 W-3 的安全系数 |
| Q-3 | 1M 窗口下 B 站的并发/显存上限 | 决定是否值得做超长输入 |
| Q-4 | 摘要由谁生成：同模型/便宜模型/规则 | 决定 W-4 的成本与漂移 |
| Q-5 | `attempt_summary` 与 `repair_trace` 的单一真值归属 | 决定恢复语义 |

## 9. 来源

- [Claude Code: Explore the context window](https://code.claude.com/docs/en/context-window)
- [Claude Code: How Claude Code works](https://code.claude.com/docs/en/how-claude-code-works)
- [Claude Code: Prompt caching](https://code.claude.com/docs/en/prompt-caching)
- [Anthropic: Effective context engineering for AI agents](https://www.anthropic.com/engineering/effective-context-engineering-for-ai-agents)
- [Anthropic: Compaction overview](https://platform.claude.com/docs/en/build-with-claude/compaction)
- [Anthropic: Context editing](https://platform.claude.com/docs/en/build-with-claude/context-editing)
- [Claude Cookbook: Context engineering tools](https://platform.claude.com/cookbook/tool-use-context-engineering-context-engineering-tools)
- [OpenAI: Controlling response length](https://help.openai.com/zh-hant/articles/5072518-controlling-the-length-of-openai-model-responses)
- [vLLM: Engine arguments](https://docs.vllm.ai/en/latest/configuration/engine_args.html)
- [vLLM: SamplingParams](https://docs.vllm.ai/en/latest/api/vllm/sampling_params/)
- [OpenHands: Context Condenser](https://docs.openhands.dev/sdk/arch/condenser)
- [Cline: Auto Compact](https://docs.cline.bot/features/auto-compact)
- [Aider: Repository map](https://aider.chat/docs/repomap.html)
- [Chroma: Context Rot](https://research.trychroma.com/context-rot)
- [Lost in the Middle (arXiv 2307.03172)](https://arxiv.org/abs/2307.03172)
- [LLMLingua (arXiv 2310.05736)](https://arxiv.org/abs/2310.05736)
- [Positional Failures in Long-Context LLMs (arXiv 2605.23170)](https://arxiv.org/pdf/2605.23170)
- [Distractor-Aware Truncation (arXiv 2608.03297)](https://arxiv.org/pdf/2608.03297)
- [Memory Condensation for Coding Agents (arXiv 2605.18854)](https://arxiv.org/html/2605.18854)
- [Codex CLI compaction architecture](https://codex.danielvaughan.com/2026/03/31/codex-cli-context-compaction-architecture)
- [explainx: Claude Code context management](https://www.explainx.ai/blog/claude-code-context-window-limit-management-2026)
- [kevinwelter: Claude Code context window](https://kevinwelter.com/en/blog/claude-code-kontext)

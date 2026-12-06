# ARC 调研能力落档：API 模式下的 MCP 工具、调研门禁与 subagent 派发分析

- 日期：2026-12-06
- 范围：`researchclaw/mcp`、`researchclaw/llm`、`researchclaw/tools`、`researchclaw/agents`、`spec/SPEC_PROCESS.md`、`tools/spec_runner`
- 类型：只读现状分析（未改动任何代码）
- 背景：用户希望 agent 在写方案 / 写代码之前先做调研、借鉴开源社区方案以减少错误；参考 spec workflow 的形态约束；并评估调研工作能否派发 subagent。

## 0. 结论摘要

1. MCP 当前是**单向**的：ARC 作为 server 暴露 6 个工具（出站），但没有把 `mcp.external_servers` 接上（入站）。
2. `LLMClient.chat()` **不支持 tool calling**：无 `tools` / `tool_choice` 参数，无 `tool_calls` 解析，无工具循环。
3. "借鉴开源社区"在 B 站**实际长期失效**：`CodeSearchAgent` 在无 `GITHUB_TOKEN` 时静默跳过，p300 / p301 日志中每轮都是 `Skipping GitHub code search`。
4. 因此 API 模式下"通过配置让 agent 自主调 MCP 工具调研"**不可行**，必须补代码；但 spec workflow 的形态约束可以低成本移植为 runtime 门禁。
5. subagent 派发**有抽象、缺并发**：`BaseAgent` / `AgentOrchestrator` 已存在，`BenchmarkOrchestrator` 已有 4 个子 agent，但全部串行，且无任务抽象、无并发信号量、无 per-subagent 预算。

## 1. 现状证据

### 1.1 MCP 出站（已实现）

| 事实 | 证据 |
|---|---|
| 基于官方 MCP SDK，仅 stdio | `researchclaw/mcp/server.py:92-168` |
| 6 个工具由 `tools/registry.yaml` 单一来源声明 | `researchclaw/tools/registry.yaml:1-134` |
| 工具调用经 `ToolInvoker`：schema 校验 + 审批门 + 事件配对 | `researchclaw/mcp/server.py:114-119, 182-205` |
| `search_literature` 为真实多源检索（Semantic Scholar / arXiv / OpenAlex） | `researchclaw/mcp/server.py:392-427` |
| 长任务返回 `run_id` 轮询；状态统一读 `read_run_state` | `researchclaw/mcp/server.py:228-330`；`researchclaw/run_state.py` |
| CLI 入口 `researchclaw mcp --start`，不带参数时列出工具 | `researchclaw/cli.py:955-985` |
| `mcp.server_enabled=True` 仅是记录桩，只打告警 | `researchclaw/adapters.py:148-167`；`tests/test_docs_and_adapters.py:140-148` |

### 1.2 MCP 入站（未接线）

- `MCPIntegrationConfig.external_servers` 只在 `config.py` 被解析与保存：`researchclaw/config.py:953-960`、`researchclaw/config.py:2008-2016`。
- 全仓**无消费者**：`MCPClient`（`researchclaw/mcp/client.py:25-142`）与 `MCPServerRegistry`（`researchclaw/mcp/registry.py:13-33`）仅在 `tests/test_mcp.py`、`tests/test_mcp_protocol.py` 中被使用。
- 结论：当前无法通过 YAML 配置让 agent 连接外部 MCP server。

### 1.3 LLM 客户端无 tool calling

- `LLMClient.chat()` 签名只有 `messages / model / max_tokens / temperature / json_mode / system / ... / extra_body`，无 `tools`、`tool_choice`：`researchclaw/llm/client.py:332-375`。
- `extra_body` 可把任意键塞进 payload，但注释明确限定为 provider 私有的 thinking 控制，并要求"仅在端点已知接受时使用"：`researchclaw/llm/client.py:365-371`。
- 无 `tool_calls` 解析、无"模型请求工具 → 本地执行 → 结果回灌"的循环。
- Anthropic 适配器仅做了 `stop_reason` 映射（`"tool_use" → "tool_calls"`），不处理 `tool_use` 内容块：`researchclaw/llm/anthropic_adapter.py:22-28, 53-60`。

### 1.4 调研链路现状

- 23 阶段中调研类阶段为 Phase B 的 `SEARCH_STRATEGY`、`LITERATURE_COLLECT`、`LITERATURE_SCREEN`、`KNOWLEDGE_EXTRACT`，由 Python 硬编码调用，不是 agent 自主调工具：`researchclaw/pipeline/stages.py:22-62`。
- 阶段执行顺序串行，`_STAGE_EXECUTORS` 逐项同步调用：`researchclaw/pipeline/executor.py:588-637`、`researchclaw/pipeline/executor.py:731-752`。
- `CodeSearchAgent` 多查询串行、GitHub API 限流等待、**无 `GITHUB_TOKEN` 时直接跳过**：`researchclaw/agents/code_searcher/agent.py:176-203`、`researchclaw/agents/code_searcher/github_client.py:62-90`。
- 工具注册表默认沙箱 `network: none`：`researchclaw/tools/registry.yaml:135-142`。新增联网检索工具不能直接复用默认 profile。

### 1.5 subagent 能力现状

- `BaseAgent`（单 agent，LLM 调用 / JSON 三级解析）与 `AgentOrchestrator`（顺序 + 重试）已存在：`researchclaw/agents/base.py:65-210`。
- `BenchmarkOrchestrator` 已组织 4 个子 agent（Surveyor / Selector / Acquirer / Validator），但 `orchestrate()` 是顺序调用：`researchclaw/agents/benchmark_agent/orchestrator.py:163-199, 231-304`。
- 全仓无 `asyncio.gather` / `ThreadPoolExecutor` 的调研并发点；无 task/job/worker/subagent 抽象；LLM 客户端共享单例，无 per-run 并发上限配置。

## 2. spec workflow 中可移植的约束

来源：`spec/SPEC_PROCESS.md:121-165`、`spec/templates/RESEARCH_TEMPLATE.md:20-147`、`tools/spec_runner/spec_runner.py:192-475`。

### 2.1 形态约束（四条通则）

1. 最小集：每步必用工具 ≤ 2，禁止全量挂载。
2. 只约束形态：硬约束必须是可机械核验的形态（有 / 无、可解析 / 不可解析、可重放 / 不可重放），禁止"充分 / 优质"这类不可判词。
3. 必须配降级链：`目标通道 → 备用通道 → 已读到的本地事实 → 「未取证」声明`；单点通道视为无效条款。
4. skill 是环境态：正文只写能力类别，具体服务名放环境映射，不得成为流程依赖。

### 2.2 调研硬约束

- 关键结论 ≥ 2 条独立来源且 ≥ 1 条 T1；每条来源标 Layer + 日期 + 版本。
- 调研强度 S0/S1/S2：S2 探索型要求外部 ≥ 5 条且 ≥ 1 条 T1；不可判即按 S2 处理（fail-closed）。
- Review：引用 ID 必须可解析；不可解析只能标"未验证"；**LLM 不得自任验证器**。
- 来源分层：T1 一手（论文原文 / 标准 / 官方文档 / 源码）、T2 二手权威、T3 社区、T4 转述（只能作线索）。

### 2.3 现有门禁

- `step-gate` 校验 5 步决策链 `research → design → implement → verify → finalize` 的顺序与 `--expect`：`tools/spec_runner/spec_runner.py:192-205, 302-358`。
- `step_enforce` 按 `P-xxx` 定位 session 并复用 step-gate：`tools/spec_runner/spec_runner.py:361-377`。
- `verify-anchor` 校验锚点真实性（本地文件 / 章节 / 行号必须存在，URL 记软性存疑）：`tools/spec_runner/spec_runner.py:380-475`。
- 现状限制：门禁约束的是**文档流程顺序**，不校验 runtime 里"是否真的先调研再生成"。

## 3. API 模式下的两条可行路径

### 路径 A：零代码（宿主侧调研）

把 ARC 当 MCP server 接入宿主 agent（Trae / Claude Code），用 `search_literature` 取证后再写方案。

- 优点：无需改动，立刻可用。
- 缺点：只覆盖宿主侧；Stage 10 的生成 agent 仍然盲写，无法减少生成期错误。

### 路径 B：补代码（ARC 内部先调研）

四个改动点，按依赖排序：

1. **工具协议层**：`LLMClient.chat()` 增加 `tools` / `tool_choice`，解析 `tool_calls`。前置能力探针：B 站模型 `halogen-qwen3.8-flash-next`（`127.0.0.1:8080`）若不支持 tools，则退到**文本协议工具**（模型输出 JSON 工具调用，Python 执行并回灌）。仓内已有同范式先例：`patch_edit` 的 `@@EDIT` 块、`BaseAgent._parse_json` 三级解析。
2. **MCP 入站接线**：`MCPServerRegistry` 消费 `mcp.external_servers`，把外部 server 的 `list_tools()` 转成 OpenAI tools schema，调用结果转回 messages。
3. **有界工具循环**：轮数上限 + 单轮工具数上限 + token 预算 + 失败降级记录（禁止静默跳过）。
4. **沙箱 profile**：新增联网检索 profile，不改 `default` 的 `network: none`。

### 路径 B 的运行时门禁（借鉴 2.1 / 2.2）

Stage 10 在 blueprint 之前产出一份 `research_evidence.json`：

- 字段：`source_id / layer(T1-T4) / date / version / verification_method / status / degradation_chain`。
- 机械校验：ID 可解析、≥ 2 独立来源、≥ 1 条 T1、S2 场景 ≥ 5 条、工具失败必须有显式降级记录。
- 不满足则**阻止进入蓝图/代码生成**（fail-closed），把"未调研就写"从规范变成可拦截失败。

## 4. subagent 派发评估

**可行，但需要补三样东西**：

1. **并发点**：调研子任务拆分为 N 个独立查询 → 每个子 agent 独立 system prompt 与证据产出 → `asyncio.gather` + `Semaphore`（B 站单模型服务建议并发 2–3）。
2. **任务抽象**：统一子任务描述（目标 / 输入 / 证据出口 / 预算 / 失败降级），供主 agent 汇总与去重。
3. **限流与预算**：per-subagent token / 调用上限，并入现有 cost tracker；证据校验必须由 Python 完成，禁止子 agent 自证。

风险：单模型服务吞吐有限；当前单轮 Stage 10 已耗时 1–2 小时；并发下证据重复与幻觉上升；成本追踪需改造。

## 5. 建议顺序

| 优先级 | 事项 | 理由 |
|---|---|---|
| P0（零风险） | 给 B 站配置 `GITHUB_TOKEN` | 这是"借鉴开源社区"长期静默失效的直接原因 |
| P1 | 工具协议层 + 能力探针 + MCP 入站 + 有界循环 | 让 agent 真正能查 |
| P2 | `research_evidence.json` + 机械校验 + fail-closed 门禁 | 立刻减少"未调研就写"的错误 |
| P3 | 调研 subagent 并发 + 汇总校验 | 在 P1/P2 稳定后再放开并发 |

## 6. 待决问题

1. 先做 P1（工具，让 agent 能查）还是 P2（门禁，先拦截）？
2. 是否按 P-302 立项，走四文档 + 门禁流程？
3. B 站模型端点是否支持 OpenAI `tools` 参数？需要一次能力探针实测。

## 7. 追加分析（2026-12-06）：GitHub token 必要性与 Claude Code 搜索思路

### 7.1 Token 影响面

`GitHubClient` 中 token 只决定是否添加 `Authorization` 头（`researchclaw/agents/code_searcher/github_client.py:69-82`）：

| 能力 | 无 token | 有 token |
|---|---|---|
| 仓库搜索 `/search/repositories` | 可用，10 req/min | 30 req/min |
| 代码搜索 `/search/code` | 直接跳过（`github_client.py:208-216`） | 可用，10 req/min |
| README / 文件树 / 文件内容 | 可用，60 req/hr | 5000 req/hr |

`CodeSearchAgent.search()` 的主干是仓库搜索 → 分析前 3 个仓库（README + 文件树 + 关键文件）→ 抽模式（`agent.py:176-243`），该主干**无 token 也能运行**。结论：token 是可选增强，不是前置条件。

### 7.2 当前 0 结果的真实根因

p301 日志：

```
Found 0 repos for query: scipy fréchet distance change point
Skipping GitHub code search: GITHUB_TOKEN is not set
Code search complete: 0 repos, 0 snippets, 0 patterns, 1 API calls
```

网络与 API 均正常（1 次请求成功返回），问题在查询构造：

| ID | 根因 | 证据 |
|---|---|---|
| Q-1 | 查询含重音字符 `fréchet`，GitHub 字面匹配，`é` 使结果归零 | 日志原文；`github_client.py:131-183` |
| Q-2 | 5 个词按 AND 组合，命中概率极低 | `github_client.py:157-163` |
| Q-3 | 只搜第一个查询，无备选回退 | `agent.py:176-187` |
| Q-4 | `stars >= 10` 硬门槛过滤掉小仓库 | `agent.py:180-185` |
| Q-5 | `patterns.has_content` 为空时注入空串，静默失败 | `agent.py:43-47`；`code_agent.py:1138-1150` |

因此加 token 不会改变本次结果：仓库搜索本身返回 0，解锁代码搜索后仍会用带 `é` 的查询。

### 7.3 ROI 判断

p300 / p301 的失败集中在内因：`UnboundLocalError`、块编辑语法错误、自有模块签名漂移、`main.py` 丢入口契约。社区代码参考解决不了这些问题；调研的价值在蓝图方法学、第三方库 API 用法与项目结构，不能直接提升 Stage 10 通过率。

### 7.4 可借鉴的 Claude Code 搜索思路

Claude Code 的检索 = `WebSearch`（服务端搜索）+ `WebFetch`（抓 URL 转 Markdown）+ `Explore` 子代理（独立上下文 grep/read），不依赖 GitHub code search API，也不需要 token。

1. 用「搜索 + 抓取」替代「GitHub 代码搜索」：Brave / Serper / Tavily / SearXNG + ReadTheDocs / PyPI / Stack Overflow。
2. 用「读已安装依赖源码」替代部分外部检索：grep `arc-venv/lib/python3.12/site-packages`，确定性最高、零网络、零 token。
3. 用「Explore 子代理」形态组织调研：窄工具面 + 独立上下文 + 返回证据摘要。前置条件是工具调用能力，当前 `LLMClient` 不具备，需文本协议工具循环或宿主侧执行。
4. 不能直接照搬：Claude Code 的 `WebSearch` 是宿主托管工具，ARC 的本地模型没有该宿主，需自建搜索执行层。

### 7.5 建议顺序（修正版）

| 优先级 | 事项 | 需要 token |
|---|---|---|
| P0 | 修查询构造：去重音 / 非 ASCII 归一化、多查询回退、放宽 stars 门槛、0 结果显式降级 | 否 |
| P1 | 依赖源码检索（site-packages grep + 签名抽取） | 否 |
| P2 | 文档抓取（PyPI JSON / ReadTheDocs / GitHub raw） | 否 |
| P3 | 通用 Web 搜索（借鉴 Claude Code 思路） | 否（需搜索 API key） |
| P4 | GitHub token | 可选，仅提升限流与代码搜索 |

结论：token 可以先不配；先修「查询生成为什么产出 0 结果」，再决定是否引入 web search。

## 8. 追加分析（2026-12-06）：内部一致性失败的文献与社区证据

### 8.1 核心判断

p300 / p301 的四类失败不是「模型不会写代码」，而是三个机制缺口：

1. 检测到了，但修复手段选错：`UnboundLocalError` 已有检测（`validator.py:1079`）和确定性修复（`validator.py:1122`），但自动修复在 `_code_generation.py:2840` 才执行，而 CodeAgent 在 `code_agent.py:2254` 就已把它判为 CRITICAL 交给 LLM。
2. 编辑接口与模型能力不匹配：弱模型做 `@@EDIT` 块编辑失败率高，却用它修小函数。
3. 契约检查只覆盖「声明 vs 实现」，不覆盖「调用点 vs 实现」；入口不变量在后期重写后没有重放。

### 8.2 学术证据

| 文献 | 结论 | 对应失败 |
|---|---|---|
| Huang et al., ICLR 2024, arXiv:2310.01798 | 无外部反馈时自我纠错无效甚至变差 | 修复引入新缺陷 |
| Olausson et al., ICLR 2024, arXiv:2306.09896 | 计入成本后自修复收益小且不稳定 | 修复轮空转 |
| Chen et al., ICLR 2024, arXiv:2304.05128 | 执行反馈带来最多 +12% | 需外部诊断 |
| Chow et al., ICSE 2024, DOI:10.1145/3597503.3639184（PyTy） | 静态类型错误修复 85.4%，结果可由检查器验证 | UnboundLocal / 签名漂移 |
| Spracklen et al., USENIX Security 2025, arXiv:2406.10279 | 开源模型 21.7% 包名不存在 | 必须机械校验 |
| Xia et al., arXiv:2407.01489（Agentless） | 定位→修复→验证三段式优于复杂 agent | 修复流程设计 |
| Ding et al., NeurIPS 2023, arXiv:2310.11248（CrossCodeEval） | 缺跨文件上下文时跨文件补全显著失败 | 跨模块签名漂移 |
| Ugare et al., arXiv:2403.01632（SynCode） | 约束解码把语法错误减少 96% | 块编辑语法错误 |
| Laban et al., arXiv:2505.06120 | 多轮对话平均性能下降 39% | 37 次调用后越修越坏 |

空白：没有文献直接研究「多阶段流水线入口守卫丢失」；最接近 Lost in the Middle（TACL 2024, arXiv:2307.03172）。

### 8.3 社区工程证据

- Aider 基准：same model 下 whole file 首轮 46%，diff 30%（GPT-3.5）；udiff 61%、architect 85%（GPT-4 Turbo）。→ 块编辑不是普适更优，弱模型整文件更稳。
- SWE-agent（arXiv:2405.15793）：编辑后立即 lint，失败不落盘并回灌。
- Cline：checkpoint 可恢复到编辑前；OpenHands：`MAX_ITERATIONS` + `stuck_detection`。
- pylint `E0601` 流敏感可查分支未赋值；pyright `reportPossiblyUnboundVariable` 正对「分支可能未赋值」；ruff `F821` 只查从未定义的名字，抓不到该场景。
- mypy 对无注解函数体默认不检查（需 `--check-untyped-defs`），因此生成代码的签名漂移必须用 AST 调用点检查。

### 8.4 解决方案（P-303）

| 机制 | 内容 | 依据 |
|---|---|---|
| M1 确定性修复前置 | 检测到 scoping 问题后先跑 `auto_fix_unbound_locals` 再复检，仍失败才交给 LLM | PyTy、Chen 2023 |
| M4 入口不变量重放 | Review/深修合并时，若旧 `main.py` 合法而新文件破坏契约，则保留旧文件并记录拒绝 | Agentless |
| M3 调用点契约检查 | AST 扫描本模块 `from x import f` / `import x` 调用，只报确定性 TypeError（位置参数过多、未知关键字） | CrossCodeEval、PyTy |

M2（编辑格式分级）与 M5（修复元规则）列为后续批次。

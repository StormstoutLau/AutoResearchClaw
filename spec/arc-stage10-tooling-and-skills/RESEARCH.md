---
id: arc-stage10-tooling-and-skills-RESEARCH
type: design
version: 0.2
status: draft
date: 2026-12-09
depends: [arc-stage10-generation-budget-contract]
upstream: arc-master-roadmap
---

# 调研（草案）：Stage 10 生成链的外部工具与技能接入（B-35）

> **状态**：**仅登记**。本文件是 B-35 的立项依据与后续分析入口，不是最终方案；DESIGN / IMPLEMENTATION / CHECKLIST 待立项实施时补齐。
> **证据来源**：[postmortem §F-7b.11](../../docs/arc-b-site-stage10-postmortem-20261126.md)（三步现状表 + 三缺口读数）。

## 1. 问题

蓝图规划、实验对齐、方法设计三步目前**无 skill / 无 MCP / 无 tool-calling 循环**，只有静态文本注入。用户判断「仅依靠模型自身推理解决问题不现实」。

## 2. 三条已核缺口

| # | 缺口 | 读数 | 代码锚点 |
|---|---|---|---|
| G-1 | 唯一外部检索在 B 站返回 0 条 | 运行 F：`GitHub API error 401` ×4、`0 repos`；B 站无 `GITHUB_TOKEN`，配置无 `code_search` 键 | [`github_client.py` L65-70](../../researchclaw/agents/code_searcher/github_client.py#L65-L70) |
| G-2 | skills 标注适用 Stage 10 却未进入 CodeAgent | overlay 只在旧单发分支调用（`_code_generation.py` L1195）；CodeAgent 构造无 skills 参数 | [`code_agent.py` L230-254](../../researchclaw/pipeline/code_agent.py#L230-L254)、[`data-loading/SKILL.md`](../../researchclaw/skills/builtin/tooling/data-loading/SKILL.md) |
| G-3 | MCP 方向相反且无工具循环 | `mcp/server.py` 是 ARC 对外暴露 6 工具；`mcp/client.py` 未被管线引用；`LLMClient.chat` 无 `tools=` | [`mcp/server.py`](../../researchclaw/mcp/server.py)、[`client.py` L302-316](../../researchclaw/llm/client.py#L302-L316) |

## 3. 分级处置（待进一步分析）

| 级别 | 动作 | 验收（必须可测量） |
|---|---|---|
| P0 | 配置只读 `GITHUB_TOKEN` | `Code search complete: N repos`，N>0 |
| P1 | skills overlay 接入 CodeAgent（蓝图 + 单文件 prompt） | skill 命中率 / prompt 含 skill 正文 |
| P1 | 对齐门增加 AST 符号表 + 蓝图文件清单等确定性证据 | 判词纠正次数（LLM 否决 → 结构证据支持/推翻） |
| P2 | Stage 4–6 文献/知识摘要注入蓝图；或经 `MCPServerRegistry` 调 `search_literature` | 蓝图 prompt 中可追溯条目数 |
| P3 | CodeAgent 内 tool-calling 循环（sandbox / 检索） | 独立批次设计 |

## 4. 非目标（本文件）

- 不做实现、不做配置变更。
- 不宣称工具一定提升质量：每级都须以可测量指标验证，否则只是 prompt 膨胀。

## 5. 后续分析入口

1. 度量当前蓝图 prompt 的 token 构成（topic / exp_plan / 域 profile / code search / 蓝图本体）。
2. 评估 P0 的真实收益（同一 topic 配 token 前后 code search 命中数）。
3. 评估 P1 的 skill 命中率与对生成结果的影响（对齐门通过率、证据门失败码分布）。

## 6. 2026-12-09 工具调用复核（B-35 追加登记）

> 触发：用户询问「之前的工具调用机制是否正常触发、当前 agent 是否会调用 MCP」。
> 取证：仓内 grep + B 站 p343 日志 + venv 依赖。

### 6.1 实测状态

| 机制 | 代码锚点 | 接线状态 | p343 实测 |
|---|---|---|---|
| 出站 MCP client | [`mcp/inbound.py` L21](../../researchclaw/mcp/inbound.py#L21) `connect_external_servers` | **无调用者**（全仓仅定义） | 未触发 |
| ARC 作为 MCP server | [`cli.py` L955](../../researchclaw/cli.py#L955) `cmd_mcp` | 仅 `--start`/list | 未启动（`server_enabled=False`） |
| 研究工具循环 | [`research_tools.py` L253](../../researchclaw/agents/research_tools.py#L253) | **无管线调用者** | 未触发 |
| LLM 原生 `tool_calls` | [`tool_loop.py` L4](../../researchclaw/agents/tool_loop.py#L4) | 端点不支持，文本协议；CodeAgent 未传 `tools=` | 未触发 |
| GitHub code search（REST） | `agents/code_searcher` | 已接线 | **触发但降级**：3 API calls / 0 repos / `code_search_skipped_no_token` |
| MCP SDK | B 站 venv | `mcp 2.3.0` 已装 | 未被使用 |

配置侧：`MCPIntegrationConfig` 默认 `server_enabled=False`、`external_servers=()`
（[`config.py` L980-L986](../../researchclaw/config.py#L980-L986)）；B 站
`config.g7-field.yaml` 无 `mcp:` 段。**结论：机制处于“已实现未接线”，不是运行时故障。**

### 6.2 决策锚点（D-TOOL，供 B-35 分层实施）

| ID | 锚点 | 触发条件 | 验收（可测量） | 当前 |
|---|---|---|---|---|
| D-TOOL-1 | 端点能力 probe（`tool_calls` / structured output） | 启用工具循环前 | probe 报告 + 一次成功调用 | 未做 |
| D-TOOL-2 | 凭据就绪（`GITHUB_TOKEN`） | code search 需非空结果 | `N repos > 0`，N 可对比 | **未满足**（p343 0 repos） |
| D-TOOL-3 | 阶段放置：工具只进研究/证据阶段，**不进 Stage 10 生成判据** | 任何 MCP 接入 | Stage 10 仍用 M1/M2/M3；工具仅辅证 | 待裁决 |
| D-TOOL-4 | 最小权限 + 白名单 + 审批（复用 `researchclaw approvals`） | 任一外部工具启用 | 越权调用为 0；审批记录存在 | 机制已有，未用 |
| D-TOOL-5 | 有界循环（轮数/超时/token）+ 降级显式记录 | 工具循环启用 | 超限即停；degradation 入日志 | code search 已有降级日志 |
| D-TOOL-6 | 安全：固定 server 版本、连接时校验 `tools/list` 摘要、参数 schema、防 tool poisoning | 接外部 MCP server | 摘要不符即拒；高风险工具需同意 | 未实现 |
| D-TOOL-7 | 审计：tool event（seq/tool/status/耗时）入账本 | 任一工具调用后 | 事件可回放，缺失为 0 | 未见统一账本 |

### 6.3 社区依据

- MCP 官方规范 *Tools*（2025-06-18）：`tools/list` 发现、`tools/call` 调用，JSON Schema 校验参数，
  工具可要求用户同意。
- OpenAI 函数调用 `strict:true`：参数用 JSON Schema 严格约束，减少自由文本解析。
- Microsoft *MCP security and governance*：tool poisoning / shadowing、静默替换元数据、无沙箱；
  连接时校验工具描述与能力，高风险工具需显式同意。
- AWS *Secure AI agent access patterns using MCP*：最小权限、资源级限制、优先只读。
- MDPI（2026）*Argument-Aware Runtime Least-Privilege Enforcement…*：工具名+参数映射行为类别后再策略判定。
- arXiv:2603.21642：7 个 MCP 客户端在 prompt injection / tool poisoning 下的防护差异。
- 已引 ReAct / Toolformer（P-339）：工具补信息与验证，不补截断/单语法/跨模块契约。

### 6.4 与既有分级处置的映射

| 既有 | 新增锚点 | 备注 |
|---|---|---|
| P0 `GITHUB_TOKEN` | D-TOOL-2 | 先做，成本最低、可立即量化 |
| P1 skills overlay | — | 与工具链独立，可并行 |
| P1 对齐门确定性证据 | D-TOOL-3 | 工具不得替代结构证据 |
| P2 文献摘要 / `search_literature` | D-TOOL-4/5/6/7 | 走 MCP 前必须先过安全与审计锚点 |
| P3 tool-calling 循环 | D-TOOL-1/3/5 | 端点 probe 未过前不实施 |

**本批不实施**：只登记锚点与证据；任何工具接入须另立批次并逐锚点验收。

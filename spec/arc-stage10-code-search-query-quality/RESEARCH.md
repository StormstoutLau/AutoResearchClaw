---
id: arc-stage10-code-search-query-quality-RESEARCH
type: design
version: 1.0
status: verified
date: 2026-12-06
depends: []
upstream: null
---

# 调研：Stage 10 代码检索查询质量与显式降级（P-302）

## 1. 现象

- p301（2026-12-06）日志连续三行：`Found 0 repos for query: scipy fréchet distance change point`、`Skipping GitHub code search: GITHUB_TOKEN is not set`、`Code search complete: 0 repos, 0 snippets, 0 patterns, 1 API calls`。
- 网络与 API 均正常（1 次请求成功返回），但仓库分析、模式抽取、提示注入全部为空——"借鉴开源社区"实际未发生。
- p300 与 p301 均出现 `Skipping GitHub code search`，说明这是跨轮稳定形态，而非偶发。

## 2. 现有机制

| ID | 事实 | 证据 |
|---|---|---|
| F-1 | token 只控制 `Authorization` 头与代码搜索开关；仓库搜索、README、文件树、文件内容在无 token 时可用 | [github_client.py](../../researchclaw/agents/code_searcher/github_client.py#L62-L82)、[L131-L183](../../researchclaw/agents/code_searcher/github_client.py#L131-L183)、[L208-L216](../../researchclaw/agents/code_searcher/github_client.py#L208-L216) |
| F-2 | 仓库搜索只取第一个查询，无回退 | [agent.py](../../researchclaw/agents/code_searcher/agent.py#L176-L187) |
| F-3 | GitHub 仓库搜索按词项 AND，且重音字符字面匹配，`fréchet` 无法命中 `frechet` | [github_client.py](../../researchclaw/agents/code_searcher/github_client.py#L155-L163) |
| F-4 | `stars >= 10` 硬门槛会丢弃小仓库 | [agent.py](../../researchclaw/agents/code_searcher/agent.py#L180-L185) |
| F-5 | 模式为空时 `to_prompt_context()` 返回空串，注入静默失效 | [agent.py](../../researchclaw/agents/code_searcher/agent.py#L43-L47)、[code_agent.py](../../researchclaw/pipeline/code_agent.py#L1138-L1150) |
| F-6 | 外部对照：GitHub 代码搜索 API 需认证（401），仓库搜索未认证可用但限流 10 req/min | [github_client.py](../../researchclaw/agents/code_searcher/github_client.py#L9-L13)、[L110-L118](../../researchclaw/agents/code_searcher/github_client.py#L110-L118) |

## 3. 缺口

| ID | 缺口 | 影响 |
|---|---|---|
| G-1 | 查询未归一化，重音或纯非 ASCII 查询直接归零 | 一次坏查询即导致零参考 |
| G-2 | 单查询无回退，0 结果直接放弃 | 无任何补救通道 |
| G-3 | 星级门槛过硬，小仓库被丢弃 | 方法学参考常在小仓库 |
| G-4 | 失败无显式降级记录 | 日志只能看到"0 patterns"，无法区分无结果与跳过 |

## 4. 外部对照与定位

- Claude Code 的检索形态是 `WebSearch` + `WebFetch` + `Explore` 子代理，不依赖 GitHub 代码搜索 API，也不需要 token；可移植点见 [arc-mcp-research-and-subagent-analysis-20261206.md](../../docs/arc-mcp-research-and-subagent-analysis-20261206.md) §7.4。
- 本批定位：**S1 缺陷型**。根因可在本机复现（日志 + 代码 + 单测），不引入外部检索依赖，不要求 token。
- 边界：web 搜索、依赖源码检索、subagent 并发调研均为后续批次；本批只修查询构造与降级可见性。

## 5. 验收（调研层）

| ID | 判据 |
|---|---|
| A-1 | p301 日志三行可核验，且 1 次 API 调用成功返回 |
| A-2 | 四个缺口分别映射到归一化、回退、门槛、降级记录 |
| A-3 | 与 P-301（跨轮契约规则）边界清晰：本批不触碰生成契约与修复轮 |

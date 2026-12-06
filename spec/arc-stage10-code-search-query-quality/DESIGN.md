---
id: arc-stage10-code-search-query-quality-DESIGN
type: design
version: 1.0
status: verified
date: 2026-12-06
depends: [arc-stage10-code-search-query-quality-RESEARCH]
upstream: arc-stage10-code-search-query-quality-RESEARCH
---

# 设计：Stage 10 代码检索查询质量与显式降级（P-302）

## 1. 决策

| ID | 决策 | 理由 |
|---|---|---|
| D-302-1 | 新增 `_normalize_query`：NFKD → ASCII 折叠 → 空白收敛；归一化为空或重复的查询丢弃 | `fréchet` 与 `frechet` 在 GitHub 是两个字面量；这一步成本最低、收益最直接 |
| D-302-2 | 仓库搜索按顺序最多尝试 3 个查询，命中即停，并记录 `query_attempts` | 单查询失败不应等于整轮调研失败 |
| D-302-3 | 星级门槛从 10 降为 3；低于门槛但确有结果时保留结果并记录 `repos_below_star_threshold:<query>` | 小仓库也可能是正确参考；静默丢弃是最差选项 |
| D-302-4 | `CodeSearchResult` 新增 `query_attempts` 与 `degradation`；无 token、无仓库、无参考代码三类失败显式记录 | 把"静默跳过"变成可审计事实 |

## 2. 判定规则

- D-302-1：归一化后为空串的查询直接丢弃；大小写不敏感去重，保留首次出现的形态。
- D-302-2：最多尝试 `_MAX_REPO_QUERY_ATTEMPTS = 3` 个查询；任一查询拿到仓库即停止；全部失败记录 `no_repositories_found`。
- D-302-3：先筛 `stars >= _MIN_REPO_STARS`（3）；筛选后为空但原始结果非空时改用原始结果并记录降级。
- D-302-4：无 token 记录 `code_search_skipped_no_token`；无可分析代码记录 `no_reference_code`；单查询异常记录 `repo_search_failed:<query>`。

## 3. 接入点

1. `researchclaw/agents/code_searcher/agent.py` 的 `CodeSearchAgent.search()`（查询归一化、回退、降级记录）。
2. `CodeSearchResult` 数据类（新增两个字段，均有默认值，保持向后兼容）。
3. 完成日志增加 `degradation=` 字段，B 站日志可直接判定调研是否为空。

## 4. 非目标

- 不引入 GITHUB_TOKEN 依赖，不改变代码搜索 API 的认证要求。
- 不新增 LLM 轮次，不改 `extract_patterns` 的提示。
- 不改 Stage 10 生成契约、修复轮与探针判定。
- 不实现 web 搜索、依赖源码检索或 subagent 并发调研（列为后续批次）。

## 5. 验收

见 [CHECKLIST](./CHECKLIST.md)。

---
id: arc-stage10-code-search-query-quality-IMPLEMENTATION
type: design
version: 1.0
status: verified
date: 2026-12-06
depends: [arc-stage10-code-search-query-quality-DESIGN]
upstream: arc-stage10-code-search-query-quality-DESIGN
---

# 实施：Stage 10 代码检索查询质量与显式降级（P-302）

## 1. 改动

| 文件 | 变更 |
|---|---|
| `researchclaw/agents/code_searcher/agent.py` | 新增 `_normalize_query`、`_MAX_REPO_QUERY_ATTEMPTS`、`_MIN_REPO_STARS`；`CodeSearchResult` 新增 `query_attempts`/`degradation`；`search()` 改为归一化 + 多查询回退 + 软星级门槛 + 三类降级记录 |
| `tests/test_p302_code_search_queries.py` | 新增 7 例：重音折叠、纯非 ASCII 丢弃、归一化后查询生效、第二查询回退、低星仓库保留并降级、零仓库降级、无 token 降级 |

## 2. 行为

- `scipy fréchet distance change point` → `scipy frechet distance change point`；纯中文查询被丢弃而不会发出无效请求。
- 第一个查询返回 0 仓库时继续尝试后续查询（最多 3 个），命中即停。
- 原始结果全部低于 3 星时保留结果并记录 `repos_below_star_threshold:<query>`，不再当作"未找到"。
- 无 token、零仓库、零参考代码均写入 `degradation`，完成日志打印 `degradation=[...]`。

## 3. 验证

- 定向：`tests/test_p302_code_search_queries.py` 7 passed。
- 相关回归：`-k "code_search or code_searcher or universal_codegen or p302"` 57 passed。

## 4. 边界

- 不新增网络调用类型；不改变缓存结构与 TTL。
- 新增字段均有默认值，`CodeSearchResult` 的既有构造与序列化保持兼容。
- 未配置 token 时，行为与之前一致（代码搜索跳过），只是跳过事实现在可见。

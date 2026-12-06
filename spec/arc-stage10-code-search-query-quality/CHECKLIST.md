---
id: arc-stage10-code-search-query-quality-CHECKLIST
type: design
version: 1.0
status: accepted
date: 2026-12-06
depends: [arc-stage10-code-search-query-quality-IMPLEMENTATION]
upstream: arc-stage10-code-search-query-quality-IMPLEMENTATION
---

# 检查表：Stage 10 代码检索查询质量与显式降级（P-302）

## 1. 功能核验

| ID | 检查项 | 判据 | 结果 |
|---|---|---|---|
| C-1 | 重音折叠 | `scipy fréchet distance change point` → `scipy frechet distance change point` | ✅ |
| C-2 | 纯非 ASCII 丢弃 | 纯中文查询归一化为空串，不发出请求 | ✅ |
| C-3 | 多查询回退 | 第一查询 0 结果 → 第二查询命中，`query_attempts` 记录两次 | ✅ |
| C-4 | 软星级门槛 | 0 星仓库仍被保留，并记录 `repos_below_star_threshold:<query>` | ✅ |
| C-5 | 零结果降级 | 全部查询无结果 → `no_repositories_found` + `no_reference_code` | ✅ |
| C-6 | 无 token 降级 | 无 token → `code_search_skipped_no_token` | ✅ |
| C-7 | 回归 | 定向 7 passed；相关 57 passed | ✅ |

## 2. 门禁

| 门禁 | 结果 |
|---|---|
| dc_validator | 通过（4 文件 0 违规） |
| step-gate | 5/5 |
| verify-anchor | 7 锚点真实 |
| backflow-audit | 0 |
| step_enforce | 通过（session 定位 + 5/5） |
| console_gen | 一致（已刷新） |
| repo_stats | 一致（代码文件=410, P 批次=297） |
| pre-commit | 全绿（10 钩子） |

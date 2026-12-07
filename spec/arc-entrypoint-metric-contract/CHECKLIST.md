---
id: arc-entrypoint-metric-contract-CHECKLIST
type: design
version: 1.0
status: accepted
date: 2026-12-08
depends: [arc-entrypoint-metric-contract-IMPLEMENTATION]
upstream: arc-entrypoint-metric-contract-IMPLEMENTATION
---

# 检查表：P-328

## 1. 功能

| ID | 检查项 | 判据 | 结果 |
|---|---|---|---|
| C-1 | 写盘前拦截 | 错误 `METRIC_DEF` 名称触发重生成并修复 | ✅ |
| C-2 | 原因回灌 | 重试提示包含 `METRIC_DEF`、实际名称与期望 metric | ✅ |
| C-3 | 一致不生成 | 名称一致时不消耗生成调用 | ✅ |
| C-4 | 仅拦截新增 | before 不一致、after 一致时不报告 | ✅ |

## 2. 测试

| 套件 | 结果 |
|---|---|
| `tests/test_p328_entrypoint_metric_contract.py` | 4 passed（新增 4） |
| 定向合计 | 91 passed |
| Stage 10 相关回归 | 128 passed |
| 全量 `tests` | 4959 passed / 111 skipped / 6 failed（6 项均为本机环境既有失败；较 P-327 的 4955 恰增 4 条本批测试） |

## 3. 门禁

| 门禁 | 结果 |
|---|---|
| dc_validator | ✅ 4 文件 0 违规 |
| step-gate | ✅ 5/5 步一致 |
| verify-anchor | ✅ 10 锚点真实 / 0 硬性 / 0 软性 |
| backflow-audit | ✅ 0 待回写 |
| step_enforce | ✅ batch P-328，digest_bound=1 |
| console_gen | ✅ 已刷新 |
| repo_stats | ✅ 一致（P 批次=323） |
| pre-commit | ✅ 10 hooks 全部通过 |

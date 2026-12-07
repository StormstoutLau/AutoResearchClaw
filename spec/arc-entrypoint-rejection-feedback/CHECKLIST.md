---
id: arc-entrypoint-rejection-feedback-CHECKLIST
type: design
version: 1.0
status: accepted
date: 2026-12-08
depends: [arc-entrypoint-rejection-feedback-IMPLEMENTATION]
upstream: arc-entrypoint-rejection-feedback-IMPLEMENTATION
---

# 检查表：P-326

## 1. 功能

| ID | 检查项 | 判据 | 结果 |
|---|---|---|---|
| C-1 | 原因进入提示 | 重试提示包含 `unknown keyword` 与被拒参数名 | ✅ |
| C-2 | 重试次数 | 被拒后只调用一次 `_generate_entrypoint` | ✅ |
| C-3 | 重试验收 | 重试候选重新通过 `_new_contract_issues` 才写盘 | ✅ |
| C-4 | 失败回退 | 重试仍失败时走 P-307 确定性恢复 | ✅ |
| C-5 | 首次通过 | 候选一次通过时不产生额外调用 | ✅ |
| C-6 | 兼容性 | `call_site_issues`、入口预算与其他路径未改动 | ✅ |

## 2. 测试

| 套件 | 结果 |
|---|---|
| `tests/test_p326_entrypoint_rejection_feedback.py` | 3 passed（新增 3） |
| 定向（+ `test_p321_entrypoint_recovery` / `test_entrypoint_contract`） | 61 passed |
| Stage 10 相关回归 | 57 passed |
| 全量 `tests` | 4949 passed / 111 skipped / 6 failed（6 项均为本机环境既有失败：Keras 3 ×4、Windows bash 路径、shell hook；较 P-325 的 4946 恰增 3 条本批测试） |

## 3. 门禁

| 门禁 | 结果 |
|---|---|
| dc_validator | ✅ 4 文件 0 违规 |
| step-gate | ✅ 5/5 步一致 |
| verify-anchor | ✅ 10 锚点真实 / 0 硬性 / 0 软性 |
| backflow-audit | ✅ 0 待回写 |
| step_enforce | ✅ batch P-326，digest_bound=1 |
| console_gen | ✅ 已刷新 |
| repo_stats | ✅ 一致（P 批次=321） |
| pre-commit | ✅ 10 hooks 全部通过 |

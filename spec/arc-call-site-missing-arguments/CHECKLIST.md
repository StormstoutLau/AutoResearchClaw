---
id: arc-call-site-missing-arguments-CHECKLIST
type: design
version: 1.0
status: accepted
date: 2026-12-08
depends: [arc-call-site-missing-arguments-IMPLEMENTATION]
upstream: arc-call-site-missing-arguments-IMPLEMENTATION
---

# 检查表：P-327

## 1. 功能

| ID | 检查项 | 判据 | 结果 |
|---|---|---|---|
| C-1 | 全缺参 | `build_monitor_inputs()` 报告缺失 `dataset, model, config` | ✅ |
| C-2 | 部分缺参 | 位置 + 关键字只报未提供的 `model` | ✅ |
| C-3 | 关键字/混合提供 | 全部必填参数由关键字或混合调用提供时不报告 | ✅ |
| C-4 | 默认值 | 有默认值的参数不视为必填 | ✅ |
| C-5 | 变参跳过 | `*args` / `**kwargs` 调用不报告 | ✅ |
| C-6 | 增量集成 | `_new_contract_issues` 返回带 `[call_site]` 前缀的缺参问题 | ✅ |

## 2. 测试

| 套件 | 结果 |
|---|---|
| `tests/test_p327_call_site_missing_args.py` | 6 passed（新增 6） |
| 定向合计 | 61 passed |
| Stage 10 相关回归 | 124 passed |
| 全量 `tests` | 4955 passed / 111 skipped / 6 failed（6 项均为本机环境既有失败：Keras 3 ×4、Windows bash 路径、shell hook；较 P-326 的 4949 恰增 6 条本批测试） |

## 3. 门禁

| 门禁 | 结果 |
|---|---|
| dc_validator | ✅ 4 文件 0 违规 |
| step-gate | ✅ 5/5 步一致 |
| verify-anchor | ✅ 10 锚点真实 / 0 硬性 / 0 软性 |
| backflow-audit | ✅ 0 待回写 |
| step_enforce | ✅ batch P-327，digest_bound=1 |
| console_gen | ✅ 已刷新 |
| repo_stats | ✅ 一致（P 批次=322） |
| pre-commit | ✅ 10 hooks 全部通过 |

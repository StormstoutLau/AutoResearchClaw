---
id: arc-stage10-probe-multi-failure-and-block-edit-CHECKLIST
type: design
version: 1.0
status: accepted
date: 2026-12-06
depends: [arc-stage10-probe-multi-failure-and-block-edit-IMPLEMENTATION]
upstream: arc-stage10-probe-multi-failure-and-block-edit-IMPLEMENTATION
---

# 检查表：Stage 10 探针批量失败项与块编辑修复（P-300）

## 1. 功能核验

| ID | 检查项 | 判据 | 结果 |
|---|---|---|---|
| C-1 | 按目标取失败 | `repair_issues_for_target(result, "b.py")` 只含 `monitor:B` 与 `tb-b` | ✅ |
| C-2 | 无 failures 回退 | 单失败结果仍返回首条失败文本 | ✅ |
| C-3 | 多目标汇总 | `repair_issues_all` 含 `### a.py` 与 `### b.py` | ✅ |
| C-4 | 报告含失败列表 | `integration_probe.json` 含 `failures` | ✅ |
| C-5 | 一轮修多文件 | `_next_probe_repair_round` 返回全部存在于 sources 的失败文件；预算/状态门仍生效 | ✅ |
| C-6 | 块编辑 | `@@EDIT` 块被应用；无块回复返回 `None` | ✅ |
| C-7 | 截断续写 | 截断回复走 `_chat_continuation`（32768）而非重发 | ✅ |
| C-8 | 回归 | 定向 75 passed（新增 8、更新 4）；相关 451 passed | ✅ |

## 2. 门禁

| 门禁 | 结果 |
|---|---|
| dc_validator | 通过 |
| step-gate | 5/5 |
| verify-anchor | 锚点真实 |
| backflow-audit | 0 |
| step_enforce | digest_bound=1 |
| console_gen | 一致 |
| repo_stats | 一致 |
| pre-commit | 全绿 |

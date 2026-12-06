---
id: arc-stage10-monitor-constant-score-repair-CHECKLIST
type: design
version: 1.0
status: accepted
date: 2026-12-06
depends: [arc-stage10-monitor-constant-score-repair-IMPLEMENTATION]
upstream: arc-stage10-monitor-constant-score-repair-IMPLEMENTATION
---

# 检查表：Stage 10 monitor 常数分数修复（P-298）

## 1. 功能核验

| ID | 检查项 | 判据 | 结果 |
|---|---|---|---|
| C-1 | 常数分数提示命中 | `monitor:HiddenStateTauKLMonitor` + `is constant` → 文本含 `absolute time index`、`delta_test[t - w + 1 : t + 1]`、`calibration region` | ✅ |
| C-2 | 空数组提示不受影响 | `returned an empty array` 仍走 P-261 文本 | ✅ |
| C-3 | 第三轮预算可用 | `PROBE_REPAIR_ROUNDS == 3`；`_next_probe_repair_round(2, ...)` 返回目标 | ✅ |
| C-4 | 预算仍有界 | `_next_probe_repair_round(3, ...)` 返回 `None` | ✅ |
| C-5 | 回归 | 定向 66 passed（新增 3 + 更新 1）；相关 417 passed | ✅ |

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

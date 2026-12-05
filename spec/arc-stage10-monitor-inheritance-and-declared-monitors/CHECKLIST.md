---
id: arc-stage10-monitor-inheritance-and-declared-monitors-CHECKLIST
type: design
version: 1.0
status: accepted
date: 2026-12-05
depends: [arc-stage10-monitor-inheritance-and-declared-monitors-IMPLEMENTATION]
upstream: arc-stage10-monitor-inheritance-and-declared-monitors-IMPLEMENTATION
---

# 检查表：monitor 继承识别与声明必检（P-294）

## 1. 行为核验

| ID | 检查项 | 判据 | 结果 |
|---|---|---|---|
| C-1 | 继承 `fit` 可测 | 基类定义 `fit`、子类仅覆写 `score` → `monitor:InheritedFitMonitor` 执行且 ok | ✅ |
| C-2 | 抽象基类排除 | `BaseMonitor.score` 为 stub → 不计入 monitor | ✅ |
| C-3 | `fit` 入口可调用 | monitor 仅暴露 `fit` → 标定成功 | ✅ |
| C-4 | 声明必检 | 声明 `DeclaredMonitor` 但无 `score` → `failed_step="monitors"` | ✅ |
| C-5 | 失败文件定位 | `files == ["monitors.py"]` | ✅ |
| C-6 | 无声明保持 skip | 未传 `expected_monitors` → `skipped="no monitor classes"` | ✅ |
| C-7 | 蓝图名称提取 | 排除 `Base*` 与普通类，仅保留 `*Monitor` | ✅ |
| C-8 | 定向测试 | probe/诊断 61 + validator/entry 117 = 178 passed | ✅ |

## 2. 门禁

| 门禁 | 结果 |
|---|---|
| dc_validator | 0 违规 |
| step-gate | 5/5 |
| verify-anchor | 全部锚点真实 |
| backflow-audit | 0 待回写 |
| step_enforce | digest_bound=1 |
| console_gen | 一致 |
| repo_stats | 一致 |
| pre-commit | 全绿 |

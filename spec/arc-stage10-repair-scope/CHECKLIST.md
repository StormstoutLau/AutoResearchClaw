---
id: arc-stage10-repair-scope-CHECKLIST
type: design
version: 1.0
status: accepted
date: 2026-12-07
depends: [arc-stage10-repair-scope-IMPLEMENTATION]
upstream: arc-stage10-repair-scope-IMPLEMENTATION
---

# 检查表：P-316

## 1. 功能

| ID | 检查项 | 判据 | 结果 |
|---|---|---|---|
| C-1 | 行号文件名 | `[data.py:48]` 与 `[main.py]` 都能提取 | ✅ |
| C-2 | 点名优先 | 有点名文件时只修这些，不扩到全量 | ✅ |
| C-3 | 兜底上限 | 无点名时最多 3 个文件并记录日志 | ✅ |
| C-4 | 蓝图来源 | 优先 `architecture_spec.yaml`，无则回退 raw | ✅ |
| C-5 | 日志降噪 | 仅两次解析都失败时记录错误 | ✅ |

## 2. 测试

| 套件 | 结果 |
|---|---|
| `tests/test_p316_repair_scope.py` | 8 passed |
| 修复相关回归（repair/hard_validation/critical/P-314/P-315） | 206 passed |
| 全量 `tests` | 4876 passed / 111 skipped / 6 failed（与本机环境既有失败同 P-314/P-315） |

## 3. 门禁

| 门禁 | 结果 |
|---|---|
| dc_validator | ✅ 0 违规 |
| step-gate | ✅ 5/5 步一致 |
| verify-anchor | ✅ 8 锚点真实 |
| backflow-audit | ✅ 0 待回写 |
| step_enforce | ✅ 会话定位成功 |
| console_gen | ✅ 已刷新 |
| repo_stats | ✅ 一致（P 批次=311） |
| pre-commit | ✅ 全部通过 |

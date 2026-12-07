---
id: arc-stage10-late-rewrite-guard-CHECKLIST
type: design
version: 1.0
status: accepted
date: 2026-12-07
depends: [arc-stage10-late-rewrite-guard-IMPLEMENTATION]
upstream: arc-stage10-late-rewrite-guard-IMPLEMENTATION
---

# 检查表：P-317

## 1. 功能

| ID | 检查项 | 判据 | 结果 |
|---|---|---|---|
| C-1 | 语法退化 | 旧可解析、新不可解析 → 回退旧文件 | ✅ |
| C-2 | 符号退化 | 旧无违规、新有违规 → 回退旧文件 | ✅ |
| C-3 | 干净重写 | 新文件不差于旧文件 → 接受 | ✅ |
| C-4 | 诊断落盘 | `late_rewrite_guard.json` 含 reasons 与前后字节数 | ✅ |
| C-5 | 无蓝图降级 | 无 `architecture_spec.yaml` 时仍守语法 | ✅ |

## 2. 测试

| 套件 | 结果 |
|---|---|
| `tests/test_p317_late_rewrite_guard.py` | 7 passed |
| Review/entrypoint/symbol 相关回归 | 201 passed |
| 全量 `tests` | 4883 passed / 111 skipped / 6 failed（与本机环境既有失败同 P-314..P-316） |

## 3. 门禁

| 门禁 | 结果 |
|---|---|
| dc_validator | ✅ 0 违规 |
| step-gate | ✅ 5/5 步一致 |
| verify-anchor | ✅ 8 锚点真实 |
| backflow-audit | ✅ 0 待回写 |
| step_enforce | ✅ 会话定位成功 |
| console_gen | ✅ 已刷新 |
| repo_stats | ✅ 一致（P 批次=312） |
| pre-commit | ✅ 全部通过 |

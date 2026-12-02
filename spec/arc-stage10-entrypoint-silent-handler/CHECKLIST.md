---
id: arc-stage10-entrypoint-silent-handler-CHECKLIST
type: design
version: 1.0
status: accepted
date: 2026-12-02
depends: [arc-stage10-entrypoint-silent-handler-IMPLEMENTATION]
upstream: arc-stage10-entrypoint-silent-handler-IMPLEMENTATION
---

# 检查表：Stage 10 入口契约静默异常（P-263）

## 1. 行为核验

| ID | 检查项 | 判据 | 结果 |
|---|---|---|---|
| C-1 | broad `except: pass` | `entrypoint_issues` 返回 `silent_except_pass` 并含行号 | ✅ |
| C-2 | 常量 fallback | `except Exception: return 0.0` 返回 `silent_fallback_return` | ✅ |
| C-3 | 窄异常放行 | `except ValueError: pass` 不进入 hard issue | ✅ |
| C-4 | 提示规则 | 入口生成提示含第 11 条与 `WARN:` 要求 | ✅ |
| C-5 | 候选拒绝 | 静默候选被拒绝，第二次干净候选被接受（2 次调用） | ✅ |
| C-6 | 真实产物 | b13 `main.py` 命中 7 条，行号与 `metric_scan.json` 一致 | ✅ |
| C-7 | 回归 | 99 passed | ✅ |
| C-8 | 规则一致 | 复用 `metric_scan.scan_source`，未复制规则 | ✅ |

## 2. 门禁

| 门禁 | 结果 |
|---|---|
| dc_validator | 0 违规（四文档 + PROGRESS） |
| step-gate | 5/5（research→finalize） |
| verify-anchor | 12 真实 / 0 硬性 / 0 软性 |
| backflow-audit | 0 待回写 |
| step_enforce | 通过（batch P-263，digest_bound=1） |
| console_gen | 一致（`--check`） |
| repo_stats | 一致（`--write` 后） |
| pre-commit | 全绿 |

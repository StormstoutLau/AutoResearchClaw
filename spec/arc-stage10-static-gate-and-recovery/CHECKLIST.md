---
id: arc-stage10-static-gate-and-recovery-CHECKLIST
type: design
version: 1.0
status: accepted
date: 2026-12-07
depends: [arc-stage10-static-gate-and-recovery-IMPLEMENTATION]
upstream: arc-stage10-static-gate-and-recovery-IMPLEMENTATION
---

# 检查表：P-314

## 1. 功能

| ID | 检查项 | 判据 | 结果 |
|---|---|---|---|
| C-1 | 标准工具接入 | pylint 只启用 8 个检查，缺失/失败/超时/非 JSON 均降级 | ✅ |
| C-2 | 不新增阻断 | 静态问题 `category="static"`，不进入 syntax/import CRITICAL 类 | ✅ |
| C-3 | 缺失符号补齐 | 整文件修复失败后再补一次定义，合并后必须可编译且契约通过 | ✅ |
| C-4 | 精简蓝图 | ladder 升级后重发一次，文件数不减少才采用 | ✅ |
| C-5 | 边界登记 | 新增 subprocess 调用登记为 `S-066`，边界守卫双向一致 | ✅ |

## 2. 测试

| 套件 | 结果 |
|---|---|
| `tests/test_p314_static_gate_and_recovery.py` | 13 passed |
| 相关回归（blueprint/module/entrypoint/evidence/tools） | 204 passed |
| 全量 `tests` | 4860 passed / 111 skipped / 6 failed（环境既有） |

## 3. 门禁

| 门禁 | 结果 |
|---|---|
| dc_validator | 待运行 |
| step-gate | 待运行 |
| verify-anchor | 待运行 |
| backflow-audit | 待运行 |
| step_enforce | 待运行 |
| console_gen | 待运行 |
| repo_stats | 待运行 |
| pre-commit | 待运行 |

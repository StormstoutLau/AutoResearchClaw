---
id: arc-stage10-probe-symbol-repair-CHECKLIST
type: design
version: 1.0
status: accepted
date: 2026-12-07
depends: [arc-stage10-probe-symbol-repair-IMPLEMENTATION]
upstream: arc-stage10-probe-symbol-repair-IMPLEMENTATION
---

# 检查表：P-311

## 1. 功能

| ID | 检查项 | 判据 | 结果 |
|---|---|---|---|
| C-1 | 单定义替换 | 仅目标定义变化，其余行保留 | ✅ |
| C-2 | 名字校验 | 替换块必须定义目标名字 | ✅ |
| C-3 | 目标校验 | 仅 `probe.target` 匹配时启用 | ✅ |
| C-4 | 解析失败不落盘 | 返回 None，走整文件兜底 | ✅ |

## 2. 测试

| 套件 | 结果 |
|---|---|
| `tests/test_p311_probe_symbol_repair.py` | 3 passed |
| 相关回归（probe/stage10/symbol） | 173 passed |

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

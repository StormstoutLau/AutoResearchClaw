---
id: arc-stage10-probe-target-monitor-clobber-IMPLEMENTATION
type: design
version: 1.0
status: verified
date: 2026-12-05
depends: [arc-stage10-probe-target-monitor-clobber-DESIGN]
upstream: arc-stage10-probe-target-monitor-clobber-DESIGN
---

# 实施：探针目标重算与参数覆盖检查（P-292）

## 1. 交付

| 文件 | 内容 |
|---|---|
| `researchclaw/pipeline/stage_impls/_code_generation.py` | 新增 `_probe_report_target`；失败分支改用当前 probe 目标写诊断与 gate |
| `researchclaw/experiment/validator.py` | 新增 `_function_scope_nodes`、`validate_parameter_clobber`，接入 `validate_code` 第 4 步 |
| `tests/test_stage10_probe_report.py` | 新增 2 例：当前 probe 目标优先、磁盘模块优先 |
| `tests/test_rc_validator.py` | 新增 2 例：参数覆盖检出、条件重置/自赋值不误报 |
| `spec/arc-stage10-probe-target-monitor-clobber/` | 本批四文档 |

## 2. 实现要点

- **D-292-1**：`_probe_report_target` 只读取传入的 `ProbeResult`，不依赖 `_probe_target`；失败分支先算 `_final_target` 再写 `probe_report.json` 与 gate `extra.target`。
- **D-292-2**：`validate_parameter_clobber` 对每个函数收集无默认值的位置参数、顶层常量赋值与后续读取行号；只在「覆盖后仍被使用」时报告 `error/logic`，消息指出参数名与行号。
- **D-292-3**：条件分支内的重置、`value = value.astype(...)` 不计入；带默认值的参数不检查。

## 3. 测试

| 套件 | 结果 |
|---|---|
| `tests/test_rc_validator.py` | 包含新增 2 例 |
| `tests/test_stage10_probe_report.py` | 包含新增 2 例 |
| `tests/test_integration_probe.py` | 既有用例 |
| `tests/test_probe_layers.py` | 既有用例 |
| 定向合计 | **155 passed** |

## 4. 边界

- 新检查只拦截「顶层无条件常量覆盖 + 后续使用」；更隐蔽的别名覆盖不在本批范围。
- 诊断目标重算不改变探针判定与修复轮次数量。

---
id: arc-stage10-probe-layers-IMPLEMENTATION
type: design
version: 1.1
status: verified
date: 2026-12-01
depends: [arc-stage10-probe-layers-DESIGN]
upstream: arc-stage10-probe-layers-DESIGN
---

# 实施：Stage 10 Probe 三层（P-250 / W4）

## 1. 交付

| 文件 | 内容 |
|---|---|
| `researchclaw/pipeline/integration_probe.py` | `ProbeResult.layer/code`；`OPTIONAL_DEPENDENCIES`；`_classify_failure`；`run_probe(layers=...)`；常数二次重试；`build_monitor_inputs` 接线；报告增字段 |
| `researchclaw/pipeline/stage_impls/_code_generation.py` | 按 `stage10_probe_layers` 传参；只有 hard 才修复/FAILED；soft/unknown 记 gate warn |
| `researchclaw/config.py` | 新增 `stage10_probe_layers`（默认 `v1`，仅接受 v1/v2） |
| `tests/test_probe_layers.py` | 11 例：分类映射、常数二次重试、v1 不重试、报告字段 |
| `tests/test_rc_config.py` | `stage10_probe_layers` 默认值与解析 |

## 2. 实现要点

- **层分类**：`_classify_failure` 在 `_run_probe_once` 解析 payload 时调用；payload 自带合法 layer 时以其为准。
- **可选依赖**：`No module named 'x'` 且 `x` 在 `OPTIONAL_DEPENDENCIES` → `soft_warn/optional_dep_missing`。
- **常数**：v2 在 PROBE_SCRIPT 内对同一 monitor 重采样一次——首次 `is constant (std=0)` → `soft_warn/monitor_constant_first`；同 run 内第二次仍常数 → `hard_fail/monitor_constant_2`（error 含 `on repeat sample`）；复审修订：外层 `run_probe` 不再跨 run 重跑（避免不同 monitor 归因错误）。
- **builder 失败**：`score(**inputs)` 异常 → raise `builder monitor inputs mismatch` → 外层归 `unknown/monitor_input_mismatch`。
- **语义不匹配**：monitor 步骤的 `KeyError/IndexError/ValueError` + shape/length/window/key 模式 → `unknown/monitor_input_mismatch`。
- **输入协商**：`PROBE_SCRIPT` 的 monitor 循环查找 `build_monitor_inputs`，返回 dict 时 `score(**inputs)`，否则回退 `_call_method`。
- **调用层**：`_probe_hard` 只看 `layer`；soft/unknown 写 gate warn 并继续。

## 3. 测试

- `tests/test_probe_layers.py`：11 passed。
- 探针既有测试 24 passed（v1 不变）。
- `test_rc_config.py`：配置默认/解析。
- Stage 10 回归：`test_simulated_guard.py`、`test_evidence_gate_hardening.py`、`test_codegen_evidence.py`、`test_generation_budget_contract.py`、`test_fabrication_guards.py` 合计 **125 passed**。

## 4. 边界

- `build_monitor_inputs` 仅在 `PROBE_SCRIPT` 内接线，未新增独立生成侧提示；生成器仍可不提供该函数。
- 常数判定依赖 `score()` 同一输入两次采样；若第一次非常数、第二次常数，按“第二次为准”处理（不升级 hard）。
- 未重放 B 站、未部署；v2 需显式开启。

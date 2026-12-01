---
id: arc-stage10-probe-contract-hardening-IMPLEMENTATION
type: design
version: 1.0
status: verified
date: 2026-12-01
depends: [arc-stage10-probe-contract-hardening-DESIGN]
upstream: arc-stage10-probe-contract-hardening-DESIGN
---

# 实施：探针契约边界收口（P-244）

## 1. 交付

| 文件 | 内容 |
|---|---|
| `researchclaw/config.py` | `ExperimentConfig.probe_min_samples`（默认 64，解析下限 1） |
| `researchclaw/pipeline/integration_probe.py` | `_run_probe_once` + 非有限失败一次重试；`_constructor_accepts_config`；`_ProbeConfig` 的 `vars()` 守卫 |
| `researchclaw/pipeline/stage_impls/_code_generation.py` | 两处 `run_probe` 传入 `config.experiment.probe_min_samples` |
| `tests/test_integration_probe.py` | 新增 7 例（history、坏模块、构造异常文案、slotted config、非有限判定、重试/不重试） |
| `tests/test_rc_config.py` | 新增 1 例（`probe_min_samples` 默认/覆盖/下限） |
| `spec/arc-stage10-probe-contract-hardening/` | 本批四文档 |

## 2. 实现要点

- **H-3**：`_run_probe_once` 保持原单次执行；`run_probe` 仅在 `_is_nonfinite_failure` 为真时再跑一次，且把首次失败写入第二次结果的 `raw.retry_of`。排除 `data_entry/import_modules/timeout/probe_error`，避免结构失败重复执行。
- **H-5**：配置字段 + 解析钳制；Stage 10 初始探针与修复后重探针使用同一值。
- **H-6/H-7**：新增 fixture 覆盖 `history` 第三参与坏模块导入失败。
- **H-8**：`_constructor_accepts_config` 按签名判定；仅「需要 window/第二必填参」的构造给契约提示，`(config)` 内部异常保留原文。
- **H-9**：`vars(base)` 失败时退化为 REDUCED 属性集合，探针不再因子进程崩溃而误报 `probe_error`。

## 3. 与复审发现的对应

| 发现 | 处置 | 证据 |
|---|---|---|
| H-3 | 非有限失败一次重试 | `_is_nonfinite_failure` + `run_probe`；2 例测试 |
| H-5 | 配置化并接线 | `probe_min_samples`；config 测试 + 两处调用点 |
| H-6 | 补 history 测试 | `test_monitor_receives_history_when_signature_accepts_it` |
| H-7 | 补坏模块测试 | `test_import_failure_reports_import_modules` |
| H-8 | 签名判定文案 | `_constructor_accepts_config` + 1 例测试 |
| H-9 | `vars()` 守卫 | `_ProbeConfig` + slotted config 测试 |

## 4. 测试

- `tests/test_integration_probe.py`：24 passed（原 17 + 新增 7）。
- `tests/test_rc_config.py`：32 passed（新增 1）。
- 受影响回归：entrypoint / evidence / truncation / module-extraction / boundary 五套 127 passed（沿用 P-243 基线）。
- 合计定向 **56 passed**（probe + config）。

## 5. 边界

- 重试的最坏耗时是 2×`timeout_sec`（默认 360s）；只对非有限失败触发。
- 未实现 R-2/R-3；未重跑 B 站。
- P-242 CHECKLIST §5 保持历史落档，不改写；本批即其「顺延后续批次」的处置。

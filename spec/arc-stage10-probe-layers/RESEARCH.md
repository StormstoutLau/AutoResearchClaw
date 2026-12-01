---
id: arc-stage10-probe-layers-RESEARCH
type: design
version: 1.1
status: verified
date: 2026-12-01
depends: [arc-stage10-remediation-w3-w6-DESIGN]
upstream: arc-stage10-remediation-w3-w6-DESIGN
---

# 调研：Stage 10 Probe 三层实施（P-250 / W4）

> **上游**：P-248 [DESIGN §3](../arc-stage10-remediation-w3-w6/DESIGN.md) 的 W4；P-247 已提供 probe gate。
> **性质**：T1 实施批，含生产代码、配置、测试与文档。

## 1. 现状

| 事实 | 证据 |
|---|---|
| `ProbeResult` 只有 `ok/failed_step/error/steps/elapsed_sec/files/raw`，无 layer/code | [integration_probe.py](../../researchclaw/pipeline/integration_probe.py#L23) |
| 探针实际执行的是内嵌 `PROBE_SCRIPT` 字符串；外层 `_run_probe_once` 只解析 JSON | 同文件 `PROBE_SCRIPT` 与 `_run_probe_once` |
| monitor `score()` 常数一次即 `AssertionError (std=0)`，非有限值一次即失败 | 同文件 `_check_scores`（PROBE_SCRIPT 内） |
| 无 `build_monitor_inputs` 协商；无 `ModuleNotFoundError.name` 白名单 | 同文件 monitor 循环与 import 失败分支 |
| 调用层把任何 `not ok` 都修复并 FAILED | [_code_generation.py](../../researchclaw/pipeline/stage_impls/_code_generation.py#L3147) |

## 2. 关键事实

1. `ProbeResult.ok` 保留原始探针成功/失败语义；新增 `layer` 供调用层判断是否阻断，避免改变既有测试契约。
2. `PROBE_SCRIPT` 是独立字符串副本，生产路径只执行它；`build_monitor_inputs` 必须在该字符串内接线。
3. 探针失败文本足以做后分类：`No module named 'x'`、`is constant (std=0)`、`KeyError/IndexError/ValueError + shape/length/window/key`。
4. P-244 的非有限失败重试一次保持不变；新增常数第二次探针仅用于 v2。
5. E2/E3 红用例沿用 P-246 RESEARCH §7。

## 3. 非目标

- 不改变 `min_samples`、探针白名单与修复轮数。
- 不实现 W3/W5/W6；不重放 B 站。
- 默认 `stage10_probe_layers=v1`，完全保持旧行为；v2 需显式开启。

## 4. 验收

| ID | 判据 |
|---|---|
| A-1 | v2 下失败被分为 hard_fail/soft_warn/unknown，并带 code |
| A-2 | 可选依赖 `ModuleNotFoundError.name` 在白名单内为 soft；其他 import 失败为 hard |
| A-3 | monitor 首次常数为 soft；**同一 probe run 内对同一 monitor 重采样一次**，第二次仍常数为 hard（`monitor_constant_2`）；builder 签名失配为 unknown |
| A-4 | monitor 语义不匹配（KeyError/IndexError/ValueError + shape/length/window/key）为 unknown |
| A-5 | 支持 `build_monitor_inputs(config, ds, model)`；缺失时回退原调用 |
| A-6 | 调用层只有 hard 才修复/FAILED；soft/unknown 记 gate warn 后继续 |
| A-7 | v1 行为与既有 24 例探针测试完全一致 |

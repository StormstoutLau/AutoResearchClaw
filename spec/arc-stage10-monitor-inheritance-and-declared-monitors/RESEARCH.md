---
id: arc-stage10-monitor-inheritance-and-declared-monitors-RESEARCH
type: design
version: 1.0
status: verified
date: 2026-12-05
depends: [arc-stage10-data-entry-mapping-and-probe-rounds-IMPLEMENTATION]
upstream: arc-stage10-data-entry-mapping-and-probe-rounds-IMPLEMENTATION
---

# 调研：monitor 继承识别与声明必检（P-294）

> **证据来源**：B 站 2026-12-05 `g7-baseline-p293`，Stage 10 DONE，探针 `ok=true`。

## 1. 问题与证据

| ID | 问题 | 证据 |
|---|---|---|
| D-294-1 | monitor 步骤被静默跳过，探针对 monitor 零覆盖即通过 | `integration_probe.json`：`{"step":"monitors","ok":true,"skipped":"no monitor classes"}` |
| D-294-2 | 实际存在 7 个 monitor 类，但探测不到 | `experiment/methods.py` 定义 `BaseDriftMonitor` 与 6 个子类；`HiddenStateTauKLMonitor` 等只覆写 `score`，`fit` 继承自基类 |
| D-294-3 | 探针硬编码调用 `monitor.fit_calibration` | 生成代码入口名为 `fit`，即使探测到也会 `AttributeError` |

## 2. 根因

- `_monitor_classes` 要求类体内同时直接定义 `fit_calibration` 与 `score`，不接受继承，也不接受 `fit` 命名。
- 未找到 monitor 时直接 `ok=True, skipped`，与蓝图声明脱钩，形成虚假通过。
- 蓝图中 `files[].classes[].name` 明确声明了 7 个 monitor 类，可据此判定 monitor 步骤是否必需。

## 3. 范围

1. `_monitor_classes` 支持 `fit`/`fit_calibration` 两种入口，并允许 `fit` 来自基类（运行时 `getattr` 判定；本地方法仍需非 stub）。
2. monitor 执行时按 `fit_calibration` → `fit` 顺序选择标定钩子。
3. Stage 10 从蓝图提取 monitor 类名（排除 `Base*`），传给探针；若声明了 monitor 但一个都不可测，探针判失败而非 skip。

## 4. 非目标

- 不推断未以 `Monitor` 结尾的 monitor 类名。
- 不改 monitor 评分常量、v2 重采样等既有判定。

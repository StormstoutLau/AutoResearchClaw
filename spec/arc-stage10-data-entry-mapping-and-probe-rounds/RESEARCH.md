---
id: arc-stage10-data-entry-mapping-and-probe-rounds-RESEARCH
type: design
version: 1.0
status: verified
date: 2026-12-05
depends: [arc-stage10-probe-target-monitor-clobber-IMPLEMENTATION]
upstream: arc-stage10-probe-target-monitor-clobber-IMPLEMENTATION
---

# 调研：数据入口返回类型与探针修复预算（P-293）

> **证据来源**：B 站 2026-12-05 重跑 `g7-baseline-p292`（EXIT=65，7353s）。

## 1. 问题与证据

| ID | 问题 | 证据 |
|---|---|---|
| D-293-1 | 生成代码的 `get_dataset` 返回本地 dataclass，而不是 Mapping；探针到 `dataset_shape` 才失败 | `probe_report.json`：`failed_step="dataset_shape"`，`data.py:829 def get_dataset(...) -> Dataset`；`Dataset` 是本地 dataclass |
| D-293-2 | 探针修复只有一轮，修复后暴露的下一层契约失败没有机会继续修 | 首轮探针 `data_entry` 广播错误 → 修复 `data.py` → 次轮探针 `dataset_shape` 映射错误 → 直接终止 |

## 2. 根因

- D-293-1：`Dataset` 只有属性 `X/y_next/metadata/...`，没有 `__getitem__/__iter__/__len__`，也不继承 `dict/Mapping`；探针 `_check_shapes` 要求 `isinstance(ds, dict)`。生成/校验阶段没有拦截「数据入口返回自定义类」。
- D-293-2：`_code_generation.py` 的探针修复块是一次性 `if`，重跑探针失败后直接进入 FAILED 收尾。

## 3. 范围

1. 静态检查：`get_dataset`/`load_*_dataset` 等数据入口函数返回本地非 Mapping 类 → `error/logic`，在生成阶段修复。
2. 探针修复改为有界循环，最多 2 轮，每轮目标按当前 `ProbeResult` 重算。

## 4. 关键事实

1. `contract_registry.is_data_entry_name` 已定义数据入口命名口径（`get_/load_/make_/build_` + `dataset` 后缀）。
2. 探针要求 `isinstance(ds, dict)`；但 `Mapping` 协议（`__getitem__/__iter__/__len__`）或 `dict` 子类可被显式放行，避免误报。
3. 第二轮修复必须重算目标与 issues，不能复用首轮 `_probe_target`（P-292 已修诊断目标，本轮修修复循环）。
4. 修复预算必须固定上限，避免同一生成缺陷无限消耗 LLM。

## 5. 非目标

- 不自动改写返回类型；不放宽探针的 Mapping 要求。
- 不改变生成提示词与蓝图契约。

## 6. 验收

| ID | 判据 |
|---|---|
| A-1 | `get_dataset` 返回本地非 Mapping dataclass → `validate_code` 报 `logic` 错误 |
| A-2 | 返回 `dict` 子类、`Mapping` 协议类或 `Dict[...]` 注解 → 不误报 |
| A-3 | 探针修复最多执行 2 轮；每轮目标来自当前 probe |
| A-4 | 既有 validator / probe / 诊断测试不回归 |

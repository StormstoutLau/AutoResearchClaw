---
id: arc-stage10-monitor-input-contract-RESEARCH
type: design
version: 1.0
status: verified
date: 2026-12-02
depends: [arc-stage10-config-field-contract-IMPLEMENTATION, arc-stage10-recurrent-cell-contract-IMPLEMENTATION]
upstream: arc-stage10-config-field-contract-IMPLEMENTATION
---

# 调研：Stage 10 monitor 输入契约（P-261）

## 1. 现状

| 事实 | 证据 |
|---|---|
| B 站生成的 4 个模块都定义了 `build_monitor_inputs(dataset, config=None)` | 站上 `experiment/config.py:116`、`methods_adjoint.py:292`、`methods_core.py:524`、`methods_hier.py:504` |
| 探针调用 builder 时固定用 `(config, ds, model)`，与文档化的 `(dataset, config=None)` 不一致，TypeError 被吞掉，builder 从未生效 | [integration_probe.py](../../researchclaw/pipeline/integration_probe.py#L774) 旧实现；B 站探针步骤无 `monitor_inputs:*` |
| 探针只在 `score` 前尝试 builder，`fit_calibration` 始终用原始 dataset | 同上旧实现 L771 |
| `config.py` 的 builder 在缺 `controls` 时返回零填充；多个 builder 中先命中的是 config.py，进一步覆盖数据模块的派生值 | 站上 `config.py:116` |
| `OutputVolatilityMonitor.score()` 依赖 `dataset["controls"]`；缺键时返回空数组 | 站上 `methods_core.py` `OutputVolatilityMonitor.score`；探针 `monitor:OutputVolatilityMonitor: returned an empty array` |
| `_module_file` 返回 `"methods_core.py"`，而 `modules` 键是 `"methods_core"`，目标模块匹配失败 | [integration_probe.py](../../researchclaw/pipeline/integration_probe.py#L281) |
| 探针 monitor 失败后 18s 即 FAILED，无修复轮日志 | B 站 `b11-stage10-12.log` 04:29:37 → 04:29:55 |
| P-261 修复后 B 站探针：所有 monitor 出现 `monitor_inputs:<name> source=builder`；`OutputVolatilityMonitor` 通过（std=0.9963）；下一失败为 `ShapeDriftFrechetMonitor._to_numpy` 缺失 | 站上 `/home/scott-lau/arc-p261-monitor-test` 探针输出 |

## 2. 关键事实

1. 原失败不是 monitor 算法错误，而是 builder 契约从未被正确调用；修复后 `OutputVolatilityMonitor` 立即从 empty 变为有效分布（n=1000，std=0.9963）。
2. 多个模块各有一个 builder，必须让「monitor 所属模块」的值最后合并，否则 config.py 的零填充会覆盖派生值。
3. `_module_file` 带 `.py` 后缀，与 `modules` 的 stem 键不一致，导致优先级判断失效。
4. builder 返回的字典既可能被 hook 当关键字参数接收，也可能需要并入 dataset 走位置参数；必须按 hook 签名选择。
5. 修复后新失败 `ShapeDriftFrechetMonitor._to_numpy` 是生成代码缺少辅助方法，属模型质量，不是 monitor 输入契约。
6. 探针修复轮未触发的可见性缺口需要诊断日志，否则现场只能看到 18s 快速失败。

## 3. 非目标

- 不修复 `ShapeDriftFrechetMonitor._to_numpy` 缺失或任何 monitor 算法/数值正确性。
- 不改变 monitor 白名单、失败层分类或 exit_class。
- 不重跑完整 B 站 Stage 10-12（本批只做定向探针验证）。

## 4. 验收

| ID | 判据 |
|---|---|
| A-1 | 探针按签名调用 `build_monitor_inputs`：优先 `(dataset, config=None)`，兼容 `(config, dataset)` 与三参形式 |
| A-2 | builder 结果同时用于 `fit_calibration` 与 `score`；hook 接受关键字时传子集，否则并入 dataset 走位置参数 |
| A-3 | 多 builder 合并时 monitor 所属模块最后覆盖；`_module_file` 的 `.py` 后缀与 stem 正确匹配 |
| A-4 | 生成提示要求 builder 覆盖所有 hook 键、缺键从 `X` 派生、`score()` 非空且非常数 |
| A-5 | 探针修复提示在 monitor 空数组时给出 builder/派生键说明；跳过修复时有诊断日志 |
| A-6 | B 站定向探针出现 `monitor_inputs:* source=builder`，`OutputVolatilityMonitor` 通过 |
| A-7 | 定向与 Stage 10/executor 回归全绿 |

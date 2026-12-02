---
id: arc-stage10-monitor-constructor-names-RESEARCH
type: design
version: 1.0
status: verified
date: 2026-12-03
depends: [arc-stage10-monitor-constructor-IMPLEMENTATION]
upstream: arc-stage10-monitor-constructor-IMPLEMENTATION
---

# 调研：Stage 10 monitor 构造参数名映射（P-265）

## 1. 现状

| 事实 | 证据 |
|---|---|
| P-264 复跑（b15）Stage 10 失败，耗时 8,523.0s，`exit_class=probe_contract` | 站上 `stage-10/stage_health.json` |
| 本轮 alignment pass（aligned）、metric_scan pass（0 findings）、smoke pass | 站上 `stage-10/gate_report.json` |
| 探针通过 import/data/dataset_shape/train；`ExternalVolatilityMonitor` 通过且 `monitor_inputs` 来自 builder | 站上 `stage-10/integration_probe.json` |
| 下一失败：`OutputPredictionErrorMonitor: AttributeError: '_ProbeConfig' object has no attribute 'compute_error'` | 同上 |
| 生成侧基类为 `BaseDriftMonitor.__init__(model, config)`——model 在前、config 在后 | 站上 `experiment/monitors.py` L160 |
| P-264 的候选 `(config, ds)` 正好绑定两参构造，导致 `self.model = _ProbeConfig`、`self.config = dataset` | [integration_probe.py](../../researchclaw/pipeline/integration_probe.py#L521) 旧实现 |
| `ExternalVolatilityMonitor` 未使用 `compute_error`，绑错也“通过”，说明位置候选不可靠 | 站上 `experiment/monitors.py` L291-299 |
| 用 b15 真实 experiment 本地复验 P-265：6 个 monitor 通过，下一失败为 `ControlAdjustedAdjointMonitor.score() is constant (std=0)` | 本地 `run_probe` 输出 |

## 2. 关键事实

1. 构造参数顺序并非统一：`DriftMonitor(config, model, dataset)` 与 `BaseDriftMonitor(model, config)` 同时存在。
2. 仅按位置尝试会把 config/dataset 填进 model/config 槽位，错误直到 `fit_calibration` 才暴露。
3. 按参数名映射（config/model/dataset）可以同时覆盖两种顺序；位置候选只作为兜底。
4. 本次失败是绑定错误，不是生成 monitor 算法本身；修正后同一份 b15 产物可连续通过 6 个 monitor。
5. 下一失败 `ControlAdjustedAdjointMonitor.score()` 常数属于生成代码/控制变量问题，另行立项。

## 3. 非目标

- 不修改生成侧 monitor 基类或构造契约。
- 不处理 `score()` 常数/非有限值语义。
- 不在本批重跑完整 Stage 10-12（合并部署后另行执行）。

## 4. 验收

| ID | 判据 |
|---|---|
| A-1 | 构造优先按参数名映射 config/model/dataset，`sig.bind(**kwargs)` 通过后调用 |
| A-2 | `(model, config)` 顺序的 monitor 收到正确 model 与 config |
| A-3 | `(config, model, dataset)` 顺序仍正确 |
| A-4 | 无法命名的参数回退位置候选，形状不符仍报真实签名 |
| A-5 | b15 真实 experiment 的 `OutputPredictionErrorMonitor` 可完成 fit/score |
| A-6 | 定向与相关回归全绿 |

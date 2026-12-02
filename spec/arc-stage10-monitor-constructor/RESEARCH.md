---
id: arc-stage10-monitor-constructor-RESEARCH
type: design
version: 1.0
status: verified
date: 2026-12-02
depends: [arc-stage10-entrypoint-silent-handler-IMPLEMENTATION]
upstream: arc-stage10-entrypoint-silent-handler-IMPLEMENTATION
---

# 调研：Stage 10 monitor 构造参数契约（P-264）

## 1. 现状

| 事实 | 证据 |
|---|---|
| P-263 复跑（b14）Stage 10 失败，耗时 11,694.1s，`exit_class=probe_contract` | 站上 `stage-10/stage_health.json` |
| 探针已通过 `import_modules`、`data:get_dataset`、`dataset_shape`、`train:train_model`，在第一个 monitor 构造处失败 | 站上 `stage-10/integration_probe.json` |
| 失败：`FrechetAdjointStateMonitor must accept (config), not (window): __init__() missing 2 required positional arguments: 'model' and 'dataset'` | `gate_report.json` 与 probe steps |
| 生成侧 monitor 统一继承 `DriftMonitor(config, model, dataset)` | 站上 `experiment/monitors.py` L435；`adjoint_monitors.py` L203 |
| 探针只调用 `cls(config)`，并用 `_constructor_accepts_config` 生成误导性的 "(window)" 文案 | [integration_probe.py](../../researchclaw/pipeline/integration_probe.py#L517) 旧实现 |
| 该 monitor 的 `fit_calibration()` / `score()` 均无参数，P-261 hook 调度可处理 | 站上 `experiment/adjoint_monitors.py` |
| 本轮 `metric_scan` pass（0 findings）、smoke pass；P-262 数据入口完整性通过 | `gate_report.json` |

## 2. 关键事实

1. 失败点已从指标扫描门推进到 monitor 构造，说明 P-262/P-263 的修复均已生效。
2. 构造函数契约是 `(config, model, dataset)`，但探针只支持 `(config)`；两者脱节导致合法代码被误判。
3. 旧错误文案把"必需 3 个参数"误报成 "(window)"，会误导修复提示。
4. 构造成功后 `fit_calibration`/`score` 必须继续运行；构造内部异常应保留自身错误文本（P-244 H-8）。
5. 用 b14 真实 experiment 在本地复验：仅替换新探针即可构造 monitor 并进入 score，下一失败为 `score() returned non-finite values`（新契约，另行处理）。

## 3. 非目标

- 不修改生成侧 monitor 基类或构造契约。
- 不修改 `fit_calibration`/`score` 的 hook 调度（P-261）。
- 不处理 `score()` 非有限值/`-inf` 哨兵的 test split 语义（下一问题）。
- 不在本批重跑完整 Stage 10-12（合并部署后另行执行）。

## 4. 验收

| ID | 判据 |
|---|---|
| A-1 | monitor 构造按签名绑定：优先 `(config, model, dataset)`，兼容 `(config, dataset)`、`(config, model)`、`(config)` |
| A-2 | 无法绑定任何候选时报告构造契约错误，含类名与真实签名 |
| A-3 | 绑定成功但构造内部抛错时保留自身错误文本，不误报契约 |
| A-4 | `(config)` 旧式 monitor 仍可运行 |
| A-5 | 真实 b14 `FrechetAdjointStateMonitor` 可构造并进入 `fit_calibration`/`score` |
| A-6 | 定向与相关回归全绿 |

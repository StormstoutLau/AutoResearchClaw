---
id: arc-stage10-entrypoint-execution-probe-RESEARCH
type: design
version: 1.0
status: verified
date: 2026-12-03
depends: [arc-stage12-degenerate-metric-guard-IMPLEMENTATION]
upstream: arc-stage12-degenerate-metric-guard-IMPLEMENTATION
---

# 调研：Stage 10 probe 未覆盖入口组合调用（P-271）

## 1. 现场事实（B 站 b18r3）

| 事实 | 证据 |
|---|---|
| P-270 部署后 Stage 12 按预期失败：`metric_degenerate: all 3 conditions produced 0.5` | 站上 `stage-12/{stage_health,gate_report}.json` |
| 当前交付的 monitor 真实签名为 `fit_calibration(self, model, dataset)`、`score(self, model, dataset)` | 站上 `stage-12/runs/sandbox/_project_1/monitors.py` |
| 运行期 stderr：`train_model() takes 2 positional arguments but 3 were given`、`fit_calibration`/`score` 索引错误 | 站上 `stage-12/runs/run-1.json` |
| Stage 10 probe 的每一步都通过：import、get_dataset、dataset_shape、train_model、4 个 monitor 单独调用 | 站上 `stage-10/integration_probe.json` |

## 2. 代码根因

| 事实 | 证据 |
|---|---|
| probe 明确“只直接调用生成的模块，从不运行 main.py” | [integration_probe.py](../../researchclaw/pipeline/integration_probe.py#L1) |
| 每个 monitor 单独用签名协商调用，能绕开 main.py 的真实组合调用 | [integration_probe.py](../../researchclaw/pipeline/integration_probe.py#L641) |
| main.py 用 `try_call` 包裹调用；参数不匹配时只写 `WARN:` 并回退到 0.5，进程仍返回 0 | 站上 `run-1.json` |
| 因此“单函数都过、组合调用全错”的缺口只能到 Stage 12 才暴露 | 站上 gate 记录 |

## 3. 影响

1. Stage 10 通过但入口不可用，浪费一次完整 Stage 10（约 64 分钟）。
2. 回退是静默的：只有 stderr，stdout 仍是“成功”。
3. 同类问题适用于任何“模块函数正确、调用组合错误”的生成结果。

## 4. 结论

Stage 10 probe 必须在逐项检查之后实际运行一次 `main.py`，并对非零退出或 `WARN: train_model/fit_calibration/score` 回退标记判硬失败；超时不算失败（Stage 12 预算更大）。

## 5. 非目标

- 不修改生成侧 `try_call` 回退策略与提示词。
- 不修改 Stage 12 的退化指标门（P-270）。
- 不在本批重跑完整 Stage 10-12。

## 6. 验收

| ID | 判据 |
|---|---|
| A-1 | probe 在逐项检查后运行 `main.py` 一次 |
| A-2 | 非零退出 → `failed_step=entrypoint` 硬失败 |
| A-3 | 出现 `WARN: train_model:` / `WARN: fit_calibration:` / `WARN: score:` → 硬失败 |
| A-4 | 超时不判失败，记录 note |
| A-5 | `main.py` 缺失时跳过该步，不误杀 |
| A-6 | 干净入口（无告警、退出 0）仍通过 |
| A-7 | 定向与相关回归全绿 |

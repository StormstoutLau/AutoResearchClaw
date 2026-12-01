---
id: arc-stage10-probe-layers-CHECKLIST
type: design
version: 1.1
status: accepted
date: 2026-12-01
depends: [arc-stage10-probe-layers-IMPLEMENTATION]
upstream: arc-stage10-probe-layers-IMPLEMENTATION
---

# 检查表：Stage 10 Probe 三层（P-250 / W4）

## 1. 行为核验

| ID | 检查项 | 判据 | 结果 |
|---|---|---|---|
| C-1 | 三态字段 | `ProbeResult.layer/code` 存在；v2 失败分类带 code | ✅ |
| C-2 | 可选依赖 | 白名单内 `ModuleNotFoundError` → soft；白名单外 → hard | ✅ |
| C-3 | 首次常数 | 首次常数 → `soft_warn/monitor_constant_first` | ✅ |
| C-4 | 连续常数 | 同一 probe run 内重采样一次，第二次仍常数 → `hard_fail/monitor_constant_2`；外层不跨 run 重跑 | ✅ |
| C-5 | 语义不匹配 | KeyError/IndexError/ValueError + shape/window/key → unknown；builder 失配 → unknown | ✅ |
| C-6 | 输入协商 | `build_monitor_inputs` 返回 dict 时 `score(**inputs)`；否则回退 | ✅ |
| C-7 | 调用层 | 只有 hard 修复/FAILED；soft/unknown 记 warn 继续 | ✅ |
| C-8 | v1 兼容 | 既有 24 例探针测试不变；v1 不触发常数重试 | ✅ |
| C-9 | 报告字段 | `integration_probe.json` 含 layer/code | ✅ |
| C-10 | 配置 | 默认 v1；v2 生效；非法值回落 v1 | ✅ |
| C-11 | 定向测试 | 11 passed（探针合 35 passed） | ✅ |
| C-12 | 受影响回归 | 125 passed | ✅ |

## 2. 门禁

| 门禁 | 结果 |
|---|---|
| dc_validator | 0 违规（四文档） |
| step-gate | 5/5 |
| verify-anchor | 全真实（0 硬性） |
| backflow-audit | 0 待回写 |
| step_enforce | 通过（batch，digest_bound=1） |
| console_gen | 一致 |
| repo_stats | 一致（`--write` 后） |
| pre-commit | 全绿 |

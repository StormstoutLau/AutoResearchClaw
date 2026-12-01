---
id: arc-stage10-grant-metric-residual-RESEARCH
type: design
version: 1.0
status: verified
date: 2026-12-01
depends: [arc-p253-leftover-registry-REGISTRY, arc-stage10-run-frame-IMPLEMENTATION, arc-stage10-gate-order-metric-IMPLEMENTATION]
upstream: arc-p253-leftover-registry-REGISTRY
---

# 调研：Grant 内容哈希与 W2 残项（P-256 / R-253c + R-253d）

> **上游**：P-253 [REGISTRY §1](../arc-p253-leftover-registry/REGISTRY.md) 的 R-253c 与 R-253d；D-W6-5 见 [P-248 DESIGN §5](../arc-stage10-remediation-w3-w6/DESIGN.md)；W2 残项见 [P-247 DESIGN §7](../arc-stage10-gate-order-metric/DESIGN.md)。

## 1. 现状

| 事实 | 证据 |
|---|---|
| Stage 10 交付文件经 `safe_join(...).write_text` 直接落盘，无允许路径/内容哈希记录 | [\_code_generation.py](../../researchclaw/pipeline/stage_impls/_code_generation.py) 交付循环与 5 处修复循环 |
| `run_frame.json` 已有 artifacts sha256，但写路径本身未绑定内容 | [frame.py](../../researchclaw/runtime/frame.py) `fold` |
| `validate_metrics` 已校验 finite/n_eval/fallback-zero/baseline，但**没有 canary**；零指标+零 baseline 直接 warn 放行 | [metric_contract.py](../../researchclaw/pipeline/metric_contract.py#L73) |
| `evaluate_stage10_evidence` 只做 `METRIC_DEF` 名称一致性，不调用 `validate_metrics` | [codegen_evidence.py](../../researchclaw/pipeline/codegen_evidence.py#L650) |
| main.py 生成提示只要求 `METRIC_DEF` 与最终值，无 `METRICS_JSON`；生成侧无 `build_monitor_inputs` 提示 | [entrypoint_contract.py](../../researchclaw/pipeline/entrypoint_contract.py#L171)；[shared.py](../../researchclaw/prompts/shared.py#L1064) |
| Stage 11 只产出 schedule；Stage 12 只从单一路径取指标，未与 plan 期望或第二解析路径对照 | [\_execution.py](../../researchclaw/pipeline/stage_impls/_execution.py#L57) / L596-L858 |

## 2. 关键事实

1. P-251/P-252 已提供 `next_attempt_number`、`record_gate(attempt=)`、frame 与 event log；Grant 可复用 stage 目录与 attempt，不新建状态机。
2. 修复循环会合法改写同一文件，因此 Grant 必须按批次刷新（写前记录），而不是一次冻结；真正要拒绝的是越界路径与未记录内容。
3. `results.json` 可能有 `metrics` 嵌套或平铺两种形态；`_parse_metrics_from_stdout` 可作为第二解析路径。
4. `exp_plan.yaml` 已声明 metric/baseline/canary/conditions，可作为 Stage 11 的独立期望源。
5. 现有测试 `test_legal_zero_with_zero_baseline_passes` 与 D-8 的「canary 非 0」不一致，需随本批更新。

## 3. 非目标

- 不执行 B 站 R1/R3/R4/R9 演练（R-253b / P-255，依赖部署环境）。
- 不切换 `stage10_metric_contract` 默认值，不改变 P-247 的失败语义。
- 不把 Grant 做成通用 VFS；仅覆盖 Stage 10 交付批次的内容与路径。

## 4. 验收

| ID | 判据 |
|---|---|
| A-1 | 写前生成 `write_grant.json`（允许路径 + sha256）；越界路径或哈希不符拒绝写入并记 `grant_denied.jsonl` |
| A-2 | 阶段末 `verify_grant` 可检出缺失/篡改，gate `grant` 记录 pass/warn |
| A-3 | main.py 提示含 `METRICS_JSON` 五字段与 `build_monitor_inputs` 提示 |
| A-4 | `validate_metrics` 对零指标+零 baseline 要求非零 canary；缺失/为零均拒绝；条件数与 plan 不一致拒绝 |
| A-5 | Stage 11 写 `metric_expectation.json`；Stage 12 使用其 baseline/canary/conditions，并与 stdout 第二解析路径复算对比 |
| A-6 | `evaluate_stage10_evidence` 在提供 metrics 时接入 `validate_metrics`；无 metrics 保持原行为 |
| A-7 | 定向与 Stage 10/executor 回归全绿 |

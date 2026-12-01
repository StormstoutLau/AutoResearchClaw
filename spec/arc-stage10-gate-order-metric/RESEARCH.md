---
id: arc-stage10-gate-order-metric-RESEARCH
type: design
version: 1.0
status: verified
date: 2026-12-01
depends: [arc-stage10-failure-modes-DESIGN]
upstream: arc-stage10-failure-modes-DESIGN
---

# 调研：Stage 10 门顺序与指标契约实施（P-247）

> **上游**：P-246 [RESEARCH](../arc-stage10-failure-modes/RESEARCH.md) §6/§7 与 [DESIGN §7](../arc-stage10-failure-modes/DESIGN.md) 的 W1/W2。用户裁决「按 W1 和 W2 优先级开始实施修复方案」。
> **性质**：T1 实施批，含生产代码、测试、开关与文档。

## 1. 问题（均有仓内锚点）

| ID | 失效链 | 证据 |
|---|---|---|
| B1 | v3 中 alignment 判官先失败，probe/metric 门未执行，executor 随后整阶段重试 | P-246 RESEARCH §6；[executor.py](../../researchclaw/pipeline/executor.py#L614-L637) `_call_with_retries` |
| B4 | 指标门只校验 `METRIC_DEF` 名称；`_try` 吞异常返回 0.0 仍可全绿 | P-246 RESEARCH §5.3；[codegen_evidence.py](../../researchclaw/pipeline/codegen_evidence.py) `check_metric_consistency` |
| B6 | 当前 `_execute_code_generation` 的 alignment 块位于 probe 之前 | [_code_generation.py](../../researchclaw/pipeline/stage_impls/_code_generation.py#L3034) vs [probe](../../researchclaw/pipeline/stage_impls/_code_generation.py#L3171) |
| B7 | Stage 12 只有「零指标+失败/超时/过快」硬守卫，正常完成但指标缺失/非有限/fallback 0 不拦 | [_execution.py](../../researchclaw/pipeline/stage_impls/_execution.py#L739-L804) |

## 2. 关键事实

1. `StageResult` 是 frozen dataclass；新增 `exit_class: str | None = None` 不改变其他阶段的构造与行为。
2. `_call_with_retries` 是唯一的整阶段重试入口；`should_retry(None)` 返回 True，保留历史「失败即重试」。
3. sandbox/docker 的 `result.metrics` 来自 stdout 解析（[sandbox.py](../../researchclaw/experiment/sandbox.py) `parse_metrics`），因此 Stage 12 运行期来源记为 `stdout_parsed`；`results.json` 可提供 `n_eval`/`baseline`。
4. 静态扫描无法区分「真实 0」与「异常吞掉后返回 0」；值级判定必须在 Stage 12 真正产出指标后执行。
5. 合法 0 规则：`minimize` 的 0 放行；`higher/maximize` 的 0 需 baseline 也为 0；`source=fallback` 的 0 一律拒绝。

## 3. 非目标

- 不实现 W3（alignment 校准）、W4（probe 三层）、W5（boot/lease/orphan）、W6（Frame/证据链）。
- 不新增 `METRICS_JSON` 生成侧提示；canary 数据与非退化校验留待后续批次。
- 不重放 B 站 v3 产物、不重新部署；E5 以定向测试与代码路径核验替代现场重放。

## 4. 验收（本批）

| ID | 判据 |
|---|---|
| A-1 | 默认开启时 alignment 持久失配只记 `warn` + `alignment_quality`，阶段继续执行 probe/metric；不整阶段重试 |
| A-2 | `gate_report.json` 覆盖 alignment/metric_scan/smoke/probe/entrypoint/evidence；Stage 12 增 metric_contract |
| A-3 | executor 仅对 `infra/server/capacity` 重试；`exit_class=None` 保持历史行为 |
| A-4 | `validate_metrics` 拒绝 missing/non-finite/n_eval<=0/fallback-zero/higher-zero-unverified/not-better-than-baseline |
| A-5 | 合法 0 放行：`minimize` 0，或 `higher` 0 且 baseline=0 |
| A-6 | 静态扫描：宽泛 `except` 的 `pass` 与 `return 0/0.0/None` 为 fail；窄类型 `pass` 为 warn |
| A-7 | 开关 `stage10_gate_order_v2` / `stage10_metric_contract` 默认开启；关闭后分别恢复旧 alignment 重试与 warn-only 指标契约 |

## 5. 复现

```text
pytest tests/test_stage10_gates.py tests/test_metric_contract.py tests/test_metric_scan.py -q
pytest tests/test_fabrication_guards.py -q
```

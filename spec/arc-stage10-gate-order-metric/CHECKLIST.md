---
id: arc-stage10-gate-order-metric-CHECKLIST
type: design
version: 1.0
status: accepted
date: 2026-12-01
depends: [arc-stage10-gate-order-metric-IMPLEMENTATION]
upstream: arc-stage10-gate-order-metric-IMPLEMENTATION
---

# 检查表：Stage 10 门顺序与指标契约（P-247）

## 1. 行为核验

| ID | 检查项 | 判据 | 结果 |
|---|---|---|---|
| C-1 | alignment 软 gate | 默认开启时持久失配只记 `warn` + `alignment_quality`，阶段不 FAILED | ✅ |
| C-2 | 硬证据先行 | alignment 软 gate 后仍执行 metric_scan/smoke/probe/entrypoint/evidence | ✅ |
| C-3 | 失败分级 | `should_retry` 仅放行 `infra/server/capacity`；四类 quality/contract 失败不重试 | ✅ |
| C-4 | 回滚开关 | `stage10_gate_order_v2=False` 时 alignment 恢复 FAILED 且不设 exit_class（旧重试） | ✅ |
| C-5 | gate report | `record_gate` 原子追加；空/损坏报告读取为空；anchors/extra 保留 | ✅ |
| C-6 | E4 三例拒绝 | 宽泛 `except` 的 `pass`、`return 0.0`、`return None` 均 hard fail | ✅ |
| C-7 | 窄类型 pass | `except ImportError: pass` 仅 warn，不阻断 | ✅ |
| C-8 | 运行期契约 | missing/non-finite/n_eval<=0/fallback-zero/higher-zero-unverified/not-better-than-baseline 均拒绝 | ✅ |
| C-9 | 合法 0 放行 | `minimize` 0 与 `higher` 0 + baseline 0 均 ok | ✅ |
| C-10 | Stage 12 接线 | 零指标（higher）返回 FAILED + `metric_invalid` 并写 `metric_contract.json`；合法 0 DONE | ✅ |
| C-11 | 定向测试 | 73 passed（gate/contract/scan/config/fabrication） | ✅ |
| C-12 | 受影响回归 | Stage 10/executor 六套 367 passed | ✅ |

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

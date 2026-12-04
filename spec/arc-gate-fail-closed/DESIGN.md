---
id: arc-gate-fail-closed-DESIGN
type: design
version: 1.1
status: in-review
date: 2026-12-04
depends: [arc-gate-fail-closed-RESEARCH]
upstream: arc-gate-fail-closed-RESEARCH
---

# 设计：门禁 fail-closed 加固（P-278）

## 1. 总原则

- 完整性门禁默认 fail-closed：输入缺失、声明流为空、证据不足都按失败处理。
- 所有失败必须显式、可机读、可回滚；不允许“清洗后静默放行”。
- 保留显式逃生开关（`warn` / `sanitize` / `optional`），但默认值不启用。
- 不改 P-275 的正文级警告语义，也不改 P-277 的只读审计语义。

## 2. P-278 决策

| ID | 决策 |
|---|---|
| D-278-1 | Claim stream fail-closed：Stage 20 读到缺失/空 `claims.jsonl` → FAILED `E20_CLAIM_STREAM_MISSING`；Stage 23 无 Stage 20 决策 → FAILED `E23_CLAIM_STREAM_MISSING`；仅 `claims.policy=optional` 时降级为 `skipped` 记录 |
| D-278-2 | 引用完整性：新增 `citation_verify.policy=block / warn`（默认 `block`）；`hallucinated>0` 或 `integrity_score<0.8` → FAILED `E23_HALLUCINATED_CITATION`；删除/标注与 verified bib 仍落盘 |
| D-278-3 | 反造假：新增 `paper_verification.policy=block / sanitize`（默认 `block`）；Stage 22 `verify_paper` 判 `REJECT` → FAILED `E22_FABRICATION_REJECT`；`sanitize` 保留现有替换行为 |
| D-278-4 | 统计有效性：Stage 14 输出 `statistics_validity`（`min_seeds`、`zero_variance`、`identical_conditions`、`degraded`）；Stage 15/20 消费；`analysis.strict_stats=true` 时 Stage 14 FAILED `E14_STATISTICS_INVALID` |
| D-278-5 | 可观测与测试：每条 fail-closed 路径写 `gate_report.json`（含 `exit_class` 与锚点）；新增空流/缺失/损坏/幻觉/REJECT/strict 六类回归测试 |

## 3. 兼容与迁移

| 开关 | 默认 | 旧行为恢复值 |
|---|---|---|
| `claims.policy` | `required` | `optional` |
| `citation_verify.policy` | `block` | `warn` |
| `paper_verification.policy` | `block` | `sanitize` |
| `analysis.strict_stats` | `false` | — |

- 历史 run 不重跑、不回溯判红；只影响新执行。
- 所有失败写 `stage-NN/stage_health.json` 与 `gate_report.json`，便于定位。

## 4. 非目标

- 不新增网络/外部依赖。
- 不把 P-277 的 `audit lineage` 接入硬门禁。
- 不处理论文正文断言抽取与 AR 复用（P-275）。

## 5. 实施结果

D-278-1..5 已全部落地：`stage_hooks` 增加 claim stream 缺失判定与
`write_gate_report`；Stage 20/23 接入 `claims.policy`；Stage 22 接入
`paper_verification.policy`；Stage 23 接入 `citation_verify.policy`；
Stage 14 输出 `statistics_validity` 并支持 `analysis.strict_stats`。
默认值均为阻断，旧行为由 `optional` / `warn` / `sanitize` 显式恢复。

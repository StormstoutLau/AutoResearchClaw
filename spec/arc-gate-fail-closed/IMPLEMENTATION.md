---
id: arc-gate-fail-closed-IMPLEMENTATION
type: design
version: 1.0
status: in-review
date: 2026-12-04
depends: [arc-gate-fail-closed-DESIGN]
upstream: arc-gate-fail-closed-DESIGN
---

# 实施计划：门禁 fail-closed 加固（登记批，未实施）

> 本文件只登记计划，**没有代码改动、没有测试结果**。

## 1. 计划改动

| 文件 | 计划内容 |
|---|---|
| `researchclaw/evidence/stage_hooks.py` | Claim stream 存在性/非空检查；`E20_CLAIM_STREAM_MISSING`、`E23_CLAIM_STREAM_MISSING`；`optional` 时写 `skipped` |
| `researchclaw/pipeline/stage_impls/_review_publish.py` | Stage 22 `paper_verification.policy`；Stage 23 `citation_verify.policy`；失败前落盘报告与 verified 产物 |
| `researchclaw/config.py` | 新增 `claims.policy`、`citation_verify.policy`、`paper_verification.policy`、`analysis.strict_stats` 与阈值 |
| `researchclaw/pipeline/stage_impls/_analysis.py` | 输出 `statistics_validity`；strict 模式下 `E14_STATISTICS_INVALID` |
| `tests/test_gate_fail_closed.py` | 空/缺失 claim stream、幻觉引用、REJECT block/sanitize、strict/warn 统计、optional 逃生 |
| `spec/arc-gate-fail-closed/CHECKLIST.md` | 实施后回填验收结果 |

## 2. 实施顺序

1. 配置字段与默认值（先不改变行为，只加读取）。
2. Claim stream fail-closed（Stage 20/23）。
3. 引用与反造假策略（Stage 22/23）。
4. 统计有效性信号（Stage 14/15/20）。
5. 回归测试与文档回填。

## 3. 边界

- 本批未开始，PROGRESS 状态为 `planned`。
- 不修改 Stage 18/19 评审与修订语义。
- 不实现 P-275 的正文断言表，也不实现 P-277 的 lineage 命令。

---
id: arc-gate-fail-closed-IMPLEMENTATION
type: design
version: 1.1
status: in-review
date: 2026-12-04
depends: [arc-gate-fail-closed-DESIGN]
upstream: arc-gate-fail-closed-DESIGN
---

# 实施计划：门禁 fail-closed 加固（P-278 已实施）

> P-278 已按 DESIGN D-278-1..5 实施并收口。

## 1. 改动

| 文件 | 内容 |
|---|---|
| `researchclaw/evidence/stage_hooks.py` | `run_stage20_gate(policy=...)` 空/缺失 claim stream 阻断；`run_stage23_consistency(policy=...)` 无 Stage 20 决策阻断；`write_gate_report` 统一写 `gate_report.json` |
| `researchclaw/pipeline/stage_impls/_review_publish.py` | Stage 20 `E20_CLAIM_STREAM_MISSING`；Stage 23 `E23_CLAIM_STREAM_MISSING`；Stage 23 `E23_HALLUCINATED_CITATION`；Stage 22 `E22_FABRICATION_REJECT` |
| `researchclaw/config.py` | 新增 `ClaimsConfig`、`CitationVerifyConfig`、`PaperVerificationConfig`、`AnalysisConfig` 与策略校验 |
| `researchclaw/pipeline/stage_impls/_analysis.py` | `experiment_summary.json.statistics_validity`；strict 模式 `E14_STATISTICS_INVALID` |
| `tests/test_gate_fail_closed.py` | 9 个回归用例（见 §2） |

## 2. 实施结果

1. **Claim stream**：Stage 20 在 `claims.jsonl` 缺失或为空时默认 `block`，
   写 `E20_CLAIM_STREAM_MISSING`；`claims.policy=optional` 时写
   `claim_stream_missing=true` 与 `skipped=true`。Stage 23 无 Stage 20
   决策时写 `E23_CLAIM_STREAM_MISSING`，optional 时保持 `skipped`。
2. **引用完整性**：Stage 23 在 `hallucinated>0` 或
   `integrity_score<min_integrity_score`（默认 0.8）时默认阻断，错误码
   `E23_HALLUCINATED_CITATION`；`citation_verify.policy=warn` 恢复旧行为。
   `references_verified.bib` 与 `paper_final_verified.md` 在失败前已落盘。
3. **反造假**：Stage 22 `verify_paper` 返回 `REJECT` 时默认阻断
   `E22_FABRICATION_REJECT`；`paper_verification.policy=sanitize` 保留
   原有 `---` 替换行为。
4. **统计有效性**：Stage 14 输出 `statistics_validity`
   （`min_seeds`/`zero_variance`/`identical_conditions`/`degraded`），
   `analysis.strict_stats=true` 且 `degraded` 时阻断
   `E14_STATISTICS_INVALID`。
5. **可观测**：上述失败路径均写 `stage-NN/gate_report.json`，含
   `exit_class=fail_closed`、错误码与产物锚点。

## 3. 边界

- PROGRESS 状态更新为 `done`。
- 不修改 Stage 18/19 评审与修订语义。
- 不实现 P-275 的正文断言表，也不实现 P-277 的 lineage 命令。
- 历史 run 不重跑、不回溯判红。

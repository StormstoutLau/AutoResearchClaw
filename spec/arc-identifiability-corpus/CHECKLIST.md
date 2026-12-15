---
id: arc-identifiability-corpus-CHECKLIST
type: design
version: 1.0
status: accepted
date: 2026-12-16
depends: [arc-identifiability-corpus-IMPLEMENTATION]
upstream: arc-identifiability-corpus-IMPLEMENTATION
---

# 验收清单：不可识别语料 16 例

> **Spec 步骤**：T1。逐项绑定 E1 证据。

## 1. 规格验收

| # | 验收项 | 证据 | 结论 |
|---|---|---|---|
| C-1 | 16 例，6 族 | `corpus.json`；自检输出 `cases=16 families=6` | ✅ |
| C-2 | 11 正 + 5 负（含 `clean`） | `test_corpus_matches_findings_spec_counts` | ✅ |
| C-3 | 每族声明的主码均在 10 条封闭集内 | `test_corpus_declares_every_family_code` | ✅ |
| C-4 | 每例齐备 id / family / polarity / expected_codes / plan / design | 自检 C-6；`test_missing_field_is_reported` | ✅ |
| C-5 | 正例 expected_codes 非空 | 自检 C-5；`test_positive_case_without_codes_is_reported` | ✅ |
| C-6 | 负例 expected_codes 为空 | 自检 C-5；`test_negative_case_with_codes_is_reported` | ✅ |
| C-7 | 未登记码被判红 | 自检 C-4；`test_unknown_code_is_reported` | ✅ |
| C-8 | 计数漂移被判红 | 自检 C-2；`test_count_drift_is_reported` | ✅ |
| C-9 | 族极性漂移被判红 | 自检 C-3；`test_family_polarity_drift_is_reported` | ✅ |
| C-10 | 形态偏离已显式登记 | `corpus.json` `mapping_note`；[RESEARCH §3](RESEARCH.md) | ✅ |

## 2. 测试与运行

| 项 | 读数 |
|---|---|
| 自检器 CLI | `cases=16 positive=11 negative=5 families=6 violations=0`，exit 0 |
| 定向测试 | 9 passed（0.14 s） |
| 依赖 | 零新增第三方依赖 |

## 3. 未覆盖与后续

| # | 事项 | 处置 |
|---|---|---|
| O-1 | 无 identifiability 校验器消费 `expected_codes` | 属 B-42 实施批；本批只交付规格与输入 |
| O-2 | 未做 §12.3 第 2/3 步（混淆矩阵、kill criteria 标定） | 依赖 O-1 |
| O-3 | 未展开为 `gate_replay` 目录形态 | 需要真实 `files/` 时按 `id` 展开；偏离已在 `mapping_note` 登记 |
| O-4 | 自检器未接入 pre-commit hook | 有意：由测试调用即可；接 hook 会增加每次提交成本，且语料变更频率低 |
| O-5 | `hyperparam-drift` 族无独立负例 | 对齐场景由 `clean` 覆盖（其 `hyperparams` 已对齐），符合 findings 的 4 负 + 1 clean 分布 |

## 4. 回退确认

删除 `corpus.json` / `identifiability_corpus_check.py` / `test_p360_identifiability_corpus.py` 即可回退；无运行时引用。

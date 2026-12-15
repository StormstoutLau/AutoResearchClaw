---
id: arc-identifiability-onsite-fixes-IMPLEMENTATION
type: design
version: 1.0
status: verified
date: 2026-12-16
depends: [arc-identifiability-onsite-fixes-DESIGN]
upstream: arc-identifiability-onsite-fixes-DESIGN
---

# 实施：两个文件 + 三处判据

> **Spec 步骤**：T1。改动集中在 Stage 09 的判据与 Stage 14 的读数，无结构性重构。

## 1. 改动清单

| # | 文件 | 改动 |
|---|---|---|
| 1 | [_experiment_design.py](../../researchclaw/pipeline/stage_impls/_experiment_design.py) | 新增 `_ground_truth_blocks()` / `_ground_truth_defined()`：真值可写在顶层或 `datasets[].ground_truth`；顶层仍要求 `definition`，嵌套只要求任一非空条目 |
| 2 | 同上 | `identifiability_gaps()`：真值缺失只报 `ground_truth.definition`；`ambiguity_rule` 移入可补救集合 |
| 3 | 同上 | 新增 `_plan_source`（`llm` / `fallback_hypotheses` / `fallback_topic`）；B 档返回 `PAUSED` + `decision=unidentifiable_design`，`plan_meta.json` 增 `next_action`；兜底 plan 写 `outcome=identifiability_not_gated` 后跳过判档 |
| 4 | [experiment_diagnosis.py](../../researchclaw/pipeline/experiment_diagnosis.py) | 新增 `_N_PRED_KEYS` / `_n_pred_entries()` / `_n_pred_from_structured()`；`_n_pred_zero_ratio()` 依次读 `records` → `structured_results` → `metrics_summary` |
| 5 | [test_p363_identifiability_gate.py](../../tests/test_p363_identifiability_gate.py) | B 档断言改 PAUSED + `plan_meta.json` 内容；真值两字段拆成「definition 不可补救 / ambiguity 可补救」两例 |
| 6 | [test_p372_onsite_identifiability_fixes.py](../../tests/test_p372_onsite_identifiability_fixes.py) | 新增 14 例：真实 plan 形态、嵌套真值、兜底留痕、`structured_results` 三种形态、`n_predictions` 别名、真实无读数仍 `None` |

## 2. 判据变化对照

| 场景 | P-363 口径 | 本批口径 |
|---|---|---|
| 真值只在 `datasets[].ground_truth` | `ground_truth.definition` 不可补救 | 视为已声明；仅缺 `ambiguity_rule` 告警 |
| 顶层有 `definition`、无 `ambiguity_rule` | 不可补救 | 告警 |
| 顶层与嵌套都没有真值 | 不可补救 | 不可补救（不变） |
| 缺 `controls.positive` / `negative` | `FAILED` + DATA(65) | `PAUSED` + `plan_meta.json` |
| BUG-12 兜底 plan | 命中 B 档（必失败） | 只留痕，不判档 |
| `n_pred` 在 `structured_results[].seed_N.n_predictions` | `None` | 比例 + 来源字符串 |
| 三者都读不到 | `None` | `None`（不变） |

## 3. 读数

| 项 | 读数 |
|---|---|
| 定向 `test_p372 + test_p363` | **30 passed**（1.12 s） |
| `test_p368 + test_p367 + test_p348 + test_stage_claim_hooks` | **119 passed**（2.63 s） |
| `test_rc_executor + test_research_plan` | **233 passed**（50.48 s） |
| 全量 | 见 CHECKLIST §2 |
| 依赖 | 零新增第三方依赖 |

## 4. 部署与回退

- **运维语义变化**：Stage 09 缺 controls 时现在是 `PAUSED`，`plan_meta.json` 的 `next_action`
  写明「补 `controls.positive/negative` 或置 `experiment.identifiability_gate=false`，然后 resume」。
- **回退**：见 DESIGN §4，逐单元独立，无数据迁移。

## 5. 未覆盖

- O-6（`code_ref` 行号）、O-5 执行面、O-8 真实人工填写：均不在本批。

---
id: arc-stage09-plan-recovery-IMPLEMENTATION
type: design
version: 1.0
status: verified
date: 2026-12-16
depends: [arc-stage09-plan-recovery-DESIGN]
upstream: arc-stage09-plan-recovery-DESIGN
---

# 实施：预算 + 严格重试 schema 补齐 + 6 例测试

> **Spec 步骤**：T1。

## 1. 改动清单

| # | 文件 | 改动 |
|---|---|---|
| 1 | [_experiment_design.py](../../researchclaw/pipeline/stage_impls/_experiment_design.py) | 新增 `_strict_yaml_retry_prompt(topic)`：要求 12 键（8 列表键 + `controls`/`ground_truth`/`metric_definition`/`power` 的形状）；重试分支改用该函数，`max_tokens` 4096 → 8192 |
| 2 | [ml.py](../../researchclaw/prompts/ml.py) | `experiment_design` prompt 声明 `max_tokens: 8192` |
| 3 | [hep.py](../../researchclaw/prompts/hep.py) | 同上（域 bank 对齐） |
| 4 | [biology.py](../../researchclaw/prompts/biology.py) | 同上（域 bank 对齐） |
| 5 | [test_p374_stage09_plan_recovery.py](../../tests/test_p374_stage09_plan_recovery.py) | 新增 6 例 |

## 2. 用例对照

| 用例 | 覆盖 |
|---|---|
| `test_experiment_design_prompt_declares_8192_budget`（3 参数化） | 三域 `PromptManager.max_tokens("experiment_design") == 8192` |
| `test_primary_stage9_call_uses_the_prompt_budget` | 真实 `_execute_experiment_design` 主调用收到 `max_tokens=8192`，DONE |
| `test_strict_retry_prompt_asks_for_the_identifiability_keys` | 重试 prompt 文本含 4 个键与 `condition_ref`/`ambiguity_rule` |
| `test_strict_retry_plan_satisfies_the_stage9_gate` | 主回复非 YAML ⇒ 重试（记录其 prompt 含 4 键且 `max_tokens=8192`）⇒ 重试 plan `identifiability_gaps == ([], [])`、Stage DONE、无 `plan_meta.json` |

## 3. 读数

| 项 | 读数 |
|---|---|
| 新文件 | **6 passed**（1.42 s） |
| 相关回归 `test_p363 + test_p372 + test_p373 + test_rc_prompts + test_hep_prompt_hygiene + test_p348 + test_stage_claim_hooks` | **135 passed**（17.32 s） |
| 依赖 | 零新增第三方依赖 |

## 4. 回退

回退上述 5 个文件即完全回退；无配置/落盘格式变更。

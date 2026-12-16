---
id: arc-stage09-plan-recovery-CHECKLIST
type: design
version: 1.0
status: accepted
date: 2026-12-16
depends: [arc-stage09-plan-recovery-IMPLEMENTATION]
upstream: arc-stage09-plan-recovery-IMPLEMENTATION
---

# 验收清单：Stage 09 计划恢复

> **Spec 步骤**：T1。逐项绑定 E1 证据。

## 1. 功能验收

| # | 验收项 | 证据 | 结论 |
|---|---|---|---|
| C-1 | 三域 `experiment_design` prompt 预算均为 8192 | `test_experiment_design_prompt_declares_8192_budget`（3 参数化） | ✅ |
| C-2 | 主调用实际拿到 `max_tokens=8192` | `test_primary_stage9_call_uses_the_prompt_budget` | ✅ |
| C-3 | 严格重试 prompt 要求 `controls` / `ground_truth` / `metric_definition` / `power` 及 `condition_ref` / `ambiguity_rule` | `test_strict_retry_prompt_asks_for_the_identifiability_keys` | ✅ |
| C-4 | 严格重试 plan 过 U-1（`identifiability_gaps == ([], [])`）且 Stage 09 DONE | `test_strict_retry_plan_satisfies_the_stage9_gate` | ✅ |
| C-5 | 重试调用 `max_tokens=8192` | 同上（断言第 2 次调用的 kwargs） | ✅ |
| C-6 | 场景复现路径：主回复非 YAML（等价于现场截断导致解析失败）→ 重试 → 过门 | `test_strict_retry_plan_satisfies_the_stage9_gate` | ✅ |

## 2. 测试与回归

| 项 | 读数 |
|---|---|
| 新文件 `test_p374_stage09_plan_recovery.py` | **6 passed**（1.42 s） |
| 相关回归（见 IMPLEMENTATION §3） | **135 passed**（17.32 s） |
| 依赖 | 零新增第三方依赖 |

## 3. 与 DESIGN 的偏差（已回写）

| # | 偏差 | 处置 |
|---|---|---|
| — | 无 | — |

## 4. 未覆盖与风险

| # | 事项 | 处置 |
|---|---|---|
| O-1 | 修复后 C 站 Stage 09→10 全闭环重跑未做 | 待部署 `arc-p374-src` 后重跑；本轮先固化单测与本地真实函数回归 |
| O-2 | 8192 预算下本地思考型模型仍可能截断 | 截断后走严格重试（schema 已完整，可过 U-1）；最坏仍 PAUSED（行为与设计一致） |
| O-3 | 其他域/自定义 prompt bank 变体若自带 `max_tokens` 覆盖 | 用户 overrides 仅覆盖其声明的键；未声明时继承 8192 |

## 5. 回退确认

回退 IMPLEMENTATION §1 的 5 个文件即完全回退。

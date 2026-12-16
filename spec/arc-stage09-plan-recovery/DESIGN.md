---
id: arc-stage09-plan-recovery-DESIGN
type: design
version: 1.0
status: verified
date: 2026-12-16
depends: [arc-stage09-plan-recovery-RESEARCH]
upstream: arc-stage09-plan-recovery-RESEARCH
---

# 设计：Stage 09 输出预算与严格重试的可识别性键

> **Spec 步骤**：T1。四处生产改动 + 一个新测试文件。

## 1. 范围

| 单元 | 内容 |
|---|---|
| R-1 主调用预算 | `experiment_design` stage prompt 在三个域 bank 显式声明 `max_tokens: 8192` |
| R-2 重试 schema | `_strict_yaml_retry_prompt(topic)` 把 `controls` / `ground_truth` / `metric_definition` / `power` 写进要求，并给出对象形状 |
| R-3 重试预算 | BUG-12 严格重试调用 `max_tokens` 4096 → 8192 |
| R-4 回归测试 | 6 例：三域预算、主调用预算传递、重试 prompt 键、重试 plan 过 U-1 门 |

## 2. 决策

### D-1 提高预算（8192）而非在主调用上加截断续写

| 方案 | 取舍 |
|---|---|
| **三域 `experiment_design` prompt 声明 `max_tokens: 8192`** | **采用**：与同文件兄弟阶段（`synthesis` 8192、`paper_outline` 8192、`paper_draft` 16384）一致；`PromptManager` 已把 `max_tokens` 作为 stage 单一真值源；无新代码路径 |
| 主调用后 `_chat_continuation` 拼接（Stage 10 `_continue_truncated` 先例） | 否：Stage 09 的失败路径已有严格重试兜底（修好 schema 后足以过门）；拼接会让 YAML 注释/围栏拼接处多一个不确定面 |
| 只改调用点 `max_tokens=sp.max_tokens or 8192` | 否：普通域阶段仍会在 `PromptManager.max_tokens()` 读到 `None`，预算声明不落到单一真值源 |

若模型在 8192 下仍被截断：落严格重试（此时 schema 完整，可产出过门 plan），属可接受降级。

### D-2 重试 prompt 与主 prompt 的可识别性要求对齐

- 主 prompt（`ml.py` L370-379）要求 `controls`（positive/negative 各含 `condition_ref` + `expected_direction`）、`ground_truth`（`definition` + `ambiguity_rule`）；`condition_ref` 必须同时出现在 `baselines`/`proposed_methods`/`ablations`。
- 重试改为同样列出这些键，并补 `metric_definition`（`name` + `tolerance`）与 `power`（`seeds`）以覆盖 U-1 的 C 档字段（避免重试 plan 留下可补救警告）；列表键与对象键分开说明形状，不要求「每个键都是字符串列表」。
- 不新增 U-1 判据；不把 `metric_definition` / `power` 升成 B 档（P-372 语义不变）。

### D-3 重试调用预算 4096 → 8192

重试 plan 与主 plan 同形（10+ 键，含嵌套对象），沿用与主调用一致的预算，避免思考型模型在重试时再次 `length` 截断。

## 3. 不做

- 不改 U-1 / U-2 / U-3 门判据与 `plan_conditions`（D-7）。
- 不改 BUG-12 fallback plan（`_plan_source != "llm"` 不判档，P-372 语义保留）。
- 不新增配置项、不新增依赖。

## 4. 回退

回退 4 个生产文件与测试文件即完全回退：`_experiment_design.py`、`prompts/ml.py`、`prompts/hep.py`、`prompts/biology.py`、`tests/test_p374_stage09_plan_recovery.py`。无落盘格式、无配置键变化。

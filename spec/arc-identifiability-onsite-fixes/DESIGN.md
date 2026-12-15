---
id: arc-identifiability-onsite-fixes-DESIGN
type: design
version: 1.0
status: verified
date: 2026-12-16
depends: [arc-identifiability-onsite-fixes-RESEARCH]
upstream: arc-identifiability-onsite-fixes-RESEARCH
---

# 设计：现场核验暴露的两处修复

> **Spec 步骤**：T1。两处都是「判据与真实产物形状不一致」，不新增模块、不新增依赖。

## 1. 范围

| 单元 | 触发 | 结论 |
|---|---|---|
| F-1 真值形状容忍 | O-10：真值写在 `datasets[].ground_truth` | 顶层 `definition` 或任一嵌套块非空即视为已声明 |
| F-2 B 档改 PAUSED | O-10：2/2 真实 plan 缺 `controls` | 由 `FAILED` 改 `PAUSED`，保留拒绝继续的语义 |
| F-3 兜底 plan 不判档 | O-10：BUG-12 兜底无 controls 属构造性事实 | 只写 `plan_meta.json` 留痕 |
| F-4 `ambiguity_rule` 降 C | O-10：两个真实 plan 都没有近失规则 | 与 `metric_definition.tolerance` 同级，记 WARN |
| F-5 `n_pred` 第三条读取路径 | O-9：读数在 `structured_results` 且键名 `n_predictions` | `records` → `structured_results` → `metrics_summary` 依次尝试 |

## 2. 决策与备选

### D-1 真值形状：容忍而非迁移

| 方案 | 说明 | 取舍 |
|---|---|---|
| A 只读顶层，要求模型改形状（现状） | 旧 plan 一律判缺失 | 否：把已声明的真值判成缺失，是事实错误 |
| **B 顶层或嵌套任一非空即已声明** | 顶层仍要求 `definition`；嵌套接受任意非空键 | **采用** |
| C 递归搜索整个 plan 找 `ground_truth` | 最宽松 | 否：`ground_truth` 这个词会出现在指标名 / 描述里，会误判 |

### D-2 B 档：PAUSED 而非 FAILED

现场证据：p346 / p343 都在 `controls` 上失败，且这两个 run 是「全链路通过」的基线 run。
`FAILED` 的后果是整条 run 结束；`PAUSED` 的后果是等人补 `controls`（或关开关）后 resume。

| 方案 | 后果 | 取舍 |
|---|---|---|
| 维持 `FAILED` + `exit_class=unidentifiable` | 每次「计划早于 prompt」都丢一条 run | 否 |
| **`PAUSED` + `decision=unidentifiable_design` + `plan_meta.json`** | 拒绝继续，但保留 run 与证据 | **采用** |
| 降为 WARN | 等于取消 U-1 | 否 |

`exit_class` 在 PAUSED 分支不再设置：该字段是给 supervisor 判「要不要重试」用的，而 PAUSED
的下一步是人，不是重试。U-2 的 `unidentifiable → DATA` 映射保留，仍服务 U-3 的 Stage 10 失败。

### D-3 兜底 plan：留痕不判档

BUG-12 的兜底 plan 是占位设计（`baseline_1` / `primary_dataset` 一类），没有 controls 与真值。
对它判档等于把「LLM 输出 YAML 失败」升级成第二次惩罚，且会与 BUG-12「不 strand」的初衷冲突。

- 采用：`plan_meta.json` 写 `outcome=identifiability_not_gated` + `plan_source`，然后按既有降级路径继续。
- 否决：给兜底 plan 填 `controls` —— 那是伪造声明，比缺失更危险。
- 否决：兜底路径也判档 —— 每次 YAML 失败都会暂停。

### D-4 `ambiguity_rule` 降 C

理由与 `metric_definition.tolerance` 同构：近失规则可以在分析期确定，不需要改设计。
反例（保留在 B 档）是「完全没有真值」——那无法事后补出标签是怎么来的。

### D-5 `n_pred` 读取顺序

`records`（显式逐条）→ `structured_results`（真实 Stage 12 形态）→ `metrics_summary`（宽匹配）。
后两者都接受 `n_pred` 与 `n_predictions` 两种键名；`metrics_summary` 仍用子串匹配，保持不变，
避免破坏既有 `c/n_pred` 用例。三者都读不到时仍返回 `None`，绝不用 0 冒充「没有退化」。

## 3. 不做

- 不解析 `code_ref` 的 `file:line`（O-6），留给后续批。
- 不改 Stage 10 的 U-3 判据（O-5 执行面）。
- 不改 prompt（P-363 已加硬要求，产出率待现场 run 测）。

## 4. 回退

| 单元 | 回退 |
|---|---|
| F-1/F-4 | 删 `_ground_truth_blocks` / `_ground_truth_defined`，恢复顶层 `definition`+`ambiguity_rule` 两项判据 |
| F-2 | 状态改回 `FAILED` 并补 `exit_class="unidentifiable"` |
| F-3 | 删 `elif _ident_gate` 分支与 `_plan_source` |
| F-5 | 删 `_n_pred_from_structured` 与 `_N_PRED_KEYS`，恢复精确 `n_pred` 键 |

均无落盘格式变更、无数据迁移。

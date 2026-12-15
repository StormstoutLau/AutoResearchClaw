---
id: arc-identifiability-gates-and-forced-tooling-IMPLEMENTATION
type: design
version: 1.0
status: verified
date: 2026-12-16
depends: [arc-identifiability-gates-and-forced-tooling-DESIGN]
upstream: arc-identifiability-gates-and-forced-tooling-DESIGN
---

# 实施：U-1 Stage 09 三档判据 + U-2 unidentifiable 出口

> **Spec 步骤**：T1。依据 [DESIGN](DESIGN.md) §2（U-1）、§3（U-2）与 F-1 的生成侧要求。
> **任务**：P-363。

## 1. 改动清单

| # | 文件 | 位置 | 改动 |
|---|---|---|---|
| 1 | `researchclaw/pipeline/stage_impls/_experiment_design.py` | L139-202 | 新增 `_non_empty` 与 `identifiability_gaps(plan)` 纯函数（分不可补救 / 可补救） |
| 2 | 同上 | L536-595 | A 档之后、`_metric_gap` 之前插入 B/C 两档：B 缺不可补救项 → `FAILED` + `exit_class="unidentifiable"` + `plan_meta.json`（`outcome=unidentifiable_design`）；C 缺可补救项 → 写 `identifiability_gaps.json` + WARN |
| 3 | `researchclaw/runtime/exit_codes.py` | L72-77 | `_STAGE_EXIT_CLASS` 增 `"unidentifiable": ExitClass.DATA` |
| 4 | `researchclaw/config.py` | L753-756 | `ExperimentConfig.identifiability_gate: bool = True` |
| 5 | 同上 | L1794-1797 | 解析该键 |
| 6 | `researchclaw/prompts/ml.py` | L370-379 | Required keys 增 `controls,ground_truth` + 非协商的 IDENTIFIABILITY REQUIREMENT 段 |
| 7 | `researchclaw/prompts/hep.py` | L501-510 | 同上（HEP 措辞） |
| 8 | `researchclaw/prompts/biology.py` | L107-116 | 同上（FBA 措辞，含 measured exchange fluxes 示例） |
| 9 | `tests/test_p363_identifiability_gate.py` | 新增 | 16 例 |

未改动：`advance()`（见 §3 订正）、`supervisor.py`、`runner.py`、evidence / gate 语义。

## 2. 关键实现

```python
def identifiability_gaps(plan: Any) -> tuple[list[str], list[str]]:
    """B-42 U-1: split missing declarations by recoverability."""
    # unrecoverable: controls.positive / controls.negative / baselines /
    #                ground_truth.definition / ground_truth.ambiguity_rule
    # recoverable:   power.seeds / metric_definition.tolerance
```

判据顺序 A → B → C：A 档（整体残缺）保持原逻辑不动，因此既有 `test_rc_executor` 的 `{}` 场景仍走 `PAUSED schema_deficient`。

## 3. 与 DESIGN 的两处实施订正

| # | DESIGN 原定 | 实际实现 | 理由 |
|---|---|---|---|
| E-1 | U-2「在 runner 侧禁止对 unidentifiable 的 FAILED 发 RETRY」 | **未改 runner**：`is_retryable` 只认 75（`supervisor.py` L195），65 天然不重试；`advance(...RETRY)` 仅存在于测试 | 生产代码无 stage 级 RETRY 循环，原假设不成立；加改动属无效复杂化 |
| E-2 | C 档 → `PAUSED design_incomplete` | C 档 → **WARN + `identifiability_gaps.json`** | 生成侧尚不稳定产出 `power` / `metric_definition`；PAUSED 会 strand 每条 run（P-348 教训） |

两处已回写 DESIGN（§2.2 C 档行、§3.2 整节）。

## 4. 测试读数

| 套件 | 结果 |
|---|---|
| `tests/test_p363_identifiability_gate.py`（新增 16 例） | **16 passed**，0.61 s |
| 相关回归 `test_rc_executor + test_p332 + test_p330` | **248 passed**，451.94 s |

测试覆盖：完整 plan 无 gap / 缺 positive / 缺 negative / 缺 baselines / 缺 definition / 缺 ambiguity_rule / controls 为字符串 / 仅缺 seeds（可补救）/ 仅缺 tolerance（可补救）/ 非 mapping plan / 开关默认开且可关 / `unidentifiable → DATA` / `is_retryable(65) == False` / 集成：缺 controls → `failed` + `exit_class=unidentifiable` / 完整 plan 不被拦 / 开关关闭时旧 plan 可放行。

## 5. 回退

删除 `identifiability_gaps` 与两档分支（恢复 A 档 + metric WARN 单路径）、删除 `_STAGE_EXIT_CLASS` 一行、删除配置项、回滚三个 prompt 的 Required keys、删除测试文件。A 档未改，故回退后行为与 P-348 之后一致。

## 6. 部署风险

B 档为**硬失败**：现有 `exp_plan` 若无 `controls` / `ground_truth`，Stage 09 会直接 FAILED。这是有意收紧（配合 §1 的 prompt 改动让模型开始产出这些字段）。若现场需要临时放行旧 run，设 `experiment.identifiability_gate: false`。

---
id: arc-stage09-plan-recovery-RESEARCH
type: design
version: 1.0
status: verified
date: 2026-12-16
depends: [arc-identifiability-gates-and-forced-tooling-DESIGN]
upstream: arc-identifiability-gates-and-forced-tooling-DESIGN
---

# 调研：Stage 09→10 现场全闭环首跑暴露的生成侧缺口

> **Spec 步骤**：T1。取证来自 C 站（`seaviv`，`<C_STATION_HOST>`）2026-12-16 的真实 run；
> 只读核对产物与日志，不改生产代码（修复由本批 DESIGN 定义）。

## 1. 现场 run 读数

- run：`~/arc-runs/p373-onsite-s09-10`（`g7-baseline-p346` 副本，启动前清空新目录的 `stage-09` / `stage-10`，保留 stage-01..08 先验输入）。
- 命令：`PYTHONPATH=~/arc-p373-src python -m researchclaw run --from-stage EXPERIMENT_DESIGN --to-stage CODE_GENERATION`（源码树 = main，配置 `~/config.g7-field.yaml`，本地模型 `halogen-qwen3.8-flash-next`）。
- 结果：Stage 09 在 **96.1 s** 后 `PAUSED`（`final_stage=9`、`final_status=paused`、`stages_paused=1`、`0 USD`、`94,800 tokens`）；Stage 10 未启动（无 `stage-10/`）。

`stage-09/plan_meta.json`（逐字）：

| 字段 | 值 |
|---|---|
| `outcome` | `unidentifiable_design` |
| `missing_unrecoverable` | `controls.positive`、`controls.negative`、`ground_truth.definition` |
| `missing_recoverable` | `power.seeds`、`metric_definition.tolerance` |
| `received_keys` | `ablations`、`baselines`、`compute_budget`、`datasets`、`metrics`、`objectives`、`proposed_methods`、`risks` |

`stage-09/decision.json`：`status=paused`、`decision=unidentifiable_design`、`error=E_IDENTIFIABILITY_GAPS: ...`、`next_stage=9`；未写 `exp_plan.yaml`。

## 2. 成因链（现场日志 + llm_calls）

run 根 `llm_calls.jsonl` 本 run 新增 2 条记录（另 1 条为 p346 旧记录）：

| # | stage | prompt_tokens | completion_tokens | max_tokens | finish_reason | truncated | elapsed |
|---|---|---|---|---|---|---|---|
| 1 | EXPERIMENT_DESIGN | 6288 | 4096 | 4096 | `length` | true | 73.76 s |
| 2 | EXPERIMENT_DESIGN | 143 | 1616 | 4096 | `stop` | false | 22.21 s |

1. **主调用被截断**：Stage 09 设计 prompt（`ml.py` 的 `experiment_design`，已含 B-42 的 `controls`/`ground_truth` 要求）输出达 `4096` tokens 上限，`finish_reason=length`；日志记 `LLM response could not be parsed as YAML (len=4115, first 200 chars: ```yaml # Experiment Plan...)`。
   - 预算来源：`PromptManager.for_stage` 取 `entry.get("max_tokens")`；`ml.py` / `hep.py` / `biology.py` 的 `experiment_design` 均未声明 `max_tokens` ⇒ `_chat_with_prompt(..., max_tokens=None)` ⇒ `LLMClient` 默认 `config.max_tokens=4096`。同文件的长 YAML 阶段（`synthesis` / `result_analysis` / `paper_outline` 等）都显式写了 `8192`。
   - 触发条件：本地思考型模型在 4096 预算内消耗后，YAML 中途被截断。
2. **BUG-12 严格重试丢键**：主响应解析失败后走严格 YAML 重试；重试 prompt 硬编码为「Required keys: baselines, proposed_methods, ablations, datasets, metrics, objectives, risks, compute_budget. Each key maps to a list of strings.」——只列 8 个列表键，不含 `controls` / `ground_truth` / `metric_definition` / `power`。模型按 prompt 回了 8 键计划（`received_keys` 与之逐字一致），`_plan_source` 仍为 `llm`。
3. **U-1 判 B 档 PAUSED**：`identifiability_gaps` 判 3 项不可补救 + 2 项可补救；按 P-372 定稿语义写 `plan_meta.json` 并 `PAUSED`（不设 `exit_class`）。

## 3. 判定

- U-1 门现场行为正确：用 96 s 拦住了约 1 小时的 Stage 10 无效运行，并留下可执行的 `next_action`。
- 但「主 prompt 已要求 controls/ground_truth」与「重试 prompt 只要求 8 键」互相矛盾：只要主调用失败一次，重试 plan 就**必然**缺少可识别性键、必然命中 B 档。`experiment_design` 的输出预算缺失则是首次失败的放大器。
- 旧 8 键重试本身是 BUG-12 的产物（LLM 输出 YAML 失败时的兜底）；P-363 给主 prompt 加了可识别性要求时没有同步重试 prompt。

## 4. 边界

- 本次只跑到 Stage 09；Stage 10 的 U-3 现场读数仍缺（修复后需重跑 Stage 09→10）。
- 不改 U-1 判语义；D-7 条件集口径不变。

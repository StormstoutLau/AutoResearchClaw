---
id: arc-identifiability-onsite-fixes-RESEARCH
type: design
version: 1.0
status: verified
date: 2026-12-16
depends: [arc-identifiability-gates-and-forced-tooling-DESIGN]
upstream: arc-identifiability-gates-and-forced-tooling-DESIGN
---

# 调研：B-42 的 O-5..O-10 现场核验

> **Spec 步骤**：T1。取证方式是只读：`ssh` / `scp` 把 C 站产物取到本机临时目录，再复跑本仓的
> 判定函数。取证阶段仓内代码零改动，因此读数不受本批实现影响。

## 1. 取证面

| 项 | 值 |
|---|---|
| 站点 | C 站（`seaviv`，`<C_STATION_HOST>`），只读 |
| run 1 | `~/arc-runs/g7-baseline-p346`：`stage-09/`、`stage-10/`、`stage-12/` 齐全；`checkpoint.last_completed_stage=12`，Stage 14/15 未跑 |
| run 2 | `~/arc-runs/g7-baseline-p343`：`stage-09/exp_plan.yaml` |
| 取回文件 | `exp_plan.yaml`、`architecture_spec.json`、`experiment/{config,data,main,methods,models}.py`、`stage-12/runs/{run-1.json,results.json,sandbox/_project_1/results.json}` |
| 复跑入口 | [`identifiability_gaps`](../../researchclaw/pipeline/stage_impls/_experiment_design.py)、[`evaluate_blueprint`](../../researchclaw/pipeline/identifiability.py)、[`literal_declarations`](../../researchclaw/pipeline/identifiability.py)、[`_collect_experiment_results`](../../researchclaw/pipeline/_helpers.py)、[`_n_pred_zero_ratio`](../../researchclaw/pipeline/experiment_diagnosis.py) |

## 2. 逐项读数

| 项 | 读数 | 定性 |
|---|---|---|
| O-5 | 真实蓝图顶层仅 `['files','metric']`，无 `identifiability` 块 ⇒ `status=undeclared`、只告警。把 `exp_plan` 的真实默认值写成声明后，门判 `fail`，码为 `identifiability_hyperparam_drift`，命中 `hidden_dim` 32/24、`n_symbols` 6/3、`n_train_steps` 2000/300 | 产物面成立；执行面未测 |
| O-6 | `code_ref="main.py:99999"` 通过校验；只有 `code_ref="no_such_file.py:1"` 被抓。实现只做 `split(":",1)[0]` 的文件存在性判断 | **确认未修** |
| O-7 | 5 个真实文件 55 条声明 / 30 个名字；`main.py` 的 `HYPERPARAMETERS` **30/30** 命中；`argparse` / `os.environ` / `getenv` / `yaml` / `json.load` 命中 **0**；3 处双真值（`config.py` vs `main.py`） | 标定结论成立 |
| O-8 | 真实 run 无 `experiment_diagnosis.json` ⇒ 记 INFO 后跳过并返回 `None`；模板 10 键，空模板与半填均不放行，`confirmed=true + attribution=A..E + ≥1 anchor` 才放行；模拟触发时 `PAUSED / awaiting_identifiability_review` 并落模板与 state | 机制成立；真实填写无样本 |
| O-9 | 真实 `experiment_summary` 形态为 `['best_run','latex_table','metrics_summary','runs','structured_results']`，`metrics_summary` **226** 键、**0** 个含 `n_pred`、无 `records`；真实读数在 `structured_results.conditions[<条件>].seed_N.n_predictions` ⇒ 原实现恒返回 `None` | **确认缺陷** |
| O-10 | p346 与 p343 的 `exp_plan.yaml` 顶层键逐字一致（`baselines/datasets/metrics/objectives/proposed_methods/topic`），无 `controls`；真值在 `datasets[0].ground_truth`（`false_alarm_control_window` / `true_changepoint_time` / `true_transition_window`），无 `ambiguity_rule`。按 P-363 口径两例都判 4 项不可补救 ⇒ B 档硬失败 | **确认缺陷 + 策略问题** |

## 3. 结论

1. **O-10 是形状误判叠加策略过紧**：`ground_truth` 确实存在，只是写在 `datasets[]` 下；而
   `controls` 完全缺失，按 P-363 的 `FAILED` 会让「计划早于 prompt」直接丢掉整条 run。两条都要修。
2. **O-9 不是「产出不稳定」，是读取路径缺失**：读数稳定存在且键名是 `n_predictions`，
   只是既不在 `records` 也不在 `metrics_summary`。
3. **O-7 可以闭环**：真实产物没有出现 YAML / 环境变量 / argparse 表达，`ast_all` 不需要扩。
4. **O-5 / O-8 保持开放**：都需要一次真实 run（Stage 10 调度、Stage 15 人工填写）才能闭环，
   本批只证明输入面不误判、门可达。

## 4. 复现

```bash
# 取产物（只读）
scp -r <C_STATION>:~/arc-runs/g7-baseline-p346/stage-09/exp_plan.yaml .
scp -r <C_STATION>:~/arc-runs/g7-baseline-p346/stage-10/architecture_spec.json .
scp -r <C_STATION>:~/arc-runs/g7-baseline-p346/stage-10/experiment .
scp -r <C_STATION>:~/arc-runs/g7-baseline-p346/stage-12/runs .
```

复跑脚本见本批的临时取证记录（不入仓）；关键调用即 §1 的五个入口，参数为上述文件内容。

## 5. 风险与边界

- 现场产物只有 2 个 run，且都早于 P-363 的 prompt 改动；「新 prompt 的 controls 产出率」仍未测。
- O-6 的行号可达性未在本批修，仅登记。

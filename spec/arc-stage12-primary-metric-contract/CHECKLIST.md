# 验收清单：Stage 12 主指标产出契约与结构化结果读取修复（P-402）

---
id: arc-stage12-primary-metric-contract-CHECKLIST
type: design
version: 1.1
status: accepted
date: 2026-12-21
depends: [arc-stage12-primary-metric-contract-IMPLEMENTATION]
upstream: arc-stage12-primary-metric-contract-IMPLEMENTATION
---

> **Feature**: arc-stage12-primary-metric-contract（P-402 缺陷型 S1；Stage 10 主指标产出契约 + Stage 12 结构化结果读取/精确匹配；T1）
> **创建日期**: 2026-12-21
> **状态**: accepted（S-1..S-6 已实施；本地测试、C 站复验与偏差 D-1 见 §4/§5/§8）
> **Spec 步骤**: Step 7-8 checklist（验收标准）→ Step 9 TDD → Step 10 审查验收
> **上游**: `RESEARCH.md` v1.1、`DESIGN.md` v1.0、`IMPLEMENTATION.md` v1.1

---

## 1. 验收目标（DoD 总览）

- [x] S-1..S-6 已按 `IMPLEMENTATION.md` §3 实施，无未声明范围扩张；
- [x] U-1..U-4 最终裁决逐项落地且有对应测试/证据；
- [x] Stage 12 不再因 `_project` 硬编码丢失结构化结果；
- [x] Stage 10 entrypoint 门不再 fail-open，缺失主指标 value line/`METRICS_JSON` 会被稳定拒绝并进入修复循环；
- [x] C 站复用 `p400-e2e-onsite` Stage 01–11 产物的受控 Stage 12 复验完成（契约字段全部通过；真实基线运行仅余既有 P-247 `metric_not_better_than_baseline` 失败，见 §5/§8 偏差 D-1）；
- [x] 本地定向/全量非重型 pytest 无新增失败（6 个既有环境性失败不增）；
- [x] 未将 `researchclaw/data/code_search_cache/` 纳入提交。

## 2. U-1..U-4 裁决验收对照

| 决策 | 裁决 | 验收检查项 | 证据锚点 |
|---|---|---|---|
| **U-1** | Stage 10 产出契约为主；Stage 12 仅精确兼容，禁止 `delay→长主指标名` 启发式 | [x] `candidate_keys`/`metric_values_tagged` 未新增 snake_case 尾词/`delay` 别名拆分；<br>[x] Stage 12 仅通过 exact / `<prefix>/<key>` / `<key>_mean` / `METRICS_JSON.metric==resolved_key` 精确匹配采用主指标；<br>[x] `METRICS_JSON.metric` 不匹配时不被采用且仍走 `metric_missing`（且不采用其 `n_eval`/`per_condition`） | `test_p402_*`（`test_stage12_metrics_json_mismatch_*`、`test_no_heuristic_alias_*`）；代码审计 `metric_contract.py` 未改 `candidate_keys`/`metric_values_tagged`/`select_layer` |
| **U-2** | Sandbox 暴露 `last_project_dir`；唯一 `_project_*` 兜底；原样保留结构化 `results.json` | [x] `LocalSandbox`/`DockerSandbox`（实现类 `ExperimentSandbox`/`DockerSandbox`）设置 `last_project_dir` 指向本次 `_project_{n}`/`_docker_project_{n}`；<br>[x] Stage 12 优先 `last_project_dir`；缺失时仅唯一 `_project_*` 可用，多目录 WARNING 且不读取；<br>[x] 读取后 `runs/results.json` 原样保留 `conditions`（6 keys）；<br>[x] 仅 `structured_results is None` 时 stdout 兜底且记录 WARNING | `test_local_sandbox_last_project_dir_tracks_each_call`、`test_docker_sandbox_last_project_dir_updates_on_early_return`、`test_resolve_project_dir_*`、`test_stage12_reads_project_1_results_and_preserves_conditions`、`test_stage12_stdout_fallback_warns_when_structured_missing`；C 站结构读取读数 §5/§8 |
| **U-3** | entrypoint 静态确定性门 + 修复循环反馈；不伪造主指标 | [x] 新增错误码 `entrypoint_metric_value_missing`、`entrypoint_metrics_json_missing`；<br>[x] `entrypoint_issue_details` 带 metric 时校验 `METRIC_DEF` + 主指标 value 输出 + `METRICS_JSON:`；<br>[x] f-string/字面量/format/%/变量赋值等价写法通过，旧不带 metric 调用保持兼容；<br>[x] 新 issue 进入 Stage 10 repair 反馈，修复耗尽显式失败；<br>[x] 无自动伪造主指标值；`patch_entrypoint_guard` 范围不变（仅 guard） | `test_old_metric_def_only_main_reports_both_new_issues`、`test_complete_canonical_main_passes_metric_output_checks`、`test_entrypoint_metric_output_variants_pass`、`test_metric_none_keeps_legacy_entrypoint_behavior`、`test_generate_entrypoint_feeds_new_issue_back_to_retry`、`test_checkpoint_save_with_metric_rejects_legacy_main`、`test_synthesize_entrypoint_with_metric_passes_gate` |
| **U-4** | 默认宏观 `mean`；`METRICS_JSON`/results 显式 `aggregation`/`per_condition`/`n_eval`；不改 Stage 09 schema | [x] prompt/生成契约要求 `METRICS_JSON` 含 `metric/value/n_eval/per_condition/source/aggregation`；<br>[x] `value` 为条件均值再取 mean；`per_condition` 键为 plan 条件名（现场 6 个）；`n_eval` 为底层记录数（现场 36）；<br>[x] Stage 12 精确消费 `METRICS_JSON` 字段并记录 `n_eval`/`per_condition_count`/`aggregation` 到 `metric_contract.json`；<br>[x] 未修改 Stage 09 prompt/`metric_definition` schema | `test_build_entrypoint_prompt`/`test_entrypoint_prompt_states_aggregation_and_gate_rejection`、`test_stage12_metrics_json_exact_consumes_value_n_eval_and_conditions`、`test_stage12_structured_fields_win_over_metrics_json`；C 站受控入口 §5/§8 |

## 3. 实施切片验收（S-1..S-6）

### S-1 沙箱目录暴露

- [x] `researchclaw/experiment/sandbox.py`：`ExperimentSandbox.run_project` 设置 `last_project_dir`；
- [x] `researchclaw/experiment/docker_sandbox.py`：`DockerSandbox.run_project` 设置 `last_project_dir`；
- [x] 早退/异常路径不返回错误旧目录（先更新目录再校验 entry_point）；`SandboxResult` 公共字段不变；
- [x] 单元测试：`_project_1` → `_project_2` / `_docker_project_1` → `_docker_project_2` 更新断言。

### S-2 Stage 12 结构化结果发现与保留

- [x] `_execution.py` 新增 `_resolve_sandbox_project_dir(sandbox, runs_dir)` 并替换原硬编码 `_project`；
- [x] 读取 `sandbox_project / "results.json"` 后原样复制到 `runs/results.json`；
- [x] 仅 `structured_results is None and effective_metrics` 时走 stdout 自动生成并 WARNING；
- [x] `run-1.json` 保留 `structured_results`；
- [x] `n_eval`/`per_condition` 优先级：structured 顶层 → 嵌套 `conditions` → 仅精确匹配的 `METRICS_JSON`；
- [x] 单元测试：唯一 fallback、多目录拒绝、嵌套 conditions 保留、stdout 兜底回归。

### S-3 entrypoint 契约加强

- [x] `entrypoint_contract.py` 新增 `ENTRYPOINT_METRIC_VALUE_MISSING`、`ENTRYPOINT_METRICS_JSON_MISSING`；
- [x] `entrypoint_issue_details(main_code, *, metric: str | None = None)` 可选 metric 参数；`entrypoint_issues` 透传；
- [x] 校验主指标 value 输出行（AST 输出调用 + `normalize_metric` 归一化比较，接受 f-string/字面量/format/%/变量赋值）与 `METRICS_JSON:` 输出；
- [x] 不带 metric 的旧调用行为保持兼容；
- [x] `build_entrypoint_prompt`（及 `_entrypoint_skeleton`/`file_generation_contract_block`）明确 U-4 mean 聚合与 `METRICS_JSON` 完整字段及拒绝反馈；
- [x] `stage10_preflight._entrypoint_issues(files, metric)` 映射新 issue codes；
- [x] 单元测试：只含 `METRIC_DEF` 旧 main 报两个新 issue；完整 canonical main 通过；写法变体通过。

### S-4 Stage 10 生成/修复闭环

- [x] `stage10_preflight.py` 与 `entrypoint_contract` 共享新 entrypoint code 常量；
- [x] `_code_generation.py` 有 metric 上下文的 `_entrypoint_issues` 调用点传 metric（修复提取/符号修复/最终 gate）；`codegen_evidence.entrypoint_contract_issues`、`code_agent`、`entrypoint_checkpoint` 同步透传；
- [x] 新 issue detail 原样进入既有 repair prompt 反馈（`test_generate_entrypoint_feeds_new_issue_back_to_retry`）；
- [x] 修复耗尽由既有 entrypoint gate 显式失败；无自动伪造值、`patch_entrypoint_guard` 仅补 guard；确定性合成模板输出实测返回/NaN 的 canonical 值与 `METRICS_JSON`；
- [x] 单元测试：preflight 新 issue、repair 候选过滤/重试、checkpoint 拒绝旧 main、合成模板通过。

### S-5 Stage 12 `METRICS_JSON` 精确消费

- [x] `_execution.py` 在 metric contract 段复用 `_metrics_json_payload(result.stdout)` 并校验 `metric` 经 `normalize_metric` 精确相等且 value 有限；
- [x] 精确匹配时将 `value` 作为 resolved key 标量注入 `_effective`；
- [x] `n_eval`/`per_condition` 从 `METRICS_JSON` 补全（structured 优先；不匹配 payload 不采用）；
- [x] `source` 保持既有 `ALLOWED_SOURCES`（`stdout_parsed`/`unknown`，不传 `measured` 造成 warning）；
- [x] `candidate_keys`/`metric_values_tagged`/`select_layer` 未加入启发式别名；
- [x] `metric_contract.ok=true` 且方向来源非 `config_fallback` 时写出 `stage-12/metric_declaration.json`；`metric_contract.json` 新增 `n_eval`/`per_condition_count`/`aggregation` 且原有字段兼容；
- [x] 单元测试：canonical + `METRICS_JSON` 通过；不匹配拒绝；`per_condition` 6 vs 6 通过、5 vs 6 报 `metric_condition_count`；P-348 短 `precision` 回归。

### S-6 测试与文档

- [x] 新增 `tests/test_p402_stage12_primary_metric_contract.py` 覆盖 §4 矩阵（28 例）；
- [x] 受影响既有测试更新（fixture 补 canonical `METRICS_JSON`，不弱化断言；旧无 metric 调用保持兼容）；
- [x] `IMPLEMENTATION.md`/`CHECKLIST.md` 状态与实测读数更新；
- [x] `docs/PROGRESS.md` P-402 行更新为 done 并记录实测摘要；
- [x] session 五步链与四文档 digest 绑定完成。

## 4. 测试矩阵与执行命令

### 4.1 新增/定向测试（最低覆盖）

| 测试项 | 预期 | 结果 |
|---|---|---|
| `ExperimentSandbox.run_project` `last_project_dir` 两次调用 | `_project_1` → `_project_2` 精确更新 | 通过 |
| `_resolve_sandbox_project_dir` 接口优先/唯一 fallback/多目录 | 接口 > 唯一 `_project_1` > None + WARNING | 通过 |
| `_execute_experiment_run` 读取 `_project_1/results.json` | `runs/results.json` 保留 `conditions` 6 keys | 通过 |
| entrypoint 旧 main（仅 `METRIC_DEF`） | 返回 `entrypoint_metric_value_missing` + `entrypoint_metrics_json_missing` | 通过 |
| entrypoint 完整 canonical main / f-string / 字面量/format/%/变量变体 | 无新 issue | 通过 |
| `stage10_preflight._entrypoint_issues(..., metric=...)` | surface 新 preflight codes | 通过 |
| Stage 12 `METRICS_JSON` 精确消费 | `metric_contract.ok=true`、`n_eval=36`、`values` 有限 | 通过 |
| `METRICS_JSON.metric` 不匹配 | 不采用，仍 `metric_missing` | 通过 |
| `metric_condition_count` | 6 vs 6 通过；5 vs 6 失败 | 通过 |
| P-348/P-400/P-231/P-286 回归 | 零回归 | 通过（见 §4.2） |

### 4.2 执行命令与实测读数

```powershell
python -m pytest tests/test_p402_stage12_primary_metric_contract.py -q
# 28 passed
python -m pytest tests/test_p402_stage12_primary_metric_contract.py tests/test_entrypoint_contract.py tests/test_p328_entrypoint_metric_contract.py tests/test_p326_entrypoint_rejection_feedback.py tests/test_p321_entrypoint_recovery.py tests/test_p330_stage10_preflight.py tests/test_p348_metric_contract.py tests/test_p400_metric_definition_contract.py tests/test_fabrication_guards.py tests/test_p342_late_write_guard.py tests/test_p340_model_output_quality.py tests/test_codegen_truncation.py -q
# 235 passed
python -m pytest tests -m "not heavy" -q --tb=short
# 5629 passed / 6 failed（既有环境性：Windows shell hooks WinError 193、Keras 3/tf-keras ×4、bash sentinel 路径）/ 111 skipped，271.60s
```

## 5. C 站验收清单

复用 `~/arc-runs/p400-e2e-onsite` Stage 01–11 产物（不重跑 Stage 10 的 113 分钟代码生成），只读复制部署到 `~/arc-p402-src` 与 `~/arc-runs/p402-onsite-stage12`：

- [x] **静态 fail-closed 验证**：对旧 `stage-10/experiment/main.py` 运行 P-402 preflight（metric=`adjusted_detection_delay_at_fixed_fap`），确认仅报 `entrypoint_metric_value_missing` + `entrypoint_metrics_json_missing`；
- [x] **结构读取验证**：复制 run 到新目录 `~/arc-runs/p402-onsite-stage12`；Stage 12 读取 `_project_1/results.json`，`runs/results.json` 保留 `conditions`（6 keys、14731B），`run-1.json` 含 `structured_results`，`metric_contract.json` `per_condition_count=6`，无 stdout fallback WARNING（旧 main 仍因无主指标报 `metric_missing`+`metric_n_eval`）；
- [x] **受控入口 Stage 12 验证**：仅在新 run 的 `stage-10/experiment/main.py` 副本尾部补入实测聚合输出（基于既有 `summary`：条件均值→宏观 mean=264.1388888888889、`n_eval=36`、`per_condition` 6 键、canonical `<primary_metric>: <value>` 行、`METRICS_JSON:` 行），重跑 Stage 12：
  - [x] `stage-12/metric_contract.json`：`resolved_key=adjusted_detection_delay_at_fixed_fap`、`resolved_source=metric_source`、`values=[264.1388888888889]`（有限）、`n_eval=36`、`per_condition_count=6`、`aggregation=mean`、`layer=top`、`matched_candidate=adjusted_detection_delay_at_fixed_fap`、无 `metric_missing`/`metric_n_eval`；
  - [x] **偏差 D-1（真实基线）**：真实 `stage-11/metric_expectation.json`（`baseline=35.0`/`direction=lower`）触发既有 P-247 门 `metric_not_better_than_baseline: min=264.139 >= baseline=35`，故本副本 `ok=false`/`stage_verdict=failed metric_invalid`，`metric_declaration.json` 未产出；不伪造数值、不改既有门；
  - [x] **隔离契约 smoke**：在同产物副本 `~/arc-runs/p402-contract-smoke-stage12` 仅移除 expectation 的 `baseline` 键后重跑：`stage_verdict=done/pass/exit_class=ok`、`metric_contract.ok=true`（上述字段全部通过）、`stage-12/metric_declaration.json` 产出（`metric=adjusted_detection_delay_at_fixed_fap, direction=minimize, source=exp_plan, aggregation=mean`）；仅证明 P-402 契约路径，不作为真实科学结果；
- [x] **原始现场保留**：`p400-e2e-onsite`、`p398-*` 旧 run 未被修改；受控入口副本仅在 `p402-onsite-stage12`/`p402-contract-smoke-stage12` 使用并如实标注；
- [ ] （可选，未执行）全新 Stage 10→12 run 端到端复核。

## 6. spec/repo 门禁与提交清单

- [x] `python scripts/spec/dc_validator.py spec/arc-stage12-primary-metric-contract/RESEARCH.md spec/arc-stage12-primary-metric-contract/DESIGN.md spec/arc-stage12-primary-metric-contract/IMPLEMENTATION.md spec/arc-stage12-primary-metric-contract/CHECKLIST.md`（4 文件 0 违规）；
- [x] `python tools/spec_runner/spec_runner.py step-gate --session specwf-p402-stage12-primary-metric-contract --expect research design implement verify finalize`（exit 0）；
- [x] `python tools/spec_runner/spec_runner.py verify-anchor --session specwf-p402-stage12-primary-metric-contract --detail`（5 真实/0 硬性/0 软性，exit 0）；
- [x] `python scripts/spec/step_enforce.py` 与 `python scripts/spec/step_enforce.py --base origin/main`（均 exit 0，batch P-402，digest_bound=1）；
- [x] `python scripts/spec/console_gen.py --check`、`python scripts/spec/repo_stats.py --check`（一致，exit 0）；
- [x] `private_config_check.py`、`grandfather_gate.py`、`ci_coverage_check.py --check`、`rework_graph_check.py`、`blackbox_check.py`、`code_agent_wiring_check.py`、`roadmap_coverage_check.py`、`git diff --cached --check`（全部 exit 0）；
- [x] `git diff --cached --name-only` 确认不含 `researchclaw/data/code_search_cache/`；
- [x] PR CI 8 项全部通过（packaging、extras、tests 3.11–3.14、roadmap-coverage、spec-gates；PR #191 run 50739786884 全部 pass）。

## 7. 风险/回退验收

- [x] entrypoint 新校验只对带 metric 的 Stage 10 路径强制，旧无 metric 调用/测试兼容；
- [x] 沙箱无 `last_project_dir` 时仅唯一 `_project_*` 兜底，多目录 WARNING 不猜测；
- [x] `METRICS_JSON` 不匹配不静默采用（含其 `n_eval`/`per_condition`），保持 fail-closed；
- [x] 不改变 P-348 既有 exact/prefix/mean 匹配与 Stage 12 错误码语义（仅新增诊断字段）；
- [x] 无生产代码改动超出 S-1..S-6；回退路径与 `IMPLEMENTATION.md` §6 一致。

## 8. 验收结论记录（实施完成后填写）

| 项 | 结果 | 证据 |
|---|---|---|
| 定向测试 | **28 passed**（P-402 新增）；**235 passed**（定向回归集合） | `tests/test_p402_stage12_primary_metric_contract.py` 及 §4.2 命令 |
| 全量非重型 pytest | **5629 passed / 6 failed（既有环境性）/ 111 skipped**（271.60s，无新增失败） | `tests -m "not heavy" -q` |
| spec/repo 门禁 | **全部通过**：dc_validator 4 文件 0 违规；step-gate/verify-anchor exit 0（5 锚点真实）；step_enforce 本地/--base origin/main exit 0 且 digest_bound=1；console/repo_stats 一致；private/grandfather/ci_coverage/rework/blackbox/wiring/roadmap/diff --cached --check 均 exit 0 | §6 命令输出/退出码 |
| C 站静态 fail-closed 验证 | 通过（仅报 `entrypoint_metric_value_missing` + `entrypoint_metrics_json_missing`） | `~/arc-p402-src` preflight 输出 |
| C 站结构读取验证 | 通过（`runs/results.json` conditions=6；`metric_contract.per_condition_count=6`；无 fallback WARNING） | `~/arc-runs/p402-onsite-stage12/stage-12/` |
| C 站受控入口 Stage 12 | 契约路径通过（真实基线运行仅余既有 P-247 `metric_not_better_than_baseline` 失败，见偏差 D-1；隔离基线门副本 `ok=true` 且产出 `metric_declaration.json`） | `p402-onsite-stage12`（真实基线）/ `p402-contract-smoke-stage12`（隔离契约） |
| PR CI | **8/8 通过**（packaging、extras、tests 3.11–3.14、roadmap-coverage、spec-gates） | PR #191 run 50739786884 |

**当前结论**：P-402 S-1..S-6 已实施并完成本地定向/全量回归与 C 站静态/结构/受控入口验证；P-402 三条根因缺口闭合。偏差 D-1：C 站真实实验宏观主指标 264.139 劣于 Stage 11 `baseline=35.0`，Stage 12 在修复契约后正确到达既有 P-247 科学基线门并失败；P-402 不伪造数值、不改该门，后续实验质量/基线口径问题建议另批跟进。

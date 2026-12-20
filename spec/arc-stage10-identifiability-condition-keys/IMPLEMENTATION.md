---
id: arc-stage10-identifiability-condition-keys-IMPLEMENTATION
type: design
version: 1.1
status: verified
date: 2026-12-20
depends: [arc-stage10-identifiability-condition-keys-DESIGN, arc-stage10-identifiability-condition-keys-RESEARCH]
upstream: arc-stage10-identifiability-condition-keys-DESIGN
---

# 实施：Stage 10 可识别性门禁条件键归一化与显式 `plan_ref` 映射

> **Feature**: arc-stage10-identifiability-condition-keys（P-397 根因立项调研 + 机制设计 + 同批 T1 小范围实施）
> **创建日期**: 2026-12-20
> **状态**: verified（S-1/S-2 已落盘，Step 10 读数见 §5-§6；C-20 现场复验见 §7）
> **Spec 步骤**: Step 5-6（实施文档）→ Step 7-8（验收清单）→ Step 9（TDD）→ Step 10（审查验收）
> **基于设计**: [DESIGN.md](./DESIGN.md) §3-§8
> **基于调研**: [RESEARCH.md](./RESEARCH.md) §3-§7

---

## 1. 实施概述与边界

本实施把 P-397 设计的 S-1/S-2 落地为同批 T1 小范围机制更新，顺序 **T1-a S-1 → T1-b S-2**：

| 阶段 | 单元 | 文件 | 目标 |
|---|---|---|---|
| T1-a | S-1 条件键确定性归一化 | [identifiability.py](../../researchclaw/pipeline/identifiability.py) | 新增 `IDENTIFIABILITY_CONDITION_KEY_NORMALIZATION_ENABLED=True` 与 `canonical_condition_key`；在 `identifiability_issues` 的 plan 条件成员解析中按 exact → canonical → alias 顺序匹配；保留原错误码/文案/空 plan 跳过与 fail-closed |
| T1-b | S-2 显式 `plan_ref` 映射与提示词契约 | [identifiability.py](../../researchclaw/pipeline/identifiability.py)、[shared.py](../../researchclaw/prompts/shared.py) | 新增 `IDENTIFIABILITY_PLAN_REF_MAPPING_ENABLED=True`、`blueprint_condition_aliases`；`evaluate_blueprint` 提取蓝图 `conditions[].plan_ref` 别名表并传入 `identifiability_issues(condition_aliases=...)`；`shared.py` 蓝图 §13 与 YAML 示例要求 `plan_ref` 逐字复制 plan 原始条件名 |

**边界**：零新增第三方依赖；不改退出码/门禁/pre-commit/CI/`identifiability_report.json` 键集合；不改 P-367 错误码/subject/detail 与 20 例语料语义；不改 `stage10_alignment._plan_conditions`（D-3/U-4）；不改 `experiment_design` plan 命名要求；不修改 P-396/P-395/P-393 等既有机制；不做模糊语义匹配。

## 2. 任务拆解与实施顺序

1. **T1-a（S-1）**：先在 [test_p397_identifiability_condition_keys.py](../../tests/test_p397_identifiability_condition_keys.py) 写 `TestS1CanonicalConditionKeys` 6 例；在 `identifiability.py` 添加常量/纯函数/resolver 与 `identifiability_issues` 接入；新测试转绿。
2. **T1-b（S-2）**：写 `TestS2PlanRefMapping` 8 例；添加 `blueprint_condition_aliases`、`evaluate_blueprint` wiring、`identifiability_issues(condition_aliases=...)`；更新 `shared.py` §13 与示例；新测试转绿。
3. **回归**：12 个 identifiability/alignment 相关测试文件定向回归（190 passed）→ 全量 pytest（5547 passed / 6 既有环境性失败 / 111 skipped）。
4. **Step 10**：补 CHECKLIST，更新 RESEARCH/DESIGN 状态与 P-397 session digest8，刷新 PROGRESS/派生视图并跑全门禁；后续 C 站复验另行安排（C-20）。

## 3. 改动清单

| 文件 | 改动类型 | 说明 |
|---|---|---|
| `researchclaw/pipeline/identifiability.py` | 改 | 导入 `re`/`unicodedata`；新增 `IDENTIFIABILITY_CONDITION_KEY_NORMALIZATION_ENABLED=True`、`IDENTIFIABILITY_PLAN_REF_MAPPING_ENABLED=True`、`_NON_WORD_RUN`；新增 `canonical_condition_key`（NFKC→strip→τ/Τ→`tau`→casefold→`[\\W_]+`→`_`折叠去首尾）、`blueprint_condition_aliases`（`conditions` 列表/映射条目 `name/id` + `plan_ref`，畸形跳过、重复首个优先）、`_condition_ref_resolver`（exact→canonical→alias；别名目标必须存在于 plan，S-1/S-2 开关独立；S-1 开启时同时构建标准化别名键）；`identifiability_issues` 增加 keyword-only `condition_aliases` 参数并改用 resolver；`evaluate_blueprint` 在 S-2 开启时提取蓝图别名并传入 |
| `researchclaw/prompts/shared.py` | 改 | 蓝图 Requirements §13 增加 `conditions` 每个条目必须具备 `plan_ref`（逐字复制 plan 条件名；`controls.*.condition_ref`/`baselines` 仍引用条件 `name`）；YAML 示例 `conditions` 条目增加 `plan_ref: ExactPlanConditionName` |
| `tests/test_p397_identifiability_condition_keys.py` | 新增 | 14 个测试（S-1 6、S-2 8），覆盖 canonical 规则、C-19 4 issue 清零/关闭复现、未匹配 fail-closed、空 plan 跳过、plan 原始列表保持、语义压缩消融 `plan_ref` 映射、开关四组合、别名目标缺失 fail-closed、畸形/无 plan_ref 兼容、report schema 不变、prompt 源守卫 |

## 4. 单元实现详情

### 4.1 S-1 条件键确定性归一化（T1-a）

- `canonical_condition_key` 规则与 DESIGN §3.1 一致：`CUSUM`→`cusum`、`EWMA`→`ewma`、`tau-KL coarse screening`/`τ-KL coarse screening`→`tau_kl_coarse_screening`、`remove tau-KL coarse screening`→`remove_tau_kl_coarse_screening`；标点/空返回 `""`；不删除 `use ... instead of ...` 等停用词。
- `plan_conditions` 公开返回值保持原始字符串列表不变；归一化仅在 resolver 内使用；C-19 实际 plan 列表下 4 条 issue 清零；未匹配仍输出原错误码，空 `plan_conditions` 仍跳过引用检查。
- `IDENTIFIABILITY_CONDITION_KEY_NORMALIZATION_ENABLED=False` 时恢复 C-19 的 4 条 issue（`test_normalization_switch_off_restores_c19_issues`）。

### 4.2 S-2 显式 `plan_ref` 映射与提示词契约（T1-b）

- `blueprint_condition_aliases` 从蓝图 `conditions` 提取 `{condition name/id: plan_ref}`；非 `Mapping`/空值条目静默跳过，重复 name 保留首个，不抛异常。
- `evaluate_blueprint` 在开关开启时把别名表传给 `identifiability_issues`；resolver 查 alias 时兼容原始 ref 与（S-1 开启时）`canonical_condition_key(ref)`，并验证 `plan_ref` 目标本身存在于 plan（exact 或 normalized），防止 `plan_ref` 指向不存在条件时误通过。
- 开关组合经测试：默认（S-1+S-2）语义压缩消融 `use Euclidean embedding instead of Frechet` ↔ `euclidean_embedding_instead_of_frechet` 通过；仅 S-1 时仍 fail（`identifiability_baseline_not_in_plan`）；S-1 关/S-2 开且名称精确时可借助 alias 通过；双关时恢复 C-19 4 issue。
- `shared.py` 蓝图提示词 §13 与 YAML 示例已同步 `plan_ref` 要求/配对；未改 `experiment_design` 命名提示词，未新增 schema 必填校验，旧蓝图无 `plan_ref` 仍兼容。

## 5. 偏差与实施决策（D-1..D-3）

| 编号 | 偏差 / 决策 | 原因与影响 |
|---|---|---|
| D-1 | `_condition_ref_resolver` 在 S-1 开启时预构建标准化别名键（原始 key + `canonical_condition_key(key)`），而 DESIGN §3.2 描述为查询时用 `canonical(ref)` 查 map | 等价扩展：允许条件 ID 本身存在大小写/分隔符差异时仍能通过 canonical 键命中 `plan_ref`；当 S-1 关闭时只保留原始 key 精确查找，保持开关独立语义；不影响 fail-closed 与错误码 |
| D-2 | S-2 仅在 `shared.py` 蓝图 §13 与 YAML 示例增加 `plan_ref` 要求，未改 `experiment_design`/strict retry 提示词，未增加蓝图 schema 必填校验 | 与 DESIGN §3.2 一致：plan 名称仍可读；旧蓝图/旧 prompt 测试零回归；映射缺失时由 S-1 归一化/精确匹配兜底，不硬失败 |
| D-3 | 未修改 `stage10_alignment._plan_conditions`/`_code_conditions`，未新增诊断/报告字段 | 按 DESIGN §3.3 D-3 与 U-4 裁决：避免 alignment `condition_count_low` 因 `REGISTRY` 不匹配产生误报；保持 `identifiability_report.json` 既有键集合（P-367 精确断言）与 gate 语义不变 |

## 6. 测试与门禁读数

### 6.1 测试结果

| 范围 | 命令 | 结果 |
|---|---|---|
| P-397 新测试 | `python -m pytest tests/test_p397_identifiability_condition_keys.py -q` | **14 passed**（0.74s） |
| 定向回归 | `python -m pytest tests/test_p397_identifiability_condition_keys.py tests/test_p367_identifiability_gate_u3.py tests/test_p363_identifiability_gate.py tests/test_p368_identifiability_draft_review.py tests/test_p372_onsite_identifiability_fixes.py tests/test_p373_identifiability_execution_path.py tests/test_p374_stage09_plan_recovery.py tests/test_p380_eval_scenario_contract.py tests/test_p381_eval_scenario_templates.py tests/test_p382_eval_quality_report.py tests/test_p383_eval_not_identifiable_scope.py tests/test_stage10_alignment.py -q` | **190 passed**（20.54s） |
| 全量 pytest | `python -m pytest -q` | **5547 passed / 6 failed / 111 skipped**（320.80s）；6 项均为既有环境性失败（`test_hitl_advanced.py::TestHookRegistry::test_shell_hooks` WinError 193、`test_memory_system.py::TestEmbeddings` 4 项 Keras3/tf-keras、`test_rc_sentinel.py::TestSentinelScript::test_sentinel_script_is_valid_bash` Windows bash 路径），相对 P-396 基线 `5533 passed / 6 failed / 111 skipped` 净增 14 passed、无新增失败 |

### 6.2 门禁读数

| 门禁 | 读数 |
|---|---|
| `dc_validator`（P-397 4 文档：RESEARCH/DESIGN/IMPLEMENTATION/CHECKLIST） | 4 文件，0 结果，0 违规 |
| `step-gate --session specwf-p397-identifiability-condition-keys --expect research design implement verify finalize` | pass（受控回边 verify/finalize 重入） |
| `verify-anchor --session specwf-p397-identifiability-condition-keys` | 全真实，0 失效 |
| `step_enforce`（本地 + `--base main`） | pass（P-397 8 文档 digest 绑定：identifiability-condition-keys 4 + config-contract-and-probe-config 4） |
| `console_gen --check` / `repo_stats.py --check` | 与源一致（P 批次=392） |
| `private_config_check` | exit 0 |
| `grandfather_gate` | grandfathered=0 expired=0 violations=0 |
| `ci_coverage_check` | 覆盖闭合：L=320，R=0，C=320 |
| `rework_graph_check` | PASS（sessions=418，登记表自洽、孤儿扫描为空） |
| `blackbox_check` / `code_agent_wiring_check` / `roadmap_coverage_check` | module=ok/console=skip；wiring PASS；roadmap missing=0 |
| `git diff --cached --check` | pass |

## 7. C-20 现场复验记录（2026-12-20）

> 现场：`<C-STATION-HOST>`，`~/arc-p397-src`（commit `a759b84` 的 `git archive` 包），run `~/arc-runs/p397-onsite-stage10`（2026-12-20 01:45:16–02:36:23 CST，3066.7 s / 52,629,645 tokens）。基线：`p396-onsite-stage10`（Stage 01–09 复制，清理 stage-10/attempts/stage-10 与旧 manifest）。只读产物：`stage_verdict.json`、`identifiability_report.json`、`gate_report.json`、`architecture_spec.yaml`、`integration_probe.json`、`decision.json`、`experiment/results.json`、`stage-09/exp_plan.yaml`。

| 项 | 读数 |
|---|---|
| 结果 | `status=done`, `verdict=pass`, `exit_class=ok`, `decision=proceed` |
| Gates | alignment/metric_scan/smoke/probe/entrypoint/evidence/identifiability/grant 全 **pass**（8/8） |
| 部署自检 | `IDENTIFIABILITY_CONDITION_KEY_NORMALIZATION_ENABLED=True`、`IDENTIFIABILITY_PLAN_REF_MAPPING_ENABLED=True`；`shared.py` 含 `plan_ref` 逐字复制要求与示例 |
| S-2 现场 | `architecture_spec.yaml` 8 条 `conditions` 均含 `plan_ref`，且 `name`/`plan_ref` 逐字等于 `exp_plan.yaml` 原始条件名（3 proposed + 2 baselines + 3 ablations）；旧 snake_case 命名漂移未复现 |
| Identifiability | `identifiability_report.json`：`status=pass`, `issue_count=0`, `codes=[]`；旧 C-19 4 条 `not_in_plan` 清零 |
| Probe | `integration_probe.json` `ok=true` |
| Repair | accepted `monitors.py`/`main.py`，rejected `config.py`/`data.py`/`models.py`，`last_reason=truncated`，`rounds=9`；入口契约 `main.py` silent_except_pass 已标注修复 |
| 执行 | `experiment/results.json` 含 8 条件 × 3 seeds |

**结论**：P-397 两开关部署启用；C-20 Stage 10 全 8 门禁通过，`identifiability` 不再报 `not_in_plan`。现场读数详见 [CHECKLIST.md §7](./CHECKLIST.md#7-c-20-现场复验记录2026-12-20)。

## 8. 遗留与后续

- P-397 本批完成代码 + 测试 + RESEARCH/DESIGN/IMPLEMENTATION/CHECKLIST + PROGRESS/session/派生视图；C-20 现场复验已执行并通过（§7）。
- 若后续出现其他条件引用位置或需统一 alignment 条件计数口径，按 D-3/U-4 另立批次处理。
- 本地 commit `a759b84`（P-397 代码/测试/文档），未 push；C-20 文档登记改动未提交。工作区既有未跟踪 `researchclaw/data/code_search_cache/` 未触碰。

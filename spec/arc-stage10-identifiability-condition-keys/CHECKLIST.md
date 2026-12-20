---
id: arc-stage10-identifiability-condition-keys-CHECKLIST
type: design
version: 1.1
status: accepted
date: 2026-12-20
depends: [arc-stage10-identifiability-condition-keys-IMPLEMENTATION]
upstream: arc-stage10-identifiability-condition-keys-IMPLEMENTATION
---

# 验收清单：Stage 10 可识别性门禁条件键归一化与显式 `plan_ref` 映射

> **Feature**: arc-stage10-identifiability-condition-keys（P-397 根因调研 + 机制设计 + 同批 T1 小范围实施）
> **创建日期**: 2026-12-20
> **状态**: accepted（S-1/S-2 已实施；Step 10 验收与门禁读数见 §5-§6；C-20 现场复验见 §7）
> **Spec 步骤**: Step 7-8（验收清单/一致性）→ Step 9（TDD）→ Step 10（审查验收）
> **基于设计**: [DESIGN.md](./DESIGN.md) §3-§8
> **基于实施**: [IMPLEMENTATION.md](./IMPLEMENTATION.md) §3-§6

---

## 1. 功能验收清单（S-1..S-2）

### 1.1 S-1 条件键确定性归一化

- [x] **C-1 `canonical_condition_key` 规则确定且覆盖 C-19 形态**
  - DoR：`identifiability_issues` 精确匹配 raw plan 名称，`CUSUM` 与 `cusum` 不匹配。
  - DoD：`CUSUM`→`cusum`、`EWMA`→`ewma`、`tau-KL coarse screening`/`τ-KL coarse screening`→`tau_kl_coarse_screening`、`remove tau-KL coarse screening`→`remove_tau_kl_coarse_screening`；空/标点输入返回 `""`。
  - 证据：`tests/test_p397_identifiability_condition_keys.py::TestS1CanonicalConditionKeys::test_canonical_condition_key_rules`；[IMPLEMENTATION.md](./IMPLEMENTATION.md) §4.1

- [x] **C-2 C-19 4 条 issue 在默认配置下清零**
  - DoR：C-19 fixture 产出 4 条 `identifiability_control_not_in_plan`/`identifiability_baseline_not_in_plan`。
  - DoD：`identifiability_issues` 对 `CUSUM/EWMA/tau-KL/remove tau-KL` 与 snake_case refs 返回空；`evaluate_blueprint` 可通过。
  - 证据：`TestS1CanonicalConditionKeys::test_c19_fixture_four_issues_cleared_with_normalization`

- [x] **C-3 未匹配仍 fail-closed，错误码/subject/detail 不变**
  - DoR：存在“归一化可能放宽真正缺失条件”的风险。
  - DoD：`missing_condition` 仍产出原 `identifiability_baseline_not_in_plan`，subject=`missing_condition`，detail 含 `not one of the planned conditions`。
  - 证据：`TestS1CanonicalConditionKeys::test_unmatched_ref_still_fail_closed`

- [x] **C-4 S-1 回退开关恢复 C-19 旧行为；空 plan 仍跳过；plan 原始列表保持**
  - DoR：无独立回退开关或归一化可能改写 plan_conditions 返回值。
  - DoD：`IDENTIFIABILITY_CONDITION_KEY_NORMALIZATION_ENABLED=False` 时 C-19 fixture 恢复 4 条 issue；`plan_conditions=[]` 仍返回空 issues；`plan_conditions(yaml)` 返回未改写的原始名称列表。
  - 证据：`TestS1CanonicalConditionKeys::{test_normalization_switch_off_restores_c19_issues,test_empty_plan_conditions_still_skip_reference_checks,test_plan_conditions_raw_list_is_preserved}`

### 1.2 S-2 显式 `plan_ref` 映射与提示词契约

- [x] **C-5 语义压缩消融可通过 `plan_ref` 映射**
  - DoR：`use Euclidean embedding instead of Frechet` 与 `euclidean_embedding_instead_of_frechet` 仅靠 slug/归一化不匹配。
  - DoD：蓝图 `conditions` 条目 `{name, plan_ref}` 在双开关默认下 `evaluate_blueprint` pass；仅 S-1 无 S-2 时仍 fail；S-1 关/S-2 开且名称精确时 pass。
  - 证据：`TestS2PlanRefMapping::{test_semantic_ablation_resolves_with_both_switches,test_semantic_ablation_requires_s2_alias_when_s1_enabled,test_s2_alias_works_with_s1_off_for_exact_names}`；[IMPLEMENTATION.md](./IMPLEMENTATION.md) §4.2

- [x] **C-6 `plan_ref` 目标不存在时 fail-closed**
  - DoR：alias 映射可能无条件放行。
  - DoD：`plan_ref:"condition not in plan"` 时仍 fail，`identifiability_baseline_not_in_plan` 在 codes 中。
  - 证据：`TestS2PlanRefMapping::test_alias_target_missing_from_plan_is_fail_closed`

- [x] **C-7 缺失/畸形 `plan_ref` 与旧蓝图兼容**
  - DoR：新增字段可能破坏旧蓝图的 identifiability 检查。
  - DoD：`blueprint_condition_aliases` 对非 mapping/缺 `plan_ref` 条目返回 `{}` 不抛异常；无 `plan_ref` 的蓝图在精确 plan 一致时 pass。
  - 证据：`TestS2PlanRefMapping::test_missing_or_malformed_plan_ref_falls_back_cleanly`

- [x] **C-8 S-2 回退开关与双关恢复 C-19；report schema 不变**
  - DoR：S-2 别名逻辑可能泄漏到关闭状态或改变报告字段。
  - DoD：`IDENTIFIABILITY_PLAN_REF_MAPPING_ENABLED=False` 时即使直接传入 `condition_aliases` 也忽略并报 `identifiability_baseline_not_in_plan`；双关时 C-19 4 条 issue 复现，`write_identifiability_report` payload 键集合保持既有 7 键。
  - 证据：`TestS2PlanRefMapping::{test_s2_switch_off_ignores_aliases_even_when_passed,test_both_switches_off_reproduce_c19_and_report_schema}`

- [x] **C-9 蓝图提示词与示例要求 `plan_ref` 配对**
  - DoR：提示词示例只展示 snake_case 条件名，未要求 plan_ref。
  - DoD：`shared.py` 源码含 `plan_ref` 要求、`copied verbatim` 约束与 `ExactPlanConditionName` 示例。
  - 证据：`TestS2PlanRefMapping::test_blueprint_prompt_requires_plan_ref_and_shows_pairing`

## 2. 非功能 / 红线验收

- [x] **C-10 零新依赖、不改退出码/门禁/既有机制**
  - DoD：仅用 stdlib `re`/`unicodedata`；未改 `exit_codes.py`/`RETRYABLE_EXIT_CLASSES`/`gate_registry`/CI；未改 `stage10_alignment._plan_conditions`/`_code_conditions`、P-396/P-395/P-393 等既有机制；定向回归 190 passed。
- [x] **C-11 两个开关独立且双关逐字恢复旧行为**
  - DoD：S-1/S-2 四组合有测试覆盖（含 S-1 关/S-2 开、S-1 开/S-2 关、双关）；双关时 C-19 4 issue 与 report schema 不变；无新增日志/诊断/报告字段。
- [x] **C-12 全量测试无新增失败、实现与设计一致**
  - DoD：全量 `5547 passed / 6 failed / 111 skipped`（6 项与 P-396 基线相同）；实现记录 D-1..D-3（标准化别名键预构建、仅 shared.py 提示词、alignment 不变）；未触碰既有未跟踪缓存；无私网 IP/凭证（C 站用 `<C-STATION-HOST>`）。

## 3. 偏差记录（D-1..D-3）

与 [IMPLEMENTATION.md](./IMPLEMENTATION.md) §5 一致：

- D-1：S-1 开启时 resolver 预构建标准化别名键（原始 key + canonical key），与 DESIGN §3.2 查询时归一化等价；S-1 关闭时保持原始 key 匹配。
- D-2：S-2 仅更新 `shared.py` 蓝图提示词与示例，不新增 schema 必填校验；旧蓝图无 `plan_ref` 继续兼容。
- D-3：保留 `stage10_alignment._plan_conditions` 原语义，不改 `identifiability_report.json` 既有键集合；U-4 按 DESIGN §3.3 非目标处理。

## 4. 未覆盖 / 后续

- C 站现场复验（验证 `identifiability` 命名漂移在真实随机生成下通过）已执行并登记为 C-20（见 §7）；Stage 10 全 8 门禁 pass。
- 若后续出现其他条件引用位置（如 future evaluation_scenario 条件）或需统一 alignment 条件计数口径，另立批次处理（D-3/U-4）。
- 本地 commit `a759b84`（P-397 代码/测试/文档），未 push；C-20 文档登记改动未提交。

## 5. 测试与门禁读数

| 项 | 读数 |
|---|---|
| 新测试 | `tests/test_p397_identifiability_condition_keys.py`：14 passed（0.74s） |
| 定向回归 | 12 个 identifiability/alignment 相关测试文件：190 passed（20.54s） |
| 全量 pytest | 5547 passed / 6 failed（既有环境性）/ 111 skipped（320.80s） |
| `dc_validator` | 4 文件，0 结果，0 违规 |
| `step-gate` / `verify-anchor` / `step_enforce` | P-397 step-gate pass（受控回边）；verify-anchor 全真实 0 失效；step_enforce 本地/`--base main` pass（P-397 8 文档 digest 绑定一致） |
| console/repo_stats/private/grandfather/ci_coverage/rework/blackbox/wiring/roadmap | 全绿：console 与源一致；repo_stats 一致（P 批次=392）；private exit 0；grandfather 0 violations；ci_coverage L=320/R=0/C=320；rework PASS sessions=418；blackbox module ok/console skip；wiring PASS；roadmap missing=0 |
| `git diff --cached --check` | pass |

## 6. 结论

S-1 确定性条件键归一化与 S-2 显式 `plan_ref` 映射/提示词契约已按 DESIGN 落地，14 个新测试、190 个定向回归与全量基线对比通过（5547 passed / 6 既有环境性失败 / 111 skipped，无新增失败），两个独立回退开关与偏差 D-1..D-3 已记录，所有门禁通过。C-20 现场复验（`p397-onsite-stage10`）Stage 10 全 8 门禁 pass、`identifiability` 0 issue，见 §7。本批 P-397 完成。

## 7. C-20 现场复验记录（2026-12-20）

> 现场：`<C-STATION-HOST>`，部署树 `~/arc-p397-src`（commit `a759b84` 的 `git archive` 包，无 `.git`），run `~/arc-runs/p397-onsite-stage10`，日志 `p397-stage10.log`（2026-12-20 01:45:16–02:36:23 CST，3066.7 s / 52,629,645 tokens，cost $0.0）。只读取证，不修改原 run。基线来源：`p396-onsite-stage10`（Stage 01–09 复制，清理 stage-10/attempts/stage-10 与旧 manifest；复制历史 `run_mandate.json` 属 `g7-baseline-p346` 已知告警，不影响 Stage 10 判定）。

| 项 | 现场读数 |
|---|---|
| Stage 10 结果 | `status=done`, `verdict=pass`, `exit_class=ok`, `decision=proceed`, `elapsed_sec=3066.677`, `tokens=52,629,645` |
| Gates | `alignment=pass`, `metric_scan=pass`, `smoke=pass`, `probe=pass`, `entrypoint=pass`, `evidence=pass`, `identifiability=pass`, `grant=pass`（8/8 pass） |
| Probe | `integration_probe.json` `ok=true` |
| 部署自检 | P-397 源码开关 `IDENTIFIABILITY_CONDITION_KEY_NORMALIZATION_ENABLED=True`、`IDENTIFIABILITY_PLAN_REF_MAPPING_ENABLED=True`（`identifiability.py` L40-41）；`shared.py` 含 `plan_ref` 逐字复制要求（L976）与 `ExactPlanConditionName` 示例（L1154） |
| S-2 提示词契约 | 现场 `architecture_spec.yaml` 顶层 `conditions` 共 8 条，每条 `name` 与 `plan_ref` 均为 Stage 09 `exp_plan.yaml` 原始条件名的逐字复制：`tau-KL coarse screening`、`Frechet adjoint state changepoint detector`、`hierarchical drift monitor`（proposed 3）；`CUSUM`、`EWMA`（baselines 2）；`remove tau-KL coarse screening`、`remove Frechet adjoint state detector`、`use Euclidean embedding instead of Frechet`（ablations 3） |
| Identifiability | `identifiability_report.json`：`status=pass`, `issue_count=0`, `codes=[]`, `tolerance_ratio_threshold=0.2`；旧 C-19 的 4 条 `not_in_plan` 清零 |
| 匹配路径说明 | 蓝图 `conditions[].name` 与 `plan_ref` 逐字等于 plan 原始名，resolver exact 分支即全部命中；S-1 归一化与 S-2 alias 作为兜底开启但本轮无需触发 |
| CodeAgent / Repair | `CodeAgent.generate()` 9 LLM calls、1 sandbox run、score 1.00；`repair_trace.jsonl` accepted `monitors.py`/`main.py`，rejected `config.py`/`data.py`/`models.py`，`last_reason=truncated`，`rounds=9`；入口契约初检命中 `main.py` silent_except_pass 并标注修复 |
| 实验执行 | `experiment/results.json` `conditions` 含全部 8 个条件 × 3 seeds（`precision` 汇总；`use Euclidean...` seed 1 为 0.5，其余 0.0） |

**结论**：P-397 部署启用且 Stage 10 在真实随机生成下通过全部 8 个门禁；C-19 的 `identifiability` 4 条 `not_in_plan` 不再复现，`probe` 继续通过。

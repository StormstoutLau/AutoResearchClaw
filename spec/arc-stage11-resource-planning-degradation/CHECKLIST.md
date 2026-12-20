---
id: arc-stage11-resource-planning-degradation-CHECKLIST
type: design
version: 1.1
status: accepted
date: 2026-12-20
depends: [arc-stage11-resource-planning-degradation-IMPLEMENTATION]
upstream: arc-stage11-resource-planning-degradation-IMPLEMENTATION
---

# 验收清单：Stage 11 资源规划输出预算/截断可见化与指标期望当前 schema 适配

> **Feature**: arc-stage11-resource-planning-degradation（P-398 根因立项调研 + 机制设计 + 同批 T1 小范围实施）
> **创建日期**: 2026-12-20
> **状态**: accepted（S-1..S-4 已实施；测试与门禁读数见 §5；C 站 Stage 11/12 复验见 §7）
> **Spec 步骤**: Step 7-8（验收清单/一致性）→ Step 9（TDD）→ Step 10（审查验收）
> **基于设计**: [DESIGN.md](./DESIGN.md) §3-§9
> **基于实施**: [IMPLEMENTATION.md](./IMPLEMENTATION.md) §3-§6

---

## 1. 功能验收清单（S-1..S-4）

### 1.1 S-1 提示词显式输出预算

- [x] **C-1 ML/HEP `resource_planning` 显式 `max_tokens=8192`**
  - DoR：两套提示词缺 `max_tokens`，`PromptManager.for_stage` 返回 None 落默认 4096。
  - DoD：ML 与 HEP 两域 `PromptManager.max_tokens("resource_planning")==8192` 且 `json_mode` 仍 True；其他阶段断言不变。
  - 证据：`tests/test_rc_prompts.py::TestPromptManagerDefaults::test_resource_planning_has_explicit_max_tokens`；[IMPLEMENTATION.md](./IMPLEMENTATION.md) §4.1

### 1.2 S-2 截断/空响应检测与有界恢复

- [x] **C-2 截断首响→升级预算重试恢复**
  - DoR：首次 `truncated=True/finish_reason="length"`（content 空），第二次合法 tasks。
  - DoD：调用 `max_tokens` 序列 `[8192, 16384]`；`schedule._meta.source="model"`、`degraded=False`、`attempts=2`、`max_tokens_tried=[8192,16384]`、末次 `finish_reason/truncated/completion_tokens` 正确；WARNING 记录首次失败 `(truncated)`。
  - 证据：`tests/test_p398_resource_planning_degradation.py::TestS2TruncationRecovery::test_truncated_first_attempt_retries_with_escalated_budget`

- [x] **C-3 持续错误 schema 有界重试与模板回退**
  - DoR：模型多次返回可解析但缺 `tasks` 的对象。
  - DoD：最多调用 2 次（`[8192,16384]`），最终模板 2 任务、`source="template"`、`degraded=True`、`fallback_reason="missing_tasks"`；既有 `TestResourcePlanningFallback` 仍 PASS。
  - 证据：`TestS2TruncationRecovery::test_repeated_wrong_schema_bounded_fallback`；`tests/test_rc_executor.py::TestResourcePlanningFallback::test_wrong_schema_falls_back_to_template`

- [x] **C-4 最低预算保护（提示词缺失时不落 4096）**
  - DoR：构造 `sp.max_tokens=None`。
  - DoD：首次请求 `max_tokens==8192`，合法 tasks 一次成功；`_meta.attempts=1`、`max_tokens_tried=[8192]`。
  - 证据：`TestS2TruncationRecovery::test_minimum_budget_protection_when_prompt_max_tokens_missing`

- [x] **C-5 S-2 开关关闭恢复单次调用/无预算保护**
  - DoR：`RESOURCE_PLANNING_TRUNCATION_RECOVERY_ENABLED=False`。
  - DoD：仅 1 次调用且透传原始 `sp.max_tokens`（桩为 None 时不传 `max_tokens`）；模板回退 + DONE，`_meta.attempts=1`。
  - 证据：`TestS2TruncationRecovery::test_recovery_switch_off_single_call_without_protection`

### 1.3 S-3 降级语义可见化

- [x] **C-6 模型失败回退记录降级元数据与 ERROR**
  - DoR：模型调用失败但最终模板回退。
  - DoD：`_meta` 含 `source="template"`、`degraded=True`、`fallback_reason="truncated"`、`attempts=2`、`max_tokens_tried=[8192,16384]`、`finish_reason="length"`、`truncated=True`、`completion_tokens=4096`；不含 content/prompt 键；ERROR 日志含 `fell back to template (truncated)`。
  - 证据：`tests/test_p398_resource_planning_degradation.py::TestS3DegradedMarker::test_model_failure_records_degradation_metadata`

- [x] **C-7 `llm=None` 模板模式与模型失败降级区分**
  - DoR：离线/测试路径不应误报为模型失败降级。
  - DoD：`source="template"`、`degraded=False`、`fallback_reason="llm_unavailable"`、`attempts=0`、`max_tokens_tried=[]`，无 ERROR 日志。
  - 证据：`TestS3DegradedMarker::test_llm_unavailable_template_mode_is_not_degraded`

- [x] **C-8 S-3 开关关闭恢复精确 `_meta`**
  - DoR：`RESOURCE_PLANNING_DEGRADED_MARKER_ENABLED=False`。
  - DoD：`_meta == {"source": "template"}`，无新增字段、无 ERROR 日志。
  - 证据：`TestS3DegradedMarker::test_marker_switch_off_restores_exact_meta`

### 1.4 S-4 指标期望当前 schema 适配

- [x] **C-9 现场当前 schema 夹具解析**
  - DoR：当前 Stage 09 plan（`metric_definition/metrics/baselines/proposed_methods/ablations/controls/power`）。
  - DoD：默认开 → `metric=="precision"`、`expected_conditions==8`、`direction/baseline/canary is None`；`plan_metric(plan)=="precision"`。
  - 证据：`tests/test_p398_resource_planning_degradation.py::TestS4MetricExpectationCurrentSchema::test_onsite_current_schema_fixture`

- [x] **C-10 旧 schema 零回归**
  - DoR：既有 `TestMetricExpectation.PLAN` 旧单数/嵌套键。
  - DoD：S-4 开启时返回值逐字 `{accuracy, higher, 0.0, 0.5, 2}`。
  - 证据：`TestS4MetricExpectationCurrentSchema::test_old_schema_is_unchanged`；`tests/test_metric_contract.py::TestMetricExpectation`

- [x] **C-11 `metric_definition.name` 回退与 `plan_metric()` 优先**
  - DoR：`metric_definition.name` 与 `metrics[0]` 可能冲突（U-2）。
  - DoD：无 `metrics` 时 `metric` 取非占位 `metric_definition.name`；有 `metrics` 时优先 `plan_metric()`；占位符 `primary_metric` 不采纳。
  - 证据：`TestS4MetricExpectationCurrentSchema::test_metric_definition_name_fallback_and_metrics_priority`

- [x] **C-12 条件并集去重/异常条目/controls 兜底**
  - DoR：三列表含重复、空白、dict `condition_ref/name/id`、非字符串条目；仅 controls 的 plan。
  - DoD：三列表并集去重为 5（controls 额外 ref 不计入）；纯 controls 为 2，重复 ref 去重为 1；现场夹具 8。
  - 证据：`TestS4MetricExpectationCurrentSchema::test_condition_union_dedup_and_controls_fallback`

- [x] **C-13 方向仅读显式声明，不按指标名猜测**
  - DoR：plan 含 `precision` 但无方向键。
  - DoD：无方向键 → `direction is None`；顶层 `higher_is_better: true` → `"higher"`；`metric_definition.direction: higher` → `"higher"`；`higher_is_better: false` → `"lower"`；`metric_direction: minimize` → `"minimize"`；顶层 `direction: lower` → `"lower"`。
  - 证据：`TestS4MetricExpectationCurrentSchema::test_direction_only_from_explicit_declarations`

- [x] **C-14 非空 plan 全 null 告警 / 空 plan 不告警**
  - DoR：非空但无任何指标契约的 plan；空 YAML/空 mapping。
  - DoD：非空无指标 → 五键全 null 且 WARNING 含 `entirely null`；`""` 与 `"{}"` 不告警且不抛异常。
  - 证据：`TestS4MetricExpectationCurrentSchema::test_non_empty_all_null_plan_warns_but_empty_does_not`

- [x] **C-15 S-4 开关关闭恢复现场全 null 与旧 schema**
  - DoR：`METRIC_EXPECTATION_CURRENT_SCHEMA_ENABLED=False`。
  - DoD：现场夹具五键全 null；旧 schema 仍正常解析 `accuracy/2`。
  - 证据：`TestS4MetricExpectationCurrentSchema::test_switch_off_restores_null_and_old_schema`

## 2. 非功能 / 红线验收

- [x] **C-16 零新依赖、不改退出码/门禁/既有机制**
  - DoD：仅用 stdlib/PyYAML/仓内既有函数；未改 `exit_codes.py`/`RETRYABLE_EXIT_CLASSES`/`gate_registry`/CI；未改 `_chat_with_prompt`/`_safe_json_loads` 全局语义、`LLMConfig` 默认值、Stage 09/10 prompt/schema、Stage 12 解析链/阈值；定向与全量无新增失败。
- [x] **C-17 三个开关独立且关闭可逐项恢复**
  - DoD：S-2 关闭单次调用/无保护；S-3 关闭精确 `{"source": ...}` 且无 ERROR；S-4 关闭现场全 null 且旧 schema 正常；S-1 回退为还原两处提示词条目。
- [x] **C-18 既有契约与测试零回归**
  - DoD：`TestResourcePlanningFallback`、`TestMetricExpectation`、`test_p348_metric_contract.py`、`test_rc_prompts.py` 全通过；`schedule.json` 既有 `tasks/total_gpu_budget/_meta.source` 语义与 `metric_expectation.json` 5 键结构不变；实现与设计一致（偏差 D-1..D-3 已记录）；未触碰既有未跟踪缓存；无私网 IP/凭证（C 站写 `<C-STATION-HOST>`）。

## 3. 偏差记录（D-1..D-3）

与 [IMPLEMENTATION.md](./IMPLEMENTATION.md) §5 一致：

- D-1：S-2 关闭时保留旧单次调用/无最低预算保护/可解析 tasks 即接受的基线语义；S-3 标记可独立记录该次响应读数。
- D-2：`llm is None` 模板模式写出完整 `_meta` 形状（零/空默认值），`degraded=False`、`fallback_reason="llm_unavailable"`、无 ERROR。
- D-3：`baseline`/`canary` 复用既有递归旧键读取（已覆盖 `metric_definition.baseline/canary`），条件并集用本地纯函数 `_condition_identity`，不引入 `identifiability` 反向依赖；U-2/U-3 保持未决。

## 4. 未覆盖 / 后续

- Stage 11 仍默认返回 DONE + 显式降级标记（不 fail-closed/不新增门禁）为 U-1 的当前建议（A），未替用户单边改终态；C 站复验结果用于验证该可见降级。
- 方向声明缺口（Stage 09 当前 schema 无方向键 → `direction=None`、Stage 12 仍回退 `minimize` 并落 `metric_declaration.json`）与 `metric_definition.name`（"hierarchical drift detection F1"）vs `metrics[0]`（"precision"）口径冲突仍归 U-2，本批只保证 `expectation.metric` 与 `plan_metric()`/Stage 10 `metric_source` 同口径（`precision`）。
- 邻近提示词阶段缺 `max_tokens` 的批量治理及条件并集 helper 是否上提公共层归 U-3；8192/16384 预算档位与 continuation/thinking 配置归 U-4，按 C 站复验证据再评估。
- P-399 已补充 U-1..U-4 外部/社区案例锚点 S-13..S-32 与决策建议（含 D-399-1..4 证据充分性复核 §6.3.4，见 [RESEARCH.md](./RESEARCH.md) §6.3、[DESIGN.md](./DESIGN.md) §10，含三域 9 阶段缺预算审计与 C 站 8192→16384 证据）；U-1..U-4 仍待契约 owner 裁决，本批不替用户单边落决定。
- 未 commit/push；C 站复验使用新部署目录与新建 run 目录，旧 `p397-onsite-stage10`/`p397-onsite-stage11` 保持不变。

## 5. 测试与门禁读数

| 项 | 读数 |
|---|---|
| 新测试 | `tests/test_p398_resource_planning_degradation.py`：14 passed（0.77s）；`test_rc_prompts.py` 新增 1 例通过 |
| 定向回归 | 5 个相关测试文件：313 passed |
| 全量 pytest | 5562 passed / 6 failed（既有环境性）/ 111 skipped（329.44s） |
| `dc_validator` | 4 文件，0 结果，0 违规 |
| `step-gate` / `verify-anchor` / `step_enforce` | P-398 step-gate pass；verify-anchor 全真实 0 失效；step_enforce 本地/`--base main` pass（P-398 8 文档 digest 绑定） |
| console/repo_stats/private/grandfather/ci_coverage/rework/blackbox/wiring/roadmap | 全绿：console 与源一致；repo_stats 一致（代码 428/139121，测试 326/85346，P 批次=393）；private exit 0；grandfather 0 violations；ci_coverage 覆盖闭合 L=321/R=0/C=321；rework PASS sessions=419；blackbox module ok/console skip；wiring PASS；roadmap missing=0 |
| `git diff --cached --check` | pass |

## 6. 结论

S-1 提示词显式预算 8192、S-2 截断检测与 8192→16384 有界恢复、S-3 降级 `_meta`/ERROR 可见化与 `llm=None` 区分、S-4 当前 Stage 09 schema 适配（`metric=precision`、`expected_conditions=8`、方向不猜测、全 null 告警）已按 DESIGN 落地；14 个新测试与 `test_rc_prompts.py` 新断言通过，定向 313 passed，全量相对 P-397 基线无新增失败；三个独立回退开关与偏差 D-1..D-3 已记录。C 站 Stage 11/12 复验见 §7。

## 7. C 站 Stage 11/12 复验记录（2026-12-20）

> 现场：`<C-STATION-HOST>`，新部署目录 `~/arc-p398-src`（本工作树源码归档解压，含 S-1..S-4；旧 `~/arc-p397-src` 与旧 run 未触碰）；Stage 11 新 run `~/arc-runs/p398-onsite-stage11`（复制 `p397-onsite-stage11` 清理 `stage-11`/`attempts/stage-11`，`--from-stage RESOURCE_PLANNING --to-stage RESOURCE_PLANNING`，18:50:12–18:54:29 CST，256.8 s）；Stage 12 新 run `~/arc-runs/p398-onsite-stage12`（复制 `p398-onsite-stage11` 清理 `stage-12`，`--from-stage EXPERIMENT_RUN --to-stage EXPERIMENT_RUN`，18:55:52–18:56:44 CST，52.1 s）。

| 项 | 现场读数 |
|---|---|
| 部署自检 | `ml.py`/`hep.py` `resource_planning.max_tokens=8192`；S-2/S-3/S-4 三开关 `True`；只读现场 plan 预检 `parse_metric_expectation` → `metric=precision`, `expected_conditions=8`, `direction/baseline/canary=null` |
| Stage 11 结果 | `status=done`, `verdict=pass`, `exit_class=ok`, `decision=proceed`, `gates=[]`, `elapsed_sec=256.76`, `tokens=41230`（含复制历史 `cost_log` 21278；本轮两调用 total_tokens=19952） |
| S-1/S-2 首呼 | `max_tokens=8192` → `prompt_tokens=839`, `completion_tokens=8192`, `finish_reason="length"`, `truncated=true`, `elapsed_sec=120.911`；WARNING `attempt 1/2 failed (truncated) max_tokens=8192 ... parsed_keys=[]`（8192 仍不足） |
| S-2 升级重试 | `max_tokens=16384` → `completion_tokens=10082`, `finish_reason="stop"`, `truncated=false`, `elapsed_sec=135.78`；模型计划解析成功，无模板回退/无 ERROR |
| S-3 `schedule._meta` | `source="model"`, `degraded=false`, `fallback_reason=""`, `attempts=2`, `max_tokens_tried=[8192,16384]`, `finish_reason="stop"`, `truncated=false`, `completion_tokens=10082`；`tasks=27`、`total_gpu_budget=2000`（非模板 2 任务）；`stage-11/llm_calls.jsonl` 2 条 `status=ok` |
| S-4 `metric_expectation.json` | `{"metric":"precision","direction":null,"baseline":null,"canary":null,"expected_conditions":8}`（修复前五键全 null；`metric` 与 `metric_source.json`/`plan_metric()` 一致） |
| Stage 12 结果 | `status=done`, `verdict=pass`, `exit_class=ok`, `decision=proceed`, `gates=[metric_contract pass]`, `elapsed_sec=52.138`, `tokens=0` |
| Stage 12 metric contract | `metric_contract.json`: `ok=true`, `values=[0.0]`, `failures=[]`, `warnings=[]`, `resolved_key="precision"`, `resolved_source="metric_source"`, `layer="mean"`, `matched_candidate="precision"`, `placeholder_seen=false`；`gate_report.json` pass |
| 条件数核查 | Stage 11 `expected_conditions=8` 已写入并被 Stage 12 读取；本轮 sandbox `_project_1/results.json` 仅 `metrics/elapsed_sec/...` 无 `conditions/per_condition` 映射（`structured_results=None`，`runs/results.json` 由 stdout 26 metrics 自动生成），故 `metric_condition_count` 对比分支未触发；无该失败/无误报 |
| 方向 fallback（U-2） | `metric_declaration.json`: `direction="minimize"`, `source="config_fallback"`, `direction_declaration_missing="warn"`；WARNING `metric direction falls back to 'minimize' (config); no blueprint, plan or expectation declared one`（Stage 09/10 无方向声明，expectation direction=null；符合 U-2 预期） |
| 实验执行 | `runs/run-1.json`: `status=completed`, `returncode=0`, `elapsed_sec=51.27`, 26 metrics；stdout 8 条件 × 3 seeds，`use Euclidean...` mean=0.1667、其余 mean=0.0 |

**结论**：S-1..S-4 在现场生效：Stage 11 从五键全 null + 模板静默回退 → 升级 16384 成功输出 27 任务模型计划（`source=model/degraded=false/attempts=2`）+ `metric_expectation` 五键部分恢复（`precision`/8 条件）；Stage 12 `metric_contract` pass、无 `metric_condition_count` 误报；方向 `minimize` 回退与声明告警为 U-2 既有缺口，非本批回归。旧 run/部署树保持不变。


## 8. P-400 / U-2 验收清单（2026-12-20）

- [x] owner 裁决/签核 D-399-1..4 与 A1–A6（DESIGN §10.7）；A1 严格模式失败语义=FAILED；A2 规范字段=`primary_metric`+`direction(maximize|minimize)`；A5 U-2/U-3 分 PR、helper 测试随 P-400。
- [x] Stage 09 三域 + strict retry 提示词要求 `metric_definition.primary_metric`（与 `metrics` 精确匹配）+ 单一 `direction` + 可选 `baseline`/`canary`。
- [x] `plan_metric()`：有效 `primary_metric` 优先于 `metrics[0]`；非法/占位/非成员返回空串，不静默回退。
- [x] `validate_metric_definition()`：合法通过；缺失字段 legacy 兼容；非成员/占位/非法方向/非布尔别名/方向冲突/非数值 baseline/canary 报错。
- [x] Stage 09 集成：非法声明返回 PAUSED、decision=`metric_contract_invalid`、error 含 `E_METRIC_CONTRACT_INVALID`、`plan_meta.json` 记录 outcome/errors；受 `identifiability_gate` 控制。
- [x] Stage 11 `parse_metric_expectation()`：`metric_definition.primary_metric` 权威；非法不回退且 WARNING；`baseline/canary` 覆盖；`direction` 读取（兼容旧别名）；无关嵌套映射隔离；legacy `experiment`/top-level 兼容。
- [x] Stage 12 解析：`resolve_contract_metric()` 返回 `primary_metric`（source=exp_plan）且不静默取 `metrics[0]`；`resolve_contract_direction()` 返回 `metric_definition` 方向（source=exp_plan）。
- [x] condition helper 等价测试：`plan_conditions` 归一化去重集合与 `parse_metric_expectation` `expected_conditions` 计数一致（重复项/字典 condition_ref 样本）。
- [x] 定向测试：95 passed（新增 18）；全量非重型 pytest：**5586 passed / 6 failed（既有 Windows 环境性失败集，无新增）/ 111 skipped**。
- [x] 全部 spec/repo 门禁通过：dc_validator、P-400/P-398/P-399 step-gate、verify-anchor、step_enforce（本地与 --base origin/main）、console_gen/repo_stats、private_config_check、grandfather_gate、ci_coverage_check、rework_graph_check、blackbox_check、code_agent_wiring_check、roadmap_coverage_check、git diff --check。
- [ ] C 站现场复验（可选后续）：应用 P-400 后重跑 Stage 11/12，核对 `metric_expectation.direction != null`、Stage 12 `metric_declaration.source == exp_plan`（不出现 `config_fallback`/`direction_declaration_missing=warn`）、`metric_condition_count` 无误报。

**验收结论**：U-2 核心契约与本地证据闭合；U-1/U-3/U-4 按签核的触发条件/后续批次保持 open；C 站现场复验作为可选遗留项记录，不阻塞本地契约批。

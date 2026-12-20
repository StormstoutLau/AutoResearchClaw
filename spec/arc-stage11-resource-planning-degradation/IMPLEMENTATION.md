---
id: arc-stage11-resource-planning-degradation-IMPLEMENTATION
type: design
version: 1.1
status: verified
date: 2026-12-20
depends: [arc-stage11-resource-planning-degradation-DESIGN, arc-stage11-resource-planning-degradation-RESEARCH]
upstream: arc-stage11-resource-planning-degradation-DESIGN
---

# 实施：Stage 11 资源规划输出预算/截断可见化与指标期望当前 schema 适配

> **Feature**: arc-stage11-resource-planning-degradation（P-398 根因立项调研 + 机制设计 + 同批 T1 小范围实施）
> **创建日期**: 2026-12-20
> **状态**: verified（S-1..S-4 已落盘，测试与门禁读数见 §6；C 站 Stage 11/12 复验见 §7）
> **Spec 步骤**: Step 5-6（实施文档）→ Step 7-8（验收清单）→ Step 9（TDD）→ Step 10（审查验收）
> **基于设计**: [DESIGN.md](./DESIGN.md) §3-§9
> **基于调研**: [RESEARCH.md](./RESEARCH.md) §3-§7

---

## 1. 实施概述与边界

本实施把 P-398 设计的 S-1..S-4 落地为同批 T1 小范围机制更新，顺序 **T1-a（S-1→S-2→S-3 退化 A）→ T1-b（S-4 退化 B）**：

| 阶段 | 单元 | 文件 | 目标 |
|---|---|---|---|
| T1-a | S-1 提示词显式输出预算 | [ml.py](../../researchclaw/prompts/ml.py)、[hep.py](../../researchclaw/prompts/hep.py) | ML/HEP 两套 `resource_planning` 条目增加 `"max_tokens": 8192`（与相邻阶段一致），避免经 `PromptManager.for_stage` 返回 `None` 后落入客户端默认 4096 |
| T1-a | S-2 截断/空响应检测与有界恢复 | [_execution.py](../../researchclaw/pipeline/stage_impls/_execution.py) `_execute_resource_planning` | 新增 `RESOURCE_PLANNING_TRUNCATION_RECOVERY_ENABLED=True`、`RESOURCE_PLANNING_DEFAULT_MAX_TOKENS=8192`、`RESOURCE_PLANNING_RECOVERY_MAX_TOKENS=16384`、`RESOURCE_PLANNING_MAX_CALL_ATTEMPTS=2`；调用层最低预算保护；读取 `resp.truncated`/`resp.finish_reason`/`resp.completion_tokens`；失败后最多 1 次升级到 16384 重试（不改 prompt 文案）；不改 `_chat_with_prompt` 全局重试语义 |
| T1-a | S-3 降级语义可见化 | [_execution.py](../../researchclaw/pipeline/stage_impls/_execution.py) `_execute_resource_planning` | 新增 `RESOURCE_PLANNING_DEGRADED_MARKER_ENABLED=True`；模板回退时 `schedule.json._meta` 记录 `degraded/fallback_reason/attempts/max_tokens_tried/finish_reason/truncated/completion_tokens` 并打 ERROR 日志；`llm=None` 模板模式记为 `degraded=False`、`fallback_reason="llm_unavailable"`；开关关闭恢复 `{"source": source}` 精确形状；默认仍返回 `StageStatus.DONE`（U-1 留待裁决） |
| T1-b | S-4 指标期望当前 schema 适配 | [metric_contract.py](../../researchclaw/pipeline/metric_contract.py) `parse_metric_expectation` | 新增 `METRIC_EXPECTATION_CURRENT_SCHEMA_ENABLED=True`；保留旧键优先与 5 键输出结构；`metric` 复用 `plan_metric()` 口径、缺失 `metrics` 时回退 `metric_definition.name`；`expected_conditions` 统计 `baselines ∪ proposed_methods ∪ ablations` 去重并集（可回退 `controls.positive/negative.condition_ref`）；`direction` 仅读顶层/`metric_definition` 显式声明，不猜测；非空 plan 解析全 null 时打 WARNING；开关关闭恢复旧行为 |

**边界**：零新增第三方依赖；不改退出码/门禁/pre-commit/CI/gate 注册；不改 `_chat_with_prompt`/`_safe_json_loads` 全局语义；不改 `LLMConfig.max_tokens` 默认值；不改 Stage 09/10 提示词或 schema；不改 Stage 12 解析链/阈值；不改 `metric_expectation.json` 5 键结构；不落原始响应/prompt/密钥；不修改 C 站既有 run 目录/部署树（复验使用新目录 `~/arc-p398-src` 与新 run 目录）。

## 2. 任务拆解与实施顺序

1. **T1-a（S-1）**：在 `test_rc_prompts.py::TestPromptManagerDefaults` 新增 `test_resource_planning_has_explicit_max_tokens`，断言 ML/HEP 两域 `max_tokens("resource_planning")==8192` 且 `json_mode` 仍为 True；在 `ml.py`/`hep.py` 两处 `resource_planning` 条目补 `"max_tokens": 8192`。
2. **T1-a（S-2/S-3）**：在 `_execution.py` 增加常量与纯辅助 `_resource_planning_response_fields`/`_classify_resource_planning_failure`；重写 `_execute_resource_planning` 调用/重试/降级元数据路径；新建 `tests/test_p398_resource_planning_degradation.py` 覆盖 T2-S2-1..4 与 T3-S3-1..3。
3. **T1-b（S-4）**：在 `metric_contract.py` 增加常量与纯辅助 `_normalize_expectation_direction`/`_condition_identity`；在 `parse_metric_expectation` 旧键 walk 之后追加当前 schema 适配与全 null 告警；同新测试文件覆盖 T4-S4-1..7。
4. **回归**：定向 `tests/test_p398_resource_planning_degradation.py tests/test_rc_prompts.py tests/test_metric_contract.py tests/test_p348_metric_contract.py tests/test_rc_executor.py` → 全量 pytest；随后落 IMPLEMENTATION/CHECKLIST、更新 RESEARCH/DESIGN/PROGRESS/session、刷新派生视图并跑 Spec 全门禁；最后在 C 站新目录部署并按 Stage 11 → Stage 12 复验。

## 3. 改动清单

| 文件 | 改动类型 | 说明 |
|---|---|---|
| `researchclaw/prompts/ml.py` | 改 | ML `STAGES["resource_planning"]` 增加 `"max_tokens": 8192`（不改 system/user/json_mode） |
| `researchclaw/prompts/hep.py` | 改 | HEP `STAGES["resource_planning"]` 增加 `"max_tokens": 8192`（同上） |
| `researchclaw/pipeline/stage_impls/_execution.py` | 改 | 新增 S-2/S-3 五个常量、`_resource_planning_response_fields`（读取 finish_reason/truncated/completion_tokens）、`_classify_resource_planning_failure`（truncated→invalid_json→missing_tasks）；`_execute_resource_planning` 在恢复开关开启时按 8192→16384 最多 2 次调用（首呼 `max(int(sp.max_tokens or 0), 8192)`；前次预算已达 16384 时不重复升级），成功要求 `tasks` 非空 list 且未截断；每次失败 WARNING（含 attempt/max_tokens/finish_reason/truncated/completion_tokens/parsed_keys，不落 content）；模板回退在标记开关开启时写 8 个 `_meta` 键并打 ERROR（`llm=None` 路径 `degraded=False/fallback_reason="llm_unavailable"`/`attempts=0`）；关闭开关恢复精确旧行为 |
| `researchclaw/pipeline/metric_contract.py` | 改 | 新增 `METRIC_EXPECTATION_CURRENT_SCHEMA_ENABLED=True`、`_normalize_expectation_direction`、`_condition_identity`；`parse_metric_expectation` 保留旧键优先与 5 键输出，在开关开启时补 `metric`（`plan_metric()` 优先、缺 `metrics` 回退 `metric_definition.name` 非占位符）、`expected_conditions`（三列表去重并集，空时回退 `controls.positive/negative.condition_ref`）、`direction`（仅顶层/`metric_definition` 的 `higher_is_better`/`direction`/`metric_direction` 显式声明）；对非空 mapping 且五字段全 null 打 WARNING；开关关闭跳过适配与告警 |
| `tests/test_rc_prompts.py` | 改 | `TestPromptManagerDefaults` 新增 `test_resource_planning_has_explicit_max_tokens`（ML/HEP 两域） |
| `tests/test_p398_resource_planning_degradation.py` | 新增 | 14 个测试：S-2 4 例、S-3 3 例、S-4 7 例（T2-S2-1..4、T3-S3-1..3、T4-S4-1..7），含现场当前 schema 最小夹具（`metric="precision"`、`expected_conditions=8`）与旧 schema 零回归/开关关闭恢复 |

## 4. 单元实现详情

### 4.1 S-1 提示词显式输出预算（T1-a）

- `ml.py`、`hep.py` 的 `resource_planning` 条目均在 `json_mode: True` 后增加 `"max_tokens": 8192`；`PromptManager.for_stage` 的 `RenderedPrompt.max_tokens` 随之为 8192，`_execute_resource_planning` 调用点取得显式预算，不再落入 `LLMConfig.max_tokens=4096`。
- 不改其他阶段（U-3 另立批次）；不改 `PromptManager`/`LLMClient`。

### 4.2 S-2 截断/空响应检测与有界恢复（T1-a）

- 常量：`RESOURCE_PLANNING_TRUNCATION_RECOVERY_ENABLED = True`、`RESOURCE_PLANNING_DEFAULT_MAX_TOKENS = 8192`、`RESOURCE_PLANNING_RECOVERY_MAX_TOKENS = 16384`、`RESOURCE_PLANNING_MAX_CALL_ATTEMPTS = 2`。
- 调用层最低预算保护仅在 S-2 开关开启时生效：首次 `max_tokens_try = max(int(sp.max_tokens or 0), 8192)`；若首次失败且上次预算 `< 16384`，第二次升级为 16384；若上次预算已 `>= 16384` 则不再重复同预算调用。重试不改 prompt 文案/system/user，仅改 `max_tokens`。
- 成功判定：`isinstance(parsed, dict)` 且 `parsed.get("tasks")` 为非空 list，且 `not resp.truncated and resp.finish_reason != "length"`（即使截断响应偶然可解析也不接受）。
- 失败分类按最后一次尝试：`truncated`（`resp.truncated` 或 `finish_reason=="length"`）优先；否则空/非 mapping 解析结果 → `invalid_json`；否则非空 mapping 缺/空 `tasks` → `missing_tasks`。
- 每次失败记录 WARNING（`Stage 11: resource planning attempt %d/%d failed (...)`，字段仅 token 数/原因/布尔/键列表，不落原始 content）；`_chat_with_prompt` 抛异常仍按既有语义向上传播。
- 开关关闭：单次调用、使用原始 `sp.max_tokens`（不做最低预算保护）、不检查截断（可解析 `tasks` 即接受，保持旧行为）、不升级重试。

### 4.3 S-3 降级语义可见化（T1-a）

- 常量：`RESOURCE_PLANNING_DEGRADED_MARKER_ENABLED = True`。
- 模型成功（`source="model"`）：`_meta` 写 `source/degraded=False/fallback_reason=""/attempts/max_tokens_tried/finish_reason/truncated/completion_tokens`；重试后成功时 `attempts=2`、`max_tokens_tried=[8192,16384]`，末次尝试读数。
- 模型失败回退（`source="template"`）：`degraded=True`、`fallback_reason ∈ {truncated,invalid_json,missing_tasks}`、`attempts/max_tokens_tried/finish_reason/truncated/completion_tokens` 为末次尝试读数，并打 ERROR `Stage 11: resource planning fell back to template (%s); ...`；仍返回 `StageStatus.DONE`。
- `llm is None` 确定性模板路径：`source="template"`、`degraded=False`、`fallback_reason="llm_unavailable"`、`attempts=0`、`max_tokens_tried=[]`、不产生 ERROR 日志。
- 标记开关关闭：`_meta == {"source": schedule_source}`（精确旧形状），不新增 ERROR 日志；S-2 重试/告警可独立生效。
- `_meta` 不写 raw content/prompt/密钥；`source` 取值仍仅 `{"model", "template"}`。

### 4.4 S-4 指标期望当前 schema 适配（T1-b）

- 常量：`METRIC_EXPECTATION_CURRENT_SCHEMA_ENABLED = True`。
- 旧键优先：现有递归 `walk`/`_take` 原样保留，已得非 None 值的字段不被新 schema 覆盖；旧 `experiment.metrics.primary_metric/direction/baseline/canary/conditions` 测试逐字不变。
- `metric`：旧键仍 None 时先 `plan_metric(exp_plan)`（异常吞掉按空处理，不抛新异常）；为空或占位符时回退顶层 `metric_definition.name`（mapping、非空、非占位符）。现场结果 `precision`（与 `metric_source.json`/`plan_metric()` 一致），`metric_definition.name` 冲突留 U-2。
- `expected_conditions`：旧键 `conditions/treatments` 未命中时，统计顶层 `baselines`/`proposed_methods`/`ablations` 列表条目身份去重集合：字符串 strip 非空；mapping 依次取 `condition_ref`/`name`/`id` 首个非空字符串；其余类型忽略。三列表并集为空时回退 `controls.positive`/`controls.negative` 的 `condition_ref`（经 `_condition_identity` 去重）；空集合保持 None。现场结果 `8`。
- `direction`：旧键未命中时仅在顶层与 `metric_definition` mapping 按 `higher_is_better`（bool→`higher`/`lower`）、`direction`/`metric_direction`（字符串按既有白名单 `higher/maximize/max/lower/minimize/min` 小写归一）读取显式声明；不按指标名推断；现场 plan 未声明 → None。
- `baseline`/`canary`：继续由既有递归旧键读取顶层与嵌套数值键（覆盖 `metric_definition.baseline`/`canary` 与顶层 `baseline_metric`/`canary_metric`），不新增推断、不臆造数值；现场保持 None。
- 全 null 告警：开关开启且 YAML 解析为非空 dict、适配后五字段仍全 None 时，记录 `Stage 11: metric_expectation is entirely null for non-empty exp_plan; parser may be out of date with Stage 09 schema`；空 `""`/`"{}"`/非 mapping 不告警、不抛异常。
- 开关关闭：跳过当前 schema 适配与全 null 告警，现场 plan 精确恢复五键全 null；旧 schema 行为保持。

## 5. 偏差与实施决策（D-1..D-3）

| 编号 | 偏差 / 决策 | 原因与影响 |
|---|---|---|
| D-1 | S-2 关闭时保留旧解析/回退语义：单次调用、不保护最低预算、可解析 `tasks` 即接受（即使响应 `truncated`）；S-3 标记可独立开启并按该次响应记录 `fallback_reason` | 与 DESIGN §3.2/§3.5 组合矩阵一致：开关关闭恢复基线，仅标记/S-4 可独立改变可见性；避免关闭恢复后仍隐式改变成功判定 |
| D-2 | `llm is None` 模板模式同样写出完整 `_meta` 形状（`attempts=0`、`max_tokens_tried=[]`、空/零默认值）而不省略诊断键 | DESIGN §3.3 要求区分确定性模板模式与模型失败降级；统一形状便于机器读取与测试断言；不产生 ERROR |
| D-3 | S-4 未为 `baseline`/`canary` 新增独立新 schema 提取分支：既有递归 `_take` 已覆盖任何嵌套的 `baseline`/`canary`/`baseline_metric`/`canary_metric`/`canary_score` 数值键（含 `metric_definition.*`）；未引入 `identifiability.plan_conditions` 依赖，条件并集用本地 `_condition_identity` 纯函数 | 保持旧键优先与零回归，避免重复实现与反向依赖（U-3）；`metric_definition.name` 与 `metrics[0]` 冲突及方向声明缺口仍归 U-2 |

## 6. 测试与门禁读数

### 6.1 测试结果

| 范围 | 命令 | 结果 |
|---|---|---|
| P-398 新测试 | `python -m pytest tests/test_p398_resource_planning_degradation.py -q` | **14 passed**（0.77s） |
| 定向回归 | `python -m pytest tests/test_p398_resource_planning_degradation.py tests/test_rc_prompts.py tests/test_metric_contract.py tests/test_p348_metric_contract.py tests/test_rc_executor.py -q` | **313 passed**（52.97s 含首次 F 修复后） |
| 全量 pytest | `python -m pytest -q` | **5562 passed / 6 failed / 111 skipped**（329.44s；6 项均为既有环境性失败，相对 P-397 基线 5547 passed 净增 15 passed、无新增失败） |

### 6.2 门禁读数

| 门禁 | 读数 |
|---|---|
| `dc_validator`（P-398 4 文档：RESEARCH/DESIGN/IMPLEMENTATION/CHECKLIST） | 4 文件，0 结果，0 违规 |
| `step-gate --session specwf-p398-resource-planning-degradation --expect research design implement verify finalize` | pass |
| `verify-anchor --session specwf-p398-resource-planning-degradation` | 全真实，0 硬性/0 软性失效 |
| `step_enforce`（本地 + `--base main`） | pass（P-398 8 文档 digest 绑定：本 feature 4 + P-397 feature 4） |
| `console_gen --check` / `repo_stats.py --check` | 与源一致（代码文件=428/代码行=139121，测试文件=326/测试行=85346，P 批次=393） |
| `private_config_check` | exit 0 |
| `grandfather_gate` | grandfathered=0 expired=0 violations=0 |
| `ci_coverage_check` | 覆盖闭合：L=321，R=0，C=321 |
| `rework_graph_check` | PASS（sessions=419） |
| `blackbox_check` / `code_agent_wiring_check` / `roadmap_coverage_check` | module=ok/console=skip；wiring PASS；roadmap missing=0 |
| `git diff --cached --check` | pass |

## 7. C 站 Stage 11/12 复验记录（2026-12-20）

> 现场：`<C-STATION-HOST>`，新部署目录 `~/arc-p398-src`（由本工作树源码归档 `arc-p398.tar.gz` 解压，含 S-1..S-4 改动；未触碰 `~/arc-p397-src` 与旧 run 目录）。Stage 11 新 run `~/arc-runs/p398-onsite-stage11`（复制自 `p397-onsite-stage11`，清理 `stage-11`/`attempts/stage-11`，`--from-stage RESOURCE_PLANNING --to-stage RESOURCE_PLANNING`，日志 `p398-stage11.log`，18:50:12–18:54:29 CST，256.8 s）；Stage 12 新 run `~/arc-runs/p398-onsite-stage12`（复制自 `p398-onsite-stage11`，清理 `stage-12`/`attempts/stage-12`，`--from-stage EXPERIMENT_RUN --to-stage EXPERIMENT_RUN`，日志 `p398-stage12.log`，18:55:52–18:56:44 CST，52.1 s）。只读/新增产物，不改旧 run。

### 7.1 部署自检

- `~/arc-p398-src`：`ml.STAGES["resource_planning"]["max_tokens"]=8192`、`hep.STAGES["resource_planning"]["max_tokens"]=8192`；`RESOURCE_PLANNING_TRUNCATION_RECOVERY_ENABLED=True`（8192/16384/2）、`RESOURCE_PLANNING_DEGRADED_MARKER_ENABLED=True`、`METRIC_EXPECTATION_CURRENT_SCHEMA_ENABLED=True`。
- 用只读现场 `stage-09/exp_plan.yaml` 预检 `parse_metric_expectation` → `{'metric': 'precision', 'direction': None, 'baseline': None, 'canary': None, 'expected_conditions': 8}`。

### 7.2 Stage 11 复验读数（`p398-onsite-stage11`）

| 项 | 现场读数 |
|---|---|
| 执行结果 | `stage_verdict.json`: `status=done`, `verdict=pass`, `exit_class=ok`, `decision=proceed`, `gates=[]`, `elapsed_sec=256.76`, `tokens=41230`（其中含复制历史 `cost_log` 的 21278；本轮两调用 total_tokens=9031+10921=19952） |
| S-1/S-2 首次调用 | 部署 `max_tokens=8192`：`prompt_tokens=839`, `completion_tokens=8192`, `max_tokens=8192`, `finish_reason="length"`, `truncated=true`, `elapsed_sec=120.911`；日志 WARNING `attempt 1/2 failed (truncated) max_tokens=8192 ... parsed_keys=[]`（8192 仍被思考链耗尽，验证 S-2 必须保留） |
| S-2 升级重试 | 第二次 `max_tokens=16384`：`prompt_tokens=839`, `completion_tokens=10082`, `max_tokens=16384`, `finish_reason="stop"`, `truncated=false`, `elapsed_sec=135.78`；成功解析模型计划，无模板回退/无 ERROR |
| S-3 `schedule.json._meta` | `source="model"`, `degraded=false`, `fallback_reason=""`, `attempts=2`, `max_tokens_tried=[8192,16384]`, `finish_reason="stop"`, `truncated=false`, `completion_tokens=10082`；`tasks=27`（如 `data_preprocess_all`…`metric_harness`、`baseline_cusum`/`baseline_ewma`、`tau_kl_coarse_screening`/`frechet_adjoint_state_detector`/`hierarchical_drift_monitor` 等）、`total_gpu_budget=2000`；不再静默回退 2 任务模板 |
| S-4 `metric_expectation.json` | `{"metric": "precision", "direction": null, "baseline": null, "canary": null, "expected_conditions": 8}`（与现场 `metric_source.json`/`plan_metric()` 的 `precision` 及结果 8 条件一致；方向未声明保持 null） |
| Stage 11 LLM 记录 | `stage-11/llm_calls.jsonl` 2 条 `status=ok`、`model=halogen-qwen3.8-flash-next`、prompt_sha256 `6c993b43…`、response_sha256 `2d0798a6…`（首呼）与 `1d33b5ef…`（升级重试） |

### 7.3 Stage 12 复验读数（`p398-onsite-stage12`）

| 项 | 现场读数 |
|---|---|
| 执行结果 | `stage_verdict.json`: `status=done`, `verdict=pass`, `exit_class=ok`, `decision=proceed`, `gates=[{"gate":"metric_contract","status":"pass"}]`, `elapsed_sec=52.138`, `tokens=0` |
| Metric contract | `metric_contract.json`: `ok=true`, `values=[0.0]`, `failures=[]`, `warnings=[]`, `resolved_key="precision"`, `resolved_source="metric_source"`, `layer="mean"`, `matched_candidate="precision"`, `placeholder_seen=false`；`gate_report.json` `metric_contract=pass` |
| 条件数核查 | Stage 11 `metric_expectation.json` 已提供 `expected_conditions=8` 并被 Stage 12 `_validate_metrics` 读取；本轮 sandbox 产物 `stage-12/runs/sandbox/_project_1/results.json` 仅含 `metrics/elapsed_sec/...`、无 `conditions/per_condition` 映射（`structured_results` 为 None，`stage-12/runs/results.json` 由 stdout 26 metrics 自动生成），故 `metric_condition_count` 对比分支本轮未触发；无 `metric_condition_count` 失败，也未出现新误报 |
| 方向 fallback（U-2 预期） | `metric_declaration.json`: `{"direction_declaration_missing":"warn","direction":"minimize","source":"config_fallback","stage":"12"}`；日志 WARNING `Stage 12: metric direction falls back to 'minimize' (config); no blueprint, plan or expectation declared one`——Stage 09/10 无方向声明、expectation `direction=null`，符合 U-2 未决边界，非本批回归 |
| 实验执行 | `runs/run-1.json`: `status=completed`, `returncode=0`, `elapsed_sec=51.27`, `metrics` 26 键；stdout 8 条件（3 seeds）均有输出，`use Euclidean embedding instead of Frechet` mean=0.1667、其余 mean=0.0 |

**结论**：P-398 S-1..S-4 在现场部署启用。Stage 11 首次 8192 仍截断（`truncated=true`），S-2 有界升级到 16384 后模型成功输出 27 任务计划（`source=model/degraded=false/attempts=2/max_tokens_tried=[8192,16384]`），S-3 降级可见化就绪且未触发降级；S-4 `metric_expectation` 由五键全 null 恢复为 `metric=precision/expected_conditions=8`（direction 仍 null 属 U-2）。Stage 12 `metric_contract` 通过、无 `metric_condition_count` 误报，方向按预期回退 `minimize` 并留声明告警。U-4 现场证据支持 8192→16384 档位足够本轮恢复，未需 continuation/json_repair。

## 8. 遗留与后续

- T1 代码 + 测试 + RESEARCH/DESIGN/IMPLEMENTATION/CHECKLIST + PROGRESS/session/派生视图；U-1（fail-closed/严格模式）、U-2（`metric_definition.name` vs `metrics[0]` 与方向声明契约）、U-3（邻近阶段预算审计/helper 归属）、U-4（预算档位/continuation/thinking 配置）仍待契约 owner 裁决；P-399 已补充 20 条外部/社区锚点 S-13..S-32 与建议（含 D-399-1..4 证据充分性复核，见 [RESEARCH.md](./RESEARCH.md) §6.3 / §6.3.4、[DESIGN.md](./DESIGN.md) §10），不阻塞本批。
- 未 commit/push；C 站复验使用工作树源码归档部署到新目录 `~/arc-p398-src`，未触碰既有 `~/arc-p397-src` 与旧 run 目录。
- 工作区既有未跟踪 `researchclaw/data/code_search_cache/` 未触碰。


## 9. P-400 实施：U-2 主指标与方向声明契约（Stage 09/10/11/12）

### 9.1 代码改动

- `researchclaw/prompts/ml.py` / `hep.py` / `biology.py`：`experiment_design` 要求 `metric_definition`（`primary_metric` 必须与 `metrics` 精确匹配；单一 `direction` 为 `maximize|minimize`；可选数值 `baseline`/`canary`；`name` 仅描述），并明确不再使用 legacy 方向别名。
- `researchclaw/pipeline/stage_impls/_experiment_design.py`：strict retry 提示词同步；导入 `validate_metric_definition`；在既有 `identifiability_gate` 分支先执行 metric_definition 校验，非法/冲突时 PAUSED（`plan_meta.json` outcome=`metric_contract_invalid`，error=`E_METRIC_CONTRACT_INVALID: ...`，decision=`metric_contract_invalid`），缺失字段保持 legacy 兼容。
- `researchclaw/pipeline/metric_contract.py`：
  - 新增 `_plan_metric_names()`、`_canonical_higher_lower()`、`_metric_definition_direction()`、`validate_metric_definition()`；
  - `plan_metric()` 优先且校验 `metric_definition.primary_metric`，非法/占位/不在 `metrics` 返回空串，不回退 `metrics[0]`；
  - `parse_metric_expectation()` 改为限定 scope 扫描（顶层直接键 / legacy `experiment` / 顶层 `metrics` 项 / `metric_definition`），支持 `primary_metric` 权威覆盖、非法置空 + WARNING、`baseline`/`canary` 显式覆盖、`direction` 读取并兼容旧别名；
  - `_plan_direction()` 优先读取 `metric_definition` 方向字段；Stage 12 `resolve_contract_metric()` 四档顺序不变，经 `plan_metric()` 自动继承主指标。
- 新增 `tests/test_p400_metric_definition_contract.py`（18 个用例）：plan_metric、validate_metric_definition、Stage 11 expectation、Stage 12 解析、condition helper 等价、Stage 09 PAUSED 集成、三域 prompt 断言。
- 未改动：Stage 12 四档优先级、U-1 默认行为、U-3 邻近阶段预算、U-4 预算档位；未新增依赖。

### 9.2 验证结果（本地）

- 定向回归：`python -m pytest tests/test_p400_metric_definition_contract.py tests/test_metric_contract.py tests/test_p398_resource_planning_degradation.py tests/test_p348_metric_contract.py tests/test_p374_stage09_plan_recovery.py -q` → **95 passed**（P-400 新增 18 个，既有 P-398/P-348/P-374 零回归）。
- 全量非重型 pytest：**5586 passed / 6 failed（与基线相同的 Windows 环境性失败集：test_hitl_advanced shell hook WinError 193、test_memory_system 4 条 Keras3/tf-keras、test_rc_sentinel bash 路径）/ 111 skipped**；无新增失败。
- spec/repo 门禁全部通过：dc_validator、P-400/P-398/P-399 step-gate、verify-anchor、step_enforce（本地与 --base origin/main）、console_gen/repo_stats、private_config_check、grandfather_gate、ci_coverage_check、rework_graph_check、blackbox_check、code_agent_wiring_check、roadmap_coverage_check、git diff --check。
- C 站现场复验未在本批自动执行，列为可选下一轮现场验证。

---
id: arc-metric-contract-resolution-CHECKLIST
type: design
version: 1.7
status: accepted
date: 2026-12-14
depends: [arc-metric-contract-resolution-DESIGN]
upstream: arc-metric-contract-resolution-DESIGN
---

# 检查表：Stage 12 指标契约解析贯通（P-348）

> **状态**：Step 7 产出（全部 `☐`）；**Step 10 独立审计已于 2026-12-14 执行并逐项回填**：32 / 32 通过（场景 B 的 Stage 12 支路按 v1.7 裁决改为「缺省占位符 → `metric_placeholder`」，见 §10.2）。
> **基于设计**：[DESIGN.md](./DESIGN.md) v1.5（Step 4 独立 pass 已执行：P1 `stage_health` 覆写、D-2 `plan_metric()` 复用两项发现已并入；v1.3 追加「指标名原语下沉、零延迟 import」裁决；v1.4 按 ADD 审计 Tier 2 澄清 EH-4/EH-6 与 W3 写盘点；v1.5 按 Tier 3 对齐 EH-2 措辞与复算同层口径）。
> **上游取证**：[arc-b-site-stage12-metric-contract-20261212.md](../../docs/arc-b-site-stage12-metric-contract-20261212.md)；现场重跑与场景 A/C/D 证据：[arc-b-site-p348-stage12-rerun-20261214.md](../../docs/arc-b-site-p348-stage12-rerun-20261214.md)。
> **T1 待补**：`RESEARCH.md`、`IMPLEMENTATION.md` 已补齐（v1.2）。

## 1. 验收前提与口径

- 本表同时是 Step 9 测试计划与 Step 10 逐项核对表；Step 10 回填仅依据本表证据列，不由 pytest 总数推算（RULE-2）。
- 每条写 **DoR**（进入测试前必须已有什么）与 **DoD**（怎样算通过）。
- 证据只接受 **E1**（可重放命令输出）或 **E2**（运行时脚本 + 场景说明）；静态读码仅作补充（E3）。
- 统计口径（RULE-2）：Step 10 通过数只能来自本表逐项标记，不得从 pytest 总数推算。
- 取证问题落点：D1/D2/D3 → U-1（A-1、API-1、API-6）；D4 → U-2（A-2）；D5 → U-3（A-3）；D6 → U-4（A-4）。

## 2. 单元验收（DESIGN U-1..U-4）

| ID | 判据 | DoR | DoD | 证据 | 状态 |
|---|---|---|---|---|---|
| A-1 | U-1 解析接线：四档优先级（metric_source > plan_metric > expectation > config），config 占位符不采纳 | `resolve_contract_metric` 已实现；`plan_metric()` 已由 `_plan_metric` 提升为公共函数；四档各一套 fixture | 四档命中 `source` 分别正确；第二档能解析**复数 `metrics`** 列表（p346 实形态）；占位符档被跳过；全失败 → `source=missing` | E1：`test_t1_metric_source_is_the_first_tier`、`test_t2_plan_tier_reads_plural_metrics`、`test_t3_placeholder_tiers_are_skipped`、`test_t4_expectation_config_and_all_missing`；现场 `resolved_source=metric_source`（runbook §4） | ✅ |
| A-2 | U-2 名称归一：全名命中短名与路径键；多候选不同值报歧义 | `candidate_keys` / `metric_values_tagged` 已实现 | `Change-point detection F1 score` → `f1` 命中；`f1` 与 `f1_macro` 并存 → `metric_ambiguous` | E1：`test_t5_full_name_hits_short_and_path_keys`、`test_t6_ambiguity_is_reported_by_stage12`、`test_t7_short_name_does_not_match_longer_key`、`test_t8_empty_and_symbolic_names_are_safe` | ✅ |
| A-3 | U-3 层级区分：`path > mean > top` 短路；顶层全零且存在 `n_predictions` 判退化 | `select_layer` 已实现；三层各一套 fixture | 同一结果集中只取 `path`；`path` 空才退 `mean`/`top`；退化场景报 `metric_top_level_degenerate` | E1：`test_t9_path_layer_wins`、`test_t10_mean_layer_is_second`、`test_t11_top_layer_is_last_resort`、`test_t12_top_level_degenerate_is_rejected`；现场 `layer=path`、144 vs 145（runbook §4） | ✅ |
| A-4 | U-4 方向解析与占位符拦截：方向四档解析且兜底留痕；Stage 09 缺声明 WARN 落账；Stage 12 占位符显式失败 | `resolve_contract_direction` 已实现；Stage 09 WARN 已接线 | 四档方向来源正确；兜底写 `metric_declaration.json`（非 `stage_health.json`）；占位符 → `metric_placeholder`；Stage 09 无声明 → WARN + 独立文件落账且**不失败** | E1：`test_t13_direction_sources`、`test_t14_direction_fallback_is_recorded`、`test_t15_stage09_records_missing_metric_without_pausing`、`test_t15_stage12_rejects_placeholder_key`；现场场景 D（runbook §5.1） | ✅ |

## 3. 接口验收（DESIGN §5.1-§5.4）

| ID | 接口 | 签名/行为一致 | 正常输入 | 边界/异常 | 状态 |
|---|---|---|---|---|---|
| API-1 | `resolve_contract_metric(run_dir, config) -> MetricResolution` | 与 §5.1 一致（`key/source/placeholder_seen/candidates`） | 四档命中返回正确 `source`；第二档经**公共 `plan_metric()`** 解析复数 `metrics` | 四档全空 → `source="missing"`、`key=""` | ✅ |
| API-2 | `candidate_keys(name) -> tuple[str, ...]` | 与 §5.2 规则一致 | 全名展开出短名与 snake_case 全名 | 空串/纯符号 → 空元组 | ✅ |
| API-3 | `metric_values_tagged(metrics, candidates)` | 返回 `(matched_key, layer, value)` 三元组 | 精确/路径/mean 三种形态均产出 | 非数值/布尔被跳过 | ✅ |
| API-4 | `select_layer(tagged) -> LayerSelection` | 与 §5.3 短路顺序一致 | `path` 非空即锁定 | 三层全空 → 空选择（不抛异常） | ✅ |
| API-5 | `resolve_contract_direction(run_dir, config) -> (str, str)` | 与 §5.4 一致 | 四档来源分别正确 | 全缺失 → config 兜底且记 WARN | ✅ |
| API-6 | `stage-12/metric_contract.json` 审计字段 | 含 `resolved_key/resolved_source/layer/matched_candidate/placeholder_seen` | pass 与 fail 两侧都写全 | 字段缺失即判 A-1 不通过 | ✅ |

## 4. 错误处理验收（DESIGN §8）

| ID | 场景 | 期望 | 状态 |
|---|---|---|---|
| EH-1 | `metric_source.json` 损坏 | 记 warning，回退下一档，不中断 | ✅ |
| EH-2 | 多候选命中且值不同 | `metric_ambiguous`，`detail` 列出候选 | ✅ |
| EH-3 | `exp_plan.yaml` YAML 坏 | 视为未声明并回退，记 warning | ✅ |
| EH-4 | `path` 层全非数值 | 按 DESIGN v1.5 澄清：非有限浮点 → `metric_non_finite`；非数值类型视为该层未声明（退层或 `metric_missing`） | ✅ |
| EH-5 | 仅 `top` 且全零 + 有 `n_predictions` | `metric_top_level_degenerate` | ✅ |
| EH-6 | 四档全失败（Stage 12）且链上无占位符 | `metric_declaration_missing`，注明 config 是否占位符（CLI 不可达，单测覆盖，见 §10.2） | ✅ |
| EH-7 | 占位符成为最终 key | `metric_placeholder`，不进入 `validate_metrics` | ✅ |
| EH-8 | Stage 09 缺声明（Q1 裁决新增） | WARN + **独立文件** `stage-09/metric_declaration.json` 落账，管线**不失败**（禁写 `stage_health.json`：executor 独占覆写，Step 4 发现 1） | ✅ |

## 5. 不变式与回归（DESIGN §7）

| ID | 不变式 | 验收方式 | 状态 |
|---|---|---|---|
| I-1 | 不静默：三类异常均显式失败 | EH-2/EH-5/EH-6/EH-7 全覆盖 | ✅ |
| I-2 | 唯一命中 | 歧义用例断言失败码与候选列表 | ✅ |
| I-3 | 确定性 | 同一 fixture 连续两次 `select_layer` 结果逐字相等 | ✅ |
| I-4 | 阈值不变 | `tests/test_metric_contract.py` 全绿（P-247/P-256/P-270） | ✅ |
| I-5 | 单向依赖 | `metric_contract.py` 全文不出现 `codegen_evidence`（无环、无函数体内延迟 import）；两种导入顺序均可加载 | ✅ |
| I-6 | 可审计 | API-6 五字段齐备 | ✅ |

## 6. 回退点

| 单元 | 回退方式 | 回退后行为 |
|---|---|---|
| U-1 | 还原 `_execution.py` 的 `metric_key=` 实参为 `config.experiment.metric_key` | 回到取证态（占位符导致 `metric_missing`） |
| U-2 | 删除 `candidates` 传参 | 归一失效，短名无法命中全名 |
| U-3 | `select_layer` 短路为「全部值合并」 | 回到 `0.0` 污染态 |
| U-4 | 移除方向解析、Stage 12 占位符拦截与 Stage 09 WARN | 回到 `minimize` 兜底 |

> 各单元互不依赖：U-1 可单独上线（配合配置显式 `metric_key` 即生效）。

## 7. TDD 映射

| 单元 | 用例 |
|---|---|
| U-1 | T-1..T-4：四档优先级、`plan_metric()` 解析复数 `metrics`、占位符跳过、全失败、`source` 字段 |
| U-2 | T-5..T-8：全名命中 `f1`、歧义、不误配 `f1_macro`、空名安全 |
| U-3 | T-9..T-12：`path` 优先、`mean` 次之、`top` 兜底、顶层退化 |
| U-4 | T-13..T-15：方向四档、兜底留痕、Stage 09 WARN 落账 + Stage 12 占位符拦截 |
| 回归 | T-16..T-17：既有 `test_metric_contract.py` 全绿、`metric_values` 旧签名行为逐字不变 |

## 8. B 站现场验收（四场景）

| 场景 | 输入 | 期望 | 状态 |
|---|---|---|---|
| A | 正式配置（`metric_key` 保持占位符或缺省） | 走 `metric_source` 全名 → 归一命中 `f1` → `metric_contract` pass，`resolved_source=metric_source` | ✅ |
| B | 移除 `exp_plan` 的 metrics 段且无 `metric_source` | Stage 09 WARN 落 `stage-09/metric_declaration.json`、管线继续；Stage 12 无真实声明且 config 为占位符 → `metric_placeholder`（v1.7 裁决；`metric_declaration_missing` 仅程序化 config 可达，由 EH-6 单测覆盖） | ✅ |
| C | 顶层 `f1=0.0` + 条件路径非零 | contract 只用 `path` 层，`layer=path` | ✅ |
| D | 占位符且无蓝图/计划声明 | `metric_placeholder` 明确失败（非 `metric_missing`） | ✅ |

> 场景 A 是验收主轴：它要求**不改配置**即可通过，与取证 §3 的探路 2b（改配置才通过）形成对照。

## 9. 机械门禁

| 门禁 | 命令 | 期望 | 状态 |
|---|---|---|---|
| blackbox | `python -m researchclaw --help` | exit 0 | ✅ |
| 定向测试 | `pytest tests/test_metric_contract.py tests/test_p348_*.py` | 全绿 | ✅ |
| 覆盖闭合 | `python scripts/spec/ci_coverage_check.py --check` | 0 缺口（新测试文件须被收集） | ✅ |
| 视图回写 | `python scripts/spec/console_gen.py --stage` | 无 diff 残留 | ✅ |

## 10. 验收统计与结论（Step 10 回填，2026-12-14）

| 项 | 值 |
|---|---|
| 单元验收 A-1..A-4 | 4 / 4 |
| 接口验收 API-1..API-6 | 6 / 6 |
| 错误处理 EH-1..EH-8 | 8 / 8 |
| 不变式 I-1..I-6 | 6 / 6 |
| B 站场景 A..D | 4 / 4 |
| 机械门禁 | 4 / 4 |
| **合计** | **32 / 32** |

### 10.1 逐项证据索引（E1）

| 项 | 证据 |
|---|---|
| A-1 / API-1 | `test_t1_metric_source_is_the_first_tier`、`test_t2_plan_tier_reads_plural_metrics`、`test_t3_placeholder_tiers_are_skipped`、`test_t4_expectation_config_and_all_missing` |
| A-2 / API-2 / API-3 | `test_t5_full_name_hits_short_and_path_keys`、`test_t6_ambiguity_is_reported_by_stage12`、`test_t7_short_name_does_not_match_longer_key`、`test_t8_empty_and_symbolic_names_are_safe` |
| A-3 / API-4 | `test_t9_path_layer_wins`、`test_t10_mean_layer_is_second`、`test_t11_top_layer_is_last_resort`、`test_t12_top_level_degenerate_is_rejected` |
| A-4 / API-5 | `test_t13_direction_sources`、`test_t14_direction_fallback_is_recorded`、`test_t15_stage09_records_missing_metric_without_pausing`、`test_t15_stage12_rejects_placeholder_key` |
| API-6 / I-6 | `test_api6_scenario_a_resolves_full_name_and_audits`（pass 侧）+ 现场场景 D（fail 侧五字段，runbook §5.1） |
| EH-1 / EH-3 | `test_eh1_broken_metric_source_falls_through`、`test_eh3_broken_exp_plan_falls_through` |
| EH-2 / I-2 | `test_t6_ambiguity_is_reported_by_stage12` |
| EH-4 | `TestMetricValue::test_non_finite_is_rejected[nan/inf/-inf]` + `TestMetricIdentity::test_non_numeric_value_counts_as_missing`（按 DESIGN v1.5 澄清口径） |
| EH-5 | `test_t12_top_level_degenerate_is_rejected` |
| EH-6 | `test_eh6_stage12_reports_declaration_missing`（程序化 config；CLI 不可达见 §10.2） |
| EH-7 | `test_t15_stage12_rejects_placeholder_key` + 现场场景 D |
| EH-8 | `test_t15_stage09_records_missing_metric_without_pausing` |
| I-3 | `test_i3_selection_is_deterministic` |
| I-4 | `tests/test_metric_contract.py` 22 passed + `test_i4_validate_metrics_body_matches_baseline`（源码哈希基线） |
| I-5 | `test_i5_metric_contract_never_imports_codegen_evidence` + `test_i5_import_order_is_safe` 两参数（双向导入序） |
| I-1 / I-5 / I-6 | 由上列 EH-2/EH-5/EH-6/EH-7 与 API-6 证据合并支撑 |
| 场景 A | 现场 run：`verdict=pass`、`resolved_source=metric_source`、`layer=path`（runbook §4） |
| 场景 C | 现场 run：`layer=path`、`values=144`（对照探路 2b 的 145，剔除顶层 `f1=0.0`） |
| 场景 D | 现场副本：退出码 65、`metric_placeholder`、`resolved_source=missing`、`placeholder_seen=true`（runbook §5.1） |
| 机械门禁 | 2026-12-14 实测：blackbox exit 0；定向测试 51 passed；覆盖闭合 R=0；`console_gen --stage` 无变化 |

### 10.2 场景 B 口径修订（v1.7 裁决）

- **原期望**「Stage 12 仍无蓝图声明 → `metric_declaration_missing`」在 CLI 下不可达：`config.py` L762-770 拒绝空 `metric_key`；占位符在 `resolve_contract_metric` 中置 `placeholder_seen=true` 并走 EH-7（场景 D 已实证）；真实名在第 4 档直接命中，不会落入全失败分支。
- **裁决（2026-12-14）**：场景 B 的 Stage 12 期望改为「缺省占位符 → `metric_placeholder`」；`metric_declaration_missing` 保留为 EH-6 错误码，仅由程序化 config 触发，单元测试覆盖。
- **证据**：Stage 09 半边 = `test_t15_stage09_records_missing_metric_without_pausing`；Stage 12 半边 = 现场场景 D（runbook §5.1，退出码 65、`placeholder_seen=true`）；可达性分析见 runbook §5.2。

### 10.3 结论

- 全部验收项通过：**32 / 32**；机械门禁 4 / 4。
- 场景 B 经 v1.7 口径修订后通过：Stage 09 WARN 由单测覆盖，Stage 12 占位符分支由现场场景 D 覆盖；`metric_declaration_missing` 作为 EH-6 保留，仅程序化 config 可达。
- 本表状态置 `accepted`；回填依据为 §10.1 的逐项 E1 证据，未从 pytest 总数推算（RULE-2）。

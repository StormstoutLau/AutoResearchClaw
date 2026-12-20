# 实施：Stage 09 实验计划截断恢复与预算修复（P-401）

---
id: arc-stage09-plan-truncation-recovery-IMPLEMENTATION
type: design
version: 1.0
status: verified
date: 2026-12-21
depends: [arc-stage09-plan-truncation-recovery-DESIGN, arc-stage09-plan-truncation-recovery-RESEARCH]
upstream: arc-stage09-plan-truncation-recovery-DESIGN
---

> **Feature**: arc-stage09-plan-truncation-recovery（P-401 缺陷型 S1；Stage 09 主调用截断恢复/预算修复；T1；零新依赖）
> **创建日期**: 2026-12-21
> **状态**: verified（S-1..S-5 已落盘；测试与 C 站复验结果见 §5/§6）
> **Spec 步骤**: Step 5-6（实施文档）→ Step 7-8（验收清单）→ Step 9（TDD）→ Step 10（审查验收）
> **基于设计**: `DESIGN.md` §3-§7（U-1..U-4 最终裁决）

---

## 1. 实施范围与 S-1..S-5 对照

| 切片 | 设计决定 | 实际落盘 |
|---|---|---|
| **S-1 提示词预算** | 三域 `experiment_design` 显式 `max_tokens: 16384` | `researchclaw/prompts/ml.py`（L512-L516 原 P-374 条目尾部）、`hep.py`（L650-L653）、`biology.py`（L217-L220）将原有 `"max_tokens": 8192` 更新为 `16384` |
| **S-2 常量/开关** | `DEFAULT=16384`、`RECOVERY=32768`、`MAX_CALL_ATTEMPTS=2`、开关默认 True | `researchclaw/pipeline/stage_impls/_experiment_design.py` 顶部新增 `EXPERIMENT_DESIGN_TRUNCATION_RECOVERY_ENABLED/DEFAULT_MAX_TOKENS/RECOVERY_MAX_TOKENS/MAX_CALL_ATTEMPTS`，及 `_is_truncated_response`、`_write_plan_meta` 辅助 |
| **S-3 截断判定/升档** | `truncated` 或 `finish_reason=="length"` 检测；首档 `max(sp.max_tokens,16384)`；截断且 attempts<2 且 budget<32768 时同 prompt 升档 32768 重试一次 | `_execute_experiment_design` LLM 分支实施主调用与升档循环；重试异常显式 `PAUSED` + `plan_meta.outcome="truncated_retry_error"`；strict YAML retry 使用 16384 且截断归入耗尽 |
| **S-4 失败语义/门禁顺序** | 截断耗尽提前返回 `PAUSED` + `E_PLAN_TRUNCATED` + `decision="plan_truncated"` + `plan_meta.outcome="truncated_exhausted"`，不进入 `ensure_methods`/`validate_metric_definition`/`identifiability_gaps`，不走 BUG-12 兜底 | 在 `_extract_yaml_block` 之前判定；`_truncated_exhausted_result` 写 `plan_meta.json` 并返回；strict retry 截断亦同；开关关闭恢复旧行为 |
| **S-5 诊断元数据** | Stage 09 LLM 路径写 `plan_meta.json`，字段对齐 P-398 `_meta`/OTel；成功为 `ok`/`truncated_recovered`，既有失败路径合并生成元数据；日志不落 content | `_write_plan_meta` 统一写入；成功路径在门禁通过后写 `ok`/`truncated_recovered` + `received_keys`；schema/metric_contract/unidentifiable/not_gated 四个既有 payload 合并 `_generation_meta`；WARNING 记录 attempt/max_tokens/finish_reason/completion_tokens，ERROR 记录耗尽 |

## 2. 不变项

- 不修改全局 `LLMConfig.max_tokens`；不接入 P-388 role ladder（DESIGN §3 U-1 明确范围外）。
- 不修改 Stage 10/11/12、P-398 resource planning、P-400 `metric_definition` 语义；缺失 `metric_definition` 仍为 legacy 兼容。
- 不引入 YAML continuation / `json_repair` / 新依赖。
- 既有 BUG-12 strict YAML retry 仍保留（非截断解析失败时触发一次），其必需键仍含 `controls/ground_truth/metric_definition/power`。

## 3. 变更文件清单

| 文件 | 变更 |
|---|---|
| `researchclaw/prompts/ml.py`、`hep.py`、`biology.py` | `experiment_design` 提示词预算 8192→16384（替换 P-374 尾部的 `max_tokens`，避免重复键） |
| `researchclaw/pipeline/stage_impls/_experiment_design.py` | S-2 常量/开关、S-3 截断检测/升档/异常、S-4 截断耗尽错误与门禁顺序、S-5 plan_meta 元数据 |
| `tests/test_p401_stage09_truncation_recovery.py`（新增） | 13 个测试函数/参数化用例（见 §4） |
| `tests/test_p374_stage09_plan_recovery.py` | 更新 P-374 断言：prompt/strict retry 预算 16384、成功 `plan_meta.json` `outcome=ok` |
| `tests/test_p348_metric_contract.py` | 成功路径 plan_meta 断言更新为 `outcome=ok` |
| `spec/arc-stage09-plan-truncation-recovery/*`、`docs/PROGRESS.md`、派生视图、session | 调研/设计/实施/检查清单落档 |

## 4. 测试实施

新增测试覆盖：
1. 三域 `PromptManager.max_tokens("experiment_design") == 16384`；
2. 首呼 16384、成功 `plan_meta.outcome=ok` 与全部字段；
3. 首呼截断（`truncated=True`/`finish_reason=length`/组合三种）→ 升档 32768 成功，`outcome=truncated_recovered`、`attempts=2`、`max_tokens_tried=[16384,32768]`；
4. 双档截断 → `PAUSED`/`E_PLAN_TRUNCATED`/`plan_truncated`，不调用 `ensure_methods`、不写 `exp_plan.yaml`、不误报 `E_IDENTIFIABILITY_GAPS`/`E_METRIC_CONTRACT_INVALID`；
5. 重试调用 provider 异常 → 显式 `PAUSED`/`E_PLAN_TRUNCATED`、`outcome=truncated_retry_error`；
6. 开关关闭 → 单次调用与原门禁归因（`unidentifiable_design`）、不写成功 plan_meta；
7. strict YAML retry 截断 → `truncated_exhausted`；strict retry 成功 → `ok`；
8. 完整 plan 门禁失败（缺 controls）仍携带 generation meta（attempts/max_tokens/finish_reason/completion_tokens）。

## 5. 本地验证（2026-12-21）

- 定向测试：`test_p401_stage09_truncation_recovery.py` + P-374/P-348/P-400/P-398/P-372/P-363 → **118 passed**（3.12s 级）。
- 全量非重型 pytest：**5601 passed / 6 failed（既有 Windows 环境性失败）/ 111 skipped**（303.92s）；相对 P-400 基线 5586 passed 净增 15 passed，无新增失败。
- `dc_validator`：RESEARCH+DESIGN+IMPLEMENTATION+CHECKLIST 4 文件待最终校验；`git diff --check` 待提交前执行。

## 6. C 站 Stage 09 现场复验

- 部署 `~/arc-p401-src`（HEAD + 本次 4 个文件同步）；新 run `~/arc-runs/p401-onsite-stage09`（复用 Stage 01–08，不改旧 run）。
- 现场结果（最终）：**首档 16384 仍截断**（`completion_tokens=16384`、`finish_reason=length`、WARNING `attempt 1/2`）→ 自动升档 `32768` 重试成功：`completion_tokens=18663`、`finish_reason=stop`、`truncated=false`；Stage 09 `status=done`、`verdict=pass`、`decision=proceed`、`elapsed_sec=585.221`、`tokens=47559`。
- `plan_meta.json`：`outcome="truncated_recovered"`、`attempts=2`、`max_tokens_tried=[16384,32768]`、`truncation_detected=true`、`truncation_recovered=true`、`received_keys` 含 `controls/ground_truth/ablations/metric_definition/metrics` 等 11 键。
- 新 plan 的 `metric_definition.primary_metric="adjusted_detection_delay_at_fixed_fap"`、`direction="minimize"`、`baseline=35.0`、`canary=15.0`；C 站 `plan_metric`/`validate_metric_definition` 现场返回该主指标且 `errors=[]`；`controls`/`ground_truth` 存在。
- 既有 P-400 `p400-onsite-stage09` 与 `p398-control-stage09` 保持不变，仅作历史基线。

## 7. 遗留与后续

- C 站 Stage 11/12 传播验证依赖 Stage 10 重新生成：现有 P-398 Stage 10 旧 `blueprint`/`metric_source` 声明 `metric=precision`，会遮蔽新 plan 的 `primary_metric=adjusted_detection_delay_at_fixed_fap`；本轮未重跑昂贵 Stage 10（约 55 分钟），P-400 传播继续由本地契约测试覆盖并在未来全新 run 中复核，记录于 CHECKLIST §4。
- provider cap 自动 clamp / capability 探测不在本批范围；如 32768 被 provider 拒绝，按 `truncated_retry_error` 显式暴露。
- U-3 9 阶段 × 3 域预算治理批按 A5 仍独立推进。

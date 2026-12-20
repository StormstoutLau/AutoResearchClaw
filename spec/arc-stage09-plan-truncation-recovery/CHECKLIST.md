# 验收清单：Stage 09 实验计划截断恢复与预算修复（P-401）

---
id: arc-stage09-plan-truncation-recovery-CHECKLIST
type: design
version: 1.0
status: accepted
date: 2026-12-21
depends: [arc-stage09-plan-truncation-recovery-IMPLEMENTATION]
upstream: arc-stage09-plan-truncation-recovery-IMPLEMENTATION
---

> **Feature**: arc-stage09-plan-truncation-recovery（P-401 缺陷型 S1；Stage 09 截断恢复/预算修复；T1）
> **创建日期**: 2026-12-21
> **状态**: accepted（S-1..S-5 已实施；测试/门禁/C 站复验读数见 §3-§5）
> **基于设计**: `DESIGN.md` §3-§7

---

## 1. 验收目标

- [x] Stage 09 主调用显式预算 16384（三域 `experiment_design`），截断时同 prompt 升档 32768 重试一次；
- [x] 截断响应（`truncated=True` 或 `finish_reason=="length"`）不解析、不进入 `ensure_methods`/P-400 校验/可识别性门禁；
- [x] 截断耗尽 `PAUSED` + `E_PLAN_TRUNCATED` + `decision="plan_truncated"`，不误报 `E_IDENTIFIABILITY_GAPS` / `E_METRIC_CONTRACT_INVALID`；
- [x] `plan_meta.json` 记录 outcome/attempts/max_tokens_tried/finish_reason/truncated/completion_tokens/received_keys/truncation_detected/recovered/error_code；
- [x] `EXPERIMENT_DESIGN_TRUNCATION_RECOVERY_ENABLED=False` 可恢复旧行为；
- [x] strict YAML retry 使用 16384，截断时归类截断耗尽；
- [x] 不新增依赖、不改全局 LLM 默认、不改 Stage 10/11/12/P-398/P-400 语义。

## 2. 决策裁决对照（U-1..U-4）

| 决策 | 裁决 | 验收证据 |
|---|---|---|
| U-1 | 初始 16384 + 截断升档 32768；不改全局默认/不接 role ladder | 三域 prompt 断言；测试 `[16384,32768]`；C 站实测首档 16384 截断后升 32768 |
| U-2 | 同 prompt 有界重试一次；不启用 continuation/json_repair；strict retry 16384 兜底 | 测试重试调用预算与 prompt 相同；strict retry 测试；无 continuation 代码引入 |
| U-3 | 截断分类先于 `_extract_yaml_block`/ensure_methods/校验/可识别性；耗尽 PAUSED+`E_PLAN_TRUNCATED`；不走 BUG-12 兜底 | `ensure_methods` monkeypatch 测试；error 不以 `E_IDENTIFIABILITY_GAPS` 开头；无 exp_plan.yaml |
| U-4 | LLM 路径统一写 `plan_meta.json`；字段对齐 P-398/OTel；日志不落 content | 成功/恢复/耗尽/strict 截断/门禁失败五类元数据测试；日志断言无 content |

## 3. 本地测试与门禁结果

- **定向回归**：P-401（新增）+ P-374 + P-348 + P-400 + P-398 + P-372 + P-363 → **118 passed**。
- **全量非重型 pytest**：**5601 passed / 6 failed（既有环境性失败）/ 111 skipped**（303.92s，相对 P-400 基线 5586 passed 净增 15 passed，无新增失败）。
- **spec/repo 门禁**：`dc_validator`（4 文档 0 违规）、`git diff --check`（0）；`step-gate`、`verify-anchor`、`step_enforce`（本地与 `--base origin/main`）、派生视图与其余 spec/repo 门禁在提交前执行并补记。

## 4. C 站现场复验

- 部署：`~/arc-p401-src`（HEAD + P-401 四个改动文件）；新 run：`~/arc-runs/p401-onsite-stage09`（复用 Stage 01–08；不改旧 run）。
- Stage 09（最终）：
  - 首档 16384 在 C 站 thinking 模型下仍截断：`completion_tokens=16384`、`finish_reason=length`、`prompt_tokens=6256`，触发 WARNING `attempt 1/2`，自动升档 32768；
  - 升档 32768 成功：`completion_tokens=18663`、`finish_reason=stop`、`truncated=false`；Stage 09 verdict `done/pass/decision=proceed/exit_class=ok/elapsed_sec=585.221/tokens=47559`；
  - `plan_meta.json`：`outcome="truncated_recovered"`、`attempts=2`、`max_tokens_tried=[16384,32768]`、`truncation_detected=true`、`truncation_recovered=true`、`received_keys` 含 11 键（含 `controls/ground_truth/ablations/metric_definition/metrics`）；
  - 新 plan：`metric_definition.primary_metric="adjusted_detection_delay_at_fixed_fap"`、`direction="minimize"`、`baseline=35.0`、`canary=15.0`；C 站 `plan_metric` 返回该主指标、`validate_metric_definition` 返回 `[]`，`controls/ground_truth` 均存在。
- Stage 11/12 传播验证（限制记录）：现有 P-398 `stage-10/blueprint.json`/`metric_source.json` 声明旧 `metric=precision`（source=blueprint），若直接复用会遮蔽新 `primary_metric`，且重跑 Stage 10 成本约 55 分钟；本轮未重跑 Stage 10，P-400 新 schema 传播继续由本地契约/集成测试覆盖，未来全新 run 复核。

## 5. 结论

- P-401 S-1..S-5 已实施并覆盖测试；C 站实测确认「16384 仍会被 thinking 截断、必须保留 32768 升档」，与 U-1 最终裁决一致。
- C 站 Stage 09 已验证 U-1 结论：**16384 仍会被 thinking 截断，必须保留 32768 升档**；P-401 恢复梯子与诊断元数据在真实现场生效。

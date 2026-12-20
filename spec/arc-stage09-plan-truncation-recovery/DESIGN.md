# 机制设计草案：Stage 09 实验计划截断恢复与预算修复（P-401）

---
id: arc-stage09-plan-truncation-recovery-DESIGN
type: design
version: 1.0
status: draft
date: 2026-12-21
depends: [arc-stage09-plan-truncation-recovery-RESEARCH]
upstream: arc-stage09-plan-truncation-recovery-RESEARCH
---

> **Feature**: arc-stage09-plan-truncation-recovery（P-401 缺陷型 S1；Stage 09 主调用截断恢复/预算修复 + 诊断可见化；T1；零门禁新规则 / 零新依赖）
> **创建日期**: 2026-12-21
> **状态**: draft（Step 3 机制设计完成；U-1..U-4 已最终裁决；实施与验收由后续 IMPLEMENTATION/CHECKLIST 承载）
> **上游**: `RESEARCH.md`（C 站 E1 实测、问题链、U-1..U-4 决策锚点 S-33..S-39）

---

## 1. 设计目标与范围边界

### 1.1 问题陈述

C 站实测（P-400 正式 run `p400-onsite-stage09` 与 pre-P-400 对照 `p398-control-stage09`）证明：Stage 09 `EXPERIMENT_DESIGN` 主调用在 thinking 模型下于 `max_tokens=8192` 截断（`completion_tokens=8192`、`finish_reason="length"`、`truncated=true`），截断后的 YAML 仍被 `yaml.safe_load` 解析出 8 个前置键，缺失 `controls`、`ground_truth`、`ablations`、`metric_definition`、`power` 等必需键；随后流程误入 `ensure_methods` 与可识别性门禁，最终以 `E_IDENTIFIABILITY_GAPS` / `unidentifiable_design` 暂停，真实根因（输出截断）被掩盖。

### 1.2 范围（In Scope）

- Stage 09 三域 `experiment_design` 提示词的显式输出预算声明；
- Stage 09 主调用/严格 retry 的截断检测、有限升档重试与分类；
- 截断耗尽时的显式失败语义（`PAUSED` + `E_PLAN_TRUNCATED`）与门禁顺序修正；
- `stage-09/plan_meta.json` 的生成诊断元数据与日志；
- 对应单测/回归测试与 C 站 `Stage 09 → 11 → 12` 复验（补齐 P-400 现场传播验证）。

### 1.3 范围外（Out of Scope）

- Stage 10/11/12 的实现变更（P-398/P-400 既有机制保持）；
- U-3 9 阶段 × 3 域全局提示词预算治理批（另立 P 批，按 A5 与 P-401 分开）；
- 全局 `LLMConfig.max_tokens` 默认值修改；
- YAML continuation 拼接 / `json_repair` 引入；
- P-400 `metric_definition` schema 语义变更（仅保持其校验顺序在截断分类之后）。

## 2. 设计依据（决策锚点）

- **内部 E1**：P-398 Stage 11 resource planning C 站 8192 截断→16384 成功（completion=10082，余量 6302）；`_execution.py:70-74` 常量与 L124-L290 恢复/降级模式；Stage 09 P-374 注释历史 4096 截断；P-388 `limits.py:180-215` role ladder 未接入 Stage 09；P-374/P-400 计划契约门禁均以 `PAUSED` + 显式错误码暴露。
- **外部 T1**：S-33 Anthropic Handling stop reasons（always check `stop_reason`；截断显式处理与更高 `max_tokens` 重试）；S-37 Anthropic Structured Outputs Troubleshooting（JSON 截断提高 `max_tokens`；thinking 与输出共享预算）；S-31 Microsoft Foundry reasoning（reasoning 计入输出上限）；S-26 QwenCloud thinking（上限约束，Qwen 参考 32768）；S-36 OpenTelemetry GenAI 语义约定（`finish_reasons`、`input_tokens`/`output_tokens`）；S-30 AWS REL05-BP01（失败日志化、避免把回退作为主路径）；S-14/S-15 失败可见性。
- **外部 T2**：S-38 arXiv 2610.25480（C1 有界重试、不同预算不等于原样重复；C3 不完整回答不得当完整交付）；S-34 YAML 1.2.2（不完整加载）；S-35 yaml-validator（语法成功≠必需键齐全）。
- **约束**：不新增依赖、不修改全局 LLM 默认、不记录 prompt/plan 正文、保持 legacy plan 兼容、回退开关可关闭。

## 3. 最终裁决 U-1..U-4

> 本节为 owner 最终裁决记录，后续实施不得偏离；如需修订，另立决策条目并重绑 digest。

### U-1 初始预算与升档档位：**初始 16384，截断时升档 32768**

- **决定**：
  - 三域 `experiment_design` 提示词条目显式声明 `"max_tokens": 16384`；
  - 代码侧以常量 `EXPERIMENT_DESIGN_DEFAULT_MAX_TOKENS = 16384` 兜底：`max(int(sp.max_tokens or 0), 16384)`；
  - 截断且上一档 `< 32768` 时，唯一一次升档重试使用 `EXPERIMENT_DESIGN_RECOVERY_MAX_TOKENS = 32768`；
  - 不改全局 `LLMConfig.max_tokens`；不接入 P-388 role ladder（避免扩大范围）。
- **理由**：thinking 模型与可见 YAML 共享输出上限（S-37/S-31）；C 站 Stage 09 8192 必截断，16384 与 P-398 现场成功档一致；首呼 16384 避免每轮 thinking run 必先浪费一次截断调用；32768 与 QwenCloud thinking 上限锚点一致（S-26）。若首呼被自定义配置提高到 ≥32768，则不降档、不重复升档。

### U-2 重试策略：**同 prompt 更高预算重试一次；不启用 continuation；保留 strict YAML retry 作为非截断解析失败兜底**

- **决定**：
  - 主调用截断（`resp.truncated is True` 或 `finish_reason == "length"`）时，**不解析、不进入 `ensure_methods`**；记录 WARNING（attempt/max_tokens/finish_reason/completion_tokens，不落 content），最多再调用一次**相同 system/user prompt**，预算 `32768`；
  - 升档后仍截断 → 判定截断耗尽，按 U-3 返回 `PAUSED`；
  - **不启用 YAML continuation / `json_repair`**（跨响应拼接破坏 YAML 结构；S-38 C3 要求不完整回答不得当完整交付）；
  - 非截断但 YAML 不可解析时，保留现有 BUG-12 strict YAML retry 一次（使用 `16384` 预算与现有必需键 `proposed_methods/ablations/metrics/controls/ground_truth/metric_definition` 要求）；若 strict retry 也截断，则归入截断耗尽，不继续重试；
  - 不对同一预算/同请求原样重复（S-38 C1）；总调用上限：主调用最多 2 次（含升档），strict retry 最多 1 次。
- **理由**：S-37/S-33 支持「更高预算重试」；S-38 C1 要求有界与区分可重试原因；P-398 已验证两档模式；P-399 U-4 既已裁定 JSON/YAML 不默认 continuation 与 `json_repair`。

### U-3 截断耗尽失败语义与门禁顺序：**先分类、PAUSED + `E_PLAN_TRUNCATED`**

- **决定**：
  - 截断检测/重试耗尽必须在 `_extract_yaml_block`、`ensure_methods`、`validate_metric_definition`、`identifiability_gaps` 之前分类；
  - 截断耗尽返回：
    - `status=StageStatus.PAUSED`
    - `error="E_PLAN_TRUNCATED: ..."`（含 attempts/max_tokens_tried/finish_reason/completion_tokens 摘要）
    - `decision="plan_truncated"`
    - `artifacts=("plan_meta.json",)`、`evidence_refs=("stage-09/plan_meta.json",)`
    - `plan_meta.json` 的 `outcome="truncated_exhausted"`
  - 截断耗尽**不得**进入 BUG-12 占位兜底（`_plan_source` 不降级为 fallback placeholder），也不得触发 `E_IDENTIFIABILITY_GAPS` / `E_METRIC_CONTRACT_INVALID`；
  - 截断恢复成功（第二档完成且 `finish_reason != "length"`）后正常进入既有解析/修复/P-400 校验/可识别性门禁；`plan_meta.outcome="truncated_recovered"`（无截断则 `outcome="ok"`）；
  - `E_IDENTIFIABILITY_GAPS` 仍仅面向「完整响应但确实缺控制/真值」的计划；`E_METRIC_CONTRACT_INVALID` 仍保持 P-400 语义（缺失 legacy 兼容，显式非法暂停）。
- **理由**：S-38 C3 / S-30 要求不完整结果不得当完整结果交付且失败需显式日志化；P-374/P-400 Stage 09 计划契约门禁都采用 `PAUSED` + 显式错误码，保持人工修复后 resume 的一致语义；明确错误码消除「截断误报为不可识别」的归因错位。

### U-4 诊断与元数据可见性：**对齐 P-398 `_meta` 与 OTel 口径，Stage 09 LLM 路径统一写 `plan_meta.json`**

- **决定**：
  - Stage 09 LLM 路径（成功/升档恢复/截断耗尽/现有 schema 或可识别性门禁失败）均写 `stage-09/plan_meta.json`；保留现有失败字段并新增生成字段：
    - `outcome`: `"ok"` / `"truncated_recovered"` / `"truncated_exhausted"` / 既有 `"schema_deficient"` / `"unidentifiable_design"` / `"metric_contract_invalid"` / `"identifiability_not_gated"` 等
    - `attempts`（主调用实际次数）
    - `max_tokens_tried`（如 `[16384, 32768]`）
    - `finish_reason`（最后一次主调用）
    - `truncated`（最后一次是否截断）
    - `completion_tokens`（最后一次主调用 completion 用量；如可得）
    - `received_keys`（可解析时）
    - `truncation_detected` / `truncation_recovered`（布尔）
    - `error_code`（失败时显式码，如 `E_PLAN_TRUNCATED`）
  - 升档重试时 logger WARNING 记录 attempt/max_tokens/finish_reason/completion_tokens（不落 content）；截断耗尽 ERROR；沿用 P-398 不记录完整 prompt/plan 内容的约束；
  - `llm_calls.jsonl` 维持现有逐调用记录（已有 `finish_reason/truncated/max_tokens/completion_tokens`），不新增敏感正文；
  - 必需键完整性与 P-400 `validate_metric_definition`/`identifiability_gaps` 仍在非截断完整 plan 上执行；不改变缺失 `metric_definition` 的 legacy 兼容规则。
- **理由**：S-36 OTel 要求 GenAI 调用记录 `finish_reasons` 与 token usage；S-35 语法解析成功不保证必需键；内部 `plan_meta.json` 当前缺生成诊断字段，现场只能反查 `llm_calls.jsonl`；字段口径对齐 P-398 `_meta` 降低运维理解成本。

## 4. 机制设计

### 4.1 组件与开关（S-1..S-5）

- **S-1 提示词预算声明**：`researchclaw/prompts/{ml,hep,biology}.py` 的 `experiment_design` 条目加入 `"max_tokens": 16384`。
- **S-2 常量与回退开关**（`_experiment_design.py`）：
  - `EXPERIMENT_DESIGN_TRUNCATION_RECOVERY_ENABLED = True`
  - `EXPERIMENT_DESIGN_DEFAULT_MAX_TOKENS = 16384`
  - `EXPERIMENT_DESIGN_RECOVERY_MAX_TOKENS = 32768`
  - `EXPERIMENT_DESIGN_MAX_CALL_ATTEMPTS = 2`
  - 开关为 `False` 时恢复旧行为：不检测截断（除 strict retry 既有逻辑）、不升档、不写成功路径 `plan_meta`、不产生 `E_PLAN_TRUNCATED`；提示词 S-1 预算仍生效。
- **S-3 截断判定与恢复主流程**：
  - `_is_truncated(resp)`：`getattr(resp, "truncated", False) is True or getattr(resp, "finish_reason", None) == "length"`；
  - 主调用：`max_tokens = max(int(sp.max_tokens or 0), EXPERIMENT_DESIGN_DEFAULT_MAX_TOKENS)`；记录 attempts/max_tokens_tried/finish_reason/truncated/completion_tokens；
  - 若截断且 attempts < 2 且当前 budget < `32768`：WARNING + 同 prompt 升档重试；
  - 若仍截断（或首档已 ≥32768 且截断）：返回截断耗尽语义（S-4）；
  - 若不截断：进入既有 `_extract_yaml_block`/`yaml.safe_load` 流程；若解析失败进入既有 BUG-12 strict retry（`max_tokens=16384`），若 strict retry 截断归入截断耗尽；解析成功则继续既有 `ensure_methods` → P-400 校验 → 可识别性门禁。
- **S-4 截断耗尽路径**：写 `plan_meta.json`（`outcome="truncated_exhausted"` 等），ERROR 日志，返回 `PAUSED` / `E_PLAN_TRUNCATED` / `decision="plan_truncated"`；不写 `exp_plan.yaml`，不进入 `ensure_methods` / `validate_metric_definition` / `identifiability_gaps`。
- **S-5 元数据与日志**：统一 `_plan_meta_payload` 组装；成功/恢复写 `outcome="ok"/"truncated_recovered"`；保留既有错误路径字段；日志不输出 plan/content；字段对齐 P-398 `_meta` 与 OTel 命名语义（落盘字段保持本仓既有 snake_case）。

### 4.2 流程（伪代码）

```text
sp = PromptManager().for_stage("experiment_design")
budget = max(int(sp.max_tokens or 0), 16384)
attempts = 0; tried = []
resp = call_llm(sp, budget); attempts += 1; tried.append(budget)
while _is_truncated(resp) and recovery_enabled and attempts < 2 and budget < 32768:
    WARNING(attempts, budget, finish_reason, completion_tokens)
    budget = 32768
    resp = call_llm(sp, budget); attempts += 1; tried.append(budget)
if _is_truncated(resp):
    write plan_meta(outcome="truncated_exhausted", attempts, tried,
                    finish_reason, truncated=True, completion_tokens,
                    error_code="E_PLAN_TRUNCATED")
    return PAUSED / E_PLAN_TRUNCATED / decision="plan_truncated"
parse response -> if parse fails: strict YAML retry (max_tokens=16384)
    if strict retry truncated: same truncated_exhausted path
ensure_methods -> validate_metric_definition -> identifiability_gaps (unchanged)
write plan_meta(outcome="truncated_recovered" if any truncation else "ok", ...)
```

### 4.3 兼容性与回退

- 旧 plan/旧 prompt 无 `max_tokens` 时：代码以 `max(None, 16384)=16384` 起，不破坏旧配置；
- `EXPERIMENT_DESIGN_TRUNCATION_RECOVERY_ENABLED=False`：恢复旧解析/门禁行为（供紧急回退）；
- 不修改 Stage 10/11/12、P-398/P-400 既有行为、全局 LLM 默认、既有错误码；
- YAML 解析成功但截断的旧缺陷路径必须被关闭：任何截断响应不得进入后续语义校验与兜底。

## 5. 变更清单（设计引导）

| 文件 | 变更 |
|---|---|
| `researchclaw/prompts/ml.py`、`hep.py`、`biology.py` | `experiment_design` 增加 `"max_tokens": 16384` |
| `researchclaw/pipeline/stage_impls/_experiment_design.py` | S-2 常量/开关；`_is_truncated` 与有界升档；截断耗尽 `E_PLAN_TRUNCATED`/`PAUSED`；`plan_meta` 元数据；strict retry 截断归类 |
| `tests/test_p401_stage09_truncation_recovery.py`（新增） | 截断首档→16384/32768 升档成功；两档均截断→PAUSED + `E_PLAN_TRUNCATED` + 不进入 ensure_methods/门禁；开关关闭旧行为；三域 prompt `max_tokens=16384`；`plan_meta` 字段；strict retry 截断归类；旧 schema/正常路径零回归 |
| `tests/test_rc_prompts.py` 等 | 如需同步三域 prompt 契约断言 |
| spec/PROGRESS/session | 实施/验收/门禁结果与 C 站复验记录 |

## 6. 测试与验收计划

- **单元测试**：覆盖 S-1..S-5 与 U-1..U-4；fake LLM 可返回 `finish_reason="length", truncated=True` 与后续完整响应；断言重试预算 `[16384, 32768]`、不调用 `ensure_methods` on truncated、`plan_meta` 字段、`PAUSED` 结果与错误码、开关关闭。
- **回归**：P-374 strict retry、P-398 resource planning、P-400 metric_definition 契约测试零回归；全量非重型 pytest 无新增失败。
- **门禁**：`dc_validator`、`step-gate`/`verify-anchor`、`step_enforce`（本地与 `--base origin/main`）、派生视图与全部 spec/repo 门禁。
- **C 站复验**：新部署源码 + 新 run 重跑 `Stage 09 → 11 → 12`（不改旧 run）：
  1. Stage 09 不再因 8192 截断而 PAUSED；`plan_meta.attempts/[16384,32768]` 记录真实；
  2. 真实 LLM 输出 `metric_definition.primary_metric`（属于 `metrics`）与 `direction: maximize|minimize`；
  3. Stage 10 `metric_source` 生效；Stage 11 `metric_expectation` 非空主指标/方向；
  4. Stage 12 `metric_contract.json` 通过、`resolved_key == primary_metric`、`metric_declaration` 不再 `config_fallback`/`direction_declaration_missing=warn`；若 sandbox `results.json` 带 `conditions/per_condition` 映射，确认 `metric_condition_count` 无误报。

## 7. 风险与边界

| 风险 | 缓解 |
|---|---|
| 32768 超出某些 provider/model 输出 cap | 与 QwenCloud thinking 上限 32768 对齐（S-26）；若现场 HTTP 400，按截断重试失败显式 `E_PLAN_TRUNCATED` 元数据/错误上报（后续可另立 cap 检测批）；不静默回退 |
| 预算提高导致时延/账单增加 | `max_tokens` 是上限，仅实际生成计费；首呼 16384 避免 thinking 模型必截断重试；重试最多 1 次主调用 |
| 截断误判（provider 未填 `truncated`/`finish_reason`） | 两者 OR 判定；fake/真实字段测试；`llm_calls` 保留原始值 |
| 成功路径新增 `plan_meta.json` 影响既有消费方 | 新增字段保持向后兼容并补测试；仅 `outcome=ok/truncated_recovered`；如有消费方冲突在实现阶段同步调整 |
| 开关关闭后行为与旧版差异（提示词 16384） | 文档记录：开关关闭只关闭截断检测/恢复/诊断（S-2..S-5），S-1 预算保留；紧急回退可另改配置 |

## 8. 未决项

- U-1..U-4 已在 §3 最终裁决，无设计未决项。
- 跟踪项（非阻塞）：provider cap 自动 clamp / capability 探测留待现场出现 HTTP 400 后另立批次；U-3 9 阶段预算治理批仍按 A5 独立推进。

## 9. 变更记录

| 版本 | 日期 | 变更 |
|---|---|---|
| 1.0 | 2026-12-21 | P-401 DESIGN 初版；最终裁决 U-1..U-4（初始 16384/升档 32768；同 prompt 有界重试；PAUSED+`E_PLAN_TRUNCATED`；`plan_meta` 诊断对齐 P-398/OTel） |

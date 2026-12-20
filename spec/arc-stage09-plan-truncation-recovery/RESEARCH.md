# 调研文档：Stage 09 实验计划截断恢复与预算修复（P-401）

---
id: arc-stage09-plan-truncation-recovery-RESEARCH
type: design
version: 1.1
status: draft
date: 2026-12-21
depends: []
upstream: null
---

> **Feature**: Stage 09 实验计划截断恢复与预算修复
> **创建日期**: 2026-12-21
> **状态**: draft（调研阶段完成 + U-1..U-4 决策锚点 v1.1 补强，待 design/implement 审批）
> **Spec 步骤**: Step 1-2（research）

---

## 1. 调研目标

**核心问题**:
1. 为什么 Stage 09（`EXPERIMENT_DESIGN`）在 C 站主调用 `finish_reason="length"` 截断后，仍把半截 YAML 当作正常计划继续解析，最终以 `controls/ground_truth` 缺失 `PAUSED`，而不是暴露「输出被截断」？
2. 问题链的每一环分别是什么：预算来源、thinking 输出消耗、YAML 解析/修复链、strict retry 可达性、可识别性门禁与 P-400 新校验的交互？
3. 与仓库既有先例（P-374 Stage 09 截断、P-398 Stage 11 resource planning 截断恢复、P-375/P-235 Stage 10 截断守卫、P-388 预算档位）相比，P-401 应优先在哪一层修复，哪些属于后续设计决策？

## 2. 调研方法

### 2.1 使用的工具

| 工具 | 用途 | 查询/范围 |
|------|------|------|
| Grep / Read | 仓内代码与既有 spec 审计 | `_experiment_design.py`、`_execution.py`、`limits.py`、`prompts/ml.py`/`hep.py`/`biology.py`、P-374/P-398/P-400 文档与测试 |
| C 站 SSH 只读检查 | 复现与取证 | `~/arc-runs/p400-onsite-stage09`、`~/arc-runs/p398-control-stage09`、`~/arc-runs/p400-onsite-stage11` 既有产物、`llm_calls.jsonl` |
| WebSearch | 外部锚点检索 | Anthropic stop reasons / YAML 规范 / YAML required-key 验证 |

### 2.2 调研范围

- **时间范围**: 2026-12-20 ~ 2026-12-21（C 站实测与 P-400 合并后状态）
- **领域**: ResearchClaw Stage 09 实验设计计划生成链（LLM 预算、解析、可识别性门禁）
- **排除**: Stage 10 代码生成、Stage 11 resource planning 的既有 P-398 机制（仅作先例对照）；不重跑旧 run，不修改旧产物

### 2.3 调研档位（S0 / S1 / S2）

- **档位**: **S1 缺陷型**（可复现的 Stage 09 截断/误归因缺陷；本地 E1 已足够定位根因，外部 T1/T2 只作补强锚点）
- **最小来源**: 本机 E1 ≥ 2（C 站 P-400 与控制组实测 + 仓内代码审计）；另补 3 条外部/规范锚点（S-33..S-35）
- **豁免说明**: 本批为缺陷根因分析，C 站实测与代码已形成闭环；外部检索用于验证「`finish_reason=length` 必须显式处理」「不完整 YAML 可被解析但缺键」的通用性，不作为根因唯一依据

### 2.4 降级链

| 目标通道 | 实际走到 | 结果 |
|---------|---------|------|
| WebSearch `OpenAI API finish_reason length ...` | WebSearch 返回空结果 | 降级：复用 P-399 既有 T1 锚点 S-31（Microsoft Foundry reasoning 计入输出预算）与 S-32（`finish_reason=length` 表示不完整）；不声称无此类文档 |
| WebSearch `Anthropic API stop_reason max_tokens ...` | Anthropic 官方文档命中 | 成功：S-33 |
| WebSearch `YAML parser truncated document partial keys required fields` | YAML 1.2.2 / yaml-validator 命中 | 成功：S-34/S-35 |

### 2.5 标准工具复用检查（立项前置）

| 问题域 | 候选标准工具 | 接入成本 | 许可 / 离线约束 | 判定 |
|--------|-------------|---------|----------------|------|
| 输出截断检测 | 仓内已有 `resp.truncated`/`finish_reason` 字段（`_execution.py`、`_code_generation.py` 先例） | 低 | 仓内已有 | **复用** |
| 预算档位/恢复策略 | 仓内 P-398 resource planning 恢复模式（8192→16384、attempts、`_meta`）与 P-388 `limits.py` 档位 | 低 | 仓内已有 | **复用/对齐** |
| YAML 完整性校验 | `yaml.safe_load` + 仓内 `identifiability_gaps` / `validate_metric_definition`；外部 `yaml-validator` 仅可检测缺键但无法替代业务语义校验 | 中（引新依赖） | 新增第三方依赖不符合本批最小改动 | **不接入，复用现有校验** |
| continuation 拼接 | 仓内 `_chat_continuation`（Stage 10 先例） | 中 | 已有 | **候选，设计阶段再裁决**（YAML 拼接风险高于 JSON/代码） |

- **自研理由**: 不引入新依赖；复用仓内截断判定字段、P-398 恢复模式与现有 YAML/业务校验函数，仅补齐 Stage 09 缺口。

## 3. 调研发现

### 3.1 C 站实测：P-400 现场 run 与 pre-P-400 对照

**P-400 正式验证 run** `~/arc-runs/p400-onsite-stage09`（新部署 `~/arc-p400-src`，仅复制 Stage 01–08 产物，不改旧 run）：

| 字段 | 值 |
|---|---|
| `stage` / `model` | `EXPERIMENT_DESIGN` / `halogen-qwen3.8-flash-next` |
| 主调用 `prompt_tokens` / `max_tokens` | `6256` / `8192` |
| `completion_tokens` / `finish_reason` / `truncated` | `8192` / `length` / `true` |
| `elapsed_sec` | `143.828` |
| 修复调用（`ensure_methods`） | `prompt_tokens=176`、`completion_tokens=402`、`max_tokens=1200`、`finish_reason=stop`、`elapsed_sec=6.744` |
| `received_keys`（截断解析结果） | `baseline_architectures, baselines, datasets, metrics, objectives, proposed_methods, regime_factors, regime_grid` |
| 缺失的必需键 | `controls`、`ground_truth`、`ablations`、`metric_definition`、`power` 等 |
| Stage 09 verdict | `status=paused`、`decision=unidentifiable_design`、`E_IDENTIFIABILITY_GAPS: missing controls.positive, controls.negative, ground_truth.definition`、`elapsed_sec=150.704`、`tokens=15026` |

**pre-P-400 对照 run** `~/arc-runs/p398-control-stage09`（`~/arc-p398-src`，同样复制 Stage 01–08）：

| 字段 | 值 |
|---|---|
| `prompt_tokens` / `max_tokens` | `6130` / `8192` |
| `completion_tokens` / `finish_reason` / `truncated` | `8192` / `length` / `true` |
| `elapsed_sec` | `144.981` |
| Stage 09 verdict | 同样 `paused` / `unidentifiable_design`：缺 `controls.positive`、`controls.negative`、`ground_truth.definition` |

**结论**:
- P-400 让 prompt 增加约 126 tokens（6256 vs 6130），但**对照 run 同样在 8192 截断**，因此 Stage 09 截断是既有缺陷，不是 P-400 回归。
- 主调用在 `finish_reason=length` 后没有截断恢复；第二阶段只执行 `ensure_methods` 修复（补 proposed_methods 契约），无法补齐 `controls/ground_truth/ablations/metric_definition`。
- 由于部分 YAML 可解析为 dict，BUG-12/P-374 的 strict YAML retry（仅在 `parsed` 非 dict 时触发）完全不可达。

### 3.2 仓内代码链审计（E1）

#### 3.2.1 预算来源

- 三域 `experiment_design` prompt 条目（`researchclaw/prompts/ml.py:364`、`hep.py:490`、`biology.py:97`）均**未声明 `max_tokens`**；`PromptManager.for_stage` 返回 `RenderedPrompt(max_tokens=entry.get("max_tokens"))` 即 `None`（`researchclaw/prompts/manager.py:260`）。
- `_execute_experiment_design` 主调用使用 `max_tokens=sp.max_tokens`（`_experiment_design.py:423-429`）；当其为 `None` 时 `_chat_with_prompt` 不传 `max_tokens`（`_helpers.py:908-910`），落入 LLM client 默认预算（本次实测 `8192`）。
- 对照先例：
  - P-398 `resource_planning` 已显式设置 `max_tokens: 8192` 并实现截断检测/升档 16384 重试（`_execution.py:70-290`；C 站首呼 8192 `finish_reason=length` → 16384 `completion=10082` 成功）。
  - P-388 `limits.py` 提供 `ladder_start_for_role`（`limits.py:180-215`），但 Stage 09 直连 `_chat_with_prompt`，未走该角色的预算阶梯。
  - P-374 注释已记录 C 站 Stage 09 主回复曾在 4096 截断（`_experiment_design.py:254-255`），当时修复仅加强了 strict retry 的必需键，没有为**主调用**加截断检测。

#### 3.2.2 解析与修复链

- 主调用返回后直接 `_extract_yaml_block(resp.content)` → `yaml.safe_load`（`_experiment_design.py:430-441`），**全程未检查 `resp.truncated` 或 `finish_reason == "length"`**。
- 截断内容仍可能被 `yaml.safe_load` 解析为 dict（本次实测解析出 8 个前置键），于是：
  - 跳过 `parsed` 非 dict 的分支（`_experiment_design.py:484-509` 的 BUG-12 strict YAML retry）；
  - 进入 `ensure_methods`（`_experiment_design.py:467-479`），该修复只保证 `proposed_methods` 存在，第二次 LLM 调用不会补齐其他必需键；
  - 随后直接进入可识别性门禁（`_experiment_design.py:630+`），把「截断导致的缺键」误报为设计不完整。

#### 3.2.3 与 P-400 校验的交互

- P-400 的 `validate_metric_definition`（`_experiment_design.py:634`）仅对**显式非法/矛盾**的 `metric_definition` 报错；字段完全缺失按 legacy 兼容返回空错误列表。
- 因此本次截断结果缺少 `metric_definition` 时，P-400 的 `E_METRIC_CONTRACT_INVALID` 不会触发；门禁继续走到可识别性缺口，最终 `E_IDENTIFIABILITY_GAPS` / `unidentifiable_design`。这是「诊断归因错位」而非校验逻辑错误。

#### 3.2.4 可识别性门禁

- `identifiability_gaps(plan)` 检查 `controls.positive/negative` 与 `ground_truth.definition`；截断计划缺这些键时返回 unrecoverable，Stage 09 按设计 `PAUSED`（`_experiment_design.py:690-710` 附近）。
- 现状没有在门禁前区分「模型输出截断」与「模型主动漏写」；也没有把 `finish_reason/max_tokens/truncated/attempts` 写入 `plan_meta.json`，现场只能从 `llm_calls.jsonl` 反查。

### 3.3 外部/社区锚点（补强）

- **S-33 Anthropic API Handling stop reasons（T1）**：`stop_reason == "max_tokens"` 表示响应被截断，官方建议显式检测并按需以更高 `max_tokens` 重新请求；工具调用场景亦明确「若在 max_tokens 截断则用更大 max_tokens 重试」。
- **S-34 YAML 1.2.2 规范（T1）**：YAML 加载存在多个失败点，且不完整文档可能产生「不完整加载」；语法可读不等于内容完整，必须做结构/必需字段校验。
- **S-35 yaml-validator 0.1.0（T2）**：社区工具专门提供「默认 YAML 必需键存在性 + 类型检查」，理由是单纯 YAML 解析无法保证必需 key 齐全（与本仓 `controls/ground_truth/metric_definition` 缺失同构）。
- **复用 P-399 T1 锚点**：S-31（Microsoft Foundry reasoning：`max_output_tokens`/`max_completion_tokens` 同时计入 reasoning + 可见输出）；S-32（`finish_reason=length` 表示输出不完整）。


### 3.4 设计阶段 U-1..U-4 决策锚点补强（2026-12-21，v1.1）

在初版问题链基础上，针对 U-1..U-4 继续检索外部/官方/工程实践与仓内先例，锚点如下（每条决策均达到「≥1 条 T1/T2 外部 + 内部 E1 先例」）：

#### U-1 初始预算与升档档位

- **S-37（T1，Anthropic Structured Outputs Troubleshooting）**：结构化输出被截断（JSON cut off）时的处理是提高 `max_tokens` 重试；并明确提示「给 thinking 和 JSON 都留出空间」——thinking tokens 计入同一输出上限，许多模型默认开启 thinking；到达上限时 `stop_reason="max_tokens"`。
- **S-31（T1，P-399 复用）**：Microsoft Foundry reasoning：`max_output_tokens`/`max_completion_tokens` 同时计入 reasoning 与可见输出。
- **S-26（T1，P-399 复用）**：QwenCloud Thinking：思考开启时 `max_tokens` 受模型上限约束（Qwen 参考 32768），预算不是仅按可见 YAML 估算。
- **内部 E1**：P-398 Stage 11 resource planning 现场 8192 首呼截断（completion=8192，finish_reason=length），升 16384 后成功（completion=10082，余量 6302）；P-398 代码常量 8192/16384（`_execution.py:70-74`）。P-401 C 站 Stage 09 8192 同样截断；`limits.py:180-215` 已有 role ladder（默认 8192，档位 32768/HARD_MAX），但 Stage 09 直连 `_chat_with_prompt` 未接入。
- **证据指向**：Stage 09 初始预算至少需覆盖「thinking + 完整 YAML」；16384 是与 P-398 现场成功档一致的基线候选；若 provider 上限未知或较低，需保留「先 8192 后升档」与 cap 检测的备选，不应仅靠全局默认。具体 A/B 档位留给 DESIGN 最终裁决，当前证据支持在 16384 及以上定基线、并保留升档能力。

#### U-2 重试策略（升档重发 / 精简 strict prompt / continuation）

- **S-33（T1，Anthropic Handling stop reasons）**：官方最佳实践第 1 条 `Always check stop_reason`；截断响应给出 continuation 示例（assistant 回填截断内容 + 要求 continue），并说明工具块截断时应以更高 `max_tokens` 重试；在 fallback 最佳实践中将 continuation prompt 列为兜底手段（官方文档同时要求先处理 stop_reason）。
- **S-37（T1）**：截断的结构化输出直接重试更高 `max_tokens`，核心修复是预算而不是改变输出结构。
- **S-38（T2，arXiv 2610.25480，LLM 调用一致性参考实现）**：
  - C1：只对可重试原因重试，且不得对「同一成功但畸形的响应」原样无限重复；重试须有尝试上限 `K` 与总预算 `B`；
  - C3：**绝不能把不完整回答当作完整结果交给应用**（"never present an incomplete answer as complete"），失败时应显式异常/状态，由调用方决定保留或丢弃部分结果。
- **内部 E1**：P-398 采用「首呼 8192 → 截断判定 → 升档 16384 重试（最多 2 次）→ 仍失败记录 `fallback_reason`/`degraded`」的固定梯子（`_execution.py:124-181`）；Stage 10 对代码/工具截断有 `_chat_continuation`（`_code_generation.py:2062-2085`），但 P-399 U-4 已裁定 JSON/结构化场景仅 partial JSON 非空且必要时才考虑 continuation，不默认启用 `json_repair`；BUG-12/P-374 strict YAML retry 目前只在 `parsed` 非 dict 时触发，且需保持 P-400 的 `metric_definition` 必需键。
- **证据指向**：主路径应为「截断判定 → 更高预算重试（有界 attempts）」；**同预算原样重复无意义**（S-38 C1），**continuation 不应作为 YAML 默认修复**（跨响应拼接破坏 YAML 结构，留待后续有明确现场证据再评估）；精简 strict YAML retry 可作为预算仍不足时的最后兜底，但必须同样经过截断判定与必需键校验。

#### U-3 截断耗尽后的失败语义（PAUSED vs FAILED）与门禁归因

- **S-38 C3（T2）**：不能将不完整结果当完整结果交付；必须显式暴露失败/不完整状态。
- **S-30（T1，P-399 复用，AWS Well-Architected REL05-BP01）**：优雅降级仅适用于非核心依赖；失败操作需日志化，回退路径应简化并测试，且一般应避免把回退作为主路径；对核心实验计划，不能静默把截断计划当有效计划进入后续阶段。
- **S-14/S-15（P-399 复用）**：失败访问/静默 fallback 的可见性要求（显式错误/审计与告警）。
- **内部 E1**：Stage 09 既有契约门禁采用 **PAUSED** —— P-374 可识别性缺口 `E_IDENTIFIABILITY_GAPS`（`_experiment_design.py:690-710` 附近）、P-400 metric 声明非法 `E_METRIC_CONTRACT_INVALID`（`_experiment_design.py:630-660` 附近）；P-398 Stage 11 对非恢复性降级默认可见 DONE + `_meta` + ERROR，严格模式 C 才 FAILED（P-400 A1 签核）。P-372 注释明确兜底占位 plan 不做语义判档，避免把解析/模型故障升级为可识别性暂停。
- **证据指向**：U-3 的核心不是「选 PAUSED 还是 FAILED 谁更高级」，而是**截断必须是显式、独立、先于语义门禁的分类**：截断重试耗尽时应返回显式 `E_PLAN_TRUNCATED`（`plan_meta.outcome` 对应 `truncated`/`truncated_exhausted`），不得继续把半截计划送进 `ensure_methods`/`identifiability_gaps` 而误报 `unidentifiable_design`；是否以 PAUSED（与 Stage 09 计划契约门禁一致、允许人工修复后 resume）还是 FAILED（模型/预算不可恢复）终止，留给 DESIGN 裁决，当前证据倾向 **PAUSED + 显式截断错误码**（与 P-374/P-400 计划门禁一致），并保留「不得静默进入后续阶段」的硬约束。

#### U-4 诊断与元数据可见性

- **S-36（T1，OpenTelemetry GenAI Semantic Conventions/博客）**：GenAI 调用必须记录 `gen_ai.response.finish_reasons` 与 `gen_ai.usage.input_tokens`/`gen_ai.usage.output_tokens`（以及请求模型、响应模型等），用于区分 `stop` 与 `length` 等停止原因和追踪预算消耗。
- **S-35（T2，yaml-validator）**：YAML 语法解析成功不代表必需键齐全，需要独立的必需键校验与清晰错误信息。
- **内部 E1**：`llm_calls.jsonl` 已有 `max_tokens`/`completion_tokens`/`finish_reason`/`truncated`/`elapsed_sec`；P-398 Stage 11 `_meta` 已记录 `source/degraded/fallback_reason/attempts/max_tokens_tried/finish_reason/truncated/completion_tokens`（`_execution.py:124-290`）；但 Stage 09 `plan_meta.json` 当前仅有 `outcome/received_keys/next_action` 等，不含 `finish_reason`/`truncated`/`attempts`/`max_tokens_tried`/`completion_tokens`，导致现场只能反查 `llm_calls.jsonl`，且阶段 verdict 只暴露下游 `E_IDENTIFIABILITY_GAPS`。
- **证据指向**：无论 U-1/U-2/U-3 如何定，Stage 09 都应将截断/重试元数据写入 `plan_meta.json`（字段口径对齐 P-398 `_meta` 与 OTel：attempts、max_tokens_tried、finish_reason、truncated、completion_tokens、received_keys、outcome/error），并在 `ensure_methods` 与可识别性/metric 契约门禁前记录截断分类与必需键检查结果；日志不得输出完整 prompt/plan 内容（沿用 P-398 不落 content 约束）。

### 3.5 U-1..U-4 锚点覆盖小结

| 决策 | 外部 T1 | 外部 T2 | 内部 E1 | 证据充分性 |
|---|---|---|---|---|
| U-1 预算/升档 | S-26、S-31、S-37 | — | P-398 C 站 8192→16384 成功；P-401 C 站 Stage 09 8192 截断；`limits.py` role ladder 未接入 | 充分（预算须含 thinking；16384 为候选基线） |
| U-2 重试策略 | S-33、S-37 | S-38 C1/C3 | P-398 两档重试；`_code_generation._chat_continuation`；BUG-12 strict retry 不可达 | 充分（有界更高预算重试；不默认 continuation；同预算勿原样重复） |
| U-3 失败语义/归因 | S-30、S-14/S-15 | S-38 C3 | P-374/P-400 计划契约门禁 PAUSED；P-398 可见降级/严格模式 FAILED；P-372 兜底不判档 | 充分（截断先分类、显式错误码、不得半截进入门禁；PAUSED+`E_PLAN_TRUNCATED` 为倾向） |
| U-4 诊断元数据 | S-36 | S-35 | P-398 `_meta` 字段；`llm_calls.jsonl` 已有字段；`plan_meta.json` 缺截断字段 | 充分（字段口径对齐 P-398/OTel；日志不落 content） |

**补强调研结论**：U-1..U-4 均已有充分锚点，无证据缺口；外部锚点与仓内实测共同支持：**显式预算（含 thinking）→ 截断分类优先 → 有界更高预算重试 → 显式失败/PAUSED 与诊断落盘**，不得让部分 YAML 进入可识别性门禁造成误归因。

## 4. 问题链总结

```text
Stage 09 三域 prompt 未声明 max_tokens
  → PromptManager 返回 max_tokens=None
  → _chat_with_prompt 未传 max_tokens，落 LLM 默认 8192
  → thinking 模型输出预算耗尽（completion=8192, finish_reason=length, truncated=true）
  → Stage 09 未检查 truncated/finish_reason，直接 yaml.safe_load 半截内容
  → 半截 YAML 仍解析为 dict（仅 8 个前置键；缺 controls/ground_truth/ablations/metric_definition/power）
  → 因 parsed 是 dict，BUG-12 strict YAML retry 不可达；ensure_methods 只修 proposed_methods（第二次 402 tokens）
  → P-400 metric_definition 缺失被视为 legacy 兼容，不触发 E_METRIC_CONTRACT_INVALID
  → identifiability_gaps 发现缺 controls/ground_truth → PAUSED / unidentifiable_design
  → 现场看到的是「设计不可识别」，真正根因「输出截断」被掩盖；plan_meta 无 finish_reason/truncated 诊断
```

**主因**：Stage 09 主调用缺少显式输出预算与截断检测/恢复。

**次因/放大器**：部分 YAML 可解析使 strict retry 不可达；`ensure_methods` 修复范围不足以补齐必需键；可识别性门禁先于截断分类导致错误归因；缺少 `plan_meta` 截断元数据。

**非主因**：P-400 prompt 增量（约 126 prompt tokens）；pre-P-400 对照 run 同样截断并 PAUSED，证明不是 P-400 引入。

## 5. 候选修复方向（供 design 阶段比选，不在本阶段实施）

| 方向 | 做法 | 优点 | 风险/待定 |
|---|---|---|---|
| **A（主推，对齐 P-398）** | 三域 `experiment_design` 显式预算（如 `max_tokens: 16384`）；主调用检测 `truncated`/`finish_reason=="length"`；不可解析或截断时先分类为 `truncated`，允许一次升档 16384/32768 重试；`plan_meta` 记录 attempts/max_tokens/finish_reason/truncated/completion_tokens | 复用 P-398 已验证模式；直接消除截断误解析；诊断清晰 | 预算值时序、32768 是否超 provider cap、是否与 P-388 role ladder 统一 |
| **B（辅助）** | 调整提示词输出顺序/精简模板/要求先输出控制与真值字段 | 可能降低截断概率 | 依赖模型遵从；不能替代截断检测；与 U-3 预算批耦合 |
| **C（候选）** | 截断后 continuation 拼接（复用 `_chat_continuation`） | 减少重复生成 | YAML 跨响应拼接易破坏结构；P-399 对同类问题主张「partial JSON 非空截断才论 continuation」；本阶段不默认采用 |
| **D（不推荐单独使用）** | 仅提高全局 `LLMConfig.max_tokens` 或仅扩 strict retry | 影响所有阶段/可能无效；无法区分截断与主动缺键 | 全局默认变更风险大；strict retry 在 parsed dict 时仍不可达 |

## 6. 未决项（待 design 阶段裁决）

| ID | 问题 | 可选方案 |
|---|---|---|
| U-1 | Stage 09 初始预算与升档档位 | (a) 直接 16384 起； (b) 8192 起+截断升 16384； (c) 与 P-388 role ladder 统一并记录 |
| U-2 | 重试策略 | (a) 仅升档重发原 prompt 一次； (b) 升档+严格精简 YAML prompt； (c) 允许 continuation；需明确 attempts 上限与是否复用 P-398 结构 |
| U-3 | 截断耗尽后的失败语义 | PAUSED（显式 `E_PLAN_TRUNCATED`，不误导为 `E_IDENTIFIABILITY_GAPS`）vs FAILED；是否保留 BUG-12 兜底，以及何时允许缺失 `metric_definition` legacy 兼容 |
| U-4 | 诊断与元数据 | `plan_meta`/`meta` 记录字段；是否在 `ensure_methods` 前先做「必需键完整性/截断分类」；是否把 `metric_definition` 缺失记为 warning 或仅在截断场景拒绝 |

## 7. 结论与下一步

- P-401 根因链已闭合：**Stage 09 输出预算默认 8192 + thinking 消耗 + 无截断检测 + 部分 YAML 可解析导致误归因**；既有 P-374 修复未覆盖主调用，P-400 不是原因。
- 建议 design 阶段采用 **方向 A（对齐 P-398 截断恢复模式）**，并明确 U-1..U-4；设计完成后 C 站重跑 `Stage 09 → 11 → 12`，验证 P-400 的 `primary_metric/direction` 现场传播（补齐 P-400 遗留验证）。
- 本阶段仅调研分析，未改生产代码；P-401 P 行先登记，待 DESIGN/IMPLEMENTATION/CHECKLIST 四文档齐全后再提交。

## 8. 来源与证据锚点

- **E1**：C 站 run `p400-onsite-stage09` / `p398-control-stage09` 的 `llm_calls.jsonl`、`stage-verdict.json`、`plan_meta.json`（读取日期 2026-12-21）；不不变更旧 run。
- **E1**：`researchclaw/pipeline/stage_impls/_experiment_design.py` L247-L275、L409-L441、L467-L509、L630-L710；`_execution.py` L70-L290；`_helpers.py` L875-L933；`_code_generation.py` L595-L621/L2062-L2085；`researchclaw/llm/limits.py` L180-L215；`researchclaw/prompts/manager.py` L256-L262。
- **E1**：P-398 RESEARCH §6.3.1/§6.3.4、P-400 DESIGN §11 / CHECKLIST §8；P-374 注释与测试 `tests/test_p374_stage09_plan_recovery.py`。
- **S-31 / S-32**（P-399 RESEARCH §6.3.2，T1）：Microsoft Foundry reasoning / chat completion 文档（reasoning 计入输出上限；`finish_reason=length`=不完整）。
- **S-33**（T1）：[Handling stop reasons — Claude API Docs](https://docs.anthropic.com/en/api/handling-stop-reasons)（`stop_reason=max_tokens` 截断检测与更高预算重试）。
- **S-34**（T1）：[YAML Ain't Markup Language 1.2.2](https://yaml.org/spec/1.2.2/)（加载失败点与不完整加载）。
- **S-35**（T2）：[yaml-validator 0.1.0](https://pypi.org/project/yaml-validator/0.1.0/)（必需键存在性校验）。
- **S-36**（T1）：[OpenTelemetry GenAI Semantic Conventions — registry](https://raw.githubusercontent.com/open-telemetry/semantic-conventions-genai/2e994c6d59a93bb4fc1752c5378eedb9b8e14d6b/model/gen-ai/registry.yaml) 与 [GenAI Observability 博客](https://opentelemetry.io/blog/2026/genai-observability/)（`gen_ai.response.finish_reasons`、`gen_ai.usage.input_tokens`/`output_tokens` 等观测属性）。
- **S-37**（T1）：[Troubleshooting structured outputs — Claude Platform Docs](https://platform.claude.com/docs/en/build-with-claude/structured-outputs/troubleshooting)（JSON 截断应提高 `max_tokens` 重试；thinking 与输出共享预算；`stop_reason=max_tokens`）。
- **S-38**（T2）：[Consistent LLM Call Handling Across Java Frameworks: A Reference Implementation and Benchmark (arXiv 2610.25480)](https://arxiv.org/pdf/2610.25480)（C1 只对可重试失败重试且有 attempts/总预算上限；C3 不完整回答不得当完整交付）。
- **S-39**（T1）：[Manage Azure OpenAI in Microsoft Foundry Models quota — Microsoft Learn](https://learn.microsoft.com/en-gb/Azure/foundry/openai/how-to/quota)（SDK 内置 transient 429/暂时错误指数退避、默认 2 次重试；与截断重试区分）。

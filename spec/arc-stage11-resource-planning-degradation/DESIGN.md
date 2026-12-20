---
id: arc-stage11-resource-planning-degradation-DESIGN
type: design
version: 1.4
status: draft
date: 2026-12-20
depends: [arc-stage11-resource-planning-degradation-RESEARCH, arc-stage10-identifiability-condition-keys-CHECKLIST, arc-metric-contract-resolution-RESEARCH]
upstream: arc-stage11-resource-planning-degradation-RESEARCH
---

# 机制设计草案：Stage 11 输出预算/截断可见化与指标期望当前 schema 适配

> **Feature**: arc-stage11-resource-planning-degradation（P-398 根因立项调研 + 机制设计 + 同批 T1 小范围实施；T1/T3 / Layer-0；S2 机制型；零门禁 / 零新依赖）
> **创建日期**: 2026-12-20
> **状态**: draft（Step 2 方案设计完成；同批 T1 实施见 [IMPLEMENTATION.md](./IMPLEMENTATION.md) / [CHECKLIST.md](./CHECKLIST.md)；P-399 补充 U-1..U-4 外部/社区决策锚点与建议、完成证据充分性复核（RESEARCH §6.3.4，S-13..S-32）及异构独立审查/复核（§10.5/§10.6，A1–A6 裁决前修订已落档）；P-400 已完成 owner 裁决签核（§10.7）与 U-2 实施（§11））
> **上游**: [RESEARCH.md](./RESEARCH.md)（根因现场 E1、代码缺口 G-1..G-8、外部锚点 S-1..S-12；P-399 新增 S-13..S-32 见 RESEARCH §6.3）
> **下游**: [IMPLEMENTATION.md](./IMPLEMENTATION.md)、[CHECKLIST.md](./CHECKLIST.md)（S-1..S-4 已落地；C 站 Stage 11/12 复验见 CHECKLIST §7；U-1..U-4 决策锚点与证据复核见 §10，异构审查与复核见 §10.5/§10.6）

---

## 1. 设计目标与范围边界

### 1.1 问题陈述

现场 `p397-onsite-stage11`（见 [RESEARCH §3.1](./RESEARCH.md#31-现场-e1-证据)）的 Stage 11 在同一产物目录里暴露两处独立退化：

1. **退化 A（资源规划截断静默降级）**：`resource_planning` 两套提示词未声明 `max_tokens` → `PromptManager.for_stage` 返回 `None` → `LLMClient.chat` 落入全局默认 `4096`（[client.py L86](../../researchclaw/llm/client.py#L86)、[L413](../../researchclaw/llm/client.py#L413)）。现场思考模型 `halogen-qwen3.8-flash-next` 在该预算内输出 `completion_tokens=4096, finish_reason="length", truncated=true`（59.696 s），`strip_thinking_tags` 后内容为空/不可解析；`_execute_resource_planning` 用 `_safe_json_loads(resp.content, {})` 吞掉解析失败，未检查 `resp.truncated`/`finish_reason`，只打 WARNING 并把 `schedule.json` 写成 2 任务模板（`_meta.source="template"`），仍返回 `StageStatus.DONE`；Stage 11 无门禁（[contracts.py L110-L116](../../researchclaw/pipeline/contracts.py#L110-L116)），verdict 仍 `pass`。
2. **退化 B（指标期望解析全空）**：`write_metric_expectation` → `parse_metric_expectation`（[metric_contract.py L264-L337](../../researchclaw/pipeline/metric_contract.py#L264-L337)）只认旧单数/嵌套键，不匹配现场 Stage 09 当前 schema（`metric_definition/metrics/controls/baselines/proposed_methods/ablations`），导致 `metric_expectation.json` 五键全 `null`。P-348 已记录 R-3/E-8，但只在 Stage 12 补了四档解析链，未修 Stage 11 的写入侧解析器。`metric` 本轮被 `metric_source.json`/`plan_metric()`（`precision`）遮蔽，但 `expected_conditions`（本应 8，与现场 `results.json` 8 条件一致）和兜底价值丢失；方向兜底 `minimize` 另涉及 Stage 09 无方向声明的契约缺口（U-2）。

### 1.2 单元清单（S-1..S-4）

| 编号 | 名称 | 责任层 | 独立回退开关 / 回退方式 | 目标 |
|---|---|---|---|---|
| **S-1** | `resource_planning` 提示词显式输出预算 | [ml.py](../../researchclaw/prompts/ml.py) / [hep.py](../../researchclaw/prompts/hep.py) 提示词表 | 直接还原两处 dict 条目（不引入运行期开关；只影响 resource_planning） | 两套提示词 `resource_planning` 增加 `"max_tokens": 8192`（与相邻阶段一致），避免走客户端默认 4096；补提示词契约测试 |
| **S-2** | 截断/空响应检测与有界恢复 | [_execution.py](../../researchclaw/pipeline/stage_impls/_execution.py) `_execute_resource_planning` | `RESOURCE_PLANNING_TRUNCATION_RECOVERY_ENABLED = True` | 调用层最低预算保护（当 `sp.max_tokens is None` 时不低于 8192）；读取 `resp.truncated`/`resp.finish_reason` 与解析结果；失败后最多 1 次预算升级重试（16384）；不全局改 `_chat_with_prompt` |
| **S-3** | 降级语义可见化 | [_execution.py](../../researchclaw/pipeline/stage_impls/_execution.py) `_execute_resource_planning` | `RESOURCE_PLANNING_DEGRADED_MARKER_ENABLED = True` | 模板回退时在 `schedule.json._meta` 记录 `degraded`、`fallback_reason`、`attempts`、`max_tokens_tried`、`finish_reason`、`truncated`、`completion_tokens`，并打 ERROR 日志；区分 `llm=None` 的模板模式与模型失败降级；不改 Stage 11 DONE 默认行为（是否 fail-closed 留 U-1） |
| **S-4** | `parse_metric_expectation` 当前 Stage 09 schema 适配 | [metric_contract.py](../../researchclaw/pipeline/metric_contract.py) | `METRIC_EXPECTATION_CURRENT_SCHEMA_ENABLED = True` | 保留旧键优先与 5 键输出结构；补 `metric`（复用 `plan_metric()` 口径，`metrics` 缺失时回退 `metric_definition.name`）、`expected_conditions`（`baselines ∪ proposed_methods ∪ ablations` 去重计数，兼容 dict `name/condition_ref`）、`direction`（仅读新 schema 显式声明，不猜测）；非空 plan 解析全 null 时告警 |

### 1.3 明确排除（非目标）

- **不改 `Stage 11` 之外的阶段**：不批量给其他缺 `max_tokens` 的提示词补预算；不改全局 `LLMConfig.max_tokens` 默认值或 provider 模型名单；不改 Stage 09/Stage 10 提示词/蓝图 schema（包括方向声明，见 U-2）。
- **不改 `_chat_with_prompt` 全局重试语义**：现有 `retries` 捕获异常（[_helpers.py L897-L910](../../researchclaw/pipeline/_helpers.py#L897-L910)）保持不变；截断检测/升级恢复仅在 Stage 11 局部实现，避免影响其他阶段。
- **不引入第三方依赖**：不引入 `json_repair`、Instructor/PydanticAI/LangChain、模糊匹配或启发式指标方向推断；S-4 仅用 stdlib/PyYAML/既有函数。
- **不改既有错误码/退出码/门禁注册**：不修改 `exit_codes.py`、`RETRYABLE_EXIT_CLASSES`、`gate_registry`、CI 配置；不新增 gate（U-1 讨论是否另立）。
- **不改变 `schedule.json` 既有契约字段语义**：仍保留 `tasks`、`total_gpu_budget`、`_meta.source`（`model`/`template`）；S-3 只新增 `_meta` 诊断字段，开关关闭恢复原 `_meta` 形状。
- **不改变 `metric_expectation.json` 的 5 键结构**：`metric/direction/baseline/canary/expected_conditions` 字段名与类型不变；不新增字段，不改 P-256/P-348 既有断言；不臆造 baseline/canary/direction。
- **不修改 C 站 run 目录/部署树**；文档不落私网 IP/凭证（C 站写 `<C-STATION-HOST>`）。
- **不把“仅增加提示词预算”当作唯一修复**：必须同时处理截断检测/有界恢复与可见降级（S-2/S-3）；也不以“删除模板回退/放宽 Stage 11”作为修复。

---

## 2. 设计依据

### 2.1 调研发现 → 设计决策

| 调研发现（RESEARCH §3.1–§3.2） | 设计决策 | 对应单元 |
|---|---|---|
| G-1 `resource_planning` 在 ML/HEP 提示词均无 `max_tokens`，默认回落 4096 | ML/HEP 两套 `resource_planning` 增加 `max_tokens=8192`；提示词契约测试锁定 | S-1 |
| G-2 `_execute_resource_planning` 不读 `truncated/finish_reason`，解析失败默认 `{}` | 增加截断/空响应/解析有效性判定；失败时升级预算重试（最多 1 次，16384）；调用层保底 8192 | S-2 |
| G-3 模板回退仅 WARNING + `_meta.source=template`，仍 DONE 且无门禁 | `_meta` 增加降级诊断字段 + ERROR 日志；区分 `llm=None` 模板模式；fail-closed/严格模式留 U-1 | S-3 |
| G-4 `parse_metric_expectation` 仅识别旧键，当前 plan 五键全 null | 保留旧键优先，追加当前 schema 确定性适配（`metric`/`expected_conditions`/`direction`）；开关关闭恢复旧行为；全 null 告警 | S-4 |
| G-5 `metric_definition.name`（"hierarchical drift detection F1"）与 `metrics[0]`/`plan_metric()`（"precision"）冲突 | S-4 的 `metric` 优先复用 `plan_metric()` 口径以与 Stage 10/12 一致；冲突登记为 U-2 待契约 owner 裁决 | S-4 / U-2 |
| G-6 当前 Stage 09 schema 无方向/数值 baseline/canary 声明 | S-4 不猜测方向：仅解析明确键（`metric_definition.direction/higher_is_better` 等）；方向缺口单列 U-2，不在本批改 Stage 09/10 prompt | S-4 / U-2 |
| G-7 既有测试固化静默回退 / 只测旧 schema | T1 新增红→绿测试覆盖截断/空响应/预算升级/降级标记/开关关闭/旧 schema 零回归/当前 schema 8 条件适配/全 null 告警；保留并扩展既有测试 | 验收矩阵 §6 |
| G-8 现场 sandbox 模式下 `schedule` 不被 Stage 12 使用 | 修复优先级仍 P0，但默认保留模板回退 + 显式降级；是否 fail-closed/simulated 模式严格化由 U-1 裁决 | S-3 / U-1 |
| 外部锚点 S-1/S-2/S-5：思考模型耗尽预算导致空 `content`/`finish_reason=length`，必须解析前检查 | S-2 检测顺序：先判 `truncated/finish_reason`，再判解析/`tasks`；不把 `finish_reason=length` 当正常响应 | S-2 |
| 外部锚点 S-7/S-8/S-9/S-10/S-12：验证失败应有界重试/显式处理，不靠口头 prompt 或静默默认 | 采用有界升级重试与显式降级标记；S-4 将 schema 适配落到代码并在非空 plan 全 null 时告警，而非只改 prompt | S-2 / S-3 / S-4 |
| 外部锚点 S-11：partial JSON 修复需新依赖且不能救空 content | 不引入 `json_repair`；不将 partial repair 作为主方案（U-4 留待新证据） | 非目标 / U-4 |

### 2.2 相关 ADR 与既有约束

- **ADR-0010 三问**：
  1. **Layer**：S-1 在提示词配置层（`researchclaw/prompts/ml.py`、`hep.py`）；S-2/S-3 在 Stage 11 Stage 实现层（`_execution.py` 内部，复用既有 `LLMResponse`/`_safe_json_loads`）；S-4 在指标契约纯解析层（`metric_contract.py`）；不新增 Layer，不新增对外 API/依赖。
  2. **激活模式**：S-1 在 Stage 11 读取 `resource_planning` 提示词时激活；S-2 在 `_execute_resource_planning` 发起 LLM 调用/解析响应时激活；S-3 在模板回退路径上激活；S-4 在 `parse_metric_expectation(exp_plan)` 被 `write_metric_expectation`/Stage 11 调用时激活；默认开启（S-1 无开关）。
  3. **关掉后副作用**：
     - `RESOURCE_PLANNING_TRUNCATION_RECOVERY_ENABLED=False`：恢复单次调用、不升级重试；不改变解析/回退/返回 DONE 语义（仍不检查截断，除 S-3 开关独立控制标记）；与当前基线一致。
     - `RESOURCE_PLANNING_DEGRADED_MARKER_ENABLED=False`：模板路径的 `_meta` 精确恢复为 `{"source": ...}`，不新增诊断字段、不升 ERROR 日志（WARNING 文案保持或恢复原状）；可与 S-2 独立开关。
     - `METRIC_EXPECTATION_CURRENT_SCHEMA_ENABLED=False`：S-4 适配与全 null 告警均不执行，`parse_metric_expectation` 对新 schema 返回五键全 null（精确恢复现场行为），旧 schema 行为仍由既有旧键路径保持不变。
     - S-1 无运行期开关，回退方式为还原两处提示词 dict 条目（不触碰其他阶段）。
- **既有约束**：
  - 零新增第三方依赖；纯函数优先；S-4 必须离线可测（纯 `parse_metric_expectation(yaml_text)`），不新增 I/O。
  - 不改变 `_safe_json_loads` 的默认返回语义供其他调用方使用（P-317 依赖），只在 Stage 11 调用侧先判定 `truncated`/空内容再解析；parse 后仍用 `{}` 作为无值占位以兼容既有模板回退逻辑。
  - 不修改 P-256/P-348/P-317 既有函数签名；S-4 仍返回同样的 5 键字典。
  - 不改 `stage-12` 既有指标校验阈值/方向解析；不在本批改 Stage 09/10 schema。
  - 不触碰 3 个既有脏文件与未跟踪产物；不修改 P-397 现有文档结论（仅作为上游链接）。

---

## 3. 机制设计

### 3.1 S-1 `resource_planning` 提示词显式输出预算

**文件**：[ml.py](../../researchclaw/prompts/ml.py)、[hep.py](../../researchclaw/prompts/hep.py)

**改动**：

```python
"resource_planning": {
    "system": "You are an expert research operations planner. ...",
    "user": "...",
    "json_mode": True,
    "max_tokens": 8192,
},
```

- ML 与 HEP 两套提示词表同时加上 `"max_tokens": 8192`（与相邻阶段 8192 档一致；不改变 system/user 文案、不改变 json_mode）。
- 为什么 8192 而不是 4096/16384：现场 prompt 仅 839 tokens，任务 JSON 体量小，但要给思考模型的 reasoning 留空间；8192 是既有阶段常用最小充分档，同时避免一步到 16384 抬高所有 Stage 11 基准成本；若复验仍截断，S-2 已有 16384 升级重试（U-4 再评估更高档）。
- **测试**：`test_rc_prompts.py` 新增/扩展断言：ML 与 HEP 的 `resource_planning` 条目均存在且 `max_tokens` 为 8192（≥8192）；并保留既有 `test_max_tokens` 三阶段断言。是否新增“所有 `json_mode` 阶段必须有 `max_tokens`”作为全表守卫留给 U-3（避免本批连带修其他阶段）。
- **回退**：还原两处 dict 条目；无运行期开关。

**S-1 的边界**：只保证 Stage 11 有显式预算，不保证模型一定在 8192 内输出完整 JSON（需要 S-2 截断恢复兜底）；不改变 provider 是否把 `max_tokens` 解释为“含思维链”的语义（S-2 按 `finish_reason/truncated` 检测，不依赖具体模型语义）。

### 3.2 S-2 截断/空响应检测与有界恢复

**文件**：[_execution.py](../../researchclaw/pipeline/stage_impls/_execution.py)（`_execute_resource_planning` 与同文件常量区）

**常量**（Stage 11 专用）：

```python
RESOURCE_PLANNING_TRUNCATION_RECOVERY_ENABLED = True
RESOURCE_PLANNING_DEFAULT_MAX_TOKENS = 8192
RESOURCE_PLANNING_RECOVERY_MAX_TOKENS = 16384
RESOURCE_PLANNING_MAX_CALL_ATTEMPTS = 2
```

**调用层最低预算保护**：

- 每次调用计算 `effective_max_tokens = max(int(sp.max_tokens or 0), RESOURCE_PLANNING_DEFAULT_MAX_TOKENS)`（当 `sp.max_tokens` 有更高显式值时沿用之；`None`/0 时不低于 8192），再在重试时升级为 `RESOURCE_PLANNING_RECOVERY_MAX_TOKENS`。
- 不修改 `_chat_with_prompt` 或 `LLMClient` 默认值；保护只发生在 Stage 11 调用点。

**检测与恢复算法（默认开关开启）**：

```
attempts = []
for attempt_index in range(RESOURCE_PLANNING_MAX_CALL_ATTEMPTS):
    max_tokens_try = (
        RESOURCE_PLANNING_RECOVERY_MAX_TOKENS
        if attempt_index > 0
        else max(int(sp.max_tokens or 0), RESOURCE_PLANNING_DEFAULT_MAX_TOKENS)
    )
    resp = _chat_with_prompt(
        llm, sp, prompt_vars, stage=Stage.RESOURCE_PLANNING,
        max_tokens=max_tokens_try, ...
    )
    parsed = _safe_json_loads(resp.content, {})
    tasks = parsed.get("tasks") if isinstance(parsed, dict) else None
    ok = isinstance(tasks, list) and len(tasks) > 0
    record = {
        "max_tokens": max_tokens_try,
        "finish_reason": resp.finish_reason,
        "truncated": bool(resp.truncated),
        "completion_tokens": resp.completion_tokens,
        "service_tier": ... (仅当既有响应字段可读；不落 content),
        "parsed_ok": ok,
    }
    attempts.append(record)
    if ok and not resp.truncated:
        break
    # 失败分类（仅用于日志/S-3 诊断，不改既有回退）
    #   resp.truncated or resp.finish_reason == "length" -> "truncated"
    #   not isinstance(parsed, dict) or not parsed -> "invalid_json"
    #   isinstance(parsed, dict) and not ok -> "missing_tasks"
```

- **成功判定**：`ok = isinstance(parsed, dict) and isinstance(parsed.get("tasks"), list) and len(tasks) > 0`；且当 `resp.truncated` 为 True 或 `finish_reason == "length"` 时视为失败，即使部分字段偶然可解析也不接受。
- **重试策略**：仅在有恢复开关时执行；重试不修改 prompt 文案（只改 `max_tokens`），避免引入新的 prompt/测试面；最多 2 次调用（1 次初始 + 1 次升级到 16384）。若第一次的 `max_tokens` 已是 16384（例如未来提示词上调），第二次不重复同预算（`if attempt_index > 0 and previous_max >= RECOVERY_MAX: break`）。
- **异常处理**：`_chat_with_prompt` 既有 `retries` 行为保持不变；若其抛出异常，按现状向上传播（不在本批新增异常吞噬）；S-2 只处理“HTTP 成功但截断/解析失败”的新增路径。
- **重试日志**：每次失败尝试记录 WARNING（含 `attempt`、`max_tokens`、`finish_reason`、`truncated`、`completion_tokens`、`parsed_keys`），不记录原始 content；第二次仍失败则进入 S-3 的最终告警/ERROR 路径。
- **最终回退**：仍沿用当前模板任务结构与 `_meta.source="template"`（保持 Stage 11 DONE 默认，兼容既有 `TestResourcePlanningFallback` 与下游对 `schedule.json` 的读取）；S-3 负责补充降级语义（U-1 再决定是否 fail-closed）。
- **关闭开关**：`RESOURCE_PLANNING_TRUNCATION_RECOVERY_ENABLED=False` 时，调用路径与当前基线一致：直接用 `sp.max_tokens`（不做最低预算保护）、只调用一次、无截断检测/升级重试；S-3 标记可独立关闭。

**接口影响**：不改 `_chat_with_prompt`/`LLMClient` 签名；不改 `schedule.json` 的 `tasks/total_gpu_budget` 结构；仅 Stage 11 调用点行为变化。对既有测试的影响：`TestResourcePlanningFallback` 使用错误 schema 的 FakeLLM，S-2 会多调用一次后仍回退模板并返回 DONE + `_meta.source=template`（保持 PASS；必要时在测试注释说明调用次数，但不改变断言）。

### 3.3 S-3 降级语义可见化

**文件**：[_execution.py](../../researchclaw/pipeline/stage_impls/_execution.py)（`_execute_resource_planning` 的 `_meta` 构造与日志）

**常量**：

```python
RESOURCE_PLANNING_DEGRADED_MARKER_ENABLED = True
```

**`schedule.json._meta` 契约（向后兼容扩展）**：

- 模型成功路径（`source="model"`）：
  ```json
  "_meta": {
    "source": "model",
    "degraded": false,
    "fallback_reason": "",
    "attempts": 1,
    "max_tokens_tried": [8192],
    "finish_reason": "stop",
    "truncated": false,
    "completion_tokens": 123
  }
  ```
- `llm is None` 的确定性模板路径（既有 offline/测试路径）：`source="template"`、`degraded=false`、`fallback_reason="llm_unavailable"`（模板是预期模式，不当作模型失败降级）；尽量保持既有行为可辨。
- LLM 被调用但最终回退（**退化 A 路径**）：`source="template"`、`degraded=true`、`fallback_reason` ∈ {`"truncated"`, `"invalid_json"`, `"missing_tasks"`}（按最后一次失败分类，优先 `truncated` 若 `resp.truncated`/`finish_reason=="length"`；否则有解析对象但缺 tasks=`missing_tasks`，否则 `invalid_json`）、`attempts`=2（或实际）、`max_tokens_tried`=[8192, 16384]、`finish_reason`（最后一次，如 `length`）、`truncated`（最后一次布尔）、`completion_tokens`（最后一次）。
- 字段均为 JSON 基础类型；**不得写入原始 `resp.content`/prompt/密钥**；`_meta.source` 取值集合保持 `{"model", "template"}`，不新增 `"degraded"` source 值（避免下游按 source 枚举判断的契约变化，现有读取方只需忽略未知 meta 键）。
- 开关关闭时，`_meta` 精确恢复现有 `{"source": source}`（仅保留 source 键），且不新增 ERROR 日志。

**日志与状态语义**：

- 每次重试失败：WARNING（S-2）；最终回退且 `degraded=true`：`logger.error("Stage 11: resource planning fell back to template (%s); attempts=%d, max_tokens=%s, finish_reason=%s, truncated=%s, completion_tokens=%s", ...)`（不包含 content/敏感信息）。
- 仍返回 `StageStatus.DONE`（默认不改变 Stage 11 verdict/decision；现场 sandbox 下 schedule 不被 Stage 12 使用，G-8）；是否增加严格模式/fail-closed 由 U-1 裁决，不在本批替用户单边更改。
- 不新增 gate 注册项、不修改 `stage_verdict` 生成逻辑；`schedule.json._meta.degraded` 作为机器可读事实由后续审计/复验读取（若 U-1 决定增加门禁，再按门禁流程立项）。

**S-3 的可验证性**：

- `TestResourcePlanningFallback` 现有断言（`_meta.source=="template"`、tasks 为模板、status DONE）保持通过；
- 新增测试断言 `_meta.degraded==True` 与 `fallback_reason=="missing_tasks"`（错误 schema 场景）；
- 新增测试断言 `llm is None` 时 `_meta.source=="template"` 且 `degraded is False`、`fallback_reason=="llm_unavailable"`（或按既有构造不要求诊断字段，但需一致可测——以 IMPLEMENTATION 测试固定）。

### 3.4 S-4 `parse_metric_expectation` 当前 Stage 09 schema 适配

**文件**：[metric_contract.py](../../researchclaw/pipeline/metric_contract.py)

**常量**：

```python
METRIC_EXPECTATION_CURRENT_SCHEMA_ENABLED = True
```

**接口与输出**：函数签名、返回类型、5 键名与类型保持不变：

```python
{
  "metric": str | None,
  "direction": "higher" | "lower" | None,
  "baseline": float | None,
  "canary": float | None,
  "expected_conditions": int | None,
}
```

**解析顺序（确定性，无模糊启发式）**：

1. **旧键优先（现有逻辑原样保留）**：先按现有递归 walk 取旧单数/嵌套键（`primary_metric|metric_key|metric`、`metric_direction|direction|higher_is_better`、`baseline_metric|baseline`、`canary_metric|canary|canary_score`、`conditions|treatments`）；这些字段若已得到非 None 值则不再被新 schema 覆盖（保护旧 plan/既有 `TestMetricExpectation`）。
2. **当前 schema 适配（仅填仍为 None 的字段，且开关开启时）**：
   - **`metric`**：若仍为 None，先调用 `plan_metric(exp_plan)`（复用 [metric_contract.py L69-L105](../../researchclaw/pipeline/metric_contract.py#L69-L105)，支持 `metrics` 列表里的字符串或 dict `name/metric_key`，自动过滤占位符并按既有 P-348 规则）；若仍为空且顶层 `metric_definition` 是 mapping、`metric_definition.name` 是非空非占位字符串，则取该 `name`（回退，不覆盖 `plan_metric()` 结果）。现场结果应为 `precision`（与 `stage-10/metric_source.json` 一致）；`metric_definition.name` 的 `"hierarchical drift detection F1"` 冲突记录在 U-2，不静默二选一。
   - **`expected_conditions`**：若仍为 None，统计顶层 `baselines`、`proposed_methods`、`ablations` 三个列表中条件名的**去重并集**：
     - 字符串条目：`strip()` 后非空即计；
     - mapping 条目：依次取 `condition_ref`/`name`/`id` 中首个非空字符串 `strip()`；
     - 其余类型忽略；空集合不填（保持 None）；
     - 若三列表均缺失或为空，可选回退读取 `controls.positive/negative.condition_ref` 去重数（仅当有非空 ref；使只输出 controls 的 plan 也有兜底，且现场并集已含这两个 ref 不改变结果 8）；
     - 现场结果应为 `8`（与本地重放条件并集 8、`results.json.conditions` 8 一致）。
   - **`direction`**：若仍为 None，仅读取当前 schema 的显式声明：顶层或 `metric_definition` mapping 中的 `higher_is_better`（bool → `"higher"`/`"lower"`）或 `direction`/`metric_direction`（`"higher"`/`"lower"`/`"maximize"`/`"minimize"` 归一化，沿用既有方向归一规则）；现场 plan 未声明 → 保持 None。**禁止**按指标名（如 `precision`/`F1`）推断方向。
   - **`baseline` / `canary`**：仅接受当前 schema 中明确的数值键（如 `metric_definition.baseline`/`canary` 或已存在的顶层数值 `baseline_metric`/`canary_metric`），不做推断；现场无声明 → 保持 None；不为填满字段而造假。
3. **非空 plan 全 null 告警（仅 S-4 开关开启）**：若 `exp_plan` 解析为非空 mapping（至少含一个非空键）且适配后五字段仍全为 None，记录 `logger.warning("Stage 11: metric_expectation is entirely null for non-empty exp_plan; parser may be out of date with Stage 09 schema")`（不改变返回值，不新增字段；避免像现场那样完全没有可观测信号）。
4. **旧/新组合边界**：
   - 若旧键与当前 schema 同时存在，旧键优先（兼容 P-256 旧 plan）；
   - `plan_metric()` 抛异常/返回空时按上述回退，不抛出新异常；
   - YAML 非 mapping（空列表/标量/None）→ 既有返回全 null，无告警（空 plan 不触发“非空”告警）。
5. **开关关闭**：跳过步骤 2 的当前 schema 适配与步骤 3 告警；仅走旧键路径 + 现有返回全 null 行为（对现场 plan 精确恢复 `metric_expectation.json` 五键全 null）。

**对现有测试的影响**：`tests/test_metric_contract.py::TestMetricExpectation`（旧 `experiment.metrics.primary_metric` 等）路径不变，全部保持通过；P-348 四档解析测试不变。

**S-4 的边界与未决**：

- 不解决方向缺失的根因（Stage 09 plan 无声明时 direction 必然 None；Stage 12 fallback minimize 仍会留 `metric_declaration.json` 告警）——U-2 单独决定是否给 `metric_definition` 增加 `higher_is_better`/`direction` 并同步 Stage 09/10 prompt/schema。
- 不解决 `metric_definition.name` vs `metrics[0]` 语义冲突（U-2），但保证 `expectation.metric` 与 `plan_metric()`/Stage 10 `metric_source` 同口径，避免引入新的不一致。
- 不修改 Stage 12 的 `resolve_contract_metric`/`resolve_contract_direction` 解析链与优先级；`expected_conditions` 适配后 Stage 12 的条件数检查会自动恢复，但需在后续 T1 回归中验证不会误伤现有 run（现场 8 vs 8 一致）。
- 不改变 `write_metric_expectation` 的调用时机/文件位置/JSON 键集合。

### 3.5 组合兼容矩阵

| S-1 | S-2 | S-3 | S-4 | 预期 |
|---|---|---|---|---|
| 默认(8192) | 开 | 开 | 开 | 现场复验：预算提高+截断检测+至多 1 次 16384 重试；若恢复，`schedule._meta.source=model/degraded=false`；若仍失败，`degraded=true/fallback_reason` 明确；expectation `metric=precision`、`expected_conditions=8`、direction=None |
| 8192 | 关 | 开 | 开 | 单次调用；模板回退时 `_meta` 带降级标记；旧行为仅由标记/S-4 改变（开关矩阵测试） |
| 8192 | 关 | 关 | 关 | 等价当前基线（除 S-1 预算值提升外）；模板 `_meta={"source":"template"}`；expectation 全 null（精确恢复现场 B） |
| 任意 | 开 | 关 | 任意 | 重试逻辑生效但模板 `_meta` 仅 source（验证两开关独立） |

---

## 4. 失败模式与边界

| 失败/边界场景 | 行为（设计） |
|---|---|
| 模型返回 `finish_reason=length/truncated=true` 但 `content` 偶然是完整 JSON | 仍视为失败（不接受截断响应），按 S-2 重试；避免“截断但恰好可解析的残缺计划”被采用 |
| 重试后仍截断（16384 也不够） | 回退模板，`_meta.degraded=true/fallback_reason=truncated`、readings 完整；若 U-1 未来开启严格模式则 FAILED；当前默认 DONE（可见降级） |
| 模型返回可解析 JSON 但没有 `tasks`/`tasks=[]` | 第一次升级重试；仍失败则模板 + `fallback_reason=missing_tasks`（兼容既有 `TestResourcePlanningFallback`） |
| 模型返回非法 JSON（非截断） | 重试一次；仍失败 `fallback_reason=invalid_json`，不引入 json_repair |
| `_chat_with_prompt` 抛异常 | 维持既有异常传播，不在本批改为模板回退（避免扩大行为变化；可后续 U-1/U-4 评估） |
| `llm is None`（测试/离线） | 模板直接生成，`_meta.source=template`、`degraded=false`、`fallback_reason=llm_unavailable`；不发起恢复重试 |
| S-4 plan 同时含旧键与新 schema | 旧键优先；新 schema 只填 None 字段；旧测试零回归 |
| S-4 plan 只有 `metrics` 列表无 `metric_definition` | `metric=plan_metric()` 首个非占位符；`expected_conditions` 由三列表并集；无方向则 null |
| S-4 plan 只有 `controls` 没有三列表 | `expected_conditions` 回退 controls refs 去重数（若启用；否则 None，测试明确固定） |
| S-4 plan 为非空 mapping 但完全无指标/条件信息 | 返回全 null + WARNING；不抛异常（保持纯解析器行为） |
| 开关关闭时现场输入 | 精确复现当前基线：单次 LLM 调用/模板无条件 DONE/旧 `_meta`/expectation 全 null（矩阵测试断言） |

---

## 5. 拒绝方案与设计权衡

| 方案 | 拒绝理由 |
|---|---|
| 全局把 `LLMConfig.max_tokens` 默认 4096 提升到 8192/16384 | 影响所有未声明 `max_tokens` 的阶段/费用/时延/provider 限制；无法解决截断检测与静默默认值；爆炸半径超出本问题 |
| 仅给 `resource_planning` 加 `max_tokens`，不做截断检测/重试/标记 | 8192 仍可能被思考模型耗尽；截断仍静默模板 DONE；不满足“零静默/可见降级” |
| 用 `_chat_with_prompt(retries=N)` 代替 Stage 11 截断恢复 | 既有 `retries` 只处理异常，不处理 200+truncated/空内容；重试仍用同预算可能重复截断 |
| 单靠 JSON mode / Structured Outputs / 改 prompt 要求“不要思考” | 现场 HTTP 成功但 `finish_reason=length`，schema/prompt 不能阻止思考耗尽预算；改 prompt 无确保（外部 S-10） |
| 引入 `json_repair`/partial JSON 续写作为主方案 | 思考耗尽时 `content` 为空无从修复；新依赖；可能补出不存在的 tasks，掩盖失败（S-11）；不引入 |
| 默认强制 Stage 11 FAILED / 新门禁 | 现场 sandbox 模式下 schedule 非 Stage 12 所需；可能误伤已完成昂贵 Stage 10 的 run；既有 DONE 契约/测试变化大；留 U-1 显式裁决（不在本批单边修改） |
| 删除模板回退（所有模式强制模型输出） | 破坏离线/无 LLM 测试路径与 `TestResourcePlanningFallback` 契约；模板是既有设计但不是静默理由，应加可见降级而非删除 |
| 对 `metric_expectation` 只依赖 Stage 12 四档链、不修解析器 | `expected_conditions` 永远 null、expectation 产物无意义、兜底缺失且无告警（P-348 已指出 R-3/E-8） |
| 替换为严格 schema 校验并对旧/未知 schema 直接失败 | 破坏历史嵌套旧 schema 与既有测试；可能阻塞真实 run；先用兼容适配+告警（S-4） |
| 用指标名启发式推断方向/按名字猜 primary | 无可靠映射，违背零猜测原则（G-6/U-2）；宁可 direction=None 并保留告警/契约后续 |
| 本批直接改 Stage 09/10 prompt/schema 增加方向/baseline 字段 | 影响上游契约/蓝图提示词/P-397 已收口文档与 C-20 产物格式；应另立批次 U-2 |

---

## 6. 验收矩阵与测试计划（T1 实施时执行）

### 6.1 红线/不变量

- **I-1 零新依赖**：只用 stdlib/PyYAML/仓内既有函数；不引入 json_repair/Instructor 等。
- **I-2 旧行为可恢复**：S-2/S-3/S-4 三个常量分别置 False，历史行为可逐项验证；S-1 回退仅还原 prompt 条目。
- **I-3 既有契约不变**：`schedule.json` 的 `tasks/total_gpu_budget/_meta.source` 语义、`metric_expectation.json` 5 键、`_safe_json_loads` 既有调用方默认返回值、`_chat_with_prompt` 全局重试语义、Stage 12 解析链优先级/阈值、P-256/P-348/P-397 既有测试全部不变。
- **I-4 不静默**：模型调用后被降级必有 `_meta.degraded=true` 与 ERROR 日志；非空 plan 解析全 null 必有 WARNING。
- **I-5 不落敏感内容**：日志/`_meta` 不写原始响应、prompt 或密钥；只写 token 数/`finish_reason`/布尔/长度/键列表。
- **I-6 不扩大改动面**：只改 `ml.py`/`hep.py` 的 `resource_planning` 两处、`_execution.py` Stage 11 局部、`metric_contract.py` 解析器；不触碰其他阶段/全局配置/Stage 09-10/门禁注册/CI。

### 6.2 红→绿测试建议（T1）

| 编号 | 测试内容 | 断言要点 |
|---|---|---|
| T1-S1-1 | `test_rc_prompts.py`：ML/HEP `resource_planning.max_tokens` | 两套提示词均存在该字段且 `>=8192`（设计值 8192）；不误伤其他阶段断言 |
| T2-S2-1 | 截断→重试恢复 | FakeLLM 首次返回 `truncated=True, finish_reason="length", content=""`（或 `<think>...` 未闭合），第二次返回合法 tasks；断言两次调用 max_tokens 为 [8192, 16384]、`schedule._meta.source="model"`、`degraded=false`、`attempts=2`、日志有 WARNING 升级 |
| T2-S2-2 | 空 tasks/非法 JSON 重试与回退 | FakeLLM 始终返回错误/空 schema；断言调用最多 2 次（不无限）、最终模板 `source="template"`、既有 `TestResourcePlanningFallback` 仍 PASS |
| T2-S2-3 | 最低预算保护 | 构造 `sp.max_tokens=None`（或缺失）时第一个请求的 `max_tokens>=8192`（验证不回落 4096） |
| T2-S2-4 | 开关关闭恢复 | `RECOVERY_ENABLED=False` 时单次调用、无 16384 升级（或按基线不保护）；模板结果仍 DONE |
| T3-S3-1 | 降级 `_meta` 字段 | 模型调用失败回退：`degraded is True`、`fallback_reason in {"truncated","invalid_json","missing_tasks"}`、`attempts`/`max_tokens_tried`/`finish_reason`/`truncated`/`completion_tokens` 与 Fake 响应一致；不含 content 字段 |
| T3-S3-2 | `llm=None` 模式区分 | `llm is None` 时模板路径 `degraded is False`、`fallback_reason=="llm_unavailable"`（或按实现测试固化），不产生 ERROR 日志 |
| T3-S3-3 | S-3 开关关闭 | `MARKER_ENABLED=False` 时 `_meta == {"source": ...}`，无新增字段/无 ERROR |
| T4-S4-1 | 现场当前 schema 夹具 | 用只读复制的现场 `exp_plan.yaml`（或其等价最小 YAML）：默认开 → `metric=="precision"`、`expected_conditions==8`、`baseline is None`、`canary is None`、`direction is None`；与 `plan_metric(exp_plan)=="precision"` 一致 |
| T4-S4-2 | 旧 schema 零回归 | 既有 `TestMetricExpectation` 旧 PLAN（`accuracy/higher/0.0/0.5/2`）在 S-4 开启时返回值逐字不变 |
| T4-S4-3 | `metric_definition.name` 回退 | 无 `metrics`、有 `metric_definition.name` 时 `metric` 取 name；有 `metrics` 时优先 `plan_metric()`（U-2 语义锁定为当前建议） |
| T4-S4-4 | 条件并集去重/异常条目 | 三列表含重复、空白、dict `condition_ref`/`name`/`id`、非字符串条目时按设计去重计数；现场夹具 8；纯 controls 兜底按实现断言 |
| T4-S4-5 | 方向不猜测 | plan 无方向键（即使指标名为 precision）→ `direction is None`；plan 显式 `higher_is_better: true` 或 `metric_definition.direction="higher"` → `"higher"`；`minimize`/`lower` 归一正确 |
| T4-S4-6 | 非空 plan 全 null 告警/空 plan 不告警 | 非空无指标 plan 返回全 null 且触发 WARNING；空 YAML/None 不告警、不抛异常 |
| T4-S4-7 | S-4 开关关闭 | `CURRENT_SCHEMA_ENABLED=False` 时现场 plan 返回五键全 null（精确恢复现场 B），旧 schema 仍正常 |

### 6.3 回归与门禁（T1 实施时）

- 定向：`python -m pytest tests/test_rc_prompts.py tests/test_rc_executor.py tests/test_metric_contract.py tests/test_p348_metric_contract.py -q`（含既有 `TestResourcePlanningFallback`/`TestMetricExpectation`/P-348 解析链）。
- 全量：当前基线（P-397 收口）全量 `5547 passed / 6 既有环境性失败 / 111 skipped` 的记录作为对照（见 [P-397 PROGRESS](../arc-stage10-identifiability-condition-keys/CHECKLIST.md) 及仓库 PROGRESS 行）；T1 不得新增失败。
- 仓内门禁沿用既有清单（commit 前由实施批跑）：`dc_validator` 定向、`step-gate`、`verify-anchor`、`step_enforce`、`console_gen --check`、`repo_stats --check`、`private_config_check`、`grandfather_gate`、`ci_coverage_check`、`rework_graph_check`、`blackbox_check`、`code_agent_wiring_check`、`roadmap_coverage_check`、`git diff --cached --check`。
- C 站复验（后续用户安排）：清理/复制 `p397-onsite-stage11` 的 `stage-11` 后重跑 Stage 11，确认：`stage_verdict` 仍 pass/done；`schedule._meta.source` 为 `model` 且 `degraded=false`（若恢复）；若仍失败则 `_meta.degraded=true/fallback_reason` 明确且日志含完整诊断；`metric_expectation.metric=="precision"`、`expected_conditions==8`；再进入 Stage 12 验证条件数检查恢复且无误报（注意方向回退 `minimize` 仍会按 U-2 存在）。

---

## 7. 约束对齐与实施顺序建议（后续 T1）

1. **T1-a（退化 A）**：先落 S-1 提示词预算（两处）+ S-2 截断恢复/升级重试 + S-3 降级 `_meta`/ERROR 日志，配套 T1-S1/T2-S2/T3-S3 测试与开关矩阵；再做定向+全量测试。
2. **T1-b（退化 B）**：落 S-4 当前 schema 适配 + 非空全 null 告警，配套 T4-S4 测试与旧 schema 零回归；跑 P-256/P-348 相关测试。
3. **不混合上游契约变更**：Stage 09/10 的方向/baseline 声明（U-2）与邻近阶段 prompt 预算审计（U-3）单列后续批次，避免本批 PR 爆炸。
4. **如果实施后发现 16384 仍截断**：按 U-4 以新现场证据评估 continuation/thinking budget/关闭思考（或提供模型级 extra_body 配置），不提前引入 json_repair 或全局 heuristic。

---

## 8. 决策建议与未决项登记

### 8.1 建议决策（D-398-1..D-398-4，status=draft 待批准）

| 编号 | 建议 | 依据 | 状态 |
|---|---|---|---|
| **D-398-1** | 为 ML/HEP `resource_planning` 增加 `max_tokens: 8192`（与相邻阶段一致），并新增提示词契约测试 | G-1；S-1；现场 4096 被 thinking 耗尽 | 建议接受（T1 实施前确认） |
| **D-398-2** | Stage 11 调用层增加最低预算保护 8192 + 截断/解析失败有界恢复（最多 1 次升级到 16384），开关 `RESOURCE_PLANNING_TRUNCATION_RECOVERY_ENABLED` 默认开；不全局改 `_chat_with_prompt`/默认 `max_tokens` | G-2；外部 S-1/S-2/S-5/S-7/S-8/S-9；零全局副作用 | 建议接受（阈值可按 U-4 复验调整） |
| **D-398-3** | 模板回退保留 DONE，但 `schedule._meta` 增加 `degraded/fallback_reason/attempts/max_tokens_tried/finish_reason/truncated/completion_tokens` 并打 ERROR；`llm=None` 模板与模型失败降级区分；开关 `RESOURCE_PLANNING_DEGRADED_MARKER_ENABLED` 默认开；是否 fail-closed/新门禁留 U-1 | G-3/G-8；外部 S-5/S-10/S-12；“零静默”但不误伤 sandbox run | 建议接受；U-1 待裁决 |
| **D-398-4** | 扩展 `parse_metric_expectation` 做当前 schema 适配：旧键优先；`metric` 复用 `plan_metric()` 口径（缺 `metrics` 回退 `metric_definition.name`）；`expected_conditions` 为三列表去重并集（可回退 controls refs）；方向仅读显式声明不猜测；非空全 null 告警；开关 `METRIC_EXPECTATION_CURRENT_SCHEMA_ENABLED` 默认开 | G-4/G-5/G-6/G-7；P-348 R-3/E-8；外部 S-10/S-12；本地重放 8 条件 | 建议接受；U-2 语义冲突待契约 owner 裁决 |

### 8.2 未决项（U-1..U-4，四元块）

- **U-1 Stage 11 非恢复性降级的默认终态（可见 DONE vs fail-closed/严格模式）**
  - **判据**：T1 实施前确定“模型截断/解析失败且重试耗尽”时：A) 仍返回 DONE + `_meta.degraded=true` + ERROR 日志（保留模板，默认推荐）；B) Stage 11 FAILED/暂停/重试并在 `simulated` 模式下阻止消费模板；C) 增加可配置严格开关（默认 A）
  - **触发条件**：T1-a 落 S-3 行为前
  - **当前倾向**：默认 A（sandbox 下 schedule 非必需；不因 advisory 产物截断误伤昂贵 Stage 10 run；通过 `_meta.degraded`/日志实现“零静默”）；若 C 站复验或用户要求 fail-closed，再选 B/C
  - **证据等级**：E1（现场 G-8 模式 + 既有测试契约）；外部 S-5/S-10（不把静默当正常）
  - **P-399 补充锚点/建议**：新增 S-13（部分失败优先 graceful degradation）、S-14（按 action 选择模式 + 禁止 silent fallback）、S-15/S-16（静默回退需独立计数/告警，monitored fallback 才是韧性）、S-30（AWS REL05-BP01：仅适用的非核心依赖可降级、失败操作须日志化、回退路径需简化测试且一般应避免）；建议保持 A 默认并预留严格开关（C），见 §10.1

- **U-2 指标主口径与方向声明契约（`metric_definition.name` vs `metrics[0]`；Stage 09/10 谁声明方向）**
  - **判据**：确定 `metric_expectation.metric` 的权威来源（当前建议 `plan_metric()`=`metrics` 首个非占位符，现场 `precision`，`metric_definition.name` 仅作回退），以及方向/baseline/canary 是否由 Stage 09 `metric_definition` 增加字段（如 `higher_is_better`/`direction`）并在 Stage 10 blueprint 顶层承载
  - **触发条件**：T1-b 实施前（先按本设计实现，不阻塞 Stage 11 修复）；Stage 09/10 契约变更另立批次
  - **当前倾向**：`metric` 先与 `plan_metric()` 对齐；方向只读明确声明不猜测；Stage 09/10 schema 变更另立后续批次评估（避免本批碰 P-397/C-20 已收口产物）
  - **证据等级**：E1（现场 `exp_plan.yaml`、`metric_source.json`、本地重放）；P-348 R-3/E-8
  - **P-399 补充锚点/建议**：新增 S-17（scikit-learn direction 与 metric 同处声明）、S-18（Optuna 未声明静默默认 minimize）、S-19（指标单一事实源）、S-20（方向与 objective 错配社区反例）；建议由 Stage 09 `metric_definition` 单一 owner 显式声明 `primary_metric` + 方向，见 §10.2

- **U-3 邻近阶段缺 `max_tokens` 的批量治理与条件并集 helper 归属**
  - **判据**：是否批量给提示词表中其他未声明 `max_tokens` 的阶段补预算/是否加全表守护测试；S-4 的条件并集去重是否抽公共纯函数供 `identifiability`/`metric_contract` 复用
  - **触发条件**：T1-a/T1-b 之外另立批次时；或 S-4 实施发现与 `plan_conditions` 规则需要统一时
  - **当前倾向**：本批只修 `resource_planning`；全表审计另立批次；S-4 先用 `metric_contract` 本地去重纯函数以保持 P-348 单向依赖边界
  - **证据等级**：E1（本仓提示词表与 P-348 约束）；P-399 全表审计：ML/HEP/biology 三域各 20 阶段、9 阶段缺 `max_tokens`（RESEARCH §6.3.1）
  - **P-399 补充锚点/建议**：新增 S-21（Pydantic 默认值校验）、S-22（promptfoo CI prompt 断言）、S-23（输出上限按模型/用途显式配置）、S-24/S-25（AHA/避免错误抽象）；建议预算治理另立批次 + 本地 helper 语义等价测试，见 §10.3

- **U-4 截断恢复的预算档位与 continuation/thinking 配置边界**
  - **判据**：8192/16384 是否足以让现场思考模型在 Stage 11 输出完整 JSON；是否需要 `_chat_continuation`/partial JSON 续写、provider `extra_body` 的 `enable_thinking=false`/`thinking_budget` 或更高档预算
  - **触发条件**：C 站复验 Stage 11（实施 T1 后）若仍出现截断/空 `content`；或新模型/部署复现同类退化
  - **当前倾向**：先按 8192→16384 验证；不预置 json_repair/思考开关/模型特判（provider 语义不确定，见 RESEARCH §5.3）；若新证据显示仍截断，再按 provider 能力矩阵立项评估 continuation/thinking budget
  - **证据等级**：E1（现场 4096 截断；P-398 T1 C 站 8192 截断→16384 成功，completion=10082，余量 6302）；外部 S-2/S-3/S-4/S-5/S-6
  - **P-399 补充锚点/建议**：新增 S-26（QwenCloud：开启思考时 `max_tokens` 合法范围 [1,32768]、`thinking_budget`/`enable_thinking` 为 provider 能力、关闭思考降 token/时延约 60-75%）、S-27/S-28/S-29（空 content + length 为推理吃光预算；提高 cap/按调用定预算/不默认关思考）、S-31（Microsoft Foundry：reasoning tokens 计入 max_completion_tokens/max_output_tokens 上限）、S-32（Microsoft Foundry：finish_reason=length 表示输出不完整）；建议保留 8192→16384 基线，下一档 32768 或 provider 能力开关，见 §10.4

---

## 9. 本批交付边界

- T3 调研/设计批交付：`RESEARCH.md` + `DESIGN.md`（本文件）+ `docs/PROGRESS.md` P-398 行 + P-398 session + `docs/CONSOLE.md`/`docs/REPO_STATS.md` 派生视图（零生产代码/零测试/零门禁）。
- 同批 T1 实施批（用户后续指令）交付：S-1..S-4 代码与 15 个新测试/断言（`ml.py`/`hep.py` `resource_planning` 预算、`_execution.py` 截断恢复与降级标记/ERROR、`metric_contract.py` 当前 schema 适配/全 null 告警）、`IMPLEMENTATION.md` + `CHECKLIST.md`、P-398 session verify/finalize 与 digest 绑定、派生视图刷新；零门禁/CI/退出码改动、零新依赖；C 站复验使用新目录 `~/arc-p398-src` 与新建 run 目录，不触碰既有 run/部署树；不 commit/push。
- P-399 决策锚点批交付（本文件 v1.2 / RESEARCH v1.3）：只读调研 + 外部/社区案例 S-13..S-32（含 D-399-1..4 证据充分性复核 §6.3.4）+ U-1..U-4 建议（§10）+ P-399 PROGRESS 行/session/digest 重绑；**零生产代码/零测试/零门禁/零 C 站写入**；不替契约 owner 裁决。
- 后续动作：U-1..U-4 仍待契约 owner 裁决（P-399 已补锚点与建议）；C 站 Stage 11/12 复验读数已在 [CHECKLIST.md](./CHECKLIST.md) §7 与 [IMPLEMENTATION.md](./IMPLEMENTATION.md) §7。

---

## 10. U-1..U-4 决策锚点补充与建议（P-399，2026-12-20）

> **性质**：决策建议（draft），不替代契约 owner 裁决；本批零代码改动。锚点全文与核验摘要见 [RESEARCH.md](./RESEARCH.md) §6.3.2（S-13..S-32；累计 S-1..S-32）与证据充分性复核 §6.3.4；现场事实见 [CHECKLIST.md](./CHECKLIST.md) §7。复核结论：D-399-1..4 均已有 ≥4 条外部/社区锚点 + 内部 E1 支撑，剩余为契约 owner 取舍。

### 10.1 U-1：Stage 11 非恢复性降级默认终态（建议 D-399-1）

- **现场/内部事实**：T1 后 Stage 11 可恢复路径现场为 `source=model/degraded=false/attempts=2`；不可恢复时已写 `degraded=true/fallback_reason/finish_reason/truncated/completion_tokens` + ERROR 且默认 DONE（[_execution.py L270-L301](../../researchclaw/pipeline/stage_impls/_execution.py#L270-L301)）；Stage 11 契约仍无 gate（[contracts.py L110-L116](../../researchclaw/pipeline/contracts.py#L110-L116)），Stage 12 仅在 `mode=="simulated"` 消费 schedule（[_execution.py L996/L1515](../../researchclaw/pipeline/stage_impls/_execution.py#L996)）。
- **外部/社区锚点**：S-13（部分失败场景优先 graceful degradation，避免级联）；S-14（按 action 选择 fail-closed/cached/degraded/fail-open/break-glass，宣告 active mode、禁止 silent fallback）；S-15/S-16（静默回退是“confidently wrong”，每次 fallback 须独立计数/可告警，按趋势而非单次 page）；S-30（AWS REL05-BP01：仅适用的非核心依赖降级，失败操作须日志化，回退路径应更简单/测试且一般应避免）；既有 S-5/S-10（零静默）。
- **选项比较**：A 默认可见 DONE+标记（零破坏、零静默、sandbox advisory 产物不误伤昂贵 run） vs B 默认 FAILED/暂停（会阻断真实 sandbox 流程/Stage 12，除非严格场景） vs C 显式严格开关（默认 A、严格场景 opt-in；需新行为+测试+配置面）。
- **建议 D-399-1**：**保持 A 默认**（P-398 T1 已实现），**预留 C 的严格开关扩展点**（独立批次实现，禁止把 B 变默认）；严格模式触发条件：Stage 12 `mode=="simulated"` 显式要求真实 schedule，或契约 owner 要求“零模板 run”。若启用严格模式，应显式失败/pause 并把 `degraded/fallback_reason` 写入 stage verdict/日志（而非新增默认 gate）。
- **边界与触发**：本建议不新增门禁/退出码/CI；若未来出现“模板回退仍被下游当作有效实验计划”的现场事故，立即 P1 评估 C/B。

### 10.2 U-2：主指标与方向声明契约（建议 D-399-2）

- **现场/内部事实**：现场 plan `metric_definition.name="hierarchical drift detection F1"`、`metrics[0]="precision"`、无方向键；`plan_metric()` 取首个非占位 `metrics` 项（[metric_contract.py L71-L110](../../researchclaw/pipeline/metric_contract.py#L71-L110)），Stage 10 `metric_source.json=precision`，Stage 12 落 `metric_declaration.json direction=minimize/source=config_fallback/direction_declaration_missing=warn`（U-2 预期）。
- **外部/社区锚点**：S-17（scikit-learn 把 `greater_is_better` 与 metric/scorer 定义放在一起，loss 需显式 False 并反号）；S-18（Optuna 必须显式 `direction`，非法值报错，未声明默认 minimize）；S-19（指标定义单一事实源/下游继承）；S-20（社区方向与 objective 错配的真实案例）；既有 S-10/S-12（schema 静默漂移/契约对齐）。
- **选项比较**：让 `metric_definition.name` 当主指标（语义错位：是描述名而非结果键，会与 Stage 10/12 的 `precision` 分歧） vs 继续只靠 `metrics[0]`（隐式列表顺序，候选集合与主指标耦合） vs **Stage 09 `metric_definition` 单一 owner 显式声明**（主指标 + 方向同处，Stage 10 原样继承）。
- **建议 D-399-2**：在下一 Stage 09/10 契约批次中，`metric_definition` 增加显式字段：`primary_metric`（必须存在于 `metrics`，否则校验失败）+ `higher_is_better`/方向声明（二选一或统一字段）+ 可选 `baseline`/`canary`；Stage 10 blueprint 原样继承字段、不改写；Stage 11 `parse_metric_expectation` 与 Stage 12 优先消费该声明；旧 plan 继续走 S-4 的 `plan_metric()` 兼容与旧键优先，不破坏 P-397/P-398 已收口产物；`metric_definition.name` 保留为人类可读标题，不承担主指标键。
- **边界与触发**：改 Stage 09/10 prompt/schema 需契约 owner 批准并另立批次（含 schema 版本、旧 plan 兼容测试、blueprint 透传测试）；当前 S-4 行为不变，不等该批次。

### 10.3 U-3：提示词预算批量治理与条件 helper 归属（建议 D-399-3）

- **现场/内部事实**：P-399 全表审计（RESEARCH §6.3.1）：ML/HEP/biology 三域均 20 阶段、各 9 阶段缺 `max_tokens`（`topic_init`/`problem_decompose`/`search_strategy`/`literature_collect`/`literature_screen`/`knowledge_extract`/`hypothesis_gen`/`research_decision`/`quality_gate`），11 阶段显式声明；`identifiability.plan_conditions` 与 `metric_contract._condition_identity` 各自本地实现（[identifiability.py L477-L494](../../researchclaw/pipeline/identifiability.py#L477-L494)、[metric_contract.py L277-L287](../../researchclaw/pipeline/metric_contract.py#L277-L287)）；P-382 `_duplicate_helper_groups` 只检测跨文件同名 helper，异名近似实现不会被标记（[eval_quality.py L328-L341](../../researchclaw/pipeline/eval_quality.py#L328-L341)）。
- **外部/社区锚点**：S-21（Pydantic 默认值边界校验、非法默认值启动即失败）；S-22（promptfoo CI 断言/质量门禁）；S-23（输出上限是 cap，无最低 token，按模型/用途配置）；S-24/S-25（AHA/避免错误抽象、复制往往比错误抽象便宜，第三用例再抽）；S-15（配置边界校验/fallback 可见）。
- **建议 D-399-3**：
  1. **提示词预算治理另立批次**：不全局改 `LLMConfig.max_tokens`；按阶段输出规模/JSON 结构与是否需要 thinking 逐项设定显式 `max_tokens`（优先结构化长输出阶段）；新增全表参数化契约测试，要求每个 stage 显式声明预算或有白名单豁免（三域同步，避免 biology 漂移）；参考 S-21/S-22/S-23 的边界校验/CI 断言思路，但本仓用 pytest 不新引依赖/不改 CI 配置。
  2. **conditions helper**：现阶保持两个本地纯函数不动、不加跨层依赖（避免破坏 P-348 单向边界）；在 U-2 契约批或独立小批补**语义等价测试**（同一现场/边界 plan 上 `plan_conditions` 有序集合与 `metric_contract` 去重集合/计数一致）；仅当出现第三个调用方或规则需要统一变更时，抽到中性模块（如 `condition_refs` 类纯工具），并同步清理 `_duplicate_helper_groups` 盲区（可扩展诊断或加白名单测试）。
- **边界与触发**：本批零代码；预算批与 U-2 契约批可合并但需分测试段；helper 抽取需有第三调用方或等价测试证明同步需求。

### 10.4 U-4：预算档位与 continuation/thinking 配置边界（建议 D-399-4）

- **现场/内部事实**：C 站 P-398 T1：8192 首呼 `completion_tokens=8192/finish_reason=length/truncated=true/120.911s`；16384 重试成功 `completion_tokens=10082/finish_reason=stop/truncated=false/135.78s`（余量 6302，约 38.5%）；Stage 11 默认仍返回 DONE + `_meta` 记录两档；[_execution.py L70-L74](../../researchclaw/pipeline/stage_impls/_execution.py#L70-L74) 常量 8192/16384/2；`LLMClient.chat` 支持 `extra_body`（[client.py L336-L369](../../researchclaw/llm/client.py#L336)）且新参数模型有 `max_completion_tokens` 映射（[client.py L829](../../researchclaw/llm/client.py#L829)），但 `_chat_with_prompt`/`LLMConfig` 未暴露 extra_body/thinking 配置。
- **外部/社区锚点**：S-26（QwenCloud：Qwen3.8-Flash hybrid 默认思考；开启思考时 `max_tokens` 合法范围 `[1,32768]`；`thinking_budget` 可限思考 token；`enable_thinking=false` 可降 token/时延约 60-75%，但文档提醒仅无需推理时使用；`qwen3.8-max` 不支持 `reasoning_effort` 与 `thinking_budget` 同传）；S-27/S-28/S-29（空 content+length 是思考吃光预算的典型签名；检查 `finish_reason`/reasoning usage 后升档或按调用定预算；不默认关闭思考）；S-31（Microsoft Foundry：`max_output_tokens`/`max_completion_tokens` 同时覆盖 reasoning tokens、可见输出与 formatting tokens，reasoning 按输出计费）；S-32（Microsoft Foundry：`finish_reason=length` 表示因上限导致输出不完整）；既有 S-2/S-3/S-4/S-6（thinking_budget/streaming /provider 差异）。
- **建议 D-399-4**：
  1. **保持 8192→16384 默认有界升级为基线**（C 站证据 16384 成功，且未触及 provider 上限 32768）；不引入 `_chat_continuation`/partial JSON 续写/json_repair，不默认 `enable_thinking=false`/`thinking_budget`（质量风险与 provider 差异）。
  2. **下一档备选（按触发）**：若再次复验在 16384 截断/空 content，先评估升档到 **32768**（QwenCloud 文档合法上限内，仍远低于模型最大输出）；或增加**按模型能力开关**的 provider 配置（`extra_body` 的 `enable_thinking`/`thinking_budget`），需在 `_chat_with_prompt`/config 层增加显式能力配置并做 A/B 质量评估；不把 server 默认改全局。
  3. **continuation 仅当出现非空 partial JSON 截断**（content 有部分可续写内容）时再论证；当前失败形态是 content 空/被思考耗尽，没有可续写片段。
  4. **观测增强可选**：provider usage 若返回 `reasoning_tokens`/`completion_tokens_details` 可纳入 `_meta`/日志（当前仅记录 `completion_tokens`），便于区分思考消耗与答案输出。
- **边界与触发**：本批零代码；升档/thinking 配置属后续批次，不预先增加第三方依赖或全局模型特判。

### 10.5 异构独立审查结论与裁决前修订（A1–A6，2026-12-20 落档）

- **审查设置**：4 个异构视角独立审查 D-399-1..4 建议方案：**R1 可靠性/SRE**（D-399-1）、**R2 契约/schema 演进**（D-399-2）、**R3 ML 平台/成本**（D-399-3/D-399-4）、**R4 魔鬼代言人**（全局/证据链红队）。审查基础为 DESIGN §10、RESEARCH §6.3.2/§6.3.4（S-13..S-32）及仓内代码核验。
- **总体结论**：**D-399-1..4 四项建议全部通过；证据链成立、结论与证据无跳跃、方向正确；无推翻性发现**。唯一记录在案的少数意见（R1 建议提前实现严格模式 C）被多数意见驳回，理由：无现场事故、严格模式触发条件已定义、S-30 反对把回退当默认主路径的预防性工程。
- **裁决前修订项（A1–A6）**：以下修订不改变 D-399-1..4 的建议方向，只收窄实现时的自由度；随 owner 裁决一并签核，未签核前 U-1..U-4 仍保持 draft。

| ID | 归属 | 修订内容 | 实现/验收要求 |
|---|---|---|---|
| **A1** | D-399-1（U-1） | 定义严格模式 C 的失败语义（FAILED / pause / 跳过 Stage 12 三选一）；严格模式下 `llm=None`（`fallback_reason="llm_unavailable"`）显式视为失败；澄清 `_meta.degraded=False` 仅表示「LLM 已被调用且成功」，不表示「产物为真实模型输出」 | 严格模式批次实现前先裁决失败语义；写测试覆盖 `llm_unavailable` 与严格模式；文档/日志明确 `degraded`/`fallback_reason` 组合语义 |
| **A2** | D-399-2（U-2） | 固定单一方向规范字段（建议 `direction` 枚举或 `higher_is_better` 布尔二选一），双声明矛盾=校验失败；非法 `primary_metric`（不存在于 `metrics`）在 Stage 09 校验硬失败，不静默回退 `metrics[0]`；`metric_definition.baseline/canary` 显式声明覆盖 `controls.*` 派生；解析 scope 限定为 `metric_definition`（避免全局递归 walk 误抓其他嵌套键） | Stage 09/10 契约批实现 & 测试：冲突拒绝、成员校验、scope 约束、旧 plan 兼容；保留 `expected_conditions` 并集逻辑 |
| **A3** | D-399-3（U-3） | 预算白名单豁免须记录理由；思考型阶段 `max_tokens` 按 S-26/S-31 口径覆盖「thinking+可见答案」总量，与 D-399-4 一致；condition helper 等价测试先定义归一化规则（`plan_conditions` 有序集合 vs `_condition_identity` 去重集合映射），再做集合相等+计数断言 | 预算批：三域全表参数化契约测试 + 白名单理由；helper 测试放 U-2 批或独立小批，不预先抽公共抽象 |
| **A4** | D-399-4（U-4） | 升档 32768 需同步改 `RESOURCE_PLANNING_MAX_CALL_ATTEMPTS`/重试梯子语义与测试（当前 2 次封顶，16384 再截断即降级）；`reasoning_tokens` 入 `_meta` 前做 provider 字段归一化（`completion_tokens_details`/`reasoning_tokens` 名称差异） | 仅触发后实施；升档/能力开关带 A/B 质量评估与回归测试；观测字段向后兼容 |
| **A5** | 全局 | 统一 U-2 与预算批口径：允许同 PR 但分测试段、各自 owner 签核（或拆两个 PR）；将「跨 run 聚合 fallback 计数」列为 U-1 严格模式批的可选验收项（当前仅单 run `_meta` + WARNING/ERROR 日志，无跨 run 汇总） | 裁决时确认批次边界与 owner 签核；聚合观测作为 U-1 可选增强，不阻塞 U-2/U-3 |
| **A6** | D-399-2（正面发现修正） | 原报告称「Stage 11 无需改动即可消费 `metric_definition.direction`」方向成立，但复核补充：**仅改 Stage 09 schema 不足以让 Stage 12 主指标生效**；U-2 需同步更新共享 `plan_metric()` 优先/校验 `primary_metric`、Stage 10 `metric_source` 写入、`_plan_direction` 与 `resolve_contract_metric` 优先级（详见 §10.6） | U-2 实现清单加入上述传播链与测试（`primary_metric != metrics[0]` 场景、方向仅声明于 `metric_definition` 时的 source 标签） |

### 10.6 审查报告复核（2026-12-20）

对上一轮异构独立审查报告逐项对照代码/文档复核，结论：**报告总体成立，A1–A5 确认（含细节补充），A6 需修正/补强传播链要求**。

| 项 | 复核判定 | 代码/文档依据与补充 |
|---|---|---|
| **A1** | 确认 + 细化 | `_execution.py` L246-L256 确认 `llm is None` 时 `degraded=False` 且 `fallback_reason="llm_unavailable"`，模板回退但标未降级；L124-L181/L257-L290 确认 2 次调用封顶、`degraded=True` 与 `_meta`/ERROR；L623 在所有模式读取 `schedule.json`，但仅 L996-L1015 `mode=="simulated"` 解析消费（R1 的“真实路径不消费”表述成立，补充“读取无条件”）；`contracts.py` L110-L116 确认 Stage 11 契约无 gate |
| **A2** | 确认 + 补充 scope 约束 | `metric_contract.py` L399-L411 确认 S-4 读取 `metric_definition.direction/higher_is_better/metric_direction`；L349-L358 `walk()` 与 L311-L336 `_take` 确认当前对嵌套 `primary_metric`/`metric`/`direction` 无 scope 限制（任意嵌套键可被捕获，先到先得）；`plan_metric()` L71-L107 只看 `metrics`，不识别 `metric_definition.primary_metric`，也不校验 membership；故 A2 的冲突拒绝/成员校验/scope 限定均必要 |
| **A3** | 确认 | `identifiability.py` L477-L494 `plan_conditions` 与 `metric_contract.py` L277-L286 `_condition_identity` 为两个本地实现；`eval_quality.py` L328-L341 `_duplicate_helper_groups` 仅同名分组；三域各 9/20 阶段缺 `max_tokens` 见 RESEARCH §6.3.1；白名单理由/thinking 总预算/归一化断言三条补充成立 |
| **A4** | 确认 | `_execution.py` L70-L74 `MAX_CALL_ATTEMPTS=2`，L124-L134 二次仅在 `max_tokens < 16384` 时升档，L180-L181 `schedule is None` 即降级；升档 32768 必须同步 attempts/梯子语义；L257-L266 `_meta` 目前只记录 `completion_tokens`，无 `reasoning_tokens`/`completion_tokens_details` 归一化；A4 成立 |
| **A5** | 确认 | DESIGN §10.2 原文“另立批次”与 §10.3 原文“可与 U-2 契约批合并但需分测试段”口径不一致；代码侧 `_meta` 仅单 run、日志为 WARNING/ERROR，无跨 run 聚合 fallback 计数；A5 成立 |
| **A6** | **部分确认 + 修正** | 方向读取成立（`parse_metric_expectation` L399-L411 已读 `metric_definition.direction`）；但 `resolve_contract_metric()` L553-L597 优先级为 `metric_source > exp_plan plan_metric() > expectation > config`，且 `plan_metric()` L71-L107 仅读 `metrics`，`_plan_direction()` L642-L665 仅读顶层与 `metrics` 项、不读 `metric_definition`。因此若只改 Stage 09 增加 `metric_definition.primary_metric`/方向，而不同步 `plan_metric()`、Stage 10 `metric_source` 写入与 `_plan_direction`，Stage 12 仍会优先取旧 `metrics[0]`/旧方向来源。A6 的实施要求已按此修正 |

**复核结论**：审查报告 6 项修订均有效且与仓内事实一致；其中 A1 补充“`schedule.json` 全模式读取但仅 simulated 消费”、A2 补充“全局 walk 需限定 scope”、A6 修正“仅改 Stage 09 schema 不能自动传播到 Stage 12，需更新共享 `plan_metric()`/`metric_source`/`_plan_direction`/resolver 传播链”。无新增 A7 项；上述补充已并入 A1/A2/A6 落档表，D-399-1..4 仍待 owner 裁决。


### 10.7 Owner 裁决与 A1–A6 签核（2026-12-20，P-400 承接）

- **D-399-1..4**：owner 已签核接受 P-399 建议（D-399-1 A 默认+C 预留；D-399-2 Stage 09 `metric_definition` 单一 owner；D-399-3 预算批独立 + helper 等价测试；D-399-4 保持 8192→16384 触发式策略）。
- **A1**：严格模式 C 失败语义定为 **FAILED（终态失败）**，`llm_unavailable` 视为失败；`degraded` 仅表示「LLM 已被调用且成功」，不表示模板产物为真实模型输出。
- **A2**：规范字段定为 `metric_definition.primary_metric`（必须与 `metrics` 中一项精确匹配）+ 单一 `direction` 枚举（`maximize|minimize`）；`higher_is_better`/`metric_direction` 仅作旧 plan 兼容读取；冲突/非法声明校验失败，不静默回退 `metrics[0]`；解析 scope 限定 top-level + legacy `experiment` + `metric_definition` + top-level `metrics` 项，不递归任意嵌套映射。
- **A3**：接受白名单理由、thinking 总预算与等价测试归一化要求；condition helper 等价测试随 P-400 落地，暂不抽中性模块。
- **A4**：接受；U-4 保持触发式，32768 升档需同步 attempts/梯子与测试，`reasoning_tokens` provider 字段归一化后再入 `_meta`。
- **A5**：U-2 与 U-3 分 PR 合入；condition helper 等价测试随 U-2（P-400）合入；跨 run fallback 聚合列为 U-1 可选验收项。
- **A6**：接受修正；U-2 同步共享 `plan_metric()`、Stage 10 `metric_source` 写入、`_plan_direction()` 与 Stage 12 解析链，不只改 Stage 09 schema。

## 11. U-2 实施设计（P-400：主指标与方向声明契约）

### 11.1 目标与范围

在 Stage 09 `metric_definition` 建立主指标与方向的单一事实源，Stage 10 经共享 `plan_metric()` 继承、Stage 11 写入 `metric_expectation`、Stage 12 经 `resolve_contract_metric()`/`resolve_contract_direction()` 消费；不改变 Stage 12 四档优先级（`metric_source > plan > expectation > config`），不引入新依赖，不触碰 U-1/U-4 默认行为。

### 11.2 规范 schema（Stage 09 提示词三域 + strict retry 同步要求）

```yaml
metric_definition:
  name: descriptive F1          # 仅描述名，不再充当主指标回退
  primary_metric: f1            # 必须与 metrics 中一项精确匹配
  direction: maximize           # maximize | minimize（唯一规范方向字段）
  baseline: 0.42                # 可选，显式覆盖旧键/派生值
  canary: 0.91                  # 可选，显式覆盖旧键/派生值
  tolerance: 0.03
```

- 旧 plan 兼容：无 `metric_definition` 或字段缺失时保留旧行为（`plan_metric()` 取首个非占位 `metrics` 项；`parse_metric_expectation()` 保留 top-level / legacy `experiment` 读取与 `metric_definition.name` 回退）。
- 提示词要求只用 `direction`，不要求 legacy `higher_is_better`/`metric_direction` 别名；解析器仍接受别名读取以兼容历史 plan。

### 11.3 校验与硬失败（Stage 09）

- 新增 `validate_metric_definition(plan)`（`metric_contract.py`）：仅对显式非法/矛盾声明报错——`primary_metric` 为空/占位/不在 `metrics`、`direction` 非法、`higher_is_better` 非布尔、方向别名互相矛盾、`baseline`/`canary` 非数值；缺失字段不报错（legacy 兼容）。
- `_execute_experiment_design` 在既有可识别性门内先执行该校验；有错即 **PAUSED**：`plan_meta.json` 写 `outcome="metric_contract_invalid"` + `metric_contract_errors`，error `E_METRIC_CONTRACT_INVALID: ...`，`decision="metric_contract_invalid"`；受 `experiment.identifiability_gate` 开关控制；不静默回退 `metrics[0]`。
- `plan_metric()`：若 `metric_definition.primary_metric` 存在，则权威优先且必须属于 `metrics`；非法返回空串。若不存在则保持历史逐项取首个非占位 metric；Stage 10 `_metric_source` 经该共享函数自动继承。

### 11.4 Stage 11/12 传播与 scope 约束

- `parse_metric_expectation()` 不再全局递归整个 plan：仅扫描顶层直接键、legacy `experiment` 子树、顶层 `metrics` 项，以及 `metric_definition` 规范块；无关嵌套映射中的 `primary_metric`/`direction`/`baseline` 不会误抓。
- `metric_definition.primary_metric` 合法则权威覆盖；非法则 metric 置空并 WARNING，不回退 `metrics[0]`；`metric_definition.baseline`/`canary` 显式覆盖 legacy 值；`metric_definition.direction`（含兼容别名）经规范化写入 expectation 并覆盖旧顶层冲突。
- `_plan_direction()` 优先读取 `metric_definition` 的 `direction`/`higher_is_better`/`metric_direction`，再读顶层与 `metrics` 项；Stage 12 `resolve_contract_metric()` 通过更新后的 `plan_metric()` 在 `exp_plan` 档得到声明主指标，`metric_source` 由 Stage 10 写入；只有各档均缺失才回退 config。
- P-398 S-4 开关 `METRIC_EXPECTATION_CURRENT_SCHEMA_ENABLED` 保持；关闭时恢复 S-4 前行为（legacy 读取仍可用，ONSTIE 当前 schema 全 null）。

### 11.5 验收边界

- 新增 `tests/test_p400_metric_definition_contract.py` 覆盖：`plan_metric` 优先级/非法不回退/占位拒绝/字典 metrics；`validate_metric_definition` 合法/缺失兼容/非成员/占位/方向非法/别名冲突/数值校验；Stage 11 解析优先级、无效不回退、无关嵌套隔离、legacy 覆盖；Stage 12 解析主指标与方向来源；condition helper 等价；Stage 09 PAUSED 集成；三域提示词断言。
- U-1（严格模式 C）、U-3（9 阶段预算批量治理）、U-4（32768/thinking 触发式）不在本批实施；condition helper 等价测试随本批合入，暂不抽公共模块。

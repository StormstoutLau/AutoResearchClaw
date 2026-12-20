---
id: arc-stage11-resource-planning-degradation-RESEARCH
type: design
version: 1.4
status: verified
date: 2026-12-20
depends: [arc-stage10-identifiability-condition-keys-RESEARCH, arc-stage10-identifiability-condition-keys-DESIGN, arc-stage10-identifiability-condition-keys-IMPLEMENTATION, arc-stage10-identifiability-condition-keys-CHECKLIST, arc-metric-contract-resolution-RESEARCH]
upstream: arc-stage10-identifiability-condition-keys-CHECKLIST
---

# 调研：Stage 11 资源规划截断静默降级与指标期望解析全空——根因、社区案例与修复方案输入

> **Feature**: arc-stage11-resource-planning-degradation（P-398 根因立项调研 + 修复方案设计 + 同批 T1 实施，T1/T3 / Layer-0；S2 机制型；零门禁 / 零新依赖）
> **创建日期**: 2026-12-20
> **状态**: verified（Step 1-2 根因调研与外部社区案例检索完成；修复方案见 [DESIGN.md](./DESIGN.md) 并已按同批 T1 落地，见 [IMPLEMENTATION.md](./IMPLEMENTATION.md) / [CHECKLIST.md](./CHECKLIST.md)；P-399 已补充 U-1..U-4 外部/社区案例决策锚点与建议并完成证据充分性复核（S-13..S-32），见 §6.3，仍待契约 owner 裁决）
> **Spec 步骤**: Step 1-2（根因调研 + 修复方案设计）→ Step 5-10（同批 T1 实施与 C 站复验，见 IMPLEMENTATION/CHECKLIST）→ P-399 T3（U-1..U-4 决策锚点补充与证据复核，见 §6.3 与 DESIGN §10）
> **上游**: [P-397 CHECKLIST §7 C-20 现场复验](../arc-stage10-identifiability-condition-keys/CHECKLIST.md#7-c-20-现场复验记录2026-12-20)

---

## 1. 调研目标

**核心问题**：

1. 在 P-397 / C-20 Stage 10 复验通过后的 C 站现场（`<C-STATION-HOST>`，run `~/arc-runs/p397-onsite-stage11`，`--from-stage 11 --to-stage 11`）中，Stage 11 `RESOURCE_PLANNING` 的 `stage_verdict.json` 显示 `status=done, verdict=pass, exit_class=ok, decision=proceed`，但 `schedule.json._meta.source` 却是 `template`，且 `stage-11/metric_expectation.json` 五个字段全为 `null`。**为什么 Stage 11 “通过”了，却同时发生两处退化？**
2. 退化 A（资源规划模板回退）与退化 B（指标期望全空）各自的直接根因、放大器、责任层是什么？为什么既有 P-256 / P-343 / P-348 / P-372 / P-397 机制与测试没有阻止它，且为何不是 P-397 回归？
3. 社区/框架案例对“思考模型吃光输出预算 → 空/截断 JSON → 静默默认回退”和“解析器只认旧 schema → 字段静默全空”有什么可验证的处理模式？哪些适合作为本仓修复方案的外部锚点，哪些应拒绝？
4. 面向后续 T1，最小且不破坏既有契约的修复边界是什么？哪些只做局部适配，哪些需要严格 fail-closed 或另立批次？

## 2. 调研方法

### 2.1 使用的工具

| 工具 | 用途 | 查询 / 对象 |
|------|------|------------|
| C 站只读取证（ssh 只读） | 读取 `p397-onsite-stage11` 的 `stage-11/{stage_verdict,metric_expectation,schedule,llm_calls,decision,stage_health,manifest}.json`、run 级 `llm_calls.jsonl`、`cost_log.jsonl`、`p397-stage11.log`、`config.yaml`、`pipeline_summary.json`、`stage-09/exp_plan.yaml`、`stage-10/{metric_source,architecture_spec}.yaml/json` 与 `stage-10/experiment/results.json`（E1）；只读，不修改原 run | `~/arc-runs/p397-onsite-stage11`；C 站主机记作 `<C-STATION-HOST>` |
| 仓内 Read / Grep | 核对 `resource_planning` 提示词、`PromptManager.for_stage`、`_execute_resource_planning`、`_chat_with_prompt`、`_safe_json_loads`、`LLMClient` 默认 `max_tokens` 与 `strip_thinking_tags`、`parse_metric_expectation`、`plan_metric`、`resolve_contract_metric`/`resolve_contract_direction`、Stage 11 契约与既有测试 | [ml.py](../../researchclaw/prompts/ml.py)、[hep.py](../../researchclaw/prompts/hep.py)、[manager.py](../../researchclaw/prompts/manager.py)、[_execution.py](../../researchclaw/pipeline/stage_impls/_execution.py)、[_helpers.py](../../researchclaw/pipeline/_helpers.py)、[client.py](../../researchclaw/llm/client.py)、[thinking_tags.py](../../researchclaw/utils/thinking_tags.py)、[metric_contract.py](../../researchclaw/pipeline/metric_contract.py)、[config.py](../../researchclaw/config.py)、[contracts.py](../../researchclaw/pipeline/contracts.py) |
| 本地只读重放（Python） | 用从现场只读复制的 `stage-09/exp_plan.yaml` 在当前基线调用 `parse_metric_expectation` / `plan_metric`，并机械统计 `baselines ∪ proposed_methods ∪ ablations` 条件并集 | 结果：`expectation` 五键全 null；`plan_metric="precision"`；条件并集 8 条（unique 8），与现场 `results.json` 8 个条件一致 |
| 外部检索（WebSearch + WebFetch） | 检索并核验社区/框架案例：思考模型输出预算、JSON/Structured Output 截断、结构化验证重试、schema drift、静默失败 | 2026-12-20 执行；新增 12 条锚点 S-1..S-12（见 §3.3），全部附可核验链接与等级 |
| 既有内部调研复用 | 复用 P-348 `arc-metric-contract-resolution` 对 `metric_expectation` 全 null 的已知记录（R-3 / E-8）作为结构因旁证，并明确 P-348 未修该解析器 | [P-348 RESEARCH §3.1-§3.2](../arc-metric-contract-resolution/RESEARCH.md#31-现场证据e1来自-b-站-g7-baseline-p346) |

> 说明：C 站地址在文档中记作 `<C-STATION-HOST>`，不落私网 IP；本批只读取 C 站产物，未修改原 run 或部署树。

### 2.2 调研范围

- **时间范围**: 2026-12-20 的 `p397-onsite-stage11` 现场产物（部署树 `~/arc-p397-src`，即 P-397 / C-20 复验所用 `origin/main` commit `a759b84` 的现场对照）；`p397-onsite-stage11` 由 `p397-onsite-stage10` 复制清理 `stage-11/attempts/stage-11` 后单独执行 Stage 11。另核对被复制 `cost_log.jsonl` 中的历史 `RESOURCE_PLANNING` 行（2026-11-25、2026-12-03、2026-12-11）
- **领域**: Stage 11 `RESOURCE_PLANNING`：`resource_planning` 提示词与 `max_tokens`、`_chat_with_prompt` / `LLMClient` 截断信号与 thinking 剥离、`_execute_resource_planning` 解析/回退/产物与 verdict 语义、`parse_metric_expectation` 对 Stage 09 `exp_plan` 当前 schema 的解析、Stage 12 对 `metric_expectation` 与 `schedule` 的消费边界
- **排除**: Stage 10 生成代码/探针/可识别性（P-397 已收口）；Stage 12 实际运行（尚未执行，只做静态影响分析）；模型服务端推理质量；修改 C 站 run；批量修改其他阶段提示词或全局 `LLMConfig.max_tokens` 默认值；引入第三方依赖

### 2.3 调研档位（S0 / S1 / S2）

- **档位**: **S2 机制型**——两处根因由现场 E1 产物、源码/测试锚点与本地只读重放闭合（内部 E1 ≥2 条）；外部案例用于修复方案取舍与失败模式对照，不作为本仓根因证据
- **最小来源**: 内部 E1 ≥2 条；**实际**: 现场只读产物（§3.1.1–§3.1.5、§3.2.1）＋本仓源码/测试锚点（§3.2.2）＋本地只读重放（§3.2.3）＋外部检索 12 条（§3.3，T1 官方文档/论文 7 条 + T2 社区案例 2 条 + T1 开源包/文档 3 条；见 §5.1 核验表）
- **外部锚点分级**:
  - **T1 一手/官方**: S-1 Microsoft Learn、S-2 QwenCloud API 参考、S-3 vLLM 官方文档、S-4 Qwen 官方文档、S-6 Anthropic 官方文档、S-7 Instructor 官方文档、S-8 PydanticAI 官方文档、S-9 LangChain 官方文档、S-10 arXiv 论文、S-11 PyPI 包页
  - **T2 社区实测/工程案例**: S-5 DEV.to 实测复盘（2026-11-25）、S-12 DEV.to 工程案例（2026-11-28）
  - **边界**: 外部锚点不能证明本仓现场模型行为；现场根因由 §3.1/§3.2 的 E1 闭合。外部案例只说明该类失败模式的普遍性与可选处置方式

### 2.4 降级链

| 目标通道 | 实际走到 | 结果 |
|---------|---------|------|
| C 站现场（ssh 只读） | 读取 `p397-onsite-stage11` 的 stage-11 产物、run 级 LLM 日志、日志、配置、上游 stage-09/10 产物 | 命中（§3.1）；原 run 未改 |
| 本仓（Read/Grep/Python） | 核对 Stage 11 提示词/执行/客户端/thinking 剥离/指标解析/Stage 12 消费边界与既有测试 | 全部命中（§3.2.2） |
| 本地只读重放 | 用现场 `exp_plan.yaml` 重放 `parse_metric_expectation` / `plan_metric` 与条件并集计数 | 命中（§3.2.3） |
| 外部检索 | WebSearch + WebFetch 核验 12 条社区/框架/文档锚点 | 全部命中（§3.3、§5.1）；仅用于方案取舍 |
| Stage 12 实跑 | 未执行（本轮 run `--to-stage 11` 停止） | **未覆盖**；Stage 12 影响仅为静态分析，列为局限 |

### 2.5 标准工具复用检查（立项前置）

| 问题域 | 候选标准工具 | 接入成本 | 许可 / 离线约束 | 判定 |
|--------|-------------|---------|----------------|------|
| Stage 11 输出预算 | 既有 `PromptManager` 的 stage 级 `max_tokens` 字段（[manager.py L260](../../researchclaw/prompts/manager.py#L260)）与 `LLMClient` 配置默认（[client.py L86](../../researchclaw/llm/client.py#L86)） | 低 | 仓内已有、纯配置 | **复用**：为 `resource_planning` 显式声明预算；不新增依赖 |
| 截断/重试接口 | 既有 `_chat_with_prompt`（[helpers.py L875-L910](../../researchclaw/pipeline/_helpers.py#L875-L910)）与 `LLMResponse.truncated`/`finish_reason`（[client.py L66-L67](../../researchclaw/llm/client.py#L66-L67)） | 低 | 仓内已有 | **复用并局部扩展**：现有 `retries` 只捕获异常、不处理截断/解析失败，需 Stage 11 级有界重试（不全局改语义） |
| JSON 解析/修复 | 既有 `_safe_json_loads`（[helpers.py L547-L615](../../researchclaw/pipeline/_helpers.py#L547-L615)）；第三方 `json_repair` | 低 / 中 | 仓内已有 / 新依赖 | **复用既有解析并显式检测失败**；不引入 `json_repair`（§4.2/§5） |
| Stage 09 指标名解析 | 既有 `plan_metric()`（[metric_contract.py L69-L105](../../researchclaw/pipeline/metric_contract.py#L69-L105)，P-348 提升为共享 plan 解析） | 低 | 仓内已有 | **复用**：expectation 的 `metric` 与 Stage 10/12 主指标口径保持一致（U-2 记录 `metric_definition.name` 歧义） |
| 指标期望解析 | 既有 `parse_metric_expectation`（[metric_contract.py L264-L337](../../researchclaw/pipeline/metric_contract.py#L264-L337)） | 低 | 仓内已有、已有 P-256 契约测试 | **扩展**：保留旧键优先，追加当前 schema 适配（S-4） |
| 条件并集计数 | 既有 `identifiability.plan_conditions`（[identifiability.py L477-L494](../../researchclaw/pipeline/identifiability.py#L477-L494)）或本地纯函数 | 低 | 仓内已有 | **评估复用**：S-4 采用本地确定性并集（去重）以保持 `metric_contract` 不反向依赖 Stage 10 可识别性内部；见 DESIGN U-3 |
| 结构化输出框架（Instructor/PydanticAI/LangChain） | 外部依赖/编排框架 | 中高 | 新增依赖，且无法解决思考预算耗尽导致的空 `content` | **只作外部锚点借鉴，不引入** |
| JSON repair / partial JSON 库 | 第三方依赖 | 中 | 新依赖；无法恢复“预算全花在 thinking、content 为空”的场景，且可能补出不存在的字段 | **拒绝作为主方案** |

## 3. 调研发现

### 3.1 现场 E1 证据

#### 3.1.1 `p397-onsite-stage11` 关键读数（只读）

> 现场：`<C-STATION-HOST>`，部署树 `~/arc-p397-src`（P-397 / C-20 复验所用代码），run `~/arc-runs/p397-onsite-stage11`（复制自 `p397-onsite-stage10`，清理 `stage-11/attempts/stage-11` 后以 `--from-stage 11 --to-stage 11` 单独执行），日志 `p397-stage11.log`（2026-12-20 17:07:09–17:08:09 CST）。

| 项 | 现场读数 |
|---|---|
| 执行范围 | `pipeline_summary.json`: `from_stage=11`, `to_stage=11`, `final_stage=11`, `final_status=done`, `stages_executed=1`, `stages_done=1`, `stages_failed=0`, `stages_paused=0`, `stages_blocked=0` |
| Stage 11 verdict | `stage_verdict.json`: `status=done`, `verdict=pass`, `exit_class=ok`, `decision=proceed`, `gates=[]`, `attempts=1`, `repair.rounds=0`, `artifacts=["schedule.json"]`, `elapsed_sec=59.765`, `tokens=21278`, `cost_usd=0.0` |
| Stage 11 唯一 LLM 调用 | run 级 `llm_calls.jsonl`: `stage="RESOURCE_PLANNING"`, `model="halogen-qwen3.8-flash-next"`, `prompt_tokens=839`, `completion_tokens=4096`, `total_tokens=4935`, `max_tokens=4096`, `finish_reason="length"`, `truncated=true`, `context_length=1048576`, `elapsed_sec=59.696` |
| Stage 11 级 LLM 记录 | `stage-11/llm_calls.jsonl`: `model="halogen-qwen3.8-flash-next"`, `status="ok"`, `prompt_sha256="sha256:6c993b43…"`, `response_sha256="sha256:56e6c3ba…"`（非空响应摘要；不等于空串/`{}` 的摘要） |
| 日志退化行 | `2026-12-20 17:08:09,340 WARNING researchclaw.pipeline.stage_impls._execution: Stage 11: model response missing/empty 'tasks' list (received keys: []); falling back to template` |
| 资源规划产物 | `stage-11/schedule.json`: 2 个模板任务 `baseline` → `proposed`，`total_gpu_budget=1`，`_meta={"source": "template"}` |
| 指标期望产物 | `stage-11/metric_expectation.json`: `{"metric": null, "direction": null, "baseline": null, "canary": null, "expected_conditions": null}` |
| 现场配置 | `config.yaml`: `llm.provider=openai-compatible`、`llm.primary_model="halogen-qwen3.8-flash-next"`、`llm.fallback_models=[]`、`experiment.mode=sandbox`；**未配置** `llm.max_tokens`、`experiment.metric_key`、`experiment.metric_direction`（走默认值 `primary_metric` / `minimize`） |
| 上游 Stage 09 plan | `stage-09/exp_plan.yaml`: `metric_definition.name="hierarchical drift detection F1"`, `metric_definition.tolerance=0.03`, `metrics=[precision, recall, F1, average detection delay, false alarm rate, Frechet drift distance error]`, `baselines=[CUSUM, EWMA]`, `proposed_methods=[tau-KL coarse screening, Frechet adjoint state changepoint detector, hierarchical drift monitor]`, `ablations=[remove tau-KL coarse screening, remove Frechet adjoint state detector, use Euclidean embedding instead of Frechet]`, `controls.positive.condition_ref="tau-KL coarse screening"`, `controls.negative.condition_ref="remove tau-KL coarse screening"`, `power.seeds=7`；无顶层 `higher_is_better`/`direction`/`metric_direction`，无旧单数指标键 |
| 上游 Stage 10 `metric_source.json` | `metric="precision"`, `source="blueprint"`, `config_metric="primary_metric"`, `plan_metric="precision"`, `blueprint_metric="precision"` |
| 上游 Stage 10 产物 | `architecture_spec.yaml` 顶层 `metric: precision`；`conditions` 8 项（与 plan 条件并集一致，均带 `plan_ref`）；`results.json.conditions` 8 条件 × 3 seeds，主指标名 `precision` |
| 复制 run 的已知告警 | 日志出现 `run mandate initialisation failed: run mandate belongs to 'g7-baseline-p346', requested 'p397-onsite-stage11'`（复制 run 目录的已知 `run_mandate.json` 陈旧告警）；不影响 Stage 11 判定 |

#### 3.1.2 现场时间线（E1）

| 时间（CST）/ 产物 | 事件 / 读数 | 关键事实 |
|---|---|---|
| 17:07:09,574 | runner 启动 Stage 11/23 `RESOURCE_PLANNING` | `--from-stage 11 --to-stage 11`；`run_mandate` 告警后继续 |
| 17:07:09,635 | 加载 domain / skills；`PromptManager` 计算 prompt_version | `prompt_version stage=resource_planning sha256:cef9eeb1…` |
| 17:07:09,636 → 17:08:09,340 | 单次 LLM 调用耗时 59.696 s | `prompt_tokens=839`, `completion_tokens=4096`, `max_tokens=4096`, `finish_reason=length`, `truncated=true` |
| 17:08:09,340 | `_execute_resource_planning` 打印 WARNING 并回退模板 | `parsed` 无 `tasks` 键，`sorted(parsed.keys())=[]`；`schedule._meta.source="template"` |
| 17:08:09,340 | runner 记录 Stage 11 done (59.8 s) → `schedule.json`；因 `--to-stage 11` 停止 | 无门禁/无失败；`stage_verdict` 判定 `pass/exit_class=ok/decision=proceed` |
| 17:08:09,409 | runner 提取 1 条 lessons 并打包 deliverables 后退出 | 无阶段级降级信号进入 summary |

#### 3.1.3 退化 A：`schedule.json` 为模板而非模型规划

- Stage 11 请求参数来自提示词表 `resource_planning`（ML 版 [ml.py L864-L873](../../researchclaw/prompts/ml.py#L864-L873)、HEP 版 [hep.py L862-L877](../../researchclaw/prompts/hep.py#L862-L877)）只声明 `json_mode: True`，**未声明 `max_tokens`**；`PromptManager.for_stage` 返回 `max_tokens=entry.get("max_tokens")` 即 `None`（[manager.py L260](../../researchclaw/prompts/manager.py#L260)）。
- `_execute_resource_planning` 把 `max_tokens=sp.max_tokens`（`None`）传给 `_chat_with_prompt`（[_execution.py L88-L95](../../researchclaw/pipeline/stage_impls/_execution.py#L88-L95)）；`_chat_with_prompt` 在 `json_mode=True, max_tokens=None` 时调用 `llm.chat(..., json_mode=True, strip_thinking=True)`（[_helpers.py L904-L910](../../researchclaw/pipeline/_helpers.py#L904-L910)）；`LLMClient.chat` 用 `max_tokens or self.config.max_tokens` 落到默认 **4096**（[client.py L413](../../researchclaw/llm/client.py#L413)、默认值 [client.py L86](../../researchclaw/llm/client.py#L86)）。
- 现场模型 `halogen-qwen3.8-flash-next` 为思考模型：`max_tokens`/思考预算语义下，推理 token 与答案共享输出预算；本次 `completion_tokens=4096` 正好等于上限，`finish_reason="length"`、`truncated=true`，耗时 59.696 s（单次调用）。外部锚点 S-2（QwenCloud API 文档）明确指出：开启思考模式时若 chain-of-thought 消耗完整个预算，`content` 可能为空且 `finish_reason=length`；S-5 社区实测具有同构读数（约 60 s、`completion_tokens + prompt_tokens = 4096`、`content` 空、JSON 解析失败）。
- `LLMClient.chat` 对 `strip_thinking=True` 的响应调用 `strip_thinking_tags`（[client.py L432-L444](../../researchclaw/llm/client.py#L432-L444)）；`strip_thinking_tags` 对未闭合 `<think>` 使用 `_THINK_UNCLOSED_RE = r"<think>.*"` 删除到末尾（[thinking_tags.py L32-L43](../../researchclaw/utils/thinking_tags.py#L32-L43)、[L120-L124](../../researchclaw/utils/thinking_tags.py#L120-L124)）。若截断发生在 thinking 段，原始响应非空（与 `response_sha256` 非空一致）但剥离后 `resp.content` 为空/不可解析。
- `_execute_resource_planning` 直接 `_safe_json_loads(resp.content, {})`（[_execution.py L96](../../researchclaw/pipeline/stage_impls/_execution.py#L96)）；`_safe_json_loads` 解析失败返回默认 `{}`（[_helpers.py L547-L615](../../researchclaw/pipeline/_helpers.py#L547-L615)）。代码**没有检查 `resp.truncated` / `resp.finish_reason`**，也无法区分“模型输出解析失败”和“模型返回空对象”。
- 失败后仅 `logger.warning(... falling back to template)`（[_execution.py L104-L109](../../researchclaw/pipeline/stage_impls/_execution.py#L104-L109)），构造 2 任务模板（[L110-L132](../../researchclaw/pipeline/stage_impls/_execution.py#L110-L132)），写入 `schedule["_meta"] = {"source": "template"}`（[L134](../../researchclaw/pipeline/stage_impls/_execution.py#L134)），并无条件返回 `StageStatus.DONE`（[L138-L143](../../researchclaw/pipeline/stage_impls/_execution.py#L138-L143)）。
- Stage 11 契约（[contracts.py L110-L116](../../researchclaw/pipeline/contracts.py#L110-L116)）只声明输入 `exp_plan.yaml`、输出 `schedule.json`、DoD 文案与 `error_code=E11_SCHED_CONFLICT`，未注册门禁；现场 `gates=[]`。因此截断降级没有触发任何失败/暂停信号，`stage_verdict` 仍为 `pass`。

**退化 A 的根因判定**：直接根因是 **① `resource_planning` 提示词未声明 `max_tokens` → 回落到全局默认 4096；② 思考模型在该 4096 预算下把预算耗尽在 reasoning 段，产生 `finish_reason=length/truncated=true`，经 thinking 剥离后内容为空/不可解析；③ `_execute_resource_planning` 不检查截断信号、对 JSON 解析失败静默回退模板并返回 DONE，Stage 11 又无门禁**。放大器是：**提示词表同族阶段缺 `max_tokens` 的结构性模式 + 模板回退语义本身被既有测试接受（没有失败/降级断言）**。

#### 3.1.4 退化 B：`metric_expectation.json` 五字段全 null

- Stage 11 在 `_execute_resource_planning` 最开头调用 `write_metric_expectation(stage_dir, exp_plan)`（[_execution.py L80-L82](../../researchclaw/pipeline/stage_impls/_execution.py#L80-L82)）；该步骤与资源规划 LLM 调用相互独立，退化 B 不是截断的连带结果。
- `write_metric_expectation` 调用 `parse_metric_expectation(exp_plan)`（[metric_contract.py L340-L349](../../researchclaw/pipeline/metric_contract.py#L340-L349)）。解析器初始化 5 个键为 `None`，递归遍历 YAML 字典/列表，但 `_take` 的键白名单仅包含旧单数/嵌套键：
  - `metric`: `primary_metric` / `metric_key` / `metric`
  - `direction`: `metric_direction` / `direction` / `higher_is_better`（bool）
  - `baseline`: `baseline_metric` / `baseline`（数值）
  - `canary`: `canary_metric` / `canary` / `canary_score`（数值）
  - `expected_conditions`: `conditions` / `treatments`（dict 或 list）
  （[metric_contract.py L264-L337](../../researchclaw/pipeline/metric_contract.py#L264-L337)）
- 现场 Stage 09 `exp_plan.yaml` 的当前 schema 是：`metric_definition: {name, tolerance}`、`metrics: [precision, recall, ...]`、`baselines/proposed_methods/ablations` 列表、`controls: {positive/negative: {condition_ref, expected_direction}}`、`power: {seeds}`；**没有上述任何旧白名单键**（`expected_direction` 不在 `direction` 白名单中，`metric_definition`/`metrics`/`controls` 也均不在）。因此五字段全为 `null`。
- 既有记录：P-348 RESEARCH §3.2 **R-3** 已将其记为“期望路径只认单数键”的结构因，E-8 记录同一全 null 症状；P-348 DESIGN 的修复方向是补 Stage 12 四档解析链（`metric_source.json` → `plan_metric()` → `expectation` → `config`），并未扩展 `parse_metric_expectation` 适配新 schema。因此退化 B 是**已知但未修的结构性 schema drift**，不是本轮新引入。
- 本地只读重放（§3.2.3）复现 `expectation` 五键全 null；`plan_metric(exp_plan)` 返回 `precision`；条件并集 8 条（unique 8），与现场 `results.json` 的 8 个条件一致。

#### 3.1.5 退化 B 的下游影响（静态分析，Stage 12 未实跑）

| 消费点 | 代码锚点 | 当前全 null 的影响 |
|---|---|---|
| 主指标解析 | [metric_contract.py L470-L521](../../researchclaw/pipeline/metric_contract.py#L470-L521) `resolve_contract_metric`：`metric_source > plan > expectation > config` | **本轮被前置档遮蔽**：现场 `stage-10/metric_source.json` 与 `plan_metric(exp_plan)` 均给出 `precision`，因此 `metric` 全 null 不会在 onsite 丢失指标名。但若上游 `metric_source.json`/`exp_plan` 缺失，expectation 第三档无法兜底，退化会直接暴露 |
| 方向解析 | [metric_contract.py L530-L612](../../researchclaw/pipeline/metric_contract.py#L530-L612) `resolve_contract_direction`：`blueprint > plan > expectation > config`；默认 `experiment.metric_direction="minimize"`（[config.py L735-L736](../../researchclaw/config.py#L735-L736)） | 现场 blueprint 顶层无 `higher_is_better`/`direction`/`metric_direction`（只有 `identifiability.controls.*.expected_direction`）；plan 无方向键；expectation `direction=null` → 回退 `config_fallback` 的 `minimize`，并写 `stage-12/metric_declaration.json`（`direction_declaration_missing="warn"`）。注意：**即使修复解析器，plan 未声明方向时 expectation 仍为 null**；这是 Stage 09 schema/prompt 缺口，与新 schema 适配分开记录 |
| 条件数核查 | [metric_contract.py L183-L196](../../researchclaw/pipeline/metric_contract.py#L183-L196)、[_execution.py L1093](../../researchclaw/pipeline/stage_impls/_execution.py#L1093) | `expected_conditions=null` → Stage 12 跳过“计划条件数与结果 per_condition 数一致”的检查；当前可机械得到 8（条件并集 8 = 现场 results 8），修复后该检查重新生效 |
| baseline/canary 兜底 | [metric_contract.py L264-L337](../../researchclaw/pipeline/metric_contract.py#L264-L337)、[L183-L196](../../researchclaw/pipeline/metric_contract.py#L183-L196) | 现场 plan 无旧数值 `baseline`/`canary` 字段，全 null 与计划现状一致；未来若 plan 声明数值 baseline/canary，旧白名单可读但当前 schema 无承载位置；列为 U-2 契约问题，不臆造数值 |
| 残留产物 | `stage-11/metric_expectation.json` | 虽被 Stage 12 读取，但五键全 null 使“Stage 11 独立解析计划指标契约一次”的 P-256 设计意图落空；无 warning/错误提示 |

#### 3.1.6 历史线索与样本边界（不得过度推断）

- 复制 run 的 `cost_log.jsonl` 含 4 条 `RESOURCE_PLANNING` 记录：
  - 2026-11-25 14:14:37（`run_id="g7-baseline"`）: `prompt_tokens=1391, completion_tokens=3820, total_tokens=5211`
  - 2026-12-03 12:56:10（`run_id="g7-baseline"`）: `prompt_tokens=1491, completion_tokens=4096, total_tokens=5587`
  - 2026-12-11 17:37:46（`run_id="g7-baseline-p346"`）: `prompt_tokens=1449, completion_tokens=4096, total_tokens=5545`
  - 2026-12-20 09:08:09（`run_id="p397-onsite-stage11"`）: `prompt_tokens=839, completion_tokens=4096, total_tokens=4935`
- 后两条（含本轮）`completion_tokens` 恰为 4096，与 4096 上限一致；同模型 `halogen-qwen3.8-flash-next` 的 `stage_verdict.tokens=21278` 正是四条之和（5211+5587+5545+4935=21278），说明 `stage_verdict` 的 token 汇总按 stage 名跨整份复制 `cost_log` 累计，而非仅本轮（复制 run 的已知边界）。
- 这些历史行只能作为“同类截断可能并非首次”的线索；由于原 run 的 `stage-11/schedule.json` 已被本轮覆盖、旧 run 的 `_meta.source` 未复核，**不据此断言历史 run 一定发生了模板回退**；本批根因只以本轮现场 E1 与当前源码为准。同样，模型原始响应正文未落盘（只有 sha256），无法逐字证明截断发生在 thinking 段；该推断由 `finish_reason/truncated/completion_tokens=max_tokens`、`strip_thinking_tags` 对未闭合 `<think>` 的行为及现场 `keys: []` 共同支持。

### 3.2 代码缺口与测试缺口（本仓当前基线 E1）

#### 3.2.1 现场 E1 与根因闭合摘要

| 退化 | 观察现象 | 直接根因 | 放大器 / 无障碍原因 |
|---|---|---|---|
| A 资源规划模板回退 | Stage 11 DONE/pass；唯一 LLM 调用 `max_tokens=4096, completion_tokens=4096, finish_reason=length, truncated=true`；`schedule._meta.source=template`；仅一行 WARNING | `resource_planning` 两套提示词缺 `max_tokens` → 默认 4096；思考模型耗尽预算；`_execute_resource_planning` 不检查 `truncated`、解析失败默认 `{}`、静默回退模板并返回 DONE | Stage 11 无门禁；既有测试只断言“错误 schema → 模板 + DONE”，未覆盖截断/空内容/升级重试；模板回退不留机器可读降级标记 |
| B 指标期望全空 | `metric_expectation.json` 五键全 null；plan 实际含 `metrics/metric_definition/controls/baselines/proposed_methods/ablations` | `parse_metric_expectation` 白名单只认旧单数/嵌套键，不认当前 Stage 09 schema | P-348 只补 Stage 12 四档解析链，未扩展 expectation 解析器；测试只覆盖旧 schema；无“非空 plan 但解析全空”的告警 |

#### 3.2.2 代码缺口（G-1..G-8）

| 缺口 | 事实与锚点 | 对退化的作用 |
|---|---|---|
| **G-1 `resource_planning` 两套提示词均未声明 `max_tokens`** | [ml.py L864-L873](../../researchclaw/prompts/ml.py#L864-L873) 与 [hep.py L862-L877](../../researchclaw/prompts/hep.py#L862-L877) 的 `resource_planning` 只有 `system`/`user`/`json_mode: True`；同文件邻近多处阶段有 `max_tokens: 8192/16384`。`PromptManager.for_stage` 取 `entry.get("max_tokens")`（[manager.py L260](../../researchclaw/prompts/manager.py#L260)），故 Stage 11 `sp.max_tokens is None` | 经 `_chat_with_prompt` 不传 `max_tokens`，`LLMClient.chat` 落入 `self.config.max_tokens=4096`（[client.py L86](../../researchclaw/llm/client.py#L86)、[L413](../../researchclaw/llm/client.py#L413)）；思考模型在 4096 内把预算用在 thinking，`finish_reason=length` |
| **G-2 Stage 11 执行层不检查截断/空响应，解析失败默认 `{}`** | [_execution.py L96](../../researchclaw/pipeline/stage_impls/_execution.py#L96) `_safe_json_loads(resp.content, {})`；`_safe_json_loads` 失败返回 `default`（[_helpers.py L547-L615](../../researchclaw/pipeline/_helpers.py#L547-L615)）；代码未读取 `resp.truncated`/`resp.finish_reason`；`_chat_with_prompt.retries` 只捕获异常，不处理截断/解析失败（[_helpers.py L897-L910](../../researchclaw/pipeline/_helpers.py#L897-L910)） | `truncated=true` 被完全忽略；`parsed={}` 被当作“模型返回了无 tasks 的对象”；没有有界恢复，直接进入模板回退 |
| **G-3 静默模板回退 + DONE，无降级语义/门禁** | [_execution.py L104-L134](../../researchclaw/pipeline/stage_impls/_execution.py#L104-L134) 仅 WARNING + 2 任务模板 + `_meta={"source":"template"}`；[L138-L143](../../researchclaw/pipeline/stage_impls/_execution.py#L138-L143) 无条件返回 `StageStatus.DONE`；[contracts.py L110-L116](../../researchclaw/pipeline/contracts.py#L110-L116) 无门禁；现场 `stage_verdict.gates=[]` | 退化在 `stage_verdict`/`pipeline_summary` 中仍表现为 pass/done；只有日志与 `_meta.source` 可辨；模板内容与真实计划规模无关（固定 baseline/proposed 两任务） |
| **G-4 `parse_metric_expectation` 键白名单与 Stage 09 当前 schema 脱节** | [metric_contract.py L264-L337](../../researchclaw/pipeline/metric_contract.py#L264-L337) 仅识别旧单数指标键、旧 direction/baseline/canary 键、`conditions/treatments`；现场 plan 使用 `metric_definition/metrics/controls/baselines/proposed_methods/ablations`；本地重放 expectation 五键全 null、`plan_metric="precision"`、条件并集 8 | Stage 11 `metric_expectation.json` 五键全 null；`expected_conditions` 与 `metric` 本可机械解析但未解析 |
| **G-5 新 schema 的 `metric_definition.name` 与 `metrics[0]` 语义可能冲突（歧义）** | 现场 `metric_definition.name="hierarchical drift detection F1"`，而 `metrics[0]="precision"`；`plan_metric()` 取 `metrics` 列表首个非占位符（[metric_contract.py L69-L105](../../researchclaw/pipeline/metric_contract.py#L69-L105)）→ `precision`；Stage 10 `metric_source.json`/蓝图 `metric` 也是 `precision` | 若 expectation 解析器直接取 `metric_definition.name`，会与 Stage 10/12 实际主指标 `precision` 不一致；需要明确优先级并留为待裁决项 U-2（不自行假设语义） |
| **G-6 Stage 09 当前 schema 没有方向/数值 baseline/canary 的声明位置** | 现场 `exp_plan.yaml` 无 `higher_is_better`/`direction`/`metric_direction`，无 `baseline_metric`/`canary_metric`；`parse_metric_expectation` 新 schema 适配也无法凭空得到方向；Stage 12 方向解析会回退 `minimize`（[metric_contract.py L585-L612](../../researchclaw/pipeline/metric_contract.py#L585-L612)）并留 `metric_declaration.json`，对 `precision` 语义相反 | 退化 B 的一层“无法修复项”；需要 Stage 09 提示词/schema 声明方向（U-2），或在解析器支持 `metric_definition.direction/higher_is_better` 后由模型声明；本批不猜测指标名方向 |
| **G-7 既有测试固化静默回退 / 仅覆盖旧 schema** | [test_rc_executor.py L1530-L1551](../../tests/test_rc_executor.py#L1530-L1551) `TestResourcePlanningFallback` 仅覆盖“可解析但缺 tasks → 模板 + DONE + `_meta.source=template`”，未覆盖 `truncated=true`/空内容/重试/预算；[test_rc_prompts.py L150-L154](../../tests/test_rc_prompts.py#L150-L154) `test_max_tokens` 只断言 `code_generation/paper_draft/topic_init`，不检查 `resource_planning`；[test_metric_contract.py L193-L223](../../tests/test_metric_contract.py#L193-L223) `TestMetricExpectation` 仅用旧 `experiment.metrics.primary_metric` 单数 schema；P-348 测试只覆盖 Stage 12 解析链（[test_p348_metric_contract.py](../../tests/test_p348_metric_contract.py)） | 两类退化长期未被单测捕获；修复时必须保留既有语义/测试并通过新增红→绿测试锁定 |
| **G-8 Stage 12 在 sandbox 模式不使用 `schedule.json`（影响范围校准）** | [_execution.py L465](../../researchclaw/pipeline/stage_impls/_execution.py#L465) 读取 `schedule_text`，但仅在 `mode=="simulated"`（[L838-L843](../../researchclaw/pipeline/stage_impls/_execution.py#L838-L843)）解析 `tasks`；现场 `experiment.mode=sandbox` | 现场模板回退对 Stage 12 sandbox 实跑无直接功能影响；但在 `simulated` 模式下模板将被当作计划任务，且 pass 结论掩盖了 LLM 输出失败。修复优先级仍为 P0（预算/恢复/可见性），但“是否 fail-closed”需按影响面裁决（U-1） |

#### 3.2.3 本地只读重放（E1）

用只读复制的现场 `stage-09/exp_plan.yaml` 在当前 `main` 基线运行：

```text
parse_metric_expectation(exp_plan):
  {"metric": null, "direction": null, "baseline": null, "canary": null, "expected_conditions": null}

plan_metric(exp_plan):
  "precision"

baselines ∪ proposed_methods ∪ ablations:
  8 条（unique = 8）
  - CUSUM
  - EWMA
  - tau-KL coarse screening
  - Frechet adjoint state changepoint detector
  - hierarchical drift monitor
  - remove tau-KL coarse screening
  - remove Frechet adjoint state detector
  - use Euclidean embedding instead of Frechet
```

对照现场 Stage 10 `results.json.conditions` 的 8 个条件（同名、3 seeds），可知 `expected_conditions` 若按当前 schema 适配可确定为 8，且与结果集条件数一致；`metric` 若复用 `plan_metric()` 口径可确定为 `precision`（与 `metric_source.json` 一致），但 `metric_definition.name` 的“hierarchical drift detection F1”与之不同，构成 U-2 待裁决语义冲突。

#### 3.2.4 P-397 / C-20 关联与非回归判定

- P-397 的代码改动在 `identifiability.py` 与 `prompts/shared.py`（条件键归一化/`plan_ref` 映射与提示词契约），不触碰 `prompts/ml.py`/`prompts/hep.py` 的 `resource_planning`、`_execution.py` 的 `_execute_resource_planning`、`llm/client.py` 默认预算或 `metric_contract.parse_metric_expectation`。
- 现场 `p397-onsite-stage10`（C-20）Stage 10 8/8 门禁通过、8 条 `conditions` 均带逐字 `plan_ref`、`results.json` 8 条件 × 3 seeds 执行；Stage 11 run 复制该目录后单独执行，Stage 09/10 输入未变。退化 A/B 在代码路径上均由 P-397 之外的既有机制决定（G-1..G-7），且 `cost_log` 历史行显示 2026-12-03/12-11 同模型同 stage 已出现 completion_tokens=4096（线索）。
- **结论：两处退化均非 P-397 回归；P-397 可识别性修复与 C-20 Stage 10 结论不受影响。**

### 3.3 外部案例锚点（2026-12-20 新增检索与核验）

| 编号 | 等级 | 来源 | 关键事实（核验摘要） | 对本调研/修复方案的映射与边界 |
|---|---|---|---|---|
| S-1 | T1 官方文档 | [Microsoft Learn: JSON mode（Azure OpenAI）](https://learn.microsoft.com/en-us/azure/ai-foundry/openai/how-to/json-mode) | 文档明确要求“解析响应前检查 `finish_reason` 是否为 `length`；模型可能生成部分 JSON（输出超过 `max_tokens` 或会话超 token 上限）”；JSON mode 只保证 JSON 可解析，不保证匹配指定 schema | 支持“先查 `truncated/finish_reason` 再解析”与“解析成功≠schema 正确”；边界：JSON mode 无法阻止思考模型耗尽预算 |
| S-2 | T1 官方文档 | [QwenCloud API 参考：OpenAI chat](https://docs.qwencloud.com/api-reference/chat/openai-chat) | `max_completion_tokens` 总是限制“思维链 + 答案”总输出，达到即停且 `finish_reason=length`；“开启思考模式时，若思维链消耗完整个预算，`content` 可能为空且 `finish_reason=length`，应为回答预留足够输出空间”；`max_tokens` 的语义随模型/是否传 `thinking_budget` 变化；思考模型推荐 `max_completion_tokens` | 直接对应现场 `halt=4096, completion=4096, length, content 空/不可解析`；支持提高预算并显式处理 `length`；边界：不同 provider/模型参数语义不同，Stage 11 应按调用层而非仅模型名处理 |
| S-3 | T1 官方文档 | [vLLM: Reasoning Outputs](https://docs.vllm.ai/en/stable/features/reasoning_outputs/) | reasoning parser 把 `reasoning_content` 与 `content` 分离；支持 `thinking_token_budget` 控制思考预算，达到后强制输出 `reasoning_end_str`；thinking 默认开启的模型需显式配置 | 佐证“思考内容与答案共享/争用输出预算”，且推理段可能占满预算；边界：本仓经 OpenAI-compatible 层，无法假定服务端已配置 thinking budget |
| S-4 | T1 官方文档 | [Qwen Quickstart](https://qwen.readthedocs.io/en/latest/getting_started/quickstart.html#thinking-budget) | Qwen3-Thinking 默认模板自动包含 `<think>`，输出可能只含 `</think>` 而无起始标签；示例使用 `max_new_tokens=32768` 并强调为复杂任务预留足够生成长度；支持 thinking budget 早停提示 | 佐证 `<think>` 剥离语义与需足够输出预算；边界：本仓 `strip_thinking_tags` 同时处理未闭合 `<think>`，截断时可把整段剥离为空 |
| S-5 | T2 社区实测 | [DEV.to（2026-11-25）: Ollama returns an empty response after 60 seconds? The model spent the context thinking](https://dev.to/davidrscout/ollama-returns-an-empty-response-after-60-seconds-the-model-spent-the-context-thinking-5g1f) | 通过 Ollama OpenAI-compatible 调用 `qwen3.5:9b` 生成 JSON；约 60 s 后 `content` 为空，usage `completion_tokens=3661, total_tokens=4096`，日志 `truncated=1`，随后报“not valid JSON”；根因：模型把 4096 上下文全部花在隐藏推理，无剩余输出；修复：关思考/提高上下文/让空响应显式失败，不得静默写空行 | **与本现场高度同构**（~60 s、4096 上限、思考耗尽、JSON 解析失败、程序静默继续）；支持“截断检测 + 显式失败/留痕”；T2 社区实测，不作根因证据 |
| S-6 | T1 官方文档 | [Anthropic: Extended thinking](https://docs.anthropic.com/en/docs/build-with-claude/extended-thinking) | `budget_tokens` 设定模型内部推理预算；thinking tokens 按输出 token 计费，Claude 4+ 该限制作用于完整 thinking tokens；请求需为最终回答留出预算 | 佐证“思考预算 + 答案预算需显式分配”；边界：不同 provider 参数形态不同，本仓仅在统一客户端上做 Stage 级预算与截断处理 |
| S-7 | T1 官方文档 | [Instructor: Validate responses](https://python.useinstructor.com/concepts/validation/) | 普通非流式抽取可把验证错误回传模型并重试，`max_retries` 控制额外尝试；耗尽后抛 `InstructorRetryException`，不会把无效对象静默当成功 | 支持“解析/校验失败应有界重试并显式失败”，而非模板静默兜底；边界：本仓不引入 Instructor，仅借模式 |
| S-8 | T1 官方文档 | [PydanticAI: Retries](https://pydantic.dev/docs/ai/core-concepts/retries/) | 输出重试可由验证失败、`ModelRetry` 以及“模型响应中没有任何可操作内容（nothing actionable）”触发；重试会携带 `RetryFeedbackPart`/校验错误；默认输出重试预算为 1，可配置 | 支持“空/不可操作响应应触发有界重试”；边界：不能替代预算修复（重试若仍 4096 可能重复截断） |
| S-9 | T1 官方文档 | [LangChain: Structured output](https://docs.langchain.com/oss/python/langchain/structured-output) | `ToolStrategy` 提供 `handle_errors`（True/str 自定义消息/异常类型/Callable/False 不重试）处理结构化输出错误并自动重试；文档提醒模型会生成错误的结构化输出 | 佐证“结构化输出错误应显式处理/重试而非静默”；边界：框架重试同样需要输出预算足够 |
| S-10 | T1 论文 | [SilentProbe: Measuring Silent Failure in Production APIs Used as Agent Tools](https://arxiv.org/abs/2609.00035)（arXiv:2609.00035，2026-08-29） | 219 个 schema 扰动 × 27 家商业接口：机器可校验约束 111/111 返回诚实错误；仅自然语言 prose 约束 44/61 静默失败；agent 对静默失败仅 12% 检出、0% 修复；把词表提升进 schema 后失败从 88/88 降到 0/89 | 支持“把要求落到 schema/代码可校验约束，不依赖 prompt 口头约束；避免静默失败”；边界：外部论文，用于设计取舍旁证 |
| S-11 | T1 开源包页 | [PyPI: json-repair](https://pypi.org/project/json-repair/) | 修复 LLM/API 产生的畸形 JSON（缺引号/逗号/括号、截断值等），可作 `json.loads` 回退或 schema 引导修复；仍需对修复结果验证 | 说明“修复库存在但需额外依赖且不能恢复空 `content`”；本仓不引入新依赖（§2.5），且对 `use` 任务不把 partial repair 当主方案 |
| S-12 | T2 工程案例 | [DEV.to（2026-11-28）: Designing Strict Boundary Validation in Python to Prevent Schema Drift from Pydantic v2 Implicit Type Coercion](https://dev.to/toai/designing-strict-boundary-validation-in-python-to-prevent-schema-drift-from-pydantic-v2-implicit-ikk) | 上游 API 字段类型静默漂移，lax 校验层隐式接受，监控显示一切健康、无异常；主张在边界做严格校验并在 schema 漂移时显式失败，避免 silent errors | 对应退化 B“解析器白名单只认旧 schema → 静默全 null”；支持对非空 plan 解析全空给显式告警/适配；边界：社区工程案例，非本仓根因证据 |

**外部锚点对方案的共同指向**：

1. **先看截断信号再解析**（S-1/S-2/S-5）：`finish_reason=length`/`truncated=true` 不是正常结果，尤其思考模型可能 `content` 为空。
2. **预算必须显式且对思考模型留足**（S-2/S-3/S-4/S-6）：不能用全局默认 4096 覆盖需要 thinking 的 JSON 任务；必要时独立预算/关闭思考（后者受 provider 限制）。
3. **有界重试 + 显式失败/可见降级，而非静默默认值**（S-5/S-7/S-8/S-9/S-10）：校验失败/空响应应重试，耗尽后必须显式；不能“返回 DONE 模板”当健康。
4. **schema drift 要显式适配/告警，不靠隐式 null**（S-10/S-12）：解析器遇到非空但无法匹配的 plan 不应静默输出全 null；迁移要保留旧 schema 兼容。

### 3.4 空白点总结

1. **Stage 11 输出预算空白**：`resource_planning` 在 ML/HEP 提示词表均缺 `max_tokens`；调用层没有 Stage 11 的最低预算保护。
2. **截断感知与恢复空白**：`LLMResponse` 已有 `truncated/finish_reason`，`_execute_resource_planning` 完全未读；`_chat_with_prompt.retries` 只处理异常，不能检测“200 OK 但输出截断/空 JSON”。
3. **降级可见性空白**：模板回退仅写 `_meta.source` + WARNING，Stage 11 无门禁、`StageResult` 仍 DONE；下游/汇总看不到退化原因、尝试次数、截断读数；`_meta` 也未区分“无 LLM 的确定性模式”和“LLM 失败后的降级”。
4. **指标期望 schema 适配空白**：`parse_metric_expectation` 停留在旧单数 schema，未适配 Stage 09 当前 `metric_definition/metrics/controls/baselines/proposed_methods/ablations`；P-348 只修了 Stage 12 消费链，未修写盘侧解析。
5. **方向/基线声明空白**：当前 Stage 09 schema/prompt 无方向声明，`resolve_contract_direction` 会回退 `minimize`；`precision` 语义为 higher-is-better，存在方向相反风险。该缺口独立于解析器白名单，需契约层决策。
6. **测试空白**：既有 Stage 11 测试固化“缺 tasks → 模板 + DONE”，不覆盖截断/空响应/预算/降级标记；metric expectation 测试只覆盖旧 schema；prompt `max_tokens` 测试不覆盖 `resource_planning`。

## 4. 综合分析

### 4.1 两处退化的关系

两处退化在同一 stage-11 目录同时出现，但**相互独立**：

- 退化 A 发生在 `_execute_resource_planning` 的 `chat → parse → template fallback` 链，触发条件依赖模型（思考模型）+ 默认预算（4096）+ 未检查截断；换非思考模型或更大默认预算时可能不复现。
- 退化 B 发生在更早的 `write_metric_expectation` 纯解析步骤（[L82](../../researchclaw/pipeline/stage_impls/_execution.py#L82)），只依赖 Stage 09 plan 的 schema；即使 Stage 11 没有 LLM 调用也会发生。这解释了为什么 Stage 11 既“pass”又“期望全空”。
- Stage 11 之所以看起来“正常”，是三层原因叠加：模板回退被定义为 DONE（G-3）、Stage 11 无门禁（[contracts.py L110-L116](../../researchclaw/pipeline/contracts.py#L110-L116)）、`metric_expectation` 全 null 没有告警（G-4）。因此修复必须同时覆盖**输入预算/截断恢复**和**可见性/schema 适配**，否则只改其中一项仍会留下静默退化。

### 4.2 备选方案对比（供后续 T1/设计裁决，本批不落实现）

**退化 A（资源规划截断静默降级）**

| 方案 | 覆盖度 | 代价 / 风险 | 当前判定 |
|---|---|---|---|
| 保持现状（4096 默认 + 模板静默回退 DONE） | 不改代码 | 思考模型持续截断；`schedule.json` 失真；日志/产物无法被机器检测；偏离“零静默”原则 | **拒绝** |
| 只把全局 `LLMConfig.max_tokens` 默认从 4096 提到 8192/16384 | 覆盖 Stage 11 等缺省阶段 | 影响所有未声明 `max_tokens` 的阶段/费用/时延/测试与 provider 上限语义；爆炸半径大；未解决截断检测与静默回退 | **拒绝作为本批方案**；可另立全局预算审计批（U-3） |
| 只给 `resource_planning` 提示词加 `max_tokens=8192` | 降低截断概率 | 思考模型仍可能耗尽 8192；无重试/可见降级；无法捕获截断 | **必要但不充分**（作为 S-1） |
| **S-1 + S-2 + S-3**：提示词显式预算（8192）+ Stage 11 最低预算保护 + 截断/解析失败有界重试（升级 16384，最多 1 次）+ 模板回退机器可读降级标记/ERROR 日志；保留 DONE 还是 fail-closed 留 U-1 | 覆盖预算、截断、恢复与可观测；对非思考/思考模型均生效；不扩大全局默认影响面 | 需要新增 Stage 11 局部 loop/常量与测试；重试增加最坏时延/费用（可通过既有预算/超时约束）；模板回退仍在（但显式标记） | **推荐基线方案**（具体阈值/是否 fail 待 U-1 裁决） |
| 调用层强制 `max_completion_tokens` 或关闭 thinking（`enable_thinking=false`/`reasoning_effort=none`） | 可能直接避免思考耗尽 | OpenAI-compatible 层/模型/部署差异大；`_chat_with_prompt` 当前不暴露 extra_body；关闭思考可能降低规划质量；无法覆盖其他思考模型/部署 | **仅作补充选项**，不作唯一保证（U-1/U-3 讨论） |
| 仅用 `_chat_with_prompt(retries=N)` 重试 | 不改调用结构 | 现 `retries` 只捕获异常；返回 200+truncated/空内容不会重试；且重试仍用 4096 可能重复截断 | **不足**；需 Stage 11 专用截断检测与预算升级 |
| 用 `json_repair`/partial JSON 修复或续写 | 对“截断在 JSON 尾部”有效 | thinking 耗尽时 `content` 为空，无可修复文本；新依赖；修复可能补出不存在的 tasks/字段，掩盖真实失败 | **拒绝作为主方案**；未来若发现“部分 JSON 保留”场景可单独立项（U-4） |
| 将模板回退改为无条件 Stage 11 FAILED | 最强 fail-closed | Stage 11 的 `schedule` 在 sandbox 模式不被 Stage 12 使用；在已耗时的 run 末段仅因 schedule 截断而失败可能代价过高；既有 `TestResourcePlanningFallback` 语义需改 | **与 S-3 的“显式降级 + 可选严格模式”比较**；是否默认 fail 留 U-1，不作单边结论 |

**退化 B（`metric_expectation` 全 null）**

| 方案 | 覆盖度 | 代价 / 风险 | 当前判定 |
|---|---|---|---|
| 保持现状，完全依赖 Stage 12 的 `metric_source > plan > expectation > config` 前置档 | 本轮 `metric` 被遮蔽 | `expected_conditions` 永远 null（条件数检查失效）；expectation 产物失去意义；未来前置档缺失即暴露；方向仍缺声明 | **不足 / 拒绝** |
| **S-4 当前 schema 适配**：保留旧键优先；`metric` 复用 `plan_metric()` 口径（`metrics` 列表首个非占位符），缺 `metrics` 时回退 `metric_definition.name`；`expected_conditions` 用 `baselines ∪ proposed_methods ∪ ablations` 去重计数（支持 dict `name/condition_ref`）；`direction` 仅读新 schema 明确键（`metric_definition.direction/higher_is_better`），不猜测；无判据保持 null 并告警 | 修复 `metric`/`expected_conditions`；旧 schema 零回归；对非空但全空 plan 有告警；开关关闭恢复现状 | 需明确 `metric_definition.name` vs `metrics[0]` 优先级（U-2）；需定义并集去重与异常条目的处理；不引入依赖 | **推荐基线方案**（S-4） |
| 删除递归白名单，改为严格 schema 校验并在不匹配时失败 | 最强显式性 | 破坏大量历史/嵌套旧 schema 兼容与既有测试；可能把真实 run 卡在 Stage 11；超出本批必要范围 | **拒绝在本批做**；可加告警作为过渡（S-4 内） |
| 改 Stage 09 prompt/schema 强制输出旧单数键（`primary_metric` 等） | 直观 | 与当前 B-42/Stage 10 蓝图契约不一致；旧 plan 不兼容；无法覆盖现网/已生成 plan；Prompt 仅口头约束（S-10） | **拒绝作为唯一方案**；方向声明可另立 U-2 |
| 修改 Stage 09/Stage 10 契约把方向写进 blueprint 顶层 | 可解方向回退 | 影响 Stage 10 蓝图 schema/提示词/校验与既有 C-20 产物格式；范围超过 Stage 11 退化修复 | **单列 U-2 后续批次**，不在本批轻改 |
| 按指标名启发式推断方向（如 `precision/F1 → maximize`） | 表面补齐方向 | 名称与方向无可靠映射；容易误判自定义指标，违背零猜测原则 | **拒绝** |
| 复用 `identifiability.plan_conditions` 直接计数 expected_conditions | 与 Stage 10 条件口径一致 | `plan_conditions` 返回含重复原始列表；引入 `metric_contract → identifiability` 依赖（P-348 强调单向边界） | **可选依赖/实现细节**：S-4 用本地去重纯函数；是否抽共享 helper 列入 U-3 |

### 4.3 对后续设计的输入（已落 [DESIGN.md](./DESIGN.md)）

- 将修复拆为可独立回退的小单元：**S-1 提示词预算**、**S-2 截断感知+有界恢复**、**S-3 降级标记与日志**、**S-4 指标期望 schema 适配**；不批量修改其他阶段、不改全局默认预算、不引入新依赖。
- 保留现有错误码/Stage 11 DONE 语义为默认，把“是否 fail-closed / 严格模式”作为 U-1 显式裁决，不静默扩大行为变化。
- `parse_metric_expectation` 修复必须以旧 schema 测试零回归为前提，并对“非空 plan 解析全空”给出可见告警；`metric` 口径与 `plan_metric()` 对齐，`metric_definition.name` vs `metrics[0]` 歧义与方向声明缺口登记为 U-2。
- 所有新增行为都可被单测验证：截断/空内容重试与预算升级、开关关闭恢复旧行为、降级 `_meta` 字段、旧/新 schema 解析与全 null 告警。

## 5. 幻觉抑制审查

### 5.1 内部 E1 与外部锚点核验表

| 声明 / 事实 | 证据 |
|---|---|
| Stage 11 `verdict=pass/status=done/exit_class=ok/decision=proceed/gates=[]`，耗时 59.765 s、tokens=21278 | C 站 `~/arc-runs/p397-onsite-stage11/stage-11/stage_verdict.json`、`decision.json`、`stage_health.json`、`p397-stage11.log` |
| 唯一 Stage 11 LLM 调用 `prompt_tokens=839, completion_tokens=4096, max_tokens=4096, finish_reason=length, truncated=true, elapsed_sec=59.696` | C 站 run 级 `llm_calls.jsonl` 最后一行（`run_id="p397-onsite-stage11"`, `stage="RESOURCE_PLANNING"`）；`stage-11/llm_calls.jsonl` `response_sha256` 非空 |
| 日志确认空 tasks 回退模板 | C 站 `p397-stage11.log` 17:08:09,340 WARNING 行；`stage-11/schedule.json` `_meta.source="template"`、2 任务 `baseline`/`proposed` |
| `metric_expectation.json` 五键全 null；本地重放一致 | C 站 `stage-11/metric_expectation.json`；本地 Python 调用 `parse_metric_expectation` 于只读复制的 `stage-09/exp_plan.yaml`（§3.2.3） |
| 现场 plan 使用 `metric_definition/metrics/controls/baselines/proposed_methods/ablations`，无旧白名单键 | C 站 `stage-09/exp_plan.yaml` 全文；`parse_metric_expectation` 白名单见 [metric_contract.py L264-L337](../../researchclaw/pipeline/metric_contract.py#L264-L337)；本地重放输出 |
| `plan_metric(exp_plan)="precision"`，现场 `stage-10/metric_source.json` 的 metric/plan_metric/blueprint_metric 均为 `precision` | 本地重放；C 站 `stage-10/metric_source.json`；上游 `architecture_spec.yaml` 顶层 `metric: precision` |
| 条件并集 8 条 = 现场 results 8 条件 | 本地重放统计（8 unique）；C 站 `stage-10/experiment/results.json.conditions` 8 键 |
| `resource_planning` 提示词在 ml.py/hep.py 均无 `max_tokens`；manager 返回 None；client 默认 4096 | 本仓 [ml.py L864-L873](../../researchclaw/prompts/ml.py#L864-L873)、[hep.py L862-L877](../../researchclaw/prompts/hep.py#L862-L877)、[manager.py L260](../../researchclaw/prompts/manager.py#L260)、[client.py L86](../../researchclaw/llm/client.py#L86)、[L413](../../researchclaw/llm/client.py#L413) |
| `_execute_resource_planning` 不读 `truncated/finish_reason`，解析失败默认 `{}` 并模板 DONE | 本仓 [_execution.py L88-L143](../../researchclaw/pipeline/stage_impls/_execution.py#L88-L143)、[_helpers.py L547-L615](../../researchclaw/pipeline/_helpers.py#L547-L615)、[L897-L910](../../researchclaw/pipeline/_helpers.py#L897-L910) |
| Stage 11 契约无门禁；既有测试接受模板 DONE；metric expectation 测试只覆盖旧 schema | [contracts.py L110-L116](../../researchclaw/pipeline/contracts.py#L110-L116)、[test_rc_executor.py L1530-L1551](../../tests/test_rc_executor.py#L1530-L1551)、[test_rc_prompts.py L150-L154](../../tests/test_rc_prompts.py#L150-L154)、[test_metric_contract.py L193-L223](../../tests/test_metric_contract.py#L193-L223) |
| 历史 `cost_log` 4 条 `RESOURCE_PLANNING` 汇总 = 21278 | C 站 `cost_log.jsonl` 第 40/1871/2065/2378 行：5211+5587+5545+4935=21278；其中 12-03/12-11 两条 completion=4096（仅历史线索，不作根因结论） |
| 外部锚点 S-1..S-12 真实可核验 | 2026-12-20 通过 WebSearch/WebFetch 打开或检索核验：S-1 Microsoft Learn JSON mode 全文（含 `finish_reason=length`/partial JSON 段落）；S-2 QwenCloud API 参考 `max_tokens`/`max_completion_tokens` 段；S-3 vLLM Reasoning Outputs 页；S-4 Qwen Quickstart；S-5 DEV.to 全文；S-6 Anthropic 扩展思考文档；S-7 Instructor validation 页；S-8 PydanticAI retries 页；S-9 LangChain structured output 页；S-10 arXiv 摘要页；S-11 PyPI json-repair 页；S-12 DEV.to 全文 |

### 5.2 技术声明核验

| 声明 | 证据 |
|---|---|
| 退化 A 与退化 B 是独立问题 | 代码路径：`write_metric_expectation`（L82）在 LLM 调用前执行且仅读 `exp_plan.yaml`；`schedule` 截断发生在 L88-L143；本地重放显示即使不看 LLM call，expectation 也全 null |
| 退化 A 的直接触发是预算硬上限而非 JSON schema 不支持 | 现场 `json_mode=True` 的请求返回了 HTTP 成功（`status="ok"` 的 llm_calls 记录、`finish_reason="length"`、`truncated=true`），若为 schema/400 不会以 `length` 结束；`keys: []` 表明解析落到默认 `{}`；`completion_tokens=4096=max_tokens` |
| 模板回退不影响本轮 Stage 12 sandbox 任务的执行 | `_execute_experiment_run` 仅在 `mode=="simulated"` 分支使用 `schedule_text`（[L465](../../researchclaw/pipeline/stage_impls/_execution.py#L465)、[L838-L843](../../researchclaw/pipeline/stage_impls/_execution.py#L838-L843)）；现场 `experiment.mode=sandbox`；但仍列为 G-8 范围校准与 U-1 输入 |
| 方向回退问题并非仅由退化 B 解析器造成 | 现场 plan/blueprint 均无方向声明（`higher_is_better`/`direction`/`metric_direction` 未出现；只有 `controls.*.expected_direction`）；即使扩展 expectation 解析器，`direction` 仍会是 null；该部分归因于 Stage 09 schema/prompt 缺口（G-6/U-2） |
| 本批无生产代码/测试/门禁改动 | 仅新增本 feature `RESEARCH.md` + `DESIGN.md`、P-398 PROGRESS 行、P-398 session 与派生视图（CONSOLE/REPO_STATS）；未改 `researchclaw/`、`tests/`、`scripts/spec/` 门禁脚本 |

### 5.3 局限与待修正项

- **未实跑 Stage 12**：本轮 run `--to-stage 11` 停止；退化 B 对 Stage 12 的 metric 解析/方向回退/条件数检查影响为静态分析（基于代码行号与现场输入），需后续 T1 或 C 站 Stage 12 复验验证。
- **原始响应正文未存**：现场只保留 `response_sha256` 与 token 指标，无法逐字展示截断内容；UNCLOSED `<think>` 剥离为空的链路是代码与读数一致推断，不是逐字证据。
- **复制 run 的已知噪声**：`run_mandate.json` 属于 `g7-baseline-p346`、`cost_log.jsonl` 含历史 run 行；因此 `stage_verdict.tokens=21278` 跨 run 汇总，不作为本轮实际 token 消耗；本轮以 run 级 `llm_calls.jsonl` 的 4935 为准。
- **历史截断线索未回溯旧 run 产物**：2026-12-03/12-11 两条 `completion_tokens=4096` 只是线索，未检查对应旧 run 的 `schedule.json._meta`，不写入根因结论。
- **模型名称/服务端行为未核验**：`halogen-qwen3.8-flash-next` 为现场部署模型名；本批未访问模型服务端文档核对 `max_tokens` 的 provider 具体语义（QwenCloud 通用文档 S-2 只能说明该类语义存在且推荐 `max_completion_tokens`）；修复方案因此不依赖某个 provider 的 `max_tokens` 语义，而依赖显式预算 + 截断信号 + 可观测降级。
- **外部锚点边界**：S-5/S-12 为社区实测/工程文章，S-10 为外部论文；仅用于修复方案取舍与失败模式对照，不用于证明本仓现场根因；本仓现场根因由 §3.1/§3.2 内部 E1 闭合。

## 6. 对后续设计的输入与未决项

### 6.1 候选边界（已在 [DESIGN.md](./DESIGN.md) 细化）

- **B-1 输出预算声明与最低保护**：为 ML/HEP 的 `resource_planning` 显式声明 `max_tokens`（建议 8192，与邻近阶段一致），并在 Stage 11 调用层保留最低预算保护，避免未来提示词再次缺省回落到 4096。
- **B-2 截断/空响应检测与有界恢复**：读取 `resp.truncated`/`resp.finish_reason` 与解析/`tasks` 校验结果；失败后在 Stage 11 内做有界升级重试（例如最多 1 次到 16384），不把 `_chat_with_prompt` 的通用重试语义改成全局行为。
- **B-3 降级可见化**：对“LLM 被调用但最终回退模板”写 ERROR 日志并在 `schedule.json._meta` 记录 `degraded/fallback_reason/attempts/max_tokens_tried/finish_reason/truncated/completion_tokens`；区分 `llm=None` 的模板模式；是否让 Stage 11 FAILED/新增门禁列为 U-1 待裁决。
- **B-4 指标期望 schema 适配**：保留旧键优先与 5 键输出结构；按 `plan_metric()` 口径补 `metric`（`metrics` 首个非占位符，缺则 `metric_definition.name`）；按 `baselines ∪ proposed_methods ∪ ablations` 去重补 `expected_conditions`；方向仅读明确声明；非空 plan 解析全 null 时告警；开关关闭恢复现状。
- **B-5 方向/基线契约缺口**：当前 Stage 09 schema/prompt 无方向声明，需在后续批次决定是否给 `metric_definition` 增加 `higher_is_better`/`direction`（U-2），不在本批猜测或轻改 Stage 09/10 契约。

### 6.2 未决项（U-1..U-4）

| 编号 | 未决问题 | 后续实施前需裁决 |
|---|---|---|
| U-1 | 非恢复截断/解析失败后的默认行为：保留模板回退但显式降级（仍 DONE），还是直接 Stage 11 FAILED/进入 pause/retry？是否接受 `RESOURCE_PLANNING` 增加 gate？ | 现场 `experiment.mode=sandbox` 下 schedule 不驱动 Stage 12 执行，但 `simulated` 模式会消费模板任务；需权衡“不因 advisory schedule 截断误伤昂贵 run”与“零静默/fail-closed”。当前 DESIGN 建议默认：保留 DONE + 显式降级标记 + ERROR 日志，并保留后续严格模式扩展点 |
| U-2 | `metric_definition.name`（现场 “hierarchical drift detection F1”）与 `metrics[0]`/`plan_metric()`（现场 “precision”）何者为主指标？方向声明（`higher_is_better`/`direction`）应落入 Stage 09 `metric_definition` 还是 Stage 10 blueprint？ | 需要 Stage 09/10 契约 owner 裁决；本批建议 `parse_metric_expectation.metric` 复用 `plan_metric()` 口径保持与 Stage 10/12 一致，且不改 Stage 09/10 prompt/schema；方向缺口另立批次（避免本批扩大 schema 改动面） |
| U-3 | 邻近提示词阶段同样缺 `max_tokens` 是否批量修补？是否抽共享条件并集 helper（`metric_contract` 是否可依赖 `identifiability.plan_conditions`）？ | 批量改 prompt 会改变多个阶段预算/费用/时延，需在全量评估后另立批次；条件并集在本批 S-4 先用本地去重纯函数，保持 `metric_contract` 单向边界，后续可评估抽公共 helper |
| U-4 | 截断恢复是否需要 continuation/partial JSON 修复？重试预算阈值 8192→16384 是否足够？是否需要按模型 thinking 能力动态配置预算或关闭思考？ | 本轮现场仅观察到 thinking 耗尽导致空/不可解析；先验证 S-1+S-2 在 C 站复验是否恢复模型 schedule；若 16384 仍截断，再按新证据评估 continuation/thinking budget/extra_body 选项，不提前引入 `json_repair` 或全局模型特判 |

### 6.3 U-1..U-4 决策锚点补充（P-399 调研，2026-12-20）

> **范围**：只读调研 + 决策建议，**零代码/零测试/零门禁改动**；不修改 P-398 已实施 T1 代码与 C 站旧 run。本小节补的是“未决项裁决所需的外部/社区案例锚点”，不替契约 owner 落决定；最终裁决记录在 [DESIGN.md](./DESIGN.md) §10（建议）与后续裁决批。

#### 6.3.1 P-399 方法与降级链

| 通道 | 实际动作 | 结果 |
|---|---|---|
| C 站 P-398 T1 复验产物（只读复用，不新增远端写入） | 读 [CHECKLIST.md](./CHECKLIST.md) §7 / [IMPLEMENTATION.md](./IMPLEMENTATION.md) §7 的 `p398-onsite-stage11`、`p398-onsite-stage12` 读数 | 命中：Stage 11 8192 截断（completion=8192/length/truncated/120.9 s）→ 16384 成功（completion=10082/stop/truncated=false/135.8 s），`schedule._meta.source=model/degraded=false/attempts=2`、27 任务；`metric_expectation=precision/8/null`；Stage 12 `metric_contract` pass，方向 fallback `minimize` |
| 本仓只读审计 | 提示词表预算缺口（ML/HEP/biology 三域）、Stage 11 默认终态与 Stage 12 消费边界、condition helper 双实现、LLM client `extra_body`/`max_completion_tokens` 支持面 | 命中：三域各 20 阶段、9 阶段缺 `max_tokens`（`topic_init`/`problem_decompose`/`search_strategy`/`literature_collect`/`literature_screen`/`knowledge_extract`/`hypothesis_gen`/`research_decision`/`quality_gate`）；`_execute_resource_planning` 仍无条件 DONE（[_execution.py L296-L301](../../researchclaw/pipeline/stage_impls/_execution.py#L296-L301)）；`plan_conditions` [identifiability.py L477-L494](../../researchclaw/pipeline/identifiability.py#L477-L494) 与 `_condition_identity` [metric_contract.py L277-L287](../../researchclaw/pipeline/metric_contract.py#L277-L287) 语义相近但分属两模块；`LLMClient.chat` 支持 `extra_body`（[client.py L336/L350/L369](../../researchclaw/llm/client.py#L336)）但 `_chat_with_prompt`/`LLMConfig` 未暴露 |
| 外部检索（WebSearch + WebFetch） | 检索社区/官方案例：优雅降级 vs fail-closed/可见降级、指标主口径与方向契约、prompt 预算治理与抽象边界、思考模型预算/thinking 配置 | 新增 20 条锚点 **S-13..S-32**（T1 官方/文档 10 条 + T2 社区/工程案例 10 条；§6.3.2）；WebFetch 抓取全文 14 条，其余为检索摘要级核验 |
| StackExchange MCP | 尝试检索 graceful degradation / reasoning empty content 社区问答 | **降级未取证**：`mcp_stackexchange_search_questions` 返回 `total=0 / quota_remaining=-1`（连续 3 次）；按要求记降级，不以 0 命中推断“无案例”，改用上述 T2 社区/工程案例 |

#### 6.3.2 新增外部/社区锚点（S-13..S-32）

| 编号 | 等级 | 来源 | 关键事实（核验摘要） | 映射到 U-1..U-4 |
|---|---|---|---|---|
| S-13 | T1 官方文档 | [Microsoft Learn: Application and infrastructure resiliency](https://learn.microsoft.com/en-us/training/modules/microservices-resiliency-aspnet-core/2-application-infrastructure-resiliency) | 设计弹性应用常在 fail fast 与 graceful degradation 间选择；云原生微服务因部分失败常见，推荐 graceful degradation 保持有限能力，failing fast 会把单服务故障扩散为级联故障 | **U-1**：非致命/部分失败优先降级而非全局失败；安全/关键控制仍需 fail-closed，按影响面选择 |
| S-14 | T2 社区指南（安全实践） | [Pomerium: Design access control during failure](https://www.pomerium.com/learn/guides/access-control-during-failure) | 按被保护 action 选择 fail-closed / cached / degraded / fail-open / break-glass；为每个非正常状态定义边界；明确要求“Announce the active mode to operators. Prevent silent fallback.” | **U-1**：支持“显式降级模式 + 主动宣告 + 禁止静默回退”；边界：安全访问场景，映射到 pipeline 需按产物关键性分级 |
| S-15 | T2 社区实测 | [luke.geek.nz: When Your AI Agent Lies: Silent LLM Fallbacks](https://luke.geek.nz/azure/silent-llm-fallback/)（2026-07-29） | 模板回退成为唯一路径却无错误/告警、dashboard 正常；建议在 config boundary 做合法性校验（启动时失败）、每次 fallback 独立计数并按 rate 告警、记录 token usage 并对零 token 告警；“monitored fallback is resilience. An unmonitored one is just a way to be confidently wrong.” | **U-1/U-3**：支持 `_meta.degraded`/ERROR 留痕与配置边界校验；边界：本仓以产物+日志实现，未新增监控/计数基础设施 |
| S-16 | T2 社区工程文章 | [szymonpaluch.com: Silent failures: when your AI agent pretends everything is OK](https://szymonpaluch.com/blog/posts/silent-failures-agentic-systems)（2026，updated 2026-09-17） | 静默 retry/fallback 返回 200 但质量下降；每个 retry/fallback 必须有可计数 trace（次数、步骤、error code、从哪到哪），按趋势告警而非单次 page；引用 Datadog State of AI Engineering 2026 约 1/3 LLM span 错误为被静默重试的限流 | **U-1**：支持 `_meta.attempts/degraded/fallback_reason` + ERROR 作为“可计数留痕”；边界：未接趋势监控，属后续观测增强 |
| S-17 | T1 官方文档 | [scikit-learn: make_scorer](https://scikit-learn.org/stable/modules/generated/sklearn.metrics.make_scorer.html) + [User Guide 3.4.3.2](https://scikit-learn.org/stable/modules/model_evaluation.html) | `greater_is_better` 与 scorer/metric 定义同处声明（默认 True；loss 函数须显式 False 并由 scorer 反号）；User Guide 指出 `_error`/`_loss`/`_deviance` 为低者更好；方向与指标定义绑定，而非调用侧猜测 | **U-2**：direction 应与指标定义同处声明；边界：本仓需在 Stage 09 schema 显式承载并版本化 |
| S-18 | T1 官方文档 | [Optuna: optuna.study.create_study](https://optuna.readthedocs.io/en/stable/reference/generated/optuna.study.create_study.html) | `direction`/`directions` 为显式参数，只接受 `minimize`/`maximize`（非法值 `ValueError`）；多目标用 `directions` 序列；`direction` 与 `directions` 不能同时给；都不给时默认 `minimize` | **U-2**：方向是优化/评测目标契约的一部分，未声明会静默默认 minimize（与现场同构）；支持显式声明 + 非法值校验 |
| S-19 | T2 官方工程博客 | [Databricks: From Data to Dialogue（Genie Spaces best practices）](https://www.databricks.com/blog/data-dialogue-best-practices-guide-building-high-performing-genie-spaces) | 把共享业务逻辑/指标定义编码在一处（metric views），所有查询继承同一 approved logic，消除歧义，形成 single source of truth | **U-2**：支持主指标定义由单一 owner 声明、下游继承而不互相改写；边界：数据平台指标视图，非本仓契约 |
| S-20 | T2 社区讨论 | [Kaggle Discussion 270295: Tabular Playground Series Sep 2021](https://www.kaggle.com/competitions/tabular-playground-series-sep-2021/discussion/270295) | 讨论 Optuna direction 必须与 objective/指标匹配：accuracy/AUC `maximize`，logloss/MSE `minimize`；方向错配常因复用不同 objective 代码后忘记改 direction | **U-2**：方向/指标错配的社区反例；支持显式声明 + 校验而非隐式默认 |
| S-21 | T1 官方文档 | [Pydantic Settings: Validation of default values](https://docs.pydantic.dev/latest/concepts/pydantic_settings/#validation-of-default-values) | `BaseSettings` 默认会校验字段默认值（`validate_default` 默认真），非法默认值在实例化时即抛 `ValidationError`；可显式关闭 | **U-3**：提示词/配置表可做启动/测试期 schema 校验，缺失或非法 `max_tokens` 在边界失败；本仓等价实现为参数化 pytest 契约测试 |
| S-22 | T1 开源文档 | [Promptfoo: CI/CD Integration](https://www.promptfoo.dev/docs/integrations/ci-cd/) + [Test Case Configuration](https://www.promptfoo.dev/docs/configuration/test-cases/) | 在 CI 中运行 prompt 断言与质量门禁，部署前捕获 prompt 变更回归；配置 YAML + assertions 可形式化检查每个 prompt | **U-3**：支持为全部提示词阶段加预算/配置断言测试；边界：不引入新依赖/不改 CI，先落仓内 pytest |
| S-23 | T1 官方文档 | [OpenAI Help Center: Controlling the length of OpenAI model responses](https://help.openai.com/en/articles/5072518-controlling-the-length-of-openai-model-responses) | 输出上限是 cap 而非目标，没有“最低 token”设置；推理模型应使用 `max_completion_tokens`、旧/非推理模型可用 `max_tokens`；可按 verbosity/reasoning.effort 调；倒推需按模型/用途设上限 | **U-3/U-4**：输出预算需按 stage/用途显式配置，不能用单一默认覆盖所有场景；推理模型需为 thinking+answer 留空间 |
| S-24 | T2 社区实践 | [Kent C. Dodds: AHA Programming](https://kentcdodds.com/blog/aha-programming)（2020-06-22） | 提出 AHA（Avoid Hasty Abstractions），引用 Sandi Metz “prefer duplication over the wrong abstraction”；在用例清晰前保留重复，避免过早抽象 | **U-3**：支持暂不跨层抽共享 condition helper，保留本地纯函数并加语义等价测试 |
| S-25 | T2 社区实践 | [Sandi Metz: The Wrong Abstraction](https://www.sandimetz.com/blog/2016/1/20/the-wrong-abstraction)（2016-01-20） | 错误抽象会不断加参数/条件分支并制造耦合；复制往往比错误抽象便宜；等在更多调用方出现后再重新抽取 | **U-3**：同上；触发抽取条件=出现第三个调用方或规则漂移 |
| S-26 | T1 官方文档 | [QwenCloud: Thinking](https://docs.qwencloud.com/developer-guides/text-generation/thinking) | hybrid 模型可按请求用 `enable_thinking` 开关；Qwen3.8-Flash 为 hybrid 且默认思考开启；开启思考时 `max_tokens` 合法范围 `[1, 32768]`（越界 400）；建议用 `max_completion_tokens` 限制“思考+答案”总输出；`thinking_budget` 限制思考 token（Qwen3.8 支持；`qwen3.8-max` 不可与 `reasoning_effort` 同传）；不需要推理时关闭思考可大幅降输出 token/时延（文档 FAQ 称约 60%–75%） | **U-4**：现场 16384 在 provider 合法范围内；下一档上限 32768 可用；`thinking_budget`/`enable_thinking` 为 provider-specific 备选，不作默认 |
| S-27 | T2 社区实测 | [Sonexlabs: Empty replies from reasoning models in voice agents: thinking tokens eat your max_tokens](https://www.sonexlabs.com/blog/reasoning-model-empty-response-voice-agent)（2026-10-24） | `finish_reason=length` 且 content 空几乎总是预算被隐藏推理耗尽；应先查 `finish_reason` 与 reasoning token usage；提高 cap 给答案留空间；实时场景可关闭思考 | **U-4**：与 C 站 8192 截断同构；支持升档与记录 `completion_tokens`；边界：语音 agent 场景，关闭思考属场景权衡 |
| S-28 | T2 社区指南 | [CloudGPU: Why is the reply empty when I call a thinking model through an OpenAI-compatible API?](https://cloudgpu.app/guides/why-is-the-reply-empty-from-a-thinking-model)（updated 2026-11-02） | 空 content + `finish_reason=length` 常因 reasoning 吃光 `max_tokens`；建议提高 `max_tokens`（或取消上限后重试并确认 `finish_reason=stop`）；reasoning tokens 计入 `completion_tokens`；文中引用 goose #11142、vLLM #52640、LM Studio #1990 同类 issue | **U-4**：支持 8192→16384 有界升级并以 `finish_reason`/`completion_tokens` 观察；不采纳“取消上限”（本仓需显式成本边界） |
| S-29 | T2 社区实测 | [Steve Scargall: Is Thinking Mode Affecting Your Agentic Workflows?](https://stevescargall.com/blog/2026/05/is-thinking-mode-affecting-your-agentic-workflows/)（2026-05-07） | thinking 开启且 `max_tokens` 过小时会返回空/部分内容并 `finish_reason=length`；应按该次调用是否开启 thinking 设 `max_tokens`；应在 agent/proxy 层控制而非只靠 server 默认；本地 agent 可在 server 默认关闭 thinking | **U-4**：支持“预算按调用/模型能力”原则；其“默认关思考”只作可选策略，规划质量场景不默认采用；不全局改 server 默认 |
| S-30 | T1 官方文档 | [AWS Well-Architected Reliability Pillar REL05-BP01: Implement graceful degradation to transform applicable hard dependencies into soft dependencies](https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/rel_mitigate_interaction_failure_graceful_degradation.html) | 组件在依赖不可用时仍应维持核心功能；按 failure mode 交付最关键能力，失败操作应记录 succeeded/failed/why；失败路径须更简单且经过测试；同时明确“Generally, fallback strategies should be avoided” | **U-1**：支持非核心/非致命路径的可见降级（A）与失败日志化，但反对把回退当正常主路径；关键消费方/核心功能应 fail-closed 或严格模式（C/B），与 D-399-1 的 A 默认+C 严格开关一致 |
| S-31 | T1 官方文档 | [Microsoft Foundry: Azure OpenAI reasoning models — Control costs](https://learn.microsoft.com/en-us/azure/ai-foundry/openai/how-to/reasoning) | reasoning tokens 按输出 token 计费；`max_output_tokens`（Responses API）或 `max_completion_tokens`（Chat Completions API）上限同时覆盖 reasoning tokens、可见输出 token 与 formatting tokens；即使可见答案很短，思考更久成本更高 | **U-4/U-3**：跨 provider 官方证据表明输出预算包含隐藏思考，不能只按可见答案估预算；支持按调用/stage 显式设上限并为 thinking+answer 留足空间（D-399-4 基线及 D-399-3） |
| S-32 | T1 官方文档 | [Microsoft Foundry: Work with chat completion models — finish_reason](https://learn.microsoft.com/en-us/azure/ai-foundry/openai/how-to/chatgpt) | 每个响应含 `finish_reason`：`stop` 表示完整输出；`length` 表示因 `max_tokens` 参数或 token 上限导致输出不完整；`content_filter` 表示内容过滤省略；建议将 `max_tokens` 设为略高的值以避免提前停止 | **U-4/U-1**：跨 provider 官方语义确认 `length` 是“不完整/不可当成功解析”的信号；支持先检查 `finish_reason` 再解析、耗尽时显式降级或升档，而非静默回退 |

**新增锚点对 U-1..U-4 的共同指向**：

1. **U-1**：降级本身不是错，**静默**才是错（S-14/S-15/S-16）；非致命产物优先 graceful degradation（S-13），官方可靠性最佳实践（S-30）也强调仅对适用的非核心依赖降级、失败操作必须日志化且回退路径需更简单/经过测试；同时必须显式宣告模式、可计数留痕并保留按 action 选择 fail-closed 的能力（S-14）。本仓 T1 的 `_meta.degraded`/ERROR 只是最小可见化，严格模式属“按场景可配置”而非全局默认。
2. **U-2**：主指标与方向应**由单一 owner 显式声明并与指标定义同处**（S-17/S-18/S-19）；未声明会静默默认（Optuna minimize 与现场 Stage 12 minimize 同构），社区错配案例（S-20）证明“复用代码忘改 direction”是真实故障模式；`metric_definition.name` 是描述名而非结果键，不宜作主口径。
3. **U-3**：提示词/配置应在边界做 schema 校验（S-21）并在 CI/测试中逐项断言（S-22），输出上限按 stage 配置（S-23）；helper 抽取遵循 AHA/避免错误抽象（S-24/S-25），当前两个消费方语义不完全相同，先用等价测试锁定，不急于跨层耦合。
4. **U-4**：现场证据 + 官方/社区案例一致指向“thinking 与 answer 共享输出预算，先查 `finish_reason`/token usage，再给足预算”（S-2/S-3/S-6/S-26/S-27/S-28/S-29/S-31/S-32）；S-31 明确 `max_completion_tokens`/`max_output_tokens` 同时计入 reasoning 与可见输出，S-32 明确 `finish_reason=length` 为不完整输出；16384 已成功且离 provider 上限 32768 仍有空间。在未出现新截断前不引入 continuation/partial JSON 或默认关闭思考；provider 级 `thinking_budget`/`enable_thinking` 需要配置通道与质量评估，列为下一档备选。

#### 6.3.3 U-1..U-4 建议摘要（详版见 DESIGN §10）

| 未决项 | P-399 建议（不替代 owner 裁决） | 触发/后续 |
|---|---|---|
| **U-1** | 默认保持 A（可见 DONE + `_meta.degraded` + ERROR，不新增 gate）；预留严格模式开关（仅当 Stage 12 `simulated` 消费模板或 owner 要求零模板时启用 fail-closed/pause）；不选默认 B | 若后续审计要求零模板/C 站 simulated 路径启用 → 另立批次加 `RESOURCE_PLANNING_STRICT` 行为+测试 |
| **U-2** | 主指标与方向由 **Stage 09 `metric_definition` 单一 owner 显式声明**（建议字段：`primary_metric` 必须是 `metrics` 成员 + `higher_is_better`/方向，可选 baseline/canary）；Stage 10 blueprint 原样继承，Stage 11/12 只消费；`metric_definition.name` 保持描述名，不作主指标；现有 S-4 `plan_metric()` 兼容逻辑保留 | 需 Stage 09/10 契约 owner 批准；另立契约批次，含 schema 版本/兼容旧 plan 测试与 blueprint 透传校验 |
| **U-3** | 提示词预算批量治理另立批次：三域各 20 阶段中 9 阶段缺 `max_tokens`，逐项按输出规模/推理需求定预算并加全表参数化契约测试（禁改全局默认）；condition helper 暂保持本地纯函数+新增语义等价测试，不抽跨层共享，待第三个调用方/规则漂移再抽中性模块 | 提示词预算批；helper 等价测试批（可与 U-2 契约批合并） |
| **U-4** | 保留 8192→16384 默认基线（现场 16384 成功，completion=10082，余量 6302）；不引入 continuation/json_repair、默认关闭思考；下一档备选 32768（provider 上限内）或 provider `thinking_budget`/`enable_thinking`（经 `extra_body` 能力开关，需另接入 `_chat_with_prompt`/config）；若出现 partial JSON 非空截断再评估 continuation；后续采集 `reasoning_tokens` 供观测 | 若复验再出现 16384 截断或新模型截断 → P1 升档 32768 或 provider 能力配置批次 |

#### 6.3.4 D-399-1..4 证据充分性复核（2026-12-20 补充）

| 决策 | 支撑锚点 | 内部事实 | 充分性结论与补强 |
|---|---|---|---|
| **D-399-1** | S-13/S-14/S-15/S-16/**S-30** + 既有 S-5/S-10 | 现场 sandbox 下 schedule 不被 Stage 12 消费；模拟模式消费模板；T1 已有 `_meta.degraded`/ERROR | **充分**：原 4 条覆盖 graceful degradation、按 action 选模式、silent fallback 计数告警；补 S-30 官方架构最佳实践（仅非核心依赖降级、失败操作日志化、回退路径需简化测试、fallback 一般应避免）支撑 A 默认 + C 严格开关 |
| **D-399-2** | S-17/S-18/S-19/S-20 + 既有 S-10/S-12 | 现场 `metric_definition.name` vs `metrics[0]` 冲突 + 无方向声明 | **充分**：已有方向同处声明、显式 direction、指标单一事实源与方向错配反例；无新增锚点必要 |
| **D-399-3** | S-21/S-22/S-23/S-24/S-25 + S-15/**S-31** | 三域各 9/20 阶段缺 `max_tokens`；helper 双实现；`_duplicate_helper_groups` 盲区 | **充分**：覆盖配置边界校验、CI prompt 断言、按用途预算、AHA/避免错误抽象；S-31 旁证输出预算包含思考且须显式配置 |
| **D-399-4** | S-26/S-27/S-28/S-29/**S-31/S-32** + 既有 S-2/S-3/S-6 | C 站 8192 截断→16384 成功（余量 6302）；QwenCloud 上限 32768；client 支持 extra_body | **充分**：原 4 条含 provider 官方文档与社区实测；补 S-31/S-32 跨 provider 官方证据（reasoning tokens 计入输出上限；`finish_reason=length` 为不完整输出） |

**复核结论**：D-399-1..4 在补充后均有 ≥4 条外部/社区锚点（至少 1 条 T1 官方 + 1 条 T2 社区/工程）并叠加内部 E1 事实；未发现仍需外部检索才能裁决的缺口，剩余分歧属契约 owner 的产品/契约取舍（U-1 严格模式默认值、U-2 schema 字段命名/归属、U-3 批次排序、U-4 触发阈值）。

## 7. 结论

1. **退化 A 根因**：`resource_planning` 两套提示词缺 `max_tokens` → `PromptManager` 返回 None → `LLMClient` 默认 4096；现场思考模型把 4096 输出预算耗尽在 reasoning（`finish_reason=length`, `truncated=true`, completion=4096, 59.696 s），经 `strip_thinking_tags` 后内容为空/不可解析，`_safe_json_loads` 返回 `{}`，`_execute_resource_planning` 不检查截断信号、静默回退 2 任务模板并返回 DONE；Stage 11 无门禁，故 verdict 仍 pass。**非 P-397 回归**（P-397 未改该路径；`cost_log` 12-03/12-11 同模型同 stage 已见 completion=4096 线索）。
2. **退化 B 根因**：`parse_metric_expectation` 仅识别旧单数/嵌套键（`primary_metric/metric_direction/baseline.../conditions`），与现场 Stage 09 当前 schema（`metric_definition/metrics/controls/baselines/proposed_methods/ablations`）不匹配，导致 `metric_expectation.json` 五键全 null。P-348 R-3/E-8 已识别该结构因但只修 Stage 12 四档解析链；Metric 主路径本轮被 `metric_source.json`/`plan_metric()`（`precision`）遮蔽，但 `expected_conditions`（本应 8，与现场 results 8 一致）与兜底价值丢失；方向回退 `minimize` 另有 Stage 09 无方向声明的独立缺口。
3. **社区/框架案例结论**：S-1/S-2/S-3/S-4/S-5/S-6 一致表明思考模型下 `finish_reason=length`/空 `content` 是已知失败模式，必须先检查截断信号并留足预算；S-7/S-8/S-9/S-10/S-12 支持有界验证重试、把约束落到 schema/代码校验、避免静默默认值；S-11 的 partial JSON 修复不能恢复空 `content` 且需新依赖，拒绝作为主方案。
4. **修复方案输入**：[DESIGN.md](./DESIGN.md) 推荐 S-1（提示词预算 8192）+ S-2（截断检测 + 有界升级重试）+ S-3（显式降级标记/日志，fail-closed 留 U-1）+ S-4（指标期望当前 schema 适配，保留旧键兼容，方向不猜测，U-2 后续契约）。T3 调研/设计批未修改生产代码；同批 T1 已按设计落地 S-1..S-4 与 15 个新测试/断言（见 [IMPLEMENTATION.md](./IMPLEMENTATION.md) §4、[CHECKLIST.md](./CHECKLIST.md) §1 与 §7 C 站复验），**未 commit/push**。
5. **U-1..U-4 决策锚点补充（P-399）**：在 T1 C 站复验事实（Stage 11 8192 截断→16384 成功、Stage 12 pass；metric_expectation precision/8/null）与仓内审计（三域各 9 阶段缺 `max_tokens`、helper 双实现、`extra_body` 能力面）之上，新增 20 条外部/社区锚点 S-13..S-32（T1 官方 10 + T2 社区/工程 10；含证据复核补强 S-30..S-32；StackExchange MCP 返回 total=0/quota=-1 记降级未取证），形成 U-1..U-4 建议：U-1 默认可见降级 + 预留严格开关；U-2 主指标/方向由 Stage 09 `metric_definition` 单一 owner 显式声明；U-3 提示词预算另立批全表治理、condition helper 暂保留本地+等价测试；U-4 保留 8192→16384（provider 上限 32768，不引入 continuation/json_repair/默认关思考）。详版与触发条件见 §6.3 与 [DESIGN.md](./DESIGN.md) §10；本批仍不替 owner 裁决、零代码/零门禁。


### 6.3.5 P-400 实施期代码核验（U-2，2026-12-20）

在 owner 签核 D-399-2/A2/A6 后，对 Stage 09/10/11/12 传播链做实现期复核（内部 E1）：

- **现状根因**：Stage 09 三域 `experiment_design` 提示词与 strict retry 未要求 `metric_definition` 的主指标/方向；`plan_metric()` 仅取 `metrics` 首项；`parse_metric_expectation()` 原实现用全局 `walk()`，会捕获任意嵌套键且不支持 `metric_definition.primary_metric` 权威语义；`_plan_direction()` 不读 `metric_definition`；Stage 12 `resolve_contract_metric()` 依赖 `metric_source > plan_metric > expectation > config` 四档。
- **实现结论（本批 P-400）**：Stage 09 三域与 strict retry 明确要求 `primary_metric`（必须与 `metrics` 精确匹配）+ `direction`（`maximize|minimize`）+ 可选 `baseline`/`canary`；新增 `validate_metric_definition()` 硬校验非法/矛盾声明并让 Stage 09 PAUSED（`E_METRIC_CONTRACT_INVALID`），缺失字段保持 legacy 兼容；`plan_metric()` 优先权威 `primary_metric` 且非法不回退；Stage 11 parser 改用限定 scope 并支持 `metric_definition.baseline/canary/direction` 显式覆盖；`_plan_direction()` 优先读 `metric_definition`；Stage 12 四档顺序保持不变但通过更新后的 `plan_metric()`/`_plan_direction()` 自动消费新声明。
- **未实施边界**：U-1 严格模式 C、U-3 9 阶段预算批、U-4 32768/thinking 配置仍按触发条件/后续批次；condition helper 等价测试在本批随代码合入，暂不抽中性模块。
- **待现场项**：本轮完成本地单元/回归与门禁验证；C 站 Stage 11/12 现场复验未在本批自动触发（作为可选的下一轮现场验证项，验证重点：`metric_expectation.json` 方向不再为 null、Stage 12 `metric_declaration.json` 不再 `config_fallback`/`direction_declaration_missing=warn`、`metric_condition_count` 对比分支不误报）。

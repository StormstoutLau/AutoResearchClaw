---
id: arc-stage10-entry-completion-repair-DESIGN
type: design
version: 1.1
status: draft
date: 2026-12-18
depends: [arc-stage10-entry-completion-repair-RESEARCH, arc-stage10-contract-guards-DESIGN, arc-stage10-contract-guards-IMPLEMENTATION, arc-stage10-repair-surface-guards-DESIGN, arc-stage10-syntax-recovery-DESIGN]
upstream: arc-stage10-entry-completion-repair-RESEARCH
---

# 设计：Stage 10 生成期入口完整性早检与深修截断定向降级

> **Feature**: arc-stage10-entry-completion-repair（P-394 立项批，T3 / Layer-0；S1 缺陷型；本批只出调研与设计草案，零生产代码 / 零门禁；后续 T1 小范围机制更新）
> **创建日期**: 2026-12-18
> **状态**: draft（Step 3-4 设计草案，待 T1 实施）
> **Spec 步骤**: Step 3-4（设计）
> **基于调研**: [RESEARCH.md](./RESEARCH.md)
> **修订**: v1.1（2026-12-18，补充外部案例锚点对照 §2.3，并将 S-1..S-13 回链到 §5/§8；S-1/S-2 机制设计、回退常量与测试清单不变）

---

## 1. 设计目标

把 C-17 现场暴露的「`data.py` 二次生成语义截断在 `get_dataset` 函数体（无 `return`）→ 生成期 compile/契约/`file_smoke` 全放行 → 约 49 分钟后才被 P-262 deep quality 发现 → 项目级 repair 一次请求 5 文件/7 critical 过大截断 → P-375 拒收整回复后 `if not repaired: break` 无降级 → `entry_contract` 硬失败」链路，收敛为两个可独立回退的小范围机制单元：

| 单元 | 一句话 | 主要落点 |
|---|---|---|
| **S-1 生成期入口完整性早检与单文件定向修复** | Phase 2 单文件写入前复用 P-262 `check_entry_completeness`；命中时只重写该文件一次并严格验收，避免 49 分钟后才发现 | `code_agent.py` Phase 2 单文件验收、`codegen_diag["entry_completeness"]` |
| **S-2 deep repair 截断后定向单文件降级** | 项目级 repair 回复被 P-375 判截断/无效时不立即 `break`，按入口完整性优先提取出问题文件，逐个做单文件定向修复（经现有事务预验） | `_code_generation.py` deep repair 循环、`repair_trace.jsonl` `deep_repair_targeted`、目标提取/优先级 helper |

**非目标**：不改 `exit_codes.py`/`RETRYABLE_EXIT_CLASSES`/`gate_registry`/pre-commit/CI；不改 P-262 `check_entry_completeness` 判据与 `entry_contract` 终局门；不改 P-375 截断回复整回复拒绝语义；不改 P-384 事务预验/no_progress/回归判定与 `NoProgressTracker`；不改 P-386/P-387/P-388/P-389/P-391/P-393 既有语义；不全局增加 deep repair 轮数或模型输出上限；不从截断回复中合并部分文件；不自动 AST 改写生成代码；不增加第三方依赖。

## 2. 设计依据

### 2.1 调研发现到设计决策

| 调研发现（RESEARCH） | 设计决策 | 依据 |
|---|---|---|
| G-1 P-262 `check_entry_completeness` 只在阶段尾 deep quality（L4160/L4338）与终局门（L5117）调用，Phase 2 单文件生成不调用 | **S-1**：Phase 2 单文件在 compile/契约检查后、`file_smoke` 与 `generated_files[file_name] = code` 前调用 `check_entry_completeness({file_name: code})`；命中时做至多 `ENTRY_COMPLETENESS_REPAIR_ROUNDS=1` 轮单文件定向修复；失败保留原文件并记 diag | RESEARCH §3.1.1/§3.1.2 G-1；[code_agent.py L2791-L3202](../../researchclaw/pipeline/code_agent.py#L2791-L3202)、[integration_probe.py L167-L202](../../researchclaw/pipeline/integration_probe.py#L167-L202) |
| G-2 第二次 data.py 响应 `finish_reason` 非 `length`，截断门未拦截；`ast.parse`/`compile` 对停在注释中的文件成功；符号契约只查存在/签名 | **S-1** 用 P-262 的 return 存在性判据识别语义截断，在生成期发现；不改变 `_chat_with_ladder` 截断定义，不改 `_extract_single_file_code` | RESEARCH §3.1.2 G-2；[code_agent.py L2800-L2837](../../researchclaw/pipeline/code_agent.py#L2800-L2837)、[L3324-L3367](../../researchclaw/pipeline/code_agent.py#L3324-L3367) |
| G-3 P-386/P-387 语法恢复仅 compile 失败触发；P-388 `file_smoke` observe 只 import/符号 | **S-1** 补在 file_smoke 前的语义完整性边界；syntax repair 与 file_smoke 既有逻辑不变 | RESEARCH §3.1.2 G-3；[code_agent.py L2982-L3174](../../researchclaw/pipeline/code_agent.py#L2982-L3174) |
| G-4 项目级 repair 一次 5 文件/7 critical（prompt 71,304 chars），首次+续写仍截断（29,646 chars）；P-375 整回复拒绝；`if not repaired: break` 结束 2 轮循环 | **S-2**：`project_repair` 返回 `repaired == {}` 且开关开启时，提取目标文件按优先级做单文件定向修复；保留 P-375 整回复拒绝与现有 2 轮深修预算；逐候选走 `snapshot_round`/`evaluate_round`/`granted_write_files`；写 `deep_repair_targeted` trace | RESEARCH §3.1.1/§3.1.2 G-4；[_code_generation.py L4180-L4377](../../researchclaw/pipeline/stage_impls/_code_generation.py#L4180-L4377)、[L585-L611](../../researchclaw/pipeline/stage_impls/_code_generation.py#L585-L611)、[L868-L891](../../researchclaw/pipeline/stage_impls/_code_generation.py#L868-L891) |
| G-5 `_DEEP_CRITICAL_KEYWORDS` 将 P-262 `has no return` 与 `_Dummy`、monitors copy-paste 等品质问题同归 critical；无 issue→文件映射/优先级/上限 | **S-2** 增加确定性目标提取：先解析 `[file.py]`/`has no return` 命中的入口完整性文件，再按 issue 顺序取其他文件，去重并封顶 `PROJECT_REPAIR_TARGETED_MAX_FILES=2`；未解析到已知文件时维持 legacy `break` | RESEARCH §3.1.1/§3.1.2 G-5；[_code_generation.py L2405-L2422](../../researchclaw/pipeline/stage_impls/_code_generation.py#L2405-L2422) |
| G-6 probe 未运行，P-393 S-2/S-3 未现场执行；S-1 已现场生效并回退完整蓝图 | 两个单元均独立回退常量，不触碰 P-393 `BLUEPRINT_DETAIL_GUARD_ENABLED`/`DATA_ENTRY_CANONICAL_GUARD_ENABLED`/`PROBE_REPAIR_RESILIENCE_ENABLED`；T1 后继续 C 站现场复验，期望越过 `entry_contract` 后由探测/修复路径继续暴露真实问题 | RESEARCH §3.1.1/§3.1.2 G-6/G-7；[P-393 CHECKLIST](../arc-stage10-contract-guards/CHECKLIST.md) §9 |

### 2.2 相关 ADR / 既有约束

| 约束 | 内容 | 对本设计的影响 |
|---|---|---|
| ADR-0010（吸收三问） | 放哪层 / 激活条件 / 未激活副作用=0 | 两单元均属 Layer-1 Stage 10 运行时；后续 T1 实施；每个单元独立常量关闭后完全恢复到基线（无额外 LLM 调用/无新 trace/无新 diag） |
| P-262 入口完整性 | `check_entry_completeness` 只查 data entry 前缀+后缀函数是否含 return；终局 `entry_contract` 硬失败 | S-1 直接复用判据与失败文案；不修改终局门；修复失败不引入新异常/退出类，保持原终局裁决 |
| P-375 截断拒绝 | 多文件 repair 截断/续写仍截断时整回复拒绝，避免部分文件覆盖 | S-2 保持整回复拒绝，不抢救截断项目级回复的部分文件；S-1 定向修复同样拒绝截断回复 |
| P-384 候选事务 | `snapshot_round`、`validate_stage10_candidate`、`evaluate_round`、`NoProgressTracker` | S-2 每个定向候选沿用同一事务、预验与回滚；不改 no_progress/regression 判据 |
| P-386/P-387 语法恢复 | Phase 2 先 future hoist/语法定向修复，仍失败 `ModuleExtractionError(syntax_error)` | S-1 放在 syntax 检查与契约修复之后；不改变 syntax_error 早失败路径 |
| P-388 截断阶梯/ smoke | `_chat_with_ladder` 只在 `truncated` 时升级；`file_smoke` observe 仅 import/符号 | S-1 不改截断定义与 smoke；在 smoke 前用 P-262 补语义完整性边界 |
| P-393 回退常量 | 三分段蓝图/数据入口/probe 修复护栏默认 True | 本设计不改三个常量与相关语义；C-17 证明 S-1 正常工作 |
| 零新增依赖/不改门禁与退出码 | 既有红线 | 仅使用 stdlib `ast`/`re`/`compile` 与仓内模块；不改退出码/门禁/CI/pre-commit |

### 2.3 外部案例锚点对照（v1.1 补充，详见 RESEARCH §3.2）

> 锚点编号、原文事实与证据边界见 [RESEARCH.md §3.2](./RESEARCH.md) 与 §5.1；均为外部一般性基准/助手实践，不替代 C-17 内部 E1，也不作为对本仓实现效果的保证。

| 外部锚点 | 支持的设计点 | 本设计映射与不照搬边界 |
|---|---|---|
| S-1 Anthropic stop reasons；S-2 Microsoft Learn `finish_reason`；S-13 VS 社区 Copilot 行中截断案例 | API 仅在 `max_tokens`/`length` 等显式信号下标记截断；`finish_reason=stop` 不保证内容语义完整，编码助手也会出现半截代码 | **S-1** 在 Phase 2 单文件写入前复用 P-262 `check_entry_completeness`，不把“未报 `length`”当完整；不改变 `_chat_with_ladder` 截断定义 |
| S-3 Aider Token limits | 一次改动涉及大量代码、要求模型返回全部改动时易触及输出上限；官方建议每次请求更小改动、拆小源文件 | **S-2** 在项目级多文件 reply 截断/无效时收敛到单文件定向修复（≤2 目标）；不做永久逐文件拆分，也不从截断回复中抢救部分文件 |
| S-4 SWE-agent ACI；S-5 Agentless；S-6 CodeMonkeys | 局部编辑/分层定位文件→函数/片段 + 编辑时 linter 丢弃无效编辑重试 + 补丁验证/执行反馈迭代 | **S-1** 单文件候选验收失败即拒绝并单文件重试；**S-2** 由 issue 确定性提取目标文件、按入口完整性优先，沿用 P-384 事务预验；不引入 LLM 定位代理/并行采样/额外轮数 |
| S-7 Self-Debugging；S-8 CRITIC；S-9 Is Self-Repair a Silver Bullet?；S-10 LLMs Cannot Self-Correct Yet | 具体外部反馈驱动的验证后修正有效；无外部反馈的内在自纠/纯提示自修收益有限甚至退化；修复收益受成本与反馈质量约束 | **S-1/S-2** 只以确定性 P-262/compile/契约/P-375/P-384 反馈触发有限修复（1 轮/≤2 目标/2 轮深修不变）；拒绝仅靠提示词让模型自查 return |
| S-11 LLM 生成代码 bug taxonomy；S-12 LlmFix | 语法通过≠功能/结构完整（taxonomy 含 Incomplete Syntax Structure 且语法 bug 占比最低）；规则静态分析适合窄错误类，其“截断冗余代码”用于评测清理 | **S-1** 复用 P-262 窄判据（data entry 是否有 return），不扩为通用语义合成；拒绝自动 AST 合成 return、拒绝静默删不完整函数，必须重发完整单文件并校验 |

## 3. 机制设计

### 3.1 S-1 生成期入口完整性早检与单文件定向修复

**位置**：`researchclaw/pipeline/code_agent.py` Phase 2 单文件路径（约 L3152 `_file_smoke_check` 之前、L3174 `generated_files[file_name] = code` 之前）；复用 `integration_probe.check_entry_completeness`（若引入循环导入则延迟 import 或抽到轻量共享模块，行为与文案不变）；诊断写入 `_write_codegen_diag_summary` 可选键 `entry_completeness`。

**常量与接口**：

```python
# code_agent.py
ENTRY_COMPLETENESS_GUARD_ENABLED = True
ENTRY_COMPLETENESS_REPAIR_ROUNDS = 1

# 复用 P-262（不新增判据）:
# check_entry_completeness({file_name: code}) -> list[str]
# 命中即表示该文件是 data entry 且无 return
```

**行为**：

1. 在语法/编译门与 `file_contract_violations` 定向修复均已通过后、调用 `_file_smoke_check` 前执行：
   - 若 `ENTRY_COMPLETENESS_GUARD_ENABLED` 为 False → 跳过，不增加调用/诊断，行为与基线一致。
   - 调用 `check_entry_completeness({file_name: code})`；为空则继续原流程（完整文件零额外开销）。
2. 命中时（只可能发生在 data entry 文件，如 `data.py`）：
   - 记录 `self._codegen_diag.setdefault("entry_completeness", []).append({...})`，字段 `file`、`detected`（P-262 文案）、`repair_attempted`、`repaired`、`budget_tokens`、`truncated`、`response_chars`；日志 warning（只记文件名/问题摘要，不落代码正文）。
   - 至多 `ENTRY_COMPLETENESS_REPAIR_ROUNDS=1` 轮定向修复：沿用单文件生成/语法修复的提示词上下文（`sp.system`/`sp.user` + 当前 `file_name` 源码或摘要），追加明确错误：`[data.py] data entry 'get_dataset' has no return statement — the file is likely truncated; get_dataset(...) must return a mapping with 'X' (2-D, T>=64 rows) and 'y_next' (length T)`；要求重发完整 `file_name`，保留所有声明符号/签名，`get_dataset` 必须以 `return {...}` 返回含 `'X'`/`'y_next'` 的 mapping。
   - 预算策略与 P-386 语法修复一致：先用本轮 `budget` 调用 `_chat`；若 `truncated` 且 `budget < 32768`，升 32768 重试一次（沿用现有 `_extra_kwargs`）；不改变 `_chat_with_ladder` 全局策略。
3. 修复候选验收（全部满足才接受）：
   - 响应未截断：`not getattr(resp2, "truncated", False)` 且 `finish_reason != "length"`（与 P-375 同规则）；
   - `_extract_single_file_code(resp2.content, file_name)` 非空；
   - `_syntax_error(code2, file_name) is None`（沿用 P-268 compile 边界）；
   - `file_contract_violations(blueprint, file_name, code2)` 为空（含 `synthesize_constant_defaults` 后复查）；
   - `check_entry_completeness({file_name: code2}) == []`。
   - 接受时：`code = code2`、`resp = resp2`；diag 更新 `repaired=true`；日志 `file_name: entry completeness restored after targeted repair`。随后继续既有 `_file_smoke_check`/写入流程。
   - 拒绝时：不覆盖 `code`；若还有轮次则继续；轮次用尽后 diag `repaired=false`、保留原 code 继续既有流程（**不 raise 新异常、不改退出类**）；P-262 终局 `entry_contract` 仍会在未修复时以原 `hard_contract` 失败，保持单一终局裁决。
4. **回退**：`ENTRY_COMPLETENESS_GUARD_ENABLED=False` 时不调用 `check_entry_completeness`、不增加 LLM 调用、不写 `entry_completeness` diag；行为与 P-388/P-393 基线完全一致。

**不变式**：

- 完整入口文件零额外 LLM 调用；只有 `check_entry_completeness` 命中的文件才修复。
- 只修复当前 `file_name` 本身，不跨文件、不改契约/蓝图/其他模块。
- 截断、语法无效、契约回归或仍缺 `return` 的候选绝不覆盖正确路径；不接受部分文件。
- 不修改 `_file_smoke_check`、`check_entry_completeness` 判据、`entry_contract` 门与退出类。

### 3.2 S-2 deep repair 项目级回复截断后的定向单文件降级

**位置**：`researchclaw/pipeline/stage_impls/_code_generation.py` deep repair 循环（约 L4180-L4377），特别是 `_extract_mergeable_repair_files` 返回空后的分支 L4274-L4275；诊断写 `repair_trace.jsonl`（既有 `repair_trace.record`）。目标提取/优先级 helper 可与 `_critical_deep` 邻近放置。

**常量与接口**：

```python
# _code_generation.py
PROJECT_REPAIR_FALLBACK_ENABLED = True
PROJECT_REPAIR_TARGETED_MAX_FILES = 2

# 纯 helper（建议）:
def _deep_repair_target_files(
    issues: list[str], files: dict[str, str],
) -> list[str]: ...
# 返回顺序: 入口完整性致命文件优先 -> 其他 [file.py] issue 文件 -> 去重 -> 仅已知文件 -> [:MAX_FILES]

def _deep_repair_targeted_prompt(
    target: str, issues: list[str], source: str,
) -> str: ...
```

**行为**：

1. 触发条件：deep repair 某轮调用 `_extract_mergeable_repair_files` 后 `repaired` 为空（`project_repair` trace 已照原样记录 `reason=truncated|no_valid_file`），且 `PROJECT_REPAIR_FALLBACK_ENABLED` 为 True。若开关为 False，完全保持现有 `if not repaired: break`（无额外调用/无新 trace）。
2. 目标提取 `_deep_repair_target_files(_issues, files)`：
   - 从每个 issue 前缀 `[filename.py]`（以及 message 中出现的已知文件 basename）解析目标文件，仅保留 `files` 中存在的 `.py`；
   - 优先级：① 命中 P-262 入口完整性（issue 含 `has no return` 或来自 `[data.py]` 类数据入口文案）的文件排最前；② 其余按 `_issues` 顺序；
   - 去重并截断到 `PROJECT_REPAIR_TARGETED_MAX_FILES=2`；解析不到任何已知文件时返回 `[]`，维持 legacy `break`。
3. 对每个 target 顺序执行（每个 target 独立一次修复尝试，不合并项目级截断回复）：
   - 构造单文件 prompt：只含 target 文件源码（`CodeAgent._format_files({target: files[target]}, keep_full={target}, budget=80000)` 或等价摘要，避免其他 4 文件进入上下文）；只列与 target 相关的 issue（入口完整性文案优先）；沿用阶段级 `repair_prompt` 的规则（保留声明符号/签名、完整文件、`filename:xxx.py` 格式），要求返回**完整**的 `target`；不请求其他文件。
   - 调用 `_request_repair_response(llm, _pm.system("code_generation"), prompt, max_tokens=max(16384, int(_code_max_tokens)))`（P-300 续写策略不变；若仍截断，P-375 规则拒绝）。
   - 候选提取/验收：
     1. `_repair_reply_is_truncated(resp)` 为 True → 拒绝（`reason=truncated`），不写盘；
     2. `_extract_mergeable_repair_files(resp.content, {target}, resp)` 为空 → 拒绝（`reason=no_valid_file/invalid_python`）；
     3. 若 target 是入口完整性 issue 文件：要求 `check_entry_completeness({target: candidate}) == []`（`reason=completeness_failed`）；并对所有 target 做 `compile()`/`_is_parseable` 与 `file_contract_violations(blueprint_for_symbols, target, candidate)` 检查（`reason=contract_regression/invalid_python`）；
     4. 事务预验（复用 P-384）：`_deep_round = snapshot_round(files, validate_stage10_candidate(files, blueprint_for_symbols, metric, exp_dir=exp_dir), round_no=_round)`；`_candidate_files = {**files, target: candidate}`；`_after = validate_stage10_candidate(_candidate_files, blueprint_for_symbols, metric, exp_dir=exp_dir)`；`evaluate_round(_deep_round, _candidate_files, _after)` 判定回归/无进展；拒绝则 `files = _deep_round.restore()`、记录 `preflight_regression` 并不写盘；接受则 `files = _candidate_files` 并 `granted_write_files(stage_dir, exp_dir, files, attempt=_grant_attempt)`。
   - 无论接受/拒绝，追加 `repair_trace.jsonl` 行 `phase="deep_repair_targeted"`，字段：`attempt`（当前深修轮次 1..2）、`max_attempts=2`、`file=target`、`reason`（触发原因 `project_repair_truncated|project_repair_no_valid_file`，以及候选拒绝原因可在 `extra`/`error_summary`）、`accepted`（`[target]` 或 `[]`）、`rejected`（其余文件或 `[target]`）、`truncated`、`prompt_chars`、`response_chars`、`usage`（`finish_reason`/token 计数，不含代码正文）。
4. 循环与终止：
   - 目标循环结束后，若至少一个候选被接受：沿用既有 deep repair 的“重新计算 deep warnings / `_issues` / fixed / remaining / `_deep_no_progress.observe`”路径；若仍有 issue 且轮次允许（`for _round in range(1, 3)` 不变）则进入下一轮（上一轮已修复的 target 不再重复）；若所有 critical 消失则 `break`。
   - 若所有 target 均被拒或 `targets=[]`：维持原 `break`。
   - 保留 `_deep_no_progress`、`repair_stalled` trace、`fixed==0 and not _late_issues: break` 等既有终止条件；不增加深修总轮数。
5. **回退**：`PROJECT_REPAIR_FALLBACK_ENABLED=False` 时，`repaired={}` 后直接执行原 `break`，无目标提取、无定向调用、无 `deep_repair_targeted` trace；既有 `project_repair` trace 不变。

**不变式**：

- 项目级 repair 成功（`repaired` 非空）时 S-2 完全不触发，不改变原路径调用次数。
- 项目级回复被 P-375 整回复拒绝后，绝不从该回复中提取/合并部分文件；降级只使用新的、独立的单文件定向回复。
- 每个定向候选必须经过与现有 deep repair 相同的 preflight 事务与 `NoProgressTracker`；回归/无进展候选回滚，不写盘。
- 目标文件数上限 `PROJECT_REPAIR_TARGETED_MAX_FILES=2`、深修轮数仍为 2、P-300 续写策略与 P-375 截断判定不变；trace 只追加行，不破坏既有 `phase=project_repair` 读取方。
- 仅处理已知 `files` 内的文件，不创建蓝图外文件、不改文件名、不改退出类/门禁。

## 4. 接口 / 回退点（T1 实施对齐用）

```python
# S-1 code_agent.py
ENTRY_COMPLETENESS_GUARD_ENABLED = True
ENTRY_COMPLETENESS_REPAIR_ROUNDS = 1
# Phase 2 单文件:
#   issues = check_entry_completeness({file_name: code})
#   if issues and ENTRY_COMPLETENESS_GUARD_ENABLED:
#       diag entry_completeness = {file, detected, repair_attempted, repaired, ...}
#       for round in range(1, ENTRY_COMPLETENESS_REPAIR_ROUNDS + 1):
#           resp2 = _chat(... prompt with P-262 issue ...); maybe raise budget < 32768 -> 32768
#           code2 = _extract_single_file_code(resp2.content, file_name)
#           accept iff not truncated and syntax ok and contract ok
#                     and check_entry_completeness({file_name: code2}) == []
#       accepted -> code, resp = code2, resp2; else keep original code
#   continue _file_smoke_check / generated_files[file_name] = code
#   if not ENTRY_COMPLETENESS_GUARD_ENABLED: legacy (no extra call, no diag)

# S-2 _code_generation.py
PROJECT_REPAIR_FALLBACK_ENABLED = True
PROJECT_REPAIR_TARGETED_MAX_FILES = 2
# deep repair round:
#   repair_resp = _request_repair_response(...)
#   repaired = _extract_mergeable_repair_files(repair_resp.content, set(files), repair_resp)
#   _record_repair_trace(phase="project_repair", ... reason=truncated/merged/no_valid_file ...)
#   if not repaired:
#       if not PROJECT_REPAIR_FALLBACK_ENABLED: break  # legacy
#       targets = _deep_repair_target_files(_issues, files)[:PROJECT_REPAIR_TARGETED_MAX_FILES]
#       if not targets: break
#       for target in targets:
#           prompt = _deep_repair_targeted_prompt(target, target_issues, files[target])
#           resp = _request_repair_response(..., max_tokens=max(16384, _code_max_tokens))
#           candidate = _extract_mergeable_repair_files(resp.content, {target}, resp)[target]
#           validate truncated/compile/contract/completeness + preflight transaction
#           trace phase="deep_repair_targeted" (accepted/rejected/reason/truncated/chars/usage)
#       if no accepted: break
#       else: recompute deep warnings/_issues and continue existing round logic
```

**回退矩阵**：

| 常量 | 关闭后的行为 | 既有测试/语义 |
|---|---|---|
| `ENTRY_COMPLETENESS_GUARD_ENABLED=False` | Phase 2 不调用 `check_entry_completeness`；不增加 LLM 调用/不写 `entry_completeness` diag；仍由阶段尾 P-262 与 `entry_contract` 裁决 | P-262/P-386/P-387/P-388/P-393 既有测试通过 |
| `PROJECT_REPAIR_FALLBACK_ENABLED=False` | 项目级回复 `repaired={}` 后按原 `if not repaired: break` 退出；无 targeted 调用/无新 trace；P-375 整回复拒绝不变 | P-375/P-384/deep repair 既有测试通过 |

## 5. 被拒绝的替代方案（含代价）

1. **只改提示词要求 `get_dataset` 必须有 return**：模型已两次在函数体截断；提示词不能约束输出长度/截断位置；外部 S-8/S-9/S-10 也表明纯内在自纠/提示自纠收益有限甚至退化；拒绝。
2. **只把 P-262 检查提前并直接 fail-fast**：能更早失败但不修复文件，反而减少后续机制补救机会并可能提高失败率；本设计选择早检 + 单文件定向修复，修复失败仍由现有终局门裁决。
3. **从截断的项目级 repair 回复中抢救可解析文件**：截断点可能落在语法合法行，导致完整模块被部分覆盖（P-375 现场教训）；外部 S-3/S-12 的截断/清理实践也不支持把截断输出直接并回生产代码；拒绝。
4. **自动 AST 合成 `return {"X": ..., "y_next": ...}`**：伪造数据形状与语义，可能掩盖算法缺陷；外部 S-12 的规则静态修复仅限窄确定错误类（缩进/import/评测清理），S-11 说明语法通过不等于功能完整；拒绝。
5. **把项目级 deep repair 永久拆成逐文件修复**：改变正常路径行为/调用预算；外部 S-3 虽建议缩小改动，但不要求废弃正常项目级修复；仅在项目级回复不可用时降级。
6. **全局增大 deep repair 输出预算/轮数**：71k prompt 仍可能输出超限，且改变既有预算与耗时；外部 S-3 指出大改动易触输出上限应缩小范围，S-9 指出无限制修复成本收益有限；不解决多文件捆绑根因；拒绝。
7. **放宽 P-375 或 `entry_contract`/退出码**：触碰安全防线与红线；拒绝。

## 6. 不变式与验证口径

### 6.1 不变式

- S-1：完整入口文件零额外调用；命中时只修复当前单文件；候选须未截断+compile+契约+完整性复验；失败不覆盖/不新增异常；回退关闭恢复基线。
- S-2：仅在 `project_repair` 回复不可用时降级；不合并截断回复；每个候选走原有 preflight 事务与 no_progress；目标数/轮数/续写/截断规则不变；trace 追加行兼容旧读取方。
- 两个开关默认 True 且互不耦合；关闭任一不影响另一机制与 P-393 三个既有开关。

### 6.2 T1 红→绿测试清单（建议）

| 测试 | 红（现状失败） | 绿（实现后通过） |
|---|---|---|
| `test_single_file_truncated_data_entry_triggers_early_repair` | Phase 2 对无 return 的 `data.py` 不调用 `check_entry_completeness`、无定向修复，继续生成后续文件 | 生成 `data.py` 后立即触发 1 次单文件修复；完整回复被接受，`get_dataset` 有 return，diag `repaired=true`，后续文件生成前即已修复 |
| `test_single_file_entry_completeness_repair_rejects_truncated_reply` | — | 定向修复回复 `truncated/finish_reason=length` 时拒绝候选，保留原 code，diag `repaired=false`，不抛出旧路径外异常 |
| `test_single_file_entry_completeness_guard_rollback` | — | `ENTRY_COMPLETENESS_GUARD_ENABLED=False` 时无额外 LLM 调用、无 `entry_completeness` diag，行为与基线一致 |
| `test_deep_repair_project_truncated_falls_back_to_targeted_single_file` | `project_repair` 截断→P-375 拒绝→`repaired={}`→`break`，无定向调用，data.py 仍无 return | 截断后按优先级对 `data.py` 发起单文件 repair；完整候选通过预验写盘；trace 有 `project_repair`（truncated）与 `deep_repair_targeted`（accepted=[data.py]）；`get_dataset` 完整 |
| `test_deep_repair_targeted_priority_and_cap` | 无目标提取/优先级/上限 | 问题含 `[data.py] ... has no return`、`[models.py] ...`、`[monitors.py] ...` 时目标顺序 `data.py` 优先且最多 `PROJECT_REPAIR_TARGETED_MAX_FILES=2` 个 |
| `test_deep_repair_targeted_never_merges_truncated_project_reply` | — | 项目级截断回复中的片段不被写入；只有独立单文件完整回复可被接受 |
| `test_deep_repair_targeted_preflight_regression_rolls_back` | — | 定向候选引入 preflight 回归时 `evaluate_round` 拒绝、`files` 回滚、不写盘、trace 记录 rejected |
| `test_deep_repair_targeted_rollback_flag_restores_break` | — | `PROJECT_REPAIR_FALLBACK_ENABLED=False` 时截断后直接 `break`，无 targeted 调用/无新 trace，原行为保留 |

### 6.3 命令与门禁

后续 T1 实施时：新增/调整测试 + P-262/P-375/P-384/P-386/P-387/P-388/P-389/P-391/P-393 既有回归；全量 pytest 既有 6 项环境性失败基线不增；`step-gate`/`verify-anchor`/`step_enforce`/`console_gen --check`/`repo_stats --check` 等不变。本批（P-394）只跑文档/会话门禁与 `dc_validator`，不改代码/测试。

## 7. 与既有约束对账及建议实施顺序

| 约束 | 本设计对账 |
|---|---|
| 零新增第三方依赖 | S-1/S-2 仅 stdlib `ast`/`re`/`compile` 与仓内模块 |
| 不改退出码/门禁/CI | 不触 `exit_codes.py`/`RETRYABLE_EXIT_CLASSES`/`gate_registry`/pre-commit/CI |
| P-262 | 判据/文案/终局门不变；S-1 在 Phase 2 提前复用；修复失败不改变终局裁决 |
| P-375 | 整回复拒绝不变；S-1 定向候选与 S-2 定向单文件回复均拒绝截断；不合并截断项目回复 |
| P-384 | 事务预验/no_progress/回归判定与 `NoProgressTracker` 不变；S-2 候选沿用同一事务 |
| P-386/P-387 | 语法 hoist/repair、`ModuleExtractionError(syntax_error)` 与退出类不变；S-1 位于其后 |
| P-388 | 截断阶梯、`file_smoke` observe、`ladder_history` 不变；S-1 不改 smoke 判据 |
| P-393 | 三个既有回退常量/蓝图层/S-1 语义不变；本设计新增两个独立常量 |

**建议 T1 实施顺序**（后续批）：
1. **T1-a S-1**（Phase 2 `check_entry_completeness` 早检 + 1 轮单文件定向修复 + diag）→ 先钉死完整文件零调用与回退开关测试；
2. **T1-b S-2**（项目级截断后的目标提取/优先级 + 单文件定向降级 + 事务/trace）→ 保留 P-375/P-384 既有回归；
3. 全量目标回归与门禁自检后，再安排 C 站现场复验，预期不再因 `data.py` 缺 return 在 `entry_contract` 失败而能进入 probe/P-393 S-2/S-3 路径。

## 8. 未决项与回退（四元块摘要）

| 四元块 | 决策 | 判据 | 触发/落点 | 倾向 | 回退 |
|---|---|---|---|---|---|
| D-1 生成期入口完整性早检 | Phase 2 单文件写入前调用 P-262；命中做 1 轮单文件定向修复；候选未截断+compile+契约+完整性复验；失败保留原文件 | 完整文件零调用；缺 return 触发 1 次修复；截断候选不写；终局门裁决不变 | T1-a；`code_agent.py` Phase 2；E1 22:07–22:17 日志/23:06 P-262 检出；外部锚点 S-1/S-2/S-13、S-4/S-7/S-8/S-9/S-10、S-11/S-12（RESEARCH §3.2） | 早检 + 单文件修复，保留 P-262 终局门 | `ENTRY_COMPLETENESS_GUARD_ENABLED=False` |
| D-2 项目级 repair 截断降级 | `project_repair` 回复截断/无效（`repaired={}`）时，按入口完整性优先提取 ≤2 个文件，逐个单文件定向修复并走 P-384 事务；写 `deep_repair_targeted` trace | 正常项目级成功零额外调用；截断/无效才触发；候选拒绝截断/回归回滚；无目标或全失败按原 break | T1-b；`_code_generation.py` L4180-L4377；E1 23:06–23:16 prompt 71,304/响应 29,646 chars/truncated；外部锚点 S-3/S-5/S-6、S-4/S-7、S-12（RESEARCH §3.2） | 截断后定向降级、不合并部分文件 | `PROJECT_REPAIR_FALLBACK_ENABLED=False` |

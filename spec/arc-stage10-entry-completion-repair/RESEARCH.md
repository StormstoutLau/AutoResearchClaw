---
id: arc-stage10-entry-completion-repair-RESEARCH
type: design
version: 1.1
status: verified
date: 2026-12-18
depends: [arc-stage10-contract-guards-IMPLEMENTATION, arc-stage10-contract-guards-CHECKLIST, arc-stage10-syntax-recovery-DESIGN, arc-stage10-repair-surface-guards-DESIGN]
upstream: arc-stage10-contract-guards-CHECKLIST
---

# 调研：Stage 10 生成期入口完整性早检与深修截断定向降级——C-17 现场失败链根因与机制缺口

> **Feature**: arc-stage10-entry-completion-repair（P-394 立项批，T3 / Layer-0；S1 缺陷型；零生产代码 / 零门禁；后续 T1 小范围机制更新）
> **创建日期**: 2026-12-18
> **状态**: verified（Step 1-2 调研完成；机制设计草案见 [DESIGN.md](./DESIGN.md)；v1.1 补充外部案例锚点 S-1..S-13）
> **Spec 步骤**: Step 1-2（实施留后续 T1 批）
> **修订**: v1.1（2026-12-18，按用户要求补充外部案例锚点：§2 工具/档位/降级链、§3.2 外部案例锚点、§4.2 备选方案交叉验证、§5.1 核验表、§5.2 技术声明、§5.3 局限、§6 证据与 §7 结论回链；根因与 D-1/D-2 结论不变）

---

## 1. 调研目标

**核心问题**：

1. P-393 现场复验（`p393-onsite-stage10`，后续批 C-17）中，S-1 分段蓝图完整性护栏已真实触发并回退到完整蓝图，但 Stage 10 仍以 `exit_class=hard_contract` 失败于 `entry_contract`。**这条新失败链的直接根因、放大器与责任层分别是什么？**
2. 为何既有机制（P-262/P-300/P-375/P-384/P-386/P-387/P-388/P-389/P-391/P-393）没有覆盖以下两类问题：
   - 生成 `data.py` 的第二次响应（`finish_reason` 非 `length`）语义截断在 `get_dataset` 函数体中，文件语法合法、符号/签名契约通过、`file_smoke` 通过，直到 CodeAgent 结束后 ~49 分钟的 deep quality 才被 P-262 `check_entry_completeness` 发现；
   - deep quality 触发项目级 repair，一次请求 5 个文件共 7 个 critical issue（prompt 71,304 chars），首次响应截断后续写仍截断（合并 response 29,646 chars）；P-375 整回复拒绝后 deep repair 循环直接 `break`，2 轮预算只用 1 轮，无单文件定向降级，最终 `entry_contract` 硬门禁失败且探针从未运行。
3. 面向后续 T1 小范围机制更新，最小落点、回退开关、与既有 P-262/P-375/P-384/P-386/P-387/P-388/P-393 语义的兼容边界是什么？哪些只能靠局部补丁，哪些必须机制更新？

## 2. 调研方法

### 2.1 使用的工具

| 工具 | 用途 | 查询 / 对象 |
|------|------|------------|
| 仓内 Read / Grep / Python | 本仓单文件生成、截断阶梯、P-262 入口完整性、深修/项目级 repair、P-375 截断拒绝与 trace 的代码及单测审计（E1） | [code_agent.py](../../researchclaw/pipeline/code_agent.py)、[_code_generation.py](../../researchclaw/pipeline/stage_impls/_code_generation.py)、[integration_probe.py](../../researchclaw/pipeline/integration_probe.py)、[test_entry_completeness.py](../../tests/test_entry_completeness.py) |
| C 站只读取证（ssh + 只读脚本） | 读取 `p393-onsite-stage10` 的 `stage-10/` 产物、生成代码、蓝图、repair trace 与日志（E1）；只读取，不修改原 run 目录 | `stage_verdict.json`、`codegen_diag.json`、`alignment_report.json`、`repair_trace.jsonl`、`architecture_spec.yaml`、`experiment/data.py`、`p393-stage10.log` |
| 外部检索（2026-12-18 补充） | WebSearch / WebFetch 核验外部 API 截断文档、工程实践与论文锚点（T1 文档/论文 + 1 条 T2 社区案例），用于 S-1/S-2 设计取舍与替代方案反驳 | Anthropic stop reasons、Microsoft Learn chat completion `finish_reason`、Aider token limits、SWE-agent、Agentless、CodeMonkeys、Self-Debugging、CRITIC、Self-Repair、Cannot Self-Correct、LLM bug taxonomy、LlmFix、Visual Studio Developer Community #11166170（见 §3.2 与 §5.1） |

> 说明：C 站地址在文档中记作 `<C-STATION-HOST>`，不落私网 IP；本批只读取 C 站产物，未修改原 run 目录。

### 2.2 调研范围

- **时间范围**: 本仓 2026-12-18 的 P-393 现场产物（commit `738d7a0`）与当前代码基线
- **领域**: Stage 10 Phase 2 单文件生成验收、P-262 入口完整性检查接线点、deep quality 项目级 repair、P-375 截断回复拒绝与修复降级、repair trace/诊断
- **排除**: 模型质量/监测算法正确性；Stage 11–15；不改 P-393 S-1..S-3 设计结论；不改门禁/退出码/配置结构/第三方依赖

### 2.3 调研档位（S0 / S1 / S2）

- **档位**: **S1 缺陷型**（根因由现场 E1 产物与当前源码直接确定；v1.1 补充外部案例锚点作为设计取舍与替代方案对照，不把外部锚点当作 C-17 根因证据）
- **最小来源**: 内部 E1 ≥2 条；**实际**: C-17 现场只读证据（日志、stage_verdict、codegen_diag、repair_trace、alignment_report、生成 `data.py` 与蓝图）＋ 本仓源码锚点与既有 P-262/P-375 单测＋外部锚点 S-1..S-13（§3.2，全部经 WebSearch/WebFetch 核验）
- **豁免与补充说明**: 本批首版按 SPEC_PROCESS S1 缺陷型豁免外部检索（根因由现场 E1 与源码闭合验证）；v1.1 按用户要求补充外部案例锚点 13 条（T1 文档/论文 12 条 + T2 社区案例 1 条），用于交叉验证“API 截断信号不充分/多文件大改动易超输出预算/局部验证反馈与定向小步修复/静态规则边界”四类设计依据；不声称外部锚点直接证明本仓具体实现，根因与 D-1/D-2 结论不变。

### 2.4 降级链

| 目标通道 | 实际走到 | 结果 |
|---------|---------|------|
| C 站现场（ssh 只读） | 读取 `p393-onsite-stage10/stage-10` 产物、`repair_trace.jsonl`、`codegen_diag.json`、最终 `experiment/data.py` 与日志 | 命中（见 §3.1）；原 run 未改 |
| 本仓（Read/Grep） | 核对 Phase 2 单文件验收、`_chat_with_ladder`、`_critical_deep`/deep repair、`_extract_mergeable_repair_files`、`check_entry_completeness` 调用点与 `entry_contract` 门 | 全部命中（见 §3.2） |
| 外部检索（补充） | WebSearch / WebFetch 访问 API 官方文档、Aider troubleshooting、论文 arXiv abs/PDF/HTML 页面与 Visual Studio 社区案例；逐条记录 URL、关键事实与映射边界 | 命中（13 条，见 §3.2/§5.1）；无来源无法访问或与摘要不符的情况 |

### 2.5 标准工具复用检查（立项前置）

| 问题域 | 候选标准工具 | 接入成本 | 许可 / 离线约束 | 判定 |
|--------|-------------|---------|----------------|------|
| 入口完整性静态判据 | 现有 `check_entry_completeness`（[integration_probe.py](../../researchclaw/pipeline/integration_probe.py)，P-262） | 零 | 仓内已有、stdlib `ast` | **复用**；不重写判据，只新增 Phase 2 早检接线与单文件修复 |
| 单文件生成期修复 | 现有 syntax repair 模式（[code_agent.py](../../researchclaw/pipeline/code_agent.py) P-386）与 `file_contract_violations`/`synthesize_constant_defaults` | 低 | 仓内已有 | **复用**；新增 1 轮入口完整性定向修复与诊断 |
| 多文件 repair 截断拒绝 | 现有 `_extract_mergeable_repair_files`（[_code_generation.py](../../researchclaw/pipeline/stage_impls/_code_generation.py)，P-375）与 `_request_repair_response`（P-300） | 低 | 仓内已有 | **保持 P-375 整回复拒绝语义不变**；在其后增加定向单文件降级 |
| 候选事务预验 | 现有 `snapshot_round`/`validate_stage10_candidate`/`evaluate_round`/`granted_write_files`（[stage10_repair_transaction.py](../../researchclaw/pipeline/stage10_repair_transaction.py)） | 低 | 仓内已有 | **复用** P-384 式事务与 `NoProgressTracker`，不新增门禁判据 |
| 截断/预算策略 | 现有 `_chat_with_ladder` 与 P-375 `truncated`/`finish_reason=length` 判定 | 零 | 仓内已有 | **复用**；不全局改输出预算或轮数 |

## 3. 调研发现

### 3.1 内部 E1：C-17 现场失败链

#### 3.1.1 `p393-onsite-stage10` 关键读数（只读）

> 现场：`<C-STATION-HOST>`，部署树 `~/arc-p393-src`（commit `738d7a0` 的 `git archive` 包，无 `.git`），run `~/arc-runs/p393-onsite-stage10`，日志 `p393-stage10.log`（2026-12-18 21:37:08–23:16:58 CST，5989.8 s / 50.81M tokens）。基线对比：`p391-onsite-stage10` 7387.4 s 失败于 `probe_contract/dataset_shape`；`p389-onsite-stage10` 5462.2 s 失败于 `probe_contract/monitors`。

| 时间（CST）/ 产物 | 事件 / 读数 | 关键事实 |
|---|---|---|
| 21:37:08 → 22:06:44 | Phase 1 blueprint（1729.4 s） | 蓝图 32768 截断→65536 重试；compact 失败；segmented detail 批次 5/5 失败（`detail_retries=3`，失败原因 YAML 解析未引号类型注解）；`blueprint_segmentation_detail={"adopted":false,"files":5,"detail_retries":3,"detail_failures":[all5],"missing_files":[all5]}`；S-1 护栏日志 `Segmented blueprint details incomplete` 后 fail-closed，回退到此前 65536 已成功解析的完整蓝图（50,476 chars，5 文件均有 `classes/functions`；`data.py` 声明 `get_dataset`；`monitors.py` 9 类/16 函数） |
| 22:06:44 → 22:47 | Phase 2 逐文件生成（总 2465.7 s） | per_file：config 71.1 s / **data 568.8 s** / models 413.2 s / monitors 865.1 s / main 547.5 s；`file_smoke` 5/5 pass（data.py 0.073 s）；`module_failures` 无记录 |
| 生成 `data.py` | 22:07:56 开始；22:10:21 `data.py truncated (finish_reason=length) — retrying with 32768`；22:17:24 完成，日志/diag 记录 `203 lines, 0 classes`；`ladder_history`：`start=9000, rungs=[9000,32768,65536], budget=32768, truncated_count=1, calls=2` | 第二次响应未被标记 `truncated`（`finish_reason` 非 `length`）而通过截断门；最终落盘 `experiment/data.py` 3,818 字符 / 133 行、末尾无换行并停在 `get_dataset` 内注释；AST `get_dataset` 区间 L101-L131 **无 `return`**；`ast.parse`/`compile` 成功，`get_dataset` 签名符号契约通过 |
| 22:50:56 → 23:05:25 | CodeAgent 收尾 | 22:50:56 hard validation 1 CRITICAL `[models.py] Class '_Dummy' ... trivial subclass`，repair budget `no_progress` 后继续；Phase 4 Review round 1/2 均 `REVISE score=4`，22:56:56 迟到重写被拒 `data.py (syntax_regression/symbol_regression), main.py (symbol_regression)`，23:02:22 迟到重写 `main.py (symbol_regression)` 被拒；23:05:25 `CodeAgent.generate() done in 5249.6s — 25 LLM calls, 2 sandbox runs`；main.py 静默 except 自动标注 + validation repair（18,412 chars）接受 `main.py`，`validation_report.md` PASSED after 1 repair |
| 23:06:54 | Stage 10 deep quality（[P-262 `check_entry_completeness`](../../researchclaw/pipeline/integration_probe.py)） | 报 8 条 deep warning：config `Config` 0 非 dunder 方法（非 `_DEEP_CRITICAL_KEYWORDS`）、models `_Dummy`、5 对 monitors copy-paste、**`[data.py] data entry 'get_dataset' has no return statement`**；`_critical_deep` 取 7 条 critical（models 1 + monitors 5 + data 1）→ `7 critical code issues found — triggering repair cycle` |
| 23:06:54 → 23:16:47 | 深修项目级 repair | 一次请求修复全部 7 个 critical，包含全部 5 文件（`keep_full=set(files), budget=80000`，`prompt_chars=71304`）；首次响应截断 → `response truncated — continuing from 4163 chars`；续写仍截断 → `continuation still truncated`；最终合并 `response_chars=29646`；P-375 `repair: reply still truncated — rejecting the whole reply instead of merging partial files` → `project_repair` trace `reason=truncated, accepted=[], rejected=[config.py,data.py,main.py,models.py,monitors.py]`；循环 `if not repaired: break`，第 2 轮未使用 |
| 23:16:58 | 终局门 | `entry_contract` 对 `_probe_sources` 再次 `check_entry_completeness` → `incomplete generated entry: [data.py] data entry 'get_dataset' has no return statement`；`stage_verdict.json`：`status=failed, exit_class=hard_contract, elapsed_sec=5989.846`；gates `alignment=pass, metric_scan=pass, smoke=pass, entry_contract=fail`；`alignment_report` `verdict=aligned, hard_codes=[]`；**无 `probe_report.json`**，探针从未运行 |

#### 3.1.2 代码缺口审计（本仓当前基线 E1）

| 缺口 | 事实与锚点 | 对 C-17 失败链的作用 |
|---|---|---|
| **G-1 P-262 入口完整性只在阶段尾调用，生成期不拦截** | `check_entry_completeness`（[integration_probe.py L167-L202](../../researchclaw/pipeline/integration_probe.py#L167-L202)）只在 `_code_generation.py` L4160（deep quality）、L4338（deep repair 后复查）、L5117（`entry_contract` 终局门）调用；Phase 2 单文件生成（[code_agent.py L2791-L3202](../../researchclaw/pipeline/code_agent.py#L2791-L3202)）在 `generated_files[file_name] = code`（L3174）前只做 contract violations、syntax/compile 与 `file_smoke`，不调用入口完整性检查 | `data.py` 22:17 生成时即可判定缺 `return`，但直到 23:06（约 49 分钟后）才被 deep quality 发现；期间继续生成 models/monitors/main 并做 Review 与 validation repair |
| **G-2 截断门只认 `finish_reason=length`，语义截断漏判** | `_chat_with_ladder`（[code_agent.py L5417-L5483](../../researchclaw/pipeline/code_agent.py#L5417-L5483)）只在 `resp.truncated` 时升级；Phase 2 仅在 `truncated or not code` 时拒绝/重试（[L2800-L2837](../../researchclaw/pipeline/code_agent.py#L2800-L2837)）；`_extract_single_file_code`（[L3324-L3367](../../researchclaw/pipeline/code_agent.py#L3324-L3367)）接受任意 AST 可解析文本 | `data.py` 首次响应 9000 截断后重试 32768；第二次响应 `finish_reason` 非 `length` 但内容在函数体注释处停止，是语法合法的“语义截断”，`ast.parse`/`compile`/符号契约/`file_smoke` 全部通过 |
| **G-3 P-386/P-387 语法恢复不适用；P-388 smoke 仅 observe 且只查 import/符号** | 错位 future hoist 与 syntax repair 只在 `compile()` 抛错时触发（[code_agent.py L2982-L3150](../../researchclaw/pipeline/code_agent.py#L2982-L3150)）；`_file_smoke_check`（[L3152-L3174](../../researchclaw/pipeline/code_agent.py#L3152-L3174)，P-388 S-2 `FILE_SMOKE_GATE=observe`）只 import 与声明符号 | 截断点在注释中，`compile()` 不报错；`file_smoke` 只验证可导入与 `get_dataset` 符号存在，无法发现函数无 `return` |
| **G-4 deep repair 项目级 prompt 过大，截断后无降级路径** | deep repair 循环（[_code_generation.py L4180-L4377](../../researchclaw/pipeline/stage_impls/_code_generation.py#L4180-L4377)）将 `critical_deep` 所有问题合并，`all_code_ctx = _format_files(files, keep_full=set(files), budget=80000)`（L4195-L4197），prompt 要求 `Return the complete corrected files`（L4202-L4234）；`_request_repair_response`（L868-L891）首次生成 + P-300 续写（L1755-L1788）；P-375 `_extract_mergeable_repair_files`（L585-L611）对截断回复整回复拒绝；`if not repaired: break`（L4274-L4275）直接结束 2 轮循环 | C-17 中 prompt 71,304 chars、合并响应 29,646 chars 仍截断；P-375 正确拒绝部分文件合并，但循环随即退出且无单文件定向兜底，`data.py` 保持损坏；第 2 轮未用 |
| **G-5 critical 集合未区分致命入口完整性与品质告警，无优先级/文件切分** | `_DEEP_CRITICAL_KEYWORDS`（[_code_generation.py L2405-L2422](../../researchclaw/pipeline/stage_impls/_code_generation.py#L2405-L2422)）把 `has no return` 与 `empty or trivial subclass`、`identical method signatures` 等一并归为 critical；deep repair 无 issue→file 映射、无 target 上限、无优先级 | 7 个 critical 跨 `data.py`（致命）、`models.py`（`_Dummy`）、`monitors.py`（5 对 copy-paste）3 个文件；致命 `data.py` 与大量非阻塞品质问题捆绑进一次全项目改写，输出规模被放大 |
| **G-6 probe 路径未到达，P-393 S-2/S-3 未现场执行** | `entry_contract` 终局门（[_code_generation.py L5115-L5134](../../researchclaw/pipeline/stage_impls/_code_generation.py#L5115-L5134)）在 `run_probe`（L5135）前返回 failed；`stage_verdict`/`alignment_report` 无 probe 结果 | P-393 S-1 已现场生效（detail 失败 fail-closed + 回退完整蓝图）；S-2 canonical 数据入口与 S-3 probe 修复续写/轮次护栏未获得现场运行机会 |
| **G-7 P-393 S-1 正常生效，与本次新失败链无冲突** | C-17 日志 22:06:44 `Segmented blueprint details incomplete`；`codegen_diag.blueprint_segmentation_detail` `adopted=false`；canonical 蓝图 50,476 chars / 5 文件带细节（`data.py` 有 `get_dataset`、`monitors.py` 有 9 类） | 说明把“detail fail-closed 回退”与“data.py 语义截断/修复降级”分开归因：P-393 无需回滚；新失败链发生在后续 Phase 2 与 deep repair |

### 3.2 外部案例锚点

> v1.1 补充（2026-12-18）：以下 13 条锚点均经 WebSearch/WebFetch 核验（S-1..S-12 为 T1 官方文档/论文，S-13 为 T2 社区案例）；用于交叉验证设计取舍与替代方案，不替代 §3.1 的 C-17 内部 E1 根因证据，也不把外部结论直接等同于本仓实现效果。

#### 3.2.1 输出截断信号、API 边界与真实截断案例

| 编号 | 来源（等级） | 核验到的关键事实 | 对本设计的映射与边界 |
|---|---|---|---|
| **S-1** | [Anthropic — Handling stop reasons](https://docs.anthropic.com/en/api/handling-stop-reasons)（T1 官方 API 文档） | `stop_reason="max_tokens"` 表示达到请求 `max_tokens` 上限；官方示例在 `stop_reason == "max_tokens"` 时标注响应被截断并建议再发请求续写/处理 | 支持“显式截断信号用于重试/续写”；但 C-17 的第二次 `data.py` 响应 `finish_reason` 非 `length` 仍语义截断，说明 **不能只依赖 API 截断标志**；S-1 用 P-262 完整性早检补足 |
| **S-2** | [Microsoft Learn — Work with chat completion models](https://learn.microsoft.com/en-us/azure/cognitive-services/openai/how-to/chatgpt)（T1 官方 API 文档） | `finish_reason` 取值：`stop` = API 返回完整模型输出；`length` = 因 `max_tokens` 或 token 上限导致输出不完整 | 与 G-2 对应：`finish_reason=stop` 仅表示 API 层正常结束，不保证代码文件语义完整；S-1 不改变 `_chat_with_ladder` 截断定义，而在单文件写前增加内容完整性判据 |
| **S-3** | [Aider — Token limits](https://aider.chat/docs/troubleshooting/token-limits.html)（T1 开源编码助手官方排障文档） | “若一次改动涉及很多代码，LLM 在尝试返回全部改动时可能触及输出 token 上限”；建议每次请求更小的改动、把代码拆成更小源文件，或使用返回 diff/更高输出能力的模型 | **直接支持 S-2**：C-17 项目级 repair 一次要求 5 文件/7 问题（响应 29,646 chars 仍截断）正对应“大改动超输出”；S-2 在项目级回复不可用时降级为单文件定向修复（既非永久拆文件，也不从截断回复中抢救） |
| **S-13** | [Visual Studio Developer Community #11166170 — GitHub Copilot Claude models stop code generation mid-line](https://developercommunity.visualstudio.com/t/11166170)（T2 社区案例，2026-10-15 报告，2026-11-21 Closed-Fixed） | 用户报告 Copilot 中 Claude 模型出现代码写到单行一半即停止；Microsoft 回复通过重写 Copilot chat 体验修复并以 18.12 为默认 | 仅作行业现象旁证：生产编码助手也会出现“中途截断/半截代码”，不能把“API 返回 stop/模型自然结束”当作完整代码保证；该案例为社区轶事，不用于量化效果或替代 E1 |

#### 3.2.2 局部验证反馈、定向修复与小步迭代

| 编号 | 来源（等级） | 核验到的关键事实 | 对本设计的映射与边界 |
|---|---|---|---|
| **S-4** | [SWE-agent: Agent-Computer Interfaces Enable Automated Software Engineering, arXiv:2405.15793](https://arxiv.org/abs/2405.15793)（T1 论文，NeurIPS 2024） | 论文在文件编辑器 `edit` 中集成代码 linter 反馈；**无效编辑被丢弃并提示模型重试**；文件查看/编辑以行范围局部操作为主，每步执行反馈驱动后续动作 | 支持 **S-1**“编译/契约/入口完整性检查失败即丢弃候选并单文件重试”；支持 **S-2** 单文件局部修复；边界：SWE-agent 是交互式 ACI，本仓 Stage 10 是批量生成后用确定性问题列表触发一次/有限轮修复，不引入工具代理循环 |
| **S-5** | [Agentless: Demystifying LLM-based Software Engineering Agents, arXiv:2407.01489](https://arxiv.org/abs/2407.01489)（T1 论文） | 采用三阶段 `localization → repair → patch validation`；先定位到可疑文件，再细分到类/函数/编辑位置；只对定位片段生成修复补丁，再做补丁验证；在 SWE-bench Lite 上以简单流程取得 32.00% 且成本低 | 支持 **S-2**“先由 issue 定位文件/问题，再单文件/局部片段修复，最后事务预验”的顺序；边界：本仓不新增 LLM 定位代理，直接用 `_critical_deep` 的 `[file.py]`/P-262 文案做确定性目标提取与优先级排序（≤2 文件） |
| **S-6** | [CodeMonkeys: Scaling Test-Time Compute for Software Engineering, arXiv:2501.14723](https://arxiv.org/abs/2501.14723)（T1 论文） | 模型迭代编辑代码库，同时联合生成并运行测试脚本，基于执行反馈迭代；区分 serial（增加迭代）与 parallel（多条轨迹）；SWE-bench Verified 57.4% | 支持“修复后需有可执行/确定性验证反馈再接受”，对应 S-1/S-2 的 compile/契约/完整性/P-384 预验；边界：本批不扩大并行采样或深修轮数，只把现有 2 轮预算中的被跳过路径接上定向单文件降级 |
| **S-7** | [Teaching Large Language Models to Self-Debug, arXiv:2304.05128](https://arxiv.org/abs/2304.05128)（T1 论文，ICLR 2024） | 通过执行结果与代码解释反馈进行 Self-Debugging；有单测时准确率最高 +12%，无单测时结合代码解释也有提升，并提高样本效率 | 支持 **S-1**“把具体错误（P-262 `has no return` 文案）与当前文件源码反馈给模型做单文件修复”；边界：本仓提供的是静态确定性错误而非仅“解释代码”，且只 1 轮、候选必须通过未截断与完整性复验 |
| **S-8** | [CRITIC: Large Language Models Can Self-Correct with Tool-Interactive Critiquing, arXiv:2305.11738](https://arxiv.org/abs/2305.11738)（T1 论文，ICLR 2024） | `verify-then-correct`：用外部工具验证并生成 critique 后再修正；强调外部反馈对持续自我改进至关重要；论文观察到**仅靠无外部反馈的自我修正收益有限甚至退化** | 支持 S-1/S-2 把 P-262 `check_entry_completeness`、compile/契约、P-375 截断判定作为外部 verifier；反对“只加提示词让模型自查完整”的方案（§4.2） |
| **S-9** | [Is Self-Repair a Silver Bullet for Code Generation?, arXiv:2306.09896](https://arxiv.org/abs/2306.09896)（T1 论文，ICLR 2024） | 计入修复成本后，self-repair 收益常有限、随数据子集波动甚至不出现；瓶颈在模型对自身代码的反馈质量；更强反馈（更强模型/人工反馈）显著提升修复效果 | 支持**有限次数 + 强反馈**：S-1 只 1 轮单文件修复、S-2 最多 2 个目标且沿用 2 轮深修上限；不把无限自修或增大轮数作为主方案 |
| **S-10** | [Large Language Models Cannot Self-Correct Reasoning Yet, arXiv:2310.01798](https://arxiv.org/abs/2310.01798)（T1 论文，ICLR 2024） | 在没有外部反馈的 intrinsic self-correction 设定下，LLM 难以稳定自我纠错，部分场景性能反而下降 | 进一步否定“仅提示模型重读/自查 return”的补丁方案；S-1 必须由确定性 P-262 错误触发并验收，而不是泛化“请检查你的代码” |

#### 3.2.3 静态规则检查的适用边界与截断处理警示

| 编号 | 来源（等级） | 核验到的关键事实 | 对本设计的映射与边界 |
|---|---|---|---|
| **S-11** | [What's Wrong with Your Code Generated by Large Language Models? An Extensive Study, arXiv:2407.06153](https://arxiv.org/abs/2407.06153)（T1 论文，SCIENCE CHINA Information Sciences） | 建立 3 大类/10 子类 bug taxonomy，含 **A.1 Incomplete Syntax Structure**；实证显示语法 bug 占比最低而运行时/功能 bug 更常见；提出结合编译器反馈的 train-free self-critique 改进 | 支持 C-17 教训：**“compile/AST 通过”远不等于代码完整正确**；P-262 入口完整性检查补的是语法合法但函数体缺失的关键语义边界；边界：S-1 只覆盖 data entry 的 return 完整性，不声称覆盖全部运行时/功能 bug |
| **S-12** | [Fixing Function-Level Code Generation Errors for Foundation Large Language Models, arXiv:2409.00676](https://arxiv.org/abs/2409.00676)（T1 论文，LlmFix） | 分析 12,837 个生成错误、19 类原因；指出其中 3 类可直接修复，LlmFix 用**规则静态分析**做缩进纠正、截断冗余生成代码、补缺失 import，并在 14 个 LLM 上提升 HumanEval/MBPP 准确率；其“截断冗余代码”是在评测前移除多余尾部函数以便编译 | 支持“窄错误类可用确定性静态规则/静态判据早检”；边界警示：**评测用截断/删除不完整函数 ≠ 生产修复**（会掩盖缺函数），本设计拒绝自动 AST 合成 return 或静默删函数，改为 P-262 命中后重发完整单文件并严格验收 |

#### 3.2.4 外部锚点综合结论与本设计差异

- **API 截断信号不充分**（S-1/S-2/S-13）：`max_tokens`/`length` 能提示显式截断，但 C-17 的第二次响应在非 `length` 下仍停在函数体注释；需在单文件生成边界加内容完整性检查（S-1）。
- **大范围改写易触输出上限，缩小范围是成熟工程实践**（S-3/S-4/S-5/S-6）：Aider 明确建议大改拆小请求/小文件；SWE-agent/Agentless/CodeMonkeys 均以局部文件/片段编辑 + 验证反馈推进。S-2 只在项目级回复截断/无效时降级到按优先级 ≤2 个单文件定向修复，并用 P-384 事务预验，不改变正常项目级修复路径。
- **有外部确定性反馈的定向修复优于纯自纠/纯提示**（S-4/S-7/S-8/S-9/S-10）：支持 S-1 以 P-262 文案触发单文件修复、S-2 以具体 issue 列表触发单文件修复，并限制轮次/目标数、严格拒收截断与回归候选；不依赖模型“自查”。
- **静态检查要窄而明确，且不可用评测清理逻辑充当生产修复**（S-11/S-12）：S-1 复用 P-262 判据而非扩张为通用语义修补；拒绝自动 AST 合成 return、拒绝从截断回复抢救部分文件。
- **证据边界**：外部锚点来自一般代码生成/软件工程基准与助手实践，**不是**对本仓 C-17 多文件流水线的对照实验；C-17 根因仍由 §3.1 E1 现场产物与源码锚点闭合，外部锚点仅用于设计取舍和反面方案排除，T1 仍需红→绿测试与 C 站现场复验。

### 3.3 空白点总结

1. **P-262 判据存在但没有接在单文件生成边界**：入口完整性检查在阶段尾/门禁处才有，生成期只检查语法/符号/import；对“语法合法但函数体提前结束”的语义截断无早检、无单文件定向修复。
2. **P-375 拒绝截断回复是正确防线，但缺少“拒绝之后”的降级路径**：深修项目级多文件修复超出输出预算时，系统要么整回复丢弃并退出循环，要么冒险合并部分文件；缺少只重写问题文件（按致命优先级）的中间路径。
3. **critical 集合缺少根因优先级与文件切分**：P-262 致命入口问题与 copy-paste/trivial subclass 等品质问题同批送进全项目改写，prompt/输出规模失控且掩盖真正阻塞交付的问题。

## 4. 综合分析

### 4.1 从现象到根因

C-17 失败链可分解为四段：

1. **直接故障（语义截断漏过生成期）**：`data.py` 首次生成在 9000 token 截断后以 32768 重试；第二次模型回复未带 `finish_reason=length`，但内容在 `get_dataset` 函数体注释处停止（无 `return`、文件末尾无换行）。由于语法合法且 `get_dataset` 符号/签名契约满足，`_extract_single_file_code`、compile、contract 与 `file_smoke` 全部放行。
2. **发现延迟（P-262 接线点太晚）**：P-262 `check_entry_completeness` 直到 CodeAgent 结束（含 models/monitors/main 生成、Phase 4 Review、validation repair）后的 deep quality 才执行，延迟约 49 分钟；期间无法提前定向修复 `data.py`。
3. **修复放大器（项目级 repair 过大 + 无降级）**：deep quality 将 `data.py` 缺 return 与 models `_Dummy`、monitors 5 对 copy-paste 共 7 个 critical 合并，要求一次返回全部 5 个完整文件（prompt 71,304 chars）；首次响应截断、续写仍截断（合并 29,646 chars）；P-375 正确拒绝整回复，但循环 `if not repaired: break` 直接放弃第 2 轮，未尝试只修 `data.py`。
4. **终局**：`entry_contract` 硬门禁以 `hard_contract` 失败；探针未运行，P-393 S-2/S-3 现场未触达。

**根因判定**：新失败链不是 P-393 回归，而是两层机制缺口——(A) 生成期单文件验收缺少 P-262 入口完整性早检与单文件定向修复；(B) deep repair 在多文件项目级回复截断后缺少按致命优先级的单文件定向降级。仅靠提示词提醒 `get_dataset` 必须有 `return`，或仅把 P-262 检查早点调用而不提供定向修复，都不足以让 Stage 10 越过该失败链。

### 4.2 备选方案对比

| 方案 | 覆盖度 | 代价/风险 | 判定 |
|---|---|---|---|
| **仅打补丁**：在提示词中强调 `get_dataset` 必须 complete/return，或把 `check_entry_completeness` 提前到生成后直接报错 | 提示词不具约束力；提前报错只是早失败，不修复 | 不能解决本次 data.py 语义截断与项目级 repair 截断；提前硬失败会增加失败率 | **不足**；不能单独采用 |
| **仅加大项目级 repair 输出预算/轮数** | 对 71k prompt + 5 文件全量改写效果不确定；预算与耗时上升 | 不解决 prompt 过大与多文件捆绑；仍可能续写截断；全局改动影响其他修复路径 | **拒绝**作为主方案 |
| **从截断的项目级回复中抢救可解析文件合并** | 可能拿到完整文件 | 重新引入 P-375 已证明的部分文件覆盖/缺定义风险（截断点可能落在语法合法行） | **拒绝** |
| **自动 AST 合成 `return {"X": ..., "y_next": ...}`** | 可机械补 return | 伪造数据形状/语义，可能掩盖算法缺陷；违反不自动改写生成代码语义的边界 | **拒绝** |
| **两单元机制更新（本批建议）**：S-1 生成期逐文件入口完整性早检 + 单文件定向修复；S-2 deep repair 项目级回复截断后的按优先级单文件定向降级 | 覆盖两段机制缺口；保持 P-262 终局门、P-375 整回复拒绝、P-384 事务预验与现有轮数上限 | 需新增 2 个单元 + 回退常量 + 定向修复测试；T1 实施可控 | **采用**（后续 T1 小范围实施） |
| 把项目级 repair 永久拆成逐文件修复 | 输出更小 | 改变正常项目级修复行为与调用次数；无截断时本可一次修多文件 | **拒绝**；仅在项目级回复不可用时降级 |

**外部锚点交叉验证（v1.1 补充，详见 §3.2）**：

- **拒绝“仅提示词/仅让模型自查”**：S-8（CRITIC）强调外部反馈至关重要，仅靠无外部反馈自我修正收益有限甚至退化；S-9（Self-Repair 成本分析）指出修复收益受反馈质量瓶颈、常有限；S-10 指出无外部反馈的 intrinsic self-correction 不稳定甚至退化。对应本仓必须以 P-262 确定性错误触发并验收，不能只改 prompt。
- **拒绝“仅加大项目级 repair 输出预算/轮数”**：S-3（Aider token limits）明确大改动涉及很多代码时可能触及输出上限并建议缩小请求/拆小文件；S-5（Agentless）与 S-6（CodeMonkeys）采用定位到文件/片段后修复 + 验证；S-9 提示无限制修复成本收益不成比例。支持 S-2 在项目级回复不可用时收敛到 ≤2 个单文件，而不是盲目加大全项目 prompt/轮数。
- **拒绝“从截断回复抢救部分文件”与“自动 AST 合成 return”**：外部锚点（S-3/S-12）均不支持把截断输出或评测用删除逻辑当作生产修复；S-12（LlmFix）的规则静态修复仅针对窄且确定的错误类（缩进/补 import/评测前截断冗余代码），S-11 的 bug taxonomy 也表明语法通过不代表功能完整。本仓保持 P-375 整回复拒绝，命中 P-262 后重发完整单文件，不伪造 `return` 语义。
- **支持“两单元机制更新”而非永久逐文件拆分**：S-4（SWE-agent）在编辑处接入 linter 并丢弃无效编辑重试，对应 S-1；S-5/S-6 的定位→修复→验证与小步迭代对应 S-2 定向单文件 + 事务预验；S-7（Self-Debugging）说明带具体错误反馈的定向修复可提升效果。但外部锚点只支持“缩小范围 + 强外部验证 + 有限重试”，不支持改变正常项目级修复路径；因此 S-2 仅作为截断后的降级分支。

### 4.3 对设计的输入

- S-1 必须在单文件写入 `generated_files` 之前复用 P-262 `check_entry_completeness`；命中时按单文件定向修复一次并校验回复未截断、语法/契约通过、完整性消失；修复失败不得覆盖原文件，仍由现有 P-262 `entry_contract` 终局门裁决（不新增退出类或异常路径）。
- S-2 必须在项目级 repair 返回 `repaired == {}`（截断或无效）时，按“入口完整性致命问题优先、其余文件问题按序”提取目标文件并上限封顶，逐文件定向修复；每个候选必须经过现有 `validate_stage10_candidate`/`evaluate_round`/`granted_write_files` 事务，不合并截断回复的任何部分文件，保留 `NoProgressTracker`、2 轮深修预算与 P-375 整回复拒绝。
- 两个单元均需独立回退常量与 `repair_trace.jsonl`/`codegen_diag.json` 诊断（仅摘要，不落代码正文），并给出红→绿测试清单。
- 外部锚点（§3.2）对上述设计的支撑与边界：S-1/S-2/S-13 支持“显式截断信号不足、需内容完整性判据”；S-3/S-5/S-6 支持“缩小修复范围到文件/片段 + 验证”；S-4/S-7/S-8/S-9/S-10 支持“具体外部反馈 + 有限轮定向修复、不靠纯提示自纠”；S-11/S-12 支持“静态检查只覆盖窄错误类、不能把评测用截断/删除当生产修复”。

## 5. 幻觉抑制审查

### 5.1 外部来源核验表

> 首版按 S1 缺陷型豁免外部检索；v1.1（2026-12-18）按用户要求补充 13 条外部案例锚点并逐条核验。核验方式为 WebSearch 返回摘要 + WebFetch 读取原始页面/arXiv abs/HTML；未核验的内容不写入本表或正文。

| 编号 | 来源链接 | 类型 / 等级 | 核验方式与结果 | 写入本文的关键事实 |
|---|---|---|---|---|
| S-1 | [Anthropic Handling stop reasons](https://docs.anthropic.com/en/api/handling-stop-reasons) | 官方 API 文档（T1） | WebFetch 成功读取；`stop_reason` 表与 `max_tokens` 示例可见 | `max_tokens` 表示达到输出上限；示例标注响应截断并考虑续写请求 |
| S-2 | [Microsoft Learn Work with chat completion models](https://learn.microsoft.com/en-us/azure/cognitive-services/openai/how-to/chatgpt) | 官方 API 文档（T1） | WebFetch 页面可读 + WebSearch 摘要包含 `finish_reason` 取值列表 | `stop`=完整输出，`length`=因 `max_tokens`/token 限制导致不完整 |
| S-3 | [Aider Token limits](https://aider.chat/docs/troubleshooting/token-limits.html) | 开源编码助手官方排障文档（T1） | WebFetch 成功读取完整页面 | 大改动涉及很多代码时可能触及输出上限；建议更小改动/更小源文件/diff 模型 |
| S-4 | [SWE-agent arXiv:2405.15793](https://arxiv.org/abs/2405.15793) | 论文（T1，NeurIPS 2024） | WebFetch abs 确认标题/作者/摘要与 NeurIPS 来源；WebSearch 返回 NeurIPS PDF 正文片段 | `edit` 集成 linter 反馈、无效编辑丢弃并重试；局部文件查看/编辑 |
| S-5 | [Agentless arXiv:2407.01489](https://arxiv.org/abs/2407.01489) | 论文（T1） | WebFetch abs 确认标题/摘要；WebSearch 返回 PDF 正文片段 | `localization → repair → patch validation`；分层定位文件→类/函数→编辑位置 |
| S-6 | [CodeMonkeys arXiv:2501.14723](https://arxiv.org/abs/2501.14723) | 论文（T1） | WebFetch abs 确认标题/作者/摘要与 57.4% SWE-bench Verified 数字 | 迭代编辑 + 联合生成/运行测试脚本；serial/parallel 测试时扩展 |
| S-7 | [Self-Debugging arXiv:2304.05128](https://arxiv.org/abs/2304.05128) | 论文（T1，ICLR 2024） | WebFetch abs 确认标题/作者/摘要与 +12%/样本效率表述 | 执行结果 + 代码解释反馈；有单测最高 +12% 准确率 |
| S-8 | [CRITIC arXiv:2305.11738](https://arxiv.org/abs/2305.11738) | 论文（T1，ICLR 2024） | WebFetch abs 确认标题/作者/摘要/ICLR 2024；WebSearch 返回 ICLR PDF 片段 | 工具交互 verify-then-correct；无外部反馈自我修正收益有限/可能退化 |
| S-9 | [Is Self-Repair a Silver Bullet? arXiv:2306.09896](https://arxiv.org/abs/2306.09896) | 论文（T1，ICLR 2024） | WebFetch abs 确认标题/作者/摘要/ICLR 2024 | 计入成本后 self-repair 收益有限/波动/可能不出现；反馈质量是瓶颈 |
| S-10 | [LLMs Cannot Self-Correct Reasoning Yet arXiv:2310.01798](https://arxiv.org/abs/2310.01798) | 论文（T1，ICLR 2024） | WebFetch abs 确认标题/作者/摘要/ICLR 2024 | 无外部反馈 intrinsic self-correction 不稳定，性能甚至下降 |
| S-11 | [What's Wrong with Your Code... arXiv:2407.06153](https://arxiv.org/abs/2407.06153) | 论文（T1，SCIENCE CHINA Information Sciences） | WebFetch abs 确认标题/作者/摘要/期刊接收；WebSearch 返回 HTML/PDF 正文 A.1 片段 | 3 大类/10 子类含 A.1 Incomplete Syntax Structure；语法 bug 占比最低，运行时/功能更常见 |
| S-12 | [Fixing Function-Level Code Generation Errors arXiv:2409.00676](https://arxiv.org/abs/2409.00676) | 论文（T1，LlmFix） | WebFetch abs 确认标题/作者/摘要与 12,837 errors/19 类/3 类可静态修复 | 规则静态分析做缩进纠正、截断冗余代码、补 import；截断冗余用于评测清理而非生产修复 |
| S-13 | [Visual Studio Developer Community #11166170](https://developercommunity.visualstudio.com/t/11166170) | 社区问题单（T2，2026-10-15 报告，2026-11-21 Closed-Fixed） | WebFetch 成功读取状态、报告内容与 Microsoft 回复 | Copilot Claude 代码写到单行一半即停止；Microsoft 称重写 chat 体验后修复（仅现象旁证） |

### 5.2 技术声明核验

| 声明 | 证据 |
|---|---|
| C-17 现场 S-1 触发并回退完整蓝图，Stage 10 失败于 `entry_contract/hard_contract` | `p393-onsite-stage10` 日志 22:06:44、`codegen_diag.blueprint_segmentation_detail`、`stage_verdict.json`、`architecture_spec.yaml` |
| `data.py` 最终落盘无 `return`、末尾停在注释 | 现场 `experiment/data.py`（3,818 chars / 133 行，无末尾换行；AST `get_dataset` L101-L131 无 Return）；日志 22:17:24 记录生成 203 行 |
| 生成期未调用 `check_entry_completeness`，仅在 L4160/L4338/L5117 调用 | 源码 `researchclaw/pipeline/stage_impls/_code_generation.py` 三处调用点；`code_agent.py` Phase 2 无该调用 |
| P-262 直到 23:06 deep quality 才命中，触发 7 critical repair | 日志 23:06:54；`repair_trace.jsonl` `project_repair` 行 `prompt_chars=71304, response_chars=29646, truncated=true, accepted=[], rejected=5 文件` |
| 截断项目级回复被 P-375 整回复拒绝且循环 break | `_code_generation.py` `_repair_reply_is_truncated`/`_extract_mergeable_repair_files`（L585-L611）、`if not repaired: break`（L4274-L4275）；日志 23:16:47 |
| P-393 S-2/S-3 现场未触发 | 无 `probe_report.json`；`alignment_report` `aligned`；`repair_trace.jsonl` 无 `probe_*` 行 |
| API 正常结束/非 `length` 不等于代码完整，需内容完整性判据 | 内部 E1（C-17 第二次 `data.py` 响应 `finish_reason` 非 `length` 仍缺 `return`）＋外部 S-1/S-2 仅将 `max_tokens/length` 定义为截断信号＋S-13 社区案例尾部截断 |
| 多文件大改动容易触及输出上限，缩小请求/局部修复是成熟实践 | 外部 S-3（Aider 明确建议小改动/小文件）＋S-4/S-5/S-6（局部编辑/分层定位/迭代测试）＋内部 E1（5 文件项目 repair prompt 71,304 chars、响应 29,646 chars 仍截断） |
| 有外部确定性验证反馈的定向修复优于纯提示/内在自纠 | 外部 S-8/S-9/S-10 的负向/成本结论＋S-4 linter 丢弃无效编辑重试＋S-7 具体反馈收益；内部 P-262/P-375/P-384 作为确定性 verifier |
| 静态规则适合窄错误类，不能用评测截断/自动造语义替代生产修复 | 外部 S-11 taxonomy（语法通过≠功能完整）＋S-12 LlmFix 仅修 3 类规则错误且截断用于评测；内部 P-262 仅查 data entry return，拒绝自动 AST 合成 return |

### 5.3 局限与待修正项

- 本批是立项分析（T3），不实施代码；S-1 定向修复的预算取值与 S-2 目标文件提取规则需在 T1 结合 fake-LLM 集成夹具校准。
- C-17 仅暴露“数据入口函数缺 return”这一种语义截断形态；S-1 复用 P-262 判据，不声称覆盖非 data-entry 文件的其他语义截断，也不扩大到任意 AST 自动修复。
- 现场 `data.py` 生成日志记录 203 行而最终落盘 133 行，`codegen_diag.file_sizes.actual_lines=203`；该差异不影响“函数体截断/无 return”的静态判定，未作为本批机制设计的依赖。
- v1.1 补充的外部案例锚点（S-1..S-13）来自通用代码生成/软件工程基准、编码助手官方文档与单条社区问题报告，**不是**对本仓 Stage 10 多文件流水线的对照实验；S-13 为已 Closed-Fixed 的社区轶事，仅作现象旁证。外部锚点用于设计取舍与替代方案反驳，不用于估计本仓成功率，也不能替代 T1 红→绿测试、fake-LLM 集成夹具与 C 站现场复验。

## 6. 对设计输入（四元块）

### 6.1 D-1 生成期入口完整性早检与单文件定向修复

- **决策**：在 `code_agent.py` Phase 2 单文件通过 compile/契约检查后、`file_smoke`/写入 `generated_files` 前，调用 P-262 `check_entry_completeness({file_name: code})`；命中时进行至多 1 轮单文件定向修复（错误信息 + 完整文件重发），只接受未截断、语法/契约通过与完整性消失的候选；修复失败保留原文件并记录 diag/warning，不新增退出类；回退常量 `ENTRY_COMPLETENESS_GUARD_ENABLED=False` 恢复原行为。
- **判据**：完整 data entry 不增加调用；缺 `return` 的 `data.py` 触发 1 次定向修复调用；截断/语法无效/仍缺 return 的修复回复不覆盖原文件；开关关闭时调用数与行为与基线一致。
- **触发**：T1 S-1；**证据**：E1（§3.1.1 22:07–22:17 生成与 23:06 才被 P-262 检出；[code_agent.py L2791-L3202](../../researchclaw/pipeline/code_agent.py#L2791-L3202)）＋外部锚点 S-4/S-7/S-8/S-9/S-10（局部验证反馈/有限定向修复；纯提示自纠不足）与 S-11/S-12（语法通过≠完整、静态规则边界）；**反例**：若直接 raise 提前硬失败，会把缺乏定向修复的重试变成更早失败；本设计选择“早检 + 定向修复 + 保留 P-262 终局门”。

### 6.2 D-2 deep repair 项目级截断后的定向单文件降级

- **决策**：在 deep repair 循环中，当 `project_repair` 回复经 P-375 判定为截断/无效导致 `repaired == {}` 时，不立即 `break`；按优先级（先处理 P-262 `has no return` 的致命入口完整性文件，再处理其他 critical 问题涉及的文件，按 issue 顺序去重并封顶 `PROJECT_REPAIR_TARGETED_MAX_FILES=2`）逐个做单文件定向修复；每候选沿用 `validate_stage10_candidate`/`evaluate_round`/`granted_write_files` 事务与 P-375 截断拒绝，接受后继续剩余深修逻辑，全部失败/无目标才按原路径退出；写 `repair_trace.jsonl` `deep_repair_targeted` 行；回退常量 `PROJECT_REPAIR_FALLBACK_ENABLED=False` 恢复 `if not repaired: break` 原行为。
- **判据**：项目级回复正常时零额外调用；截断/无效时只为解析出的已知文件发起定向单文件调用（≤上限）；截断的单文件回复不写盘；候选经 preflight 回归检查，回归则回滚；回退开关关闭时无 targeted 调用/无新 trace。
- **触发**：T1 S-2；**证据**：E1（§3.1.1 23:06–23:16 日志、`repair_trace.jsonl` `project_repair` 行 `prompt_chars=71304/response_chars=29646/truncated=true`；源码 L4180-L4377、L585-L611）＋外部锚点 S-3/S-5/S-6（大改动超输出上限/缩小范围与局部修复-验证）与 S-4/S-7（具体反馈的定向修复）；**反例**：从截断项目级回复中抢救部分文件会重演 P-375 部分文件覆盖风险，必须拒绝。

## 7. 结论

C-17 现场失败链的直接根因是 `data.py` 语义截断未被生成期 P-262 判据拦截，以及 deep repair 项目级多文件修复截断后缺少单文件定向降级。建议按两单元机制更新（S-1 早检+定向修复、S-2 截断定向降级）后续 T1 小范围实施，并保持 P-262 终局门、P-375 整回复拒绝、P-384 事务预验与现有轮数/退出码不变；设计详见 [DESIGN.md](./DESIGN.md)。v1.1 补充的 13 条外部案例锚点（§3.2）与上述方向一致：API 截断标志不保证内容完整、多文件大改动易触输出上限、外部确定性验证驱动的局部定向修复优于纯提示自纠、静态规则/评测截断不能替代生产完整性门；外部锚点不改变根因判定与 D-1/D-2 的落点与回退设计。

---
id: arc-stage10-generation-resume-gates-RESEARCH
type: design
version: 1.0
status: verified
date: 2026-12-17
depends: [arc-stage10-syntax-recovery-DESIGN, arc-stage10-blueprint-segmentation-DESIGN, arc-stage10-intra-stage-checkpoint-DESIGN, arc-stage10-large-file-generation-DESIGN, arc-stage10-skeleton-generation-DESIGN]
upstream: arc-stage10-syntax-recovery-DESIGN
---

# 调研：Stage 10 生成期续跑复用、逐文件运行期验证与能力感知预算——p387 现场剩余成本与开源 coding agent 对标

> **Feature**: arc-stage10-generation-resume-gates（P-388 立项批，T3 / Layer-0；零代码 / 零门禁）
> **创建日期**: 2026-12-17
> **状态**: verified（Step 1-2 调研完成；机制设计草案见 [DESIGN.md](./DESIGN.md)）
> **Spec 步骤**: Step 1-2（实施留后续 T1 批）

---

## 1. 调研目标

**核心问题**：

1. P-386/P-387 已在 C 站部署（`p387-onsite-stage10`），`main.py` 不再因错位 `from __future__` 失败，但运行到 **2h15m 仍未结束**：Phase 1 蓝图耗时 **30m56s**（8192→32768→65536→compact/segmented），Phase 2 六个文件耗时 **73m08s**（7 次截断重试），之后又进入修复周期。当前剩余瓶颈是哪些机制缺口，而不是哪些单点语法错误？
2. 既有防护（P-235 续写/大文件、P-237 骨架 A/B、P-238 规模拆分、P-240 模型能力表、P-266 续跑日志、P-314/P-315 蓝图紧凑与分段、B-33 断点、P-384 probe 事务、P-386/P-387 语法恢复与诊断）分别覆盖了什么、又在哪些环节没有生效或没有入口？
3. 开源 coding agent 社区（OpenHands、SWE-agent、Aider、LangChain Open SWE 等）在 **编辑协议、上下文压缩、逐动作验证、事件溯源续跑、沙箱与预算** 上的成熟做法，哪些可以直接借鉴（不新增第三方运行时依赖），哪些与既有决定冲突、应当明确拒绝或暂缓？
4. 社区是否已有「科研实验代码有效性/可识别性」的成熟护栏？本项目 P-378 自研方向在外部证据中的位置是什么？
5. 面向下一轮 T1，哪些机制单元能以最小改动获得可测量收益，且不改变既有门禁、退出码与 P-268/P-314/P-315/P-375/P-384/P-386/P-387 语义？

## 2. 调研方法

### 2.1 使用的工具

| 工具 | 用途 | 查询 / 对象 |
|------|------|------------|
| 仓内 Read / Grep / PowerShell | 本仓机制覆盖与代码入口核对（E1） | [code_agent.py](../../researchclaw/pipeline/code_agent.py)、[limits.py](../../researchclaw/llm/limits.py)、[_code_generation.py](../../researchclaw/pipeline/stage_impls/_code_generation.py)、[steps.jsonl 相关设计](../arc-stage10-intra-stage-checkpoint/DESIGN.md)、[P-315 DESIGN](../arc-stage10-blueprint-segmentation/DESIGN.md)、[P-237 AB_BASELINE](../arc-stage10-skeleton-generation/AB_BASELINE.md)、[P-385 RESEARCH](../arc-stage10-syntax-recovery/RESEARCH.md) |
| C 站只读取证（ssh + 只读脚本） | 读取 `p387-onsite-stage10` 现场产物、时间线、日志与 journal 摘要（E1） | `~/arc-runs/p387-onsite-stage10/`（`p387-stage10.log`、`stage-10/steps.jsonl`、`stage-10/blueprint_size.json`、`stage-10/architecture_spec.{yaml,json}`、`stage-10/code_agent_log.json`）；`p384` 历史读数取自 [P-385 RESEARCH](../arc-stage10-syntax-recovery/RESEARCH.md) §3.1 |
| WebSearch | 开源 coding agent 论文、官方文档与工程分析检索 | OpenHands SDK / docs / runtime / docker；SWE-agent；Aider repo map / edit formats；Diff-XYZ；SynCode；Resilient Write；CodeMonkeys；SWE-Gym；AI Scientists / AInsteinBench / LMR-BENCH / MLAgentBench / SciReplicate-Bench；Open SWE；OpenHands 2026 对比 |
| WebFetch / arXiv API | 本批**未调用** | 外部条目按 WebSearch 命中页面摘要/摘要页摘录标注；见 §2.4 与 §5.3，不声称全文/API 元数据核验 |

> 说明：本批外部取证全部为 WebSearch 命中的论文摘要页、官方文档页或工程文章摘录；未逐篇抓取论文全文。内部证据来自本仓源码与本轮 C 站只读 ssh 读取（未修改 C 站任何文件）。

### 2.2 调研范围

- **时间范围**: 2023–2026（OpenHands/SWE-agent 2024–2026；Aider repo map/edit formats；Diff-XYZ 2025；Resilient Write 2026；AI Scientist 评测 2025）
- **领域**: 编码智能体循环与编辑协议、上下文压缩与 repo map、输出截断与分块写入、逐动作测试/验证、测试时扩展与验证器、沙箱运行、科研代码复现 benchmark
- **排除**: 模型架构/训练细节；与 Stage 10 生成路径无关的 UI/部署；引入新第三方运行时依赖的方案（只作对照）

### 2.3 调研档位（S0 / S1 / S2）

- **档位**: **S2 探索型**（既有现场新证据 + 跨机制设计选择 + 开源生态对标）
- **最小来源**: 外部 ≥5 条且 ≥1 条 T1；**实际**: 外部 **19 条**（T1 16 条：S-1..S-5、S-7..S-17；T2 3 条：S-6、S-18、S-19），另加内部 E1 现场读数与仓内既有机制审计
- **豁免说明**（S1 必填）: 不适用（本批非 S1）

### 2.4 降级链

| 目标通道 | 实际走到 | 结果 |
|---------|---------|------|
| 学术页面（WebSearch） | 检索 OpenHands SDK、SWE-agent、Diff-XYZ、SynCode、Resilient Write、CodeMonkeys、SWE-Gym、AI Scientist 系列 | 均命中 arXiv 摘要/HTML 页面与 OpenReview 页面；**未调用 arXiv API / WebFetch 抓全文**，元数据以页面标题/摘要摘录为准 |
| 官方文档（WebSearch） | OpenHands Agent/Context Condenser/Runtime/Docker 文档、Aider docs/changelog | 均命中；以搜索返回的文档摘录核验（未逐页抓正文） |
| 工程分析（WebSearch） | OpenHands 2026 对比、LangChain Open SWE、dev.to 11-agent 架构分析 | 命中；仅作 T2 工程视角，不作为 T1 结论依据 |
| C 站现场（ssh 只读） | 读取 p387 运行中产物、日志与 journal digest | 命中（见 §3.1.1）；**未修改运行与文件** |
| 本仓（Read/Grep） | 核对 `_phase1_blueprint`、`_chat_with_ladder`、limits registry、probe 位置与 journal | 全部命中（见 §3.1.2） |

### 2.5 标准工具复用检查（立项前置）

| 问题域 | 候选标准工具 | 接入成本 | 许可 / 离线约束 | 判定 |
|--------|-------------|---------|----------------|------|
| 仓库上下文/repo map | Aider tree-sitter repo map（`tree-sitter-language-pack`） | 中 | 新增第三方依赖且需编译语言包；违反本仓「零新增第三方依赖」 | 不接入运行时；仓内已有 AST/signature 摘要与 P-239 上下文预算；后续只用 stdlib `ast` 做符号摘要增强 |
| 编辑协议（diff/SEARCH-REPLACE） | Aider 编辑格式、Diff-XYZ 口径 | 低（可自研轻量解析） | 无需第三方库，但 Diff-XYZ 显示小模型收益有限；P-231/P-235 已拒 diff 补丁、P-237 已拒骨架 | **不设默认**；仅作为后续 A/B 备选，见 DESIGN §5 |
| 结构化输出 / 工具 schema | Pydantic / provider tool call（OpenHands 做法） | 中 | 本地端点能力不确定；P-315 D-315-1 已拒绝 provider 级 structured outputs | 不接入；继续 stdlib/YAML/文本 schema 校验 |
| 事件溯源/durable execution | OpenHands SDK、LangGraph、Temporal 风格 | 高 | 引入外部框架/服务，违背零依赖与离线约束 | 不引入框架；**只借鉴模式**，复用仓内 `steps.jsonl`/checkpoint/Journal |
| 沙箱 | OpenHands Docker Runtime / Docker-in-sandbox | 中（外部运行时，非 Python 依赖） | 当前 C 站执行模型需另行评估资源/网络/镜像 | 本批只记录为 P1/P2 方向，不在本批设计内实施 |
| 语法约束解码 | SynCode / CoCoGen | 高（需 logits/推理栈改造） | 不在依赖清单，无法控制 C 站推理端点 | 不接入；短期仍用 compile + AST 规范化（P-386/P-387 已落） |
| 运行期验证 | 本地 compile/import/契约断言（stdlib `subprocess`/`ast`） | 低 | 无新增依赖，符合离线 | **纳入设计 S-2**；不替代 Phase 2.5 probe |
| 测试时扩展 / 学习验证器 | CodeMonkeys、SWE-Gym ORM | 高（额外采样/训练） | 需要额外算力或训练；本仓无验证器模型 | 不纳入本批；先做确定性本地验证与预算起步（S-2/S-3） |

## 3. 调研发现

### 3.1 内部 E1：p387 现场与既有机制覆盖审计

#### 3.1.1 C 站 `p387-onsite-stage10` 运行时间线（截至 2026-12-17 23:19:55 CST）

> 现场：`seaviv`（`<C_STATION_HOST>`），部署树 `~/arc-p387-src`（`07a955d`，含 P-385 设计、P-386+P-387 实现），run `~/arc-runs/p387-onsite-stage10`；进程 pid `2673587` 存活，已运行 **2:15:17**。以下均为只读读取结果。

| 阶段 | 时间 / 读数 | 关键事实 |
|---|---|---|
| 启动 | 约 21:04 | `--from-stage CODE_GENERATION --to-stage CODE_GENERATION`，模型 `halogen-qwen3.8-flash-next` |
| Phase 1 蓝图 | 21:05:12 → 21:36:08，**30m56s** | 21:07:28 `finish_reason=length`（8192）→ 21:15:30 仍 length（32768）→ 21:26:36 返回 `Blueprint spec: 52146 chars`（65536）；随后 compact/segmented 在 21:36:08 采用（`Segmented blueprint adopted`）；最终 **6 files** |
| Phase 2 顺序生成 | 21:36:08 → 22:49:16，**73m08s** | 6 个文件全部 `done`（steps seq 1-7）；**9 次截断升级**（其中蓝图 2 次、模块 7 次）：data(32768)、models(32768→65536)、training(32768)、evaluate(32768)、main(32768→65536)；其中 `main.py` elapsed **1432.268s（23m52s）** |
| Phase 2.5 校验 | 22:49:16 → 23:00:22 | `hard_validation` attempt-0 failed / attempt-1 done（seq 8/9）；`entrypoint` done（seq 10）；`codegen_diag.json` 此时不存在 |
| 修复周期 | 23:17:39 → 23:19:51 | 质量检查发现 2 个 critical issue（`ndarray.ptp()` NumPy 2.0 兼容：models.py:95、main.py:138）→ 触发 repair cycle；23:19:51 日志 `repair: response truncated — continuing from 4413 chars` |
| 过程判据 | `steps.jsonl` seq1-10 已落；`blueprint_size.json` | `max_lines=400, max_output_tokens=12000`；计划 est_lines：config 60/data 320/models 360/training 300/evaluate 260/main 380；**oversize_actual：models 595 行（est_tokens 5734）、training 409 行（3119）、main 832 行（8911）** |

**关键异常读数（E1）**：

1. **蓝图产物与 journal 摘要不一致**：`steps.jsonl` seq 1（`step_id="blueprint"`，`variant="retry"`，ts 13:26:36Z）记录 `outputs["architecture_spec.yaml"] = sha256:d330acf9…`，而当前磁盘 `stage-10/architecture_spec.yaml` 的 sha256 为 **a9c99fc7…**（`architecture_spec.json` 为 4659e969…）。原因链路：`_persist_blueprint` 在 Phase 1 原始响应（截断/未解析）后即写入 journal，之后 compact/segmented/canonical 覆盖了磁盘，但没有再次更新 `blueprint` journal 行；因此即使未来复用该行，`should_skip` 的盘上摘要校验也会失败。
2. **happy path 无可审计诊断**：`codegen_diag.json` 运行中不存在——`_write_codegen_diag_summary` 仅在 `syntax_hoist`/`syntax_repairs`/`module_failures` 非空时写文件（[code_agent.py](../../researchclaw/pipeline/code_agent.py#L1710-L1739)），本次 `main.py` 成功且未触发语法恢复，所以整个 run 无 `codegen_diag`、无阶段耗时/阶梯/续跑读数。
3. **恢复机制未覆盖蓝图**：`resume_from_journal` 默认 True（[config.py](../../researchclaw/config.py#L608)），`_try_resume_module` 只被 `_phase2_sequential_generate` 的 `generate_file` 调用（[code_agent.py](../../researchclaw/pipeline/code_agent.py#L1994-L2028)、[L2254-L2269](../../researchclaw/pipeline/code_agent.py#L2254-L2269)）；`_phase1_blueprint`（[L891-L1042](../../researchclaw/pipeline/code_agent.py#L891-L1042)）无任何读取 `blueprint` journal/磁盘蓝图的入口，**每次 Stage 10 重入/重试都重新发起蓝图 LLM 调用**。
4. **蓝图/代码起步预算固定为 `default_output_tokens`**：`_phase1_blueprint` 的 `_start`（[L930-L935](../../researchclaw/pipeline/code_agent.py#L930-L935)）与每模块 `_start`（[L2298-L2304](../../researchclaw/pipeline/code_agent.py#L2298-L2304)）都取 `model_limits().default_output_tokens or 8192`；`output_ladder` 只会从该起点追加 32768/65536（[limits.py](../../researchclaw/llm/limits.py#L158-L174)）。在 qwen 这类 verbose 模型上，蓝图连续两次截断升级，单次 51k 字符输出仍触发 compact/segmented；7 个模块文件也发生 7 次截断升级。
5. **逐文件只有 compile + 契约，无运行期 smoke**：Phase 2 模块边界在 P-268 compile 门与 P-314/P-346 契约检查之后就落盘/继续；运行期 import/entrypoint/probe 在 Phase 2.5（[_code_generation.py](../../researchclaw/pipeline/stage_impls/_code_generation.py#L5006-L5045)）才统一执行。因此 `main.py` 的运行期/质量缺陷（如 832 行、NumPy 2.0 `.ptp()`）在 22:49 才发现，后续修复周期又消耗额外时间。
6. **P-386/P-387 现场生效**：`main.py` 在 22:49 生成成功、未出现错位 future 或语法 repair（但也没有 `codegen_diag` 证据）；`stage-10/code_agent_log.json` 已落盘。说明语法恢复不是当前成本瓶颈，成本瓶颈在 Phase 1 规划、长输出预算起步、运行期发现偏晚与缺少蓝图复用。

#### 3.1.2 既有机制覆盖审计（E1）

| 既有机制 / 批 | 代码/文档入口 | 已覆盖 | 未覆盖 / 缺口（本批候选） |
|---|---|---|---|
| P-268 compile 门 + P-386 S-1/S-2 + P-387 S-4/S-5 | [code_agent.py](../../researchclaw/pipeline/code_agent.py#L2400-L2520)（Phase 2 compile/修复）；[limits.py](../../researchclaw/llm/limits.py#L1-L19)；P-385 DESIGN | 单模块语法错误恢复、异常 `exit_class`、失败诊断 | 不涉及规划耗时/蓝图复用/输出预算起步/运行期早验 |
| P-235 大文件续写 + P-237 A/B 骨架拒绝 | [P-237 AB_BASELINE](../arc-stage10-skeleton-generation/AB_BASELINE.md) §4-§7；[P-237 DESIGN](../arc-stage10-skeleton-generation/DESIGN.md) D-1..D-5 | 整文件+续写、32768 提预算；400 行/12k token 规模前移蓝图 | P-237 唯一重开判据是「真实文件在 32768+续写后仍截断 ≥2 次或稳定 >12k token」；p387 出现 3 个 actual >400 行文件与 832 行 main.py，但仍靠 65536 成功，**未达到明确重开条件**；本批不重开骨架，仅登记观察 |
| P-238 蓝图超规模拆分 | [code_agent.py](../../researchclaw/pipeline/code_agent.py#L1012-L1037)、`_write_blueprint_size` [L1676-L1708](../../researchclaw/pipeline/code_agent.py#L1676-L1708) | 按计划行数/输出预算在生成前拆模块 | p387 的 `blueprint_size.json` 显示 `est_lines` 均在 400 内、无 `oversize_planned`/split，但 `oversize_actual` 三个；说明计划估算偏低，拆分未触发 |
| P-314 compact + P-315 蓝图分段 | [code_agent.py](../../researchclaw/pipeline/code_agent.py#L956-L1010)；[P-315 DESIGN](../arc-stage10-blueprint-segmentation/DESIGN.md) T-1..T-4 / D-315-1 | 截断升级后紧凑重试 → 仍失败才骨架+细节分段；happy path 零额外调用 | 分段只在 ladder 升级后触发；p387 蓝图 30m56s，其中分段采用追加约 9.5m；D-315-1 已拒 provider structured outputs；**不重提结构化输出，改为起步预算与续跑复用** |
| P-240 模型能力表 | [limits.py](../../researchclaw/llm/limits.py#L1-L19)、[L32-L63](../../researchclaw/llm/limits.py#L32-L63)、[output_ladder L158-L174](../../researchclaw/llm/limits.py#L158-L174)；[code_agent.py `_model_limits` L4854-L4860](../../researchclaw/pipeline/code_agent.py#L4854-L4860) | 从端点解析 `context_length`/`max_tokens_cap`/`max_tokens_default`，默认保守 8192/32768，未知回退 | 不角色化、不记忆本次截断：每次都从 default 起步；无 ladder 历史指标 |
| P-266 续跑日志 + B-33 断点 + P-382 | [code_agent.py](../../researchclaw/pipeline/code_agent.py#L1970-L2028)、[L2254-L2269](../../researchclaw/pipeline/code_agent.py#L2254-L2269)；[intra-stage-checkpoint DESIGN](../arc-stage10-intra-stage-checkpoint/DESIGN.md) | 模块 `generate_file` 按 digest 复用；`steps.jsonl` 仅存摘要不存正文；checkpoint 记录 `in_progress_stage`/anchor | **蓝图没有 resume 读取入口**；最终蓝图未重新入账（3.1.1 的 digest mismatch）；模块 inputs_digest 依赖新蓝图文本/依赖代码，蓝图漂移会连累模块缓存命中率（E2 推断） |
| P-384 G-3/G-4 probe 事务 | [_code_generation.py](../../researchclaw/pipeline/stage_impls/_code_generation.py#L5006-L5250) | 候选预验、回归/回滚、probe 报告 | 位于 Phase 2.5 全部文件生成之后；缺逐文件运行期 smoke，早期运行期错误发现晚 |
| P-387 S-5-d `codegen_diag` | [code_agent.py](../../researchclaw/pipeline/code_agent.py#L1710-L1739) | syntax hoist/repair/module_failures 摘要（无代码正文） | 仅上述三键非空才写盘；无 phase timing / ladder / resume / file size 观测；happy path 缺文件 |
| P-236 修复编辑协议 / P-231 拒 diff | P-385/P-387 设计边界；[P-315](../arc-stage10-blueprint-segmentation/DESIGN.md) | 修复阶段局部编辑与契约修复 | 初始生成仍是整文件；本批不把编辑协议/骨架设为默认（见 §3.2.2、§4.2） |
| P-378 评测场景护栏 | [arc-eval-scenario-guardrails](../arc-eval-scenario-guardrails/DESIGN.md) | 科学实验评测的有效性/退化指标 | 社区无成熟等价护栏（见 §3.2.5）；属于另一条自研线，本批不混入 |

### 3.2 外部案例与工程做法

#### 3.2.1 OpenHands / SWE-agent：事件溯源、上下文压缩、工具化动作-观察与沙箱

- OpenHands Software Agent SDK（S-1）以 **event-sourced conversation** 为状态基础：immutable EventLog + `ConversationState` 单一状态源，支持持久化事件、会话恢复、`Condenser` 压缩（`CondensationRequest`/`CondensationSummaryEvent`）以及 `RouterLLM` 多模型路由；工具 Action/Observation 由 Pydantic schema 校验。官方文档说明 `LLMSummarizingCondenser` 在事件数超过 `max_context_length` 时触发摘要并保留头部事件（S-2）；Docker Runtime 把执行任意生成代码放在隔离容器中（S-3）。
- SWE-agent（S-4）提出 **Agent-Computer Interface (ACI)**：文件编辑器按行范围替换，编辑后内置 linter 检查，语法错误编辑被丢弃并让模型重试；搜索/文件查看器/历史处理（旧观察折叠）控制上下文长度。其要点不是“更强的 prompt”，而是**把环境反馈即时放进循环**。
- 对 P-388 的映射：OpenHands 的 event log + replay 对应我们的 `steps.jsonl`/checkpoint/attempt ledger，但我们的「蓝图」没有 replay/复用入口；SWE-agent 的 lint-on-edit 对应 P-268/P-386 编译门，但运行期 import smoke 仍在全文件之后。**无需引入其框架/依赖，借鉴其状态机与即时反馈原则即可**。

#### 3.2.2 Aider / Diff-XYZ：编辑协议与 repo map 的收益边界

- Aider 使用 tree-sitter repo map（按预算选择关键符号/定义行）提供仓库上下文（S-5、S-6），并在变更记录中把早期的 edit block 改为 **search/replace block** 以减少畸形编辑（S-7）。这说明编辑协议与上下文选择是独立于模型的工程层能力。
- 但 **Diff-XYZ**（S-8）对 diff 理解/生成的实证给出关键限制：search-replace 格式在大模型上通常生成分较高（大模型更容易生成正确编辑），但 **apply 忠实度/防错不如结构化 diff 变体**；**小模型从格式选择中获益很小**（例如 Qwen 小参数模型整体分数低）。因此“把整文件生成全改成 search-replace 就能解决弱模型长文件问题”是无证据的外推；对本项目当前 `halogen-qwen3.8-flash-next` 的 verbose/输出受限形态，**编辑协议不能代替预算/验证/恢复设计**。
- 与本仓既有决定一致：P-235 已拒 diff 补丁、P-237 已用 A/B 否决骨架默认路径；本批明确**不重开编辑协议/骨架默认化**，仅保留未来 A/B 可能。

#### 3.2.3 测试时扩展与验证器：执行反馈优先于自我重写

- **CodeMonkeys**（S-11）在 SWE-bench 上通过让模型同时写编辑与测试脚本、依据执行反馈迭代修订，并并行采样多个（edit, test）对来扩展覆盖率；核心是 **execution feedback / test-driven**，不是单纯增加 token 预算。
- **SWE-Gym**（S-12）训练 outcome reward verifier（ORM）对多条轨迹重排序，Pass@k/Best@k 随采样数提升，但 Best@k 明显低于 Pass@k（验证器不完美），且需要额外训练/推理成本；说明「多候选+验证器」有效但非零成本。
- 对本项目：Phase 2.5 已有 probe/回归/事务预验（P-384），但缺逐文件级别的轻量确定性反馈；在没有训练 verifier 的前提下，**stdlib 的 compile/import/符号契约/必要 stub 检查**比引入学习验证器更符合零依赖与离线约束。CodeMonkeys 的“编辑+测试并行采样”可作为未来高成本 run 的 P2 备选，不进本批默认。

#### 3.2.4 上下文压缩与分块持久写入

- OpenHands `LLMSummarizingCondenser`（S-2/S-1）与 SWE-agent 历史折叠（S-4）表明：长会话必须同时管理**输入上下文压缩**与**输出预算**。
- **Resilient Write**（S-10）提出面向 LLM coding agent 的六层 durable write surface：分块写入会话、`chunk_preview` 在落盘前拼接并校验 contiguity/总长度、对 Python 做 `ast.parse`、YAML/JSON/LaTeX 做格式校验，避免陈旧 chunk 与新 chunk 拼接出重复前言等损坏。其思想对应本项目 P-235 续写/P-326 等分块写入的校验需求，但本批关注的是**已有产物的复用与逐文件验证**，不新增分块写入协议。
- 本仓 P-239 上下文预算、P-240 能力表已覆盖大部分输入侧；p387 暴露的是**输出起步预算**与**蓝图产物入账/续跑**两块空白。

#### 3.2.5 科研 Agent benchmark：实现能力瓶颈与「无现成科学有效性护栏」

- **AI Scientists Fail Without Strong Implementation Capability**（S-13）指出 AI Scientist 的瓶颈在实现与验证能力，而非仅创意生成；**AInsteinBench**（S-14）评测 coding agent 在真实科学仓库（量子化学/计算/材料等）中的端到端开发；**LMR-BENCH**（S-15）评测复现语言模型研究论文；**SciReplicate-Bench**（S-16）评测论文算法复现；**MLAgentBench**（S-17）提供研究 agent 基准并观察到 memory stream 可能分散注意力。
- 这些工作提供了**评测任务与「实现能力是瓶颈」的证据**，但没有提供可直接接入的「生成科研代码统计有效性/标定防泄漏/退化指标」防护库。P-378 的 `evaluation_scenario`/标定不变量/退化指标护栏是项目自研的差异化工作；不能指望引入某个开源包替代，需要用**自建 golden/回归测试**验证。

### 3.3 空白点总结（面向 P-388）

1. **蓝图产物的 journal 不一致与无 resume 入口**：`steps.jsonl` 写了 blueprint 但从未读取；且写入时机早于 compact/segmented/canonical，导致磁盘摘要与 journal 摘要不匹配（p387 实测）。
2. **角色/能力感知的输出预算起步缺失**：`ModelLimits` 已知道端点默认 8192/cap 65536，但调用方始终从 8192 开始，verbose 模型上以截断重试换预算，浪费时间和中间输出。
3. **逐文件运行期 smoke 缺失**：编译/契约只保证语法/声明；import、必需符号导入期错误直到 Phase 2.5 才暴露，失败发现晚。
4. **happy path 诊断缺失**：`codegen_diag.json` 只有语法恢复键非空才写，看不到阶段耗时/阶梯/续跑/大小估算偏差。
5. **初始生成编辑协议/骨架/结构化输出**：社区/既有 A/B 证据不支持默认化；本批明确作为非目标/后续 A/B，不重复立项。
6. **科研有效性护栏**：外部无成熟方案，继续作为 P-378 所属方向。

## 4. 综合分析

### 4.1 从现象到根因

```
p387 现场 2h15m+ 未结束
├─ Phase 1 30m56s
│  ├─ 末模型 verbose → 52k 字符蓝图
│  ├─ 起步 8192 → 截断→32768→截断→65536（3 次调用）
│  └─ ladder 升级触发 compact→segmented（+约 9.5m）
├─ Phase 2 73m08s（6 文件，7 次截断）
│  ├─ 计划 est_lines 全部 ≤400，但 actual 3 个超 400（main 832）
│  ├─ 每模块仅 compile/契约；无 import/运行期 smoke
│  └─ main.py 单文件 23m52s
├─ 重试/续跑
│  ├─ 蓝图 journal 写入早于 compact/segmented → digest 与磁盘不一致
│  └─ 无 blueprint resume 入口 → 每次重入重跑 Phase 1，且可能使模块 digest miss
└─ 诊断
   └─ codegen_diag 仅语法恢复键存在时落盘 → happy path 无耗时/阶梯/续跑数据
```

### 4.2 备选方案对比

| 方案 | 证据 | 结论 |
|---|---|---|
| 把初始整文件生成全部改为 SEARCH-REPLACE/diff 编辑协议 | Diff-XYZ（S-8）：大模型生成强但 apply 弱；小模型收益小；P-235 已拒 diff；Aider 场景是已有文件修改而非无文件初稿 | **拒绝作为默认**；保留后续 A/B（先保证既有文件原型/骨架才适用） |
| 重开 P-237 骨架+逐函数填充 | P-237 AB 基线：同规模下骨架 0/2 通过、调用 19–38 次、输入成本 ~40x；唯一重开判据未被 p387 明确满足（虽出现 832 行/595 行 actual） | **不重开**；仅将 p387 oversize_actual 记录为观察项（并纳入 S-5 诊断） |
| 引入 OpenHands SDK / LangGraph / Temporal / LiteLLM | 能力成熟但引入依赖/框架/离线成本，且本仓已有 journal/checkpoint/LLM limits | **不引入**；借鉴事件溯源、condenser、路由模式 |
| P-315 结构化输出/Pydantic | P-315 D-315-1 已判 provider structured outputs 不确定；本批无新证据 | **不重提**；保留既有 YAML/schema 校验 |
| **S-1 蓝图断点复用与最终入账** | 零 LLM 成本；直接修复 3.1.1 的 digest mismatch 与「每次重入重规划」；与 P-266/B-33 完全同构 | **采纳** |
| **S-2 逐文件轻量运行期 smoke** | SWE-agent lint-on-edit、CodeMonkeys 执行反馈；本仓零新增依赖可用 stdlib subprocess/import；不改 probe 主门 | **采纳（初始 observe 模式，可配置 enforce）** |
| **S-3 能力感知预算起步** | ModelLimits 已有 default/cap；p387 固定从 8192 起步造成多次截断/9 次升级；`max_tokens` 上调只影响截断时的重试而不强制输出长度 | **采纳**（角色表 + 未知回退 + 阶梯历史） |
| **S-4 文件级失败隔离与续跑预算** | 与 P-266 模块复用同构；需先有 S-1 保证蓝图稳定；减少失败后的重复生成 | **采纳（先验证 attempt/stage journal 连续性）** |
| **S-5 生成效率诊断扩展** | P-387 S-5-d 已落盘机制但只在语法恢复非空时写；happy path 缺数据；标准 `phase_timings`/`ladder_history`/`resume`/`file_sizes` 可直接度量 S-1..S-3 | **采纳（优先作为 S-1/S-3 的验收基础）** |
| 引入学习 verifier / best-of-N | CodeMonkeys/SWE-Gym 有效但需额外采样/训练；本仓无 verifier、无预算 | **P2 暂缓** |

### 4.3 对设计的输入

- 设计应以 **S-1 蓝图复用 + S-3 预算起步 + S-5 诊断** 为首批（收益可直接测量、改动局限在 CodeAgent），**S-2 逐文件 smoke** 采用 observe 起步、enforce 可选，**S-4 文件级隔离** 需先由 T1 验证 attempt/stage 的 journal 目录连续性。
- 任何新增行为都必须保留独立回退点/常量开关，且不改变 P-268 compile 门、Phase 2.5 probe 门、P-384 事务预验、P-386/P-387 语法恢复语义。
- 外部证据不支撑“换编辑协议/骨架/强模型”即可解决；本批把上述列为非目标，避免与 P-235/P-237/P-315 已验证决定冲突。

## 5. 幻觉抑制审查

### 5.1 外部来源核验表

> 本批外部来源均经 WebSearch 命中页面；**未做 arXiv API 元数据校验/全文抓取**，以下仅声明搜索摘要页可见的主张，不扩展为全文结论。

| ID | 来源（标题） | 层级 | 链接 | 核验方式 / 状态 |
|---|---|---|---|---|
| S-1 | The OpenHands Software Agent SDK (arXiv 2511.03690) | T1 | https://arxiv.org/html/2511.03690 | WebSearch 摘要页命中；event-sourced/condenser/RouterLLM 段落可见；未抓全文 |
| S-2 | OpenHands Docs — Context Condenser | T1 | https://docs.openhands.dev/sdk/guides/context-condenser | 官方文档页命中；`LLMSummarizingCondenser` 触发描述可见 |
| S-3 | OpenHands Docs — Runtime Architecture | T1 | https://docs.openhands.dev/openhands/usage/architecture/runtime | 官方文档页命中；Docker 沙箱隔离描述可见 |
| S-4 | SWE-agent: Agent-Computer Interfaces Enable Automated Software Engineering (NeurIPS 2024 / arXiv 2405.15793) | T1 | https://arxiv.org/abs/2405.15793 | WebSearch 命中 arXiv/NeurIPS PDF 摘要与 ACI 段落；行编辑+linter 描述可见 |
| S-5 | Aider Docs — Supported languages / repository map | T1 | https://aider.chat/docs/languages | 官方文档页命中；tree-sitter repo map 说明可见 |
| S-6 | Building a better repository map with tree sitter (Paul Gauthier) | T2 | https://paulg.info/2023/10/22/repomap/ | 作者工程笔记命中；repo map 示例可见 |
| S-7 | Aider HISTORY — search/replace block | T1 | http://raw.githubusercontent.com/Aider-AI/aider/main/HISTORY.md | 官方仓库变更记录命中；edit block→search/replace 描述可见 |
| S-8 | Diff-XYZ: A Benchmark for Evaluating Diff Understanding (arXiv 2510.12487v2) | T1 | https://arxiv.org/abs/2510.12487v2 | WebSearch 摘要与 HTML 命中；search-replace/udiff 对比结论可见；未抓全文 |
| S-9 | SynCode: LLM Generation with Grammar Augmentation (arXiv 2403.01632v3) | T1 | https://arxiv.org/pdf/2403.01632v3 | WebSearch 命中摘要/页面；CFG/DFA mask 描述可见 |
| S-10 | Resilient Write: A Six-Layer Durable Write Surface for LLM Coding Agents (arXiv 2604.10842) | T1 | https://arxiv.org/pdf/2604.10842 | WebSearch 命中摘要片段；chunk preview/format-aware validation 描述可见 |
| S-11 | CodeMonkeys: Scaling Test-Time Compute for Software Engineering (arXiv 2501.14723v2) | T1 | https://arxiv.org/pdf/2501.14723v2 | WebSearch 命中摘要；edit+test 串/并行采样描述可见 |
| S-12 | Training Software Engineering Agents and Verifiers with SWE-Gym (arXiv 2412.21139) | T1 | https://arxiv.org/pdf/2412.21139 | WebSearch 命中摘要/HTML；ORM/Best@k 描述可见 |
| S-13 | AI Scientists Fail Without Strong Implementation Capability (arXiv 2506.01372) | T1 | https://arxiv.org/pdf/2506.01372 | WebSearch 命中摘要页；主张可见 |
| S-14 | AInsteinBench: Benchmarking Coding Agents on Scientific Repositories (arXiv 2512.21373) | T1 | https://arxiv.org/pdf/2512.21373 | WebSearch 命中摘要；benchmark 范围可见 |
| S-15 | LMR-BENCH: Evaluating LLM Agent's Ability on Reproducing Language Modeling Research (arXiv 2506.17335v1) | T1 | https://arxiv.org/pdf/2506.17335v1 | WebSearch 命中摘要；任务/类别描述可见 |
| S-16 | SciReplicate-Bench: Benchmarking LLMs in Agent-driven Algorithmic Reproduction from Research Papers (arXiv 2504.00255) | T1 | https://arxiv.org/html/2504.00255 | WebSearch 命中摘要/HTML；任务描述可见 |
| S-17 | Benchmarking Large Language Models as AI Research Agents — MLAgentBench (OpenReview N9wD4RFWY0) | T1 | https://openreview.net/pdf?id=N9wD4RFWY0 | WebSearch 命中摘要；benchmark 与 memory stream 观察可见 |
| S-18 | Open SWE: An Open-Source Framework for Internal Coding Agents (LangChain) | T2 | https://www.langchain.com/blog/open-swe-an-open-source-framework-for-internal-coding-agents | 工程博客命中；组合框架观点可见 |
| S-19 | The 9 Best Coding Agents in 2026, Ranked (OpenHands) | T2 | https://www.openhands.dev/blog/best-coding-agents | 工程对比文命中；开源选项概述可见 |

### 5.2 技术声明核验

| 声明 | 依据 | 状态 |
|---|---|---|
| OpenHands SDK 支持 event-sourced 状态、condenser 与多 LLM 路由 | S-1 摘要/HTML 摘录；S-2 官方文档 | 已核验（摘要级） |
| OpenHands 用 Docker runtime 隔离任意生成代码执行 | S-3 官方文档 | 已核验（页面摘要） |
| SWE-agent ACI 含行范围编辑、lint 反馈与上下文折叠 | S-4 arXiv/NeurIPS PDF 摘录 | 已核验（摘要级） |
| Aider repo map 用 tree-sitter 选择关键符号；使用 search/replace block 减少畸形编辑 | S-5 官方文档、S-6 作者笔记、S-7 官方 changelog | 已核验（页面摘要） |
| Diff-XYZ：search-replace 对大模型生成有利、apply 忠实度相对弱、小模型收益有限 | S-8 摘要/HTML 表格摘录 | 已核验（摘要级；未复算表格） |
| SynCode 通过 CFG/DFA mask 做语法约束解码 | S-9 摘要/页面 | 已核验（摘要级） |
| Resilient Write 提供 chunk preview/contiguity/格式校验的 durable write surface | S-10 摘要片段 | 已核验（摘要级） |
| CodeMonkeys 以测试驱动编辑迭代与并行采样扩展测试时计算 | S-11 摘要 | 已核验（摘要级） |
| SWE-Gym 训练 verifier 对轨迹重排序，Best@k 低于 Pass@k | S-12 摘要/HTML | 已核验（摘要级） |
| 科研 Agent 的瓶颈在实现/验证能力，外部有 benchmark 但没有现成科学有效性护栏 | S-13..S-17 摘要 | 已核验（摘要级；不外推具体分数） |
| 本仓蓝图无 resume 入口、p387 journal/disk digest 不一致、p387 时间线 | 源码阅读 + C 站只读 ssh（§3.1.1） | E1 实测 |
| p387 `codegen_diag.json` 缺失因三键为空而非文件系统错误 | 代码 [L1710-L1739](../../researchclaw/pipeline/code_agent.py#L1710-L1739) + C 站 `ls` | E1 已核验（运行中） |

### 5.3 局限与待修正项

1. 外部论文未做 arXiv API/全文核验；具体实验数字（准确率、成本等）本批未引用，只使用方向性结论。
2. `p387-onsite-stage10` 在 23:19:55 仍在运行（修复周期），后续阶段/最终 `decision.json`/`stage_verdict.json`/`codegen_diag.json` 结果未纳入本调研结论；T1 实施批/复核时复读。
3. `P-237` 的 A/B 基线使用旧模型（`deepseek/deepseek-chat-v3.1`）且未覆盖 >12k token 文件区间（其自身 §6 已声明）；p387 的 `oversize_actual` 只能作为观察证据，不足以重开骨架默认化。
4. 未验证 C 站 `_run_in_sandbox`/probe 的容器隔离强度，本批不声称其安全性已达标，仅将其列为后续 P1/P2 评估项。

## 6. 对设计输入（四元块）

### 6.1 D-1 蓝图断点复用的校验维度与最终入账

- **判据**：同一输入（topic/exp_plan/metric、prompt_version、code_version）下，二次进入 Stage 10 时 Phase 1 不发起模型调用且复用蓝图通过 `_parse_blueprint`/`_is_valid_blueprint`；`steps.jsonl` 的 `blueprint` 最终输出摘要与磁盘 canonical YAML 一致；不匹配/损坏时不误复用。
- **触发条件**：T1 实施批引入 S-1 时；任何会对蓝图做后续改写（compact/segmented/yaml_repair/size_split）的路径都必须更新最终入账。
- **当前倾向**：`_try_resume_blueprint` 在 `_phase1_blueprint` 开头执行，检查 `last_done("blueprint")`、inputs_digest、prompt_version、code_version、磁盘 canonical YAML digest、`_parse_blueprint` + `_is_valid_blueprint`；全部通过才恢复并重放 `ensure_*` 契约注入；最终蓝图统一由 `_finalize_blueprint` 原子写盘并入账。
- **证据等级**：E1（p387 digest mismatch 实测）+ E2（机制推断）

### 6.2 D-2 逐文件运行期 smoke 的边界与失败语义

- **判据**：模块生成/恢复后立即获得编译之外的运行期信号（能否 import、声明符号是否导入可见），失败可定位到文件；不改变 Phase 2.5 probe 主门结果；单文件检查耗时上限可控（如 ≤10–15s）；无新依赖。
- **触发条件**：S-2 实施批做原型并在 C 站/本地对生成模块测量误报/耗时；若 stub 方案无法安全覆盖未生成依赖或端侧缺库，则先运行 observe。
- **当前倾向**：优先做 AST/compile 已有 + 依赖已就绪时的子进程 `import`/符号检查（复用 `agent_sandbox` 临时目录/超时机制，不入主进程）；未生成依赖不强行 import，标 `deferred`；初始 `FILE_SMOKE_GATE="observe"`（只记录，不改变阶段结果），后续可切 `enforce`。
- **证据等级**：E2（SWE-agent 即时 lint、CodeMonkeys 执行反馈的类比 + 本仓工程推断）

### 6.3 D-3 能力感知输出预算起步策略

- **判据**：在端点 `max_tokens_cap` 已知且模型 verbose 的场景，蓝图/长文件截断重试次数显著下降，且阶段耗时/总 completion tokens 有可测读数；未知端点行为与现状一致（default→32768）；所有预算不超 `max_tokens_cap`。
- **触发条件**：T1 实施 S-3 前用 p387 历史 ladder 数据/新现场 run 做参数选择；若角色起步导致输出更长/更贵则回退到 default。
- **当前倾向**：只对 `_phase1_blueprint` 与模块生成起步做角色化（例如 blueprint/planning 从已知 cap 或较高 floor 起步，codegen 结合 est_lines/est_tokens，repair 沿用当前 budget）；保留 `output_ladder` 作为截断升级兜底；将每次 ladder 的 `{label,start,rungs,truncated_count,budget}` 记入诊断；配置常量可回退。
- **证据等级**：E1（p387 3 次 blueprint 调用/7 次模块截断升级实测）+ E2（成本/延迟权衡推断）

### 6.4 D-4 文件级失败隔离、续跑与 attempt 连续性

- **判据**：同一 Stage 10 失败后重入时（含 supervisor/attempt 重试），已完成模块与蓝图均可复用；journal 的 `generate_file`/`blueprint` 摘要校验稳定通过；失败文件只重跑失败/下游，不重复成功文件。
- **触发条件**：T1 实施 S-4 前先验证 `runner` 对 stage 重试/attempt 目录的处理是否共享 `stage-10/steps.jsonl`；如 attempt 目录分离则先设计 journal 汇入/复制。
- **当前倾向**：以 S-1 稳定蓝图摘要为前提，复用 P-266 `_try_resume_module`；保持 stage 失败/退出码语义不变（不新增隐式重试）；在 `codegen_diag` 记录 file 级失败分类与 attempt 复用命中；`resume_from_journal=False` 时保持旧行为。
- **证据等级**：E1（`resume_from_journal` 默认 True 与 `_try_resume_module` 代码）+ E2（跨 attempt 目录结构尚未实测）

### 6.5 非目标（明确不做）

- 不把初始生成默认改为 SEARCH-REPLACE/diff 编辑协议；不重开 P-237 骨架；不引入 provider structured outputs/Pydantic；不引入 OpenHands/LangGraph/Temporal 框架；不接入 SynCode/grammar decoding；不引入沙箱新运行时（本批零代码）；不改 P-268/P-314/P-315/P-375/P-384/P-386/P-387 语义与门禁/退出码映射表。

## 7. 参考文献

- [S-1] The OpenHands Software Agent SDK: A Composable and Extensible Foundation for Production Agents — https://arxiv.org/html/2511.03690
- [S-2] OpenHands Docs — Context Condenser — https://docs.openhands.dev/sdk/guides/context-condenser
- [S-3] OpenHands Docs — Runtime Architecture — https://docs.openhands.dev/openhands/usage/architecture/runtime
- [S-4] SWE-agent: Agent-Computer Interfaces Enable Automated Software Engineering — https://arxiv.org/abs/2405.15793
- [S-5] Aider Docs — Supported languages (repo map) — https://aider.chat/docs/languages
- [S-6] Paul Gauthier — Building a better repository map with tree sitter — https://paulg.info/2023/10/22/repomap/
- [S-7] Aider HISTORY — edit block → search/replace block — http://raw.githubusercontent.com/Aider-AI/aider/main/HISTORY.md
- [S-8] Diff-XYZ: A Benchmark for Evaluating Diff Understanding — https://arxiv.org/abs/2510.12487v2
- [S-9] SynCode: LLM Generation with Grammar Augmentation — https://arxiv.org/pdf/2403.01632v3
- [S-10] Resilient Write: A Six-Layer Durable Write Surface for LLM Coding Agents — https://arxiv.org/pdf/2604.10842
- [S-11] CodeMonkeys: Scaling Test-Time Compute for Software Engineering — https://arxiv.org/pdf/2501.14723v2
- [S-12] Training Software Engineering Agents and Verifiers with SWE-Gym — https://arxiv.org/pdf/2412.21139
- [S-13] AI Scientists Fail Without Strong Implementation Capability — https://arxiv.org/pdf/2506.01372
- [S-14] AInsteinBench: Benchmarking Coding Agents on Scientific Repositories — https://arxiv.org/pdf/2512.21373
- [S-15] LMR-BENCH: Evaluating LLM Agent's Ability on Reproducing Language Modeling Research — https://arxiv.org/pdf/2506.17335v1
- [S-16] SciReplicate-Bench: Benchmarking LLMs in Agent-driven Algorithmic Reproduction from Research Papers — https://arxiv.org/html/2504.00255
- [S-17] MLAgentBench: Benchmarking Large Language Models as AI Research Agents — https://openreview.net/pdf?id=N9wD4RFWY0
- [S-18] Open SWE: An Open-Source Framework for Internal Coding Agents — https://www.langchain.com/blog/open-swe-an-open-source-framework-for-internal-coding-agents
- [S-19] The 9 Best Coding Agents in 2026, Ranked — https://www.openhands.dev/blog/best-coding-agents

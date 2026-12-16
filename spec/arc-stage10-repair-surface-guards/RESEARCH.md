---
id: arc-stage10-repair-surface-guards-RESEARCH
type: design
version: 1.0
status: verified
date: 2026-12-16
depends: [arc-stage10-truncated-repair-guard-DESIGN, arc-stage09-plan-recovery-DESIGN]
upstream: arc-stage10-truncated-repair-guard-DESIGN
---

# 调研：Stage 10 修复护栏——结构保全、类内编辑、事务化预验与经验指南

> **Feature**: arc-stage10-repair-surface-guards（P-376 立项批，T3 / Layer-0；零代码 / 零门禁）
> **创建日期**: 2026-12-16
> **状态**: verified（Step 1-2 调研完成；机制设计草案见 [DESIGN.md](./DESIGN.md)）
> **Spec 步骤**: Step 1-2（实施留后续 T1 批）

---

## 1. 调研目标

**核心问题**:

1. P-375 现场 Stage 10 的 `train: AttributeError: 'HierarchicalDriftMonitor' object has no attribute 'parameters'` 是单点偶发，还是机制性缺失？前几轮（P-373 / P-374 / P-375）的现场结果如何完整落档？
2. 外部论文与社区案例在「LLM 代码修复 / 编辑工具 / 验证闭环」上如何防止**部分写入、结构回归、测试过拟合**？
3. 本次现场已核对的**工具调用账本、技能注入、跨 run 经验注入、prior_success** 等机制处于什么状态，对修复护栏设计有什么输入？

## 2. 调研方法

### 2.1 使用的工具

| 工具 | 用途 | 查询 / 对象 |
|------|------|------------|
| 仓内 Grep / Read / PowerShell | 本仓代码与 C 站现场产物取证（E1） | `_probe_symbol_repair`、`_replace_symbol`、`_probe_block_edit_repair`、`_new_contract_issues`、`patch_edit`、`_cross_run_contract_rules`、`_run_lessons_summary`、`_prior_success_block`、p375 现场日志与产物 |
| WebFetch（arXiv API `export.arxiv.org/api/query?id_list=...`） | 学术文献元数据解析（标题 / 作者 / 日期 / 版本） | 2405.15793、2407.01489、2310.06770、2303.11366、2308.10144、2407.16741、2305.16291、2403.08978 |
| WebSearch | 通用检索：DOI 页面、官方文档、维护者 issue、社区帖 | Smith 2015 DOI、AutoGuide、Aider edit formats / troubleshooting / HISTORY、GitLab Duo #582842、Cursor forum #166573 |
| 外部官方文档 | 编辑格式与失败形态（T1 官方文档） | Aider docs（whole / diff / udiff）、Aider troubleshooting、Aider HISTORY |

> 说明：本轮外部取证全部为 **WebFetch arXiv API + WebSearch 页面命中**；未逐条抓取社区帖全文，属「摘要级」读数，在 §5.1 显式标注。

### 2.2 调研范围

- **时间范围**: 2015–2026（含 2015 FSE 过拟合研究与 2023–2025 LLM Agent / 代码修复）
- **领域**: 自动程序修复（APR）、LLM 编码 Agent 的接口/验证设计、Agent 经验记忆与指南生成、代码编辑工具协议
- **排除**: 与代码修复/验证无关的通用 RAG、模型训练方法；非英文来源

### 2.3 调研档位（S0 / S1 / S2）

- **档位**: **S2 探索型**（新失败模式 + 方法学选择 + 跨生态案例）
- **最小来源**: 外部 ≥5 条且 ≥1 条 T1；**实际**: 外部 14 条（T1 论文 8 篇 arXiv + 1 篇 FSE/ACM DOI + 3 份 Aider 官方文档/源码，T2 维护者 issue 1 条，T3 社区帖 1 条）
- **豁免说明**（S1 必填）: 不适用（本批非 S1；现场 E1 与外部 S2 证据并存）

### 2.4 降级链

| 目标通道 | 实际走到 | 结果 |
|---------|---------|------|
| 学术检索（`mcp_paper-search` / `mcp_scholar-mirror`） | WebFetch 直连 arXiv API（`id_list` 精确查询） | 8/8 论文元数据命中；未做系统综述式全量检索，未调用 `mcp_paper-search`、`mcp_stackexchange`（后者未检索，属未取证声明） |
| 通用检索 / 抓取（WebSearch / WebFetch） | WebSearch 命中官方文档、DOI 页、维护者 issue、社区帖 | 4 类页面命中；社区帖仅读搜索摘要，未逐页全文回抓 |
| 本仓检索（Grep / Read） | 直接读源码与 C 站产物 | 全部内部锚点命中（E1 读数见 §3.1） |

### 2.5 标准工具复用检查（立项前置）

| 问题域 | 候选标准工具 | 接入成本 | 许可 / 离线约束 | 判定 |
|--------|-------------|---------|----------------|------|
| 替换前后类表面/继承/属性 diff | Python 标准库 `ast` + 既有 `contract_delta_problems` / `_new_contract_issues` 骨架（[_code_generation.py](../../researchclaw/pipeline/stage_impls/_code_generation.py#L993-L1024)） | 低 | stdlib / 仓内已有，无新增依赖 | **组合复用（推荐）** |
| 类级静态规则（缺 super、参数不符等） | pylint（仓内 optional extra `lint = ["pylint>=3.0"]`，[pyproject.toml](../../pyproject.toml#L22)）、pyright | 中 | 非运行时依赖；离线需额外安装；只查静态规则，**不做替换前后成员面 diff** | 不接入运行时（开发期可选辅助） |
| CST 局部改写（保留未改成员） | LibCST / Bowler（第三方 CST 库，MIT） | 中 | **需新增第三方依赖**（pyproject 无 libcst）；违反「零新增依赖」 | 自研基于 `ast` 的小增量（拒绝新增依赖） |
| 编辑协议（搜索/替换、局部块编辑） | 仓内 `patch_edit.py`（`@@EDIT` / `@@INSERT`）+ Aider search/replace 协议（[Aider edit formats](https://aider.chat/docs/more/edit-formats.html)） | 低 | 已存在；Aider 仅参考协议，不引入 | **组合复用（扩展类内 anchor）** |
| 修复候选的环境验证 | 仓内 `run_probe` / `integration_probe`；SWE-bench / Agentless 的 validate-before-accept 设计（临时环境验证后接受） | 低–中 | 已存在（sandbox）；无新增依赖 | **组合复用（临时目录预验 + 事务化）** |
| 经验指南生成 | 无直接可复用库；AutoGuide 的「条件化指南」结构可作参考（[arXiv:2403.08978](https://arxiv.org/abs/2403.08978)） | 中 | 纯文本/提示词层，不新增依赖 | 自研文本结构（条件→规则） |

- **自研理由**（判定为自研时必填）：现有 pylint/pyright/ruff 不提供「一次替换相对于原类的成员集/基类/类属性是否丢失」的跨版本 diff；LibCST/Bowler 提供 CST 能力但需新增依赖且仍要自写不变式判定。最小实现可复用 stdlib `ast` 与既有 `contract_delta_problems` 骨架。
- **未采用工具的证据**：pylint 仅 dev optional extra（[pyproject.toml](../../pyproject.toml#L22)）；LibCST/Bowler 不在依赖清单（[pyproject.toml](../../pyproject.toml#L6-L14) 零新增依赖约束）；Aider 是外部应用，只借鉴其 search/replace 经验（[HISTORY](https://raw.githubusercontent.com/Aider-AI/aider/main/HISTORY.md)）。

## 3. 调研发现

### 3.1 前几轮现场调研落档（内部 E1）

#### 3.1.1 四轮现场链总表（C 站 `seaviv`，`<C_STATION_HOST>`）

| 轮次 / run | 范围 | 结果 | 根因 / 关键读数 | 处置批 |
|---|---|---|---|---|
| P-373 `p373-onsite-stage10` | Stage 10 单跑（main 源码树） | FAILED，**3726.3 s**、attempts 27、16 LLM calls、3 sandbox | U-3 门在 evidence 后被执行：`identifiability_report.json` `status=fail`、`codes=[identifiability_control_not_in_plan]`（controls 指向 `positive_control`/`negative_control`，不在 `plan_conditions` 的 7 个名字内）；`exit_class=unidentifiable` **不重试** ✓ | P-373（执行面验证本身） |
| P-374 `p373-onsite-s09-10` | 从 Stage 09 起（新 run，p346 副本 + 清空 stage-09/10） | Stage 09 **PAUSED 96.1 s**（`unidentifiable_design`）；Stage 10 未启动 | 主调用 `max_tokens=4096` 被截断（6288 prompt → 4096 completion、`finish_reason=length`、73.76 s、响应 4115 字符）→ BUG-12 严格重试只回 8 个列表键（143 → 1616、22.21 s）→ `plan_meta.json`：`missing_unrecoverable=[controls.positive, controls.negative, ground_truth.definition]`、`missing_recoverable=[power.seeds, metric_definition.tolerance]`、`received_keys` 仅 8 个 | P-374（`arc-stage09-plan-recovery`） |
| P-374 部署后 `p374-onsite-s09-10` | Stage 09→10 完整闭环（`arc-p374-src`） | Stage 09 **DONE 177.0 s**（0 USD、99,877 tokens，verdict=pass）；Stage 10 **FAILED 5748.6 s** | Stage 09：主调用 8192 仍截断（5167 字符）→ 严格重试（新 12 键 schema）产出完整计划，`controls`/`ground_truth`/`metric_definition`/`power` 齐，12 条件裁剪为 8；Stage 10 在 `probe` 门 `probe_contract` 失败：`ImportError: cannot import name 'CUSUMMonitor' from 'methods'`；`methods.py` 569 行止于 `self.use_fre`（21,823 B）；`repair_trace` `project_repair` 截断（49,396 字符、completion 40,960、finish length、`truncated=true`）仍 accepted 4 文件 | P-375（`arc-stage10-truncated-repair-guard`） |
| P-375 部署后 `p375-onsite-stage10` | Stage 10 重跑（复用 p374 run 的 Stage 09 计划；`arc-p375-src`） | **FAILED 7256.6 s**、attempts 28、`exit_class=probe_contract`（不重试）；gate 记录仅 `alignment=warn` → `metric_scan=pass` → `smoke=pass` → `probe=fail`；无 evidence/identifiability/grant、无 `identifiability_report.json` | P-375 防护现场生效（15:05:03 `reply still truncated — rejecting the whole reply instead of merging partial files`，`project_repair` accepted=[] rejected=全部）；但 probe 修复 3 轮内 `_probe_symbol_repair` 于 15:44:38 只替换 `BaseMonitor`：模型生成的新类变成**普通类**、丢掉 `nn.Module` 继承与全部 helper 方法（`_as_batch`/`_bool_mask`/`_tau_kl_screen`/`_frechet_adjoint`/`_cusum_score`/`_ewma_score`/`embed` 等），写入 `methods.py` 后 probe 在 `train` 步 `model.parameters()` 抛 `AttributeError` → 预算耗尽 | 本批 P-376 立项调研 |

#### 3.1.2 P-375 现场失败链（根因分析与单点/机制判定）

- **直接失败**：`methods.py` 最终版（10,752 字符）`train_model`（L281-323）构造 `HierarchicalDriftMonitor` 后调用 `model.parameters()`；最终 `BaseMonitor`（L49-133）是**普通类且只剩 5 个方法**，无 `parameters()`；子类 `forward` 还引用已丢失的 `_as_batch` 等（即便 train 通过后续也会炸）。
- **对照 CodeAgent 产物**：`agent_runs/attempt_003/methods.py`（13,741 字符）为 `class BaseMonitor(nn.Module)`，含 `fit/predict/_as_batch/_bool_mask/_ensure_baseline/_pad_time/_tau_kl_screen/_frechet_adjoint/_adjoint_state/_euclidean_drift/_cusum_score/_ewma_score`（C 站 `agent_runs/attempt_003` 快照）；`CONDITION_CLASSES` 与 `train_model`（调用 `model.parameters()`）原已存在。
- **退化路径**：
  1. 14:55:58 16 个 critical 警告触发修复；14:55–15:05 `project_repair` 响应截断 → **P-375 整包拒绝**，文件保持 attempt_003；
  2. 15:05 对齐门 `misaligned`：`blueprint_symbol_missing: methods.py: CONDITION_CLASSES`、`core_monitor_missing`；因 `alignment_quality` 仅软 warn（15:28:04 记录）；
  3. 15:07–15:28 entrypoint 修复 attempt 1 被拒（语法错误 + 声明名缺失），回退 last-good `main.py`（10,356 字符）；
  4. 15:28–15:44 probe 修复 3 轮预算：round 1 block-edit `anchor_missing: top-level definition '_bool_mask' not found`（`_bool_mask` 是类内方法，`patch_edit` anchor 只解析顶层 `tree.body`）；round 2/3 block-edit `protocol_violation: needs ---OLD--- and ---NEW---`；随后 `_probe_symbol_repair` 15:44:38「replaced `BaseMonitor` only」；
  5. 15:44:39 probe `train` 步失败，3 轮预算耗尽 → `probe_contract`。
- **机制性缺失判定**（**主要是机制缺口，不能只当单点偶发**）：
  1. `_probe_symbol_repair`（[_code_generation.py L866-902](../../researchclaw/pipeline/stage_impls/_code_generation.py#L866-L902)）要求模型「只重写顶层定义 `symbol`」，`_replace_symbol`（[L825-863](../../researchclaw/pipeline/stage_impls/_code_generation.py#L825-L863)）整块替换该类；只校验语法可解析 + 替换定义了该符号，**不校验原类的成员集/基类/类属性是否保留**；
  2. `_new_contract_issues`（[L993-1024](../../researchclaw/pipeline/stage_impls/_code_generation.py#L993-L1024)）只覆盖语法/entrypoint/模块级 import 缺失/data-entry/call-site/蓝图声明符号；不覆盖类方法/继承/属性（`nn.Module` 与 `parameters()` 消失不可见）；
  3. `_probe_block_edit_repair`（[L766-779](../../researchclaw/pipeline/stage_impls/_code_generation.py#L766-L779)）+ `patch_edit._insert_after`（[patch_edit.py L206-231](../../researchclaw/pipeline/patch_edit.py#L206-L231)）anchor 只认顶层定义，**类内方法不可用**（`anchor_missing: '_bool_mask'`），迫使升级到无保护的整符号替换；
  4. probe 步骤顺序中 `train` 位于 monitor 检查之前，回归被掩盖为 `parameters` 错误；3 轮修复 `issue_digest` 相同（`sha256:89b20d16…`）未触发「修复引入回归」回滚；
  5. 对齐门的 `core_monitor_missing` 预警只是软 warn，未进入修复输入/硬拦截。

#### 3.1.3 机制核对：工具调用 / 技能 / 跨 run 经验注入

| 机制 | P-375 现场实测读数 | 判定 |
|---|---|---|
| `tool_events.jsonl` 账本（[tool_events.py](../../researchclaw/pipeline/tool_events.py#L32)、[research_tools.py L318-342](../../researchclaw/agents/research_tools.py#L318-L342)） | run 根共 4 条：seq 1-2 为复制进来的 p374 记录；**seq 3-4 为本次新增 `search_arxiv`**（2026-12-16T05:44:29Z，queries `liquid neural networks time series dynamical systems` / `...forecasting`，status=ok，hits=10，elapsed 2.36/1.32 s，有 `result_digest`） | ✅ 生效（仅覆盖 research tools；修复决策事件未入账本） |
| Code search agent | `Code search started`；8 API calls、7 patterns、2 repos、0 snippets；`GITHUB_TOKEN is not set` → `code_search_skipped_no_token`；3 次查询中 2 次 0 repos | ⚠️ 运行但降级 |
| `research_evidence.json` | 2 claims / 17 sources（2 个 GitHub repo T3 + 15 个 arXiv T1）；1 issue：`claims[0]: needs >=1 T1 source`（T3-only code-search claim，按 P-313 不 fail-close） | ✅ |
| 技能注入 | 22 skills from 2 sources；`Stage 10: skills overlay injected (1229 chars)`；`[CodeAgent] Injected matched skills into blueprint prompt` | ✅ 生效 |
| 跨 run 契约规则 + 经验召回（`_cross_run_contract_rules`，[_code_generation.py L585-614](../../researchclaw/pipeline/stage_impls/_code_generation.py#L585-L614)） | 用同版本函数对 p375 run 实算：**1441 字符** = 5 条 curated 规则 + 3 条 same project/topic 召回教训（p374 `integration_probe … CUSUMMonitor` files `main.py, methods.py`；`identifiability_control_not_in_plan`；以及本 run 结束后追加的 `train AttributeError ... parameters`）。durable store `~/arc-runs/.researchclaw/memory/lessons/8b2764…jsonl` 77 条（stage10=70、stage9=2、stage12=5）。通过 `pkg_hint` 进入 CodeAgent `generate_single_file`（[code_agent.py L2034](../../researchclaw/pipeline/code_agent.py#L2034)） | ✅ 生效，但为原始失败摘要；未阻止新失败 |
| run 内教训摘要（`_run_lessons_summary`，[L616-660](../../researchclaw/pipeline/stage_impls/_code_generation.py#L616-L660)） | 实算 **1169 字符**（run 内 `evolution/lessons.jsonl` 50 条 = 继承 48 + 本次 2 条）；注入 per-file validation repair（[L3617](../../researchclaw/pipeline/stage_impls/_code_generation.py#L3617)）与 probe repair（[L4984](../../researchclaw/pipeline/stage_impls/_code_generation.py#L4984)）；**CodeAgent 内部 exec-fix / Phase 4 review 不调用** | ⚠️ 部分生效（修复后半段才注入） |
| `_prior_success_block`（[L662-686](../../researchclaw/pipeline/stage_impls/_code_generation.py#L662-L686)） | 实算 **0 字符**：store 仅有 p343 成功指纹（metric=`Change-point detection F1 score`），本次 run metric=`precision` **不匹配** | ⚠️ 机制通但本次为空（检索键过窄） |
| 教训自记录 | run 结束 `Appended 2 lessons to evolution store`；durable store 末 2 行即本次 `train AttributeError ... parameters` | ✅ 闭环自记录生效（下次可召回） |

### 3.2 外部社区案例与文献

#### 3.2.1 T1 一手论文：LLM 代码修复 / 验证闭环

| # | 来源 | ID / 版本 | Layer / 日期 | 关键结论 | 与本 feature 的相关性 |
|---|---|---|---|---|---|
| E-1 | Yang et al., **SWE-agent: Agent-Computer Interfaces Enable Automated Software Engineering** | arXiv:2405.15793v3；2024-05-06 发布 / 2024-11-11 更新 | T1（论文）；✅ 元数据命中 | 为 LM Agent 设计专门的 Agent-Computer Interface（ACI）；接口设计显著影响其创建/编辑代码与修复任务表现（摘要级） | 我们缺的正是「编辑/修复接口级护栏」：ACI 层应拦住破坏性/不完整写入，而非只靠模型自律 |
| E-2 | Xia et al., **Agentless: Demystifying LLM-based Software Engineering Agents** | arXiv:2407.01489v2；2024-07-01 发布 / 2024-10-29 更新 | T1（论文）；✅ 元数据命中 | 质疑复杂自主 agent 的必要性，提出更简单的软件工程 agent 流程（摘要级：localize → repair → validate 三段式） | 修复后必须有独立 validate 阶段；对应我们的「候选 probe 预验 + 事务化写入」 |
| E-3 | Jimenez et al., **SWE-bench: Can Language Models Resolve Real-World GitHub Issues?** | arXiv:2310.06770v3；2023-10-10 发布 / 2024-11-11 更新 | T1（论文）；✅ 元数据命中 | 2,294 个真实 GitHub issue 任务、12 个 Python 仓库；模型需编辑代码库解决 issue | 真实代码库验证必须覆盖「不破坏已有行为」的回归集（SWE-bench 用 FAIL→PASS 与 PASS→PASS 测试） |
| E-4 | Smith, Barr, Le Goues, Brun, **Is the Cure Worse Than the Disease? Overfitting in Automated Program Repair** | DOI:10.1145/2786805.2786825（ESEC/FSE 2015, pp. 532-543） | T1（论文）；✅ 检索命中 ACM 页 | 生成-验证式修复常对训练测试集**过拟合**：GenProg / TrpAutoRepair 补丁中位数仅通过 75.0% 独立 held-out 测试；可能修好训练测试却破坏未充分测试的功能 | 单一 probe/测试不可作唯一正确性判据；接受修复前必须检查既有通过步骤/契约不回归 |
| E-5 | Wang et al., **OpenHands: An Open Platform for AI Software Developers as Generalist Agents** | arXiv:2407.16741v3；2024-07-23 发布 / 2025-04-18 更新 | T1（论文）；✅ 元数据命中 | 面向 AI 开发者的平台：写代码、命令行交互、浏览网页；沙箱化运行时与工具生态（摘要级） | 工具调用/沙箱/事件留痕的体系化参考；对应我们 tool_events 覆盖不全与决策事件缺失 |

#### 3.2.2 T1 一手论文：经验记忆 / 指南生成（对应跨 run 经验注入）

| # | 来源 | ID / 版本 | Layer / 日期 | 关键结论 | 与本 feature 的相关性 |
|---|---|---|---|---|---|
| E-6 | Shinn et al., **Reflexion: Language Agents with Verbal Reinforcement Learning** | arXiv:2303.11366v4；2023-03-20 发布 / 2023-10-10 更新 | T1（论文）；✅ 元数据命中 | 不更新权重，靠语言反馈自我反思并把反思文本存入 episodic memory，用于后续 trial 改进决策（摘要级） | 我们「失败教训 → lessons store → 下轮 prompt」正是 Reflexion 形态；但需要高质量反馈与反思抽象，不能只是原始报错串 |
| E-7 | Zhao et al., **ExpeL: LLM Agents Are Experiential Learners** | arXiv:2308.10144v3；2023-08-20 发布 / 2024-12-20 更新 | T1（论文）；✅ 元数据命中 | 不微调参数，通过跨任务经验收集/利用让 LLM agent 从经验中学习（摘要级） | durable lessons 库 + 召回机制的同类设计；经验检索的相关性与结构化是关键 |
| E-8 | Fu et al., **AutoGuide: Automated Generation and Selection of Context-Aware Guidelines for Large Language Model Agents** | arXiv:2403.08978v2；2024-03-13 发布 / 2024-12-03 更新；NeurIPS 2024 | T1（论文）；✅ 元数据命中 | 从离线经验自动生成**上下文感知指南**（简洁自然语言 + 条件结构，明确适用 context），测试时按当前状态检索并注入，优于 demonstration-only ICL（摘要级） | 我们的 `_run_lessons_summary` 是裸失败摘要；应升级为「触发条件 → 护栏规则」的 condition-structured guidelines |
| E-9 | Wang et al., **Voyager: An Open-Ended Embodied Agent with Large Language Models** | arXiv:2305.16291v2；2023-05-25 发布 / 2023-10-19 更新 | T1（论文）；✅ 元数据命中 | 可执行代码的持续增长 skill library + 环境反馈/执行错误/自验证驱动的迭代 prompt（摘要级） | 技能/经验库检索应存储可复用、可验证的「技能/规则」，而非仅失败文本 |

#### 3.2.3 T1 官方文档 / 源码：Aider 编辑协议与失败形态

| # | 来源 | URL | Layer / 日期 | 关键结论 | 相关性 |
|---|---|---|---|---|---|
| E-10 | Aider **Edit formats** 文档 | [aider.chat/docs/more/edit-formats.html](https://aider.chat/docs/more/edit-formats.html) | T1（官方文档）；检索 2026-12-16，摘要级 | `whole` 格式要求 LLM 返回完整文件（慢且贵）；`diff` 用 search/replace 块，只输出改动 | 整文件重写成本高/易截断；局部 search/replace 是社区主流，但精确匹配脆弱 |
| E-11 | Aider **File editing problems** 文档 | [aider.chat/docs/troubleshooting/edit-errors.html](https://aider.chat/docs/troubleshooting/edit-errors.html) | T1（官方文档）；检索 2026-12-16，摘要级 | LLM 常不遵守编辑格式导致 `Failed to apply edit`；工具需费力兼容「almost correct」的编辑块 | 对应我们的 block-edit `protocol_violation`（`needs ---OLD--- and ---NEW---`）与新编辑协议鲁棒性 |
| E-12 | Aider **HISTORY.md**（v0.16.0） | [raw.githubusercontent.com/Aider-AI/aider/main/HISTORY.md](https://raw.githubusercontent.com/Aider-AI/aider/main/HISTORY.md) | T1（源码仓文档）；检索 2026-12-16，摘要级 | Aider v0.16.0「Switched from 'edit block' to 'search/replace block', which reduced malformed edit blocks」，基准 66.2% 无回归；同版引入 tree-sitter repo map | 社区实证：编辑格式选择直接影响 malformed/部分写入率；结构解析（tree-sitter）用于 repo map |

#### 3.2.4 T2 / T3 社区案例：编辑工具截断 / 静默数据丢失

| # | 来源 | URL / ID | Layer / 日期 | 关键结论 | 相关性 |
|---|---|---|---|---|---|
| E-13 | GitLab.org issue **#582842 — Classic Duo Chat - Code Fix Command Output Truncated** | [gitlab.com/gitlab-org/gitlab/-/issues/582842](https://gitlab.com/gitlab-org/gitlab/-/issues/582842) | T2（维护者 issue tracker）；检索 2026-12-16，摘要级 | GitLab Duo 对大文件做 Code Fix 时输出在函数中途截断，不提供完整修复也不给摘要；后续类似 issue 通过分块输出/只改单区域规避 | 与 p374 的 `methods.py` 截断同形态：长文件整块/整文件修复必然遇到 token 截断 |
| E-14 | Cursor Forum **Agent StrReplace truncates files > 8 MiB (silent data loss)** #166573 | [forum.cursor.com/t/…/166573/9](https://forum.cursor.com/t/agent-strreplace-truncates-files-8-mib-silent-data-loss/166573/9) | T3（社区论坛，含工作人员回复）；检索 2026-12-16，摘要级 | 修复前 StrReplace / MultiStrReplace / ApplyPatch 对 >8 MiB 文件会截断文件却仍报告成功（静默数据丢失）；后改为拒绝编辑并给出明确错误、保持原文件不变 | 直接对应本仓缺陷：截断/部分编辑必须**拒绝写入并保留原文件**，不得静默接受 |

### 3.3 发现的空白

1. 现有工程实践与文献普遍强调「validate before accept / 回归测试 / 拒绝部分写入」，但**没有可直接落地的标准组件**检查「单个类符号被 LLM 整体重写后，基类/方法集/属性是否保留」；需在仓内 `ast` + 既有契约骨架上补最小增量。
2. 开源编辑协议（Aider search/replace、block-edit）在「类内方法 anchor」上支持的粒度不足（顶层与类内方法没有统一寻址），导致安全路径不可用时退化到危险整符号替换；该缺口在社区工具中亦以「只改单区域/结构解析」等经验处理（E-10..E-12）。
3. 跨 run 经验注入的现有实现是「失败字符串 + 全量召回」，缺少 AutoGuide 式条件化指南 / 触发条件与验证状态；`prior_success` 依赖 metric 精确相等，现场出现空召回（E-6..E-8 + §3.1.3）。

## 4. 综合分析

### 4.1 关键发现总结

1. **P-375 失败不是单点，是机制性缺失**：触发于一次模型改写（丢方法/基类），但 `_probe_symbol_repair` 整符号替换无「原类表面保全」校验、`_new_contract_issues` 不覆盖类成员/继承、安全 block-edit 无法编辑类内方法、以及 probe/repair 循环缺少写入前回归复验——四者叠加使同类失败必然可复现（§3.1.2）。[置信度: ★★★★★，E1]
2. **「拒绝部分写入 + 验证后接受」是外部共识形态**：SWE-bench/Agentless 的验证闭环（E-2/E-3）、SWE-agent 的 ACI 接口护栏（E-1）、Aider 文档/历史（E-10..E-12）、GitLab Duo 截断 issue（E-13）与 Cursor 静默截断事故（E-14）都指向「编辑工具必须在写入边界检查完整性/结构，不合格就拒绝并保留原文件」。[置信度: ★★★★☆，外部 T1/T2/T3 + 本仓 P-375 现场]
3. **单一验证 ≠ 正确性保证**：Smith 2015（E-4）证明对单一测试集过拟合的修复常破坏未覆盖功能（中位仅通过 75.0% held-out）；对应本仓：probe 过了 `train` 步不代表 monitor 契约/既有通过步骤没坏——需要候选预验并对比「修复前通过步骤/失败步骤」。[置信度: ★★★★☆，T1]
4. **跨 run 经验注入已接通但停留在「原始失败摘要」形态**：现场实测 `_cross_run_contract_rules` 1441 字符（含 p374 CUSUMMonitor 教训）、`_run_lessons_summary` 1169 字符确有注入；`_prior_success_block` 因 metric 精确匹配失败为空（§3.1.3）。外部 Reflexion / ExpeL / AutoGuide（E-6..E-8）表明应做**条件化指南 + 可靠反馈**；当前召回未能阻止本次新失败（新失败不在旧教训里），且 CodeAgent 内部 exec-fix/review 不消费 run 教训。[置信度: ★★★★☆，E1 + 外部 T1]
5. **工具调用/技能/事件记录生效但不完整**：`tool_events.jsonl` 有 4 条（本次新增 2 条 `search_arxiv`，status=ok、hits=10）；code search 因无 `GITHUB_TOKEN` 降级；skills overlay 1229 字符已注入；但修复决策（接受/拒绝/回滚/预验）未进入统一事件账本，只在 `repair_trace.jsonl`，且 `tool_events` 无 repair 类型事件。[置信度: ★★★★★，E1]

### 4.2 技术 landscape

| 方案 | 做法 | 局限 |
|---|---|---|
| 整文件重写 + 截断拒绝（本仓 P-267 / P-375 现状） | 修复回复必须完整、可解析；截断整包丢弃 | 长文件（20–40 KB）在本地模型上频繁截断（p374/p375 均命中），有效修复率低 |
| 块编辑（`@@EDIT` / `@@INSERT` / Aider search/replace） | 只改匹配的片段，保留其余字节 | 精确匹配脆弱（Aider E-11）；本仓 anchor 仅顶层定义，类内方法不可用（`anchor_missing: '_bool_mask'`） |
| 整符号重写（P-311 `_replace_symbol`） | 替换单个顶层类/函数，其余行不动 | 无成员面/基类校验，可静默丢方法（本次事故）；对基础类/共享 helper 风险最高 |
| 外部 CST 工具（LibCST/Bowler/tree-sitter） | 结构化改写保留未改成员 | 需新增第三方依赖（违零新增依赖）；仍需自写不变式判定与验证 |
| 修复后测试验证（SWE-bench/Agentless/SWE-agent ACI） | validate-before-accept / 回归测试集 | 需要可运行 oracle 与成本预算；probe 是现成 oracle 但尚未被用于「写入前候选预验」 |
| 经验/指南注入（Reflexion/ExpeL/AutoGuide） | 轨迹反思/经验池/条件化指南 | 依赖高质量结构化与检索；裸日志召回噪声大、可迁移性弱 |

### 4.3 研究空白

- **本仓可填补缺口**：在 `_replace_symbol` / `_probe_symbol_repair` 写入前增加「类表面不变式」检查（基类/方法集/类属性保留）；把 `patch_edit` anchor 扩展到类内方法；为 probe 修复候选增加**临时目录预验 + 回归比较 + 事务化提交**；将经验注入从裸摘要升级为条件化指南并修 metric 键匹配；将修复决策纳入统一事件账本。

## 5. 幻觉抑制审查（Step 2 Review）

### 5.1 文献验证

| 引用 | ID / URL | 验证方式 | 状态 |
|---|---|---|---|
| SWE-agent | arXiv:2405.15793v3 | WebFetch arXiv API 元数据（标题/首作者/日期/更新日期一致） | ✅ 已验证 |
| Agentless | arXiv:2407.01489v2 | 同上 | ✅ 已验证 |
| SWE-bench | arXiv:2310.06770v3 | 同上 | ✅ 已验证 |
| Reflexion | arXiv:2303.11366v4 | 同上 | ✅ 已验证 |
| ExpeL | arXiv:2308.10144v3 | 同上 | ✅ 已验证 |
| AutoGuide | arXiv:2403.08978v2 | 同上（初次误查 2406.08979=Multi-Agent Cross-Team Orchestration，已纠偏回 2403.08978 并核对标题/作者/日期） | ✅ 已验证 |
| OpenHands | arXiv:2407.16741v3 | 同上 | ✅ 已验证 |
| Voyager | arXiv:2305.16291v2 | 同上 | ✅ 已验证 |
| Smith et al. 2015 | DOI:10.1145/2786805.2786825 | WebSearch 命中 ACM DL 页面（标题/会议/年份/页码 532-543 一致） | ✅ 已验证 |
| Aider Edit formats | URL 见 §3.2.3 | WebSearch 命中官方页面（whole / diff 描述一致） | ✅ 已验证（摘要级） |
| Aider troubleshooting | URL 见 §3.2.3 | WebSearch 命中官方页面（Failed to apply edit 描述一致） | ✅ 已验证（摘要级） |
| Aider HISTORY.md | URL 见 §3.2.3 | WebSearch 命中 v0.16.0 条目（edit block → search/replace，66.2% 无回归） | ✅ 已验证（摘要级） |
| GitLab issue #582842 | URL 见 §3.2.4 | WebSearch 命中 issue 页面摘要（大文件 code fix 输出中途截断） | ✅ 已验证（摘要级，未全文回抓） |
| Cursor forum #166573 | URL 见 §3.2.4 | WebSearch 命中帖子摘要（含工作人员回复：改为拒绝编辑并保留原文件） | ✅ 已验证（摘要级，未全文回抓） |

> 注：所有外部文献结论只用于设计输入与反例发现；不用于门禁判据。L4 社区帖为摘要级读数，未作为「最佳实践」唯一依据（有 E-1..E-12 的一手/官方来源交叉支撑）。

### 5.2 技术声明验证

| 声明 | 来源 | 验证状态 |
|---|---|---|
| P-375 `_probe_symbol_repair` 替换 BaseMonitor 丢 `nn.Module`/helper，probe 因 `parameters()` 失败 | C 站 p375 现场 `probe_report.json`、`integration_probe.json`、日志 15:44:38-39、attempt_003/final `methods.py` 对比 | ✅ E1 |
| 现场 p374 的 `methods.py` 截断来自 `project_repair` 截断回复被合并 | C 站 p374 现场 `repair_trace.jsonl`（accepted 4、truncated=true、completion 40960）与 P-375 修复 | ✅ E1 |
| `_cross_run_contract_rules`/`_run_lessons_summary`/`_prior_success_block` 的实际输出长度与召回内容 | C 站逐函数实测（1441 / 1169 / 0 字符；store 77 条；recall hits 3） | ✅ E1 |
| 截断/部分编辑会静默丢数据，修复应优先拒绝并保留原文件 | E-14 Cursor 帖、E-13 GitLab issue、E-11 Aider 文档 + E-1/E-2/E-3 验证闭环 | ✅ 外部摘要级 + 本仓 E1 事故链 |
| 单一测试集的修复会过拟合、需独立评测 | E-4 Smith 2015（中位 75.0% held-out、可能破坏未测试功能） | ✅ 摘要级（页面摘要含原文数字） |

### 5.3 待修正项

- [x] 纠正 AutoGuide 的 arXiv 号（2406.08979 → 2403.08978）；写参考文献时以元数据表为准。
- [ ] 外部社区帖（E-13/E-14）未做全文回抓；仅以页面摘要支撑，后续实施批如需引用具体字段须回原文。
- [ ] Agentless / SWE-agent 的细节只读摘要，未逐节核对正文内部实现；设计中只做方法论级引用。

## 6. 对设计的输入

### 6.1 可用的技术方案

| 编号 | 方案 | 依据 |
|---|---|---|
| G-1 | 符号替换的结构保全校验：替换前后用 `ast` 提取目标类的基类/方法集/类属性，要求原有成员面不丢失（或显式允许策略），否则拒绝写入 | §3.1.2 机制缺失 1/2；E-14 拒绝部分写入；§2.5 组合复用 |
| G-2 | 类内方法级 anchor：`patch_edit` 支持 `Class.method` / 类内定义定位，block-edit 可精确修改类内方法（不再被迫升级整符号替换） | §3.1.2 机制缺失 3；E-11/E-12 搜索替换与协议鲁棒性 |
| G-3 | 候选预验（事务化）：把候选 `files` 写到临时目录/快照，先跑 probe（或该 probe 的失败步骤 + 既有通过步骤回归），通过才提交 `exp_dir`；失败回滚保留原文件 | E-2 validate-before-accept；E-3 FAIL→PASS + PASS→PASS；E-4 单一测试过拟合 |
| G-4 | 修复环路回归识别与可观测：记录每个候选相对当前快照的回归（失败步骤集合/issue_digest 变化）；回归即拒绝/回滚，不把坏文件留在交付集；`repair_trace` 增显式 accept/reject/rollback 结论 | §3.1.2 机制缺失 4；E-1 ACI 护栏 |
| G-5 | 经验注入与事件账本增强：失败教训结构化（条件→规则/不变式）、修复路径也注入；`_prior_success_block` metric 归一/多键匹配；修复决策事件进入统一事件账本（或明确的 repair_decisions 记录） | §3.1.3 实测（1441/1169/0；recall 3 hits；工具账本仅 research tools）；E-6..E-8、E-5 |

### 6.2 关键约束

- **零新增第三方依赖**：[pyproject.toml](../../pyproject.toml#L6-L14) 的运行依赖已含 `pyyaml/rich/arxiv/numpy/jsonschema`；不得引入 LibCST/tree-sitter 等新库（只做设计与后续自研）。
- **不改 U-1..U-5 判据与 P-373/P-374/P-375 已验证防护**：D-7 条件集、B/C 档语义、截断整包拒绝保持。
- **不改门禁语义**：本 feature 作用于 Stage 10 运行时修复路径（不是 pre-commit/CI 门禁）；未来实施不新增/弱化任何门禁（若涉及则另批 T1 评审）。
- **可回退**：每个单元保留独立回退点（后续实施批需在 IMPLEMENTATION/CHECKLIST 中逐项写明）。

### 6.3 风险

- 结构保全校验过严（如禁止任何方法重命名）会误拒合法重构；需白名单/仅对 `_probe_symbol_repair` 的「同一符号重写」场景施加。
- 候选 probe 预验可能显著增加修复轮耗时（本地模型 probe 0.5–10 s 量级 + 模型修复调用 1–5 min），需预算上限与只复验关键步骤策略。
- 经验/工具账本增强涉及文本格式与旧 run 兼容（新字段可选，旧文件可读）。
- 外部案例多为社区帖/摘要级证据；仅作方向性输入，实施批须以本仓 E1 回归测试为准。

### 6.4 未决项登记（四元块）

- **U-1 候选预验的成本与回滚粒度**
  - **判据**：实施批在真实 run 上记录每次候选预验耗时与回滚次数；若单次预验超过预算或回滚率异常，则调整只复验失败步骤+已通过步骤
  - **触发条件**：实施批首次 T1 现场 run 或回归测试 bench（≥3 次修复轮）
  - **当前倾向**：临时目录预验 + 只跑 probe 失败步骤及其前置已通过步骤；超时回退为「拒绝不提交」
  - **证据等级**：E2（设计推断）→ 待实施 E1

- **U-2 条件化经验指南的收益**
  - **判据**：同类修复失败在实施后 ≥3 个现场 run 中复现率下降（对齐 AutoGuide 条件化指南形态）
  - **触发条件**：实施后完成 ≥3 次 Stage 10 现场 run（或专门回放）
  - **当前倾向**：把 lessons 摘要为「context → guardrail」短规则 + 保留原始证据 id；不改变 lessons 存储格式的必填字段
  - **证据等级**：待核（外部 T1 摘要级 + 本仓 E1 现状）

- **U-3 metric 键归一与 prior_success 检索**
  - **判据**：`_prior_success_block` 在 metric 同义/大小写/描述差异下可命中已知同主题成功指纹（本次 `precision` vs `Change-point detection F1 score` 为空）
  - **触发条件**：实施批修改 `_prior_success_block` 后，对 store 内 p343 指纹做离线单测命中
  - **当前倾向**：规范化 metric（小写/token 子集/别名表）或按 topic+stage 兜底召回并标注不确定
  - **证据等级**：E1（现场空召回读数）+ 待实施

## 7. 参考文献

### 一手论文 / 标准（T1）

- Yang, J., Jimenez, C. E., Wettig, A., et al. (2024). *SWE-agent: Agent-Computer Interfaces Enable Automated Software Engineering.* arXiv:2405.15793v3. https://arxiv.org/abs/2405.15793
- Xia, C. S., Deng, Y., Dunn, S., et al. (2024). *Agentless: Demystifying LLM-based Software Engineering Agents.* arXiv:2407.01489v2. https://arxiv.org/abs/2407.01489
- Jimenez, C. E., Yang, J., Wettig, A., et al. (2023). *SWE-bench: Can Language Models Resolve Real-World GitHub Issues?* arXiv:2310.06770v3. https://arxiv.org/abs/2310.06770
- Smith, E. K., Barr, E. T., Le Goues, C., Brun, Y. (2015). *Is the Cure Worse Than the Disease? Overfitting in Automated Program Repair.* ESEC/FSE 2015, pp. 532-543. DOI:10.1145/2786805.2786825. https://doi.org/10.1145/2786805.2786825
- Shinn, N., Cassano, F., Berman, E., et al. (2023). *Reflexion: Language Agents with Verbal Reinforcement Learning.* arXiv:2303.11366v4. https://arxiv.org/abs/2303.11366
- Zhao, A., Huang, D., Xu, Q., et al. (2023). *ExpeL: LLM Agents Are Experiential Learners.* arXiv:2308.10144v3. https://arxiv.org/abs/2308.10144
- Fu, Y., Kim, D.-K., Kim, J., et al. (2024). *AutoGuide: Automated Generation and Selection of Context-Aware Guidelines for Large Language Model Agents.* arXiv:2403.08978v2. https://arxiv.org/abs/2403.08978
- Wang, X., Li, B., Song, Y., et al. (2024). *OpenHands: An Open Platform for AI Software Developers as Generalist Agents.* arXiv:2407.16741v3. https://arxiv.org/abs/2407.16741
- Wang, G., Xie, Y., Jiang, Y., et al. (2023). *Voyager: An Open-Ended Embodied Agent with Large Language Models.* arXiv:2305.16291v2. https://arxiv.org/abs/2305.16291

### 官方文档 / 源码（T1）

- Aider. *Edit formats.* https://aider.chat/docs/more/edit-formats.html
- Aider. *File editing problems.* https://aider.chat/docs/troubleshooting/edit-errors.html
- Aider. *HISTORY.md（v0.16.0 条目）.* https://raw.githubusercontent.com/Aider-AI/aider/main/HISTORY.md

### 维护者 issue / 社区案例（T2 / T3）

- GitLab.org issue #582842. *Classic Duo Chat - Code Fix Command Output Truncated.* https://gitlab.com/gitlab-org/gitlab/-/issues/582842
- Cursor Forum thread #166573. *Agent StrReplace truncates files > 8 MiB (silent data loss).* https://forum.cursor.com/t/agent-strreplace-truncates-files-8-mib-silent-data-loss/166573/9

### 本仓现场与代码（E1）

- C 站现场 run：`~/arc-runs/p373-onsite-stage10`、`~/arc-runs/p373-onsite-s09-10`、`~/arc-runs/p374-onsite-s09-10`、`~/arc-runs/p375-onsite-stage10`（`stage-10/probe_report.json`、`integration_probe.json`、`gate_report.json`、`repair_trace.jsonl`、`experiment/methods.py`、`agent_runs/attempt_003/methods.py`、`evolution/lessons.jsonl`、run 根 `tool_events.jsonl`）
- 仓内代码：[_code_generation.py](../../researchclaw/pipeline/stage_impls/_code_generation.py#L766-L1024)、[patch_edit.py](../../researchclaw/pipeline/patch_edit.py#L206-L231)、[tool_events.py](../../researchclaw/pipeline/tool_events.py#L32)、[lesson_index.py](../../researchclaw/memory/lesson_index.py#L489)

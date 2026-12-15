---
id: arc-identifiability-preflight-evidence-RESEARCH
type: design
version: 0.1
status: draft
date: 2026-12-15
depends: [arc-identifiability-gates-and-forced-tooling-RESEARCH]
upstream: arc-master-roadmap
---

# 调研（立项）：B-42 设计前置取证清单（B-43）

> **状态**：**取证清单已定稿，取证尚未执行**。零代码 / 零门禁；本批只落清单与立项。
> **Spec 步骤**：T3 轻批（Layer-0：本文件 + session + PROGRESS 行 + 总纲登记）。
> **目的**：B-42 的机制方向与 Q-1..Q-5 裁决已定，但**设计输入不充分**——存在 3 项 P0 阻断（工具可用性、现有能力清点、门禁与重入语义）与 4 项 P1 缺口（声明契约、标定语料、可复现基线、条件名额）。本清单把这些缺口转成**可执行、可判红、可推翻裁决**的取证项。
> **上游**：[B-42 立项](../arc-identifiability-gates-and-forced-tooling/RESEARCH.md)、[B-35 工具与技能接入](../arc-stage10-tooling-and-skills/RESEARCH.md)、[总纲 §3.2](../../arc-master-roadmap.md)。

## 1. 目的与边界

| 项 | 内容 |
|---|---|
| 要回答 | B-42 的每条裁决与每段机制，其**前提是否成立**、**接线点是否存在**、**验收是否可执行** |
| 不做 | 不实现门禁、不改运行时、不改端点、不换模型、不新增依赖、不重跑长跑实验、不提交 |
| 产出 | 一份补证结论文档（逐项回填结论 + 证据锚点 + 对裁决的影响），供 DESIGN 一次成型 |
| 原则 | 取证结论**允许推翻已裁决项**——这是本批存在的唯一理由；推翻必须写明触发条件与替代裁决 |

## 2. 取证清单总表

| 缺口 | 取证项 | 优先级 | 依赖 | 阻断对象 |
|---|---|---|---|---|
| G-A 工具可用性与检索源 | E-A1..E-A5 | P0 | 无（E-A1 需端点可达） | Q-3、M-1/M-2/M-4、P0 工具三件 |
| G-B 现有能力清点与冲突面 | E-B1..E-B4 | P0 | 无（纯静态） | §4.2 产物路径、Stage 09/10/14 接线 |
| G-C 门禁与重入语义 | E-C1..E-C5 | P0 | 无（纯静态） | Q-1 落地语义、Stage 09 硬门选型 |
| G-D 声明契约与机械校验器 | E-D1..E-D4 | P1 | E-B1/E-B2 | §4.2 声明产物、P0 实施 |
| G-E 标定语料与断言集 | E-E1..E-E3 | P1 | E-F1 | Q-3 阈值标定与 kill criteria |
| G-F 可复现基线 | E-F1..E-F3 | P1 | B-41 | P0 验收「p346 蓝图在 Stage 09 被拦」 |
| G-H 条件名额与预算交互 | E-H1..E-H2 | P1 | E-B1 | Q-1 可行性与成本 |

**建议执行顺序**：G-C → G-B → G-A → G-D → G-H → G-F → G-E（前四项纯静态或轻 probe，可当日闭环；G-E 依赖 G-F 基线）。

## 3. 逐项取证规约

### 3.1 G-A 工具可用性与检索源

| ID | 要回答 | 方法 | 产出 / 判据 |
|---|---|---|---|
| E-A1 | 端点是否支持原生 tool calling | 对 B/C 站各发一次带 `tools` 的最小请求，记录是否返回 `tool_calls`、是否支持 `strict` JSON Schema | probe 记录（脱敏请求体 + 响应字段 + 时间）。支持 → 原生路径；不支持 → 文本协议路径并评估强制调用可靠性 |
| E-A2 | `LLMClient.chat` 的扩展面 | 读 [client.py](../../researchclaw/llm/client.py#L336) 签名、返回结构、错误语义，确认是否已有 function-calling 分支 | 改造点清单（文件 + 行号）+ 兼容性影响；**已核现状：全文无 `tools` / `tool_calls`** |
| E-A3 | 有哪些检索源真能用 | 逐源实测一次命中：GitHub code search（token 是否存在，**不打印值**）、arXiv / Semantic Scholar / Crossref、内置 skills overlay、本地知识库 | 每源「可用 / 需凭据 / 不可达」+ 实测命中数。**判据：至少 1 源可稳定命中**，否则 Q-3 的 100% 回源必须补降级链 |
| E-A4 | 强制调用的有界循环与降级 | 核 D-TOOL-5 参数（轮数 / 超时 / token）与无命中时的显式状态；估算哪些阶段会频繁 PAUSED | 可用性影响估计；若 PAUSED 率不可接受 → Q-3 需改为「有界 fail-closed + 显式降级链」 |
| E-A5 | 工具事件账本落点 | 核 `step_journal.py` / `attempt_ledger.py` 的写入语义与 seq 口径 | 确认独立 `tool_events.jsonl`（Q-4）与既有账本是否冲突、能否复用同一写入器 |

### 3.2 G-B 现有能力清点与冲突面

| ID | 要回答 | 方法 | 产出 / 判据 |
|---|---|---|---|
| E-B1 | Stage 09 已有声明与校验到什么程度 | 读 [_experiment_design.py](../../researchclaw/pipeline/stage_impls/_experiment_design.py#L139)：全部 return 的 `status` / `artifacts` / `evidence_refs`；`exp_plan.yaml`、`plan_meta.json`、`write_stage9_claims` 的字段结构；`_metric_contract_gap`、`ensure_methods` 的作用 | 可挂载点清单。**已核现状**：已有 research plan ↔ exp_plan 双向校验（L741-752，FAILED）、条件数上限（L611-634）、PAUSED 出口（L466） |
| E-B2 | 既有 registry / verdict / evidence 模块能否复用 | 逐个读 `gate_registry.py`、`contract_registry.py`、`stage_verdict.py`、`static_gate.py`、`research_evidence.py`、`verified_registry.py`、`repro_manifest.py`、`attempt_ledger.py`、`step_journal.py` | 每模块「职责一句话 + 可复用面 + 语义冲突点」；**重点：可识别性声明是否已有归属**（避免重复实现） |
| E-B3 | Stage 14 草稿能否复用既有诊断 | 读 `experiment_diagnosis.py` 的输出结构与触发条件 | 与 Q-5「Stage 14 只出机械草稿」的复用面 / 改造面 |
| E-B4 | Stage 10 侧现成判据覆盖到哪 | 核 `stage10_preflight.py` / `codegen_evidence.py` / `metric_scan.py` / `stage10_gates.py` 是否已有自参考或泄漏、阈值标定来源、声明-实现一致、超参一致的检测位 | 缺口矩阵：A-1..A-4 与 C 类逐项「已有检测 / 需新增」 |

### 3.3 G-C 门禁与重入语义

| ID | 要回答 | 方法 | 产出 / 判据 |
|---|---|---|---|
| E-C1 | 状态机里 PAUSED / BLOCKED_APPROVAL 的出路 | 读 [stages.py](../../researchclaw/pipeline/stages.py#L252) `advance()` 全部事件 × 状态组合 | 转移全表。**已核现状**：PAUSED 只能经 START 重入该阶段（L267-275）；APPROVE / REJECT / TIMEOUT 只作用于 BLOCKED_APPROVAL（L294-322） |
| E-C2 | runner 对三种非 DONE 状态的处理 | 读 [runner.py](../../researchclaw/pipeline/runner.py#L1186) 的 BLOCKED_APPROVAL / PAUSED 分支与 checkpoint、lesson 记录 | 行为表；确认重入是否写 checkpoint、是否重跑 LLM |
| E-C3 | 硬门会不会被 `--auto-approve` 绕过 | 列 `auto_approve_gates` × `stop_on_gate` × `hitl_required_stages`（[config.py](../../researchclaw/config.py#L340) 默认 `(5, 9, 20)`）组合矩阵 | **判据：必须选一个在 `--auto-approve` 下也不被绕过的语义**。已核：[_literature.py](../../researchclaw/pipeline/stage_impls/_literature.py#L897-L902) 注明 runner 对 PAUSED 无条件停、BLOCKED_APPROVAL 仅 `stop_on_gate=True` 才停，而 `--auto-approve` 显式设 `stop_on_gate=False` ⇒ **不可用 BLOCKED_APPROVAL 做可识别性硬门** |
| E-C4 | 重入 Stage 09 的成本与幂等性 | 核 START 重入是否重跑 LLM、是否复用 `exp_plan.yaml`、`plan_meta.json` 与 claims 是否被覆盖；结合 B-33 checkpoint 语义 | 重入成本估计；决定 Q-1「人工补声明」的实际代价 |
| E-C5 | 人工补声明的载体与留证 | 核 `declared_by` 可写在哪（`plan_meta.json` / `repro_manifest` / attempt 账本），如何避免「补件即编造」 | 载体方案 + 留证字段；无载体则 Q-1 的 PAUSED 分支需降级 |

### 3.4 G-D 声明契约与机械校验器

| ID | 要回答 | 方法 | 产出 / 判据 |
|---|---|---|---|
| E-D1 | 声明长什么样 | 为 problem / hypotheses / design / implementation 四类声明起草字段、类型、枚举 | JSON Schema 草案（不入运行时） |
| E-D2 | 声明如何被机械证伪 | 为每条声明写交叉验证规则：对照 / 基线是否真在条件集（`exp_plan.yaml`）里、容差与信号尺度是否可比、seed 数与功效是否自洽、阈值是否有标定来源 | 规则表，每条须可机械判定（不得靠 LLM 复述） |
| E-D3 | 哪些字段不能让 LLM 填 | 按来源分级：确定性来源（条件集、seed、阈值来源、样本量）vs 可由 LLM 填但必须交叉验证 | 字段来源分级表；这是防「编造声明」的第一道闸 |
| E-D4 | 校验器骨架能否复用 | 核 `validate_stage10_candidate` 的 14 稳定码形态（码表 + 落盘 + 回灌） | 复用 / 改造结论 |

### 3.5 G-E 标定语料与断言集

| ID | 要回答 | 方法 | 产出 / 判据 |
|---|---|---|---|
| E-E1 | 有没有可用的历史断言集 | 清点 p34x 产物与日志中可提取的外部断言（方法学、参数、API 行为、文献） | 可用样本量 + 抽取思路（不执行长跑） |
| E-E2 | 不可识别语料怎么造 | 复用 `tools/gate_replay/corpus/` 形态（`architecture_spec.json` + `expected.json` + `files/`，现有 6 例全为 Stage 10 域） | 语料规格：`expected` 须覆盖对照缺失 / 基线缺失 / 口径不一致 / 阈值未标定 / 自参考；给出最小样本量 |
| E-E3 | Q-3 阈值怎么标定 | 设计标定协议：在语料上测「编造漏检率」，看 0.8 的敏感性 | 标定脚本设计（不实施）；**kill criteria：漏检率必须为 0，否则阈值退到 1.0** |

### 3.6 G-F 可复现基线

| ID | 要回答 | 方法 | 产出 / 判据 |
|---|---|---|---|
| E-F1 | p346 产物能否回放 | 核 B-41：代码身份 `0.5.0+790cf6e8` vs HEAD `ae30a689`、manifest 改写史、`code_version` digest 覆盖面 | 可回放 / 不可回放结论 + 替代基线建议 |
| E-F2 | §2 读数能否重算 | 核上一轮复现脚本是否可复用，列出重算 `results.json` 36 runs 与单条件复现的最小步骤 | 重算清单 + 预期读数（关闭 B-42 的 U-1） |
| E-F3 | 验收基线用哪份 | 若 p346 不可回放，确定用哪份产物或合成语料做 Stage 09 拦截验收 | 验收基线决定；无基线则 P0 验收不可执行 |

### 3.7 G-H 条件名额与预算交互

| ID | 要回答 | 方法 | 产出 / 判据 |
|---|---|---|---|
| E-H1 | 对照 / 基线会不会挤爆条件上限 | 核 `_max_conditions` 三档（已读 L615-619：默认 8，另有 12 / 20 两档，**预算阈值待核**）与 p346 实际条件数 | 加入阳性 / 阴性对照 + 基线后的余量；冲突判定 |
| E-H2 | 冲突怎么处置 | 比较三方案：对照不占名额 / 预算上调 / 对照并入同条件（需评估统计后果） | 方案对比 + 代价；结论可能修订 Q-1 的可行性 |

## 4. 留证格式与自指限制

| 规则 | 内容 |
|---|---|
| L-1 | 仓内事实必须带 `文件:行号`；外部事实必须带可解析 ID（arXiv / DOI）且 ID 须出现在工具返回中 |
| L-2 | 每条结论写「证据 → 判据 → 结论 → 影响的裁决」，不得只写结论 |
| L-3 | 工具不可用 / 检索 0 命中时必须显式记录降级链走了哪一跳，禁止静默跳过 |
| **自指限制** | B-42 的 Q-4 独立 `tool_events.jsonl` 尚未实现 ⇒ 本批**无法**满足 M-1 的 tool event 留证；本批改用 session `metadata.sources` + `evidence` 锚点 + 读数落盘留证，并登记为 U-1 |

## 5. 结论分支矩阵（取证结果 → 需修订的裁决）

| 取证结果 | 触发的修订 |
|---|---|
| E-A1 不支持 tool_calls **且** E-A3 无稳定检索源 | Q-3 的「回源率硬 100%」必须改为「有界 fail-closed + 显式降级链」；M-1/M-2 需接受 PAUSED 率上升，或把强制取证降级为 P1 |
| E-A3 有源但仅离线可用 | Q-3 需区分「在线回源」与「离线语料回源」两档阈值 |
| E-C1/E-C3 确认 PAUSED 只能重入、且 BLOCKED_APPROVAL 会被 `--auto-approve` 绕过 | Q-1 的「PAUSED + 人工补声明」落地语义改为「补声明后**重跑 Stage 09**」；硬门只能选 PAUSED / FAILED 或 profile-level invariant |
| E-C5 无补件载体 | Q-1 的可补救项分支降级为 fail-fast（与不可补救项同判），或先补载体再实施 |
| E-B1/E-B2 显示声明已有归属 | §4.2 的 `identifiability/*.json` 改为挂载既有产物（`exp_plan.yaml` / `plan_meta.json` / claims），不新建并行文件 |
| E-B4 显示 A-1..A-4 已有检测位 | Stage 10 忠实度门从「新增」改为「接线 + 补缺」 |
| E-E1/E-E2 无可用断言集或语料 | Q-3 阈值标定不可执行 ⇒ P0 拆为「语料批」+「阈值批」 |
| E-F1 p346 不可回放 | P0 验收改为 E-F3 的替代基线；B-42 的 U-2 关闭方式随之改变 |
| E-H1 条件名额冲突 | Q-1 需附「对照不占名额」或预算上调的配套裁决，否则与既有 `_max_conditions` 门冲突 |

## 6. 交付物与验收

| 交付物 | 验收判据 |
|---|---|
| 补证结论文档（逐项回填 E-A1..E-H2） | 每项含证据锚点 + 判据 + 结论 + 影响的裁决；无「已验证但无解析记录」的行 |
| 裁决修订清单 | §5 命中的分支逐条给出替代裁决草案（不在本批直接改 B-42） |
| DESIGN 输入包 | Stage 09 挂载点、声明 schema、校验器骨架、门禁语义选型、验收基线五项齐备 |

## 7. 非目标

- 不实现任何门禁 / 声明 / 账本；不改运行时、端点、模型、依赖。
- 不重跑长跑实验（B 站 / C 站长跑不在本批）。
- 不直接修改 B-42 的已裁决项——只产出修订清单。

## 8. 待裁决

| ID | 问题 | 备选 |
|---|---|---|
| Q-1 | 补证结论落在本 spec（追加 §10）还是新开 spec？ | A 追加本文件 / B 新开 `arc-identifiability-preflight-findings` |
| Q-2 | E-A1 端点 probe 在哪台站执行（B / C / 两站）？ | A B 站 / B C 站 / C 两站对照 |
| Q-3 | 取证是否需要独立复核（异基座）？ | A 不需要 / B 关键项（E-A、E-C）复核 |

## 9. 未决与风险

| ID | 事项 |
|---|---|
| U-1 | 自指限制：Q-4 账本未实现，本批无法按 M-1 留 tool event（见 §4） |
| U-2 | E-A1 / E-A3 依赖端点与网络可达性；若不可达，Q-3 与 M-1..M-4 的可行性结论将缺失 |
| U-3 | E-F1 依赖 B-41 的处置（manifest 改写史、`code_version` 覆盖面），未闭合前基线不可定 |
| U-4 | 本清单的取证项可能在执行中扩张（例如 E-B2 清点出新的冲突面）；扩张须登记并回填 §2 总表 |

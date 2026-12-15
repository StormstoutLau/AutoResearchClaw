---
id: arc-identifiability-gates-and-forced-tooling-RESEARCH
type: design
version: 0.3
status: draft
date: 2026-12-15
depends: [arc-stage10-tooling-and-skills-RESEARCH]
upstream: arc-master-roadmap
---

# 调研（立项）：实验可识别性的早期分层核查与强制工具取证（B-42）

> **状态**：**立项登记 + 机制设计草案**。零代码 / 零门禁；DESIGN / IMPLEMENTATION / CHECKLIST 待实施批补齐。
> **Spec 步骤**：T3 轻批（Layer-0：仅本文件 + session + PROGRESS 行 + 总纲登记，零代码 / 零门禁）。
> **触发**：C 站 `g7-baseline-p346` 的 Stage 12 负结果（三种监测器 F1 0.0000–0.0627）与用户两条硬要求——
> ① 该问题必须在 agent 执行的**早期阶段层层核查**并设机制，不得集中到 Stage 12/14；
> ② agent 必须**接入工具检索并强制调用工具**，避免在不熟悉的问题上编造内容以骗过门禁。
> **上游**：[B-35 工具与技能接入](../arc-stage10-tooling-and-skills/RESEARCH.md)（本批把其「只登记」升级为「强制调用」）、[总纲 §3.2](../../arc-master-roadmap.md)。
> **取证边界**：§2 读数来自 2026-12-15 上一轮取证（C 站 p346 产物 + 本地复现脚本），**本批未重跑**；实施前须按 §10 U-1 重算。

## 1. 问题

Stage 12 跑通、指标可解析、Stage 10 八类 gate 全绿，但结论**不可识别**：没有阳性/阴性对照、没有基线方法、真值口径与指标口径不一致。此时 F1≈0 既可能是「idea 被证伪」，也可能是「实现错」「设定错」「数据不可检出」「参数不足」。当前管线把这类判定全部压到 Stage 12/14（诊断更晚至 Stage 14 之后），成本最高，且下游无法补救上游缺失。

用户裁决（硬要求）：

| ID | 要求 |
|---|---|
| R-1 | **早期层层核查**：可识别性必须在 Stage 02/07/08/09/10 逐阶段声明并可失败，不得等到 Stage 12/14 才发现 |
| R-2 | **强制工具取证**：agent 必须接入工具检索并强制调用；无工具证据的外部断言不得进入门禁判据，防止编造内容骗过门禁 |

## 2. 负结果的事实底座

### 2.1 现场读数（E1；来源：C 站 p346 `stage-10/experiment/results.json`，36 runs）

| 监测器 | F1 均值 | F1 std | 精确率 | 召回率 | 平均预测数 |
|---|---|---|---|---|---|
| hidden_state_tau_kl | 0.0627 | 0.0420 | 0.0328 | 0.6944 | 19.9 |
| frechet_adjoint | 0.0000 | 0 | — | — | 2.03 |
| hierarchical | 0.0000 | 0 | — | — | 4.81 |

108 次评估中 27 次 `n_pred=0`（完全无预测）。三种监测器的阈值与判定口径互不可比（见 §2.3 B 类）。

### 2.2 单条件复现读数（E1；条件 `volatility|gradual|low`，seed 0；真值变点 429，test 区 409–511 共 103 行）

| 监测器 | 预测数 | 形态 | 判读 |
|---|---|---|---|
| tau | 21 | 等间隔 4 行（430, 434, …）；score mean 72.8 / max 100（被 `_finite` clip） | 预测落在**网格**上而非信号上；召回 0.69 是网格巧合 |
| frechet | 0 | score max 0.87 < 硬编码阈值 1.5 | 阈值未标定 ⇒ 恒不报警 |
| hierarchical | 7 | 444…499，min_gap 15 > `cp_tolerance=3` | 容差与 ramp 尺度不匹配 ⇒ 全部被判非法 |

### 2.3 归因分层（判定顺序 A→B→C→D→E，逐层排除）

| 类 | 归因 | 证据 | 本可在哪一阶段变红 |
|---|---|---|---|
| A-1 | 校准自参考：`reference_pool=hidden[cal_mask]` 与 `cal_scores` 同段 ⇒ `cal_std` 触底 1e-3 ⇒ z 爆炸 | 复现脚本读数 | Stage 10（自参考/数据泄漏检测） |
| A-2 | `_first_crossings` 去重条件 `i-last>3` 在饱和信号上产生等间隔网格 | 21 个预测等间隔 4 行 | Stage 10（预测形态与信号无关） |
| A-3 | `frechet_threshold=1.5` 硬编码，未按校准标定 | score max 0.87 | Stage 10（阈值无标定来源） |
| A-4 | `FrechetAdjointMonitor` 注释称有限差分伴随，但 `h_plus` 为死代码、`fd` 与 `trace` 共线 | 源码 | Stage 10（声明-实现不一致） |
| B | 设定偏差：检测目标=峰值/超阈值而非 onset（gradual ramp 宽 24）；三套阈值口径不可比；层级组合权重无依据且 gate 硬编码 0.5；`cp_tolerance=3` 与 ramp 尺度不匹配 | §2.2 | Stage 09（指标定义与真值口径） |
| C | 参数/训练不足：`n_train_steps=300`（`config.py` 默认 2000 被 `main.py` HYPERPARAMETERS 覆盖）；loss 200→300 由 0.338 升至 0.599；两套超参真值并存（n_symbols 6/3、hidden_dim 32/24） | 训练日志 | Stage 10（超参与设计一致、loss 上升） |
| D | 数据偏差：合成数据、每条件 1 变点、test 仅 103 行、SNR 异质（volatility +0.35 vs 噪声 0.0015；mean_tail log_ret +0.02 vs base_vol 0.012）、平滑 `0.75X+0.25*smoothed` 削弱 abrupt | 数据生成参数 | Stage 09（可检出性/功效） |
| E | **不可识别**：无阳性/阴性对照、无基线 ⇒ 结论不可判定 | 产物中无对照条件 | Stage 09（缺项即 fail） |

**判定**：本次负结果**不得**记为「idea 被证伪」。A/B/C/D 四类均有可在上游机械检出的成因；E 类使任何下游统计都无法补救。

## 3. 现有工作流的能力边界（为什么问题会集中到 Stage 12/14）

| # | 边界 | 代码锚点 | 后果 |
|---|---|---|---|
| G-1 | Stage 10 出口只记八类 gate（alignment / metric_scan / smoke / entry_contract / probe / entrypoint / evidence / grant），**不查实现忠实度**、不查自参考/泄漏、不查阈值标定来源、不查超参与设计一致 | [`_code_generation.py`](../../researchclaw/pipeline/stage_impls/_code_generation.py#L4600) | A-1..A-4 与 C 类全部放行 |
| G-2 | Stage 12 通过判据 = 跑通 + 指标可解析 + 退化检测（零指标 / 过快完成 / `degenerate_metric_reason`）+ 指标契约（P-348），**无对照 / 基线 / 效应量要求** | [`_execution.py`](../../researchclaw/pipeline/stage_impls/_execution.py#L956) | 负结果以「实验完成」进入下游 |
| G-3 | Stage 14 统计有效性只有 `min_seeds` / `zero_variance` / `identical_conditions`；`analysis.strict_stats=true` 才把 degraded 变硬失败，默认**只记录** | [`_analysis.py`](../../researchclaw/pipeline/stage_impls/_analysis.py#L545) | F1≈0 不触发任何红灯 |
| G-4 | `exit_class` 词表是管线级（ok / data / retryable / revoked / config / paused），**没有「实验不可识别」类** | [`exit_codes.py`](../../researchclaw/runtime/exit_codes.py#L29) | 不可识别只能伪装成 data 或被忽略 |
| G-5 | `_run_experiment_diagnosis` 在 Stage 14 之后才调用；p346 无 `experiment_diagnosis.json` | [`runner.py`](../../researchclaw/pipeline/runner.py#L586) | 诊断来得太晚且可缺失 |
| G-6 | Stage 09 是 GATE，但**不要求**对照 / 基线 / 真值口径 / 功效声明 | [`stages.py`](../../researchclaw/pipeline/stages.py#L40) | 最早的硬门没有可识别性判据 |

## 4. 早期分层核查机制（设计草案）

### 4.1 三条原则

| ID | 原则 | 含义 |
|---|---|---|
| P-1 | 成本顺序 | 失败必须在成本最低的阶段变红；Stage 09（设计门）与 Stage 10（实现门）优先于 Stage 12/14 |
| P-2 | 不可补救项前置 | 下游无法补救的上游缺失（无对照、无基线、无真值口径）必须在 Stage 09 判红，而不是在 Stage 14 变成「无法解释的负结果」 |
| P-3 | 声明即判据 | 每阶段出口落一份机器可读声明，门禁读声明判红；不得用自然语言自述替代 |

### 4.2 逐阶段声明与可失败判据

| 阶段 | 产物（建议） | 必须声明 | 可失败判据（示例） |
|---|---|---|---|
| 02 问题分解 | `identifiability/problem.json` | 可证伪陈述、零假设、最小可观测效应、判定方向 | 缺任一项 → fail |
| 07 综合 / 08 假设 | `identifiability/hypotheses.jsonl` | 每条假设的「若真应观测 X / 若假应观测 Y」、所需对照类型、所需数据特征 | 判别预测缺项 → fail |
| 09 实验设计（GATE） | `identifiability/design.json` | 阳性对照、阴性对照、基线方法、真值定义与标注口径、指标定义（onset vs peak）、容差与信号尺度匹配、seed 数与功效、评价协议（预测数分解 + 检出滞后） | 缺**不可补救项**（对照 / 基线 / 真值口径）→ fail-fast（`exit_class=unidentifiable`，Q-1 / Q-2）；缺**可补救项**（格式 / seed / 容差标定）→ PAUSED(85) + 人工补声明 |
| 10 代码生成 | `identifiability/implementation.json` | 声明-实现一致性、阈值标定来源、校准集与评估集不相交、超参与设计一致、死代码 / 未用分支、预测形态与信号相关性 | 自参考 / 泄漏、硬编码阈值无标定来源、loss 上升仍继续 → 出口门 fail |
| 12 执行 | `identifiability/controls.json` | 对照条件指标必须落盘且方向正确 | 阳性对照不显著高于阴性对照 / 阴性对照高报 → fail |
| 14 分析 | `identifiability/verdict.json` | 基线对比、效应量与区间、预测数分解（`n_pred=0` 比例）、检出滞后分布、随机化 / 置换检验；**只填机械可判字段 + 证据锚点，不落定 A/B/C/D/E 结论**（Q-5） | `n_pred=0` 比例超阈值、对照方向不成立 → fail |
| 15 决策 | 负结果归因报告 | 按 §4.3 词表完成归因并附证据；由独立判审（`reviewer_model`）+ 人工确认落定（Q-5） | `E` 必须写「不可判定」；未复核 → 不得产出决策、不得进入 Stage 16 |

### 4.3 负结果归因词表（判定顺序 A→B→C→D→E）

| 类 | 名称 | 必备证据 | 禁止 |
|---|---|---|---|
| A | 实现错误（事实类） | 最小可复现反例 + 修复前后读数 | 不得归因为「模型 / idea 不行」 |
| B | 设定偏差 | 目标定义与指标定义的差异量（如 onset 与 peak 的滞后差） | 不得用调参掩盖口径差 |
| C | 参数 / 训练不足 | 超参来源 + 训练曲线读数 + 对照实验 | 不得只报最终指标 |
| D | 数据偏差 | 数据生成机制参数 + SNR 异质性 + 样本量 | 不得把合成数据结论外推到真实数据 |
| E | **不可识别** | 缺对照 / 基线 / 真值的证据 | **不得记为「idea 被证伪」** |

E 是「无法判定」，不是「证伪」；A..D 未逐层排除前不得落 E。

## 5. 强制工具调用与防欺骗门禁

### 5.1 问题

模型在不熟悉的问题上倾向生成「看起来合规」的内容（阈值取值、文献、API 行为、参数口径）。门禁若只检查形态，就会被编造内容骗过——本仓已多次出现「门禁全绿但产物不可用」的形态。

### 5.2 规则（草案）

| ID | 规则 | 判据 |
|---|---|---|
| M-1 | 进入门禁判据或文档结论的**外部事实**必须绑定一次工具调用记录（tool / query / 结果摘要 / 命中数 / 耗时 / 时间） | 无 tool event ⇒ 断言标 `unverified` |
| M-2 | `unverified` 断言**不得**作为通过依据（fail-closed） | 门禁读标记；缺失即红 |
| M-3 | 引用必须带可解析 ID（arXiv / DOI / 文件路径 + 行号），且 ID 必须出现在工具返回中 | 「记忆中的引用」不得写入 |
| M-4 | 不熟悉即强制检索（**已裁决 Q-3**）：回源率必须 **= 100%**（硬判据）；强制检索命中 **0** 即禁止据此下结论，换源 ≤N 次仍 0 则显式 `PAUSED` / `BLOCKED`；自评置信度 **< 0.8** 仅作触发、**不作判红依据**；有界循环（轮数 / 超时 / token 上限） | 标定 kill criteria：编造样本漏检率必须为 0，否则阈值退到 1.0（一律检索）；禁止以编造内容满足门禁 |
| M-5 | 门禁判据必须可机械复核；LLM-as-judge 只能作软信号，**不得单独作硬门禁** | 依据 LLM 判审偏差（§6 S-6） |
| M-6 | 工具事件入**独立** `tool_events.jsonl`（per-run、跨阶段、append-only；**已裁决 Q-4**）：`seq / tool / query / status / hits / elapsed_ms / result_digest / ts` | 可回放、缺失为 0；门禁按 `result_digest` 复核，不信任模型复述（复用 D-TOOL-7） |
| M-7 | 最小权限 + 白名单 + 审批、固定 server 版本与 `tools/list` 摘要校验、有界循环、端点能力 probe | 复用 D-TOOL-1 / 4 / 5 / 6 |

### 5.3 与 B-35 的关系（只登记 → 强制调用）

B-35 当前为「只登记」（见其 [RESEARCH §6](../arc-stage10-tooling-and-skills/RESEARCH.md)）。本批把 D-TOOL-1..7 由「待实施锚点」升级为**强制调用前置**，并**修订 D-TOOL-3**。

| D-TOOL | 原口径 | 本批处置 |
|---|---|---|
| D-TOOL-1 端点能力 probe | 启用工具循环前 | 实施前置；未过不启用工具循环 |
| D-TOOL-2 凭据就绪 | code search 需非空结果 | P0；`N repos > 0` 为硬验收 |
| D-TOOL-3 阶段放置 | 工具只进研究 / 证据阶段，不进 Stage 10 生成判据 | **修订**：工具不得替代确定性判据，但**必须**进入证据链 |
| D-TOOL-4 最小权限 / 审批 | 任一外部工具启用 | 强制 |
| D-TOOL-5 有界循环 + 降级记录 | 工具循环启用 | 强制 |
| D-TOOL-6 防 tool poisoning | 接外部 MCP server | 强制 |
| D-TOOL-7 审计账本 | 任一工具调用后 | 强制，且为 M-1 / M-2 的实现载体 |

## 6. 外部来源

| # | 来源 | Layer | 日期 / 版本 | 用途 |
|---|---|---|---|---|
| S-1 | van den Burg & Williams, *An Evaluation of Change Point Detection Algorithms*, [arXiv:2003.06222](https://arxiv.org/abs/2003.06222) | T1 | 2020-03-13 / v3（2022-02-12 修订） | 真实数据基准 + 人工标注真值；指出「仅模拟数据 + 不可靠真值」不足以评估算法 |
| S-2 | Talts et al., *Validating Bayesian Inference Algorithms with Simulation-Based Calibration*, [arXiv:1804.06788](https://arxiv.org/abs/1804.06788) | T1 | 2018-04-18 / v2（2020-10-21 修订） | 用模拟数据校验**实现**正确性：可检出计算不准确与实现不一致 |
| S-3 | Adebayo et al., *Sanity Checks for Saliency Maps*, [arXiv:1810.03292](https://arxiv.org/abs/1810.03292) | T1 | 2018-10-08 / v3（2020-11-06 修订） | 随机化检验作阴性对照：方法对模型 / 数据生成过程不敏感即无效 |
| S-4 | Morris, White & Crowther, *Using simulation studies to evaluate statistical methods*, Statistics in Medicine 38(11):2074–2102, DOI 10.1002/sim.8086 | T1 | 2019-01-16 | 模拟研究须声明 aims / 数据生成机制 / 方法 / estimand / 性能度量 |
| S-5 | Ioannidis, *Why most published research findings are false*, PLoS Med 2(8):e124 | T1 | 2005-08 | 功效、效应量、偏倚与先验几率对结论可信度的影响 |
| S-6 | Zheng et al., *Judging LLM-as-a-Judge with MT-Bench and Chatbot Arena*, [arXiv:2306.05685](https://arxiv.org/abs/2306.05685) | T1 | 2023-06-09 / v4（2023-12-24 修订） | LLM 判审存在位置 / 冗长 / 自增强偏差与推理能力限制 ⇒ 不得单独作硬门禁 |
| S-7 | Yao et al., *ReAct: Synergizing Reasoning and Acting in Language Models*, [arXiv:2210.03629](https://arxiv.org/abs/2210.03629) | T1 | 2022-10-06 / v3 | 与外部工具交互可抑制幻觉与误差传播 |
| S-8 | Schick et al., *Toolformer: Language Models Can Teach Themselves to Use Tools*, [arXiv:2302.04761](https://arxiv.org/abs/2302.04761) | T1 | 2023-02-09 / v1 | 模型可自学会调用 API 补事实查询与算术 |
| S-9 | Liu, Zhang & Liang, *Evaluating Verifiability in Generative Search Engines*, [arXiv:2304.09848](https://arxiv.org/abs/2304.09848) | T1 | 2023-04-19 / v2（2023-10-23 修订） | 生成式检索引用可核验性缺口（仅 51.5% 句子被引用完全支持、74.5% 引用支持其句）⇒ 引用必须可回源 |

S-1..S-3、S-6..S-9 经 arXiv API / abs 页回源核验（2026-12-15）；S-4、S-5 经出版方页面核验。**无「记忆引用」**。

## 7. 分级实施建议与可测量验收

| 级别 | 动作 | 可测量验收 |
|---|---|---|
| P0 | Stage 09 设计门增「对照 / 基线 / 真值口径」必填声明：不可补救项 fail-fast（`exit_class=unidentifiable`，Q-1 / Q-2）、可补救项 PAUSED | p346 蓝图在 Stage 09 被拦（离线回放可复现） |
| P0 | 工具凭据就绪 + **独立**工具事件账本 `tool_events.jsonl`（D-TOOL-2 / D-TOOL-7，Q-4） | `N repos > 0`；tool event 缺失为 0 |
| P1 | Stage 10 实现忠实度门（自参考 / 泄漏、阈值标定来源、声明-实现一致、超参一致、loss 上升） | A-1..A-4 与 C 类在 p346 产物上可离线检出 |
| P1 | 强制工具取证（M-1..M-5） | `unverified` 断言进入门禁即红；引用 100% 可回源 |
| P2 | Stage 12 对照门 + Stage 14 统计有效性扩展（`unidentifiable` 出口类已按 Q-2 前移至 P0） | 对照方向不成立即红；`n_pred=0` 比例可统计 |
| P3 | 负结果归因报告模板 + Stage 15 复核前置（Q-5：Stage 14 只出机械草稿） | 归因未复核不得进入决策 / Stage 16 |

## 8. 非目标

- 不改端点、不换模型、不引入新第三方依赖。
- 不以工具循环替代 Stage 10 的 M1/M2/M3（B-39 结论不变）。
- 本批不实现任何门禁；本文件只做登记与设计。

## 9. 裁决记录（Q-1..Q-5，2026-12-15）

> **共同约束**：零新增依赖；门禁判据必须机械可复核，**不得由模型自述满足**（S-6 判审偏差）；新增 `exit_class` / 事件类型须同批补事件白名单、前端常量与单测（P-040 D-2 教训）。

| ID | 裁决 | 理由 | 约束 / 验收 |
|---|---|---|---|
| Q-1 | **按缺陷性质三分**（2026-12-15 修订，依据 P-351 取证 F-1..F-3）：① 计划**整体残缺**（LLM 返回 `{}`、缺 proposed_methods / ablations）→ 维持 `PAUSED` + `decision=schema_deficient`；② 计划**结构完整但缺不可补救项**（阳性/阴性对照、基线方法、真值口径）→ `FAILED` + `exit_class=unidentifiable`；③ 缺**可补救项**（字段格式、seed 数、容差标定、指标定义书写）→ `PAUSED`（85）+ 人工补声明 | 原二分会把「模型抽风」误判为「idea 不可识别」，使 `unidentifiable` 通胀、信号价值归零；`FakeLLMClient("{}")` 场景（`tests/test_rc_executor.py` L1514）属生成缺陷而非设计缺陷。补出来的对照不是设计出来的，允许人工补「对照」等于作废 P-2 | 三条硬约束见 §9.1；补件须带 `declared_by` + 证据锚点；判据读机器声明，不读自然语言 |
| Q-2 | **新增字符串级 `exit_class=unidentifiable`，映射 `ExitClass.DATA`（65，不重试）；不新增枚举成员**；**且不恢复 metric gap 为硬门**（维持 P-348 Q1） | 语义精确、可被 Stage 14/15 按类拦截；不动 `ExitClass` 即不触发 supervisor / 前端 / 事件白名单连锁改动；复用 DATA 的不重试语义。metric 存在性已有 Stage 12 兜底（`metric_contract` → `metric_invalid` → DATA），Stage 12 能区分真 metric 与占位符而 Stage 09 不能 | 与现有 `"metric_invalid": ExitClass.DATA` 同构；同批补映射单测 + 事件白名单 + 前端常量；metric 与口径的分离约束见 §9.1。否决「复用 data + 独立标记」——标记不进 `exit_class` 会被聚合视图与重试策略忽略，等于没登记 |
| Q-3 | **回源率硬 100%；强制检索命中 0 即禁止据此下结论；自评置信度 < 0.8 仅触发检索、不作判红依据** | 回源率无标定空间（M-3）；命中 0 时下结论只能靠编造；自评置信度不可靠——模型可以自信地编造（S-6） | 标定方法 = 历史失败批断言集离线回放；**kill criteria：编造样本漏检率必须为 0**，否则阈值退到 1.0（一律检索）；阈值入 config 且默认开启 |
| Q-4 | **独立 `tool_events.jsonl`（per-run、跨阶段、append-only），不塞 `steps.jsonl`** | B-33 已裁决 `steps.jsonl` 只在 Stage 10 试点、不推广 Stage 12/14；工具审计跨 Stage 02–15，且与步骤进度不同源 | 字段 `seq / tool / query / status / hits / elapsed_ms / result_digest / ts`；与 `steps.jsonl` 共享 seq 单调与摘要口径但不同源；门禁按 `result_digest` 复核，不信任模型复述 |
| Q-5 | **Stage 14 机械草稿 + Stage 15 独立判审复核；否决全自动** | LLM 自动归因正是本批要防的「编造以骗过门禁」——会把不可识别写成「模型能力不足」 | Stage 14 只填机械可判字段（每项带文件路径 + 行号 / 读数）；A/B/C/D/E 结论由 `reviewer_model` + 人工确认落定；`E` 必须写「不可判定」，禁止转写为「idea 被证伪」；未复核不得产出决策、不得进入 Stage 16 |

### 9.1 Q-1 / Q-2 修订裁决的硬约束（2026-12-15，P-351 取证后）

> 触发：P-351 完成 G-C / G-B 九项静态取证，发现原 Q-1 二分与 Q-2 存在三处落地风险（F-1 / F-2 / F-3 / F-9）。以下为**追加式修订**，上表原裁决已被本节覆盖。

**Q-1 的三条硬约束（缺一不可）**

| # | 约束 | 证据 |
|---|---|---|
| Q1-C1 | **禁止自动 RETRY**：`StageStatus` 层的 `RETRY × FAILED → RETRYING` 仍存在，只靠 `exit_class` 不够；runner 必须对 `unidentifiable` 的 FAILED 不发出 RETRY | [stages.py L334-341](../../researchclaw/pipeline/stages.py#L334-L341)；[exit_codes.py L100-101](../../researchclaw/runtime/exit_codes.py#L100-L101)（`is_retryable` 只认 75） |
| Q1-C2 | **同批补映射与注册**：`_STAGE_EXIT_CLASS["unidentifiable"] = ExitClass.DATA`（当前词表**不含**该项）；同步 `stage_verdict` 聚合面；gate 走 `gate_registry.require()` | [exit_codes.py L64-76](../../researchclaw/runtime/exit_codes.py#L64-L76)；[gate_registry.py L44-57](../../researchclaw/pipeline/gate_registry.py#L44-L57) |
| Q1-C3 | **同批改测试并加正向用例**：现有测试**硬断言** Stage 09 为 PAUSED，必然变红——这是有意的向后不兼容变更；须新增「计划完整但无对照 → unidentifiable」用例，否则只是把测试改绿而无新语义 | [test_rc_executor.py L1518-1527](../../tests/test_rc_executor.py#L1518-L1527) |

**Q-2 的理由与分离约束**

| # | 内容 | 证据 |
|---|---|---|
| Q2-R1 | P-348 Q1 明文「不扩 Stage 09 prompt」；恢复 metric 硬门的前提是 prompt 索要 primary metric，否则每次 run 必然失败 | PROGRESS P-348；[_experiment_design.py L434-437](../../researchclaw/pipeline/stage_impls/_experiment_design.py#L434-L437) |
| Q2-R2 | 存在性已有下游兜底：placeholder / 声明缺失 → `metric_contract` 失败 → `metric_invalid` → DATA；该兜底能区分真 metric 与占位符 | [_execution.py L1021-1038](../../researchclaw/pipeline/stage_impls/_execution.py#L1021-L1038)；[gate_registry.py L53-54](../../researchclaw/pipeline/gate_registry.py#L53-L54) |
| Q2-R3 | B-42 要的是「口径」（onset vs peak），与「存在性」正交；恢复存在性硬门属偷换检查对象 | 本文件 §4.2 Stage 09 行 |
| Q2-C1 | **防偷渡**：口径声明必须显式引用具体 metric 名与真值定义；若 metric 本身缺失致口径无法声明，**只记 WARN**（沿用 P-348），不得因此判 `unidentifiable` | 同上 |
| Q2-C2 | **回退条件**：仅当 Stage 09 prompt 显式要求 primary metric（P-348 前提改变）时才可重评存在性硬门；在此之前不得翻转 | P-348 Q1 |

### 9.2 Q-3′ / R-1 / R-3 裁决（2026-12-15 第二轮修订，P-353 取证后）

> 触发：P-353 完成 G-E / G-F / G-H 取证，实测暴露两处落地缺陷（§10 of findings）。本节为**追加式修订**，覆盖 §9 表中 Q-3 的阈值口径。

**前置发现（改变落点）**：`claims_from_tool_calls` 的 source 全部来自工具返回 `payload["results"]`，`"verified": bool(item.get("ref"))` 仅表示「工具返回了该 ref」（[research_tools.py L199-219](../../researchclaw/agents/research_tools.py#L199-L219)），claim 的 statement 是固定串（L231-234）。⇒ Stage 10 证据链的「假 ref」注入面很小，真正缺口是**内容支持性无人核验**；M-1/M-3 的真实编造面在**论文 / 报告的外部断言**。

**Q-3′ 裁决（接受两难分离，但不收紧 `verified`）**

| # | 内容 | 依据 |
|---|---|---|
| Q3S1 | **拆两维**：`existence_verified`（ref 确实由工具返回）+ `content_verified`（回原文且内容支持断言，由 `fetch_url` + 文本匹配给出）；原 `verified` 保留为前者别名，避免既有 fixture 破裂 | `_validate_source` 把 `verified` 当硬检查（[research_evidence.py L33-34](../../researchclaw/pipeline/research_evidence.py#L33-L34)） |
| Q3S2 | **门禁分层**：所有 source 必须 `existence_verified=true`；**T1 方法学结论**类断言额外要求 ≥1 条 `content_verified=true`；其余只要求存在性 | 同上 L74-78（≥1 T1） |
| Q3S3 | **两难分离落判**：工具层失败（超时 / 无 token / `success=false` / 命中 0）→ 只记 `degradations`，不产出 claim，**不判红不阻塞**；断言层编造（ref 不在工具返回集、或声称 T1 方法学却无 `content_verified`）→ **判红**；换源 ≤3 次、超限即止 | findings §8.3（80% 成功率、单次超时 10.7 s） |
| Q3S4 | **适用范围收窄**：编造判红主要作用于**文档断言**；Stage 10 的 `research_evidence.json` 只需补 `content_verified`，不重做存在性判定 | 前置发现 |
| Q3S5 | **否决**「直接把 `verified` 收紧为必须回原文」：元数据检索会全部变 false ⇒ 每次报 `source not verified` ⇒ 重演 P-348 的硬门 strand | P-348 Q1 先例 |

**R-1 裁决（接受，修法为按对象类型定级）**

根因：layer 按**检索工具**赋值而非按**被索引对象**——`search_arxiv` → `"T1"`（L85）、`search_openalex` → `"T1"`（L106）、`lookup_crossref` → `"T2"` 硬编码（L130）、`evidence_from_code_search` → `"T3"`；而 SPEC_PROCESS 的 T1 定义按对象（论文原文 / 标准 / 官方文档 / 源码 / 仓内文件）。

| # | 内容 |
|---|---|
| R1-1 | `lookup_crossref` 读 Crossref `message.type` 推导：`journal-article` / `proceedings-article` / `book-chapter` / `posted-content` → **T1**；`dataset` / `peer-review` / 其他 → **T2** |
| R1-2 | 三源统一口径：layer 由被索引对象类型决定；检索工具只影响 `content_verified`（元数据检索一律 false） |
| R1-3 | 与 Q3S1 共用改造，**必须在 M-2 实施前完成**，否则 T1 判定系统性失真；改运行时（`research_tools.py` L122-132 + L215），**不得并入 T3** |

**R-3（新登记）**：`verified` 字段名不副实——只表示「有 ref」，却被 `_validate_source` 当「已核验」使用；属命名与语义漂移，会诱导后续实现误用。在 R-1 批内一并改名或加文档约束。

**实施顺序约束**：R-1 独立小批 → 先于 M-2（T1 定级）→ 早于 Q-3′ 的 S2 落地（S2 依赖 `content_verified` 与正确 layer）。

## 10. 未决与待复核

| ID | 事项 |
|---|---|
| U-1 | §2 读数来自上一轮取证，本批未重跑；实施批须重算（`results.json` 36 runs + 单条件复现） |
| U-2 | p346 产物代码身份与当前 HEAD 不一致（B-41），回放前须确认可复现基线 |
| U-3 | B-35 的 skills overlay / MCP 接线仍未接通，强制调用前须先满足 D-TOOL-1 / D-TOOL-2 |

## 11. 证据锚点

| ID | 证据 | 类型 |
|---|---|---|
| E-1 | p346 `stage-10/experiment/results.json` 36 runs 读数（§2.1） | E1 现场 |
| E-2 | 单条件复现读数（§2.2） | E1 复现 |
| E-3 | Stage 10 八类 gate 记录点（§3 G-1） | E1 代码 |
| E-4 | Stage 12 通过判据与退化检测（§3 G-2） | E1 代码 |
| E-5 | Stage 14 统计有效性三信号（§3 G-3） | E1 代码 |
| E-6 | `exit_class` 词表（§3 G-4） | E1 代码 |
| E-7 | `_run_experiment_diagnosis` 调用时序（§3 G-5） | E1 代码 |
| E-8 | Stage 枚举与 GATE 标记（§3 G-6） | E1 代码 |
| E-9 | B-35 D-TOOL-1..7（§5.3） | E1 文档 |
| E-10 | 外部来源 S-1..S-9（§6） | T1 |

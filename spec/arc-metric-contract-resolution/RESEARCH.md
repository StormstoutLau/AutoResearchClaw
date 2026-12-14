---
id: arc-metric-contract-resolution-RESEARCH
type: design
version: 1.0
status: verified
date: 2026-12-13
depends: []
upstream: null
---

# 调研：Stage 12 指标契约解析贯通（P-348）

> **上游权威底稿**：[arc-b-site-stage12-metric-contract-20261212.md](../../docs/arc-b-site-stage12-metric-contract-20261212.md)（B 站现场取证，已过独立审查 18 PASS / 0 FAIL）。
> **批次**：P-348，T1（运行时契约变更）；本文件是 T1 四文档中的 Step 2 产出（补写）。
> **本文件只做取证编号化与溯源**，不新增设计决策——设计决策见 [DESIGN.md](./DESIGN.md) v1.3。

---

## 1. 调研目标

回答一个问题：**Stage 12 的主指标名在整条链路里是从哪里来的，为什么每次都在真实指标里落空？**

**核心问题**：

1. Stage 12 判定 `metric_missing` 的直接原因是什么（哪一行代码、哪个值）？
2. 上游 Stage 09/10/11 是否已经持有正确的主指标名？若持有，为什么没有传到契约校验？
3. 名字之外，**形态**（全名 vs 短名）与**层级**（顶层 vs 条件路径）是否还会造成第二重误判？

**非调研目标**：实验结果本身是否科学有效；指标数值是否达标；Stage 10 生成质量（已由 P-341..P-347 关闭）。

---

## 2. 调研方法

### 2.1 使用的工具

| 工具 | 用途 | 查询 |
|------|------|------|
| B 站 SSH 只读 | 取现场产物 | `~/arc-runs/g7-baseline-p346/stage-{09,10,11,12}`、`~/config.g7-field.yaml` |
| 本地 Grep / Read | 复算代码锚点 | `metric_key`、`metric_source`、`_plan_metric`、`is_placeholder_metric` |
| 现场探路重放 | 二值判定 | `p348-stage12-probe*.log`、`p348-audit-2a-replay.stdout` |
| 外部检索 | **未使用** | 根因可在本机与现场复现，外部检索不改变结论（见 §2.3 豁免说明） |

### 2.2 调研范围

- **时间范围**：2026-12-09（Stage 10 落盘 `metric_source.json`）至 2026-12-12（B 站复现与探路）。
- **领域**：本仓 Layer-1 运行时契约（指标名解析链）。
- **排除**：跨 run 记忆（P-347 另批）、Stage 10 生成链（P-341..P-347 已闭环）、实验沙箱执行器。

### 2.3 调研档位（S0 / S1 / S2）

- **档位**：**S1 缺陷型**——根因在本机代码与现场日志中均可复现（两次探路给出二值判定）。
- **最小来源**：E1 读数 ≥2（实际 14 条，见 §3.1）。
- **豁免说明**：本批不需要外部检索。判据是缺陷型（而非新失败模式/方法学选择）：根因链已被现场三次执行 + 两次探路逐字复现，外部文献至多提供「配置驱动命名易退化」这一已知工程通例，不能改变任何一处代码落点；引入外部来源只会稀释取证密度。

### 2.4 降级链

| 目标通道 | 实际走到 | 结果 |
|---------|---------|------|
| B 站 SSH 只读复算 | 拉取 run 目录产物 + 逐文件读数 | 命中（14 条 E1） |
| 本地代码复算 | 读 `metric_contract.py` / `_execution.py` / `_code_generation.py` / `codegen_evidence.py` / `config.py` | 命中（全部锚点行号已核） |
| 现场探路重放 | 探路 1 / 2a / 2b 三次 | 命中（1 失败逐字同、2a 配置校验拒绝、2b PASS） |
| 外部学术检索 | 未走 | 不适用（§2.3 豁免） |

### 2.5 标准工具复用检查（立项前置）

| 问题域 | 候选标准工具 | 接入成本 | 许可 / 离线约束 | 判定 |
|--------|-------------|---------|----------------|------|
| 占位符识别 | 仓内 `codegen_evidence.is_placeholder_metric` | 低：已有 | 零新增依赖 | **直接复用** |
| 蓝图指标解析 | 仓内 `codegen_evidence.resolve_metric` / `blueprint_metric` | 低：已有 | 零新增依赖 | **直接复用** |
| 计划指标解析 | 仓内 `_code_generation._plan_metric`（B-38 M2-A） | 低：已有 | 零新增依赖 | **提升为公共函数复用**（见 §3.3） |
| 指标名归一 | 仓内 `codegen_evidence.normalize_metric` | 低：已有 | 零新增依赖 | **复用 + 扩展候选集**（全名 → 短名） |
| YAML 解析 | 仓内既有 `yaml`（PyYAML） | 低：已有 | 零新增依赖 | **复用** |
| 外部指标 schema 校验库（如 `great-expectations` / `pandera`） | 高：新依赖 | 需引入第三方运行时依赖，违反「零新增依赖」 | 排除：把「本 run 该用哪个指标」的语义外置给通用数据校验库，无法解决「名字从哪来」 |
| 外部命名归一库（如 `rapidfuzz`） | 中：新依赖 | 模糊匹配与 DESIGN I-2「唯一命中」冲突 | 排除：模糊匹配风险高且不可审计 |

- **自研理由**：不成立——四个问题域全部命中仓内既有实现，本批**不新造解析器**。
- **未采用工具的证据**：`rapidfuzz`/`great-expectations`/`pandera` 均需新增第三方依赖，与 P-348「零新增第三方依赖」硬约束冲突；且三者都不能提供「主指标名该从哪一档来源取」的语义。

---

## 3. 调研发现

### 3.1 现场证据（E1，来自 B 站 `g7-baseline-p346`）

| ID | 事实 | 证据位置 | 关键读数 |
|---|---|---|---|
| E-1 | Stage 12 首次执行失败 | `stage-12/stage_verdict.json` | `status=failed`、`exit_class=metric_invalid`、`elapsed_sec=7.886` |
| E-2 | 失败码为「指标不存在」而非「实验失败」 | `stage-12/metric_contract.json` | `ok=false`；`failures=[metric_missing: metric 'primary_metric' not found in results, metric_n_eval: no numeric evaluations found]`；`values=[]` |
| E-3 | **实验本身成功**（反证核心） | `stage-12.bak-metric-invalid-1/runs/run-1.json` | `status=completed`、`returncode=0`、`elapsed_sec=7.758`、`timed_out=false` |
| E-4 | 真实结果含大量指标键 | `stage-12/runs/results.json` | `source=stdout_parsed`、**226** 个指标键；顶层 `f1=0.0`；条件路径键 `…/f1=0.0909` |
| E-5 | 结构化结果按 monitor×条件×seed 分层 | `stage-12/runs/sandbox/_project_1/results.json` | 3 个 monitor × 条件 × `seed_0..2`；每 seed 六键 `f1/precision/recall/detection_delay/false_alarm_rate/n_predictions` |
| E-6 | **Stage 10 已落盘正确指标全名，但零读者** | `stage-10/metric_source.json` | `metric="Change-point detection F1 score"`、`source=blueprint`、`config_metric=primary_metric`、`plan_metric`/`blueprint_metric` 均已填 |
| E-7 | Stage 09 计划只有复数 `metrics` 列表，无 primary 标记 | `stage-09/exp_plan.yaml` | `metrics:` 为 6 项字符串列表（`Change-point detection F1 score` 等）；无 primary 标记、无 direction、无 baseline 标量 |
| E-8 | Stage 11 期望全 null（症状非原因） | `stage-11/metric_expectation.json` | `metric/direction/baseline/canary/expected_conditions` 全 null |
| E-9 | `metric_expectation.metric` **不参与**指标名解析 | 探路 1（手写 `{"metric":"f1"}`） | 错误与首跑**逐字相同**（仍为 `metric 'primary_metric'`） |
| E-10 | 方向字段合法值只有二值 | 探路 2a（`metric_direction: higher`） | 配置校验直接拒绝：`Invalid experiment.metric_direction: higher`（合法值仅 `minimize` / `maximize`） |
| E-11 | **改配置即可通过**（阻塞点唯一化） | 探路 2b（`metric_key: f1` + `metric_direction: maximize`） | PASS：`metric_contract` gate pass、`elapsed_sec=7.827`、`verdict=pass` |
| E-12 | 正式配置根本未设这两个键 | `~/config.g7-field.yaml` 的 `experiment:` 段 | 仅 `mode/time_budget_sec/max_iterations/sandbox/opencode/cli_agent/code_agent`；无 `metric_key` / `metric_direction` |
| E-13 | `metric_source.json` 全仓无读者 | 全仓 grep `metric_source` | 仅命中写盘点与无关同名局部变量 |
| E-14 | 该缺陷**不是 p346 私有** | 取证 §5 影响面 | `metric_key` / `metric_direction` 缺省是全项目默认行为；历史 `stage-12.bak-*` 全为空壳 |

### 3.2 代码根因（R-x）

| ID | 结论 | 证据 | 反证 / 排除 | 代码锚点 |
|---|---|---|---|---|
| **R-1** | **主因**：Stage 12 把 `config.experiment.metric_key` 直接当指标名传入契约校验，无任何其它来源 | E-2 报错字面量 `primary_metric`；E-12 配置无该键；E-11 改配置即通过 | 排除「实验无指标」：E-3 `returncode=0` + E-4 的 226 键 | [_execution.py L1002-L1014](../../researchclaw/pipeline/stage_impls/_execution.py#L1002-L1014)（`metric_key=config.experiment.metric_key`） |
| **R-2** | **次因**：默认方向 `minimize` 与 F1 类指标语义相反 | E-10 默认值；E-11 探路同时改了方向才过 | 本 run `baseline/canary=null`，方向分支不参与裁决 ⇒ **方向缺陷在本 run 未演示**（机制性陈述） | [config.py L726-L727](../../researchclaw/config.py#L726-L727)（`metric_key="primary_metric"` / `metric_direction="minimize"`） |
| **R-3** | **结构因 A**：expectation 路径只认单数键 | E-8 全 null | 排除「Stage 11 是原因」：E-9 证明该字段不参与指标名解析 | [metric_contract.py L208-L283](../../researchclaw/pipeline/metric_contract.py#L208-L283)（`parse_metric_expectation` 键白名单为单数） |
| **R-4** | **结构因 B**：exp_plan 路径的键与实际形态不匹配（单数 `primary_metric` vs 复数 `metrics:` 列表） | E-7 实测形态 | 排除「Stage 09 未产出指标」：E-7 显示 6 个指标名都在，只是形态不匹配 | [_code_generation.py L157-L191](../../researchclaw/pipeline/stage_impls/_code_generation.py#L157-L191)（`_plan_metric` 按 `metrics` 列表首个非占位符项解析） |
| **R-5** | **结构因 C**：`stage-10/metric_source.json` 零读者——正确答案早已落盘但无消费方 | E-6 内容 + E-13 grep | 排除「Stage 10 也没解析出来」：E-6 显示 `source=blueprint`、`metric` 为正确全名 | [_code_generation.py L3414-L3437](../../researchclaw/pipeline/stage_impls/_code_generation.py#L3414-L3437)（写盘）、[codegen_evidence.py L1343-L1358](../../researchclaw/pipeline/codegen_evidence.py#L1343-L1358)（`resolve_metric` 读蓝图） |
| **R-6** | **形态因**：蓝图声明全名、结果键为短名，二者无法直接相等 | E-6 全名 vs E-4/E-5 短名 `f1` | 排除「同名不同义」：`Change-point detection F1 score` 的归一末段即 `f1` | [codegen_evidence.py L1214](../../researchclaw/pipeline/codegen_evidence.py#L1214)（`normalize_metric` 只做小写/空白/连字符规范化，不做末段抽取） |
| **R-7** | **层级因**：顶层退化键 `f1=0.0` 与条件路径键 `…/f1` 会被同一收集器混收 | E-4 顶层 `f1=0.0` 与路径 `…/f1=0.0909` 并存；探路 2b 的 145 个值中大量 `0.0` | 排除「全部值都退化」：E-5 显示条件层非零值存在 | [metric_contract.py L52-L75](../../researchclaw/pipeline/metric_contract.py#L52-L75)（`metric_values` 同时接受精确 / `<prefix>/<key>` / `<key>_mean` 三形态，**不区分层级**） |
| **R-8** | Stage 09 的提示词模板未要求模型声明主指标（缺声明即无法 fail-fast） | prompts 目录 grep `primary_metric` 仅 3 处，全在 Stage 10 代码生成 prompt 的 CEILING/FLOOR 语境（指生成代码里的指标变量名，与 exp_plan 声明无关） | 排除「模板已要求但模型不遵守」：模板根本没有该要求 | `researchclaw/prompts/`（Stage 10 codegen prompt） |

**结论**：R-1 是**唯一直接阻塞点**（探路 2b 以单一改动通过，E-11）；R-2..R-8 是**同族缺陷**：链路上「本实验的主指标是什么」在四个环节各自丢失或退化，且每个环节都本已持有或可机械推出答案。

### 3.3 溯源：Stage 10 早已实现「plan 优先于 config」（B-38 M2-A）

`_plan_metric`（[_code_generation.py L157-L191](../../researchclaw/pipeline/stage_impls/_code_generation.py#L157-L191)）的 docstring 明言：

> The config key used to be the only source, so a scenario-specific metric (`auroc_delta`) was replaced by the `primary_metric` default before the blueprint was even written. Reading the plan first keeps generation tied to the experiment that was designed.

三点事实：

1. **同一根因已在 2026-12-09（B-38 M2-A）被识别并修过一次**，修的是 **Stage 10 生成侧**——生成侧改为「蓝图 → plan → config」。
2. **Stage 12 契约侧从未同步**：`resolve_contract_metric` 不存在，Stage 12 仍读 config 字面量（R-1）。这就是「修了一半」的形态：生成侧已能拿到正确名，校验侧拿不到。
3. **`_plan_metric` 已经正确处理了复数 `metrics:` 列表**（取首个非占位符项，支持 dict 的 `name`/`metric`/`key`）——正是 E-7 的实际形态。

**直接结论（衔接 DESIGN D-348-9）**：Stage 12 的第二档**必须复用** `_plan_metric`，不得另写一份 YAML 解析——否则同一语义在仓内出现双实现，且新实现极易退回「只认 `primary_metric` 单数键」而重蹈 R-4。

---

## 4. 综合分析

### 4.1 关键发现总结

1. 阻塞点是**单点的**（R-1）：一个实参 `metric_key=config.experiment.metric_key`；探路 2b 只改配置即通过 [★★★★★]
2. 链路是**系统性丢失**的：四个环节（R-2 方向 / R-3 expectation / R-4 plan 形态 / R-5 真值源零读者）各自丢一次，任一环节被修好都能独立缓解，但都不足以让名字自动到位 [★★★★★]
3. 正确答案**早已落盘**（R-5 / E-6 / E-13）：不是「没人观察过」，而是「观察结果没有消费方」 [★★★★★]
4. 名字之外还有**两重第二重误判**：形态（R-6 全名 vs 短名）与层级（R-7 顶层退化 `0.0` vs 条件路径非零）[★★★★☆]
5. Stage 09 缺声明**不可 fail-fast**（R-8）：模板未要求声明，fail-fast 会把未来所有 run 卡死在 Stage 09 [★★★★☆]

### 4.2 技术 landscape

| 既有能力 | 位置 | 现状 |
|---|---|---|
| 蓝图指标解析 + 占位符识别 | `codegen_evidence.resolve_metric` / `is_placeholder_metric` | 已有，Stage 12 未调用 |
| 计划指标解析（复数列表形态） | `_code_generation._plan_metric` | 已有（私有），仅 Stage 10 调用 |
| 真值源落盘 | `stage-10/metric_source.json` | 已有写、零读 |
| 契约校验与阈值 | `metric_contract.validate_metrics` | 已有（P-247/P-256/P-270），本批不改阈值 |
| 值收集（三形态，不分层级） | `metric_contract.metric_values` | 已有，本批扩候选集 + 层级标记 |
| Stage 09 缺指标守卫 | `_experiment_design._metric_contract_gap` | **已有 PAUSE 语义**（`metrics_missing` / `metrics_placeholder` → PAUSED），与 Q1 裁决「降级为 WARN」直接冲突，须在实施阶段处理 |

### 4.3 研究空白

1. **「同一个指标」在四处的形态差**（全名 / 短名 / 路径键 / `_mean` 后缀）目前**没有任何统一归一层**——Stage 10 的入口契约用 `normalize_metric`（只规范化，不做末段抽取），Stage 12 的收集器只做后缀匹配；两层各自为政。
2. **层级语义无归属**：结果集里「顶层键」与「条件路径键」谁是主指标，仓内没有任何判据（R-7 只在 Stage 10 `…/f1` 与顶层 `f1` 混收时暴露）。
3. **缺声明的处置缺口**：Stage 09 有 PAUSE 守卫但无「可观测的降级」形态——一旦降级为 WARN，缺声明必须落一个可计数、可审计的独立产物，否则缺陷会静默复发（这正是 E-13 的老毛病）。

---

## 5. 幻觉抑制审查（Step 2 Review）

### 5.1 外部引用验证

| 引用 | ID | 验证方式 | 状态 |
|---|---|---|---|
| （无外部引用） | — | §2.3 S1 豁免：不使用外部来源 | 不适用 |

### 5.2 技术声明验证

| 声明 | 来源 | 验证状态 |
|---|---|---|
| Stage 12 只从 config 取指标名 | [_execution.py L1002-L1014](../../researchclaw/pipeline/stage_impls/_execution.py#L1002-L1014) 本地读码 | ✅ 已验证（E1/E3） |
| `metric_key` / `metric_direction` 默认值 | [config.py L726-L727](../../researchclaw/config.py#L726-L727) 本地读码 | ✅ 已验证 |
| `metric_source.json` 内容与零读者 | 现场实测（E-6）+ 全仓 grep（E-13） | ✅ 已验证 |
| `metric_values` 三形态不分层 | [metric_contract.py L52-L75](../../researchclaw/pipeline/metric_contract.py#L52-L75) 本地读码 | ✅ 已验证 |
| `_plan_metric` 已处理复数 `metrics:` | [_code_generation.py L157-L191](../../researchclaw/pipeline/stage_impls/_code_generation.py#L157-L191) 本地读码 | ✅ 已验证 |
| `expectation.metric` 不参与解析 | 探路 1 现场（E-9） | ✅ 已验证（错误逐字相同） |
| 方向缺陷「本 run 未演示」 | E-10/E-11 + `baseline/canary=null` | ✅ 已验证（标为机制性陈述） |
| prompts 目录 `primary_metric` 仅 3 处且语境为代码生成变量名 | prompts 目录 grep + 语境核对 | ✅ 已验证 |
| Stage 09 已有缺指标 PAUSE 守卫 | [_experiment_design.py L120-L136](../../researchclaw/pipeline/stage_impls/_experiment_design.py#L120-L136) + L436-L473 本地读码 | ✅ 已验证 |

### 5.3 待修正项

- [x] 无 FALSIFIED 断言；§5.2 全部 ✅ 均绑定 E1（现场读数）或 E3（本地读码，附文件行号）
- [x] 方向缺陷（R-2）已明确标注「本 run 未演示」，不写成「已复现」
- [x] E-1..E-14 的读数口径已分离（顶层 `f1=0.0` / 条件路径 `…/f1=0.0909` / seed 层 `precision=0.0476` 三者来源不同，不并列成同一组读数）

---

## 6. 对设计的输入

### 6.1 可用的技术方案

| 编号 | 方案 | 对应发现 |
|---|---|---|
| S-1 | 四档优先级链：`metric_source.json` → `plan_metric()` → `expectation.metric` → `config.metric_key`（占位符不采纳） | R-1 / R-3 / R-4 / R-5 |
| S-2 | 全名 → 短名归一候选集（末段抽取 + snake_case 全名），唯一命中否则显式歧义 | R-6 |
| S-3 | 层级短路 `path > mean > top`，顶层全零且存在 `n_predictions` 判退化 | R-7 |
| S-4 | 方向同优先级解析，兜底必须留痕 | R-2 |
| S-5 | 占位符在 Stage 12 显式失败（独立失败码，不伪装成 `metric_missing`） | R-1 / E-2 |
| S-6 | Stage 09 缺声明降级为 WARN + 独立文件落账 | R-8 |
| S-7 | 复用（提升为公共）`_plan_metric` 作为唯一 plan 解析实现 | §3.3 |

### 6.2 关键约束

1. **零新增第三方依赖**（§2.5 已核：四个问题域全部命中仓内既有实现）。
2. **不改 `validate_metrics` 的既有阈值与判定**（baseline / canary / zero / `n_eval` 逐字保留）。
3. **不改 Stage 10 生成链**（P-341..P-347 已闭环；本批只**读**其产物）。
4. **单向依赖**：`metric_contract` 只读 `codegen_evidence` 的公开函数，不反向依赖 Stage 10 内部（`plan_metric()` 提升后仍须满足）。
5. **零静默**：解析失败、命中歧义、顶层退化三类都必须产生显式失败码。

### 6.3 风险

| 风险 | 缓解 |
|---|---|
| 归一误配（`f1` 撞 `f1_macro`） | 唯一命中约束 + 歧义显式失败 |
| 新失败码破坏既有断言 | 旧码语义保留，新码仅在对应场景新增 |
| 老 run 无 `metric_source.json` | 四档链天然回退，除占位符外行为等价现状 |
| Stage 09 已有 PAUSE 守卫与 Q1「降级为 WARN」冲突 | 实施阶段必须在 [IMPLEMENTATION.md](./IMPLEMENTATION.md) 中显式定位降级点，不得静默并存 |
| 方向修复仅在有 baseline 的 run 才显效 | 验收补一条带 baseline 的方向用例 |

### 6.4 未决项登记（四元块）

- **U-1 Stage 09 PAUSE 守卫的降级边界**
  - **判据**：Stage 09 缺声明时管线**不失败**（WARN + 独立文件落账），而其它 schema 缺失（baselines / proposed_methods / ablations）仍 PAUSE
  - **触发条件**：IMPLEMENTATION 落地 `_metric_contract_gap` 调用点时
  - **当前倾向**：只把「指标缺失」一项从 PAUSE 条件中摘出，其余条件不动
  - **证据等级**：E1（本地读码 `_experiment_design.py` L436-L473）

- **U-2 `plan_metric()` 的公共落点**
  - **判据**：Stage 10 与 Stage 12 共用同一实现，且 `metric_contract` 不 import Stage 10 内部符号
  - **触发条件**：IMPLEMENTATION 决定落点时
  - **当前倾向**：落 `codegen_evidence.py`（Stage 10 侧已依赖它），`metric_contract` 单向读它
  - **证据等级**：E1

- **U-3 审计字段的写入方**
  - **判据**：`stage-12/metric_contract.json` 的五个审计字段在 pass 与 fail 两侧都写全
  - **触发条件**：IMPLEMENTATION 定位写入点时
  - **当前倾向**：由 Stage 12 出口在 `_validate_metrics` 返回后合并写入（`MetricContractResult` 不改既有字段语义）
  - **证据等级**：待核

- **U-4 方向兜底留痕的落点**
  - **判据**：方向兜底时必留痕，且不写 `stage_health.json`（该文件由 executor 在 stage 结束整体覆写）
  - **触发条件**：IMPLEMENTATION 定位写入点时
  - **当前倾向**：写独立文件 `stage-12/metric_declaration.json`
  - **证据等级**：E1（executor 覆写行为 + `_helpers.StageResult` 无 warnings 字段）

---

## 7. 参考文献

- [arc-b-site-stage12-metric-contract-20261212.md](../../docs/arc-b-site-stage12-metric-contract-20261212.md)——B 站现场取证底稿（本文件 E-1..E-14 的原始出处）
- [arc-b-site-housekeeping-20261212.md](../../docs/arc-b-site-housekeeping-20261212.md)——B 站清理方案（临时文件清单）
- [DESIGN.md](./DESIGN.md) v1.3——本批设计（决策 D-348-1..9 的落点）
- [CHECKLIST.md](./CHECKLIST.md) v1.3——本批验收清单
- 仓内代码锚点：[_execution.py](../../researchclaw/pipeline/stage_impls/_execution.py)、[metric_contract.py](../../researchclaw/pipeline/metric_contract.py)、[codegen_evidence.py](../../researchclaw/pipeline/codegen_evidence.py)、[_code_generation.py](../../researchclaw/pipeline/stage_impls/_code_generation.py)、[_experiment_design.py](../../researchclaw/pipeline/stage_impls/_experiment_design.py)、[config.py](../../researchclaw/config.py)

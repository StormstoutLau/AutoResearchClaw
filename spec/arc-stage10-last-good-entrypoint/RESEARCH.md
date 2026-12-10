---
id: arc-stage10-last-good-entrypoint-RESEARCH
type: design
version: 1.0
status: verified
date: 2026-12-09
depends: [arc-stage10-model-output-quality, arc-stage10-late-rewrite-guard, arc-stage10-late-write-contract-gate, arc-stage10-repair-transaction]
upstream: arc-master-roadmap
---

# 调研：Stage 10 入口被晚期写入覆盖与 last-good 缺失（B-39 后续）

> **批次**：P-341（T3，Layer-0，零代码 / 零门禁）。
> **性质**：P-340 复测（B 站 `g7-baseline-p340`）取证复盘 + 根因分析，不回滚、不改写 P-340 语义。
> **取证副本**：`D:\tmp\p340-forensics\stage-10\`（B 站 `~/arc-runs/g7-baseline-p340/stage-10` 原样拉取）与 `p340-stage10.log`。

## 1. 触发与问题

P-340（M1 契约注入 / M2 失败文件 best-of-2 / M3 入口模板兜底）合并后，B 站 `g7-baseline-p340` 仍在 Stage 10 失败：

- `stage_verdict.json`：`status=failed`、`exit_class=hard_contract`、`attempts=26`、`elapsed_sec=6359.274`、`tokens=46381328`；
- 失败原因：`main.py missing if __name__ == "__main__": block; main.py never prints METRIC_DEF`；
- 修复读数：`repair.accepted=[evaluate.py, training.py]`、`rejected=[config.py, data.py, main.py, methods.py, models.py]`、`rounds=13`。

**核心问题**：

> 为什么 M1/M2/M3 都已启用，一次曾被证明合格的 `main.py` 仍被覆盖成 `config.py` 内容，且没有任何机制把它恢复？

## 2. 已核事实（现场 E1）

### 2.1 证据清单

| # | 证据 | 路径（副本） | 关键读数 |
|---|---|---|---|
| E-1 | 判决 | `stage_verdict.json` | `exit_class=hard_contract`；`entrypoint=fail` |
| E-2 | 重试汇总 | `attempt_summary.json` | 7 条轮次记录（6 条 hard_validation + 1 条 stop_loss）；`stop_loss` 收尾于 `entrypoint_contract x2` |
| E-3 | 修复轨迹 | `repair_trace.jsonl` | 13 行，无 `phase=repair_request`、无 `sample` 字段 |
| E-4 | 沙箱快照 1 | `agent_runs/attempt_001/main.py` | 4924 B，`sha256=adcc…`；本地 `entrypoint_issues()==[]` |
| E-5 | 沙箱快照 2 | `agent_runs/attempt_002/main.py` | 2675 B，`sha256=78e5…`；与 `config.py` **逐字节相同** |
| E-6 | 沙箱快照 3 | `agent_runs/attempt_003/main.py` | 2988 B，仍为 config 形态 |
| E-7 | 终局落盘 | `experiment/main.py` | 3291 B，`sha256=ea54…`，内容为 `Config/get_config/experiment_conditions` |
| E-8 | 终局数据模块 | `experiment/data.py` | 10190 B，含 `def get_dataset`（L312）；`sha256=7838…` |
| E-9 | 写盘授权 | `write_grant.json` | `main.py=ea54…`、`data.py=3633…`（= 快照 3 的 data.py） |
| E-10 | 对齐报告 | `alignment_report.json` | `blueprint_symbol_missing: data.py: get_dataset`（生成于 13:03） |
| E-11 | 探针 | `integration_probe.json` | `ok=true`，含 `data:get_dataset` 与 `entrypoint` 步通过（13:19） |
| E-12 | 运行日志 | `p340-stage10.log` | 12:03 生成合格 main.py；12:11 exec-fix 后失守；13:19 终局失败 |

### 2.2 时间线（本地时间 CST）

| 时刻 | 事件 | 锚点 |
|---|---|---|
| 12:03:36 | 顺序生成完成，`main.py` 151 行、hash `adcc…`，入口契约 **通过** | 日志 L105；E-4 |
| 12:03:36 | `Exec-fix iter 0: crashed (rc=1)`；日志出现 `Targeted repair: training.py:82`，但**无** `Targeted repair applied to` | 日志 L121-L125 |
| 12:07:31 → 12:11:29 | 两次 LLM 调用后 `Exec-fix iter 1: code runs OK` | `llm_calls.jsonl` #20/#21 |
| 12:11（快照 2） | `main.py` 变成 2675 B，与 `config.py` 相同 | E-5 |
| 12:11:29 → 12:18:16 | Review 1 轮 `REVISE/10 critical`，第 2 轮 JSON 不可解析 | 日志 L126-L132 |
| 12:18:16 | 复核报 `main.py` 缺 guard、`Config` 同时定义于 `config.py/main.py`；`get_dataset` 缺失 | 日志 L136-L151 |
| 12:26:24 | 快照 3：`main.py` 仍 config 形态；`data.py` 已无 `get_dataset` | E-6 |
| 12:33 / 12:40 / 12:52 / 13:01 / 13:07 / 13:12 | 6 次入口重写被拒；其中 ≥4 次含 `METRIC_DEF names 'Change-point'` | 日志 L185-L224 |
| 12:40:13 | `no module exposes an entry function`（M3 未触发） | 日志 L188 |
| 13:03:14 | alignment 以 soft gate 记录 `get_dataset` 缺失 | E-10 |
| 13:15:02 | `probe repair round 1/3 for data.py` | 日志 L231 |
| 13:19:30 | 终局 `main.py` 仍不可运行 → `hard_contract` | 日志 L235-L237 |

### 2.3 调研档位

**S2 探索型**（新失败模式 + 修复路径设计选择）：外部来源 8 条（7 条 T1 arXiv 已解析 + 1 条 T2 预印本）。

### 2.4 降级链

| 目标通道 | 实际走到 | 结果 |
|---|---|---|
| B 站 SSH 实读 | `scp -r` 拉取 `stage-10` + `p340-stage10.log` | 命中（85 文件 / 439 KB） |
| 本地复算 | 仓内 `entrypoint_issues()` 直接跑 3 个 `main.py` | 命中（快照 1 无问题，终局/快照 2 各 2 项） |
| 外部检索 | `WebSearch`（arXiv abs 页）+ `WebFetch`（2603.24631） | 命中 7 条；摘要级，未逐字读全文 |

## 3. 根因分析

| ID | 结论 | 证据 | 反证 / 排除 | 代码锚点 |
|---|---|---|---|---|
| **R-1** | **主因**：exec-fix 的“全文件兜底修复”把模型回包里的**所有文件**无条件合并，`main.py` 被 `config.py` 内容覆盖，且只以“沙箱退出码 0”为接受条件 | 快照 2 的 `main.py` 与 `config.py` 逐字节相同（E-5）；窗口内无 `Targeted repair applied` 日志，说明走了 fallback；随后复核立即报 guard 丢失（L142） | Review 合并路径有 `_guard_rewrites` + `_protect_entrypoint`，若损坏在 Review 应打印 `Review edit rejected`——日志无此条，排除 Review | [code_agent.py L3868-L3882](../../researchclaw/pipeline/code_agent.py#L3868-L3882)（`merged.update(fixed)` 无守卫） |
| **R-2** | 合格入口没有 last-good 快照：`_protect_entrypoint` 仅在“旧 main 合法且新 main 非法”时回滚；旧版本一旦被覆盖，后续所有守卫均失效 | 快照 1 之后再未出现合格 `main.py`；12:26/12:49/13:03 三轮入口修复均基于坏版本 | 不是 `_ensure_entrypoint` 的“内存/磁盘择优”问题：两侧都已是坏版本 | [code_agent.py L2716-L2738](../../researchclaw/pipeline/code_agent.py#L2716-L2738)；[_code_generation.py L1257-L1312](../../researchclaw/pipeline/stage_impls/_code_generation.py#L1257-L1312) |
| **R-3** | M3 对本项目**结构性失效**：入口白名单只有 `main/run/run_experiment/train/evaluate/experiment/execute`，项目暴露的是 `train_model(config, dataset)`；模板又以零参调用；且 `files` 排除了 `main.py`，无法复用 last-good 入口 | 日志 `no module exposes an entry function`；`training.py` 实测定义 `train_model`（快照 2 L98） | 不是“模型没给入口函数”——真实入口存在，只是命名不在白名单 | [entrypoint_contract.py L31-L39](../../researchclaw/pipeline/entrypoint_contract.py#L31-L39)、[L424-L461](../../researchclaw/pipeline/entrypoint_contract.py#L424-L461) |
| **R-4** | 指标名只做大小写/空格/连字符规范化，缺少“规范名 → 入口可打印名”的机械映射，导致合格重写被连续拒绝 | `normalize_metric("Change-point")=change_point` ≠ `change_point_detection_f1_score`；6 次拒绝中 ≥4 次含该原因 | 不是 evidence gate 误判：写前校验是 P-328 的既定设计；本批不改比较严格性，只补输入 | [codegen_evidence.py L1019-L1020](../../researchclaw/pipeline/codegen_evidence.py#L1019-L1020)；[_code_generation.py L934-L952](../../researchclaw/pipeline/stage_impls/_code_generation.py#L934-L952) |
| **R-5** | M2 best-of-2 的覆盖面被高估：采样只存在于 stage 的 per-file 修复循环；入口修复、exec-fix、Review 合并均不采样 | `repair_trace.jsonl` 13 行且无 `sample` 字段（E-3）；入口硬失败直接 return，早于任何采样 | 不是 `best_of=1` 配置问题（默认 2） | [_code_generation.py L3511-L3546](../../researchclaw/pipeline/stage_impls/_code_generation.py#L3511-L3546)、[L4968-L5006](../../researchclaw/pipeline/stage_impls/_code_generation.py#L4968-L5006) |
| **R-6** | `data.py:get_dataset` 的 block_edit 修复连续 3 次因响应截断而未提交；最终靠 probe repair 才补齐 | trace 第 6/9/11 行 `truncated_after_escalation` + `missing data.py:[get_dataset]`；13:15 probe repair；终局 `data.py` 含 `get_dataset`（E-8） | 排除“对齐报告=磁盘态不一致”：13:03 报告与当时快照 3 一致，13:15 之后才修好，**报告陈旧**而非误判 | [_code_generation.py L1669](../../researchclaw/pipeline/stage_impls/_code_generation.py#L1669)（block_edit 大文件符号修复）、[L1889-L1939](../../researchclaw/pipeline/stage_impls/_code_generation.py#L1889-L1939)（截断续写后仍拒绝） |

**结论**：P-340 的 M1（契约注入）与 M2（失败文件采样）本身按设计工作；失败来自**写入路径的守卫不对称**（R-1）与**合格Artifact 不可恢复**（R-2），叠加 M3 白名单（R-3）和指标名输入缺失（R-4）。

### 3.1 标准工具复用检查（Step 0）

| 问题域 | 候选标准工具 | 接入成本 | 许可 / 离线约束 | 判定 |
|---|---|---|---|---|
| 晚期写入回退 | 仓内 `_guard_rewrites` / `_protect_entrypoint` | 低：已有 | 无新增依赖 | **复用**（扩展到所有写入点） |
| 入口合成 | 仓内 `synthesize_entrypoint` | 低：已有 | 无 | **复用 + 扩白名单** |
| 修复候选评估 | 仓内 `_assess_repair_candidate` | 低：已有 | 无 | **复用到入口修复** |
| 局部编辑 | 仓内 `patch_edit` / `difflib` | 低：已有 | 无 | **复用**（替代整文件兜底） |
| 静态契约 | pylint / pyright / ruff | 中：环境已有 pylint | 可离线 | 沿用（不新增） |
| 事务化回滚 | 仓内 `stage10_repair_transaction` | 低：已有 | 无 | **复用**（不新造机制） |
| 外部 agent 框架 | Aider / OpenHands / Agentless | 高：替换生成循环 | 运行时重 | 排除（超出本批范围） |
| 语法约束解码 | SynCode / XGrammar | 高：需端点支持 | B 站端点不暴露 | 排除（M0 未完成，维持 P-340 非目标） |

## 4. 已核事实（外部）

| ID | 来源 | 类型 | 关键结论 | 与本批关系 |
|---|---|---|---|---|
| S-1 | Olausson et al., *Is Self-Repair a Silver Bullet for Code Generation?*, arXiv:2306.09896（v5，2024-02-02） | T1 论文 | 计入成本后自修复收益有限，瓶颈在模型对自身代码的反馈质量 | 解释“多轮重写不等于更好”，支持机械守卫而非继续加轮次 |
| S-2 | Xia et al., *Agentless*, arXiv:2407.01489（2024-07-01） | T1 论文 | 定位 → 修复 → 补丁验证的简化管线在 SWE-bench Lite 上 27.33% / $0.34（v1 摘要读数；v2 为 32.00% / $0.70，P-339 调研已核） | 支持“修复必须绑定补丁验证”，反对无守卫整文件覆盖 |
| S-3 | Ugare et al., *SynCode: LLM Generation with Grammar Augmentation*, arXiv:2403.01632 | T1 论文 | 语法引导解码把语法/缩进错误降低 >90% | 仍属非目标（需端点支持），本批不引入 |
| S-4 | Kim et al., *Coherence Collapse*, arXiv:2603.24631（v2，2026-05-26） | T1 论文 | 60-69% 失败轨迹已到达并修改正确函数却仍产出错补丁；“到达正确代码后又覆盖/抖动”是最大主题；5 例补丁与 gold 逐字节相同后被后续编辑破坏，**edit-commit checkpoint 全部恢复** | 直接支持 last-good 快照与写入守卫 |
| S-5 | Wang-Lin et al., *If It's Not Buggy, Don't Fix It*, arXiv:2609.10123（2026-09-09） | T1 论文 | LLM 在无 bug 程序上也“发现” bug；破坏正确程序的比率高于修复错误程序；整文件编辑比 search-replace 更易出错 | 与本批 R-1 完全同构；支持把整文件兜底改为局部编辑 |
| S-6 | Chen et al., *CodeT*, arXiv:2207.10397（2022-07-21） | T1 论文 | 生成测试 + 双执行一致性选择候选，显著提升 pass@1 | 作为“机械选择器”依据；本批不生成测试，只复用其判据思想 |
| S-7 | *Does Fixing Break Security?*, arXiv:2608.13404（v2） | T1 论文 | 迭代修复中 13.8% 场景至少一次回归；资源重构占 79%；第 3 轮为最优停止点 | 支持有界轮次与“回归即回滚” |
| S-8 | *Reassessing One-Round Test-Time Refinement for Code Generation*, preprints.org 202608.0854 | T2 预印本 | 17/21 个实验格出现回归，部分配置回归多于修复 | 仅作线索，不作为门禁判据 |

**外部结论**：本批要做的不是“更强的修复”，而是**到达正确状态后的保持机制**（checkpoint / 写入守卫 / 回归回滚）；这与 S-4/S-5/S-7 一致，也与 P-340 已实现的事务化方向一致。

## 5. 范围与推荐

| 级别 | 内容 |
|---|---|
| **A（最小）** | 所有写入路径（exec-fix 兜底、Review 合并、alignment regen、probe repair、入口修复）统一走 `_guard_rewrites` + `_protect_entrypoint`；入口首次通过即写 last-good 快照，终局 gate 失败前按机械判据恢复 |
| **B（推荐）** | A + 入口合成支持 `<verb>_model` / `fit_*`（白名单来自蓝图与探针契约）并允许复用 last-good `main.py`；指标规范名由 plan/blueprint 机械生成；入口修复复用 `_assess_repair_candidate` 与 N=2 |
| **C（后续）** | 语法约束解码（端点支持后另立项） |
| **D（非目标）** | 放宽指标名为模糊匹配、LLM-as-judge、换模型、改端点 |

**验收**

| ID | 判据 |
|---|---|
| A-1 | 任一写入路径合并后 `main.py` 入口契约不回退；trace 有 `rejected`/`restored` 记录 |
| A-2 | 入口首次通过即快照 last-good；终局失败前尝试恢复，恢复候选须过同一契约 |
| A-3 | 合成入口支持真实入口命名（含 `train_model` 一类），并允许复用 last-good `main.py`；无可用入口时仍 fail loudly |
| A-4 | 指标规范名机械生成（plan/blueprint），入口校验仍拒绝不等价名，不放宽为模糊匹配 |
| A-5 | 入口修复复用机械选择器与 N=2，trace 记 `sample/samples/samples_used` |
| A-6 | evidence / M1 / M3 事务语义不变；零新增依赖；不改端点/模型 |
| A-7 | 以本次 7 文件 + 3 快照构造离线回放，断言“合格入口被覆盖后可恢复” |
| A-8 | 成本读数：写入被拒次数、恢复次数、额外调用与 wall-clock |

## 6. 边界与未决项

- 本批 Layer-0：只出调研与设计输入，零代码、零门禁、不部署 B 站。
- **U-1 last-good 粒度**
  - **判据**：快照命中率与恢复成功率可离线测量
  - **触发条件**：A-2 实施前
  - **当前倾向**：仅 `main.py` 先做，其余文件沿用现有事务
  - **证据等级**：E1
- **U-2 合成入口调用签名**
  - **判据**：模板生成后能在沙箱执行并以真实测量值退出
  - **触发条件**：A-3 设计时
  - **当前倾向**：只调用零参入口；需要参数的入口由 last-good 优先，不猜签名
  - **证据等级**：E2
- **U-3 指标别名来源**
  - **判据**：不引入模糊匹配的前提下，入口拒绝率可测下降
  - **触发条件**：A-4 设计时
  - **当前倾向**：只接受 plan/blueprint 声明的名称及其机械规范化；其余仍拒绝
  - **证据等级**：E1
- **U-4 alignment 报告陈旧**
  - **判据**：终局产物中的 alignment 报告与磁盘一致
  - **触发条件**：probe repair 之后重跑 alignment
  - **当前倾向**：终局重算一次，不改 soft gate 语义
  - **证据等级**：E1

## 7. 立项验收

| ID | 判据 |
|---|---|
| R-1 | 12 条现场证据均有路径与读数，关键哈希可复核（E1） |
| R-2 | R-1..R-6 均给出证据、反证与代码锚点 |
| R-3 | 外部来源 8 条可回源（7 条 arXiv ID 已解析；1 条预印本标 T2） |
| R-4 | A/B/C/D 在成本、可行性、外部支撑上可比较 |
| R-5 | A-1..A-8 可离线测量 |
| R-6 | 非目标与 U-1..U-4 明确；不改变 P-340 已合并语义 |

## 8. Review（调研，独立 pass）

> **独立性声明**（RULE-4 / RULE-5）：本文件由主会话（GLM 基座）撰写；独立复核由**同基座新会话子代理**执行机械复核（26 项断言逐条比对），主会话另行独立计数交叉验证。异构基座在本环境不可用——同基座新会话只消除记忆污染、不消除同分布盲区（RULE-5，arXiv:2502.08788），留待用户以异构模型补审。本批为纯登记型（零代码变更），查证范围 = 锚点文档存在 + 章节真实 + 断言与证据一致；无 diff 为合法态。

### 8.1 机械复核（独立 pass，2026-12-09）

代码行锚点读取于 commit `68cd5df`（E3 绑定）；现场证据为 B 站 `stage-10` 原样副本（E1）。

| 组 | 覆盖项 | 结果 |
|---|---|---|
| A 哈希 | A1 快照 2 `main.py`≡`config.py`；A2 终局/快照 1 字节与哈希；A3 `write_grant.json` 对账 | PASS |
| B 计数 | B1 `rounds` 长度；B2 trace 13 行、phase 集合、sample 键 0 行 | **B1 FAIL → 已修正**；B2 PASS |
| C 日志锚点 | C1 L105/L121/L122/L125 原文；C2 `Targeted repair applied`/`Review edit rejected`/`Late rewrite rejected` 零命中；C3 拒绝 6 次、含 `Change-point` 5 次；C4 L188 | PASS |
| D 代码锚点 | D1 fallback `merged.update(fixed)` 无守卫；D2 白名单 7 项 + `synthesize_entrypoint` 跳过 main.py；D3 `normalize_metric` 仅 lower/空白/连字符；D4 best-of 全仓唯一采样点 + 入口 gate 直接 `return FAILED` | PASS |
| E 数据模块 | E1 终局 `data.py` 10190 B、`get_dataset` L312；快照 3 无该函数 | PASS |

歧义裁决：主会话粗匹配 `"sample` 曾命中 1 行，定位后为 `response_excerpt` 中生成代码的 `"samples"` 字符串字面量（`n_samples` 解析逻辑），非 trace 字段——维持「sample 键 0 行」结论，两个独立计数一致。

**诚实结果列**：本 pass **发现 3 项**（无定额化）：

| ID | 发现 | 严重度 | 修正 |
|---|---|---|---|
| F-1 | §2.1 E-2 写「6 条轮次记录」，实测 `rounds` 数组长 **7** | P2 | 已改为 7 并注明构成 |
| F-2 | R-2 证据列「12:49/13:03 两次修复」漏计 12:26 首轮 | P3 | 已补为三轮 |
| F-3 | S-2 读数未标版本（v1 27.33%/$0.34；v2 32.00%/$0.70） | P3 | 已标注 v1 读数并回指 P-339 |

### 8.2 引用核验四步（Step 2 Review）

| 引用 | ID | 验证方式 | 状态 |
|---|---|---|---|
| S-1 Self-Repair | arXiv:2306.09896 | WebSearch 命中 abs 页；作者/年份/v5 日期一致 | ✅ 已验证 |
| S-2 Agentless | arXiv:2407.01489 | WebSearch 命中 abs/ACM 页；DOI 一致 | ✅ 已验证（v1 读数） |
| S-3 SynCode | arXiv:2403.01632 | WebSearch 命中 abs 页；>90% 降语法错误读数一致 | ✅ 已验证 |
| S-4 Coherence Collapse | arXiv:2603.24631 | WebFetch abs 页全文；60-69%/5 例/checkpoint 读数逐字一致 | ✅ 已验证 |
| S-5 If It's Not Buggy | arXiv:2609.10123 | WebSearch 命中 abs/HTML 页；作者与结论一致 | ✅ 已验证 |
| S-6 CodeT | arXiv:2207.10397 | WebSearch 命中 PDF 与 Semantic Scholar；DOI 一致 | ✅ 已验证 |
| S-7 Does Fixing Break Security | arXiv:2608.13404 | WebSearch 命中 abs 页；13.8%/79%/第 3 轮读数一致；**作者字段未逐一核** | ⚠️ 元数据部分验证 |
| S-8 One-Round Test-Time Refinement | preprints.org 202608.0854 | WebSearch 命中；T2 预印本，只作线索 | ⚠️ 未验证（T2，不作门禁判据） |

### 8.3 Step 2 门禁（D4）

- [x] (a) 无 FALSIFIED 断言；F-1 属本稿数字笔误，已改写并记入 8.1
- [x] (b) 无 CONFLICT / STEP_GAP_OPEN 需仲裁（现场与外部证据方向一致）
- [x] (c) 阻断性断言双源满足：R-1 主因 = 快照哈希（E1）+ 日志锚点（E1）+ 代码锚点（E3@68cd5df）三源
- [x] (d) 假设区条目已转四元块 U-1..U-4 携带进下游

### 8.4 语义复核（主会话，单视角）

- [x] E-1..E-12 均来自拉取的原始文件或运行日志，无转述
- [x] 排除「Review 合并导致损坏」：日志三字符串零命中（8.1 C2 实测），且 Review 路径有双重守卫
- [x] 排除「alignment 报告误判」：报告 13:03 早于 data.py 修好（13:15 probe repair），属陈旧产物
- [x] 未把「模型更强」写成结论；未承诺研究质量；U-1..U-4 均为四元块且触发条件可机械识别

## 9. 与 P-340 的关系（裁决）

P-340 的 M1（契约注入）、M2（失败文件 best-of-2）、M3（入口模板兜底）**保持有效**，不回滚：

- M1 在本次运行中正常工作（逐文件契约块已注入，日志 L77-L105）；
- M2 未触达是因为入口硬失败发生在采样点之前（R-5），属覆盖缺口，不是实现错误；
- M3 未触达是因为白名单不匹配（R-3），属输入缺口。

本批只补“写入守卫 + last-good + 白名单/规范名输入”，不改变 evidence 最终裁决、数值契约与 M1/M3 事务语义。

## 10. P-343 订正（2026-12-09）

P-341 §3 的 **R-4 归因错误**。当时判定「模型把指标名缩写成 `Change-point`，缺规范名映射」；
P-342 复测取证证明：模型与合成模板打印的都是完整全名，是
`codegen_evidence._METRIC_DEF_RE = r"METRIC_DEF:\s*([^\s|;]+)"` 在第一个空格截断，
把 `Change-point detection F1 score` 解析成 `Change-point`。

- 本地 E1：`entrypoint_metric_name('print("METRIC_DEF: Change-point detection F1 score | ...")')`
  返回 `'Change-point'`。
- B 站真实快照 `entrypoint_last_good.py` L171 打印完整全名，仍被拒。
- 该正则自 P-202 引入；p340 的 6 次同型拒绝亦为解析器误判。

**影响**：R-4 的「不做模糊匹配」结论仍成立（不应放宽），但 P-342 的
`canonical_metric_lines` / `expected_literal` 在解析器修复前无法被验证。
修复与重跑分析见 [spec/arc-stage10-metric-def-parser/RESEARCH.md](../arc-stage10-metric-def-parser/RESEARCH.md)。

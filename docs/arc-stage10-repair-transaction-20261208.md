# Stage 10 修复事务化与无进展逃逸调研（B-38 M3 立项，2026-12-08）

> **性质**：Layer-0 调研（**B-38 M3 立项依据**），零代码 / 零门禁变更。只做本地取证、方案比较与社区对标，不构成实施承诺。
> **触发**：p323（26 attempts / 24 rounds）与 p327（单次反馈 3853 s）显示：修复循环各自为政，每轮只重跑当前检查，局部修复可能破坏另一契约；没有“修复事务”，也没有跨轮“无进展”退出。
> **取证环境**：本地仓 `main@3e88576`（P-330 M1 + P-332 M2-A 已合并），源码与测试为 E1；社区资料为 E3，访问 2026-12-08。
> **边界**：① 不改 evidence 失败语义；② 不合并所有修复循环为一个巨型调度器；③ 不评估修复质量；④ 本文不含代码改动。

---

## 0. 结论摘要

1. **已经有“局部止损”，但没有“事务”**：主 per-file 修复有 `_no_new_diagnosis`（同一诊断重复即停，[_code_generation.py L3331](../researchclaw/pipeline/stage_impls/_code_generation.py#L3331)）与 `_repair_regressed`（错误数上升不接受，[L3409](../researchclaw/pipeline/stage_impls/_code_generation.py#L3409)）；CodeAgent 有 `_reject_streak` / `_repeated_rejection`（[code_agent.py L2384](../researchclaw/pipeline/code_agent.py#L2384)、[L2714](../researchclaw/pipeline/code_agent.py#L2714)）。这些止损只看**单文件 / 单诊断**。
2. **修复循环仍然分裂且预算各异**：主 per-file 5 次、deep repair 2 轮、probe 3 轮、入口 2 次 + 回灌、symbol/regeneration 各自预算（[B-38 主文档 §2.2](./arc-stage10-contract-preflight-20261208.md#L74)、[_code_generation.py L208](../researchclaw/pipeline/stage_impls/_code_generation.py#L208)、[L3670](../researchclaw/pipeline/stage_impls/_code_generation.py#L3670)）。
3. **合并是逐文件的，不是整轮的**：`_merge_repair_files` 只拒绝“新增 import/data-entry 问题”的单文件，其他文件照常合并（[L453](../researchclaw/pipeline/stage_impls/_code_generation.py#L453)）。没有“本轮全部通过才提交，否则回滚”的语义。
4. **M1 的全套预检只在修复轮结束后跑一次**：`validate_stage10_candidate` + `preflight.json` + `repair_trace(phase="preflight")`（[L4837](../researchclaw/pipeline/stage_impls/_code_generation.py#L4837)），不在每一轮修复后重跑。
5. **已有可复用的“证据账本”，但缺 issue-set digest**：`repair_trace` 记录 prompt/response 的 sha256（[repair_trace.py L48](../researchclaw/pipeline/repair_trace.py#L48)）；`attempt_ledger` 记录每轮 issue 文本（最多 12 条、240 字符，[attempt_ledger.py L35](../researchclaw/pipeline/attempt_ledger.py#L35)），但都没有“问题集合的稳定摘要”，无法机械判断“这轮有没有进展”。
6. **M3 的问题是事务语义与逃逸，不是再加一条检查**：A 只加无进展退出；B 事务化（快照 + 每轮全量 preflight + 整轮回滚 + issue digest + 无进展逃逸）；C 合并所有循环为一个调度器。**用户裁决（2026-12-08）：B + 整轮回滚 + probe 只记录 digest + digest 含 detail**；C 为非目标。

---

## 1. 事实链（本地 E1）

### 1.1 修复循环与预算

| 循环 | 代码锚点 | 预算 | 是否整轮事务 | 是否重跑全套 preflight |
|---|---|---|---|---|
| 主 per-file 静态修复 | [_code_generation.py L3321](../researchclaw/pipeline/stage_impls/_code_generation.py#L3321) | 5/file | 否（逐文件接受/回滚） | 否（仅 `validate_code`） |
| deep repair | [L3670](../researchclaw/pipeline/stage_impls/_code_generation.py#L3670) | 2 轮 | 否 | 部分（symbols/imports/data_entry） |
| 入口生成 | [L1075](../researchclaw/pipeline/stage_impls/_code_generation.py#L1075)、[L1105](../researchclaw/pipeline/stage_impls/_code_generation.py#L1105) | 2 次 + P-326 回灌 | 否 | 部分（entrypoint + `_new_contract_issues`） |
| 符号修复 | [L1860](../researchclaw/pipeline/stage_impls/_code_generation.py#L1860) | 定向/续写 | 否 | 否 |
| 重新生成 | [L4016](../researchclaw/pipeline/stage_impls/_code_generation.py#L4016) | `_max_regen` | 否 | 否 |
| probe 修复 | [L208](../researchclaw/pipeline/stage_impls/_code_generation.py#L208) | 3 轮 | 否 | 否（运行时） |
| 最终预检 | [L4837](../researchclaw/pipeline/stage_impls/_code_generation.py#L4837) | 1 次 | 不适用 | **是**（M1） |

### 1.2 已有止损（但粒度不足）

| 机制 | 粒度 | 判据 | 缺口 |
|---|---|---|---|
| `_no_new_diagnosis` | 单文件 | 本轮诊断字符串与上轮完全相同 | 看不到跨文件/跨契约回归 |
| `_repair_regressed` | 单文件 | `after_errors > before_errors` | 只数 `validate_code` 错误，不数 preflight 码 |
| `_reject_streak` / `_repeated_rejection` | 单文件 × 原因 | 配置化 rejection 次数 | 只覆盖 CodeAgent 的 target repair |
| deep repair `fixed == 0` | 整轮 | 本轮修复数为 0 且无 late issues | 不比较 issue 集合，不看完整 preflight |
| probe rounds | 整轮 | 固定 3 轮 | 无“问题集合未收敛”判断 |
| `_merge_repair_files` | 单文件 | 新增 import/data-entry | 无整轮快照/回滚，无全量契约 |

### 1.3 缺失的三件事

| ID | 缺失 | 直接后果 |
|---|---|---|
| G-1 | **轮级快照与回滚** | 一轮修复可能“修好 A、弄坏 B”，已接受的 B 文件不会撤回 |
| G-2 | **每轮全量 preflight** | M1 的 14 个稳定码只在最后一轮可见，修复器看不到本轮引入的新码 |
| G-3 | **issue-set digest 与无进展逃逸** | 无法机械判断“两轮问题集合相同”，只能靠固定预算耗尽 |

### 1.4 成本结构

- p323：26 attempts / 24 rounds；p327：单次反馈 3853 s。
- 修复轮次本身有 token/时间成本，但更贵的是**把未收敛的产物送到 probe/evidence**，再用小时级运行暴露。
- 静态 preflight 只做 AST/导入/签名/名称检查，单轮成本远低于 probe；**每轮重跑**在成本上可行。

---

## 2. 方案比较

| 维度 | A 仅无进展退出 | B 事务化修复（推荐） | C 统一修复调度器 |
|---|---|---|---|
| 快照/回滚 | 无 | 每轮 files + issue digest 快照，整轮接受或回滚 | 有 |
| 每轮 preflight | 可选 | **强制**（M1 全套） | 有 |
| 无进展逃逸 | 有（digest 相同即停） | 有（digest 相同 N 轮即停） | 有 |
| 预算 | 不变 | 覆盖静态修复循环，保留 probe 运行时预算 | 全部合并 |
| 改动面 | 小（1–2 处） | 中（修复循环 + trace + ledger） | 大（重构所有循环） |
| 风险 | 只减少空转，不防回归 | 回滚粒度与磁盘写入需设计 | 回归面最大，M3 不宜 |

**不采用 C**：B-38 非目标明确“不做单个巨型门禁/调度器”；C 会把 5 个循环的预算、错误语义、恢复路径一次性重写，超出 M3。

**用户裁决（2026-12-08）**：采用 **B**；回滚粒度 = **整轮**；probe = **只记录 digest**；issue digest **含 detail**。

### 2.1 推荐 B 的关键裁决点

1. **快照粒度**：以“一轮修复”为单位保存 `files` 的内存副本 + 本轮 `PreflightIssue` 集合；接受前不写盘，或写盘后失败可 restore。
2. **全量 preflight**：每轮调用 `validate_stage10_candidate(files, blueprint, metric, exp_dir)`；用 `introduced_preflight_issues` 判断“本轮是否引入回归”，用完整集合计算 digest。
3. **接受/回滚**：整轮 preflight 无新增回归 → 接受；否则回滚到快照，并记录被拒文件与新增码。保留现有逐文件拒绝作为隔离层。
4. **issue digest**：`sha256` over 排序后的 `(code, file, detail)`；与 `repair_trace`/`attempt_ledger` 的 prompt/response digest 并列，不替代它们。
5. **无进展逃逸**：连续 2 轮 digest 相同（或 issue 集合是上一轮的超集且新增无变化）→ 停止该循环，记录 `repair_stalled:no_progress`，交给下一层或终态。
6. **probe 边界**：probe 有运行时副作用，M3 只记录轮次与 digest，不做磁盘回滚；运行时修复仍按 3 轮预算。

---

## 3. 社区对标

| 本方案要素 | 社区对应实践 | 支撑强度 | 差异与注意 |
|---|---|---|---|
| 整轮全有或全无 | 数据库事务（atomic / rollback） | 强 | 文件系统无内置事务；需快照 + 显式 restore |
| 内容寻址快照/digest | Git objects（相同内容相同哈希） | 强 | 只提供快照与比较，不提供自动回滚 |
| 循环上限 | LangGraph recursion limit、OpenAI Agents `max_turns` | 强 | 只限轮数，不判断“是否有进展” |
| 外部反馈驱动修复 | CRITIC、Self-Debugging | 强 | 有工具/执行反馈时修复更有效；支持“每轮重跑检查” |
| 无外部反馈的自纠不可靠 | Huang et al. | 强 | 支持“不要只让模型自省，必须跑机械检查” |
| 迭代收敛与提前停止 | Self-Refine | 中强 | 论文按固定迭代或“模型认为无需再改”停止；工程上需可机械判据 |
| 每轮重跑测试 | CI / SWE-agent 类执行反馈 | 中强 | 与 Stage 10 静态 preflight 同构，但无公开同构系统 |

**支撑结论**：事务语义、内容寻址的 issue digest、循环上限与外部反馈均有强支撑；“两轮 issue 集合相同即逃逸”是工程化判据，社区没有同构实现，需在 M3 自行定义并离线验证。

---

## 4. M3 验收

| ID | 判据 | 可离线验证 |
|---|---|---|
| A-1 | 每轮修复前保存 files 快照与 issue-set digest | 是（单测） |
| A-2 | 每轮合并后运行 `validate_stage10_candidate`，记录新增码与完整集合 | 是（单测） |
| A-3 | 整轮无新增回归才接受；否则回滚并记录被拒文件/新增码 | 是（单测） |
| A-4 | issue digest 对 `(code,file,detail)` 排序后稳定；顺序/空白不影响 | 是（单测） |
| A-5 | 连续 2 轮 digest 相同 → 提前停止，`repair_trace`/`attempt_ledger` 记 `no_progress` | 是（单测/桩） |
| A-6 | 覆盖主 per-file、deep、入口/符号静态修复；probe 只记录不磁盘回滚 | 是（路径断言） |
| A-7 | evidence 失败语义、数值契约、M1/M2 行为不变 | 是（回归） |
| A-8 | 回滚后产物与快照逐字节一致（或 digest 一致） | 是（单测） |

**非目标**：不做统一调度器；不改 probe 运行时预算；不承诺提升修复质量；不改变“evidence 是最终裁决”。

---

## 5. 风险与开放问题

| ID | 风险 / 问题 | 处置 |
|---|---|---|
| R-1 | 磁盘已写文件无法整轮回滚 | DESIGN 需明确“先内存后写盘”或快照 restore；probe 不回滚 |
| R-2 | 全量 preflight 有继承问题（P-234），整轮接受可能被历史问题阻塞 | 用“新增回归”判接受，用完整集合算 digest |
| R-3 | digest 对措辞敏感（detail 变了但根因相同） | **已裁决含 detail**；若实测误判，实施期再加归一化，不回退粒度 |
| R-4 | 无进展阈值 2 轮可能过早停止 | 阈值可配置；先离线校准，默认 2 |
| Q-1 | 回滚粒度：整轮 / 按文件组 / 按文件 | **已裁决（2026-12-08）：整轮回滚**；逐文件拒绝保留为隔离层 |
| Q-2 | 是否把 probe 修复纳入同一 issue digest | **已裁决：probe 只记录 digest**，不纳入事务回滚 |
| Q-3 | issue digest 是否纳入 `detail` | **已裁决：纳入**，即 `sha256(sorted(code,file,detail))` |

---

## 6. 来源

| # | 来源 | 层 | 版本 / 日期 | 链接 |
|---|---|---|---|---|
| S-1 | Madaan et al., *Self-Refine: Iterative Refinement with Self-Feedback* | T1 | arXiv 2303.17651 / NeurIPS 2023 | https://arxiv.org/pdf/2303.17651.pdf |
| S-2 | Huang et al., *Large Language Models Cannot Self-Correct Reasoning Yet* | T1 | arXiv 2310.01798 / ICLR 2024 | https://arxiv.org/pdf/2310.01798v2.pdf |
| S-3 | Gou et al., *CRITIC: LLMs Can Self-Correct with Tool-Interactive Critiquing* | T1 | arXiv 2305.11738 / ICLR 2024 | https://arxiv.org/abs/2305.11738 |
| S-4 | Chen et al., *Teaching Large Language Models to Self-Debug* | T1 | arXiv 2304.05128 / ICLR 2024 | https://arxiv.org/abs/2304.05128 |
| S-5 | LangChain, *LangGraph Graph API — Recursion limit* | T1 | 官方文档（访问 2026-12-08） | https://docs.langchain.com/oss/python/langgraph/graph-api |
| S-6 | OpenAI, *Agents SDK — Runner / max_turns* | T1 | 官方文档（访问 2026-12-08） | https://openai.github.io/openai-agents-python/ref/run/ |
| S-7 | PostgreSQL, *Transactions* | T1 | 官方文档 19（访问 2026-12-08） | https://www.postgresql.org/docs/current/tutorial-transactions.html |
| S-8 | Git, *Git Internals — Git Objects* | T1 | 官方文档（访问 2026-12-08） | https://git-scm.com/book/en/v2/Git-Internals-Git-Objects |

补充：B-38 总体取证见 [Stage 10 契约预检调研](./arc-stage10-contract-preflight-20261208.md)；M1/M2 实施见 [P-330](../spec/arc-stage10-contract-preflight/) 与 [P-332](../spec/arc-stage10-metric-contract-upstream/)。

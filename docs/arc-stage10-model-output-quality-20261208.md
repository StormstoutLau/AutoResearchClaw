# Stage 10 模型输出质量阻塞调研（B-39 立项，2026-12-08）

> **性质**：Layer-0 调研（**B-39 立项依据**），零代码 / 零门禁变更。只做现场取证、方案比较与社区对标。
> **触发**：B 站 `g7-baseline-p338` 在 P-338 修复 per-file 事务后仍无法完成 Stage 10；阻塞点从「门禁漏检/事务 bug」转为「模型输出本身不可用」。
> **取证环境**：B 站 `scott-lau-GTR-Pro.local`，run `~/arc-runs/g7-baseline-p338`；本地仓 `main@3257460`。
> **边界**：不评估模型能力上限、不改 B 站端点、不引入新模型。

---

## 0. 结论摘要

1. **阻塞已换层**：P-338 修复了 `exp_dir` 崩溃，per-file 事务已正常执行（`repair_accepted` + `issue_digest`）；但 Stage 10 仍在 CodeAgent 生成/修复层反复失败。
2. **现场量化**（`p338-stage10.log` 累计，attempt 1+2）：`truncated` 18 次、`Syntax error` 4 次、`Hard validation found` 10 次、`Repair rejected` 7 次、`Repair produced no usable` 2 次；attempt 2 的 CodeAgent 单独耗时 **4394.7 s / 30 次 LLM 调用**，仍以 entrypoint 契约不满足收尾。
3. **失败分类**：F-1 截断（18）；F-2 语法/结构错误（4）；F-3 跨模块契约漂移（`get_dataset` 未定义、`Config` 空子类）；F-4 入口契约反复失败（缺 `__main__` guard / `METRIC_DEF`）。
4. **现有机制只做「发现与止损」，不改善「生成」**：M1 预检、M3 事务、静态门、拒绝原因回传都只能更快失败；没有契约化提示、候选采样或语法约束。
5. **建议 B**：**契约优先生成（A） + 失败时 best-of-N 机械筛选（B）**；语法约束解码（C）作为端点支持后的后续项；换模型（D）非本批目标。

---

## 1. 现场证据（E1）

### 1.1 B 站 p338 运行

| 指标 | 读数 |
|---|---|
| 运行目录 | `~/arc-runs/g7-baseline-p338` |
| 启动 / 当前 | 2026-12-08 17:29:52 CST；已运行 >2h49m |
| Stage 10 executor | attempt 1 失败 → attempt 2/3 |
| CodeAgent attempt 1 | 3990.9 s / 25 LLM calls；entrypoint 两次拒绝后失败 |
| CodeAgent attempt 2 | 4394.7 s / 30 LLM calls；仍 entrypoint 契约不满足 |
| 日志计数 | `truncated` 18、`Syntax error` 4、`Hard validation found` 10、`Repair rejected` 7、`Repair produced no usable` 2 |
| 事务 trace | 23 行；`repair_accepted` 2 次（models.py / methods.py），`repair_stalled` 1 次 |
| 产物 | 有 `repair_trace.jsonl` / `attempt_summary.json` / `steps.jsonl`；无 `preflight.json` / `experiment/` |

### 1.2 失败分类

| ID | 形态 | 现场例证 | 现有机制 |
|---|---|---|---|
| F-1 | 截断 | `data.py`、`models.py`、`methods.py` 多次 `finish_reason=length`；续写 18 次 | P-325 续写、P-192 预算升级；仍反复发生 |
| F-2 | 语法/结构错误 | `data.py` L131 `'(' was never closed`；`main.py` 首行 `:main.py` | `validate_code` / static gate / 事务拒绝 |
| F-3 | 跨模块契约漂移 | `models.py` import `get_dataset`，`data.py` 未定义；`Config` 空子类 | M1 符号契约、declared symbols、import check |
| F-4 | 入口契约反复失败 | `main.py` 缺 `if __name__ == "__main__"` / 不打印 `METRIC_DEF`；两次专用生成被拒 | `entrypoint_contract` + 2 次重试 + `synthesize_entrypoint` |

**关键判断**：F-1/F-2 是「生成形态」问题，F-3/F-4 是「上下文契约」问题；四类都不是再加一道后验门禁能解决的。

---

## 2. 现有机制覆盖与缺口

| 机制 | 已覆盖 | 不覆盖 |
|---|---|---|
| M1 preflight（P-330） | 14 码、写盘前拦截、修复后复检 | 不生成、不改进提示 |
| M3 事务（P-334/P-338） | 整轮接受/回滚、issue digest、无进展逃逸 | 不降低候选错误率 |
| CodeAgent hard validation / review | 硬校验、评审、定向修复 | 评审轮仍可能产出不可用候选 |
| 静态门 / 符号契约 | 发现语法/导入/符号缺失 | 只能拒绝，不能引导生成 |
| P-325 截断续写 | 截断后继续 | 预算/上下文仍可能不足 |

---

## 3. 方案比较

| 维度 | A 契约优先生成 | B 失败时 best-of-N 筛选 | C 语法约束解码 | D 换更强模型 |
|---|---|---|---|---|
| 做法 | 每文件提示注入蓝图符号表/签名/导入/入口模板；纯文本双文件块格式 | 失败文件生成 2–3 候选，用现有 `validate_code` + M1 preflight 选第一个通过者 | 端点支持 GBNF/JSON schema/语法掩码 | 核心文件路由到更强模型 |
| 外部支撑 | Agentless 定位后修复；RepairAgent 工具化修复 | CodeT 生成测试+双执行一致；AlphaCode 大量采样+过滤；EvalPlus 测试增强 | SynCode 语法约束，语法错误降 96.07% | 多模型路由（B-37） |
| 成本 | 低（提示/上下文） | 中（失败文件 ×2–3 调用） | 高（依赖端点改造） | 高（费用/部署） |
| 本批可行性 | **高** | **中高**（预算可控） | 低（B 站端点不支持） | 低（非本批） |

**不采用 C**：B 站 halogen 端点当前不暴露 grammar/structured-output 参数；引入代理层超出 Stage 10 范围。
**不采用 D**：B-37 已登记多模型路由，且换模型不解决契约上下文缺失。

---

## 4. 推荐 B-39 范围

**推荐 A+B 组合**，分两级：

- **M1 契约优先生成**：每文件 prompt 注入「本文件必须定义的符号/签名 + 允许导入的模块/符号 + 入口模板」；失败时把跨模块缺失符号作为一等上下文；禁止隐式新增跨模块依赖。
- **M2 失败时 best-of-N**：仅对 hard validation / M1 preflight 失败的文件，生成 2–3 个候选；用现有机械判据（`validate_code` + `validate_stage10_candidate`）选第一个通过者；预算按文件/阶段封顶，默认 N=2。
- **M3 入口模板兜底**：入口生成失败时优先合成模板（已有 `synthesize_entrypoint`），而不是继续要求模型重写。

### 验收（A-1..A-8）

| ID | 判据 |
|---|---|
| A-1 | 契约注入清单可机械生成（符号/签名/导入/入口） |
| A-2 | 每文件提示包含本文件契约与禁止跨模块新依赖 |
| A-3 | 失败时 best-of-N 仅对失败文件生效，N 与预算可配置 |
| A-4 | 候选选择只用机械判据，不引入 LLM-as-judge |
| A-5 | 入口失败走合成模板兜底，仍不可用才失败 |
| A-6 | 不改变 evidence 最终裁决与 M1/M3 语义 |
| A-7 | 离线 corpus 可测：契约缺失/截断/语法错误 case |
| A-8 | 成本读数：每阶段额外 LLM 调用数、wall-clock、通过率 |

**非目标**：不改 B 站端点、不引入语法约束解码（后续项）、不换模型、不承诺提升研究质量。

---

## 5. 风险与开放问题

| ID | 风险 / 问题 | 处置 |
|---|---|---|
| R-1 | 契约注入使 prompt 更长，可能加剧截断 | 契约只注入符号/签名/导入白名单，不注入全文 |
| R-2 | best-of-N 成本上升 | 仅失败文件、默认 N=2、按阶段预算封顶 |
| R-3 | 机械判据通过但语义错误 | 不承诺语义；evidence 仍是最终裁决 |
| R-4 | 入口模板与蓝图 metric 不一致 | 模板使用蓝图 metric，复用现有 `entrypoint_metric_name` |
| Q-1 | N 取 2 还是 3 | 先离线 corpus 校准，默认 2 |
| Q-2 | 契约注入粒度（文件级/符号级） | 文件级 + 符号清单，P-340 实施时定 |
| Q-3 | 是否接入语法约束解码 | 端点支持后再立项，本批非目标 |

---

## 6. 社区对标

| 本方案要素 | 社区对应 | 支撑强度 | 差异 |
|---|---|---|---|
| 定位后修复 | Agentless | 强 | 我们已有 M1/M3，只缺生成侧契约 |
| 工具化修复 | RepairAgent | 强 | 我们用静态/预检工具，不引入自主工具循环 |
| 生成测试+筛选 | CodeT | 强 | 我们用现有静态判据，不生成测试 |
| 大量采样+过滤 | AlphaCode | 强 | 我们只在失败文件上小 N 采样 |
| 测试增强发现错误 | EvalPlus | 强 | 我们已有 probe/evidence，不新增测试生成 |
| 语法约束解码 | SynCode | 强 | 端点不支持，列为后续 |

**支撑结论**：契约化上下文与「采样+机械筛选」均有强外部支撑；语法约束解码是方向正确但当前端点不可行。

### 6.1 开源社区方案补充分析（2026-12-08）

> 判定口径：**采用** = 直接接入；**借用** = 只借模式/接口，不引入依赖；**推迟** = 需端点 probe 或离线评估；**拒绝** = 与现有架构/端点不兼容。

| 候选 | 形态 | 与 B 站 / Stage 10 的接入面 | 判定 | 理由 |
|---|---|---|---|---|
| Outlines | Python 结构化生成库 | 需要客户端 logits 或受支持后端；B 站是 OpenAI 兼容端点 | **拒绝（客户端）** | 无 logits 访问，无法在客户端强制 grammar；仅可借鉴 schema 提示 |
| Guidance | 约束生成 + 控制流 | 约束能力依赖后端；OpenAI 兼容端点不保证 | **拒绝（客户端）** | 同上；可借鉴模板化 prompt |
| XGrammar | 推理引擎内约束解码（C++/Python） | 需 vLLM/SGLang 等服务端集成 | **推迟（M0 probe）** | B 站 halogen 是否暴露 grammar/structured output 未取证 |
| llama.cpp GBNF | 服务端 grammar 参数 | 需 `/v1/completions` 等接口暴露 `grammar` | **推迟（M0 probe）** | 若 B 站底层为 llama.cpp，可能可用；需实测 |
| Aider repo map | tree-sitter 仓库符号图 | 可借用为契约注入的符号/签名清单 | **借用（M1）** | 不引入 tree-sitter；用现有蓝图/AST 生成 |
| OpenHands / SWE-agent / RepairAgent | 全自主 repair agent | 替换现有 CodeAgent 循环 | **拒绝** | 依赖/运行时重，超出 Stage 10 范围 |
| CodeT / EvalPlus | 生成测试 + 执行筛选 | 增加 LLM 与执行成本；已有 probe/evidence | **推迟** | 高风险文件再评估，不作为 M2 默认 |
| Ruff / Pyright | 快速 lint / 类型检查 | 可作为额外静态反馈 | **可选** | 现有 pylint 已覆盖；新增依赖需离线评估 |
| Instructor / Pydantic-AI | 客户端 JSON schema/function calling | 需端点支持 schema/function calling | **拒绝（客户端）** | B 站端点能力未验证，且不解决语法/跨模块契约 |

**补充结论**：
1. **可直接借用的只有 Aider repo map 的“符号/签名上下文”模式**，与 B-39 M1 契约注入同向，且不需要新依赖。
2. **语法约束解码（C）整体推迟**：Outlines/Guidance/Instructor 在客户端不可行；XGrammar/llama.cpp GBNF 需要服务端能力探测（M0）。
3. **CodeT/EvalPlus 的测试生成不进入默认路径**：Stage 10 已有 probe/evidence，额外测试生成成本高，留作高风险文件的可选策略。
4. **全自主 repair agent 拒绝**：当前 CodeAgent + M1/M3 的事务边界更可控，替换核心循环风险大于收益。

### 6.2 强化工具调用能否弥补输出质量（2026-12-08）

**结论：工具调用能补“信息与验证”，不能补“单次生成形态”。** 它可以降低定位错误、补上下文、发现语法/运行错误并触发修复，但不能消除截断、单次响应语法错误或跨模块设计错误；工具循环只能提高“发现并重试”的概率，且成本/延迟/死循环风险上升。

| 工具类别 | 能补什么 | 不能补什么 | 本地现状 | 判定 |
|---|---|---|---|---|
| 代码检索 / repo map | 定位相关文件、符号、签名，补跨模块上下文 | 截断、单次语法错误、设计错误 | GitHub code search 无 token（B 站 0 repos/401）；Aider repo map 模式未接 | **借用 repo map（M1）**；code search 待 token（B-35 P0） |
| 静态分析（pylint/ruff/pyright/jedi） | 语法、类型、符号、调用点错误 | 不生成代码；不保证语义 | pylint 已接；ruff/pyright 未接 | **现有 pylint 复用**；ruff/pyright 可选 |
| 沙箱执行 / probe | 运行时错误、导入/调用/形状错误 | 静态语法、截断、跨模块设计 | CodeAgent sandbox + probe 已接 | **复用**（M1/M3 反馈源） |
| 测试生成 / 执行（CodeT/EvalPlus） | 功能错误、边界行为 | 成本高；不保证覆盖语义 | 未接；probe/evidence 已有 | **推迟**（高风险文件可选） |
| 文档 / 知识检索 | 领域知识、API 用法 | 代码契约、语法、截断 | GitHub 检索降级；无 MCP 检索 | **推迟**（B-35 P2） |
| 有界 tool-calling loop（ReAct/CodeAct/MCP） | 多步定位、修复、验证 | 不能替代生成质量；成本/延迟/循环风险 | `mcp/` server 有、client 未接；`LLMClient.chat` 无 `tools=` | **推迟到 B-35 P3**；B-39 只做有界、可停的工具增强 |

**对 B-39 的影响**：
1. **不把工具调用作为 B-39 的主方案**；主方案仍是契约注入（M1）+ 失败文件 best-of-2（M2）。
2. **新增 M4“有界工具增强补偿”**：仅在端点支持 tool/function calling 时启用；最大轮数封顶；以 M1 preflight / M3 no-progress 为停止条件；必须记录额外调用与 wall-clock。
3. **前置依赖 B-35**：GitHub token（P0）、skills 接入 CodeAgent（P1）、MCP client（P3）未完成前，工具增强只能停留在“静态工具 + 沙箱”层。
4. **禁止**用工具循环替代 M1/M2，禁止 LLM-as-judge 作为选择器。

**外部支撑**：ReAct 用行动获取外部信息降低幻觉；Toolformer 证明 API 调用可提升零样本；CodeAct 用可执行动作提升 agent 成功率（最高 +20%）；SWE-agent 的 ACI 与 RepairAgent 的工具化修复均依赖“可验证动作”；MCP 提供标准化工具接入。反例：Huang et al. 表明无外部反馈的自纠不可靠——工具必须提供**机械可验证**的反馈，而不是再让模型自评。

---

## 7. 来源

| # | 来源 | 层 | 版本 / 日期 | 链接 |
|---|---|---|---|---|
| S-1 | Xia et al., *Agentless* | T1 | arXiv 2407.01489v2 / 2024-10-29 | https://arxiv.org/abs/2407.01489 |
| S-2 | Chen et al., *CodeT: Code Generation with Generated Tests* | T1 | arXiv 2207.10397 | https://arxiv.org/abs/2207.10397 |
| S-3 | Li et al., *AlphaCode* | T1 | Science 378, 1092 (2022) / DOI 10.1126/science.abq1158 | https://www.science.org/doi/10.1126/science.abq1158 |
| S-4 | Liu et al., *EvalPlus* | T1 | arXiv 2305.01210 / NeurIPS 2023 | https://arxiv.org/abs/2305.01210 |
| S-5 | SynCode, *LLM Generation with Grammar Augmentation* | T1 | arXiv 2403.01632 | https://arxiv.org/abs/2403.01632 |
| S-6 | RepairAgent, *An Autonomous, LLM-Based Agent for Program Repair* | T1 | arXiv 2403.17134 | https://arxiv.org/abs/2403.17134 |
| S-7 | Chen et al., *Teaching LLMs to Self-Debug* | T1 | arXiv 2304.05128 / ICLR 2024 | https://arxiv.org/abs/2304.05128 |
| S-8 | Madaan et al., *Self-Refine* | T1 | arXiv 2303.17651 / NeurIPS 2023 | https://arxiv.org/abs/2303.17651 |
| S-9 | dottxt-ai, *Outlines* | T1 | 官方仓库，访问 2026-12-08 | https://github.com/dottxt-ai/outlines |
| S-10 | Guidance AI, *Guidance* | T1 | 官方仓库，访问 2026-12-08 | https://github.com/guidance-ai/guidance |
| S-11 | MLC AI, *XGrammar* | T1 | 官方仓库，访问 2026-12-08 | https://github.com/mlc-ai/xgrammar |
| S-12 | ggml-org, *llama.cpp grammars* | T1 | 官方仓库，访问 2026-12-08 | https://github.com/ggml-org/llama.cpp/blob/master/grammars/README.md |
| S-13 | Aider, *Repository map* | T1 | 官方文档，访问 2026-12-08 | https://aider.chat/docs/repomap.html |
| S-14 | All-Hands-AI, *OpenHands* | T1 | 官方仓库，访问 2026-12-08 | https://github.com/All-Hands-AI/OpenHands |
| S-15 | SWE-agent, *SWE-agent* | T1 | 官方仓库，访问 2026-12-08 | https://github.com/SWE-agent/SWE-agent |
| S-16 | evalplus, *EvalPlus* | T1 | 官方仓库，访问 2026-12-08 | https://github.com/evalplus/evalplus |
| S-17 | Astral, *Ruff* | T1 | 官方文档，访问 2026-12-08 | https://docs.astral.sh/ruff/ |
| S-18 | Microsoft, *Pyright* | T1 | 官方文档，访问 2026-12-08 | https://microsoft.github.io/pyright/ |
| S-19 | Yao et al., *ReAct: Synergizing Reasoning and Acting in Language Models* | T1 | arXiv 2210.03629 | https://arxiv.org/abs/2210.03629 |
| S-20 | Schick et al., *Toolformer: Language Models Can Teach Themselves to Use Tools* | T1 | arXiv 2302.04761 | https://arxiv.org/abs/2302.04761 |
| S-21 | Wang et al., *Executable Code Actions Elicit Better LLM Agents (CodeAct)* | T1 | arXiv 2402.01030 | https://arxiv.org/abs/2402.01030 |
| S-22 | Model Context Protocol, *Specification* | T1 | 官方规范，访问 2026-12-08 | https://modelcontextprotocol.io/specification/latest |
| S-23 | Yang et al., *SWE-agent: Agent-Computer Interfaces Enable Automated Software Engineering* | T1 | arXiv 2405.15793 | https://arxiv.org/abs/2405.15793 |

补充：B-38 M1/M3/M4 取证见 [契约预检](./arc-stage10-contract-preflight-20261208.md)、[修复事务化](./arc-stage10-repair-transaction-20261208.md)、[修复回放](./arc-stage10-repair-replay-20261208.md)。

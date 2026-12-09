---
id: arc-stage10-model-output-quality-RESEARCH
type: design
version: 1.0
status: verified
date: 2026-12-09
depends: [arc-stage10-contract-preflight, arc-stage10-repair-transaction]
upstream: arc-master-roadmap
---

# 调研：Stage 10 模型输出质量阻塞（B-39）

> **状态**：立项登记；DESIGN / IMPLEMENTATION / CHECKLIST 待实施时补齐。
> **主文档**：[Stage 10 模型输出质量阻塞调研](../../docs/arc-stage10-model-output-quality-20261208.md)。
> **批次**：P-339（T3，Layer-0，零代码 / 零门禁）。

## 1. 触发与问题

B 站 `g7-baseline-p338` 在 P-338 修复 per-file 事务后仍无法完成 Stage 10。阻塞从「门禁漏检/事务 bug」转为「模型输出不可用」：

> **当 M1/M3 已能快速发现与止损时，如何降低 Stage 10 候选本身的截断、语法与跨模块契约错误率？**

## 2. 已核事实（本地 + 现场）

| # | 事实 | 锚点 |
|---|---|---|
| L-1 | p338 累计 `truncated` 18 次 | B 站 `p338-stage10.log` |
| L-2 | `Syntax error` 4 次，`Hard validation found` 10 次 | 同上 |
| L-3 | `Repair rejected` 7 次，`Repair produced no usable` 2 次 | 同上 |
| L-4 | attempt 2 CodeAgent 4394.7 s / 30 LLM calls，仍以 entrypoint 契约不满足收尾 | 同上 |
| L-5 | 跨模块漂移：`models.py` import `get_dataset`，`data.py` 未定义 | B 站 trace |
| L-6 | 入口反复失败：缺 `__main__` guard / `METRIC_DEF` | `entrypoint_contract.py` L112 |
| L-7 | 现有 M1 只做发现与拦截 | [stage10_preflight.py L182](../../researchclaw/pipeline/stage10_preflight.py#L182) |
| L-8 | 现有 M3 只做接受/回滚/逃逸 | [stage10_repair_transaction.py L36](../../researchclaw/pipeline/stage10_repair_transaction.py#L36) |
| L-9 | 已有序贯生成与分段蓝图，但无候选采样/契约注入 | [code_agent.py L849](../../researchclaw/pipeline/code_agent.py#L849) |

### 2.3 调研档位

**S2 探索型**（新失败模式 + 方法学选择）：外部来源 23 条（论文 12 + 开源方案 10 + MCP 规范 1）、均 T1。

### 2.4 方案

| 级别 | 内容 |
|---|---|
| A（最小） | 契约优先生成：每文件注入符号/签名/导入白名单/入口模板 |
| B（推荐） | A + 失败文件 best-of-N 机械筛选（N=2，预算封顶） |
| C（后续） | 语法约束解码（需端点支持） |
| D（非目标） | 换更强模型 / 多模型路由 |

### 2.5 标准工具复用检查（Step 0）

| 候选工具 | 接入成本 | 许可 / 离线约束 | 判定 |
|---|---|---|---|
| 现有 `validate_code` + `validate_stage10_candidate` | 低：已有 | 无 | **复用**（候选筛选判据） |
| 现有 `synthesize_entrypoint` | 低：已有 | 无 | **复用**（入口兜底） |
| CodeT / 生成测试 | 高：需新增测试生成与执行 | 可离线 | 排除（本批不生成测试） |
| SynCode / grammar mask | 高：需端点支持 | B 站端点不支持 | 排除（后续项） |
| AlphaCode 大规模采样 | 高：成本不可控 | 可离线但昂贵 | 排除（只做失败文件小 N） |
| Outlines / Guidance / Instructor | 中：客户端结构化库 | 需 logits 或端点 schema/function calling | 排除（B 站 OpenAI 兼容端点不暴露） |
| XGrammar / llama.cpp GBNF | 高：需服务端集成 | 可离线，取决于端点 | 推迟（M0 端点 probe） |
| Aider repo map | 低：只借符号图模式 | 无 | **借用**（M1 契约注入，不引入 tree-sitter） |
| OpenHands / SWE-agent / RepairAgent | 高：替换 CodeAgent 循环 | 可离线但运行时重 | 排除（范围/风险） |
| CodeT / EvalPlus | 高：测试生成+执行 | 可离线但成本高 | 推迟（高风险文件可选） |
| Ruff / Pyright | 低：额外静态反馈 | 可离线 | 可选（先离线评估，pylint 已有） |
| GitHub code search | 低：已有客户端 | 需 token；B 站当前无 | 推迟（B-35 P0） |
| MCP client / tool-calling loop | 高：需端点 tool calling + 循环治理 | 需网络/端点，可离线工具服务 | 推迟（B-35 P1/P3；B-39 M4 有界） |

## 3. 已核事实（外部）

- **定位后修复**：Agentless 用 localization + repair + patch validation 取得 32.00% / $0.70（v2），强调简化管线与成本。
- **生成测试+筛选**：CodeT 用生成测试与双执行一致选择候选，显著提升 pass@1。
- **大量采样+过滤**：AlphaCode 生成百万级程序后过滤/聚类到 10 个提交，进入前 54.3%。
- **测试增强**：EvalPlus 用自动生成测试发现未被原测试捕获的错误，pass@k 下降 13.6–28.9%。
- **语法约束解码**：SynCode 用 CFG/DFA 掩码过滤非法 token，语法错误降低 96.07%。
- **工具化修复**：RepairAgent 让 LLM 自主调用工具收集信息、修复与验证。
- **外部反馈**：Self-Debugging / Self-Refine 表明机械反馈能改善修复，但不能替代生成侧质量。
- **开源结构化生成**：Outlines / Guidance / Instructor 在客户端工作，依赖 logits 或端点 schema/function calling；B 站是 OpenAI 兼容端点，当前不暴露这些能力。
- **开源约束解码**：XGrammar / llama.cpp GBNF 在服务端强制语法/JSON，需要端点集成；是否可用需 M0 probe。
- **开源上下文**：Aider repo map 用 tree-sitter 生成符号/签名图；可借用模式，不引入依赖。
- **开源修复/测试**：OpenHands / SWE-agent / RepairAgent 是全自主循环；CodeT / EvalPlus 需要测试生成与执行，成本高于现有 probe/evidence。
- **开源静态检查**：Ruff / Pyright 可作为额外静态反馈，但现有 pylint 已覆盖，新增依赖需离线评估。
- **工具调用**：ReAct 用行动获取外部信息降低幻觉；Toolformer 证明 API 调用可提升零样本；CodeAct 用可执行动作提升 agent 成功率（最高 +20%）；SWE-agent ACI / RepairAgent 依赖可验证动作；MCP 提供标准化工具接入。
- **工具边界**：工具能补信息与验证，不能补截断/单次语法/跨模块设计；无外部反馈的自纠不可靠（Huang et al.），工具必须提供机械可验证反馈。

完整来源 23 条、均 T1，见主文档 §7（S-1..S-23）。

## 4. B-39 范围与推荐

**推荐 B**：M0 端点能力 probe（grammar/structured output 是否暴露）+ M1 契约优先生成（符号/签名/导入白名单/入口模板，借用 Aider repo map 模式）+ M2 失败文件 best-of-N（N=2，机械判据选第一个通过者）+ M3 入口模板兜底 + M4 有界工具增强补偿（依赖 B-35，端点支持 tool calling 时启用）。

| ID | 验收 |
|---|---|
| A-1 | 契约清单可机械生成（符号/签名/导入/入口） |
| A-2 | 每文件提示含本文件契约与禁止跨模块新依赖 |
| A-3 | best-of-N 仅失败文件生效，N 与预算可配置 |
| A-4 | 候选选择只用机械判据，不引入 LLM-as-judge |
| A-5 | 入口失败走合成模板兜底 |
| A-6 | evidence/M1/M3 语义不变 |
| A-7 | 离线 corpus 覆盖契约缺失/截断/语法错误 |
| A-8 | 成本读数：额外调用、wall-clock、通过率 |
| A-9 | 开源方案判定表（采用/借用/推迟/拒绝）有接入面与许可证据；端点 probe 未完成前不引入语法约束解码 |
| A-10 | 工具增强补偿有界：最大轮数、机械停止条件（M1/M3）、额外调用与 wall-clock 可计量；不以工具循环替代 M1/M2 |

**非目标**：不改端点、不引入语法约束解码、不换模型、不承诺研究质量。

## 5. 边界与开放问题

- 本批零代码、零门禁；不部署 B 站。
- Q-1：N=2 还是 3（先离线校准，默认 2）。
- Q-2：契约注入粒度（文件级 + 符号清单）。
- Q-3：语法约束解码是否另立项（端点支持后）。
- Q-4：工具增强的最大轮数与端点 tool calling 支持（M0 probe 一并确认）。

## 6. 立项验收

| ID | 判据 |
|---|---|
| R-1 | 现场读数与失败分类有日志锚点 |
| R-2 | A/B/C/D 在成本、可行性、外部支撑上可比较 |
| R-3 | 社区来源可回源且标 Layer/日期/版本 |
| R-4 | A-1..A-8 可离线测量 |
| R-5 | 非目标与 Q-1..Q-3 明确 |
| R-6 | 开源方案有官方入口、接入面与许可/依赖判定（A-9） |
| R-7 | 工具循环导致成本/延迟/死循环 | 有界轮数 + M1/M3 停止条件 + 成本读数（A-10） |
| R-8 | B-35 工具链未就绪（GitHub token/skills/MCP client） | B-39 M4 依赖 B-35，未就绪时只做静态工具与沙箱 |

## 7. Review（调研，独立 pass）

> `[自查·单视角]`（RULE-4）：本文件完稿后独立复核。

- [x] 8 条外部来源均 T1，URL 已解析（2026-12-08）
- [x] 现场读数来自 B 站 p338 日志与 trace
- [x] A/B/C/D 可比较；C/D 明确为非目标/后续
- [x] 未把「模型更强」写成结论，未承诺语义正确
- [x] Q-1..Q-3 显式待定
- [x] 开源方案 10 条均标官方入口/访问日期；采用/借用/推迟/拒绝均有接入面理由
- [x] 未把客户端结构化库误判为可在 B 站直接使用；语法约束解码明确推迟到 M0 probe
- [x] 工具调用结论区分“信息/验证补偿”与“生成形态”；有界循环、依赖 B-35、不得替代 M1/M2

## 8. 实施裁决（P-340，2026-12-09）

| ID | 裁决 | 落地 |
|---|---|---|
| Q-1 | N 默认 **2**，上限 3，可配 `experiment.stage10_repair_best_of` | M2 同轮再采样 |
| Q-2 | 契约注入粒度为**文件级 + 符号/签名清单 + 导入白名单 + 入口要求**，不注入蓝图全文 | M1 `file_generation_contract_block` |
| Q-3 | 语法约束解码**本批不实施**；端点 probe 后另立项 | 非目标 |
| Q-4 | M4 工具增强**本批不实施**；依赖 B-35（GitHub token / skills / MCP client）与端点 tool calling | 边界登记 |

**M1/M2/M3 落地顺序**：先契约注入（生成时），再失败文件 best-of-2（修复时），入口
模板兜底只在首次 LLM 重写失败后启用。evidence 最终裁决、数值契约、M1/M3 事务语义
均不变。


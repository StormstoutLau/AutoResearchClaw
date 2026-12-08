# Stage 10 契约预检与修复事务化调研（2026-12-08）

> **性质**：Layer-0 调研（**B-38 立项依据**；已登记总纲 §3.2 与 §3.3 W0），零代码 / 零门禁变更。只做取证、社区对标与方案分级，不构成实施承诺。
> **触发**：p323 → p327 两次 B 站 Stage 10 运行连续失败，且每次修复后失败点向下游门禁迁移；用户要求分析「为什么修复似乎无法结束」，并评估方案是否有社区案例支撑。
> **取证环境**：B 站 `scott-lau-GTR-Pro.local`，run 目录 `~/arc-runs/g7-baseline-p323`、`~/arc-runs/g7-baseline-p327`；本地仓 `main@0b9d3c3`（P-327/P-328 已合并）。
> **方法**：E1 现场产物采样 / E2 读码锚点 / E3 社区一手文档（访问 2026-12-08）。未做行为复现实验，未修改 B 站代码。
> **边界**：① 两个 run、单一 topic，样本量为 2，不外推为普遍规律；② 社区资料只作模式对照，未复现其行为；③ 本文不裁决科研 metric 的语义是否合格，只分析契约与修复机制。

---

## 0. 结论摘要

1. **修复不是失效，而是失败点在迁移**：p323 的入口缺参被 P-327 覆盖后，p327 的入口、probe、smoke 全部通过，失败后移到 evidence 的 `metric_mismatch`。每次补丁只关闭一条逃逸路径，下一层未覆盖的契约随即暴露。
2. **根因是三层门禁覆盖面不一致**：写盘前只做语法/导入/调用点/入口基础契约；probe 做运行时跨文件；evidence 做声明文件、符号、metric 名称/数值、compute 标记，且 evidence 失败**硬失败不修复**。只在 evidence 层存在的约束，前面的修复循环完全看不见。
3. **生成端契约本身不完整**：`config.experiment.metric_key` 默认 `primary_metric`，`derive.py` 在 experiment plan 缺 metrics 时静默回退 `["primary_metric"]`，`experiment_spec.md` 原样输出占位符。模型把 `primary_metric` 扩写成 `condition monitor seed ...`，说明提示词没有机器可读的精确 key 约束。
4. **修复器是多个局部循环，不是一份累计契约**：主修复、per-file、符号、probe 3 轮、entrypoint 2 次 + P-326 回灌各自判定；一个局部修复可能满足当前检查、破坏另一个检查。evidence 终止门禁不修复，单次反馈成本约 1 小时（p327 3853 s）。
5. **社区支撑的是组合模式，不是“逐失败补丁”**：shift-left、contract-first、外部验证器反馈、evaluator-optimizer、无进展逃逸都有成熟案例；但没有与 ARC Stage 10 完全同构的公开系统，也没有“每暴露一个失败就加一个后验检查”的成功范式。
6. **立项建议 B-38，分三级**：M1 统一写盘前契约预检（P0）；M2 metric 契约上游策略（P1）；M3 修复事务化、无进展检测与逃逸（P1）。不采用“单个巨型门禁函数”和“LLM-as-judge 硬门禁”。
7. **P-328 只封住名称一致性**：`METRIC_DEF` 标记存在但不可解析、声明文件、符号、compute 标记等仍可能漏到 evidence；B-38 之前仍可能出现同类迁移失败。

---

## 1. 现场事实链

### 1.1 两次运行对照

| 维度 | p323（P-326 前） | p327（P-326/P-327 后） |
|---|---|---|
| 退出 | `EXIT=65` | `EXIT=65`，3853 s |
| 首次失败门禁 | probe / entrypoint | evidence / metric |
| 具体错误 | `build_monitor_inputs() missing 3 required positional arguments: dataset, model, config` | `metric_mismatch: blueprint metric 'primary_metric' != METRIC_DEF 'condition'` |
| 已通过门禁 | 入口基础契约、部分生成检查 | entrypoint、probe、smoke、alignment、metric_scan 全部 pass |
| 修复消耗 | 26 attempts / 24 repair rounds | P-326 / P-327 回灌计数为 0（本次未触发） |
| 其他读数 | probe 层 `hard_fail` | static 2 条 `E0602`；late rewrite 拒绝 `data.py` `symbol_regression`（14164 → 2824 B） |

### 1.2 关键代码锚点

| 事实 | 锚点 |
|---|---|
| evidence 失败直接返回 FAILED，不进入修复 | [_code_generation.py L4730](../researchclaw/pipeline/stage_impls/_code_generation.py#L4730) |
| evidence 汇总声明文件、符号、metric 名称/数值 | [codegen_evidence.py L1104](../researchclaw/pipeline/codegen_evidence.py#L1104) |
| metric 一致性只在 evidence 检查 | [codegen_evidence.py L942](../researchclaw/pipeline/codegen_evidence.py#L942) |
| 入口基础契约只检查 `METRIC_DEF` 是否存在 | [entrypoint_contract.py L98](../researchclaw/pipeline/entrypoint_contract.py#L98) |
| metric 默认占位符 | [config.py L719](../researchclaw/config.py#L719) |
| experiment plan 缺 metrics 时静默回退 | [derive.py L521](../researchclaw/plan/derive.py#L521) |
| P-328 已把名称比较前移到写盘前 | [P-328 DESIGN](../spec/arc-entrypoint-metric-contract/DESIGN.md)（#153 已合并） |

### 1.3 p327 失败原文（摘录）

```
Stage 10: evidence gate failed: metric_mismatch: blueprint metric 'primary_metric' != METRIC_DEF 'condition'
```

`main.py` 实际输出：

```
print("METRIC_DEF: condition monitor seed " + " ".join(METRIC_KEYS))
```

---

## 2. 为什么修复似乎无法结束

### 2.1 三层门禁的覆盖面差

| 时机 | 已有检查 | 失败后果 | 未覆盖示例 |
|---|---|---|---|
| 写盘前 | 语法、导入、调用点过多/未知 kwarg/缺参（P-327）、入口 guard、`METRIC_DEF` 存在性与名称（P-328） | 可重试、可回灌 | `METRIC_DEF` 不可解析；声明文件缺失；符号缺失；compute 标记缺失 |
| probe | 真实 import、函数签名、dataset/monitor 运行 | 3 轮修复预算 | 语义一致性、metric 数值契约 |
| evidence | 声明文件、符号契约、metric 名称/数值、compute 标记、数据源 WARN | **硬失败，不修复** | 已无下游修复层 |

任何只存在于后层的约束，前层修复循环都不可见。p327 的 `metric_mismatch` 正是这一结构的直接结果。

### 2.2 修复循环的分裂

| 循环 | 位置 | 判定依据 | 预算 | 是否共享累计契约 |
|---|---|---|---|---|
| 主修复 | 阶段级 critical 修复 | `validate_code` | 5/file | 否 |
| per-file 静态修复 | P-325 | 静态问题 | 16 384 + 续写 | 否 |
| 符号修复 | P-235 / P-229 | `missing_symbols` | 一次续写/定向 | 否 |
| 入口生成 | `_generate_entrypoint` | `_entrypoint_issues` + P-328 | 2 次 + P-326 一次回灌 | 部分 |
| probe 修复 | `_next_probe_repair_round` | 运行时失败 | 3 轮 | 否 |
| evidence | 出口门 | 静态语义契约 | 不修复 | 终止 |

一个局部修复可能满足当前检查、破坏另一个检查（P-231/P-234 已记录同类现象）。没有“修复事务”：每轮 patch 后不重跑全套契约。

### 2.3 metric 占位符的上游链条

1. `config.experiment.metric_key` 默认 `primary_metric`（[config.py L719](../researchclaw/config.py#L719)）。
2. experiment plan 没有 metrics 时，`derive.py` 回退 `["primary_metric"]`（[derive.py L521](../researchclaw/plan/derive.py#L521)）。
3. `experiment_spec.md` 输出 `Primary metric key: primary_metric`，没有真实指标语义。
4. 模型在入口生成时把占位符扩写成描述性短语，evidence 按蓝图名称判 mismatch。
5. P-328 保证“名称一致”，但不能保证指标有科研语义；若期望真实指标，上游 `derive` 的静默回退才是根因。

### 2.4 为什么 P-327 / P-326 在 p327 没有触发

p327 的入口语法完整、调用点参数齐全，P-327 的缺参检查和 P-326 的跨文件拒绝都没有适用对象。它们**没有失效**，只是失败类别不在其覆盖范围内。把“计数为 0”误读为“修复无效”，会掩盖真正的迁移现象。

### 2.5 成本结构

p327 单次反馈 3853 s；p323 为 26 attempts / 24 rounds。后验门禁每漏一类，就要用一次小时级长跑来发现，因此主观上“永远修不完”。真正的改进方向是提高每次长跑的信息密度，而不是缩短单次调用。

---

## 3. 社区对标

### 3.1 支撑矩阵

| 本方案要素 | 社区对应实践 | 支撑强度 | 差异与注意 |
|---|---|---|---|
| 校验前移到写盘前 | Shift-left / 测试金字塔 | 强 | 社区通常分层保留，不合并为单个巨型门禁 |
| 单一事实源契约 | Contract-first、OpenAPI schema-first、Pact 消费者驱动契约 | 强 | 要求契约本身可批准、具体；占位符 metric 不合格 |
| 入口/调用点/符号统一校验 | Contract test suite、policy as code、pre-commit/CI 门禁 | 中强 | 有结构类比，无 Stage 10 同构公开案例 |
| 失败原因结构化回灌 | Anthropic evaluator-optimizer；Claude Agent SDK rules-based feedback | 强 | 官方建议说明“哪条规则失败、为什么失败” |
| 确定性检查替代模型自省 | Huang et al.、CRITIC、error-location 研究 | 强 | 模型更擅长“给定错误位置后修正”，不擅长自己发现错误 |
| 编译器/测试反馈迭代 | Self-Debugging 系、ReChisel、SWE-agent | 强 | 与 probe 修复同构；需注意反馈成本与循环终止 |
| 无进展检测与逃逸 | ReChisel 的 escape mechanism | 强 | 当前修复器缺少显式逃逸策略 |
| 结构化输出替代自由文本 | OpenAI Structured Outputs、constrained decoding | 强 | schema 只约束形状，不保证内容正确 |

### 3.2 支撑强度结论

- **强支撑**：前移、单一契约、外部验证器、结构化失败原因、无进展逃逸、结构化输出。
- **中等支撑**：统一 preflight 函数；社区有 contract test suite / policy as code，但没有 ARC 同构案例，属于合理工程归纳。
- **无直接支撑**：`primary_metric` 是否可作为合格科研指标；这是产品或科研语义决策，社区不能替代。
- **反模式**：逐失败补后验检查；把 LLM-as-judge 当硬门禁；只靠 schema 保证语义。

### 3.3 关键外部来源

1. Anthropic, *Building effective AI agents*：evaluator-optimizer 工作流。
2. Anthropic, *Building agents with the Claude Agent SDK*：规则反馈、lint 作为高质量反馈。
3. Claude Code 最佳实践：把测试/typecheck/lint 写进项目约束，并用 Stop hook 强制。
4. Huang et al., *Large Language Models Cannot Self-Correct Reasoning Yet*：无外部反馈时自纠不可靠。
5. *LLMs cannot find reasoning errors, but can correct them given the error location*：错误定位比自省更有效。
6. CRITIC：工具交互式外部批评优于纯自省。
7. ReChisel：编译/仿真反馈 + escape mechanism 处理非进展循环。
8. SWE-agent：Agent-Computer Interface 与执行反馈。
9. Microsoft Agent Governance Toolkit：shift-left governance，commit/PR/CI 分层。
10. Schema-first API 实践：先批准契约，再生成实现/测试。
11. Pact：消费者驱动契约测试。
12. OpenAI Structured Outputs / function calling strict schema。
13. *Structured Output Constrains the Shape, Not the Content*：结构化输出只保证形状。

来源链接见 §6。

---

## 4. 方案分级（B-38）

### M1（P0）统一写盘前契约预检

- 同一份契约对象，分层执行：`validate_stage10_candidate(files, blueprint, metric, exp_dir)` 返回稳定错误码。
- 覆盖：语法、导入、调用点（过多/未知 kwarg/缺参）、入口 guard、精确 `METRIC_DEF`（存在、可解析、与蓝图一致）、声明文件、符号契约、compute 标记。
- 每个候选写盘前跑一次；每轮修复后重跑一次；问题一次性回灌，而不是逐条发现。
- 明确“不可静态判定”的项（真实运行行为、数值合理性）继续留给 probe/evidence。
- 验收：对 p323/p327 的失败候选可离线复现拦截；不新增误报；preflight 拦截率可统计。

### M2（P1）metric 契约上游策略

- 二选一并向用户明示：
  - A：Stage 9/蓝图必须产出真实 metric（从 experiment plan 抽取）；占位符时 fail-fast 并给修复提示。
  - B：明确 `primary_metric` 是规范通用 key，生成端只允许精确骨架，禁止自由文本。
- 无论选哪条，入口 `METRIC_DEF` 必须可解析；不可解析在 preflight 拦截。
- 验收：不再出现“名称一致但语义为空”的隐式通过；占位符路径有明确日志与决策记录。

### M3（P1）修复事务化与逃逸

- 每轮修复后重跑全套 preflight；修复前后记录 issue 集合与文件 digest。
- 同一 `(file, reason)` 重复且无进展时提前回退重生成，而不是继续局部 patch。
- 统一各循环预算与计数口径；evidence 失败前增加一次静态 preflight 复核。
- 验收：重复失败轮数下降；无进展时能在预算耗尽前退出；修复不引入新的契约回归。

### 非目标

- 不把 preflight 做成单个巨型函数；保留分层与可观测性。
- 不用 LLM-as-judge 替代确定性门禁。
- 不改变 evidence 的失败语义（仍为最终兜底）。
- 不在本批承诺提高模型生成质量或科研指标质量。

---

## 5. 风险与开放问题

| ID | 风险 / 问题 | 处置 |
|---|---|---|
| R-1 | preflight 过度拦截，误杀合法代码 | 只收高精度 AST/确定性检查；每类都有坏候选与好候选回归 |
| R-2 | 契约检查变慢，拖长写盘前阶段 | 纯 AST/正则，毫秒级；与 probe 的小时级成本相比可忽略 |
| R-3 | metric 策略影响 Stage 11-14 解析 | M2 单独裁决，不混入 M1 |
| R-4 | evidence 保留为兜底会重复报错 | 错误码同源；evidence 只做最终确认，不重复修复 |
| Q-1 | `primary_metric` 是否可接受 | 需产品/科研语义裁决，B-38 M2 处理 |
| Q-2 | 哪些 evidence 检查可静态前移 | M1 先覆盖声明文件、符号、metric、compute；数值契约仍留 evidence |
| Q-3 | 修复事务的回滚粒度 | 按文件快照或整组快照，M3 设计时裁决 |

---

## 6. 来源

| # | 来源 | 链接 | 访问日期 |
|---|---|---|---|
| S-1 | Anthropic, Building effective AI agents | https://www.anthropic.com/research/building-effective-agents | 2026-12-08 |
| S-2 | Anthropic, Building agents with the Claude Agent SDK | https://claude.com/ko/resources/articles/building-agents-with-the-claude-agent-sdk | 2026-12-08 |
| S-3 | Claude Code best practices | https://code.claude.com/docs/en/best-practices | 2026-12-08 |
| S-4 | Building verification loops in Claude Code with skills | https://claude.com/blog/building-verification-loops-in-claude-code-with-skills | 2026-12-08 |
| S-5 | Huang et al., LLMs Cannot Self-Correct Reasoning Yet | https://arxiv.org/pdf/2310.01798v1 | 2026-12-08 |
| S-6 | LLMs cannot find reasoning errors, but can correct them given the error location | https://arxiv.org/pdf/2311.08516.pdf | 2026-12-08 |
| S-7 | CRITIC: LLMs Can Self-Correct with Tool-Interactive Critiquing | https://proceedings.iclr.cc/paper_files/paper/2024/file/fef126561bbf9d4467dbb8d27334b8fe-Paper-Conference.pdf | 2026-12-08 |
| S-8 | ReChisel: Chisel Code Generation with Reflection | https://arxiv.org/html/2505.19734 | 2026-12-08 |
| S-9 | SWE-agent: Agent-Computer Interfaces | https://arxiv.org/pdf/2405.15793 | 2026-12-08 |
| S-10 | Microsoft Agent Governance Toolkit, Shift-Left Governance | https://microsoft.github.io/agent-governance-toolkit/tutorials/45-shift-left-governance/ | 2026-12-08 |
| S-11 | Schema-First API Development & Testing Strategy | https://totalshiftleft.ai/blog/schema-first-api-development-testing-strategy | 2026-12-08 |
| S-12 | Pact Docs, consumer contract examples | https://docs.pact.io/implementation_guides/python/examples | 2026-12-08 |
| S-13 | OpenAI API function calling / strict schema | https://help.openai.com/zh-hans-cn/articles/8555517-function-calling-in-the-openai-api | 2026-12-08 |
| S-14 | Structured Output Constrains the Shape, Not the Content | https://blog.gtfo.dev/pdfs/structured-output-constrains-the-shape-not-the-content.pdf | 2026-12-08 |

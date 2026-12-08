# Stage 10 修复回放与效能评估调研（B-38 M4 立项，2026-12-08）

> **性质**：Layer-0 调研（**B-38 M4 立项依据**），零代码 / 零门禁变更。只做本地取证、方案比较与社区对标，不构成实施承诺。
> **触发**：M1（P-330）、M2（P-332）、M3（P-334）已把契约前移、metric 上游与修复事务化落地，但没有任何统一读数回答：**这些机制到底拦截了多少、回滚了多少、提前逃逸了多少、节省了多少时间？**
> **取证环境**：本地仓 `main@80fe833`（M1/M2/M3 已合并），源码与测试为 E1；社区资料为 E3，访问 2026-12-08。
> **边界**：① 不重跑 LLM、不改运行时修复语义；② 不把 B 站 run 目录纳入仓库；③ 不承诺提升修复质量；④ 本文不含代码改动。

---

## 0. 结论摘要

1. **M1–M3 有“机制”，没有“读数”**：`preflight.json` 有单次 issue 计数，`repair_trace` 有逐事件 phase，`attempt_summary.json` 有逐轮 outcome，但没有跨 run 聚合的拦截率、回滚率、逃逸率与节省时长。
2. **现有账本可复用，但不足以“精确回放”**：`repair_trace` 只存 prompt/response 的 sha256 与字符数（[L85](../researchclaw/pipeline/repair_trace.py#L85)、[L87](../researchclaw/pipeline/repair_trace.py#L87)），不存正文；`attempt_ledger` 只存最多 12 条、240 字符的 issue 文本（[L30](../researchclaw/pipeline/attempt_ledger.py#L30)）。
3. **缺少 replay corpus**：p323/p327 的 run 目录不在仓内；仓内只有失败摘录、尝试次数与耗时（[B-38 主文档 L51](./arc-stage10-contract-preflight-20261208.md#L51)、[L101](./arc-stage10-contract-preflight-20261208.md#L101)）。若要“回放”，必须先定义语料形态与来源。
4. **M3 已提供状态键**：`issue_digest`（含 detail）与 `RepairRound` 快照可让回放只比较问题集合，而不依赖 LLM 复现（[stage10_repair_transaction.py L36](../researchclaw/pipeline/stage10_repair_transaction.py#L36)）。
5. **方案**：A 仅聚合现有账本；B 离线回放 corpus + 统一指标（推荐）；C 在线 A/B（成本高、变量不可控）。建议 **B**，先做“只读回放 + 指标”，不动运行时。

---

## 1. 事实链（本地 E1）

### 1.1 已有可观测面

| 产物 | 内容 | 锚点 | 局限 |
|---|---|---|---|
| `stage-10/preflight.json` | 单次预检 `ok`、counts、issues、metric | [stage10_preflight.py L282](../researchclaw/pipeline/stage10_preflight.py#L282) | 只保存最后一次，不保留逐轮历史 |
| `repair_trace.jsonl` | phase/file/attempt/accepted/rejected/prompt+response digest | [repair_trace.py L48](../researchclaw/pipeline/repair_trace.py#L48) | 无正文，无法离线复现 LLM 响应 |
| `attempt_summary.json` | 每轮 files/issues/outcome/truncated | [attempt_ledger.py L35](../researchclaw/pipeline/attempt_ledger.py#L35) | issue 截断（12×240），最多 20 轮 |
| `metric_source.json` | metric 来源（blueprint/plan/config） | [_code_generation.py L3228](../researchclaw/pipeline/stage_impls/_code_generation.py#L3228) | 仅 metric 维度 |
| `codegen_evidence.json` | evidence failures/warnings | [codegen_evidence.py L1104](../researchclaw/pipeline/codegen_evidence.py#L1104) | 出口门，不是修复过程 |
| `stage-10/preflight` trace | M1 轮后复检的 code 集合 | [_code_generation.py L4980](../researchclaw/pipeline/stage_impls/_code_generation.py#L4980) | 单次 |

### 1.2 指标缺口

| ID | 缺口 | 需要的读数 |
|---|---|---|
| G-1 | 拦截率 | 每个 preflight code 在写盘前被拦截的次数 / 总出现次数 |
| G-2 | 回滚率 | `repair_rolled_back` / `repair_accepted`（M3 整轮与单文件分别统计） |
| G-3 | 逃逸率 | `repair_stalled:no_progress` / 总修复轮次 |
| G-4 | 节省时长 | 与 p323/p327 基线相比，提前失败/提前接受节省的 wall-clock |
| G-5 | 修复收益 | 每轮 issue 集合 delta：关闭/新增/未变 |

### 1.3 语料现状与回放障碍

| 障碍 | 事实 | 影响 |
|---|---|---|
| 无 run 目录 | p323/p327 不在仓内 | 不能直接“原样回放” |
| 无响应正文 | `repair_trace` 只有 digest | 不能复现 LLM 输出 |
| issue 截断 | ledger 只存 12×240 字符 | 不能还原完整候选 |
| 版本漂移 | 修复器持续演进（P-308/P-326/P-330/P-334） | 旧 trace 只能做“状态回放”，不能做“代码回放” |

**结论**：M4 的回放应优先做 **preflight/transaction 层状态回放**（输入 issue 集合 + 文件快照，验证拦截/回滚/逃逸判定），而不是 LLM 级代码回放；后者需要另建脱敏响应语料。

### 1.4 成本证据

- p323：26 attempts / 24 rounds；p327：单次反馈 3853 s（[B-38 主文档 L101](./arc-stage10-contract-preflight-20261208.md#L101)）。
- M1 的静态 preflight 单轮成本远低于 probe/evidence；因此“每轮回放”在成本上可行。

---

## 2. 方案比较

| 维度 | A 仅账本聚合 | B 离线回放 + 指标（推荐） | C 在线 A/B |
|---|---|---|---|
| 输入 | 现有 trace/ledger/preflight | 脱敏 corpus（issue set + 文件快照） | 真实 run 分流 |
| 能否复现判定 | 弱（缺正文） | 强（状态级） | 强但不可控 |
| 指标 | 部分 | 完整 G-1..G-5 | 完整 |
| 改动面 | 小（只读脚本） | 中（corpus schema + runner） | 大（运行时开关/统计） |
| 风险 | 读数不可验证 | 语料构建与脱敏 | 变量不可控、成本高 |

**不采用 C**：在线 A/B 会改变真实 run 行为，且模型/数据/硬件变量不可控；M4 先建立离线读数。

### 2.1 推荐 B 的关键裁决点

1. **回放粒度**：状态级（preflight issues + files map），不调用 LLM；用 M3 的 `issue_digest` 作为状态键。
2. **corpus schema**：`case_id / source / files / blueprint / metric / expected_codes / baseline_outcome / provenance_hash`；正文脱敏。
3. **指标定义**：拦截率、回滚率、逃逸率、issue delta、节省时长；每个指标给公式与分母。
4. **基线**：用 P-330 前的 fixtures（无 M1/M2/M3）与当前代码对比；同一 corpus 跑两套判定。
5. **只读**：runner 不写 `stage-10/` 以外的真实 run 目录，输出到独立 `replay/` 目录。

---

## 3. 社区对标

| 本方案要素 | 社区对应实践 | 支撑强度 | 差异与注意 |
|---|---|---|---|
| 真实失败语料 + 可复现 | SWE-bench、Defects4J、OdinEval | 强 | 需要冻结数据/容器/校验和；ARC 可用轻量 fixtures |
| 离线评估与成本 | SWE-agent、Agentless | 强 | 强调 pass@k 与成本并列，不只报成功率 |
| 指标定义 | HumanEval/pass@k | 强 | 必须先定义分母与重试语义 |
| 生产就绪读数 | ML Test Score | 强 | 配置/数据/模型/监控四类测试可映射 |
| 迭代修复需要外部反馈 | Self-Refine、Huang et al. | 强 | 回放必须用机械判定，不能靠模型自评 |

**支撑结论**：离线 benchmark/corpus + 明确定义的指标有强支撑；“ARC Stage 10 修复回放”没有同构公开系统，schema 与指标需自行定义并离线验证。

---

## 4. M4 验收

| ID | 判据 | 可离线验证 |
|---|---|---|
| A-1 | corpus schema 固定，含 `case_id/source/files/blueprint/metric/expected_codes/provenance_hash` | 是（schema 测试） |
| A-2 | 回放不调用 LLM；同一 corpus 重复运行结果一致 | 是（两次 digest 相同） |
| A-3 | 输出 G-1..G-5 五项指标，含公式与分母 | 是（数值断言） |
| A-4 | 按 14 个 preflight code 分组统计 | 是（分组计数） |
| A-5 | 基线（无 M1/M2/M3）vs 当前可对比 | 是（同一 corpus 双跑） |
| A-6 | runner 只读真实 run 目录，输出到独立目录 | 是（路径断言） |
| A-7 | 不改运行时/evidence/数值契约 | 是（全量回归） |
| A-8 | 输出 JSON + 人类可读报告，报告含 corpus hash | 是（文件断言） |

**非目标**：不做 LLM 级代码回放；不重跑 B 站；不在线 A/B；不承诺提升修复质量；不改变 evidence 最终裁决。

---

## 5. 风险与开放问题

| ID | 风险 / 问题 | 处置 |
|---|---|---|
| R-1 | p323/p327 原始 run 不在仓内 | 用脱敏 fixtures + 文档摘录；corpus 标注来源 |
| R-2 | 响应正文缺失，无法精确复现 | 只做状态级回放；LLM 级回放另立项 |
| R-3 | 指标被“优化”而非被满足 | 指标公式与基线先冻结，报告只陈述读数 |
| R-4 | 旧 trace 版本漂移 | 以 `issue_digest`/schema_version 标识，不跨版本比较代码 |
| Q-1 | corpus 是否入库（含脱敏代码） | 倾向入仓 fixtures，单 case ≤ 50KB，敏感数据剔除 |
| Q-2 | 节省时长如何计量（实测/估算） | 优先用记录的实际耗时；缺失时用 stage 日志估算并标注 |
| Q-3 | 是否提供 `researchclaw replay` CLI | 倾向提供只读 CLI，复用现有入口 |

---

## 6. 来源

| # | 来源 | 层 | 版本 / 日期 | 链接 |
|---|---|---|---|---|
| S-1 | Jimenez et al., *SWE-bench: Can Language Models Resolve Real-World GitHub Issues?* | T1 | arXiv 2310.06770 / ICLR 2024 | https://arxiv.org/abs/2310.06770 |
| S-2 | Just et al., *Defects4J: A Database of Existing Faults...* | T1 | ISSTA 2014 | https://homes.cs.washington.edu/~mernst/pubs/bug-database-issta2014.pdf |
| S-3 | *OdinEval: A Reproducible Benchmark for LLM-Based Program Repair* | T1 | arXiv 2608.18595 | https://arxiv.org/abs/2608.18595 |
| S-4 | Yang et al., *SWE-agent: Agent-Computer Interfaces Enable Automated Software Engineering* | T1 | arXiv 2405.15793 / NeurIPS 2024 | https://arxiv.org/pdf/2405.15793 |
| S-5 | Xia et al., *Agentless: Demystifying LLM-based Software Engineering Agents* | T1 | arXiv 2407.01489 | https://arxiv.org/abs/2407.01489 |
| S-6 | Chen et al., *Evaluating Large Language Models Trained on Code*（pass@k） | T1 | arXiv 2107.03374 | https://arxiv.org/pdf/2107.03374 |
| S-7 | Breck et al., *The ML Test Score* | T1 | IEEE Big Data 2017 | https://static.googleusercontent.com/media/research.google.com/en//pubs/archive/aad9f93b86b7addfea4c419b9100c6cdd26cacea.pdf |
| S-8 | Madaan et al., *Self-Refine* | T1 | arXiv 2303.17651 / NeurIPS 2023 | https://arxiv.org/pdf/2303.17651.pdf |
| S-9 | Huang et al., *Large Language Models Cannot Self-Correct Reasoning Yet* | T1 | arXiv 2310.01798 / ICLR 2024 | https://arxiv.org/pdf/2310.01798v2.pdf |

补充：M1/M2/M3 取证见 [契约预检](./arc-stage10-contract-preflight-20261208.md)、[metric 上游](./arc-stage10-metric-contract-upstream-20261208.md)、[修复事务化](./arc-stage10-repair-transaction-20261208.md)。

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
2. **corpus schema**：`case_id / source / files / blueprint / metric / expected_codes / baseline_outcome / provenance_hash / timing?`；正文脱敏；`timing` 可选，只允许 `duration_source` 与 `avoided_seconds`，缺省即 `unmeasured`。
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
| A-1 | corpus schema 固定，含 `case_id/source/files/blueprint/metric/expected_codes/provenance_hash/timing?`；单 case ≤ 50 KB、corpus 总量 ≤ 1 MB（文本） | 是（schema 测试） |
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
| Q-1 | corpus 是否入库（含脱敏代码） | **已裁决（P-336）：入仓，纯文本/脱敏/小体量；复用 `tools/gate_replay/corpus/`**，见 §7.4 |
| Q-2 | 节省时长如何计量（实测/估算） | **已裁决（P-336）：三时钟分离**（replay 实测 / 反事实 avoided / CI 计费），缺失记 null，见 §7.4 |
| Q-3 | 是否提供 `researchclaw replay` CLI | **已裁决（P-336）：不新增 CLI**，复用 P-281 的 `researchclaw replay`，见 §7.4 |

---

## 6. 来源

| # | 来源 | 层 | 版本 / 日期 | 链接 |
|---|---|---|---|---|
| S-1 | Jimenez et al., *SWE-bench: Can Language Models Resolve Real-World GitHub Issues?* | T1 | arXiv 2310.06770 / ICLR 2024 | https://arxiv.org/abs/2310.06770 |
| S-2 | Just et al., *Defects4J: A Database of Existing Faults...* | T1 | ISSTA 2014 | https://homes.cs.washington.edu/~mernst/pubs/bug-database-issta2014.pdf |
| S-3 | *OdinEval: A Reproducible Benchmark for LLM-Based Program Repair* | T1 | arXiv 2608.18595 | https://arxiv.org/abs/2608.18595 |
| S-4 | Yang et al., *SWE-agent: Agent-Computer Interfaces Enable Automated Software Engineering* | T1 | arXiv 2405.15793 / NeurIPS 2024 | https://arxiv.org/pdf/2405.15793 |
| S-5 | Xia et al., *Agentless: Demystifying LLM-based Software Engineering Agents* | T1 | arXiv 2407.01489v2 / 2024-10-29（v1: 2024-07-01） | https://arxiv.org/abs/2407.01489 |
| S-6 | Chen et al., *Evaluating Large Language Models Trained on Code*（pass@k） | T1 | arXiv 2107.03374 | https://arxiv.org/pdf/2107.03374 |
| S-7 | Breck et al., *The ML Test Score* | T1 | IEEE Big Data 2017 | https://static.googleusercontent.com/media/research.google.com/en//pubs/archive/aad9f93b86b7addfea4c419b9100c6cdd26cacea.pdf |
| S-8 | Madaan et al., *Self-Refine* | T1 | arXiv 2303.17651 / NeurIPS 2023 | https://arxiv.org/pdf/2303.17651.pdf |
| S-9 | Huang et al., *Large Language Models Cannot Self-Correct Reasoning Yet* | T1 | arXiv 2310.01798 / ICLR 2024 | https://arxiv.org/pdf/2310.01798v2.pdf |

补充：M1/M2/M3 取证见 [契约预检](./arc-stage10-contract-preflight-20261208.md)、[metric 上游](./arc-stage10-metric-contract-upstream-20261208.md)、[修复事务化](./arc-stage10-repair-transaction-20261208.md)。

---

## 7. Q-1..Q-3 补充调研与裁决（P-336，2026-12-08）

> **性质**：P-335 的补充调研批（Layer-0，零代码 / 零门禁）。只回答 Q-1（corpus 是否入仓）、Q-2（节省时长怎么计量）、Q-3（是否提供 replay CLI），不改 M4 方案 B、A-1..A-8 与非目标。
> **取证环境**：本地仓 `docs/p335-repair-replay@e307ed3`（P-335 文档尚未合入 main）；源码与测试为 E1；外部资料为 T1，访问 2026-12-08。
> **边界**：① 不实施 M4 runner；② 不新增依赖；③ 不改 `researchclaw replay` 现有行为；④ 结论只约束 P-337 实施批。

### 7.1 结论摘要

1. **Q-1 = 入仓，但限定“纯文本、脱敏、小体量”**：仓内已有先例 `tools/gate_replay/corpus/`（P-281，5 个 case，含 `architecture_spec.json` + `files/*.py` + `expected.json`）。M4 直接复用该 corpus 根与 case 形态，不新建第二套目录；超过 GitHub 50 MiB 警告线或含不可脱敏内容时，走“外部 artifact + sha256 manifest”，不塞进 Git 历史。
2. **Q-2 = 三时钟分离，G-4 只报反事实 avoided_seconds**：`replay_elapsed_ms`（本地实测，median + p95，N≥5，丢弃 1 次 warmup）、`avoided_seconds`（反事实，来自 attempt `started_at/ended_at` 或 run 日志，必须带 `duration_source`）、`ci_billable_minutes`（仅 CI 运行，单独列示）。缺失或不可测记 `null` / `unmeasurable`，绝不填 0。
3. **Q-3 = 不新增 CLI，复用现有 `researchclaw replay`**：P-281 已有 `replay` 子命令（`--gates-only/--json/--output/--precision-output/--shadow-output`）与 `replay_path`/`replay_corpus`；M4 只扩展报告字段与 corpus cases，不新增第二个入口。

### 7.2 本地新发现（P-335 之后）

| # | 事实 | 锚点 | 对 Q 的影响 |
|---|---|---|---|
| L-10 | 已有 `replay_path` / `replay_corpus`，case = `architecture_spec.json + files/ + expected.json` | [replay.py L28](../researchclaw/replay.py#L28)、[L151](../researchclaw/replay.py#L151)、[L189](../researchclaw/replay.py#L189) | Q-3 已有实现，不需要新 CLI |
| L-11 | CLI 已接线 `replay` 子命令与 5 个输出开关 | [cli.py L2211](../researchclaw/cli.py#L2211)、[L2596](../researchclaw/cli.py#L2596) | Q-3 只需扩展，不必新建 |
| L-12 | 回放 corpus 已入仓 5 个 case，测试直接读它 | [tools/gate_replay/corpus](../tools/gate_replay/corpus)、[test_gate_precision.py L10](../tests/test_gate_precision.py#L10)、[L69](../tests/test_gate_precision.py#L69) | Q-1 “入仓”已有惯例 |
| L-13 | 现有 replay gates = syntax / entrypoint / contract / scoping / metric_scan | [replay.py L208](../researchclaw/replay.py#L208) | 未覆盖 M1 的 14 码全量 preflight；实施批需包装 `validate_stage10_candidate` |
| L-14 | attempt 记录含 `started_at` / `ended_at`，可推导单次时长 | [attempt.py L93](../researchclaw/runtime/attempt.py#L93) | Q-2 反事实时长有本地来源 |
| L-15 | `repair_trace` / `attempt_ledger` 只有事件 `ts`，无轮级时长 | [repair_trace.py L76](../researchclaw/pipeline/repair_trace.py#L76)、[attempt_ledger.py L49](../researchclaw/pipeline/attempt_ledger.py#L49) | Q-2 不能从 trace 直接取轮时长 |
| L-16 | `preflight.json` 只有 `at` 单次快照 | [stage10_preflight.py L306](../researchclaw/pipeline/stage10_preflight.py#L306) | 同上 |
| L-17 | run 产物与缓存已被 `.gitignore` 排除（`artifacts/`、`.researchclaw/`、`cost_log.jsonl`） | [.gitignore L18](../.gitignore#L18)、[L57](../.gitignore#L57)、[L60](../.gitignore#L60) | Q-1 入仓对象只能是脱敏 case，不是真实 run 目录 |

### 7.3 外部决策锚点

**Q-1（corpus 入仓）**

| 锚点 | 层 | 版本 / 日期 | 支撑结论 | 来源 |
|---|---|---|---|---|
| GitHub Docs — About large files | T1 | 官方文档，访问 2026-12-08 | 50 MiB 警告、100 MiB 硬阻断；仓库建议 <1 GB、强建议 <5 GB；超限走 Git LFS / Release | https://docs.github.com/en/repositories/working-with-files/managing-large-files/about-large-files-on-github |
| VCR.py — Advanced Features | T1 | v9.4.2 文档 | `filter_sensitive_data` 在 URL/headers/body 全域替换秘密后，cassette 可入源码控制 | https://vcrpy.readthedocs.io/en/stable/advanced.html |
| pytest-regressions — Overview | T1 | latest 文档 | 期望数据文件存于 data 目录并作为基线，是成熟回归测试惯例 | https://pytest-regressions.readthedocs.io/en/latest/overview.html |
| DVC — User Guide | T1 | 官方文档 | 大文件不应存 Git；Git 存元数据，数据放 cache/remote | https://dvc.org/doc/user-guide |
| SWE-bench — Evaluation guide | T1 | 官方文档 | 数据集按名称引用、harness 独立，大型 benchmark 语料不塞进代码仓 | https://www.swebench.com/SWE-bench/guides/evaluation/ |

**Q-2（节省时长计量）**

| 锚点 | 层 | 版本 / 日期 | 支撑结论 | 来源 |
|---|---|---|---|---|
| pytest-benchmark — Usage | T1 | v5.3.1 文档 | calibration、min/mean/stddev、warmup；默认按 min 排序，强调多次测量而非单次 | https://pytest-benchmark.readthedocs.io/en/latest/usage.html |
| hyperfine — README | T1 | 仓库 README，访问 2026-12-08 | warmup、统计分析与异常值检测；单次 `time` 不可靠 | https://github.com/sharkdp/hyperfine |
| GitHub Docs — Billing for Actions | T1 | 官方文档，访问 2026-12-08 | 计费分钟数与 wall-clock 不是同一口径；公共仓免费、私有仓有额度 | https://docs.github.com/en/billing/managing-billing-for-github-actions/about-billing-for-github-actions |
| Agentless（S-5） | T1 | arXiv 2407.01489 | 在报成功率的同时单独报平均成本（$0.34），成本/时长不与正确率混算 | https://arxiv.org/abs/2407.01489 |

**Q-3（replay CLI）**

| 锚点 | 层 | 版本 / 日期 | 支撑结论 | 来源 |
|---|---|---|---|---|
| SWE-bench — Evaluation guide | T1 | 官方文档 | 单一 CLI 入口 `python -m swebench.harness.run_evaluation ...` | https://www.swebench.com/SWE-bench/guides/evaluation/ |
| Inspect AI — `inspect eval` | T1 | 官方 CLI reference | 单一 `inspect eval [OPTIONS] [TASKS]...`，支持 `--json` 机器可读输出 | https://inspect.aisi.org.uk/reference/inspect_eval.html |
| promptfoo — Command Line | T1 | 官方文档 | 以 `promptfoo eval` 为唯一评估入口，配置与输出都在同一 CLI | https://www.promptfoo.dev/docs/usage/command-line/ |
| pytest-recording — PyPI 文档 | T1 | latest，访问 2026-12-08 | replay 作为既有测试命令的 `--record-mode` 开关（默认 none），不另造工具 | https://pypi.org/project/pytest-recording/ |

**支撑结论**：Q-1 的“小体量脱敏文本入仓”同时有仓内先例与官方容量/脱敏/数据版本管理支撑；Q-2 的“多轮测量 + 独立时钟”有 benchmark 工具与计费口径支撑；Q-3 的“单一既有 CLI 入口”是评估类工具的共性形态。三者都不需要新依赖或新服务。

### 7.4 裁决表

| Q | 选项 | 裁决 | 判据 | 代价 / 风险 | 回退点 |
|---|---|---|---|---|---|
| Q-1 | A 入仓（小体量脱敏文本）/ B 外部 artifact + manifest / C 不入仓 | **A** | 仓内已有 `tools/gate_replay/corpus/` 先例；GitHub 容量上限远高于文本 case；VCR/pytest-regressions 证明脱敏后入仓是常规做法 | corpus 随修复器演进漂移；单 case 超 50 KB 需裁剪或说明 | 单 case > 50 KB 或 corpus > 1 MB 先裁剪；单 case 超 50 MiB 或含不可脱敏内容 → 转 B，保留 case_id 与 sha256 |
| Q-2 | A 单一 wall-clock / B 三时钟分离 / C 纯估算 | **B** | pytest-benchmark/hyperfine 要求多轮与 warmup；GitHub 计费与 wall-clock 不同口径；Agentless 把成本单列 | 报告字段变多 | 只保留 `replay_elapsed_ms` 与 `duration_source`，删除派生列 |
| Q-3 | A 复用现有 `researchclaw replay` / B 新增 `replay-eval` CLI / C 仅库 API | **A** | P-281 已有 CLI + corpus + 测试；SWE-bench/Inspect/promptfoo 均为单一 CLI 入口；新增入口会形成双真值源 | CLI flag 增长 | 保留 `replay_path` 库 API，CLI 可随时退回只读模式 |

### 7.5 对 M4 验收 A-1..A-8 的细化

| ID | 细化 | 是否改原判据 |
|---|---|---|
| A-1 | corpus 根复用 `tools/gate_replay/corpus/`；case schema 只做向后兼容扩展；`provenance_hash` = 规范化 case JSON + files map 的 sha256 | 否（只指定落点） |
| A-2 | 重复运行 2 次，比较“归一化报告 digest”：剔除 `path`/`project`/`case` 绝对路径与全部 timing 字段（或改为相对 corpus 根的路径） | 否 |
| A-3 | G-4：field-run 回放从 `attempts/stage-NN/attempt-*.json` 的 `started_at/ended_at` 取时长；合成 corpus case 仅当 `timing.duration_source` 存在时计入，否则 `duration_source=unmeasured`、`avoided_seconds=null`；同时报 replay median/p95、`sample_count`、`unmeasurable_count` | 否（补公式、来源与分母） |
| A-4 | 现有 replay 只有 5 个 gate，必须调用 `validate_stage10_candidate` 才能按 14 码分组；否则 A-4 不成立 | 否（点出实施前置） |
| A-6 | runner 只读 case 目录与可选 run 目录，输出到独立 `replay/`；不写 `stage-10/` | 否 |
| A-8 | 报告含 `corpus_hash`、`schema_version`、`sample_count`、`unmeasurable_count` | 否（补字段） |

### 7.6 残余风险与未决项（四元块）

| ID | 判据 | 触发条件 | 当前倾向 | 证据等级 |
|---|---|---|---|---|
| OR-1 | `replay` 报告能覆盖 M1 的 14 个 preflight code | P-337 实施批启动 | 包装 `validate_stage10_candidate`，保留现有 5 个 gate 作为兼容层 | E1（[replay.py L208](../researchclaw/replay.py#L208)） |
| OR-2 | 同一 corpus 在修复器变更前后报告可比较 | 任何 Stage 10 修复代码变更 | 固定 `schema_version` + `issue_digest`，不跨版本比较代码 | E1（[stage10_repair_transaction.py L36](../researchclaw/pipeline/stage10_repair_transaction.py#L36)） |
| OR-3 | G-4 在共享 CI 上可重复 | 报告 `avoided_seconds` 或 wall-clock | median + p95 + 样本数；不可测记 `unmeasurable`，不填 0 | E1（[attempt.py L93](../researchclaw/runtime/attempt.py#L93)） |
| OR-4 | corpus `timing` 块的脱敏与可追溯可验证 | P-337 实施批启动 | 只允许 `duration_source` + `avoided_seconds`；无来源不填数 | E1（[attempt.py L93](../researchclaw/runtime/attempt.py#L93)） |

### 7.7 新增来源（S-10..S-20）

| # | 来源 | 层 | 版本 / 日期 | 链接 |
|---|---|---|---|---|
| S-10 | GitHub Docs, *About large files on GitHub* | T1 | 官方文档，访问 2026-12-08 | https://docs.github.com/en/repositories/working-with-files/managing-large-files/about-large-files-on-github |
| S-11 | VCR.py, *Advanced Features* | T1 | v9.4.2 文档 | https://vcrpy.readthedocs.io/en/stable/advanced.html |
| S-12 | pytest-regressions, *Overview* | T1 | latest 文档，访问 2026-12-08 | https://pytest-regressions.readthedocs.io/en/latest/overview.html |
| S-13 | DVC, *User Guide* | T1 | 官方文档，访问 2026-12-08 | https://dvc.org/doc/user-guide |
| S-14 | SWE-bench, *Evaluation* | T1 | 官方文档，访问 2026-12-08 | https://www.swebench.com/SWE-bench/guides/evaluation/ |
| S-15 | pytest-benchmark, *Usage* | T1 | v5.3.1 文档 | https://pytest-benchmark.readthedocs.io/en/latest/usage.html |
| S-16 | hyperfine, *README* | T1 | 仓库 README，访问 2026-12-08 | https://github.com/sharkdp/hyperfine |
| S-17 | GitHub Docs, *About billing for GitHub Actions* | T1 | 官方文档，访问 2026-12-08 | https://docs.github.com/en/billing/managing-billing-for-github-actions/about-billing-for-github-actions |
| S-18 | Inspect AI, *inspect eval* | T1 | 官方 CLI reference，访问 2026-12-08 | https://inspect.aisi.org.uk/reference/inspect_eval.html |
| S-19 | promptfoo, *Command Line* | T1 | 官方文档，访问 2026-12-08 | https://www.promptfoo.dev/docs/usage/command-line/ |
| S-20 | pytest-recording, *PyPI 文档* | T1 | latest，访问 2026-12-08 | https://pypi.org/project/pytest-recording/ |

**档位**：S2（探索/方法学选择）；P-336 新增外部来源 11 条、均 T1，连同 P-335 的 9 条合计 20 条。

**Review（补充调研，独立 pass）**：`[自查·单视角]`（RULE-4）。

- [x] Q-1..Q-3 均有“裁决 + 判据 + 代价 + 回退点”，未留悬空结论
- [x] 11 条新增来源均标 T1 / 版本或访问日期，URL 已实际解析（2026-12-08）
- [x] 本地新发现 8 条有文件与行号，且不依赖 P-335 已合并
- [x] A-1..A-8 只做落点/公式细化，未改原判据
- [x] OR-1..OR-4 使用四元块（判据 / 触发条件 / 当前倾向 / 证据等级）
- [x] 零代码、零门禁、零新增依赖；未改 evidence/数值契约

### 7.8 异构审查复核与修复（2026-12-08）

> **审查者**：GLM-5.3-Flash（异构基座）；**实现者**：DeepSeek-V4.1-Flash；按 RULE-5 单向权限，审查只标记，修复由实现者执行。基线 `docs/p336-replay-decisions@8f422af`。

| ID | 复核结论 | 修复 |
|---|---|---|
| F-1（P2） | 成立：A-3 的 `avoided_seconds` 依赖 attempt 记录，但 corpus schema 无 attempts/timing 字段 | schema 增加可选 `timing`；field-run 从 `attempts/stage-NN/attempt-*.json` 取时长，合成 case 无 `timing` 即 `unmeasured`；新增 OR-4 约束脱敏与可追溯 |
| F-2（P3） | 成立：replay 报告含 `path`/`project` 绝对路径，A-2 仅剔除 timing 不足以保证跨机一致 | A-2 归一化同时剔除 `path`/`project`/`case` 绝对路径，或改为相对 corpus 根的路径 |
| F-3（P3） | 成立：P-335 的“单 case ≤ 50KB”上界在 P-336 丢失 | Q-1/A-1 恢复 50 KB/case + 1 MB 总量上界，并保留 50 MiB 外部回退 |
| F-4（P3） | 部分成立：32.00%/$0.70 对应 arXiv v2 三阶段；v1 两阶段为 27.33%/$0.34；原文未标版本且称“简化管线” | spec §3 与 S-5 标注 v2 及三阶段，并列出 v1 读数 |
| F-5（P3） | 成立：堆叠 PR 合并路径需约束 | 不改文档；合并按 #160 → #161，合并后复核 #161 diff 仅含 P-336 |

**证据等级**：F-1/F-2/F-3/F-5 为 E1（可重放命令/静态读码）；F-4 为 T1（arXiv v1/v2 摘要逐字比对，2026-12-08）。

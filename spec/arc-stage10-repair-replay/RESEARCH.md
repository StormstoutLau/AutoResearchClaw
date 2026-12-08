---
id: arc-stage10-repair-replay-RESEARCH
type: design
version: 1.0
status: verified
date: 2026-12-08
depends: [arc-stage10-contract-preflight, arc-stage10-metric-contract-upstream, arc-stage10-repair-transaction]
upstream: arc-master-roadmap
---

# 调研（草案）：Stage 10 修复回放与效能评估（B-38 M4）

> **状态**：仅立项登记。DESIGN / IMPLEMENTATION / CHECKLIST 待实施时补齐。
> **主文档**：[Stage 10 修复回放与效能评估调研](../../docs/arc-stage10-repair-replay-20261208.md)（含事实链、方案比较、社区对标与来源）。
> **批次**：P-335（T3，Layer-0，零代码 / 零门禁变更）；P-336（Q-1..Q-3 补充调研与裁决，见 §8）；P-337（T1 实施，见 §9）。

## 1. 触发与问题

M1–M3 已落地（P-330/P-332/P-334），但只有逐事件账本，没有统一读数回答：

> **契约前移、metric 上游、修复事务化到底拦截/回滚/逃逸了多少，节省了多少时间？**

## 2. 已核事实（本地）

| # | 事实 | 锚点 |
|---|---|---|
| L-1 | `preflight.json` 只保留最后一次预检结果 | [stage10_preflight.py L282](../../researchclaw/pipeline/stage10_preflight.py#L282) |
| L-2 | `repair_trace` 只存 prompt/response digest，不存正文 | [repair_trace.py L85](../../researchclaw/pipeline/repair_trace.py#L85)、[L87](../../researchclaw/pipeline/repair_trace.py#L87) |
| L-3 | `attempt_ledger` 只存 12×240 字符 issue 文本，最多 20 轮 | [attempt_ledger.py L30](../../researchclaw/pipeline/attempt_ledger.py#L30) |
| L-4 | M3 已提供含 detail 的 `issue_digest` 与轮快照 | [stage10_repair_transaction.py L36](../../researchclaw/pipeline/stage10_repair_transaction.py#L36) |
| L-5 | M1 轮后复检只记录一次 code 集合 | [_code_generation.py L4980](../../researchclaw/pipeline/stage_impls/_code_generation.py#L4980) |
| L-6 | p323 26 attempts / 24 rounds；p327 单次 3853 s | [B-38 主文档 L101](../../docs/arc-stage10-contract-preflight-20261208.md#L101) |
| L-7 | p323/p327 run 目录不在仓内 | 本地检索无命中 |
| L-8 | 无跨 run 的拦截率/回滚率/逃逸率/节省时长聚合 | 仓内无 replay/benchmark 模块 |
| L-9 | `metric_source.json` 可定位 metric 来源 | [_code_generation.py L3228](../../researchclaw/pipeline/stage_impls/_code_generation.py#L3228) |

### 2.3 调研档位

**S2 探索型**（新评估方法 + 方法学选择）：外部来源 20 条（P-335 的 9 条 + P-336 的 11 条）、均 T1，满足 S2 门槛；每条标 Layer / 日期 / 版本。

### 2.4 方案

| 级别 | 内容 |
|---|---|
| A（最小） | 只聚合现有 trace/ledger，输出指标 |
| B（推荐） | 脱敏 replay corpus（issue set + files 快照）+ 状态级回放 + G-1..G-5 指标 |
| C（非目标） | 在线 A/B 分流真实 run |

### 2.5 标准工具复用检查（Step 0）

| 候选工具 | 接入成本 | 许可 / 离线约束 | 判定 |
|---|---|---|---|
| `pytest` + `tmp_path` | 低：现有测试体系 | 无 | **采用**（回放 runner 测试） |
| `json` / `hashlib` | 低：stdlib | 无 | **采用**（corpus/schema/digest） |
| `pytest-benchmark` | 中：新增依赖，且我们要的是业务指标非微基准 | 可离线 | 排除（不匹配） |
| `jsonschema` | 低：只能校验结构 | 可离线 | 排除（schema 用 dataclass/手写校验即可） |
| MLflow / W&B | 高：引入服务与账号 | 需网络/服务 | 排除（离线优先） |
| 现有 `repair_trace` / `attempt_ledger` / `preflight.json` | 低：已有格式 | 无 | **复用**（只读） |

## 3. 已核事实（外部）

- **可复现 benchmark**：SWE-bench 用 2,294 个真实 GitHub issue + PR 构成评估集；Defects4J 用真实 bug + 测试套件；OdinEval 冻结数据、容器、校验和与审计 manifest。共同点：语料、环境、判定都可复现。
- **离线评估与成本**：SWE-agent 在 SWE-bench 报 pass@1 与成本；Agentless 在 SWE-bench Lite 同时报成功率与平均成本——arXiv v2（2024-10-29，三阶段 localization/repair/patch validation）为 32.00%（96 fixes）与 $0.70，v1（2024-07-01，两阶段）为 27.33% 与 $0.34；两者均强调成功率与成本并列。
- **指标定义**：HumanEval/pass@k 明确“同一问题多次采样”的分母语义；没有定义就无法比较。
- **生产就绪**：ML Test Score 把配置/数据/模型/监控测试纳入读数。
- **外部反馈**：Self-Refine 与 Huang et al. 表明迭代修复必须依赖外部机械判定，回放不能用模型自评。

完整来源 9 条、均为 T1，见主文档 §6。

**档位**：S2（探索/方案比较）；外部来源 9 条且 ≥1 条 T1。

## 4. M4 范围与推荐

**推荐 B**：固定 corpus schema，状态级回放（不调用 LLM），输出拦截率、回滚率、逃逸率、issue delta、节省时长；同一 corpus 可对“无 M1/M2/M3 基线”与当前代码双跑对比。

| ID | 验收 |
|---|---|
| A-1 | corpus schema 固定，含 provenance hash |
| A-2 | 回放不调 LLM，重复运行一致 |
| A-3 | 五项指标含公式与分母 |
| A-4 | 按 14 个 preflight code 分组 |
| A-5 | 基线 vs 当前可对比 |
| A-6 | runner 只读真实 run，输出独立目录 |
| A-7 | 不改运行时/evidence/数值契约 |
| A-8 | 输出 JSON + 人类报告，含 corpus hash |

**非目标**：不做 LLM 级代码回放；不重跑 B 站；不在线 A/B；不承诺修复质量；不改变 evidence 最终裁决。

## 5. 边界与开放问题

- 本批零代码、零门禁变更；不部署 B 站、不重跑。
- Q-1：**已裁决（P-336）：入仓**，限纯文本/脱敏/小体量；复用 `tools/gate_replay/corpus/`（见 §8.4）。
- Q-2：**已裁决（P-336）：三时钟分离**（replay 实测 / 反事实 avoided / CI 计费），缺失记 null（见 §8.4）。
- Q-3：**已裁决（P-336）：不新增 CLI**，复用 P-281 的 `researchclaw replay`（见 §8.4）。

## 6. 立项验收

| ID | 判据 |
|---|---|
| R-1 | 现有可观测面、指标缺口、回放障碍有逐项代码锚点 |
| R-2 | A/B/C 在语料、指标、改动面、风险上可比较 |
| R-3 | 社区对标区分强/中/无支撑，来源可点开且标 Layer/日期/版本 |
| R-4 | A-1..A-8 可离线测量，且与 M1–M3 边界不重叠 |
| R-5 | 明确非目标、零代码边界与 Q-1..Q-3 |

## 7. Review（调研，独立 pass）

> `[自查·单视角]`（RULE-4）：本文件完稿后独立复核。

- [x] 9 条外部来源均标 T1 / 日期 / 版本，URL 可回源（2026-12-08 访问）
- [x] 9 条本地锚点有文件与行号（以 `main@80fe833` 为准）
- [x] A/B/C 可比较；C 明确为非目标
- [x] “状态级回放而非 LLM 级回放”有本地障碍证据（L-2/L-3/L-7）
- [x] Q-1..Q-3 显式待定，未写成既定结论

## 8. P-336 补充调研：Q-1..Q-3 裁决（v0.3）

> **性质**：P-335 的补充调研批；零代码 / 零门禁 / 零新增依赖。主文档 §7 与本文件 §8 同源；本文件只保留裁决与证据出口。
> **状态**：Q-1..Q-3 已裁决；M4 实施（P-337）按本裁决执行。

### 8.1 结论

| Q | 裁决 | 一句话依据 |
|---|---|---|
| Q-1 | 入仓（纯文本/脱敏/小体量，单 case ≤ 50 KB、总量 ≤ 1 MB），复用 `tools/gate_replay/corpus/` | 仓内已有 P-281 corpus 先例；GitHub 容量上限远高于文本 case；VCR/pytest-regressions 证明脱敏后入仓是常规做法 |
| Q-2 | 三时钟分离：`replay_elapsed_ms` / `avoided_seconds` / `ci_billable_minutes` | pytest-benchmark/hyperfine 要求多轮与 warmup；GitHub 计费与 wall-clock 不同口径；Agentless 把成本单列 |
| Q-3 | 不新增 CLI，扩展 P-281 的 `researchclaw replay` | 现有 CLI + corpus + 测试已存在；SWE-bench/Inspect/promptfoo 均为单一 CLI 入口 |

### 8.2 本地新发现

| # | 事实 | 锚点 |
|---|---|---|
| L-10 | `replay_path` / `replay_corpus` 已实现；case = `architecture_spec.json + files/ + expected.json` | [replay.py L28](../../researchclaw/replay.py#L28)、[L151](../../researchclaw/replay.py#L151)、[L189](../../researchclaw/replay.py#L189) |
| L-11 | CLI 已有 `replay` 子命令与 5 个输出开关 | [cli.py L2211](../../researchclaw/cli.py#L2211)、[L2596](../../researchclaw/cli.py#L2596) |
| L-12 | 回放 corpus 已入仓 5 case，测试直接读取 | [tools/gate_replay/corpus](../../tools/gate_replay/corpus)、[test_gate_precision.py L10](../../tests/test_gate_precision.py#L10)、[L69](../../tests/test_gate_precision.py#L69) |
| L-13 | 现有 gates = syntax / entrypoint / contract / scoping / metric_scan | [replay.py L208](../../researchclaw/replay.py#L208) |
| L-14 | attempt 含 `started_at` / `ended_at`，可推导时长 | [attempt.py L93](../../researchclaw/runtime/attempt.py#L93) |
| L-15 | `repair_trace` / `attempt_ledger` 只有事件 `ts`，无轮级时长 | [repair_trace.py L76](../../researchclaw/pipeline/repair_trace.py#L76)、[attempt_ledger.py L49](../../researchclaw/pipeline/attempt_ledger.py#L49) |
| L-16 | `preflight.json` 只有单次 `at` 快照 | [stage10_preflight.py L306](../../researchclaw/pipeline/stage10_preflight.py#L306) |
| L-17 | run 产物/缓存已被 `.gitignore` 排除 | [.gitignore L18](../../.gitignore#L18)、[L57](../../.gitignore#L57)、[L60](../../.gitignore#L60) |

### 8.3 外部决策锚点

- **Q-1**：GitHub 大文件限制（50 MiB 警告 / 100 MiB 阻断 / 仓库 <1 GB 建议）；VCR.py `filter_sensitive_data`（脱敏后可入源码控制）；pytest-regressions 期望文件基线；DVC 大文件不入 Git；SWE-bench 数据集与 harness 分离。
- **Q-2**：pytest-benchmark（calibration / min / warmup / 多轮）；hyperfine（warmup / 统计 / 异常值）；GitHub Actions 计费分钟与 wall-clock 不同口径；Agentless 单独报平均成本。
- **Q-3**：SWE-bench `run_evaluation`、Inspect `inspect eval`、promptfoo `promptfoo eval` 均为单一 CLI；pytest-recording 用 `--record-mode` 在既有测试命令上切换 replay。

完整 11 条新增来源见 §8.8；层均为 T1，访问 2026-12-08。

### 8.4 裁决与回退点

| Q | 裁决 | 代价 / 风险 | 回退点 |
|---|---|---|---|
| Q-1 | A 入仓（小体量脱敏文本） | corpus 随修复器漂移；单 case > 50 KB 需裁剪或说明 | 单 case > 50 KB 或 corpus > 1 MB 先裁剪；单 case 超 50 MiB 或不可脱敏 → 外部 artifact + sha256 manifest |
| Q-2 | B 三时钟分离 | 报告字段变多 | 只保留 `replay_elapsed_ms` 与 `duration_source` |
| Q-3 | A 复用现有 CLI | flag 增长 | 保留 `replay_path` 库 API，CLI 退回只读 |

### 8.5 工具复用更新（Step 0）

| 候选 | 判定 | 理由 |
|---|---|---|
| `researchclaw replay`（P-281） | **复用** | 已有 CLI、case schema、corpus 与测试；新增入口会形成双真值源 |
| `tools/gate_replay/corpus/` | **复用** | 5 个已入仓 case；M4 只做向后兼容扩展 |
| `pytest-benchmark` | 排除（运行时不引入） | 采用其测量纪律（多轮 / warmup / median），不新增测试依赖 |
| `hyperfine` | 排除 | 外部 CLI，无法作为库内 runner；测量纪律已内化 |
| DVC / Git LFS | 当前不引入 | 当前 corpus 为文本小体量；超限时再按 §8.4 回退点接入 |
| `time.perf_counter` + `statistics` | **采用** | stdlib，足够实现 median/p95 与样本计数 |

### 8.6 A-1..A-8 细化

| ID | 细化 |
|---|---|
| A-1 | corpus 根 = `tools/gate_replay/corpus/`；`provenance_hash` = 规范化 case JSON + files map 的 sha256 |
| A-2 | 两次运行比较“归一化报告 digest”：剔除 `path`/`project`/`case` 绝对路径与全部 timing 字段（或改用相对 corpus 根路径） |
| A-3 | G-4：field-run 从 `attempts/stage-NN/attempt-*.json` 的 `started_at/ended_at` 取时长；合成 case 仅在 `timing.duration_source` 存在时计入，否则 `unmeasured` / `null`；同时报 replay median/p95、`sample_count`、`unmeasurable_count` |
| A-4 | 必须调用 `validate_stage10_candidate` 才能按 14 码分组；现有 5 gate 只是兼容层 |
| A-6 | runner 只读 case/可选 run 目录，输出到独立 `replay/` |
| A-8 | 报告含 `corpus_hash`、`schema_version`、`sample_count`、`unmeasurable_count` |

A-5 / A-7 不变。

### 8.7 未决项（四元块）

| ID | 判据 | 触发条件 | 当前倾向 | 证据等级 |
|---|---|---|---|---|
| OR-1 | replay 报告覆盖 14 个 preflight code | P-337 实施批启动 | 包装 `validate_stage10_candidate`，保留 5 gate 兼容层 | E1（[replay.py L208](../../researchclaw/replay.py#L208)） |
| OR-2 | 同一 corpus 跨修复器版本可比较 | 任何 Stage 10 修复代码变更 | 固定 `schema_version` + `issue_digest`，不跨版本比代码 | E1（[stage10_repair_transaction.py L36](../../researchclaw/pipeline/stage10_repair_transaction.py#L36)） |
| OR-3 | G-4 在共享 CI 可重复 | 报告 `avoided_seconds` 或 wall-clock | median + p95 + 样本数；不可测记 `unmeasurable` | E1（[attempt.py L93](../../researchclaw/runtime/attempt.py#L93)） |
| OR-4 | corpus `timing` 块的脱敏与可追溯可验证 | P-337 实施批启动 | 只允许 `duration_source` + `avoided_seconds`；无来源不填数 | E1（[attempt.py L93](../../researchclaw/runtime/attempt.py#L93)） |

### 8.8 新增来源（S-10..S-20）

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

### 8.9 Review（补充调研，独立 pass）

> `[自查·单视角]`（RULE-4）：§8 完稿后独立复核；P-335 的 §7 复核记录保持原样。

- [x] Q-1..Q-3 均有裁决、判据、代价与回退点
- [x] 11 条新增来源均标 T1 / 版本或访问日期，URL 已实际解析（2026-12-08）
- [x] 本地新发现 8 条有文件与行号，且基于 P-335 分支实际代码
- [x] A-1..A-8 只做落点/公式细化，A-5/A-7 未变
- [x] OR-1..OR-4 使用四元块，触发条件可机械识别
- [x] 零代码 / 零门禁 / 零新增依赖，未改 evidence 与数值契约

> 复核方式：完稿后重新读取 `replay.py` / `cli.py` / `attempt.py` / `.gitignore` 对应行并逐条比对（2026-12-08）；未使用自报形态替代锚点。

### 8.10 异构审查复核与修复（v0.3，2026-12-08）

> **审查者**：GLM-5.3-Flash（异构基座）；**实现者**：DeepSeek-V4.1-Flash；按 RULE-5 单向权限，审查只标记，修复由实现者执行。基线 `docs/p336-replay-decisions@8f422af`。

| ID | 复核结论 | 修复 |
|---|---|---|
| F-1（P2） | 成立：A-3 的 `avoided_seconds` 依赖 attempt 记录，但 corpus schema 无 attempts/timing 字段 | schema 增加可选 `timing`；field-run 从 attempts 取时长，合成 case 无 `timing` 即 `unmeasured`；新增 OR-4 |
| F-2（P3） | 成立：replay 报告含 `path`/`project` 绝对路径，仅剔除 timing 不足以保证跨机一致 | A-2 归一化同时剔除 `path`/`project`/`case` 绝对路径，或改相对路径 |
| F-3（P3） | 成立：P-335 的“单 case ≤ 50KB”上界在 P-336 丢失 | Q-1/A-1 恢复 50 KB/case + 1 MB 总量上界 |
| F-4（P3） | 部分成立：32.00%/$0.70 对应 arXiv v2 三阶段；v1 两阶段为 27.33%/$0.34；原文未标版本且称“简化管线” | §3 标注 v2 及三阶段，并列出 v1 读数 |
| F-5（P3） | 成立：堆叠 PR 合并路径需约束 | 不改文档；合并按 #160 → #161，合并后复核 #161 diff |

**证据等级**：F-1/F-2/F-3/F-5 为 E1；F-4 为 T1（arXiv v1/v2 摘要逐字比对，2026-12-08）。

## 9. P-337 实施落地（v1.0）

| 文件 | 落地 |
|---|---|
| `researchclaw/replay_metrics.py`（新增） | `preflight_gate`、`normalize_report`、`report_digest`、G-1..G-5、`baseline_view`、`compare_views`、`corpus_hash` |
| `researchclaw/replay.py`（修改） | 增加 preflight gate / metrics / timing / corpus_hash / baseline；legacy `ok` 保持 P-281 语义，新增 `preflight_ok`/`blocking_ok` |
| `researchclaw/cli.py`（修改） | `replay` 增加 `--metrics-output` / `--baseline` / `--repeat` / `--warmup`；无新子命令 |
| `tools/gate_replay/corpus/`（修改） | 新增 `preflight-declared-file`；`signature-drift` 增加 `expected_preflight_codes` |
| `tests/test_p337_replay_metrics.py`（新增） | 17 例（preflight 码、G-1..G-5、归一化、timing、baseline、只读边界、preflight 关闭、run-dir trace/attempts） |

**验收读数**：定向 17 passed；相关 79 passed；全量见 CHECKLIST §4（6 项本机既有环境失败不变）。

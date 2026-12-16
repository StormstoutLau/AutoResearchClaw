---
id: arc-eval-scenario-guardrails-RESEARCH
type: design
version: 1.2
status: verified
date: 2026-12-16
depends: [arc-stage10-repair-surface-guards-DESIGN, arc-identifiability-gates-and-forced-tooling-DESIGN]
upstream: arc-identifiability-gates-and-forced-tooling-DESIGN
---

# 调研：评测场景化护栏——告警阈值、标定区间、打分设计与退化指标

> **Feature**: arc-eval-scenario-guardrails（P-378 立项批，T3 / Layer-0；零代码 / 零门禁）
> **创建日期**: 2026-12-16
> **状态**: verified（Step 1-2 调研完成；机制设计草案见 [DESIGN.md](./DESIGN.md)）
> **修订**: v1.1（2026-12-16，P-379：按 P-378 异构审查订正 F-1/F-2/F-3/F-4/F-6/F-7/R-1 及 remove_frechet 告警列读数）；v1.2（2026-12-16，P-379：复审 R-2 区间端点语义对齐——闭区间、端点不共享、校准严于首个变点）
> **Spec 步骤**: Step 1-2（实施留后续 T1 批）

---

## 1. 调研目标

**核心问题**:

1. P-377 部署后 C 站 Stage 10 现场 run 首次 `DONE/pass`，但 `results.json` 中 8 个条件的 `precision / recall / f1` 全为 0、`n_pred=0`。这是实验数据本身无信号，还是评测侧（告警阈值规则、标定区间、打分设计）的机制性缺陷？
2. 不同评测场景（离线事件检测 / 序贯控制图 / 监督分数 / 聚合指标 / 领域阈值）是否应该共用一条 `median(score) + 2*std(score)` 告警阈值规则？如果不是，场景化评测应如何声明、模板化与校验？
3. 退化指标（全零、无预测、常量分数、死配置、标定污染等）应如何被机械识别并留证，而不依赖事后人工读 `results.json`？
4. 外部学术资料与社区工程案例在「变点检测/异常检测评测、控制图控制限与 ARL、标定区间防泄漏、评测陷阱」上提供了哪些可复用的锚点？

## 2. 调研方法

### 2.1 使用的工具

| 工具 | 用途 | 查询 / 对象 |
|------|------|------------|
| 仓内 Read / Grep / PowerShell | 本仓代码与 C 站现场产物取证（E1） | `spec/arc-identifiability-gates-and-forced-tooling/DESIGN.md`、[identifiability.py](../../researchclaw/pipeline/identifiability.py)、[shared.py](../../researchclaw/prompts/shared.py)、C 站现场 `~/arc-runs/p377-onsite-stage10/stage-10/` 全部产物（`experiment/results.json`、`config.py`、`data.py`、`methods.py`、`evaluate.py`、`gate_report.json`、`identifiability_report.json`、`stage_verdict.json`、`integration_probe.json`、`repair_trace.jsonl`） |
| 本地复现诊断脚本 | 在本地用同一 seed0 数据/评测代码复现 C 站指标全零（E1） | `diag_p377_scores.py` / `diag_p377_scores2.py` / `diag_p377_scores3.py`（临时目录，逐 monitor 打印分数 min/max/threshold/alarm 位置/唯一值数/变点前后值） |
| WebSearch | 学术与官方文档检索（摘要级） | arXiv 页面（1801.00718、1803.03639、2009.13807、2109.05257、0710.3742）、DOI 页面（Page 1954、Lucas & Saccucci 1990、Kaufman 2012）、NIST e-Handbook、ruptures 文档、Alibi Detect 文档、CRAN vignette、Grafana 工程博客 |
| MCP `mcp_stackexchange_search_questions` | 尝试社区问答检索 | stats.stackexchange：多查询返回 `total=0` / `quota_remaining=-1`（未取证，见 §2.4） |
| WebFetch（arXiv API） | 尝试验证 arXiv 元数据 | 末次返回 rate exceeded；本批**不声称** API 元数据，外部条目均按「WebSearch 命中页面（摘要级）」标注 |

> 说明：本轮外部取证全部为 **WebSearch 页面命中（摘要级）**；未逐条抓取论文/社区全文。内部 E1 诊断脚本在本地 seed0 复现，与 C 站 `results.json` 数值一致。

### 2.2 调研范围

- **时间范围**: 1954–2026（Page 1954 控制图原始文献至当前异常检测评测/工程实践）
- **领域**: 变点检测（offline CPD）评测与指标、时间序列异常检测评测缺陷、统计过程控制（CUSUM/EWMA 与 ARL）、数据泄漏与标定/评估分离、告警阈值工程实践
- **排除**: 与评测/告警阈值/标定无关的模型架构与训练方法；非英文来源

### 2.3 调研档位（S0 / S1 / S2）

- **档位**: **S2 探索型**（新失败模式 + 方法学选择 + 跨生态案例）
- **最小来源**: 外部 ≥5 条且 ≥1 条 T1；**实际**: 外部 14 条（T1 论文 8 篇 + 官方文档/开源项目 3 份 = 11 条 T1；T2/T3 工程案例 3 条）加内部 E1 现场与本地复现
- **豁免说明**（S1 必填）: 不适用（本批非 S1；E1 现场诊断与 S2 外部证据并存）

### 2.4 降级链

| 目标通道 | 实际走到 | 结果 |
|---------|---------|------|
| 社区问答（`mcp_stackexchange_search_questions`） | 对 stats 三个查询 | 返回 `total=0`、`quota_remaining=-1`（通道不可用，**未取证**）；改用官方文档、包 vignette、厂商工程博客作为工程案例来源，不伪造 Q&A 锚点 |
| 学术检索（`mcp_paper-search` / `mcp_scholar-mirror`） | 未调用；改用 WebSearch | 命中 arXiv 页面与 DOI 页面（摘要级）；未做系统综述式全量检索，未回抓全文 |
| 元数据解析（WebFetch arXiv API） | 末次尝试 | 返回 rate exceeded；**不声称** API 元数据，全部外部条目按页面命中（摘要级）标注（见 §5.1） |
| 通用检索（WebSearch） | 抓 arXiv / DOI / NIST / ruptures / Alibi Detect / CRAN / Grafana | 全部命中对应页面；社区限定站（stats.stackexchange）检索未返回结果页 |
| 本仓 / 本机（Grep / Read / PowerShell / 诊断脚本） | 直接读 C 站现场产物与本地 seed0 复现 | 全部内部锚点命中（E1 读数见 §3.1） |

### 2.5 标准工具复用检查（立项前置）

| 问题域 | 候选标准工具 | 接入成本 | 许可 / 离线约束 | 判定 |
|--------|-------------|---------|----------------|------|
| 离线变点检测与 precision/recall 评估 | `ruptures`（Python CPD 库，文档含 margin M 的 precision/recall） | 中 | BSD-2；**仓内 `pyproject.toml` 未声明该依赖**，且 Stage 10 生成的实验代码需在离线 probe 沙箱以 numpy 为基座运行，不能假定可安装新包 | 不接入运行时；**借鉴其 margin 匹配定义**写模板与校验（零新增依赖） |
| 统计控制图控制限 / ARL | `shewhartr`（CRAN，EWMA/CUSUM 记忆型控制图 vignette 含 λ-L-ARL0 表）、NIST/SEMATECH e-Handbook §6.3.2.3.1 | 低 | R 包不进入 Python 运行时；公式/查表可转为 numpy 实现；NIST 为公开官方文档 | **公式/表格复用**（模板内联 numpy 公式与查表），不引入 R |
| 异常/变点检测参考实现与校准说明 | `alibi-detect`（含 `cd_context_ecg` 校准示例、p-value 校准） | 中 | 需新增第三方依赖；违反本仓「零新增第三方依赖」约束 | 不接入运行时；作为方法论参考（校准与受控 FPR） |
| 告警阈值工程实践 | Prometheus/Grafana 告警与异常检测实践（系数变异/自适应阈值） | 低 | 外部 SaaS/服务，不适用于离线实验 | 仅作工程参考（阈值需按场景/尺度自适应） |
| 领域/物理阈值 | 文献/标准/物理常数 + `justification_ref`（复用 B-42 已有 `calibration_source=literature/constant_justified` 字段） | 低 | 已有 schema；只需设计校验/模板 | **组合复用（扩展 B-42 声明契约）** |
| 多条件评测与退化检测 | 仓内既有 Stage 10 评估生成/契约检查骨架 + [identifiability.py](../../researchclaw/pipeline/identifiability.py) 的声明校验器 | 低 | stdlib + 既有包，无新增依赖 | **组合复用（推荐）** |

- **自研理由**（判定为自研时必填）：上述标准库/工具分别解决「在给定分数上算指标」或「算控制图 ARL」的单点计算，但**不提供** ARC 侧需要的「场景声明 → 按族模板生成/校验评测 → 标定区间不变量 → 退化指标诊断」这一整条声明-评测对账链；该链条需要读 `architecture_spec.json`/蓝图声明、生成的 `evaluate.py` 与 `results.json` 并交叉核验，必须落在仓内既有声明校验骨架内，且不能用新增依赖换取。
- **未采用工具的证据**：`ruptures` / `alibi-detect` / `shewhartr` 均不在 [pyproject.toml](../../pyproject.toml) 依赖清单中，接入即违反零新增第三方依赖约束；且生成实验的离线 probe 环境只保证 numpy/标准库。`ruptures` 的 margin 定义与 `shewhartr`/NIST 的 ARL 表作为公开文档可被内联复刻，无需引入库本身。

## 3. 调研发现

### 3.1 前几轮现场与指标全零诊断落档（内部 E1）

#### 3.1.1 P-377 C 站现场 run 总表

> 现场位置：C 站 `seaviv`（`<C_STATION_HOST>`），部署树 `~/arc-p377-src`，run `~/arc-runs/p377-onsite-stage10`（复用 p374 Stage 09 计划，Stage 10 重跑；P-377 分支源码含 G-1/G-2 修复护栏）。

| 项 | 读数 | 说明 |
|---|---|---|
| Stage 10 结果 | **DONE**，耗时 6448.0 s，attempts 29 | 首次完成全门链并通过（历史最好） |
| gate 链 | alignment / metric_scan / smoke / probe / entrypoint / evidence 全 **pass** → identifiability **warn** → grant **pass** | `gate_report.json` 的 identifiability 条目：`status=warn`、`exit_class=unidentifiable`、`reason=identifiability_undeclared`；`identifiability_report.json`：`status=undeclared`、`codes=[]`、`issue_count=0`（C 站回源 `architecture_spec.json` 顶层仅 `['files','metric']`，无 `identifiability` 块；按 B-42 fail-closed 边界属 `undeclared` 不阻断；probe=pass 按 P-290 仅写 `integration_probe.json`） |
| P-375 截断防护 | **现场生效** | `repair_trace.jsonl`：`project_repair` / `ablation_repair` 在 `finish_reason=length` 截断时整包拒绝（accepted=[]、reason=truncated） |
| G-1 / G-2（P-377） | **本 run 未触发** | 无 `_probe_symbol_repair` 调用；block-edit 因 `block_syntax` 失败（未走到类内 anchor 与结构保全路径）；G-1/G-2 的验证由单测（11 passed）与相关回归（73 passed）承担 |
| `stage_verdict.tokens` | **48,338,503**（与 `stage-10/llm_calls.jsonl` 45 条合计 853,335 口径不一致） | 待核项（见 §3.1.7）；不影响本批设计结论 |
| `results.json` | 8 conditions × 3 seeds，`completed_runs=24`；全部 `precision=recall=f1=0`、`false_alarm=0`、`delay=5.0`（无匹配 fallback=tol）、`n_pred=0`、`n_true=2`、TP=0、FN=2；全部 8 个 condition 的 `frechet_drift_distance_error` 均有跨 seed 差异（每条件 3 个 seed 值互异；全局 0.0022–0.7979：frechet/remove_tau 0.0042–0.0096、CUSUM 0.7189–0.7979、tau/remove_frechet 0.3899–0.4348、hier 0.3979–0.4390、EWMA 0.0117–0.0162、euclid 0.0022–0.0072）；其余指标在 24 run 间恒定 | 指标全零，见 §3.1.2–§3.1.6 根因诊断 |

#### 3.1.2 指标全零根因一：统一阈值规则（`median + 2σ`）与分数形态不匹配

C 站现场 `experiment/evaluate.py` 的 `evaluate_detection`（L237-242）对**所有** monitor 使用同一条告警阈值规则：`threshold = median(score) + 2 * std(score)`（整条序列统计，包含 test 段），再把 `score > threshold` 的位置当告警。逐 monitor 实测（本地 seed0 复现，与 C 站 `results.json` 一致）：

| monitor / condition | score 范围（min–max） | 阈值（median+2σ） | test 段最大 | alarm 分布 | test 告警数 |
|---|---|---|---|---|---|
| `tau_kl_coarse_screening` | 7.564–18.59 | 17.95 | 17.00 | alarm_all=32，位于 idx 8–39（连续 32 点平台 18.59，均在 cal 段） | 0 |
| `hierarchical_drift_monitor` | 8.157–19.23 | 18.74 | 17.76 | test max < 阈值 | 0 |
| `frechet_adjoint_detector` | 0.5041–0.7581 | 0.8184 | 0.7581 | 0（阈值 > 全序列 max） | 0 |
| `euclidean_embedding` | 0.4302–0.6359 | 0.6959 | 0.6359 | 0（阈值 > 全序列 max） | 0 |
| `CUSUM` | 0–56.68 | 61.45 | 56.68 | 0（单调累计到末尾 idx 511 仍未过阈值） | 0 |
| `EWMA` | 0.00535–0.4144 | 0.4327 | 0.4144 | 0（平滑最大在 idx 347，仍未过阈值） | 0 |
| `remove_tau_kl_coarse` | 与 frechet 相同 | 同 frechet | 同 frechet | 0 | 0 |
| `remove_frechet_adjoint` | 与 tau-KL 相同 | 同 tau-KL | 同 tau-KL | alarm_all=32（同 tau-KL，位于 idx 8–39） | 0 |

- **口径注**：表中 `alarm_all` 为 `score > threshold` 的全序列计数（诊断口径，未叠加 evaluate 的 `& test`）；`evaluate_detection`（L242）实际按 `(score > threshold) & test` 过滤，故 cal 段（idx 8–39）告警被滤除，test 告警仍为 0。
- **共同结果**：8 个 monitor 的 test 段告警数全部为 0 ⇒ `n_pred=0` ⇒ `precision=recall=f1=0`，`false_alarm=0`，`delay=5.0`（evaluate.py L269-275 无匹配时 fallback 为 `tolerance`）。
- **直接机制缺陷**：`median + 2σ` 隐含「分数近似对称、单峰、同分布（i.i.d.）、有足够尾部」的假设。对**有界窄分布**（KL/Fréchet/Euclid 值域很窄，`median+2σ` 可超过全序列 max）、**单调累计**（CUSUM 到末尾才接近峰值）、**重叠窗口涂抹**（平台分数使标准差被平台拉大）都不成立。阈值把「异常」判为「正常」，缺陷是系统性的，不是随机种子偶发。

#### 3.1.3 指标全零根因二：标定区间污染（`cal_mask` 含变点后区间）

- 现场 `data.py` 的 `_derive_changepoints` 按 `changepoint_interval=128`、`n=512` 生成真值变点 `[128, 256, 384]`（共 3 个）。
- 但 `_true_lnn_sequence` 用固定比例 `calibration_fraction=0.3` 切 `n_calib=int(512*0.3)=153`，即 `cal_mask=[0..152]`——**包含了 cp=128 之后的 regime1 前 25 个点**；标定段并非「纯 pre-change」。
- 评估侧 `test_mask=[153..511]`，其中真值只剩 `[256, 384]`（cp=128 落在评估区之前）；`n_true=2`。
- **后果**：标定段被变点后数据污染，基于标定段的统计量/阈值混杂了两种 regime；同时真值计数与标定区间没有从同一份 `ground_truth` 派生，`calibration_split` 与真值变点的一致性没有任何检查。B-42 的 `identifiability.implementation.calibration_split` 校验（[identifiability.py](../../researchclaw/pipeline/identifiability.py) L285-303）只查「cal 与 eval 是否相交 / `disjoint` 是否为 true」，**不查校准区间是否包含已声明变点**；且本 run 根本没有产出 `identifiability` 块（`undeclared`），该校验未运行。

#### 3.1.4 指标全零根因三：打分设计（窗口涂抹 / 单调累计 / 平滑）与事件提取错位

- **窗口涂抹**：window-based monitors 用 `score[start:end] = max(...)` 把每个窗口的统计量抹满整个窗口（如 window=32/64、stride=8/16），分数呈分段常数平台，唯一值数极少（tau 39 个、frechet 16 个、hier 42 个、euclid 16 个）。变点处**没有显著尖峰**，窗口越过边界后反而包含两侧混合数据：
  - tau：cp256 前后 `12.12 → 13.87`（小幅上升），cp384 前后 `12.71 → 10.30`（下降）；
  - frechet：cp256 `.718 → .753`（几乎持平），cp384 `.690 → .648`（下降）。
- **单调累计**：CUSUM 分数单调累计到末尾 idx 511（max=56.68），没有「报警后重置」，用全局阈值把整个累计轨迹当作一次事件，完全失去 first-crossing 语义。
- **平滑滞后**：EWMA 分数平滑，最大值出现在 idx 347（与 384 有偏移），且没有按控制限/ARL 设计阈值。
- **真值匹配**：`evaluate_detection` 先由 `_alarm_to_changepoints`（L82-103）把 `alarm` 连续段按 `argmax` 折叠为单点（平台段取段首），再经 `_match_changepoints`（L106-130）做 `|pred - truth| <= tol`（tol=5）贪心一对一匹配；没有区分「事件检测」场景需要的峰值提取 / first-crossing / 窗口边界归并；`monitor.detect()` 从未被 `evaluate_monitor` 调用，各 monitor 自己实现的检测逻辑（阈值/窗口）与评测侧完全脱节。

#### 3.1.5 指标全零根因四：配置阈值死代码与重复 helper

- 现场 `config.py` 含各 monitor 自有阈值：`tau_kl_threshold=0.01`、`frechet_threshold=0.05`、`hierarchical_coarse_threshold=0.02`、`hierarchical_fine_threshold=0.08`、`ewma_threshold=3.0`、`cusum_k=0.5`、`cusum_h=4.0`、`changepoint_tolerance=5` 等；但 `evaluate_detection` **一个都没有读取**，仍用统一 `median+2σ`（死配置）。同时这些阈值没有声明 `calibration_source`（`calibrated / literature / constant_justified`）与 `justification_ref`，也没有对应的 `calibration_split` 声明（因为 `identifiability` 块缺失）。
- 现场 `evaluate.py` L19-73 与 `methods.py` L130-180 **重复定义** `build_monitor_inputs`（同名函数两份实现），且**已经实质漂移**：evaluate.py 版多出 `changepoints` 为空时由 `regime_labels` diff 回退的分支（evaluate.py L61-62），methods.py 版无该分支；后续只改一处会导致评测输入与 monitor 输入不一致，可观测性上也无检查。
- `config.py` 的 `metric_name="hierarchical_drift_detection_f1"` / `metric_tolerance=0.03` 等字段与生成入口的主指标 token 存在口径不齐的观察项（现场 `main.py` 把 primary 设为 `precision`，`evaluate.py` 输出多个指标）。

#### 3.1.6 数据漂移强度与本地复现

- 数据本身**漂移信号强**，并非「无异常可检」：`noise_std=0.05`、`drift_magnitude=0.8`、`volatility_regime_shift=0.3`；用数据本身测量的规范化变化幅度 `||Δmean|| / avg_std` 在 cp128=7.340（var_ratio 0.334）、cp256=3.482（0.380）、cp384=4.394（1.192）；cal(0..127) vs late(330..479) 的效应量 1.382。
- 本地用同 seed0 生成同一数据与 8 个 monitor 分数复现，读数与 C 站 `results.json` 一致（precision/recall/f1=0、n_pred=0、n_true=2）；确认是**评测侧机制缺陷**而非 C 站环境或模型训练偶发。

#### 3.1.7 观测项：`stage_verdict.tokens` 口径不一致

- `stage_verdict.json` 记 `tokens=48,338,503`；而 `stage-10/llm_calls.jsonl` 45 条记录（按 `ts >= 2026-12-16T09:28:00` 过滤；run 根 `llm_calls.jsonl` 含历史副本共 1077 行）合计 853,335。差异约 56 倍，原因待核（可能是累计计数/多层重复计入/字段单位不同），本批仅登记为观察项，不进入设计判据。

### 3.2 场景化框架（需求侧的初步分析结论）

> 上一轮深入分析的结论落档，作为本 feature 的「需求侧输入」；不是已实施规范，具体 schema/模板在 [DESIGN.md](./DESIGN.md) 中定稿为草案。

#### 3.2.1 评测场景的四个维度

| 维度 | 取值（示例） | 对评测的影响 |
|---|---|---|
| 任务输出类型 | 离线事件检测 / 聚合指标 / 序贯控制图 / 监督分数 / 物理-领域阈值 | 决定是否需要「告警阈值」以及阈值如何导出 |
| 分数统计性质 | 有界窄分布（KL/Fréchet/Euclid）/ 非负有界 / 重尾 / 单调累计（CUSUM）/ 平滑（EWMA）/ 重叠窗口平台 | 决定 `median+2σ` 是否成立；决定事件提取（峰值 / first-crossing / 平台归并） |
| 标定条件 | 有纯 pre-change 校准 / 校准段含变点（污染）/ 无标签仅负控 / 有标签验证集 / 文献或物理常数 | 决定阈值来源（`calibrated` / `literature` / `constant_justified`）与是否需要滚动校准 |
| 真值/容差语义 | onset / peak / level；tolerance；min_observable_effect；ambiguity_rule | 决定匹配规则与容差尺度（与 B-42 `detection_target` / `tolerance` 对齐） |

#### 3.2.2 场景族 A–F 与适用/禁用模板

| 族 | 名称 | 典型对象 | 推荐评测模板 | 明确禁用 |
|---|---|---|---|---|
| A | 离线事件检测（有纯校准） | 现场 `tau_kl` / `frechet` / `hier` / `euclid` 这类变点分数 | 在**校准段（纯 pre-change）**派生空分布阈值（如 `1-α` 分位或校准最大值 + margin），事件提取（峰值/首次超阈/窗口边界归并）+ 容差匹配；报告 P/R/F1、delay、n_pred/n_true | 全序列 `median+2σ`；在 test 上调阈值 |
| B | 无纯校准 / 非平稳 | 现场 `cal_mask=[0..152]` 含 cp128 的污染情形；无标签真实流 | 先声明 `calibration_condition=contaminated/none`；改用滚动/自适应校准或离线「仅负控 + 效应量」；不得伪装成有标定的 A 族告警阈值；未声明污染时评测结论无效 | 把被污染校准段当纯校准；继续用 `median+2σ` |
| C | 序贯控制图 | CUSUM / EWMA（现场 `CUSUM` / `EWMA`） | 由目标 `ARL0` 反推控制限（如给定 `k`/`λ` 用 ARL 表/公式选 `h` 或 `L`）；报警后重置并取 first-crossing；按流计误报率/ARL0 与延迟 ARL1 | 全局固定阈值；不重置的累计分数当一次性事件；把累计分数当 i.i.d. 做 `median+2σ` |
| D | 监督分数（有标签验证集） | 分类器/评分模型输出的异常分数 | 验证集上按目标 FPR（或 precision 目标）选阈值；报告 ROC-AUC / AP / TPR@FPR；阈值只在验证集选 | 在测试集上选阈值；`median+2σ` 代替 ROC/PR 分析 |
| E | 聚合指标（无逐点告警语义） | 均值/误差/准确率等聚合结果 | 不做 alarm 阈值；报告统计检验 / 置信区间 / 效应量（配对检验、bootstrap CI 等）；仅当有明确通过线时声明阈值来源 | 硬套告警阈值与「事件检测」指标 |
| F | 物理/领域阈值 | 文献常数、物理极限、标准限值 | `calibration_source=literature` 或 `constant_justified` + `justification_ref`；阈值不随 run 调参；报告相对阈值的效应量 | 无 `justification_ref` 的拍脑袋常数；把领域阈值当「校准得到的阈值」 |

#### 3.2.3 共同不变量（任何场景族都必须满足）

1. **标定与评估分离、无泄漏**：`calibration_split` 的 calibration 与 evaluation 不相交（闭区间 `[start, end]` 且端点不共享 `calibration[1] < evaluation[0]`）；标定/阈值/事件提取参数不得使用 evaluation 段或未来信息（对齐 Kaufman 2012 的 learn-predict separation / no-time-machine）。
2. **校准不含已声明变点（及其后数据）**：在 A 族（纯校准）下，calibration 闭区间不得包含任何已声明变点（含端点）及其后的点；若包含则必须显式降级为 B 族并声明污染。
3. **避开 warm-up / 窗口边缘**：窗口类分数的事件评估需排除暖机段、跨变点边界的窗口涂抹影响（或将平台/边界策略显式声明）。
4. **阈值跨条件/seed 共享或按条件声明**：阈值来源、计算方式与作用范围（per-condition / shared）必须声明；禁止只在某个 test seed 上调阈值。
5. **负控验 FPR、正控验 power**：负控（无变点/稳态段）检查误报率/ARL0；正控（注入已知变点）检查检出率/延迟；两者都在声明中给出对照条件。
6. **事件提取匹配 `detection_target` 与 `tolerance`**：onset / peak / level 与 tolerance 语义一致；容差与 `min_observable_effect` 尺度相称（与 B-42 `identifiability_tolerance_scale_mismatch` 一致）。
7. **退化指标检测**：输出 `n_true` / `n_pred` / 每条件有效事件数 / 唯一分数数 / 阈值来源是否被实际使用 / 标定区间是否含变点；出现全零/无预测/常量分数/死配置/标定污染时必须显形（不能静默产出 `0.0` 的 F1）。

#### 3.2.4 为什么不能把 `median+2σ` 换成统一分位

- 换成分位数（如全序列 95% 分位）在 A 族且分数近似平稳时看起来可行，但在：
  - **B 族**（校准污染/非平稳）：分位仍被污染分布扭曲；
  - **C 族**（CUSUM/EWMA）：累计/平滑分数不满足 i.i.d.，分位阈值会随序列长度漂移，且无 ARL 语义；
  - **平台/小样本**：唯一分数值只有十几到几十个，分位可能落在平台上，告警边界不稳定；
  - **单调累计**：分位只会给出「时间上的百分比位置」，不是阈值；
  - **零预测退化**：全序列分位仍可能被平台/单调形态骗过。
- 因此必须**按场景族选择模板** + **声明先行** + **共同不变量机械校验**，而不是把一条公式换成另一条公式。

### 3.3 外部学术资料与社区案例

> 全部为 **WebSearch 命中页面（摘要级）**；元数据验证见 §5.1。外部结论只作设计输入与反例发现，不直接作为门禁判据。

#### 3.3.1 T1 一手论文

| # | 来源 | ID / 年份 | 关键结论（摘要级） | 与本 feature 的相关性 |
|---|---|---|---|---|
| S-1 | Truong, Oudre, Vayatis, **Selective review of offline change point detection methods** | arXiv:1801.00718；Signal Processing 2020 | 系统综述离线 CPD 的成本/搜索/约束；讨论评测与校准（含 margin M 匹配与 F1 口径） | A 族离线事件检测模板的权威锚点：窗口/分段方法需按成本与约束选择；匹配需带 margin |
| S-2 | Tatbul, Lee, Zdonik, Alam, Gottschlich, **Precision and Recall for Time Series** | arXiv:1803.03639；NeurIPS 2018 | 时间序列异常检测需要 range-based P/R（容差、部分重叠、位置、基数敏感度、领域权重） | 事件检测不能只做点级精确匹配；容差/tolerance 与延迟/基数需在模板中显式化 |
| S-3 | Wu, Keogh, **Current Time Series Anomaly Detection Benchmarks are Flawed and are Creating the Illusion of Progress** | arXiv:2009.13807（v4）；ICDE 2022 | 指出现有 TSA 基准四类缺陷：triviality、unrealistic density、mislabeled、run-to-failure；指标与数据构造会制造进步假象 | 退化指标/基准缺陷的直接锚点：全零/无预测/常量分数与「看似跑通」都需显形；数据集与真值构造要声明 |
| S-4 | Kim, Choi, Choi, Lee, **Towards a Rigorous Evaluation of Time-series Anomaly Detection** | arXiv:2109.05257（v2）；AAAI 2022 | point adjustment 会高估性能，随机分数可看似 SOTA；提出 PA%K 与 baseline 对照 | 评测协议本身可制造虚假结果；模板必须带负控/随机基线对照与声明，避免「看似 SOTA/看似全零」 |
| S-5 | Page, **Continuous Inspection Schemes** | Biometrika 41(1/2):100-115, 1954；DOI:10.1093/biomet/41.1-2.100 | CUSUM 控制图原始文献；连续检验方案与平均运行长度（ARL）思想 | C 族序贯控制图的根锚点：控制限与 ARL 语义，不能用全局分位代替 |
| S-6 | Lucas, Saccucci, **Exponentially Weighted Moving Average Control Schemes: Properties and Enhancements** | Technometrics 32(1):1-12, 1990；DOI:10.1080/00401706.1990.10484583 | EWMA 控制图性质与增强（参数选择、ARL 特性、稳态/初始状态） | C 族 EWMA 模板依据：λ/L 参数与 ARL 的对应关系；不能把平滑分数当 i.i.d. 定阈 |
| S-7 | Adams, MacKay, **Bayesian Online Changepoint Detection** | arXiv:0710.3742；2007 | 在线变点检测的贝叶斯递推与 run-length 视角；带概率性/校准语义 | 场景 B（无纯校准/在线）与 A 族校准思路的参考；强调在线更新与不确定性 |
| S-8 | Kaufman, Rosset, Perlich, Stitelman, **Leakage in Data Mining: Formulation, Detection, and Avoidance** | ACM TKDD 6(4), Article 15, 2012；DOI:10.1145/2382577.2382579 | 形式化数据挖掘中的泄漏；提出 learn-predict separation 与 no-time-machine 原则 | E-3 标定/评估分离不变量的直接依据：阈值/标定不得使用未来或评估段信息 |

#### 3.3.2 T1 官方文档 / 开源实践

| # | 来源 | URL | 关键结论（摘要级） | 相关性 |
|---|---|---|---|---|
| S-9 | NIST/SEMATECH e-Handbook of Statistical Methods §6.3.2.3.1 **Cusum Average Run Length** | https://www.itl.nist.gov/div898/handbook/pmc/section3/pmc3231.htm | 给定 h 与 k 计算 CUSUM 的 ARL；按目标 ARL0 / ARL1 选择参数 | C 族 CUSUM 控制限/ARL 联立的官方公式与表格来源 |
| S-10 | ruptures 官方文档 **Precision and recall** | https://centre-borelli.github.io/ruptures-docs/user-guide/metrics/precisionrecall/ | 使用 margin M 定义变点检测的 TP / precision / recall 匹配（预测点与真值距离 ≤ M 记 TP） | A 族事件匹配与容差（tolerance ↔ margin）定义参考；避免自造不一致口径 |
| S-11 | Alibi Detect 官方文档 **cd_context_ecg（Change point detection with calibrated detectors）** | https://docs.seldon.ai/alibi-detect/cd/examples/cd_context_ecg | 展示「well-calibrated detector」与受控 FPR 的用法：校准给出 p-value/阈值，使其在零假设下误报可控 | 校准阈值与受控 FPR 的实践锚点（A/B 族阈值来源） |

#### 3.3.3 T2 / T3 社区与工程案例

| # | 来源 | URL | 层级 / 日期 | 关键结论（摘要级） | 相关性 |
|---|---|---|---|---|---|
| S-12 | shewhartr（CRAN）vignette **Memory-based charts: EWMA and CUSUM** | https://www.stats.bris.ac.uk/R/web/packages/shewhartr/vignettes/memory-based-charts.html | T2（包官方 vignette）；检索 2026-12-16 | 给出 λ-L-ARL0 对照表（如 λ=0.10、L=2.70 时 ARL0≈370），说明 EWMA/CUSUM 控制限需按目标 ARL0 选择 | C 族模板可直接内联的 ARL 对照；工程化查表先例 |
| S-13 | Grafana Labs blog **How to use Prometheus to efficiently detect anomalies at scale** | https://grafana.com/blog/how-to-use-prometheus-to-efficiently-detect-anomalies-at-scale/ | T2（厂商工程博客）；检索 2026-12-16 | 指出固定阈值在大规模指标上易失效，建议系数变异（coefficient of variation）/自适应阈值等按序列形态选择检测方式 | 「阈值不应一刀切」的工程侧证据；支持按场景/分数性质选模板 |
| S-14 | RegimeChange（CRAN）reference manual | https://www.stats.bris.ac.uk/R/web/packages/RegimeChange/refman/RegimeChange.html | T3（包参考手册）；检索 2026-12-16 | 提供变点/regime 检测与评估接口（含 F1/recall 与 tolerance=5 一类容差口径） | 容差匹配参数的生态先例；仅作旁证，不作最佳实践唯一依据 |

#### 3.3.4 社区检索降级说明

- 尝试 `mcp_stackexchange_search_questions`（stats.stackexchange 多查询）返回 `total=0`、`quota_remaining=-1`，未取得 Q&A 条目；WebSearch 限定 `stats.stackexchange.com` 亦未返回结果页。本批**不使用**任何未取证的社区问答作论据；工程案例由 S-12..S-14 与 S-9..S-11 官方/包文档承担。

### 3.4 机制与仓内锚点

| 锚点 | 现状 | 与本 feature 的关系 |
|---|---|---|
| 现场 `experiment/evaluate.py` L237-242 | 统一 `median(score)+2*std(score)` 阈值；L269-275 无匹配 fallback `delay=tolerance` | 需要场景化阈值规则与事件提取 |
| 现场 `experiment/evaluate.py` L19-73 / `methods.py` L130-180 | 重复定义 `build_monitor_inputs` | 评测 helper 单一来源/漂移检测 |
| 现场 `experiment/data.py` `_derive_changepoints` / `_true_lnn_sequence` | `changepoints=[128,256,384]`；`cal_mask=[0..152]`（固定 30% 比例） | 标定区间与真值变点脱耦，产生污染 |
| 现场 `experiment/config.py` | 各 monitor 阈值（`tau_kl_threshold` 等）未被 evaluate 使用 | 死配置；阈值来源未声明 |
| 现场 `experiment/methods.py` | 窗口涂抹 `score[start:end]=max(...)`；`detect()` 未被 evaluate 调用 | 打分设计/事件提取错位 |
| 现场 `architecture_spec.json` | 顶层仅 `['files','metric']`，无 `identifiability` 块；U-3 报 `identifiability_undeclared`（warn） | 生成侧尚未产出声明；新声明契约必须沿用 fail-closed 边界（缺失 warn、有则校验） |
| [researchclaw/pipeline/identifiability.py](../../researchclaw/pipeline/identifiability.py) L256-303 | `thresholds[].calibration_source`（`calibrated/literature/constant_justified` + `justification_ref`）、`calibration_split{calibration,evaluation,disjoint}` 已有校验 | E-1 场景声明契约直接复用的字段与出口 |
| [researchclaw/prompts/shared.py](../../researchclaw/prompts/shared.py) L973-993 | `architecture_planning` 第 13 条要求产出 `identifiability` 块（含 thresholds / calibration_split / hyperparams） | E-5 生成侧不仅是新增 `evaluation_scenario` 的要求，也要保证声明实际落盘 |
| [spec/arc-identifiability-gates-and-forced-tooling/DESIGN.md](../arc-identifiability-gates-and-forced-tooling/DESIGN.md) §4.5 | 声明产出方三级 D/L/X（确定性 / 模型填+交叉验证 / 禁止结论位） | E-1 字段必须按 D/L/X 分级，结论位不得由 LLM 填 |
| [spec/arc-stage10-repair-surface-guards/DESIGN.md](../arc-stage10-repair-surface-guards/DESIGN.md) §3 | G-1..G-5 修复护栏设计 | 相邻批；本 feature 不与其重叠（本批针对评测/声明/退化指标，不改修复路径） |

### 3.5 发现的空白

1. 现场 run 首次 `DONE/pass`，但**评测层缺少对「无预测/全零/常量分数/阈值未使用/标定污染」的机械诊断**：`metric_scan` 门只检查指标定义/输出存在，未检查指标是否退化；`identifiability` 门因 `undeclared` 只 warn，且即使有声明也不查 calibration 是否含已声明变点。
2. 现有 B-42 声明字段（`thresholds[].calibration_source` / `calibration_split` / `tolerance` / `detection_target`）**没有与场景族绑定**：`calibrated` 对 CUSUM/EWMA（需要 ARL）或聚合指标（不需要告警阈值）没有可操作模板，生成器只能退回 `median+2σ`。
3. 外部评测文献（S-1..S-8）已覆盖范围基匹配、评测协议陷阱、控制图 ARL、防泄漏，但仓内/现场评测代码没有把这些约束转成可机械校验的声明模板与退化诊断。

## 4. 综合分析

### 4.1 关键发现总结

1. **指标全零是评测侧机制缺陷，不是实验数据无信号**：数据漂移强（`||Δmean||/avg_std` 3.5–7.3）；8 个 monitor 全部因统一 `median+2σ` 阈值 + 标定污染 + 窗口涂抹/单调累计打分导致 test 段零告警（`n_pred=0`、`n_true=2`、TP=0、FN=2、`delay=tolerance`）。[置信度: ★★★★★，E1 现场 + 本地 seed0 复现]
2. **「一刀切」的根因是把不同统计性质的分数送进同一条阈值公式**：有界窄分布（阈值超过 max）、重叠窗口平台（标准差被平台拉大）、单调累计（CUSUM 无重置）、平滑（EWMA 滞后）都不满足 `median+2σ` 的 i.i.d./对称假设；外部文献同样指向按场景/分数性质选择控制限或校准方式（S-2、S-5、S-6、S-9、S-11、S-13）。[置信度: ★★★★★，E1 + 外部 T1/T2]
3. **标定区间污染是独立缺陷**：`cal_mask=[0..152]` 包含 cp=128 之后的 regime1；B-42 现有校验只看区间相交/`disjoint`，不看「校准是否含已声明变点」，且现场 `identifiability` 未产出（`undeclared`）。防泄漏原则（S-8 Kaufman 2012）要求标定与评估严格分离且标定不含变点。[置信度: ★★★★★，E1 + T1]
4. **退化指标必须成为一等评测产物**：现场出现 `precision=recall=f1=0`、`n_pred=0`、唯一分数值 16–42 个、config 阈值全未使用、重复 `build_monitor_inputs` 等退化形态，却在 gate 层全 pass；外部基准缺陷研究（S-3、S-4）表明「跑通但方法失效」会被误读为进步或结论。[置信度: ★★★★☆，E1 + 外部 T1]
5. **声明先行是共同前提**：B-42 的 `identifiability` 声明块在生成侧已经 prompt 要求，但现场 `architecture_spec.json` 顶层仍只有 `['files','metric']`（P-377 现场实测 `identifiability_undeclared`）；因此新场景声明契约必须沿用「缺失 warn、有则按族校验」的 fail-closed 边界，不能立即 fail 掉每条 run。[置信度: ★★★★★，E1 现场 + B-42 设计]
6. **外部工具可借鉴但不应引入依赖**：`ruptures`、`alibi-detect`、`shewhartr` 均有可复用的公式/口径（margin 匹配、校准 FPR、ARL 表），但不在本仓依赖清单且生成实验需离线运行；应内联 numpy 公式/查表与声明模板，不新增第三方依赖。[置信度: ★★★★☆，工具清单核对 + 公开文档摘要]

### 4.2 技术 landscape

| 方案 | 做法 | 局限 |
|---|---|---|
| 统一 `median+2σ` 全局阈值（现场现状） | 对所有 monitor 用全序列中位数+2 倍标准差 | 有界/平台/单调/平滑分数失效；阈值常高于 max；标定污染无感 |
| 统一分位阈值（如 95% 分位） | 用全序列分位替代均值方差 | 非平稳/污染/单调累计/小样本平台仍失效；对 CUSUM/EWMA 无 ARL 语义 |
| 场景化声明 + 按族模板（本设计） | 声明场景族/分数语义/标定条件/阈值来源；按族选阈值与事件提取；不变量校验 | 需要生成侧产出声明；模板覆盖面需随场景演进；声明缺失时只能 warn |
| 直接引入 `ruptures` / `alibi-detect` / `shewhartr` | 用成熟库算指标/校准/ARL | 新增第三方依赖违反约束；生成实验离线 probe 不能假定可安装；仍需 ARC 侧声明与对账 |
| 仅事后人工读 `results.json` | 人工发现全零再改 | 不可机械核验、不可复现、不可审计；现场已出现 gate 全 pass 但指标全零 |

### 4.3 研究空白

- **本仓可填补缺口**：把「评测场景」提升为与 B-42 `identifiability` 同级的声明契约（场景族 + 分数语义 + 标定条件 + 阈值策略 + 事件提取），为 A–F 六族给出可执行的 numpy 评测模板与共同不变量校验；把退化指标诊断（n_true/n_pred/唯一分数数/死配置/标定污染/重复 helper）作为评测报告与护栏产物；在生成侧补 `evaluation_scenario` 要求与模板提示。

## 5. 幻觉抑制审查（Step 2 Review）

### 5.1 文献验证

| 引用 | ID / URL | 验证方式 | 状态 |
|---|---|---|---|
| Truong et al. 离线 CPD 综述 | arXiv:1801.00718 | WebSearch 命中 arXiv 页面（标题/主题：Selective review of offline change point detection methods；摘要级） | ✅ 已验证（摘要级） |
| Tatbul et al. Precision and Recall for Time Series | arXiv:1803.03639 | WebSearch 命中 arXiv 页面（NeurIPS 2018；range-based P/R；摘要级） | ✅ 已验证（摘要级） |
| Wu & Keogh 基准缺陷 | arXiv:2009.13807v4 | WebSearch 命中 arXiv 页面（ICDE 2022；四类 flaws；摘要级） | ✅ 已验证（摘要级） |
| Kim et al. 评测严谨性 | arXiv:2109.05257v2 | WebSearch 命中 arXiv 页面（AAAI 2022；point adjustment 高估；摘要级） | ✅ 已验证（摘要级） |
| Page 1954 Continuous Inspection Schemes | DOI:10.1093/biomet/41.1-2.100 | WebSearch 命中 DOI/期刊页面（Biometrika 41:100-115；摘要级） | ✅ 已验证（摘要级） |
| Lucas & Saccucci 1990 EWMA | DOI:10.1080/00401706.1990.10484583 | WebSearch 命中 DOI/期刊页面（Technometrics 32(1):1-12；摘要级） | ✅ 已验证（摘要级） |
| Adams & MacKay 2007 | arXiv:0710.3742 | WebSearch 命中 arXiv 页面（Bayesian Online Changepoint Detection；摘要级） | ✅ 已验证（摘要级） |
| Kaufman et al. 2012 Leakage | DOI:10.1145/2382577.2382579 | WebSearch 命中 ACM DOI 页面（TKDD 6(4) Art.15；摘要级） | ✅ 已验证（摘要级） |
| NIST e-Handbook Cusum ARL | https://www.itl.nist.gov/div898/handbook/pmc/section3/pmc3231.htm | WebSearch 命中 NIST 官方页面（§6.3.2.3.1；摘要级） | ✅ 已验证（摘要级） |
| ruptures Precision and recall | https://centre-borelli.github.io/ruptures-docs/user-guide/metrics/precisionrecall/ | WebSearch 命中项目官方文档（margin M 匹配；摘要级） | ✅ 已验证（摘要级） |
| Alibi Detect cd_context_ecg | https://docs.seldon.ai/alibi-detect/cd/examples/cd_context_ecg | WebSearch 命中官方文档（校准/受控 FPR；摘要级） | ✅ 已验证（摘要级） |
| shewhartr vignette | https://www.stats.bris.ac.uk/R/web/packages/shewhartr/vignettes/memory-based-charts.html | WebSearch 命中 CRAN vignette（λ/L/ARL0 表；摘要级） | ✅ 已验证（摘要级） |
| Grafana Labs Prometheus 异常检测 | https://grafana.com/blog/how-to-use-prometheus-to-efficiently-detect-anomalies-at-scale/ | WebSearch 命中厂商工程博客（系数变异/自适应阈值；摘要级） | ✅ 已验证（摘要级） |
| RegimeChange 手册 | https://www.stats.bris.ac.uk/R/web/packages/RegimeChange/refman/RegimeChange.html | WebSearch 命中 CRAN reference（F1/recall tolerance=5；摘要级） | ✅ 已验证（摘要级） |

> 注：本批尝试 WebFetch arXiv API 做元数据二次核验时返回 rate exceeded；故全部外部条目统一按「WebSearch 页面命中，摘要级」标注，未声称逐条全文回抓。所有外部文献结论只用于设计输入与反例发现；不用于门禁判据。

### 5.2 技术声明验证

| 声明 | 来源 | 验证状态 |
|---|---|---|
| 8 个 condition 的 test 段告警全为 0，`n_pred=0`、`n_true=2`、TP=0、FN=2、`delay=5.0` | C 站现场 `experiment/results.json` + 本地 seed0 复现脚本 | ✅ E1 |
| `median+2σ` 阈值高于/接近各 monitor 的 max，导致全零告警 | 本地诊断脚本逐 monitor 打印（§3.1.2 表） | ✅ E1 |
| `cal_mask=[0..152]` 含 cp128 之后的 regime1 | 现场 `data.py` `_true_lnn_sequence` + `_derive_changepoints` 实读/复算 | ✅ E1 |
| 窗口涂抹、单调累计、平滑导致无峰值/无 first-crossing | 现场 `methods.py` 与诊断脚本（分数唯一值数、cp 前后值、max idx） | ✅ E1 |
| config 阈值未被 evaluate 使用；`build_monitor_inputs` 重复定义；`detect()` 未调用 | 现场 `evaluate.py`、`config.py`、`methods.py` 实读 | ✅ E1 |
| 数据漂移强（`||Δmean||/avg_std`、effect 1.382） | 本地复现计算（同 seed0 数据） | ✅ E1 |
| `identifiability_undeclared`（architecture_spec 顶层仅 files/metric） | C 站现场 `identifiability_report.json`、`gate_report.json`、`architecture_spec.json` | ✅ E1 |
| P-375 截断整包拒绝现场生效 | C 站现场 `repair_trace.jsonl`（accepted=[]、reason=truncated） | ✅ E1 |
| 外部评测/控制图/防泄漏结论 | S-1..S-14（页面命中，摘要级） | ✅ 摘要级（未全文回抓） |

### 5.3 待修正项

- [x] P-379 已按 P-378 异构审查订正 F-1/F-2/F-3/F-4/F-6/F-7/R-1 及 remove_frechet 告警列读数（本文件 v1.1）。
- [ ] 外部来源（S-1..S-14）均为 WebSearch 摘要级，未逐篇回抓全文；实施批如需引用具体实现细节（如 ruptures margin 公式、shewhartr 表值、NIST 表值）须回原文核对。
- [ ] `stage_verdict.tokens=48,338,503` 与 `llm_calls` 合计 853,335 的口径差异未查明；本批仅登记为观察项。
- [ ] 社区问答通道不可用（StackExchange MCP `total=0`/quota -1）；后续如需社区最佳实践需换通道或登记未取证。

## 6. 对设计的输入

### 6.1 可用的技术方案

| 编号 | 方案 | 依据 |
|---|---|---|
| E-1 | 场景声明契约：在 `identifiability` 声明旁新增 `evaluation_scenario`（场景族 A–F、分数语义、标定条件、阈值策略/来源/作用范围、事件提取、calibration_split），字段产出方按 D/L/X 分级 | §3.1.3、§3.2、§3.4；S-8 防泄漏；B-42 DESIGN §4.5 |
| E-2 | 按场景族评测模板：A 离线事件检测（纯校准阈值 + 事件提取 + margin 匹配）、B 无纯校准/非平稳（显式污染声明 + 滚动/效应量）、C 序贯控制图（ARL 控制限 + 重置 + first-crossing）、D 监督分数（验证集 ROC/PR 选阈）、E 聚合指标（统计检验/CI/效应量，无 alarm）、F 领域阈值（literature/constant_justified + justification_ref） | §3.2.2、§3.1.2–3.1.4；S-1、S-2、S-5、S-6、S-9..S-13 |
| E-3 | 标定区间不变量与防泄漏：calibration 与 evaluation 不相交；A 族下 calibration 不含已声明变点；阈值/事件提取不使用 evaluation/未来信息；warm-up/边界窗口处理声明；阈值跨条件共享或按条件声明 | §3.1.3、§3.2.3；S-8、S-10 |
| E-4 | 退化指标与评估质量护栏：产出 `evaluation_report` 诊断（n_true/n_pred/每条件有效事件/唯一分数数/阈值来源是否被使用/死配置键/标定污染/重复 helper），对全零、无预测、常量分数、阈值未使用、标定含变点等给出显形与分级处置（观察 → fail 的阶段性策略） | §3.1.2–3.1.6、§3.2.3；S-3、S-4 |
| E-5 | 评测模板接线与生成提示治理：在 Stage 10 蓝图/生成提示中请求 `evaluation_scenario` 与按族模板约束；评测代码生成后的契约检查与 U-3 声明对账接线；缺失声明保持 `undeclared` warn 边界 | §3.1.7、§3.4；B-42 fail-closed 边界；S-3 教训（不能一步 fail 掉所有 run） |

### 6.2 关键约束

- **零新增第三方依赖**：[pyproject.toml](../../pyproject.toml) 不引入 `ruptures` / `alibi-detect` / `shewhartr` 等；模板公式与 ARL 查表以 numpy/stdlib 内联实现或参考表形式给出。
- **不改 U-1..U-5 判据与 P-373..P-377 已验证防护**：B-42 现有十码、`identifiability_undeclared` 的 warn 边界、P-375 截断拒绝、G-1/G-2 结构保全/类内 anchor 均保持。
- **不改门禁语义（本批零代码）**：后续实施如新增/调整门禁判据须另走 T1 评审并在 DESIGN 明确；E-4 的 fail 级别留作未决项 D-2 裁决，不先斩后奏。
- **可回退**：每个单元保留独立回退点（后续 T1 实施批需在 IMPLEMENTATION/CHECKLIST 中逐项写明）。
- **外部证据只作设计输入**：S-1..S-14 均为摘要级，未全文回抓，不作门禁判据。

### 6.3 风险

- 场景声明由 LLM 填时可能继续缺失（现场已 `undeclared`）；若新校验立即 fail-close 会让所有 run 停在 Stage 10，必须区分「缺失 warn」与「有声明但违反 fail」。
- 按族模板若一次铺开六族，生成侧 prompt 过长/模型遵循率低；建议先落 A/C/E 三族（覆盖现场 8 个 monitor：窗口分数、CUSUM/EWMA、聚合指标），B/D/F 给声明与降级模板、后续迭代。
- 退化 guard 的阈值（如唯一分数数 < k、n_pred=0 全部条件）可能误伤合法稀疏事件场景；需要观察期读数后再定 fail 线（D-2）。
- 场景 B（无纯校准/非平稳）如果强制要求「有效告警指标」，可能无解；设计需允许诚实的「不可评」出口而不是伪造指标。
- 外部库的公式/查表口径若与文献细节有偏差（摘要级），实施时以原文复核为准。

### 6.4 未决项登记（四元块）

> 未决项编号与 [DESIGN.md](./DESIGN.md) §8.1 的 D-1..D-4 一一对应。

- **D-1 场景声明缺失时的强制级别与接线位置**
  - **判据**：实施批统计真实 run 中 `evaluation_scenario` 产出率；若 ≥2 个连续现场 run 仍 `undeclared`，先修生成侧（prompt/校验重写）再考虑 fail-close；产出率稳定后在有声明时对已知违反（如标定含变点）判 fail
  - **触发条件**：后续 T1 实施批部署后的前 2 次 Stage 10 现场 run 或 ≥3 次模拟 run
  - **当前倾向**：沿用 B-42 边界——缺失 ⇒ warn + 退化诊断报告；有声明且违反 ⇒ fail；本批不预设新硬门
  - **证据等级**：E1（现场 `identifiability_undeclared`）+ E2（设计推断）

- **D-2 退化指标 guard 的判据阈值与阶段化策略**
  - **判据**：观察期（warn）收集各场景族正常 run 的 `n_pred` / 唯一分数数 / 效果量分布，确认不误伤稀疏事件场景后再固定 fail 线；若误伤率 > 5%（或任一正常 run 被判 fail），阈值回退
  - **触发条件**：实施批回归测试 + 首次现场 run 的 `evaluation_report.json` 读数
  - **当前倾向**：先只报告 + warn 的诊断码表（`evaluation_no_predictions`、`evaluation_degenerate_scores`、`evaluation_threshold_unused`、`evaluation_calibration_contains_changepoint`、`evaluation_duplicate_helper`），fail 线留待观察后裁决
  - **证据等级**：E1（现场全零读数）+ E2（阈值推断）

- **D-3 六族模板的覆盖面与外部库复用边界**
  - **判据**：实施批中至少覆盖现场 8 个 monitor 的 3 族（A/C/E）模板可跑通并给出非退化指标；B/D/F 至少能正确声明与拒绝不适用模板；若生成侧遵循率 < 50%，缩小模板范围或改为分阶段提示
  - **触发条件**：实施批 prompt 生成 + 回归测试（≥3 个场景族 fixture）
  - **当前倾向**：A/C/E 先落地模板；D/F 给阈值来源声明（`literature`/`constant_justified`）与 ROC/CI 口径；B 给显式 `calibration_condition` 降级出口；不引入 `ruptures`/`shewhartr` 依赖，公式/表内联 numpy
  - **证据等级**：E2（设计推断）+ 外部摘要级

- **D-4 calibration_split 与真值变点的绑定方式**
  - **判据**：实施批对含真值变点的数据验证 validator 能从 `ground_truth`/`changepoints` 自动算出「calibration 是否含变点」（D 级计算，不由 LLM 填）；若真值缺失（真实数据/无标签），B 族声明路径能正确产出而非误判
  - **触发条件**：实施批契约校验单测（正例含污染、负例纯净）+ 真值缺失场景用例
  - **当前倾向**：`calibration_split` 的实际区间与 `contains_declared_changepoint`、`disjoint` 结论位由校验器计算（D 级）；LLM 只填声明意图（L 级）与 `justification_ref`；真值缺失时要求 `calibration_condition=none`（B 族）并禁用纯校准告警指标
  - **证据等级**：E1（现场 `cal_mask` 污染复算）+ E2（设计推断）

## 7. 参考文献

### 一手论文 / 标准（T1）

- Truong, C., Oudre, L., Vayatis, N. (2020). *Selective review of offline change point detection methods.* Signal Processing. arXiv:1801.00718. https://arxiv.org/abs/1801.00718
- Tatbul, N., et al. (2018). *Precision and Recall for Time Series.* NeurIPS 2018. arXiv:1803.03639. https://arxiv.org/abs/1803.03639
- Wu, R., Keogh, E. (2022). *Current Time Series Anomaly Detection Benchmarks are Flawed and are Creating the Illusion of Progress.* ICDE 2022. arXiv:2009.13807v4. https://arxiv.org/abs/2009.13807
- Kim, S., et al. (2022). *Towards a Rigorous Evaluation of Time-series Anomaly Detection.* AAAI 2022. arXiv:2109.05257v2. https://arxiv.org/abs/2109.05257
- Page, E. S. (1954). *Continuous Inspection Schemes.* Biometrika, 41, 100-115. DOI:10.1093/biomet/41.1-2.100. https://doi.org/10.1093/biomet/41.1-2.100
- Lucas, J. M., Saccucci, M. S. (1990). *Exponentially Weighted Moving Average Control Schemes: Properties and Enhancements.* Technometrics, 32(1), 1-12. DOI:10.1080/00401706.1990.10484583. https://doi.org/10.1080/00401706.1990.10484583
- Adams, R. P., MacKay, D. J. C. (2007). *Bayesian Online Changepoint Detection.* arXiv:0710.3742. https://arxiv.org/abs/0710.3742
- Kaufman, S., Rosset, S., Perlich, C., Stitelman, O. (2012). *Leakage in Data Mining: Formulation, Detection, and Avoidance.* ACM TKDD, 6(4), Article 15. DOI:10.1145/2382577.2382579. https://doi.org/10.1145/2382577.2382579

### 官方文档 / 开源项目（T1）

- NIST/SEMATECH. *e-Handbook of Statistical Methods §6.3.2.3.1 Cusum Average Run Length.* https://www.itl.nist.gov/div898/handbook/pmc/section3/pmc3231.htm
- ruptures. *Precision and recall.* https://centre-borelli.github.io/ruptures-docs/user-guide/metrics/precisionrecall/
- Alibi Detect. *Change point detection with calibrated detectors (cd_context_ecg).* https://docs.seldon.ai/alibi-detect/cd/examples/cd_context_ecg

### 工程案例 / 包文档（T2 / T3）

- shewhartr (CRAN). *Memory-based charts: EWMA and CUSUM.* https://www.stats.bris.ac.uk/R/web/packages/shewhartr/vignettes/memory-based-charts.html
- Grafana Labs. *How to use Prometheus to efficiently detect anomalies at scale.* https://grafana.com/blog/how-to-use-prometheus-to-efficiently-detect-anomalies-at-scale/
- RegimeChange (CRAN). *Reference manual.* https://www.stats.bris.ac.uk/R/web/packages/RegimeChange/refman/RegimeChange.html

### 本仓现场与代码（E1）

- C 站现场 run：`~/arc-runs/p377-onsite-stage10`（`stage-10/gate_report.json`、`identifiability_report.json`、`stage_verdict.json`、`integration_probe.json`、`repair_trace.jsonl`、`experiment/{results.json,config.py,data.py,evaluate.py,methods.py,main.py,training.py}`、`architecture_spec.json`、`stage-10/llm_calls.jsonl`）
- 仓内代码： [identifiability.py](../../researchclaw/pipeline/identifiability.py#L256-L303)、[shared.py](../../researchclaw/prompts/shared.py#L973-L993)、[B-42 DESIGN §4.5](../arc-identifiability-gates-and-forced-tooling/DESIGN.md)、[P-376 DESIGN](../arc-stage10-repair-surface-guards/DESIGN.md)

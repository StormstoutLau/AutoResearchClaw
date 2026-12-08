---
id: arc-stage10-repair-replay-RESEARCH
type: design
version: 0.1
status: draft
date: 2026-12-08
depends: [arc-stage10-contract-preflight, arc-stage10-metric-contract-upstream, arc-stage10-repair-transaction]
upstream: arc-master-roadmap
---

# 调研（草案）：Stage 10 修复回放与效能评估（B-38 M4）

> **状态**：仅立项登记。DESIGN / IMPLEMENTATION / CHECKLIST 待实施时补齐。
> **主文档**：[Stage 10 修复回放与效能评估调研](../../docs/arc-stage10-repair-replay-20261208.md)（含事实链、方案比较、社区对标与来源）。
> **批次**：P-335（T3，Layer-0，零代码 / 零门禁变更）。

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

**S2 探索型**（新评估方法 + 方法学选择）：外部来源 9 条、均 T1，满足 S2 门槛；每条标 Layer / 日期 / 版本。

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
- **离线评估与成本**：SWE-agent 在 SWE-bench 报 pass@1 与成本；Agentless 以简化管线在 SWE-bench Lite 报 32.00% 与 $0.70，强调成功率与成本并列。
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
- Q-1：corpus 是否入仓（脱敏代码 fixtures，单 case ≤ 50KB）。
- Q-2：节省时长用实测还是估算（优先实测，缺失标注估算）。
- Q-3：是否提供 `researchclaw replay` 只读 CLI（倾向提供）。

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

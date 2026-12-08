---
id: arc-stage10-repair-transaction-RESEARCH
type: design
version: 1.0
status: verified
date: 2026-12-08
depends: [arc-stage10-contract-preflight, arc-stage10-metric-contract-upstream]
upstream: arc-master-roadmap
---

# 调研（草案）：Stage 10 修复事务化与无进展逃逸（B-38 M3）

> **状态**：P-333 完成立项并裁决 B（整轮回滚 / probe 只记录 digest / digest 含 detail）；P-334 按裁决实施，DESIGN / IMPLEMENTATION / CHECKLIST 已补齐。
> **主文档**：[Stage 10 修复事务化与无进展逃逸调研](../../docs/arc-stage10-repair-transaction-20261208.md)（含事实链、方案比较、社区对标与来源）。
> **批次**：P-333（T3 立项）+ P-334（T1 实施）。

## 1. 触发与问题

p323 用了 26 attempts / 24 rounds，p327 单次反馈 3853 s；修复循环分裂、每轮只重跑当前检查，局部修复可能破坏另一契约。M1 已把全套静态预检放到修复轮结束后一次，M2 已锁住 metric 上游；但还缺：

> **每轮修复是否应作为“事务”整体接受/回滚，以及如何在无进展时提前退出？**

## 2. 已核事实（本地）

| # | 事实 | 锚点 |
|---|---|---|
| L-1 | 主 per-file 修复有“同一诊断重复即停” | [_code_generation.py L3331](../../researchclaw/pipeline/stage_impls/_code_generation.py#L3331) |
| L-2 | 单文件“错误数上升不接受” | [_code_generation.py L3409](../../researchclaw/pipeline/stage_impls/_code_generation.py#L3409) |
| L-3 | CodeAgent 有 rejection streak 止损 | [code_agent.py L2384](../../researchclaw/pipeline/code_agent.py#L2384)、[L2714](../../researchclaw/pipeline/code_agent.py#L2714) |
| L-4 | 合并是逐文件的，只拒新增 import/data-entry | [_code_generation.py L453](../../researchclaw/pipeline/stage_impls/_code_generation.py#L453) |
| L-5 | deep repair 2 轮，`fixed == 0` 才停 | [_code_generation.py L3670](../../researchclaw/pipeline/stage_impls/_code_generation.py#L3670)、[L3802](../../researchclaw/pipeline/stage_impls/_code_generation.py#L3802) |
| L-6 | probe 修复固定 3 轮 | [_code_generation.py L208](../../researchclaw/pipeline/stage_impls/_code_generation.py#L208) |
| L-7 | M1 全套预检只在修复轮结束后跑一次 | [_code_generation.py L4837](../../researchclaw/pipeline/stage_impls/_code_generation.py#L4837) |
| L-8 | `repair_trace` 只记 prompt/response digest | [repair_trace.py L48](../../researchclaw/pipeline/repair_trace.py#L48) |
| L-9 | `attempt_ledger` 记 issue 文本（≤12 条/240 字符），无 digest | [attempt_ledger.py L35](../../researchclaw/pipeline/attempt_ledger.py#L35) |

### 2.3 调研档位

**S2 探索型**（新失败模式 + 方法学选择）：外部来源 8 条、均 T1，满足 S2 门槛；每条标 Layer / 日期 / 版本。

### 2.4 方案

| 级别 | 内容 |
|---|---|
| A（最小） | 只加跨轮 issue-set digest 与无进展退出 |
| B（推荐） | 事务化：轮级快照 + 每轮全量 preflight + 整轮接受/回滚 + digest + 无进展逃逸 |
| C（非目标） | 合并所有修复循环为一个统一调度器 |

### 2.5 标准工具复用检查（Step 0）

| 候选工具 | 接入成本 | 许可 / 离线约束 | 判定 |
|---|---|---|---|
| `hashlib` / `json` | 低：stdlib，已有同类 digest | 无 | **采用**（issue-set digest） |
| `sqlite3` 事务 | 中：需要把文件状态迁入 DB | 可离线 | 排除（文件产物不是 DB 行） |
| `jsonschema` | 低：只能校验结构 | 可离线 | 排除（不覆盖问题集合比较） |
| Git plumbing | 中：可做内容寻址快照，但引入外部进程/仓库 | 可离线 | 排除（运行时太重；仅借鉴对象模型） |
| 现有 `repair_trace` / `attempt_ledger` | 低：已有 JSONL/JSON 写入 | 无 | **复用**（追加 digest 字段，不新建账本） |

## 3. 已核事实（外部）

- **事务语义**：数据库事务提供 atomic / all-or-nothing 与 rollback（PostgreSQL 官方文档）；文件修改要么整体提交，要么整体撤销。
- **内容寻址快照**：Git object 以内容哈希寻址，相同内容相同 ID；可用于快照比较与完整性校验。
- **循环上限**：LangGraph `recursion_limit` 与 OpenAI Agents SDK `max_turns` 都在框架层强制循环上限，防止无限循环。
- **外部反馈**：CRITIC 与 Self-Debugging 表明工具/执行反馈能显著提升修复；Huang et al. 表明无外部反馈的自纠不可靠。
- **迭代收敛**：Self-Refine 按固定迭代或“无需再改”停止；工程实现需要可机械判定的停止条件。

完整来源 8 条、均为 T1，见主文档 §6。

**档位**：S2（探索/方案比较）；外部来源 8 条且 ≥1 条 T1。

## 4. M3 范围与推荐

**推荐 B**：每轮修复前后保存快照与 issue-set digest；每轮合并后跑 `validate_stage10_candidate`；整轮无新增回归才接受，否则回滚；连续 2 轮 digest 相同 → `repair_stalled:no_progress`。

**用户裁决（2026-12-08）**：采用 B；回滚粒度 = **整轮**；probe = **只记录 digest**；issue digest **含 detail**（`sha256(sorted(code,file,detail))`）。

| ID | 验收 |
|---|---|
| A-1 | 轮级快照 + issue digest |
| A-2 | 每轮全量 preflight，记录新增码与完整集合 |
| A-3 | 整轮接受/回滚，记录被拒文件与新增码 |
| A-4 | digest 对 `(code,file,detail)` 排序稳定 |
| A-5 | 连续 2 轮相同 digest → 提前停止并记录 `no_progress` |
| A-6 | 覆盖静态修复；probe 只记录不磁盘回滚 |
| A-7 | evidence/数值契约/M1/M2 行为不变 |
| A-8 | 回滚后与快照逐字节或 digest 一致 |

**P-334 落地**：新增 `stage10_repair_transaction.py`（`issue_digest` / `snapshot_round` / `evaluate_round` / `NoProgressTracker`）；主 per-file、deep、symbol 三轮静态修复接入整轮快照与全量 preflight；probe 只写 `issue_digest`，不磁盘回滚。

**非目标**：不做统一调度器；不改 probe 运行时预算；不承诺修复质量；不改变 evidence 最终裁决。

## 5. 边界与开放问题

- 本批零代码、零门禁变更；不部署 B 站、不重跑。
- Q-1：**已裁决（2026-12-08）：整轮回滚**；逐文件拒绝保留为隔离层。
- Q-2：**已裁决：probe 只记录 digest**，不纳入事务回滚。
- Q-3：**已裁决：digest 含 `detail`**（`sha256(sorted(code,file,detail))`）。

## 6. 立项验收

| ID | 判据 |
|---|---|
| R-1 | 修复循环、预算、已有止损有逐项代码锚点 |
| R-2 | A/B/C 在事务性、改动面、风险上可比较 |
| R-3 | 社区对标区分强/中/无支撑，来源可点开且标 Layer/日期/版本 |
| R-4 | A-1..A-8 可离线测量，且与 M1/M2 边界不重叠 |
| R-5 | 明确非目标、零代码边界与 Q-1..Q-3 |

## 7. Review（调研，独立 pass）

> `[自查·单视角]`（RULE-4）：本文件完稿后独立复核。

- [x] 8 条外部来源均标 T1 / 日期 / 版本，URL 可回源（2026-12-08 访问）
- [x] 9 条本地锚点有文件与行号（以 `main@3e88576` 为准）
- [x] A/B/C 在事务性、改动面、风险上可比较；C 明确为非目标
- [x] “两轮 issue 集合相同即逃逸”标为工程判据，未声称社区同构
- [x] Q-1..Q-3 已由用户裁决（整轮 / probe 只记录 / 含 detail），未留悬空结论

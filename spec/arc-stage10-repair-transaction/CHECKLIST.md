---
id: arc-stage10-repair-transaction-CHECKLIST
type: design
version: 1.0
status: accepted
date: 2026-12-08
depends: [arc-stage10-repair-transaction-IMPLEMENTATION]
upstream: arc-stage10-repair-transaction-IMPLEMENTATION
---

# 检查表：P-334（B-38 M3）

## 1. 功能验收（DoR / DoD）

| ID | 判据 | DoR | DoD | 证据 |
|---|---|---|---|---|
| A-1 | 轮级快照 + issue digest | P-333 裁决 B | 每轮 repair 前 `snapshot_round`；digest 可复算 | `test_issue_digest_is_order_independent` 等 |
| A-2 | 每轮全量 preflight | M1 可用 | 主/deep/symbol 均调 `validate_stage10_candidate` | 代码接入 + 相关回归 |
| A-3 | 整轮接受/回滚 | Q-1 整轮 | 新增 key → 恢复快照并记 `repair_rolled_back` | `test_round_rejects_and_restores_when_new_issue` |
| A-4 | digest 含 detail 且稳定 | Q-3 含 detail | 顺序无关；detail 变化 → digest 变化 | `test_issue_digest_includes_detail`、`test_issue_digest_is_order_independent` |
| A-5 | 连续 2 轮相同 → 逃逸 | Q-1/Q-3 | `NoProgressTracker` 第 2 次返回 True；不同 digest 重置 | `test_no_progress_tracker_*` 2 例 |
| A-6 | probe 只记录不回滚 | Q-2 | `probe_repair_round` trace 含 digest，`exp_dir` 不变 | 代码路径 + probe 82 passed |
| A-7 | evidence/数值/M1/M2 不变 | 现有门禁 | 全量回归无新增失败 | 见 §4 |
| A-8 | 回滚与快照一致 | 快照为副本 | `restore()` 返回逐字节相同 map | `test_round_rejects_and_restores_when_new_issue` |

## 2. 文档一致性

| 检查项 | 结果 |
|---|---|
| RESEARCH §4 裁决与 DESIGN D-334-2/3/4 一致 | ✅ |
| DESIGN 接入点与 IMPLEMENTATION 文件清单一致 | ✅ |
| CHECKLIST A-1..A-8 可回指测试 | ✅ |
| 未承诺统一调度器 / probe 回滚 | ✅ |
| RESEARCH 版本 1.0 与 front-matter 一致 | ✅ |

## 3. TDD

| 项 | 结果 |
|---|---|
| 先写失败测试 | ✅ `ModuleNotFoundError` |
| 目标 + 反例 | ✅ 接受/拒绝、相同/不同 digest、含/不含 detail |
| 红→绿记录 | ✅ IMPLEMENTATION §4 |

## 4. 全量与门禁

| 项 | 结果 |
|---|---|
| 定向 `test_p334` | 8 passed |
| 相关回归 A（16 套件） | 259 passed |
| 相关回归 B（executor + code_agent） | 240 passed |
| 相关回归 C（probe 6 套件） | 82 passed |
| 全量 `tests` | 5003 passed / 111 skipped / 6 failed（6 项均为本机既有环境失败：Keras 3 ×4、Windows bash 路径、shell hook；较 P-333 的 4995 恰好 +8 条本批测试） |
| dc_validator | ✅ 4 文件 0 违规 |
| step-gate | ✅ 5/5 步一致 |
| verify-anchor | ✅ 锚点全部真实 |
| backflow-audit | ✅ 0 待回写 |
| step_enforce | ✅ batch P-334 |
| console_gen | ✅ 已刷新 |
| repo_stats | ✅ 一致（P 批次=329） |
| pre-commit | ✅ 全部通过 |

## 5. 取证矩阵（E1）

| 取证手段（等级） | 覆盖项 | 结果 |
|---|---|---|
| `pytest tests/test_p334_repair_transaction.py -q`（E1） | A-1/A-3/A-4/A-5/A-8 | ✅ 8 passed |
| 16 套件回归（E1） | A-2/A-7 及 M1/M2 | ✅ 259 passed |
| executor + code_agent（E1） | A-2/A-3 接入 | ✅ 240 passed |
| probe 6 套件（E1） | A-6 | ✅ 82 passed |
| 全量 `pytest`（E1） | 全局无回归 | ✅ 5003 passed / 6 既有环境失败 / 111 skipped |
| 静态读码（E3） | probe 只记录 | ✅ 见 DESIGN §3.2 |

## 6. 边界与回退

| 项 | 结果 |
|---|---|
| 未改 `metric_contract.py` / evidence 语义 | ✅ |
| 未统一修复调度器 | ✅ |
| probe 无磁盘回滚 | ✅ |
| 回退点覆盖新模块与 4 个接入点 | ✅ DESIGN §7 |

## 7. Review（一致性 + 验收，独立 pass）

> `[自查·单视角]`（RULE-4）：四份文档与代码完稿后独立复核；证据矩阵见 §5。

- [x] 四份文档均在实现期间/之后完稿，review 为独立 pass
- [x] 派生需求已登记：阈值 2、probe 只记录、detail 粒度均在 DESIGN D-334-3/4/5
- [x] RESEARCH §4 的 A-1..A-8 在 DESIGN §3.2 / IMPLEMENTATION §1 均有落地
- [x] IMPLEMENTATION 的接入点与 CHECKLIST §1 一一对应
- [x] 无文档间矛盾；术语一致（round / snapshot / digest / introduced）
- [x] 双向引用完整：RESEARCH ↔ DESIGN ↔ IMPLEMENTATION ↔ CHECKLIST
- [x] 断言延续：Q-1..Q-3 裁决在 DESIGN 与代码中保持
- [x] 每条 ✅ 绑定测试名或 E1 读数（§1/§5）

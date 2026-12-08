---
id: arc-stage10-repair-transaction-DESIGN
type: design
version: 1.0
status: verified
date: 2026-12-08
depends: [arc-stage10-repair-transaction-RESEARCH]
upstream: arc-stage10-repair-transaction-RESEARCH
---

# 设计：Stage 10 修复事务化与无进展逃逸（B-38 M3 / P-334）

## 1. 目标

把静态修复从“逐文件打补丁”改为“每轮一个事务”：

```
pre-round files + preflight issues
        │ snapshot
        ▼
repair candidate ──► full preflight ──► introduced?
        │                                   │ no          │ yes
        │                                   ▼             ▼
        │                               commit        restore whole round
        ▼
issue digest ──► same as previous 2 rounds? ──► repair_stalled:no_progress
```

- **Q-1 整轮回滚**：主 per-file（单文件即一轮）、deep（多文件一轮）、symbol（多文件一轮）均以轮为单位恢复。
- **Q-2 probe 只记录**：运行时修复写 `issue_digest`，不磁盘回滚。
- **Q-3 digest 含 detail**：`sha256(sorted(code,file,detail))`。

## 2. 设计依据

| 依据 | 决策 |
|---|---|
| p323/p327：局部修复破坏其他契约 | 每轮全量 `validate_stage10_candidate`，新增 issue 即回滚 |
| M1：已有 14 个稳定码与 `introduced_preflight_issues` | 复用 `PreflightIssue.key` 与全量 validator |
| P-234：继承问题不应阻塞 | 只拒“新增 key”，digest 用完整集合 |
| 用户裁决（2026-12-08） | 整轮 / probe 只记录 / 含 detail |
| 现有 `repair_trace` / `attempt_ledger` | 追加 `issue_digest` 字段，不新建账本 |

## 3. 架构

### 3.1 新模块

`researchclaw/pipeline/stage10_repair_transaction.py`（纯函数 + 轻量 dataclass）：

| 接口 | 职责 |
|---|---|
| `issue_digest(issues)` | 对 `(code,file,detail)` 排序后 sha256 |
| `text_issue_digest(rows)` | probe 等字符串行的稳定 digest |
| `new_issue_keys(after, before)` | 只返回新增 key（P-234） |
| `snapshot_round(files, issues, round_no)` | 冻结轮前文件与 issue 集 |
| `evaluate_round(round, after_files, after_issues)` | 判定接受/回滚并填充 introduced/digest |
| `RepairRound.restore()` | 返回轮前文件副本 |
| `NoProgressTracker.observe(digest)` | 连续 `limit` 轮相同 → True |

### 3.2 接入点

| 循环 | 事务粒度 | 接入 |
|---|---|---|
| 主 per-file 修复 | 单文件 = 一轮 | 候选通过 `validate_code` 后，先跑全量 preflight；新增 key → 不写 `files[fname]`，记 `repair_rolled_back` |
| deep repair | 多文件 = 一轮 | merge 前 `snapshot_round`；merge 后全量 preflight；失败恢复快照并 `break`；成功才 `granted_write_files` |
| symbol contract | 多文件 = 一轮 | `accepted` merge 前/后全量 preflight；新增 key → `merged = files` |
| probe repair | 只记录 | 每轮写 `probe_repair_round` + `issue_digest`，不恢复磁盘 |

### 3.3 数据流

1. 轮前：`snapshot_round(files, validate_stage10_candidate(...))`。
2. 轮中：原有 repair 生成候选，`_merge_repair_files` 做逐文件隔离。
3. 轮后：`validate_stage10_candidate(candidate)` → `evaluate_round`。
4. 接受：写盘/更新 `files`，`issue_digest` 交给 `NoProgressTracker`。
5. 拒绝：`round.restore()`，trace 记 `introduced` 与 before/after digest。
6. 逃逸：连续 2 轮有效 digest 相同 → `repair_stalled:no_progress`。

## 4. 接口

```python
def issue_digest(issues: Iterable[PreflightIssue]) -> str: ...
def text_issue_digest(rows: Iterable[str]) -> str: ...
def new_issue_keys(after, before) -> set[tuple[str, str, str]]: ...
def snapshot_round(files, issues, *, round_no: int) -> RepairRound: ...
def evaluate_round(round_, after_files, after_issues) -> bool: ...

@dataclass
class NoProgressTracker:
    limit: int = 2
    def observe(self, digest: str) -> bool: ...
```

`RepairRound` 字段：`round_no`、`before_files`、`before_issues`、`before_digest`、`after_digest`、`introduced`、`accepted`。

## 5. 决策（含被拒绝方案）

| ID | 决策 | 被拒绝方案 | 拒绝理由 / 代价 |
|---|---|---|---|
| D-334-1 | 新建事务模块 | 继续塞进 `stage10_preflight` | 预检是“判据”，事务是“提交/回滚”，职责不同 |
| D-334-2 | 整轮回滚（用户裁决） | 逐文件回滚 | 逐文件无法回滚同轮其他文件；逐文件拒绝仍作为隔离层保留 |
| D-334-3 | digest 含 detail（用户裁决） | 只按 `(code,file)` | 粒度太粗，同码不同因会被当成无进展 |
| D-334-4 | probe 只记录（用户裁决） | probe 也事务回滚 | 运行时副作用不可逆；磁盘回滚会与真实执行状态不一致 |
| D-334-5 | 阈值 2 轮，常量可配 | 固定 3 轮 / 不设阈值 | 2 轮足够发现重复集合；3 轮会多烧一次长调用 |
| D-334-6 | deep 拒绝即 break | 回滚后继续下一轮 | 同一候选已证明引入回归，继续只会重复 |

### ADR-0010 三问

1. **放哪层？** Layer-1 运行时修复控制；非工具/服务。
2. **激活条件？** 每次修复轮进入时自动激活，无开关。
3. **未激活副作用 = 0？** 纯内存快照 + JSON 摘要；不新增进程/网络/依赖。

## 6. 边界

- **职责外**：不判断修复内容是否正确；不改变 evidence 失败语义；不合并所有修复循环。
- **能力边界**：静态 preflight 不能发现运行时回归；probe 只记录 digest，不回滚。
- **兼容边界**：既有 `repair_trace`/`attempt_ledger` 格式向后兼容，仅追加字段；`RepairRound` 不写盘。

## 7. 回退点

| 变更 | 回退 |
|---|---|
| 新模块 | 删除文件与 import |
| 主循环事务 | 移除 `repair_rolled_back` 分支，恢复直接赋值 |
| deep 事务 | 恢复 merge 后直接 `granted_write_files` |
| symbol 事务 | 恢复 `merged = _merge_repair_files(...)` |
| probe digest | 删除 `probe_repair_round` trace |

无 schema/数据迁移；`repair_trace.jsonl` 新增字段对旧读取方透明。

## 8. Review（设计，独立 pass）

> `[自查·单视角]`（RULE-4）：文档完稿后独立复核。

- [x] 设计基于 P-333 已验证结论与用户裁决（整轮 / probe 只记录 / 含 detail）
- [x] 无未经验证假设：接入点均有 P-333 代码锚点
- [x] 替代方案 ≥2 且已否决：D-334-1..6 含被拒方案与代价
- [x] 职责外 / 能力边界已区分：不判断修复质量（职责外），静态 preflight 不能发现运行时回归（能力边界）
- [x] ADR-0010 三问已答：Layer-1、修复轮激活、无未激活副作用


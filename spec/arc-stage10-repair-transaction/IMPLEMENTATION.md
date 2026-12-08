---
id: arc-stage10-repair-transaction-IMPLEMENTATION
type: design
version: 1.0
status: verified
date: 2026-12-08
depends: [arc-stage10-repair-transaction-DESIGN, arc-stage10-repair-transaction-RESEARCH]
upstream: arc-stage10-repair-transaction-DESIGN
---

# 实施：P-334 修复事务化（B-38 M3）

## 1. 改动清单

| 文件 | 内容 | 回退点 |
|---|---|---|
| `researchclaw/pipeline/stage10_repair_transaction.py`（新增） | `issue_digest`、`text_issue_digest`、`new_issue_keys`、`snapshot_round`、`evaluate_round`、`NoProgressTracker` | 删除文件与 import |
| `researchclaw/pipeline/stage_impls/_code_generation.py` | 主 per-file 候选全量 preflight + 回滚；deep 轮级快照/回滚/逃逸；symbol 轮级回滚；probe 只记 digest | 移除对应分支 |
| `tests/test_p334_repair_transaction.py`（新增） | 8 例：digest 稳定性/含 detail、新 key、接受/回滚、无进展逃逸 | 新增测试 |

无新增依赖：stdlib `hashlib` + 既有 `PreflightIssue` / `validate_stage10_candidate`。

## 2. 接口与回退

```python
issue_digest(issues) -> "sha256:<hex>"
text_issue_digest(rows) -> "sha256:<hex>"
new_issue_keys(after, before) -> set[(code, file, detail)]
snapshot_round(files, issues, round_no=1) -> RepairRound
evaluate_round(round_, after_files, after_issues) -> bool
RepairRound.restore() -> dict[str, str]
NoProgressTracker(limit=2).observe(digest) -> bool
```

- 事务只操作内存 `files`；deep 在判定后才 `granted_write_files`，避免磁盘回滚。
- probe 只写 `repair_trace`，不触碰 `exp_dir`。
- `repair_trace` 新字段：`introduced`、`before_digest`、`after_digest`、`issue_digest`。

## 3. 低效操作排除

| 候选操作 | 排除理由 |
|---|---|
| 每轮写盘后再回滚 | 需要磁盘 restore 与竞态处理；改为判定后写盘 |
| 每轮对所有文件重新生成快照 | 只在进入 repair 分支时 `dict(files)`；正常轮无额外成本 |
| probe 也做事务回滚 | 运行时副作用不可逆（Q-2） |
| digest 用未排序 JSON | 顺序不稳定会导致假“无进展”；排序后 O(n log n) |
| 无进展阈值 3 轮 | 多烧一次长调用；2 轮即可发现重复集合 |

## 4. TDD 红→绿记录

| 阶段 | 命令 | 读数 |
|---|---|---|
| 红（实现前） | `pytest tests/test_p334_repair_transaction.py -q` | `ModuleNotFoundError: stage10_repair_transaction`（collection error，0 通过） |
| 绿（模块后） | 同上 | `8 passed` |
| 相关回归 A | 16 套件（M1/M2/entrypoint/codegen/repair_trace/P-308 等） | `259 passed` |
| 相关回归 B | `test_rc_executor` + `test_code_agent` | `240 passed` |
| 相关回归 C | 6 个 probe 套件 | `82 passed` |
| 全量 | `pytest tests -q` | `5003 passed / 111 skipped / 6 failed`（6 项为本机既有环境失败，较 P-333 的 4995 +8） |

红→绿覆盖：digest 顺序无关/含 detail、新增 key、接受、回滚、连续两轮逃逸、不同 digest 重置。

## 5. Review（实施，独立 pass）

> `[自查·单视角]`（RULE-4）：文档与代码完稿后独立复核。

- [x] 零新增依赖；仅 stdlib `hashlib`
- [x] stdlib API 下限：`hashlib.sha256`、`dataclass` 在 3.9+ 可用
- [x] 接口签名与 DESIGN §4 一致
- [x] 所有接入点有回退方式（§1）
- [x] 低效排除表非空（§3）
- [x] 既有 `repair_trace.jsonl` 读取方兼容（仅追加字段）


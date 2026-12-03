---
id: arc-stage10-ablation-repair-guard-CHECKLIST
type: design
version: 1.0
status: accepted
date: 2026-12-03
depends: [arc-stage10-ablation-repair-guard-IMPLEMENTATION]
upstream: arc-stage10-ablation-repair-guard-IMPLEMENTATION
---

# 检查表：Stage 10 ablation 修复的整包覆盖缺陷（P-267）

## 1. 行为核验

| ID | 检查项 | 判据 | 结果 |
|---|---|---|---|
| C-1 | 截断整拒 | `truncated=True` 的回复返回空集，不覆盖磁盘文件 | ✅ |
| C-2 | 部分合并 | 只更新返回文件，未返回的 `data.py`/`main.py` 不变 | ✅ |
| C-3 | 语法校验 | 语法无效的 data.py 被拒收 | ✅ |
| C-4 | 符号校验 | 丢失 blueprint 声明符号的文件被拒收 | ✅ |
| C-5 | 不提升入口 | 单独返回 `methods.py` 不被改名为 `main.py` | ✅ |
| C-6 | trace | 修复写入 `repair_trace.jsonl`（accepted/reason） | ✅ |
| C-7 | 回归 | 定向 24 passed；相关 114 passed | ✅ |

## 2. 门禁

| 门禁 | 结果 |
|---|---|
| dc_validator | 0 违规（四文档 + PROGRESS） |
| step-gate | 5/5（research→finalize） |
| verify-anchor | 锚点全真实 / 0 硬性 / 0 软性 |
| backflow-audit | 0 待回写 |
| step_enforce | 通过（batch P-267，digest_bound=1） |
| console_gen | 一致（`--check`） |
| repo_stats | 一致（`--write` 后） |
| pre-commit | 全绿 |

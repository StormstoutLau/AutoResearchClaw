---
id: arc-stage10-repair-exp-dir-RESEARCH
type: design
version: 1.0
status: verified
date: 2026-12-08
depends: [arc-stage10-repair-transaction]
upstream: arc-stage10-repair-transaction
---

# 调研：per-file 修复事务的 exp_dir 未绑定（P-338）

## 1. 现场

B 站 `g7-baseline-p337`（2026-12-08，部署 `main@c4e82f7`）Stage 10 在 **3416.7 s** 失败：

```
UnboundLocalError: cannot access local variable 'exp_dir'
  _code_generation.py:3475 _execute_code_generation_impl
  files, _tx_blueprint, metric, exp_dir=exp_dir,
```

## 2. 本地事实（E1）

| # | 事实 | 锚点 |
|---|---|---|
| L-1 | per-file M3 事务预检使用 `exp_dir` | [_code_generation.py L3475](../../researchclaw/pipeline/stage_impls/_code_generation.py#L3475) |
| L-2 | `exp_dir` 直到“写 experiment 目录”块才赋值 | [_code_generation.py L3653](../../researchclaw/pipeline/stage_impls/_code_generation.py#L3653) |
| L-3 | 本地单测只覆盖事务模块，不经过该函数完整路径 | [test_p334_repair_transaction.py](../../tests/test_p334_repair_transaction.py) |
| L-4 | 修复前该路径必现 `UnboundLocalError`；B 站现场即红 | B 站日志 |

## 3. 修复范围

把 `exp_dir = stage_dir / "experiment"` 提前到 `_ensure_entrypoint` 之前（per-file 修复循环之前），删除后面的重复赋值；新增静态守卫测试，确保赋值位于所有 `exp_dir=exp_dir` 使用之前。

**非目标**：不改 M1/M3 判定逻辑、不改写盘语义、不新增依赖。

## 4. 验收

| ID | 判据 |
|---|---|
| A-1 | `exp_dir` 赋值位于 per-file 预检使用之前（守卫测试） |
| A-2 | 原 per-file 修复路径不再 `UnboundLocalError`（B 站重跑） |
| A-3 | 事务/preflight/截断相关回归全绿；全量无新增失败 |

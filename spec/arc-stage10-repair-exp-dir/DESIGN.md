---
id: arc-stage10-repair-exp-dir-DESIGN
type: design
version: 1.0
status: verified
date: 2026-12-08
depends: [arc-stage10-repair-exp-dir-RESEARCH]
upstream: arc-stage10-repair-exp-dir-RESEARCH
---

# 设计：exp_dir 提前绑定（P-338）

## 1. 决策

**D-338-1**：在 `_execute_code_generation_impl` 的 `_ensure_entrypoint` 调用之前绑定 `exp_dir = stage_dir / "experiment"`；删除后置重复赋值。`exp_dir` 的值不变，只改变绑定时机。

## 2. 被拒绝的替代方案

| 方案 | 拒绝理由 |
|---|---|
| 在 L3475/L3478 内联 `stage_dir / "experiment"` | 两处重复，后续再增加使用点会再次分叉 |
| 把修复循环移到写盘之后 | 改变修复与写盘顺序，超出 P0 热修 |
| 预检不传 `exp_dir` | 削弱 M1 对磁盘既有模块的判断，回到 p323 的部分视图 |

## 3. 边界与回退

- 只改绑定位置，不改事务判定与写盘内容。
- 回退：恢复单一后置赋值即可（但会重新引入 B 站失败，不采用）。

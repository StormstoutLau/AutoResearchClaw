---
id: arc-stage10-late-write-contract-gate-DESIGN
type: design
version: 1.0
status: verified
date: 2026-12-06
depends: [arc-stage10-late-write-contract-gate-RESEARCH]
upstream: arc-stage10-late-write-contract-gate-RESEARCH
---

# 设计：Stage 10 晚写契约门（P-299）

## 1. 决策

| ID | 决策 | 理由 |
|---|---|---|
| D-299-1 | 新增 `_data_entry_return_issues(files)` 与 `_introduced_data_entry_issues(before, after)`：复用 `validate_data_entry_return`，只依赖源码，不需要蓝图 | 该检查是纯静态的，适合所有写入路径 |
| D-299-2 | 统一晚写回归门：`_merge_repair_files` 逐文件拒绝、探针修复写入前拒绝、`_new_contract_issues` 追加 `[data_entry]` | 晚写是契约回归的唯一来源，必须与写入同生命周期 |
| D-299-3 | 生成后 `critical_deep` 增加 `[data_entry]`，深度修复合并后的复查同样包含 | 让数据入口契约在生成后一轮修复内解决，而不是等探针 |

## 2. 判定规则

- D-299-1/2 只报“本次写入新引入”的问题（集合差），继承问题不阻塞后续写入（沿用 P-234 原则）。
- D-299-2 探针修复命中回归时跳过本轮并保留原文件，不消耗磁盘写入。
- D-299-3 深度修复轮内使用当前全量问题集，轮次上限不变。

## 3. 接入点

1. `_merge_repair_files`：深度修复、消融修复、评审修复共用。
2. 探针修复：编译通过后、写盘前。
3. `_new_contract_issues`：入口候选与对齐重生成候选。
4. 生成后 `critical_deep` 与深度修复合并后复查。

## 4. 非目标

- 不改探针判定与 v1/v2 分层；不自动改写生成代码；不改修复预算。
- 不引入需要蓝图的新检查（保持写入路径无额外依赖）。

## 5. 验收

见 [CHECKLIST](./CHECKLIST.md)。

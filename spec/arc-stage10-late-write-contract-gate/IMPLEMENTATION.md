---
id: arc-stage10-late-write-contract-gate-IMPLEMENTATION
type: design
version: 1.0
status: verified
date: 2026-12-06
depends: [arc-stage10-late-write-contract-gate-DESIGN]
upstream: arc-stage10-late-write-contract-gate-DESIGN
---

# 实施：Stage 10 晚写契约门（P-299）

## 1. 改动

| 文件 | 变更 |
|---|---|
| `researchclaw/pipeline/stage_impls/_code_generation.py` | 新增 `_data_entry_return_issues`、`_introduced_data_entry_issues`；`_merge_repair_files` 同时拒绝导入与数据入口回归；`_new_contract_issues` 追加 `[data_entry]`；生成后 `critical_deep` 与深度修复合并后复查加入 `[data_entry]`；探针修复写盘前新增回归门 |
| `tests/test_late_write_contract_gate.py` | 新增 5 例：dataclass 返回被报、dict 返回干净、合并拒绝回归、合并接受修复、候选门报 `[data_entry]` |

## 2. 行为

- 探针修复把 `get_dataset` 改回返回本地 dataclass → 写盘前被拒，保留原文件并记录 `introduced contract regression`。
- 深度修复/消融修复/评审修复返回的单个文件引入数据入口回归 → 逐文件拒绝，其它文件照常合并。
- 入口候选或对齐重生成候选引入数据入口回归 → `_new_contract_issues` 返回 `[data_entry] ...`，候选被拒。
- 生成后即发现数据入口返回本地非映射类 → 进入现有 2 轮深度修复。

## 3. 验证

- 定向 117 passed（`test_late_write_contract_gate` + `test_import_resolution` + `test_rc_validator`）。
- 相关回归 442 passed（`-k "stage10 or codegen or probe or validator or entrypoint or monitor or import"`）。

## 4. 边界

- 不自动改写代码；不改探针判定、修复预算与 v1/v2 分层；继承问题不阻塞写入。

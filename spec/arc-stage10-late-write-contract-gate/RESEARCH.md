---
id: arc-stage10-late-write-contract-gate-RESEARCH
type: design
version: 1.0
status: verified
date: 2026-12-06
depends: []
upstream: null
---

# 调研：Stage 10 晚写契约门（P-299）

## 1. 现象

近 8 轮 B 站实测（p286…p297）失败 7 次，累计约 13.5 小时空转，失败集中在四类：数据契约 2 次、monitor 常数分 2 次、导入/改名 2 次、标量广播 1 次。其中数据契约两次都是同一形态：

- p292（7353s）与 p296（9248s）：`dataset_shape: AssertionError: dataset must be a mapping, got <本地 dataclass>`；
- p296 的 `data.py` 是**探针修复轮**写回的，修复后重新返回本地 dataclass，静态检查没有再跑。

## 2. 现有机制

| ID | 事实 | 证据 |
|---|---|---|
| F-1 | `validate_data_entry_return` 已存在（数据入口返回本地非映射类即报错），但只接入 `validate_code`，属于生成期校验 | [validator.py](../../researchclaw/experiment/validator.py#L503-L580) / [L619](../../researchclaw/experiment/validator.py#L616-L620) |
| F-2 | 探针修复写入前只做 `compile()`，不跑任何契约门 | [\_code_generation.py](../../researchclaw/pipeline/stage_impls/_code_generation.py#L3700-L3740) |
| F-3 | `_merge_repair_files` 只拒绝“引入陈旧导入”的文件（P-297） | [\_code_generation.py](../../researchclaw/pipeline/stage_impls/_code_generation.py#L365-L387) |
| F-4 | `_new_contract_issues` 覆盖语法/入口/符号/导入，没有数据入口返回契约 | [\_code_generation.py](../../researchclaw/pipeline/stage_impls/_code_generation.py#L492-L536) |
| F-5 | 生成后 `critical_deep` 只含 deep 警告、符号与导入问题 | [\_code_generation.py](../../researchclaw/pipeline/stage_impls/_code_generation.py#L2728-L2742) |

## 3. 缺口

| ID | 缺口 | 影响 |
|---|---|---|
| G-1 | 晚写（探针修复、深度修复、入口/重生成候选）可重新破坏数据入口返回契约 | 探针在 `dataset_shape` 再次失败，前序 2 小时白费 |
| G-2 | 生成后修复轮的问题集不含数据入口契约 | 本可在生成后一轮修掉的问题拖到探针 |
| G-3 | 探针修复没有回归门 | 修复可以引入新的契约回归 |

## 4. 验收（调研层）

| ID | 判据 |
|---|---|
| A-1 | 八轮失败矩阵与代码锚点可核验 |
| A-2 | 数据契约缺口能定位到具体函数与接入点 |
| A-3 | 与 P-293（生成期校验）、P-297（导入回归）边界清晰 |

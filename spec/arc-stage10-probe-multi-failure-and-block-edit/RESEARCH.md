---
id: arc-stage10-probe-multi-failure-and-block-edit-RESEARCH
type: design
version: 1.0
status: verified
date: 2026-12-06
depends: []
upstream: null
---

# 调研：Stage 10 探针批量失败项与块编辑修复（P-300）

## 1. 现象

- p297（9514s）：探针修复轮 1 修 `data.py`，轮 2 修 `methods_adjoint.py`，第三处失败 `methods_base.py` 才暴露时预算已用尽；`data.py`/`main.py` 的整文件修复两次 `truncated_after_escalation`。
- p298（4419s）：`monitors.py` 的探针修复回复截断，重发同一提示后仍然截断，最终产出语法错误（line 503），本轮直接终止。
- 失败链条：每个 monitor 失败要单独一次探针运行才能暴露；大文件整文件重写在 32 768 token 上限下必然截断。

## 2. 现有机制

| ID | 事实 | 证据 |
|---|---|---|
| F-1 | 探针脚本的 monitor 循环遇到第一个失败即 `return`，其余 monitor 不再检查 | [integration_probe.py](../../researchclaw/pipeline/integration_probe.py#L1198-L1303) |
| F-2 | `_next_probe_repair_round` 每轮只返回一个目标文件 | [\_code_generation.py](../../researchclaw/pipeline/stage_impls/_code_generation.py#L156-L175) |
| F-3 | 探针修复走整文件 `code_repair`，截断时重发同一提示 | [\_code_generation.py](../../researchclaw/pipeline/stage_impls/_code_generation.py#L429-L497) |
| F-4 | 已有续写与块编辑能力：`_continue_truncated`、`patch_edit`（符号修复在用） | [\_code_generation.py](../../researchclaw/pipeline/stage_impls/_code_generation.py#L830-L862) / [patch_edit.py](../../researchclaw/pipeline/patch_edit.py#L246-L351) |
| F-5 | `ProbeResult` 只保留首个失败 | [integration_probe.py](../../researchclaw/pipeline/integration_probe.py#L36-L53) |

## 3. 缺口

| ID | 缺口 | 影响 |
|---|---|---|
| G-1 | 一次探针只暴露一个 monitor 失败 | 修复轮次被“修一个、露一个”消耗 |
| G-2 | 修复请求只针对单个文件 | 一轮无法覆盖多个失败文件 |
| G-3 | 大文件探针修复整文件重写 + 截断重发 | 回复必然再次截断，产出半截代码 |

## 4. 验收（调研层）

| ID | 判据 |
|---|---|
| A-1 | 两轮实测证据可核验（p297 串行暴露、p298 截断） |
| A-2 | 三个缺口分别映射到探针脚本、修复轮与修复协议 |
| A-3 | 与 P-293/P-298（预算）、P-236（符号块编辑）边界清晰 |

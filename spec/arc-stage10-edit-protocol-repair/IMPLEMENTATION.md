---
id: arc-stage10-edit-protocol-repair-IMPLEMENTATION
type: design
version: 1.0
status: verified
date: 2026-11-30
depends: [arc-stage10-edit-protocol-repair-DESIGN]
upstream: arc-stage10-edit-protocol-repair-DESIGN
---

# 实施：修复协议改为编辑/补丁模式（P-236）

> 范围按 DESIGN v1.1：D-1..D-9 全部落地；C-2 骨架生成仍顺延 P-237；未部署、未重跑 B 站。

## 1. 改动

| 文件 | 改动 |
|---|---|
| [patch_edit.py#L43](../../researchclaw/pipeline/patch_edit.py#L43) | 新增 `BLOCK_EDIT_MIN_LINES = 400`（D-1 行数阈值） |
| 同上 [#L246](../../researchclaw/pipeline/patch_edit.py#L246) | 新增 `apply_edits`（D-2/D-3）：纯内存应用，四级降级匹配（exact → rstrip → strip → Unicode 标点归一），块级 `_block_parses`，未命中/多匹配/空编辑/无变化/语法错一律 `PatchError` |
| 同上 [#L318](../../researchclaw/pipeline/patch_edit.py#L318) | 新增 `parse_edit_reply`（D-2/D-5）：`@@EDIT`（含 `replace_all`）与 `@@INSERT … after=<def>` 两种块 |
| 同上 [#L421](../../researchclaw/pipeline/patch_edit.py#L421) | 新增 `strip_reply_protocol` / [#L456](../../researchclaw/pipeline/patch_edit.py#L456) `classify_reply`（D-9）：剥离裸围栏与散文前言，回复须为 `edits / files / code` |
| 同上 [#L483](../../researchclaw/pipeline/patch_edit.py#L483) | 新增 `excerpt`（D-8）：≤2 KB、脱敏后写入 trace |
| [code_agent.py#L240](../../researchclaw/pipeline/code_agent.py#L240) | 新增 `_top_level_spans`：D-4 重锚时给出顶层定义行号 |
| 同上 [#L1771](../../researchclaw/pipeline/code_agent.py#L1771) | `_repair_critical_issues` 按行数分流：受影响文件含 ≥400 行者走 `_repair_by_edits` |
| 同上 [#L2012](../../researchclaw/pipeline/code_agent.py#L2012) | 新增 `_repair_by_edits`（D-1/D-2/D-4/D-5/D-6/D-7/D-8/D-9）：编辑协议 prompt、分类、应用、重锚一次、回退阶梯、遥测 |
| 同上 [#L2304](../../researchclaw/pipeline/code_agent.py#L2304) | 新增 `_anchor_retry_block`：第二次请求附当前文件定义行号（D-4） |
| 同上 [#L1995](../../researchclaw/pipeline/code_agent.py#L1995) | 新增 `_note_rejections`：`unaffected_file` 不计入 P-226（D-8） |
| 同上 [#L2389](../../researchclaw/pipeline/code_agent.py#L2389) | `_accept_repair_files` 增 `allowed`（D-8）：范围外 `unaffected_file`、同字节 `no_change`；缺失的 `main.py` 仍可创建 |
| 同上（小文件分支） | D-9 在提取前分类；裸代码回复按单文件接收；trace 增 `protocol / response_excerpt / preamble_stripped` |
| [\_code_generation.py#L646](../../researchclaw/pipeline/stage_impls/_code_generation.py#L646) | 新增 `_repair_large_file_for_symbols`（D-5）：大文件只回 `@@INSERT` 定义，AST 锚点插入后整体校验 |
| 同上 [#L788](../../researchclaw/pipeline/stage_impls/_code_generation.py#L788) | `_repair_one_file_for_symbols` 对大文件改走上述路径，不再回整文件 |

## 2. 协议与口径

修复回复（编辑协议）：

```
@@EDIT data.py [replace_all]
---OLD---
<从当前文件逐字复制的完整块>
---NEW---
<替换块>
@@END

@@INSERT data.py after=load_data
---NEW---
<新增的顶层定义>
@@END
```

- D-1：仅按**行数**分流（`≥400` → 块编辑），因为「跨 ≥2 个顶层单元」在回复前不可知；块级单位由 D-2 的 `_block_parses` 在应用时强制。
- D-9：先剥离裸围栏与散文前言；剥离后仍不是代码/`filename:`/编辑标记才记 `protocol_violation`。因此「前言 + 围栏代码」可恢复，纯散文或畸形编辑块拒收——运行 T 的 `invalid syntax (line 1)` 属于前者。
- D-8：`unaffected_file` 与 `no_change` 都保留旧文件；前者不计入 P-226 连续失败计数（运行 T 每轮都回未改动的 `main.py`）。
- D-6：编辑路径两轮仍无可接受改动时，按文件各发一次整文件请求；该回退仅用于收口，不写半套。

## 3. 测试

| 文件 | 覆盖 |
|---|---|
| [test_patch_edit.py](../../tests/test_patch_edit.py) | 新增 17 例，覆盖 DESIGN §4 验收 1–9：大文件 1 处编辑 ≤2 KB、220 行整文件分层、多匹配拒绝、`replace_all`、仅插入定义、第二个编辑失败不落盘、锚点重锚、大文件整文件回退拒收、小文件整文件成功、无关文件/no-op、纯散文/围栏前言/裸代码 |
| [test_repair_guardrails_fixture.py](../../tests/test_repair_guardrails_fixture.py) | 更新 2 例到 D-8 口径：续写轮必须产生真实改动；交替拒绝用局部变体维持预算 |
| [test_repair_trace.py](../../tests/test_repair_trace.py) | 更新 1 例：范围外 `main.py` 不再并入，断言 `unaffected_file` |
| [test_generation_budget_contract.py](../../tests/test_generation_budget_contract.py) | 更新 2 例：语法坏修复的 `accepted` 为空；续写轮返回真实改动 |
| [test_context_budget.py](../../tests/test_context_budget.py) | 更新 1 例：修复回复需产生字节变化，否则 `no_change` |

## 4. 读数

```
pytest tests/test_patch_edit.py tests/test_repair_guardrails_fixture.py \
       tests/test_repair_trace.py tests/test_codegen_truncation.py \
       tests/test_symbol_recheck.py tests/test_code_agent.py \
       tests/test_context_budget.py tests/test_generation_budget_contract.py \
       tests/test_entrypoint_contract.py tests/test_codegen_evidence.py -q
207 passed
```

```
pytest tests -q
6 failed, 4287 passed, 108 skipped
```

6 项失败均为既有环境类：`test_hitl_advanced::test_shell_hooks`（WinError 193）、
`test_memory_system` 4 项（Keras 3）、`test_rc_sentinel::test_sentinel_script_is_valid_bash`（bash 路径）。

## 5. 边界

- 不改首次生成（C-2 → P-237）、蓝图 schema、出口证据门、sandbox、P-226 止损语义；
- 不复制参考实现代码（Codex 算法只参考，Claude Code 副本只读协议）；
- 未部署 B 站、未启动重跑；运行 T 的现场数值只作为触发证据。

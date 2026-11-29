---
id: arc-stage10-large-file-generation-IMPLEMENTATION
type: design
version: 1.0
status: verified
date: 2026-11-29
depends: [arc-stage10-large-file-generation-DESIGN]
upstream: arc-stage10-large-file-generation-DESIGN
---

# 实施：单文件超出输出预算时的生成与修复（P-235）

> 实施范围按 DESIGN v1.1：C-1 / C-3 / C-4 / C-6 已落地；C-2 / C-5 顺延 P-236。

## 1. 改动

| 文件 | 改动 |
|---|---|
| [\_helpers.py#L868](../../researchclaw/pipeline/_helpers.py#L868) | 新增 `_chat_continuation`（C-4）：把已生成前缀作为 assistant 轮，要求「从断点继续，只输出剩余部分」 |
| [\_code_generation.py#L69](../../researchclaw/pipeline/stage_impls/_code_generation.py#L69) | 新增 `LARGE_FILE_BYTES=12000` / `LARGE_FILE_SYMBOLS=3`（C-1 判据） |
| 同上 [#L560](../../researchclaw/pipeline/stage_impls/_code_generation.py#L560) | 新增 `_is_large_file`、`_continue_truncated`（#L567）、`_ResponseView`（#L602）（C-1/C-4） |
| 同上 [#L671](../../researchclaw/pipeline/stage_impls/_code_generation.py#L671) | `_repair_one_file_for_symbols` 截断改为续写（不再重发同 prompt）；trace 增 `target_bytes / large_file / continuations`（C-6，#L706） |
| [code_agent.py#L2536](../../researchclaw/pipeline/code_agent.py#L2536) | 新增 `CodeAgent._chat_continued`（C-4，保留 `_calls` 计数） |
| 同上 [#L208](../../researchclaw/pipeline/code_agent.py#L208) | 新增 `_splice_continuation`、`_top_level_names`（#L226）（C-3/C-4） |
| 同上 [#L1803](../../researchclaw/pipeline/code_agent.py#L1803) | `_repair_critical_issues` 截断改为续写；trace 增 `continuations` |
| 同上 [#L1965](../../researchclaw/pipeline/code_agent.py#L1965) | `_repair_files_individually` 同样改为续写 |
| 同上 [#L2055](../../researchclaw/pipeline/code_agent.py#L2055) | `_accept_repair_files` 增 `definition_coverage` 守卫（C-3）：原本 ≥3 个顶层定义的文件，修复后必须保留 ≥80% |

## 2. 测试

| 文件 | 覆盖 |
|---|---|
| [test_generation_budget_contract.py](../../tests/test_generation_budget_contract.py) | 新增 `TestContinuationOnTruncation`（前缀作 assistant 轮 + 拼接后含补齐符号）、`TestDefinitionCoverageGuard`（丢一半顶层定义即拒收） |

## 3. 读数

```
pytest tests/test_generation_budget_contract.py tests/test_context_budget.py \
       tests/test_entrypoint_contract.py tests/test_symbol_recheck.py \
       tests/test_boundary_coverage.py -q
115 passed
```

```
pytest tests/test_generation_budget_contract.py -k "ContinuationOnTruncation or DefinitionCoverageGuard" -v
2 passed
```

```
pytest tests -q
6 failed, 4270 passed, 108 skipped, 97 warnings in 282.95s
```

6 项失败均为已知环境类（非本批引入）：`test_hitl_advanced::test_shell_hooks`（WinError 193）、`test_memory_system` 4 项（Keras 3）、`test_rc_sentinel::test_sentinel_script_is_valid_bash`（bash 路径）。本批新增 0 失败，passed 由 4268 增至 4270（+2 新用例）。

红→绿记录：两个新用例在改动前均红（截断会重发同 prompt、空壳文件因行数达标被接受）。

## 4. 现场预期

重跑后截断分支应出现：

```
Stage 10: symbol repair for monitors.py truncated — continuing from 8123 chars
Repair response truncated — continuing
```

不再出现连续四次「truncated — retrying with 32768」；空壳文件应被 `definition_coverage` 拒收并保留旧版。

## 5. 未做

C-2 骨架生成与 C-5 按定义修复顺延 P-236（运行 S 证据表明生成侧正常）；未改预算常量、未部署验证。

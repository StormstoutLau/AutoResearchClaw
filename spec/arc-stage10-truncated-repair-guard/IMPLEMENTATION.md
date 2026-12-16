---
id: arc-stage10-truncated-repair-guard-IMPLEMENTATION
type: design
version: 1.0
status: verified
date: 2026-12-16
depends: [arc-stage10-truncated-repair-guard-DESIGN]
upstream: arc-stage10-truncated-repair-guard-DESIGN
---

# 实施：截断判定 + 合并入口防护 + 5 例测试

> **Spec 步骤**：T1。

## 1. 改动清单

| # | 文件 | 改动 |
|---|---|---|
| 1 | [_code_generation.py](../../researchclaw/pipeline/stage_impls/_code_generation.py) | 新增 `_repair_reply_is_truncated(resp)` 与 `_extract_mergeable_repair_files(content, known_files, resp)`；`project_repair` 与 review-fix 两处合并改走新入口；`project_repair` trace 增 `reason="truncated"` |
| 2 | [test_p375_truncated_repair_guard.py](../../tests/test_p375_truncated_repair_guard.py) | 新增 5 例 |

## 2. 用例对照

| 用例 | 覆盖 |
|---|---|
| `test_parseable_fragment_passes_raw_extractor` | 原始 `_extract_valid_repair_files` 会放行以 `self.use_fre` 结尾的可解析片段（复现缺陷面） |
| `test_truncated_reply_is_rejected_whole` | `truncated=True` ⇒ `_extract_mergeable_repair_files` 返回 `{}`（整包拒绝，不覆盖修复前文件） |
| `test_finish_reason_length_is_treated_as_truncated` | `finish_reason="length"` 同判截断 ⇒ `{}` |
| `test_complete_reply_still_merges` | 非截断回复照常合并（行为不回退） |
| `test_repair_merge_sites_use_the_truncation_guard` | `_execute_code_generation_impl` 源码中 `_extract_mergeable_repair_files(` 出现 ≥2 次（project_repair + review-fix 两处接线） |

## 3. 读数

| 项 | 读数 |
|---|---|
| 新文件 | **5 passed**（0.70 s） |
| 相关回归 `test_codegen_truncation + test_import_resolution + test_late_write_contract_gate + test_entrypoint_contract + test_p374_stage09_plan_recovery` | **98 passed**（2.42 s） |
| 依赖 | 零新增第三方依赖 |

## 4. 回退

回退上述 2 个文件即完全回退；无配置/落盘格式变更。

---
id: arc-stage10-large-file-generation-CHECKLIST
type: design
version: 1.0
status: accepted
date: 2026-11-29
depends: [arc-stage10-large-file-generation-IMPLEMENTATION]
upstream: arc-stage10-large-file-generation-IMPLEMENTATION
---

# 检查表：单文件超出输出预算时的生成与修复（P-235）

| ID | 检查项 | 判据 | 结果 |
|---|---|---|---|
| C-1 | 大文件判据 | `>12 000 B` 或声明符号 ≥3 → `_is_large_file` 为真 | ✅（[_code_generation.py#L560](../../researchclaw/pipeline/stage_impls/_code_generation.py#L560)） |
| C-2 | 骨架先行 | 先生成 imports + 签名骨架再填充 | ⏭ 顺延 P-236（DESIGN v1.1：运行 S 生成侧 433 行/5 类正常） |
| C-3 | 定义覆盖守卫 | 原本 ≥3 个顶层定义、修复后 <80% → `definition_coverage` 拒收 | ✅（[code_agent.py#L2055](../../researchclaw/pipeline/code_agent.py#L2055)；`test_lost_definitions_are_rejected`） |
| C-4 | 截断优先续写 | 第二次调用含 `assistant` 前缀 + 「Continue…」指令，拼接后补齐符号 | ✅（[_helpers.py#L868](../../researchclaw/pipeline/_helpers.py#L868)；`test_continuation_stitches_partial_and_tail`） |
| C-5 | 大文件按定义修复 | 只请求缺失定义的片段 | ⏭ 顺延 P-236（同上） |
| C-6 | 遥测 | trace 含 `target_bytes / large_file / continuations` | ✅（[_code_generation.py#L706](../../researchclaw/pipeline/stage_impls/_code_generation.py#L706)、[code_agent.py#L1883](../../researchclaw/pipeline/code_agent.py#L1883)） |
| C-7 | 回归 | 五套定向 **115 passed**；全量 `6 failed, 4270 passed, 108 skipped`（6 项均为已知环境类） | ✅（IMPLEMENTATION §3） |
| C-8 | 范围诚实 | DESIGN v1.1 记录 C-2/C-5 顺延 P-236 及理由 | ✅（DESIGN v1.1 顶部） |

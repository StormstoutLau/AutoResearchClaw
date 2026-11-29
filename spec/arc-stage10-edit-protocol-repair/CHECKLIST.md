---
id: arc-stage10-edit-protocol-repair-CHECKLIST
type: design
version: 1.0
status: accepted
date: 2026-11-30
depends: [arc-stage10-edit-protocol-repair-IMPLEMENTATION]
upstream: arc-stage10-edit-protocol-repair-IMPLEMENTATION
---

# 检查表：修复协议改为编辑/补丁模式（P-236）

| ID | 检查项 | 判据 | 结果 |
|---|---|---|---|
| C-1 | 33.9 KB / 500+ 行修 1 处 | 只回函数块、输出 ≤2 KB、`edits_applied=1`、定义数不变、`ast.parse` 通过、字节差 <2 KB | ✅（[patch_edit.py#L246](../../researchclaw/pipeline/patch_edit.py#L246)；`test_01_large_file_gets_a_small_block_edit`） |
| C-2 | 220 行文件修 1 处 | 分层判为 `whole_file`，仍过 no-op 与 `ast.parse` | ✅（[patch_edit.py#L129](../../researchclaw/pipeline/patch_edit.py#L129)；`test_02_small_file_uses_whole_file_protocol`、`test_08_no_op_reply_is_rejected`） |
| C-3 | 锚点缺失 | 首轮不写盘；用当前文件定义行号重锚后第二轮成功；trace 记 `anchor_events` / `anchor_fallbacks=1` | ✅（[code_agent.py#L2012](../../researchclaw/pipeline/code_agent.py#L2012)；`test_03_anchor_missing_reanchors_once`） |
| C-4 | 多匹配未开 `replace_all` | 拒收 `multiple_matches`，不误改；显式 `replace_all` 才全改 | ✅（[patch_edit.py#L246](../../researchclaw/pipeline/patch_edit.py#L246)；`test_04_multiple_matches_are_rejected`、`test_04_replace_all_is_explicit`） |
| C-5 | 只新增顶层定义 | `@@INSERT after=<def>` 按 AST 插入，其余字节不变 | ✅（[patch_edit.py#L246](../../researchclaw/pipeline/patch_edit.py#L246)；`test_05_insert_only_changes_the_insertion`） |
| C-6 | 第二个编辑失败 | 不落盘半套；`apply_edits` 抛错且源文本不变 | ✅（`test_06_second_edit_failure_keeps_the_first_off_disk`） |
| C-7 | 大文件回整文件 | 记 `protocol_violation` 拒收；回退阶梯只发一次整文件请求 | ✅（[code_agent.py#L2012](../../researchclaw/pipeline/code_agent.py#L2012)；`test_07_large_whole_file_reply_is_a_protocol_violation`、小文件 `test_07_small_whole_file_reply_still_works`） |
| C-8 | 无关文件 / 无改动 | `unaffected_file` / `no_change` 拒收；前者不计入 P-226 | ✅（[code_agent.py#L2389](../../researchclaw/pipeline/code_agent.py#L2389)、[#L1995](../../researchclaw/pipeline/code_agent.py#L1995)；`test_08_unaffected_file_and_no_change_are_rejected`、`test_08_no_op_reply_is_rejected`） |
| C-9 | 围栏 / 前言 | 剥离后仍非代码/`filename:`/编辑标记 → `protocol_violation`；前言 + 围栏可恢复，裸代码按单文件接收 | ✅（[patch_edit.py#L421](../../researchclaw/pipeline/patch_edit.py#L421)；`test_09_prose_only_reply_is_protocol_violation`、`test_09_preamble_is_stripped_and_recovered`、`test_09_bare_code_reply_is_accepted_for_one_file`） |
| C-10 | 回归 | 十套定向 **207 passed**；全量 `6 failed, 4287 passed, 108 skipped`（6 项均为已知环境类） | ✅（IMPLEMENTATION §4） |
| C-11 | 范围诚实 | C-2 骨架生成顺延 P-237；未部署、未重跑；D-1「跨 ≥2 单元」由块级校验在应用时强制 | ✅（IMPLEMENTATION §2、§5） |

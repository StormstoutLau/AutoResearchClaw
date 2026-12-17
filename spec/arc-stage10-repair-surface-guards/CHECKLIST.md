---
id: arc-stage10-repair-surface-guards-CHECKLIST
type: design
version: 1.1
status: accepted
date: 2026-12-17
depends: [arc-stage10-repair-surface-guards-IMPLEMENTATION]
upstream: arc-stage10-repair-surface-guards-IMPLEMENTATION
---

# 验收清单：G-1 结构保全 / G-2 类内 anchor（P-377）+ G-3 预验事务 / G-4 回归可观测（P-384）

> **Spec 步骤**: Step 7-8, Step 10。逐项绑定 E1 证据。
> **Feature**: arc-stage10-repair-surface-guards（P-377 验收见 §1-§5；P-384 验收见 §6-§7）

## 1. 功能验收

| # | 验收项 | 证据 | 结论 |
|---|---|---|---|
| C-1 | 类替换丢方法 ⇒ `_replace_symbol` 返回 `None` | `test_replace_symbol_rejects_method_loss` | ✅ |
| C-2 | 类替换丢基类（`nn.Module`）⇒ 返回 `None` | `test_replace_symbol_rejects_base_class_loss` | ✅ |
| C-3 | 类替换丢类属性 ⇒ 返回 `None` | `test_replace_symbol_rejects_class_attribute_loss` | ✅ |
| C-4 | 保留 bases/methods/attrs 且允许新增方法/改 body ⇒ 接受 | `test_replace_symbol_accepts_preserved_surface_and_additions` | ✅ |
| C-5 | 顶层函数替换维持 P-311 原语义 | `test_replace_symbol_keeps_function_replacement_behaviour` | ✅ |
| C-6 | `_probe_symbol_repair` 收到丢表面的类回复 ⇒ 返回 `None`（不写盘） | `test_probe_symbol_repair_rejects_surface_regression`（monkeypatch `_request_repair_response`） | ✅ |
| C-7 | `@@INSERT after=Class.method` 插入到该类同级方法位置 | `test_patch_edit_insert_after_dotted_class_method` | ✅ |
| C-8 | `@@INSERT after=<唯一裸类成员名>` 解析成功 | `test_patch_edit_insert_after_unique_bare_method_anchor` | ✅ |
| C-9 | 裸名在多个类重复 ⇒ `anchor_missing` 拒绝 | `test_patch_edit_bare_method_anchor_ambiguous_raises` | ✅ |
| C-10 | 顶层 anchor 行为不变 | `test_patch_edit_insert_after_top_level_still_works` + `test_patch_edit` 既有 10 场景 | ✅ |
| C-11 | `_probe_block_edit_repair` 走通类内方法 anchor（p375 现场形态） | `test_probe_block_edit_repair_supports_class_method_anchor` | ✅ |

## 2. 测试与回归

| 项 | 读数 |
|---|---|
| 新文件 `test_p377_repair_surface_guards.py` | **11 passed**（0.83 s）；红→绿记录 `7 failed, 4 passed` → `11 passed`（见 IMPLEMENTATION §4） |
| 相关回归 `test_p311 + test_patch_edit + test_probe_multi_failure + test_p375 + test_codegen_truncation + test_p316` | **73 passed**（1.57 s） |
| 依赖 | 零新增第三方依赖 |

## 3. 与 DESIGN 的偏差（已回写 §9.3）

| # | 偏差 | 处置 |
|---|---|---|
| V-1 | G-1 落在 `_replace_symbol` 而非 `_probe_symbol_repair` 外层 | DESIGN §9.1/§9.3 记录；覆盖所有调用者、函数替换不变 |
| V-2 | G-2 增加唯一裸类成员名回退 | DESIGN §9.2/§9.3 记录；对应 p375 现场 `after=_bool_mask` 形态，歧义拒绝 |

## 4. 未覆盖与风险

| # | 事项 | 处置 |
|---|---|---|
| O-1 | C 站现场 Stage 10 重跑未做 | 部署 `arc-p377-src` 后重跑（复用 p375 stage-09 计划，另起 run）验证不再出现 BaseMonitor 丢方法写盘 |
| O-2 | G-3/G-4 已于 P-384 实施（见 §6）；G-5（经验指南/事件账本）仍未实施 | G-5 按 DESIGN §7 后续批（P-C）与 D-2 形态待定；本批不改 probe 主循环以外阶段 |
| O-3 | 结构保全只覆盖 `_replace_symbol` 的类替换；模型自行改变方法签名/属性类型不在本批判据 | 属更广语义 diff，留待后续；当前只守「成员/基类/属性存在性」 |

## 5. 回退确认

回退 IMPLEMENTATION §2 的 3 个文件改动即完全回退（无配置/schema/门禁变化）。

## 6. P-384 验收（G-3 + G-4）

| # | 验收项 | 证据 | 结论 |
|---|---|---|---|
| C-12 | 步骤状态映射与失败集合：`steps[*].ok=False` 与 `probe.failed_step` 均进入失败集合 | `test_step_maps_detect_regressions_and_fixes` | ✅ |
| C-13 | 候选让先前通过步骤失败（含步骤丢失）⇒ 判为回归；先前失败转 ok ⇒ 判为修复 | `test_step_maps_detect_regressions_and_fixes` | ✅ |
| C-14 | 候选写入 `exp_dir` 的临时副本跑 probe，接受时原 `exp_dir` 文件不变；摘要 `sha256:` 前缀 | `test_validate_accepts_fix_without_regression_and_keeps_exp_dir_untouched` | ✅ |
| C-15 | 候选引入回归 ⇒ 拒绝（`reason="regression"`）、回滚（原文件不变）、`diff` 含回归步骤 | `test_validate_rejects_regression_and_rolls_back` | ✅ |
| C-16 | 未进展/超时/runner 异常均拒绝（`no_progress`/`timeout`/`probe_error`），不写盘 | `test_validate_rejects_no_progress_timeout_and_error` | ✅ |
| C-17 | 预验摘要落 `repair_trace.jsonl`（phase=`probe_candidate_preflight`，含 `verdict*`/`candidate_digest`/`steps_before`/`steps_after`/`elapsed_sec`，`accepted`/`rejected` 仍为文件列表） | `test_preflight_helper_records_trace_row` | ✅ |
| C-18 | 对齐硬失败（如 `core_monitor_missing`）以 `Alignment hard failures:` 进入修复 issue 文本；probe 循环先预验后写盘且 trace 记 `failed_steps`/`alignment_hard_failures` | `test_probe_issues_with_alignment_surfaces_hard_codes` + `test_probe_repair_loop_uses_preflight_guard` | ✅ |

## 7. P-384 偏差与回退

| # | 偏差 | 处置 |
|---|---|---|
| V-3 | `CandidateVerdict.as_dict()` 的布尔/原因键以 `verdict`/`verdict_accepted`/`verdict_reason` 命名 | 避免覆盖 `repair_trace.record()` 的 `accepted`/`rejected`（文件列表）与 `reason`；DESIGN §10.2 |
| V-4 | 接受判据 = 至少修复一个先前失败步骤且无 pass→fail 回归，允许仍有其它失败步骤 | 多轮修复可继续推进；timeout/异常按拒绝；DESIGN §10.2 |
| V-5 | 每候选一次临时副本 probe，整轮回合仍走既有整轮复跑；`PROBE_CANDIDATE_PREFLIGHT=False` 一键回退 | 单次超时复用 `PROBE_CANDIDATE_TIMEOUT_SEC=180`；DESIGN §10.2 |
| V-6 | 对齐硬失败仅文本附注 + trace 字段，未改 alignment 门 warn 语义 | 不改门禁/退出类；DESIGN §10.2 |

回退确认：回退 IMPLEMENTATION §7.2 各回退点（删除新模块与新测试、移除 `_code_generation.py` 接线）即完全回退；无配置/schema/门禁变化。未实施：G-5、C 站现场 run、D-1 现场读数。

---
id: arc-stage10-repair-surface-guards-CHECKLIST
type: design
version: 1.0
status: accepted
date: 2026-12-16
depends: [arc-stage10-repair-surface-guards-IMPLEMENTATION]
upstream: arc-stage10-repair-surface-guards-IMPLEMENTATION
---

# 验收清单：G-1 结构保全 / G-2 类内 anchor（P-377）

> **Spec 步骤**: Step 7-8, Step 10。逐项绑定 E1 证据。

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
| O-2 | G-3/G-4/G-5 未实施：probe 候选预验、回归 trace、经验指南/事件账本 | 按 DESIGN §7 后续批次（P-B/P-C）；本批不改 probe 主循环 |
| O-3 | 结构保全只覆盖 `_replace_symbol` 的类替换；模型自行改变方法签名/属性类型不在本批判据 | 属更广语义 diff，留待后续；当前只守「成员/基类/属性存在性」 |

## 5. 回退确认

回退 IMPLEMENTATION §2 的 3 个文件改动即完全回退（无配置/schema/门禁变化）。

---
id: arc-stage10-blueprint-size-budget-CHECKLIST
type: design
version: 1.0
status: accepted
date: 2026-11-30
depends: [arc-stage10-blueprint-size-budget-IMPLEMENTATION]
upstream: arc-stage10-blueprint-size-budget-IMPLEMENTATION
---

# 检查表：蓝图层单文件规模预算（P-238）

| ID | 检查项 | 判据 | 结果 |
|---|---|---|---|
| C-1 | `max_lines` 优先 | `{"max_lines": 600}` → 600 | ✅（`test_declared_max_lines_wins`） |
| C-2 | 非法值回落 | `max_lines="many"` + 1 函数 + 3 行伪代码 → 35 | ✅（`test_invalid_max_lines_falls_back_to_promise`） |
| C-3 | 符号数可跨阈值 | 32 个函数 → >400 | ✅（`test_many_symbols_cross_the_budget`） |
| C-4 | 类方法计入 | 1 类 + 33 方法 → >400 | ✅（`test_nested_methods_are_counted`） |
| C-5 | 超限文件被识别 | 401 行 → 1 条信号；400 行 → 0 | ✅（`test_over_budget_file_is_flagged` / `test_exactly_at_budget_is_not_flagged`） |
| C-6 | 无名/非映射条目跳过 | `["config.py", {"max_lines": 600}, {"name": ""}]` → 0 | ✅（`test_unnamed_or_non_mapping_entries_are_skipped`） |
| C-7 | 拆分成功并落盘 | 3 文件、`size_split` 步骤、`architecture_spec.yaml` 与 `blueprint_size.json` 同步 | ✅（`test_oversized_blueprint_is_split_and_persisted`） |
| C-8 | 不可解析回退 | 原 2 文件保留，`blueprint_size_split=failed`，无 `size_split` 步骤 | ✅（`test_unparsable_split_keeps_the_original`） |
| C-9 | 拆后仍超限回退 | 原蓝图保留，`oversize_after_split` 记残余 | ✅（`test_still_oversized_split_keeps_the_original`） |
| C-10 | 未超限零额外调用 | 单次 LLM 调用，无 `oversize_planned` | ✅（`test_blueprint_within_budget_costs_no_extra_call`） |
| C-11 | 实际行数超限入遥测 | 450 行 → `oversize_actual` | ✅（`test_over_line_budget_is_recorded`） |
| C-12 | 实际 token 超限入遥测 | 单行 60k 字符 → `est_tokens > 12k` | ✅（`test_over_token_budget_is_recorded`） |
| C-13 | 正常模块不记录 | 1 行代码 → 无 `oversize_actual` | ✅（`test_module_within_budget_is_not_recorded`） |
| C-14 | 顺序生成更新遥测 | 450 行模块生成后 `blueprint_size.json` 含 `oversize_actual` | ✅（`test_sequential_generation_updates_the_artifact`） |
| C-15 | prompt 含规则 | 含 `PER-FILE SIZE BUDGET`、`400 lines`、`12k`、`max_lines` | ✅（`test_prompt_states_the_per_file_budget`） |
| C-16 | 相关回归无退化 | 十套定向 **202 passed** | ✅ |
| C-17 | 全量回归 | `pytest tests -q` **6 failed / 4303 passed / 108 skipped**（失败项均为已知环境类） | ✅ |
| C-18 | 软门语义未变 | 拆分失败不抛错，生成继续；`_module_line_budget` 仍只提示 | ✅（读码 #L674-L706、#L1380-L1392） |

## 算术

| 段 | 通过 | 待现场 |
|---|---|---|
| 估算 | 4（C-1..C-4） | 0 |
| 信号 | 3（C-5..C-6） | 0 |
| 拆分 | 4（C-7..C-10） | 0 |
| 实际遥测 | 4（C-11..C-14） | 0 |
| prompt | 1（C-15） | 0 |
| 回归/语义 | 3（C-16..C-18） | 0 |
| **合计** | **19 项** | **0** |

## 边界

- 估算基于蓝图声明，模型可在生成时无视 `max_lines`；实际超限由 `oversize_actual` 事后记录。
- 拆分只尝试一次；模型不遵从即保留原蓝图，不阻断（P-210 D-6）。
- 阈值是常量，未做成配置项；调整需改代码并重跑本清单。
- 未部署 B 站、未重跑 Stage 10；现场效果需下次运行观察 `blueprint_size.json`。

---
id: arc-stage10-repair-surface-guards-IMPLEMENTATION
type: design
version: 1.0
status: verified
date: 2026-12-16
depends: [arc-stage10-repair-surface-guards-DESIGN, arc-stage10-repair-surface-guards-RESEARCH]
upstream: arc-stage10-repair-surface-guards-DESIGN
---

# 实施：G-1 符号替换结构保全 + G-2 类内方法级 anchor

> **Feature**: arc-stage10-repair-surface-guards（P-377 T1 实施批）
> **创建日期**: 2026-12-16
> **状态**: verified（G-1/G-2 已实施；G-3..G-5 未实施）
> **Spec 步骤**: Step 5-6 / Step 9
> **基于设计**: [DESIGN.md](./DESIGN.md) §3.1-§3.2、§9
> **基于调研**: [RESEARCH.md](./RESEARCH.md) §3.1.2

---

## 1. 实施概述

P-377（T1）只实施 P-376 设计中的 **G-1 符号替换结构保全校验** 与 **G-2 类内方法级 anchor**。目标是阻止 p375 现场暴露的机制缺口：`_probe_symbol_repair` 整类重写后静默丢失 `nn.Module` 基类与 helper 方法；以及 `@@INSERT after=` 只解析顶层定义导致类内方法 `_bool_mask` 不可达。零新增第三方依赖；不改 U-1..U-5、P-373..P-375 语义；不改 pre-commit/CI 门禁。

## 2. 改动清单

| # | 文件 | 改动 |
|---|---|---|
| 1 | [_code_generation.py](../../researchclaw/pipeline/stage_impls/_code_generation.py) | 新增 `_class_surface`（[L825-855](../../researchclaw/pipeline/stage_impls/_code_generation.py#L825-L855)）与 `class_surface_regressions`（[L857-884](../../researchclaw/pipeline/stage_impls/_code_generation.py#L857-L884)）；`_replace_symbol`（[L886-935](../../researchclaw/pipeline/stage_impls/_code_generation.py#L886-L935)）在 `_is_parseable` 后校验类表面，丢失则 WARN + 返回 `None`；`_probe_symbol_repair` 重写提示加保留基类/方法/属性要求；`_probe_block_edit_repair` 协议提示改为 `<definition name or Class.method>`（[L787](../../researchclaw/pipeline/stage_impls/_code_generation.py#L787)） |
| 2 | [patch_edit.py](../../researchclaw/pipeline/patch_edit.py) | 新增 `_definition_nodes` / `_resolve_insert_anchor`（[L206-248](../../researchclaw/pipeline/patch_edit.py#L206-L248)）：支持 `Class.method` 点分路径、嵌套类路径、唯一裸类成员回退、歧义报错；`_insert_after`（[L250-287](../../researchclaw/pipeline/patch_edit.py#L250-L287)）对类成员 anchor 做 dedent + 按 `col_offset` 缩进并作为同级类成员插入；顶层 anchor 行为不变 |
| 3 | [test_p377_repair_surface_guards.py](../../tests/test_p377_repair_surface_guards.py) | 新增 11 例（G-1 6 例 + G-2 5 例） |

## 3. 接口与回退点

| 接口 / 行为 | 实现要点 | 回退点 |
|---|---|---|
| `_class_surface(code, symbol) -> dict \| None` | 顶层 `ClassDef` 的 `bases`（含 `keywords`）、方法名集合、`Assign/AnnAssign` 类属性集合 | 删除函数 + 恢复 `_replace_symbol` 调用行 |
| `class_surface_regressions(before, after, symbol) -> list[str]` | 非类目标返回 `[]`；类目标检查 after 仍为同名类且 before 的 bases/methods/attrs 为 after 子集；返回人类可读回归码 | 同上；或仅移除 `_replace_symbol` 中调用 |
| `_replace_symbol` 结构保全 | 在 `_is_parseable(merged)` 后调用；有回归则 `logger.warning(...)` 并返回 `None` | 删除调用即回到 P-311 原行为 |
| `_resolve_insert_anchor(tree, anchor) -> ast.AST \| None` | 顶层优先；点分逐层类体解析；裸名唯一类成员回退；多命中抛 `PatchError("anchor_missing", ...)` | 恢复旧 `_insert_after` 的顶层循环 |
| `_insert_after` 类成员缩进 | `col_offset > 0` 时 `dedent` + 按 anchor 缩进前缀；否则原样 block | 同上 |

## 4. TDD 红→绿记录（Step 9）

| 阶段 | 命令 | 读数 |
|---|---|---|
| **红**（先写测试，未改实现） | `python -m pytest tests/test_p377_repair_surface_guards.py -q` | **7 failed, 4 passed**（0.95 s）：method/base/attr loss 未拒绝、`_probe_symbol_repair` 回归未拒绝、dotted/bare class anchor `anchor_missing`、probe block edit 返回 None |
| **绿**（实现后） | 同上 | **11 passed**（0.83 s） |
| **相关回归** | `pytest tests/test_p311_probe_symbol_repair.py tests/test_patch_edit.py tests/test_probe_multi_failure.py tests/test_p375_truncated_repair_guard.py tests/test_codegen_truncation.py tests/test_p316_repair_scope.py -q` | **73 passed**（1.57 s） |

## 5. 低效操作排除

| 潜在低效 | 排除措施 |
|---|---|
| 每次类替换额外完整解析整文件多次 | 仅当 `_replace_symbol` 已解析 source/replacement 后，对已拼好的 `merged` 做两次轻量 `ast.parse`（毫秒级；只发生在 probe 符号修复路径） |
| 类成员搜索 O(类数 × 成员数) | 仅在顶层未命中且 anchor 无点时触发；单文件类/成员数有限；`_definition_nodes` 单次遍历 |
| 既有整文件/块编辑路径回退风险 | 顶层 `@@INSERT` 走原逻辑；类成员分支仅在 `col_offset > 0` 时追加缩进；回归 73 例覆盖 |

## 6. 未覆盖与回退

- **未实施**：G-3（候选 probe 事务化预验）、G-4（回归识别 / trace 扩展）、G-5（经验指南与事件账本）；D-1/D-2 保持开放（DESIGN §8/§9.3）。
- **未做**：C 站现场 Stage 10 重跑（部署 `arc-p377-src` 后执行，见 CHECKLIST O-1）。
- **回退**：回退 `_code_generation.py` 中 `_class_surface`/`class_surface_regressions`/`_replace_symbol` 校验/两处提示词、`patch_edit.py` anchor 解析与缩进、删除 `tests/test_p377_repair_surface_guards.py` 即完全回退；无配置/schema 变更。

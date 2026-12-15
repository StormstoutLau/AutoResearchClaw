---
id: arc-stage10-skills-overlay-CHECKLIST
type: design
version: 1.0
status: accepted
date: 2026-12-16
depends: [arc-stage10-skills-overlay-IMPLEMENTATION]
upstream: arc-stage10-skills-overlay-IMPLEMENTATION
---

# 验收清单：Stage 10 技能 overlay

> **Spec 步骤**：T1。逐项绑定 E1 证据。

## 1. 功能验收

| # | 验收项 | 证据 | 结论 |
|---|---|---|---|
| C-1 | 开关关闭时不调用 builder（无副作用） | `test_overlay_is_skipped_when_disabled`（断言 builder 未被调用） | ✅ |
| C-2 | 开启时返回 builder 输出 | `test_overlay_returns_builder_output` | ✅ |
| C-3 | 超限截断到 cap 且带可见标记 | `test_overlay_is_truncated_to_the_cap` | ✅ |
| C-4 | `max_chars=0` 关闭截断 | `test_overlay_cap_zero_disables_truncation` | ✅ |
| C-5 | builder 异常被吞掉并返回空（不中断生成） | `test_overlay_failure_is_swallowed` | ✅ |
| C-6 | 两段皆空时 prompt 逐字节不变（零回归） | `test_empty_overlay_keeps_prompt_unchanged` | ✅ |
| C-7 | 拼接顺序：contract 在前、skills 在后 | `test_contract_block_precedes_skills` | ✅ |
| C-8 | 仅 skills 时追加在 base 之后 | `test_skills_only_appends_after_base` | ✅ |
| C-9 | Stage 10 是唯一此前无 overlay 的阶段，本批已接通 | [RESEARCH §1](RESEARCH.md) 的 grep 证据；[`_code_generation.py` L2643-2677](../../researchclaw/pipeline/stage_impls/_code_generation.py#L2643-L2677) | ✅ |
| C-10 | 配置项默认开启且有上界 | [config.py L747-752](../../researchclaw/config.py#L747-L752)、L1789-1792 | ✅ |
| C-11 | **蓝图 prompt 也注入 overlay**（P-359 关闭 O-1）：Phase 1 经同一拼接函数追加，且在任何额外块非空时重建 prompt | [code_agent.py L745-756](../../researchclaw/pipeline/code_agent.py#L745-L756)；静态守卫 `test_blueprint_phase_composes_overlay` | ✅ |

## 2. 测试与回归

| 项 | 读数 |
|---|---|
| 新增用例 | 8 passed |
| Stage 10 全套 | 189 passed |
| 配置与执行器 | 219 passed |
| 依赖 | 零新增第三方依赖 |

## 3. 未覆盖与后续

| # | 事项 | 处置 |
|---|---|---|
| O-1 | ~~**蓝图 prompt 未接**（只接了单文件 prompt）~~ → **已由 P-359 关闭**：Phase 1 经同一拼接函数注入，静态守卫防接线回退（见 §1 C-11、IMPLEMENTATION §6） | 已关闭 |
| O-2 | resume 复用的 digest 不含 overlay ⇒ 技能变化不会使已生成模块失效；**蓝图缓存键同样不含 overlay**（P-359 明确选择） | 有意保守：技能是建议性的，不应使已通过校验的模块重生成；若需强制重生成，改 `prompt_version` 即可 |
| O-3 | 未验证技能注入是否提升生成质量 | B-35 §3 明确「每级都须以可测量指标验证」；本批只保证「注入可见且可测」，质量读数需 B 站现场（skill 命中率 / 门禁失败码分布） |
| O-4 | MCP 出站接线仍未做（`connect_external_servers` 无调用者） | B-35 P2/P3 范畴，另批 |
| O-5 | 无「技能正文实际进入 prompt」的端到端断言（只有拼接函数单测） | 端到端需构造 `_CodeAgent` 全流程；当前以纯函数覆盖拼接正确性，风险可控 |

## 4. 回退确认

删除两个配置项、`_stage10_skills_overlay`、`skills_overlay` 参数与 8 个用例即可回退；空 overlay 路径返回原 prompt 对象，故回退后行为逐字节一致。

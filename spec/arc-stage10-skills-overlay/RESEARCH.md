---
id: arc-stage10-skills-overlay-RESEARCH
type: design
version: 1.0
status: verified
date: 2026-12-16
depends: [arc-stage10-tooling-and-skills-RESEARCH, arc-evidence-verification-split-CHECKLIST]
upstream: arc-master-roadmap
---

# 调研：Stage 10 接入匹配技能 overlay（B-35 P1）

> **Spec 步骤**：T1（改运行时 + 测试）。
> **来源**：[B-35 登记](../arc-stage10-tooling-and-skills/RESEARCH.md)、[B-42 §9.2](../arc-identifiability-gates-and-forced-tooling/RESEARCH.md#92-q-3--r-1--r-3-裁决2026-12-15-第二轮修订p-353-取证后)。
> **任务**：P-358。

## 1. 问题

B-35 登记的「skills 标注适用 Stage 10 却未进入生成链」，本轮取证确认仍然成立，且比原记录更彻底：

| 事实 | 证据 |
|---|---|
| `_get_evolution_overlay` 被 12+ 个阶段调用（topic_init / synthesis / paper_* / literature_* / review_* …） | `pipeline/_helpers.py` L1001；调用点见 `stage_impls/*` |
| **Stage 10 不在调用列表中** | `grep _get_evolution_overlay` 无 `code_generation` 命中 |
| `_code_generation.py` 中 `skill` 仅命中两处无关文案（"ColliderAgent skills"） | L2196、L2279 |
| `_CodeAgent.__init__` 无 skills 参数 | `code_agent.py` L497-507 |
| 内置 skills 标注 `applicable-stages: "10"`，匹配引擎支持按名解析 | `skills/schema.py` L21（`"code_generation": 10`）、`skills/matcher.py` L18-22 |

结论：**Stage 10 是唯一完全没有 overlay 的阶段**——进化经验、MetaClaw 技能、匹配技能三者都进不去生成 prompt。

## 2. 影响

- 生成模型只能依赖自身先验，无法使用仓库内置的领域技能（如 `data-loading`）。
- B-42 的 Q-3′ 强制取证要求「不熟悉即检索」，而 Stage 10 的提示层没有任何技能注入点，形成能力断层。
- 与其它阶段行为不一致：同一套 registry 在 Stage 7/9/16 生效、在 Stage 10 静默失效。

## 3. 可复用面（不新建机制）

| 组件 | 复用方式 |
|---|---|
| `_helpers._get_evolution_overlay(run_dir, stage_name, config, topic)` | 直接调用，`stage_name="code_generation"` |
| `SkillRegistry.match(context, stage)` | 内部已由 overlay 调用；`_resolve_stage` 支持名称 → 数字 |
| `SkillRegistry.export_for_prompt(skills, max_chars=4000)` | 内部已限长 |
| `EvolutionStore.build_overlay(..., max_lessons=5)` | 内部已限条数 |

因此本批**不新增 skill 加载 / 匹配 / 渲染逻辑**，只补「Stage 10 调用点」与「prompt 拼接点」。

## 4. 外部依据

| # | 来源 | Layer | 用途 |
|---|---|---|---|
| S-1 | [B-35 登记 §3 分级处置](../arc-stage10-tooling-and-skills/RESEARCH.md#3-分级处置待进一步分析) | T1（仓内） | P1「skills 接入 CodeAgent」的原始判据：skill 命中率 / prompt 含 skill 正文 |
| S-2 | [findings §8.4](../arc-identifiability-preflight-findings/RESEARCH.md#84-e-a4-有界循环与降级) | T1（仓内） | Stage 10 已有工具循环接线，技能注入是其提示层补充 |
| S-3 | ReAct（arXiv:2210.03629） | T1 | 外部知识与动作可抑制幻觉；技能文本属提示层知识 |
| S-4 | Toolformer（arXiv:2302.04761） | T1 | 模型可从少量示范学会调用外部能力 |

## 5. 非目标

- 不做 MCP 出站接线（`connect_external_servers` 仍无调用者，另批）。
- 不做 tool-calling 循环改造（已有 `run_tool_loop`，P-313 已接线）。
- 不改 Stage 10 的任何门禁或 evidence 语义。
- 不保证技能一定提升生成质量：本批只保证「注入可见且可测」，质量需现场读数验证（见 O-3）。

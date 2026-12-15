---
id: arc-stage10-skills-overlay-DESIGN
type: design
version: 1.0
status: verified
date: 2026-12-16
depends: [arc-stage10-skills-overlay-RESEARCH]
upstream: arc-stage10-skills-overlay-RESEARCH
---

# 设计：Stage 10 技能 overlay 的三个接点

> **Spec 步骤**：T1。依据 [RESEARCH](RESEARCH.md) §3 的「复用而非新建」。

## 1. 接点

| # | 层 | 内容 |
|---|---|---|
| 1 | 配置 | `experiment.stage10_skills_overlay`（默认 `True`）、`experiment.stage10_skills_max_chars`（默认 `1200`，clamp 0..8000） |
| 2 | Stage 10 入口 | 新增 `_stage10_skills_overlay(run_dir, config)`：调 `_get_evolution_overlay(run_dir, "code_generation", config=config, topic=...)`，按 cap 截断 |
| 3 | CodeAgent | `__init__(..., skills_overlay="")` 存字段；单文件 prompt 经 `_compose_module_prompt_parts(base.user, contract_block, overlay)` 拼接 |

## 2. 拼接顺序与零回归

```
user = base.user
     + ("\n\n" + contract_block if contract_block else "")
     + ("\n\n" + overlay        if overlay        else "")
```

| 情形 | 结果 |
|---|---|
| contract 与 overlay 均空 | 返回**原对象**（逐字节不变） |
| 仅 contract | 与 P-340 行为一致（`base.user + "\n\n" + contract`） |
| 仅 overlay | `base.user + "\n\n" + overlay` |
| 两者都有 | contract 在前、skills 在后 |

抽成模块级纯函数 `_compose_module_prompt_parts`，使拼接可被单测覆盖（原逻辑嵌在嵌套函数里不可测）。

## 3. 预算与降级

| 策略 | 说明 |
|---|---|
| 上界 | `max_chars` 默认 1200（远低于 registry 自身的 4000 上限），因为 Stage 10 prompt 已受 P-266 压缩与 B-34 文件预算约束 |
| 截断标记 | 超限时追加 `… (skills overlay truncated)`，使截断可见而非静默 |
| `max_chars=0` | 关闭截断（保留完整 overlay），用于诊断 |
| 关闭开关 | `stage10_skills_overlay=False` ⇒ 完全不调用 builder（不产生副作用，也不耗时） |
| 异常 | builder 抛错 ⇒ 返回空串 + `logger.debug`；技能是建议性的，**不得**中断代码生成 |

## 4. 不变式

- I-1 空 overlay ⇒ prompt 逐字节不变（零回归）。
- I-2 技能失败不得中断生成（异常吞掉并记 debug）。
- I-3 截断可见（标记存在）。
- I-4 不新增 skill 加载 / 匹配 / 渲染逻辑（复用 `_helpers` 与 registry）。

## 5. 风险

| 风险 | 缓解 |
|---|---|
| prompt 膨胀影响生成质量 | 默认 1200 上限；可配置；可整关 |
| 技能文本与蓝图指令冲突 | 技能作为附加段落在 contract block 之后，蓝图与契约优先级不变 |
| 关闭开关被误设为字符串 | `bool(...)` 规范化；字符数经 `_safe_int` + clamp |
| 缓存键未含 overlay（resume 复用旧文件） | 现有 resume digest 基于 file_spec + 依赖代码 + prompt version；overlay 变化不在其内 ⇒ 见 O-2 登记 |

## 6. 非目标

不改 MCP、不改 tool loop、不改门禁、不改 evidence 语义。

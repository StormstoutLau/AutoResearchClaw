---
id: arc-stage10-structured-lessons-RESEARCH
type: design
version: 1.0
status: verified
date: 2026-12-07
depends: []
upstream: null
---

# 调研：失败即落结构化 lessons（P-306）

## 1. 问题

P-305 缺口 B-1/B-2/B-3：

1. `extract_lessons` 只在整条流水线结束时调用（[runner.py](../../researchclaw/pipeline/runner.py#L1506-L1513)），单阶段 run 或中止 run 不写任何新 lesson；
2. lesson 只有 `stage/category/severity/description/timestamp`，描述截断 300 字（[evolution.py](../../researchclaw/evolution.py#L88-L113)），无法回答「哪个文件、哪个符号、哪道门禁」；
3. CodeAgent 路径只用 `_cross_run_contract_rules` 读兄弟 run，修复轮看不到本 run 已经记录的失败（[\_code_generation.py](../../researchclaw/pipeline/stage_impls/_code_generation.py#L444-L482)）。

## 2. B 站证据

- p300/p301/p303 均被中止，`~/arc-runs/g7-baseline-p30*/evolution/lessons.jsonl` 停留在复制 baseline 的 33 行、18 条 Stage 10；三轮的新失败一条未落盘。
- p303 Phase 2.5 报 4 个 `[models.py:26]` 类 CRITICAL，但同一 run 的后续修复轮没有可读的 run 内记录。
- p301 收口阶段 `main.py` 丢 `METRIC_DEF`、`data.py` 签名漂移，均未被记录为可复用条目。

## 3. 外部证据

- Huang et al., ICLR 2024, arXiv:2310.01798：无外部反馈的自我纠错会退化；把失败结构化回灌是有效反馈的前提。
- Chen et al., ICLR 2024, arXiv:2304.05128：执行/静态反馈能显著提升修复成功率。
- Laban et al., arXiv:2505.06120：多轮中早期错误会被沿用；需要显式的 run 内摘要而非依赖上下文记忆。

## 4. 设计约束

- 追加写入，必须向后兼容旧 JSONL（无新字段时默认空）。
- 记录不得影响流水线：任何写入异常只能降级为日志。
- 不改变 `LessonCategory` 分类语义。

## 5. 验收

| ID | 判据 |
|---|---|
| R-1 | failed/blocked 状态在失败点即写盘 |
| R-2 | 新字段 `files/symbol/gate/repair_action` 可解析、可回读 |
| R-3 | CodeAgent 修复提示出现本 run 摘要 |
| R-4 | 旧 lessons 行仍可 `from_dict` 且默认值正确 |

---
id: arc-stage10-alignment-calibration-RESEARCH
type: design
version: 1.1
status: verified
date: 2026-12-01
depends: [arc-stage10-remediation-w3-w6-DESIGN]
upstream: arc-stage10-remediation-w3-w6-DESIGN
---

# 调研：Stage 10 Alignment 校准实施（P-249 / W3）

> **上游**：P-248 [DESIGN §2](../arc-stage10-remediation-w3-w6/DESIGN.md) 的 W3；P-247 已将持久失配降为软 gate。
> **性质**：T1 实施批，含生产代码、配置、测试与文档。

## 1. 现状

| 事实 | 证据 |
|---|---|
| 判官使用生成模型同款 `llm.chat`，`max_tokens=1024`；main.py 截断 12000 字符，其余文件只给 import/签名 | [_code_generation.py](../../researchclaw/pipeline/stage_impls/_code_generation.py#L2648-L2737) |
| JSON 缺省 `aligned=true`；misaligned 时最多 2 次整项目重生成 | 同文件 `_max_regen = 2` 旧实现 |
| `build_reviewer_llm(config)` 已存在，`reviewer_model` 为空时返回 None | [llm/__init__.py](../../researchclaw/llm/__init__.py#L98) |
| blueprint 符号契约已有 `declared_symbols`/`missing_symbols` | [codegen_evidence.py](../../researchclaw/pipeline/codegen_evidence.py#L288) |
| P-247 软 gate 开关 `stage10_gate_order_v2` 已存在 | [config.py](../../researchclaw/config.py#L638) |

## 2. 关键事实

1. 现有判官看不到 helper 函数体，v3 的 `get_dataset` 无 return 无法被发现。
2. `_extract_topic_keywords` 与 `_safe_json_loads` 可直接复用，无需新解析器。
3. exp_plan 是 YAML 文本，可解析出条件名；代码侧条件以 `condition="..."` 形态出现。
4. 探针契约名：data `get_dataset/load_dataset/make_dataset/build_dataset`；train `train_model/fit_model/train`；monitor `fit_calibration+score` 或 `evaluate_monitor`。
5. P-247 已保证 alignment 失败不整阶段重试；本批只调整判官与修复轮数。

## 3. 非目标

- 不实现 W4–W6。
- 不在本批准备 E1 的 20 个标注产物与校准脚本；`stage10_alignment_judge` 默认 `warn`，达标后再切 `hard`。
- 不重放 B 站 v3、不部署。

## 4. 验收

| ID | 判据 |
|---|---|
| A-1 | A1 确定性检查覆盖 topic 技术名、blueprint 符号、条件数、探针契约调用，且不调用 LLM |
| A-2 | A2 证据包含 data/train/monitor 核心钩子的函数体，不只签名 |
| A-3 | A3 使用 `build_reviewer_llm`；无 reviewer 时回退生成模型并记 `independent=false` |
| A-4 | 判官返回非 JSON/传输失败 → `unknown`，不做硬门 |
| A-5 | `stage10_alignment_judge=warn` 默认只记 gate；`hard` 且 `stage10_gate_order_v2=True` 且 verdict=`misaligned` 才 FAILED（带 `alignment_quality`）；`unknown` 在任何模式都只 warn 不阻断；legacy（v2=False）保持 P-247 回滚契约（misaligned → FAILED + exit_class=None + 整阶段重试） |
| A-6 | v2 门顺序下仅 `misaligned` 触发最多 1 次定向修复（unknown 不修复）；legacy 保持 2 次 |
| A-7 | 新增定向测试全绿，Stage 10 回归不下降 |

---
id: arc-stage10-alignment-calibration-IMPLEMENTATION
type: design
version: 1.1
status: verified
date: 2026-12-01
depends: [arc-stage10-alignment-calibration-DESIGN]
upstream: arc-stage10-alignment-calibration-DESIGN
---

# 实施：Stage 10 Alignment 校准（P-249 / W3）

## 1. 交付

| 文件 | 内容 |
|---|---|
| `researchclaw/pipeline/stage10_alignment.py` | 新增 `AlignmentReport`、`hard_checks`、`collect_evidence`、`judge`、`decide`、`build_report` |
| `researchclaw/pipeline/stage_impls/_code_generation.py` | alignment 块改为 A1→A2→A3；写 `alignment_report.json`；v2 下 1 次修复 |
| `researchclaw/config.py` | 新增 `stage10_alignment_judge`（默认 `warn`，仅接受 warn/hard） |
| `tests/test_stage10_alignment.py` | 13 例：A1 四类失败、证据函数体、judge unknown/失败/合法、修复跳过、independent |
| `tests/test_rc_config.py` | `stage10_alignment_judge` 默认值与解析 |

## 2. 实现要点

- **A1**：topic 词任一命中代码/标识符；blueprint 声明符号按文件核对；plan 条件数 ≥2 时要求代码暴露 ≥2 个 `condition="..."`；data/train 契约调用必须存在；monitor 仅在 topic/blueprint/代码出现 monitor 时要求。
- **A2**：`collect_evidence` 输出 inventory + main 全文（12k 上限）+ 核心钩子函数体 + 其余签名，总预算 24k。
- **A3**：`build_reviewer_llm(config)` 优先；无 reviewer 回退生成模型并 `independent=false`；判官严格 JSON，非 JSON/异常/空对象 → `unknown`。
- **门控**：`stage10_alignment_judge=warn`（默认）或 legacy 门顺序 → gate warn + 继续；仅 `hard` + `stage10_gate_order_v2=True` 时 FAILED（exit_class 语义沿用 P-247）。
- **修复轮数**：仅 `misaligned` 触发修复——v2 下 `_max_regen=1`，legacy 2；修复后重跑 A1/A2/A3 并重写报告；`unknown` 不触发修复。
- **复审修订（v1.1）**：gate 块重写——legacy 恢复 FAILED + exit_class=None（P-247 回滚契约）；v2 下仅 `misaligned` + `hard` 才 FAILED（带 `alignment_quality`）；`unknown` 任何模式只 warn；删除重复 journal；新增 `TestGateWiring` 源级回归测试。

## 3. 测试

- `tests/test_stage10_alignment.py`：13 passed。
- 受影响回归：`test_rc_config.py`、`test_simulated_guard.py`、`test_evidence_gate_hardening.py`、`test_codegen_evidence.py`、`test_generation_budget_contract.py` 合计 **162 passed**。

## 4. 边界

- E1 的 20 个标注产物与 `tools/alignment_calib/` 校准脚本未在本批准备；在数据与指标齐备前 `stage10_alignment_judge` 保持 `warn`，不切 `hard`。
- 未重放 B 站 v3、未部署；A3 的真实 reviewer 行为需在后续批次以校准集验证。
- `hard_checks` 为静态/启发式检查，condition 计数只识别 `condition="..."` 形态；其他写法可能漏检但不误杀。

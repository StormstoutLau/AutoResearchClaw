---
id: arc-p253-leftover-registry-REGISTRY
type: design
version: 1.0
status: verified
date: 2026-12-01
depends: [arc-stage10-run-frame-DESIGN]
upstream: arc-stage10-run-frame-DESIGN
---

# 登记：P-249–P-252 遗留项（P-253）

> T3 登记批：本文件是登记载体（非四文档）；实施批号在立项时另定（建议 P-254..P-256）。

## 1. 登记项

| ID | 项 | 判据 | 来源 | 依赖 |
|---|---|---|---|---|
| R-253a | E1 校准集：20 个标注产物 + `tools/alignment_calib/` | FPR≤10%、FNR≤20%、unknown≤20% 才允许 `stage10_alignment_judge=hard` | [P-249 边界](../arc-stage10-alignment-calibration/IMPLEMENTATION.md) | 无 |
| R-253b | B 站可靠性演练 R1/R3/R4/R9 | kill -9→orphaned、PID 复用不误判活、ready proof、pending effect 幂等 | [P-251 CHECKLIST C-12](../arc-stage10-runtime-reliability/CHECKLIST.md) | 部署环境 |
| R-253c | Grant 内容哈希（D-W6-5 尾项） | 写盘前记录允许路径与内容 sha256，失败记 grant_denied | [P-252 边界](../arc-stage10-run-frame/IMPLEMENTATION.md) | 依赖帧产物摘要 |
| R-253d | 生成侧提示与 W2 残项 | main.py prompt 增 METRICS_JSON 与 `build_monitor_inputs` 提示；canary 非 0；Stage 11/12 独立复算；`evaluate_stage10_evidence` 接入 `validate_metrics` | [P-250 边界](../arc-stage10-probe-layers/IMPLEMENTATION.md)；[P-248 §7](../arc-stage10-remediation-w3-w6/DESIGN.md) | 无 |

## 2. 裁决

- 四项均已登记不丢失；P-248 §7 的「P-253 收口 W2 残项」并入 R-253d。
- 建议批次：P-254（R-253a）、P-255（R-253b，随下次部署）、P-256（R-253c + R-253d）。
- 达标前运行时开关保持灰度默认（`stage10_alignment_judge=warn`、`stage10_probe_layers=v1`）。

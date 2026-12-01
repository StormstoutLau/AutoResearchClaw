---
id: arc-stage10-alignment-calib-e1-CHECKLIST
type: design
version: 1.0
status: accepted
date: 2026-12-01
depends: [arc-stage10-alignment-calib-e1-IMPLEMENTATION]
upstream: arc-stage10-alignment-calib-e1-IMPLEMENTATION
---

# 检查表：Stage 10 Alignment E1 校准集（P-254 / R-253a）

## 1. 行为核验

| ID | 检查项 | 判据 | 结果 |
|---|---|---|---|
| C-1 | 样本集 | 20 个 case，10 aligned + 10 misaligned，id 唯一，字段齐全 | ✅ |
| C-2 | hard 基线 | TP=7/FN=3/FP=0/TN=10，FPR=0%，FNR=30%，unknown=0 | ✅ |
| C-3 | A1 漏检面 | 3 个语义样本 A1 无 failure 且 verdict=aligned（条件相同/指标常数/数据泄漏） | ✅ |
| C-4 | judge 模式 | fake reviewer 下达标：FPR=0%、FNR=0%、unknown=5%、`e1_eligible=true` | ✅ |
| C-5 | 阈值边界 | FPR 20%/FNR 30% 触发 breach；unknown=20% 通过、30% 触发 | ✅ |
| C-6 | pending 语义 | reviewer 未配置 → `status=pending`，unknown=65%，不伪造结论 | ✅ |
| C-7 | 结果产物 | `probes/e1-hard-baseline.json` 含指标与逐 case 行 | ✅ |
| C-8 | 运行时零改动 | 未改 alignment 逻辑/默认开关；`stage10_alignment_judge` 仍 `warn` | ✅ |
| C-9 | 定向测试 | 新增 6 passed；alignment 回归 18 passed | ✅ |
| C-10 | 真实 judge 校准 | Nemotron 3 Ultra (nvidia/nemotron-3-ultra-550b-a55b) 通过 OpenRouter 校准通过：FPR=0%、FNR=5.88%、unknown=10%、`e1_eligible=true` | ✅ |

## 2. 门禁

| 门禁 | 结果 |
|---|---|
| dc_validator | 0 违规（四文档 + PROGRESS） |
| step-gate | 5/5 |
| verify-anchor | 9 真实 / 0 硬性 / 0 软性 |
| backflow-audit | 0 待回写 |
| step_enforce | 通过（batch，digest_bound=1） |
| console_gen | 一致 |
| repo_stats | 一致（`--write` 后：测试文件 229、P 批次 249） |
| pre-commit | 全绿 |

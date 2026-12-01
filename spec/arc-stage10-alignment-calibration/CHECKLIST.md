---
id: arc-stage10-alignment-calibration-CHECKLIST
type: design
version: 1.1
status: accepted
date: 2026-12-01
depends: [arc-stage10-alignment-calibration-IMPLEMENTATION]
upstream: arc-stage10-alignment-calibration-IMPLEMENTATION
---

# 检查表：Stage 10 Alignment 校准（P-249 / W3）

## 1. 行为核验

| ID | 检查项 | 判据 | 结果 |
|---|---|---|---|
| C-1 | A1 结构检查 | 缺 data/train、缺 blueprint 符号、条件数不足、topic 词缺失均报对应 code 且不调用 LLM | ✅ |
| C-2 | A2 函数体证据 | `collect_evidence` 含 `def get_dataset` 与函数体内容，不只签名 | ✅ |
| C-3 | A3 独立 reviewer | `build_reviewer_llm` 优先；回退时 `independent=false` | ✅ |
| C-4 | unknown 语义 | 非 JSON、空对象、传输异常均返回 unknown，不升级为 misaligned | ✅ |
| C-5 | 默认软门 | `stage10_alignment_judge=warn` 只记 gate，不阻断 | ✅ |
| C-6 | 硬门条件 | 仅 `misaligned` + `hard` + `stage10_gate_order_v2=True` 时 FAILED（带 alignment_quality）；unknown 任何模式只 warn | ✅ |
| C-6a | legacy 回滚契约 | v2=False 时 misaligned 恢复 FAILED + exit_class=None + 2 次重生成（P-247 契约） | ✅ |
| C-7 | 修复轮数 | v2 下最多 1 次；legacy 保持 2 次 | ✅ |
| C-8 | 报告落盘 | `alignment_report.json` 含 verdict/hard_failures/judge/independent/digest | ✅ |
| C-9 | 配置解析 | 默认 warn；hard 生效；非法值回落 warn | ✅ |
| C-10 | 定向测试 | 13 passed | ✅ |
| C-11 | 受影响回归 | 162 passed | ✅ |

## 2. 门禁

| 门禁 | 结果 |
|---|---|
| dc_validator | 0 违规（四文档） |
| step-gate | 5/5 |
| verify-anchor | 全真实（0 硬性） |
| backflow-audit | 0 待回写 |
| step_enforce | 通过（batch，digest_bound=1） |
| console_gen | 一致 |
| repo_stats | 一致（`--write` 后） |
| pre-commit | 全绿 |

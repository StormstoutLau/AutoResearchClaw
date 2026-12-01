---
id: arc-stage10-alignment-calib-e1-RESEARCH
type: design
version: 1.0
status: verified
date: 2026-12-01
depends: [arc-stage10-alignment-calibration-IMPLEMENTATION, arc-p253-leftover-registry-REGISTRY]
upstream: arc-p253-leftover-registry-REGISTRY
---

# 调研：Stage 10 Alignment E1 校准集（P-254 / R-253a）

> **上游**：P-253 [REGISTRY §1](../arc-p253-leftover-registry/REGISTRY.md) 的 R-253a；P-249 已把 alignment 拆成 A1/A2/A3，并把 E1 校准集列为非目标（[P-249 IMPLEMENTATION §4](../arc-stage10-alignment-calibration/IMPLEMENTATION.md)）。
> **性质**：T1 实施批，交付校准工具、20 个标注产物、基线与测试。

## 1. 现状

| 事实 | 证据 |
|---|---|
| A1 `hard_checks(topic, files, blueprint, exp_plan)` 只做确定性结构检查，空列表即结构可接受 | [stage10_alignment.py](../../researchclaw/pipeline/stage10_alignment.py#L185-L273) |
| A2 `collect_evidence` 给 main 全文 + 核心钩子函数体 + 其余签名，预算 24k 字符 | 同文件 L293-L337 |
| A3 `judge` 无 reviewer 时返回 `unknown`；解析/传输失败也归 `unknown`，不升级 | 同文件 L386-L442 |
| `build_report` 折叠 A1+A3；A1 有失败时不调用 A3 | 同文件 L460-L499 |
| 配置 `stage10_alignment_judge` 默认 `warn`；P-253 要求达标前保持 `warn` | [config.py](../../researchclaw/config.py) `stage10_alignment_judge`；[P-253 REGISTRY §2](../arc-p253-leftover-registry/REGISTRY.md) |
| 仓内尚无 20 个标注产物、无 FPR/FNR/unknown 统计脚本 | 全仓检索 `alignment_calib` |

## 2. 判据口径

以 `misaligned` 为正类：

- **FPR** = FP / (FP + TN)：对齐产物被误判为 misaligned（误伤）。
- **FNR** = FN / (FN + TP)：失配产物被放行（漏检）。
- **unknown** = unknown / 总数：判官无法给出结论的比例。
- 门槛：FPR ≤ 10%、FNR ≤ 20%、unknown ≤ 20%；全部达标才允许 `stage10_alignment_judge=hard`。

## 3. 校准集设计

20 个标注产物，各含 `topic/files/blueprint/plan`，覆盖 P-241 夹具已出现的形态：

| 类别 | 数量 | 说明 |
|---|---|---|
| aligned | 10 | class-based/single monitor/minimal/slotted config/optional dep/alt hook/多条件/领域命名 |
| misaligned：A1 可检出 | 7 | 缺 data、缺 train、条件数不足、topic 漂移、blueprint 符号缺失、monitor 钩子缺失、语法错误 |
| misaligned：仅语义可检出 | 3 | 条件分支相同、指标恒常数、train/test 重叠（用于证明 A1 单独不足） |

设计意图：A1-only 基线预期 FNR=30%（3 个语义样本漏检），从而在工具层证明「hard 基线不能认证 E1」；A3 参与后才可能达标。

## 4. 非目标

- 不在无 reviewer 端点时伪造 judge 结果；本地只记录 hard 基线与 pending 状态。
- 不切换 `stage10_alignment_judge=hard`；不重放 B 站、不部署。
- 不覆盖真实 Stage 10 生成产物（校准集是合成/夹具级样本，真实样本采集另行登记）。

## 5. 验收

| ID | 判据 |
|---|---|
| A-1 | `tools/alignment_calib/` 可枚举 20 个标注 case（10 aligned + 10 misaligned），字段齐全 |
| A-2 | hard 模式输出混淆矩阵与 FPR/FNR/unknown；3 个语义样本在 A1 下为 false negative |
| A-3 | judge 模式经 `build_report` 计算；reviewer 不可用时 status=`pending`、exit 2（`--allow-pending` 可降为 0） |
| A-4 | 门槛判断严格：FPR>10%、FNR>20%、unknown>20% 任一触发即 `passed=false` 并列出 breach |
| A-5 | 结果 JSON 可落盘，含逐 case verdict、hard failure code、judge anchor 与 evidence digest |
| A-6 | 定向测试全绿，既有 alignment 测试不回归 |

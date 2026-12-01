---
id: arc-stage10-failure-modes-DESIGN
type: design
version: 1.0
status: verified
date: 2026-12-01
depends: [arc-stage10-failure-modes-RESEARCH]
upstream: arc-stage10-failure-modes-RESEARCH
---

# 设计：B 站可靠性与 Stage 10 失效治理裁决（P-246）

## 1. 决策

| ID | 决策 | 被拒替代 | 理由 |
|---|---|---|---|
| D-1 | 门顺序改为：硬结构 → 探针 hard → 指标契约 → alignment 软判官；只有前两层可整阶段失败 | 保持 alignment 先决 | v3 中软判官先否决，探针/指标门未执行 |
| D-2 | alignment 拆成 A1 确定性检查（topic 技术名、blueprint 符号、条件数、核心调用）+ A2 结构证据 + A3 校准后的 LLM 评分表；A3 输出 `aligned/misaligned/unknown`，默认 `unknown` | 单布尔 LLM 判官 | 判官有位置/冗长/自我偏好偏差，且输入被截断 |
| D-3 | A3 使用独立 reviewer 模型（非生成模型），带证据锚点与反例；失败只允许一次定向修复，不触发整阶段重试 | 同模型判官 + 2 次重生成 | 降低自我增强偏差与重复成本 |
| D-4 | 探针输出三层：`hard_fail`（导入、dataset None/形状、train 抛异常）、`soft_warn`（无 monitor、分数常数、T 偏小、可选依赖）、`unknown`（monitor 输入语义无法判定） | 所有失败一刀切 FAILED | 单次失败/环境差异不应判契约破裂 |
| D-5 | monitor 输入采用协商：生成侧提供 `build_monitor_inputs(config, ds, model)` 或声明所需键；探针拿不到就 `unknown`，不用原始 ds 硬调 | 继续传原始 ds | v3 的 `score() constant` 是 harness 不匹配，不是 monitor 必坏 |
| D-6 | 可选依赖 `ModuleNotFoundError.name` 在白名单内记 warning，否则 hard_fail；monitor 常数连续两次才失败 | 导入失败一律硬失败 | 避免可选依赖/单次 flake 误杀 |
| D-7 | 探针自身需变异测试 + 误报测试：10 个注入缺陷必须捕获，5 个合法变体必须 0 误报 | 只测健康路径 | oracle 本身需要验证 |
| D-8 | 新增 `metric_contract`：`finite/range/direction/n_eval/baseline/source/non_degenerate`；fallback 0 直接拒绝；合法 0 需 baseline 也为 0 且 canary 非 0 | 只校验 `METRIC_DEF` 名称 | 区分“评测得到 0”与“评测失败返回 0” |
| D-9 | 静态扫描 main.py 中围绕指标计算的宽泛 `except: return 0.0/pass`；Stage 11/12 独立复算一次；canary 数据必须非 0 | 只做运行期检查 | 静默失败是 P-240 的直接根因 |
| D-10 | 第 10 章按阶段落地：先 Run Frame lite（frame/exit_class/三态），再 Boot/Lease/Orphan，再 pending_ops，最后 Grant 内容哈希 | 一次性全量实现 | 依赖递增，需独立验收 |
| D-11 | 不引入 Temporal/Argo；按 stage attempt 一帧，事件日志有上限与快照 | 完整工作流引擎 | 长跑事件膨胀是社区已证的新问题 |
| D-12 | `exit_class` 与 `orphaned ≠ failed`、`null ≠ [] ≠ 0` 作为共享语义，供 runner/telemetry/证据链复用 | 各自定义状态 | 避免状态语义分叉 |

## 2. 接口（后续批次候选）

```text
# alignment
align_hard_checks(topic, files, blueprint) -> list[Violation]
align_judge(topic, evidence, reviewer_llm) -> {verdict, anchors, reason}

# probe
ProbeResult.layer = hard_fail | soft_warn | unknown
build_monitor_inputs(config, ds, model) -> dict   # 生成侧可选

# metric
metric_contract(report, metric, direction, baseline, canary) -> list[Violation]

# orchestration
frame = fold(events[frame])
boot_id + pid_start_time + ready_proof
```

## 3. 行为

```text
Stage 10
  → 硬结构（语法/符号/entrypoint/import）
  → probe：hard_fail 才 FAILED；soft_warn/unknown 记报告
  → metric_contract：finite/range/baseline/source/n_eval
  → alignment：A1/A2 确定性 + A3 软判官（最多一次定向修复）
  → 证据折叠为同一份 run_frame

B 站恢复
  → boot_id/pid_start_time/ready_proof
  → 心跳/租约；到期后 running frames → orphaned
  → pending_ops 清理；intent 无 outcome → unknown
```

## 4. 实施路线（建议，不绑定）

| 批次 | 内容 | 依赖 |
|---|---|---|
| P-247 | Run Frame lite + exit_class + 三态（旁路） | 无 |
| P-248 | boot/lease/orphan + ready proof + 心跳 | P-247 审计事件 |
| P-249 | metric_contract + 静默失败扫描 + canary | P-247 |
| P-250 | alignment 校准（E1）与软判官降级 | P-247 证据 |
| P-251 | probe 三层 + monitor 输入协商 + 变异/误报套件 | P-247 |

## 5. 验收（本批为调研，后续按 E1–E5）

| ID | 判据 |
|---|---|
| A-1 | 两轮调研结论均有仓内证据锚点 |
| A-2 | 第 10 章逐项给出“解决/部分/不解决”判定 |
| A-3 | 三类 Stage 10 失效分别给出成因与修法 |
| A-4 | 门顺序缺陷有 v3 实例支撑 |
| A-5 | E1–E5 判据可机读 |
| A-6 | 本批零代码，门禁全绿 |

## 6. 非目标

- 本批不改 alignment/探针/指标门/lease 代码。
- 不重跑 B 站；不实现 Run Frame/Grant/Boot。
- 不评价指标质量本身（R-3 边界）。

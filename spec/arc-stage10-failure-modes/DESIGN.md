---
id: arc-stage10-failure-modes-DESIGN
type: design
version: 1.1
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

## 4. 修复优先级（工作流，批次号立项时确定）

| 顺序 | 工作流 | 内容 | 依赖 |
|---|---|---|---|
| W1 | 门顺序与失败分级（P0） | 硬结构 → probe hard → metric contract → alignment 软判官；`exit_class` 分类；alignment 失败不整阶段重试 | 无 |
| W2 | 指标契约（P0） | `metric_contract` + 静默失败扫描 + canary/基线；`METRICS_JSON` 结构化输出 | W1 的 gate report |
| W3 | Alignment 校准（P1） | A1/A2 确定性检查 + 独立 reviewer 的 A3 评分表；E1 校准通过后才可硬门 | W1 证据 |
| W4 | Probe 三层（P1） | hard/soft/unknown；monitor 输入协商；可选依赖分类；变异/误报套件 | W1 |
| W5 | B 站可靠性（P1） | boot_id/pid_start_time/ready_proof；lease 身份；orphaned reconciler；pending_ops | W1 审计事件 |
| W6 | Frame/证据链（P2） | `run_frame.json` + `frame_events` hash chain；按 stage attempt 折叠；事件上限/快照 | W1/W5 |

优先 W1+W2：先消除“软判官先否决”和“全绿但 metric=0”；W3/W4 再降误报；W5 可与 W2 并行；W6 最后收口。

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

## 7. Stage 10 修复方案（基于 v1.1 复审）

### W1 门顺序与失败分级

- **目标**：软判官不再先否决硬证据；每次失败有可机读 `exit_class`。
- **改动面**：`_code_generation.py` 的 `_execute_code_generation` 拆为四段（硬结构 → probe → metric contract → alignment）；新增 `gate_report.json`（每门 status/reason/anchor）；alignment 块移到 probe/metric 之后；`StageResult` 增加可选 `exit_class`；`executor._call_with_retries` 只对 `infra/server/capacity` 重试，`alignment_quality/probe_contract/metric_invalid/policy_denied` 不整阶段重试。
- **验收**：E5（v3 重放时 probe/metric 必须执行）；alignment 失败不再产生 2 次重生成 + 3 次整阶段重试。
- **回滚**：`stage10_gate_order_v2` 开关，默认关；开启后新顺序生效。

### W2 指标契约与静默失败

- **目标**：杜绝“所有门全绿、metric=0”。
- **改动面**：新增 `pipeline/metric_contract.py`（finite/range/direction/n_eval/baseline/source/non_degenerate）；新增 `pipeline/metric_scan.py`（AST 扫描 main.py 中围绕指标计算的宽泛 `except: return 0.0/pass`）；main.py prompt 增 `METRICS_JSON:`（metric/value/n_eval/per_condition/source）；`evaluate_stage10_evidence` 调契约。
- **规则**：`source=fallback` 且 value=0 直接拒绝；合法 0 需 `n_eval>0`、baseline 也为 0、canary 非 0；`n_eval` 与 per-condition 数不一致拒绝。
- **验收**：E4（3 个静默失败 3/3 拒绝，合法 0 放行）。
- **回滚**：`metric_contract=warn` 模式，只记 `metric_invalid` 不阻断。

### W3 Alignment 校准

- **目标**：把 LLM 判官从硬门降为可校准软信号。
- **改动面**：新增 `pipeline/stage10_alignment.py`：`hard_checks(topic, files, blueprint)`（技术名/符号/条件数/核心调用）+ `judge(evidence, reviewer_llm)`（评分表、证据锚点、`aligned/misaligned/unknown`）；使用 `build_reviewer_llm`（非生成模型）；输入含 `get_dataset`/`train_model`/monitor hooks 的函数体；记录 prompt/response sha。
- **验收**：E1 在 20 个标注产物上 FPR ≤10%、FNR ≤20%、unknown ≤20% 才允许作为硬门；否则保持 warning。
- **回滚**：`alignment_judge=warn`（默认）。

### W4 Probe 三层与输入协商

- **目标**：hard_fail 才阻断；soft/unknown 记录不误杀。
- **改动面**：`ProbeResult` 增 `layer`；`_check_scores` 常数/小样本降 `soft_warn`；monitor 调用前尝试 `build_monitor_inputs(config, ds, model)` 或声明键，缺失则 `unknown`；`ModuleNotFoundError.name` 可选依赖白名单；新增变异套件（10 缺陷）与误报套件（5 合法变体）。
- **验收**：E2 10/10 捕获；E3 0 误报。
- **回滚**：`probe_layer=legacy` 回到硬失败语义。

### W5 B 站 boot/lease/orphan

- **目标**：kill 后状态可判定；PID 复用不误判；部署不再盲等 TTL。
- **改动面**：新增 `runtime/boot.py`（boot_id、pid_start_time、exe_sha256、阶段链、ready_proof）；`lease.py` 增 `boot_id/pid_start_time`；`supervisor._clear_stale_lease` 用 boot 身份；新增 reconciler（到期 running frames → `orphaned`）；`pending_ops` 清理队列；B 站 `stop` 改 SIGTERM + 等 `clean_shutdown`，`start` 等 `ready_proof`。
- **验收**：R1 `kill -9` → `orphaned`；R3 端口通但 boot_id 不符 → UNKNOWN；R9 PID 复用 → UNKNOWN；R4 优雅退出 `dirty=false`。
- **回滚**：`boot_proof=warn` 只记录不阻断；保留 TTL 兜底。

### W6 Frame/证据链

- **目标**：报告可由事件独立复算；重复 attempt 幂等。
- **改动面**：新增 `runtime/frame.py`；每 stage attempt 写 `run_frame.json` + `frame_events.jsonl`（`prev_sha256` 链）；`fold(events)` 生成 `status/exit_class/usage/cost/artifacts`；`(root_frame_id, attempt)` 唯一；终态粘性；事件上限（警告 10k/10MB，硬轮转 20k/20MB）。
- **验收**：F2 空产物 `[]`；F4 重复落库幂等；F9 改 1 字节 `head_sha256` 失败；F10 终态不可覆盖。
- **回滚**：`run_frame=off`，仅保留现有 JSONL。

## 8. 验收矩阵

| 工作流 | 红用例 | 成功指标 | 门禁 |
|---|---|---|---|
| W1 | E5 + 重复 attempt | alignment_quality 不再整阶段重试；gate_report 四门状态齐全 | step-gate + 定向测试 |
| W2 | E4 | 3/3 静默失败拒绝；合法 0 放行 | metric_contract 测试 |
| W3 | E1 | FPR ≤10%、FNR ≤20%、unknown ≤20% | 校准报告 + 人工抽检 |
| W4 | E2/E3 | 10/10 捕获；0 误报 | 变异/误报套件 |
| W5 | R1/R3/R4/R9 | orphaned/UNKNOWN 正确；ready_proof 可验 | B 站演练 |
| W6 | F2/F4/F9/F10 | 报告可复算；重复幂等；链校验通过 | frame 测试 |

## 9. 风险与回滚

| 风险 | 缓解 | 回滚 |
|---|---|---|
| 移动 alignment 后劣质代码进入 probe/metric | W1 先开 `gate_order_v2` 的 report-only；硬结构仍在前 | 关闭开关 |
| metric contract 误杀合法 0 | baseline/canary 双条件；先 warn 一周 | `metric_contract=warn` |
| 判官校准样本小 | E1 未达标不做硬门；记录 unknown | `alignment_judge=warn` |
| probe unknown 掩盖真实缺陷 | 统计 unknown 率并人工抽检；unknown 不静默 | `probe_layer=legacy` |
| boot 改造影响部署 | 先 warn 双写；B 站脚本灰度 | `boot_proof=warn` |
| 事件日志膨胀 | 按 stage attempt 分帧；上限+快照 | `run_frame=off` |

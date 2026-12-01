---
id: arc-stage10-remediation-w3-w6-RESEARCH
type: design
version: 1.0
status: verified
date: 2026-12-01
depends: [arc-stage10-failure-modes-DESIGN]
upstream: arc-stage10-failure-modes-DESIGN
---

# 调研：Stage 10 W3–W6 修复方案的前置盘点（P-248）

> **上游**：P-246 [DESIGN §7](../arc-stage10-failure-modes/DESIGN.md) 的 W3–W6；P-247 已完成 W1/W2。
> **性质**：T3 方案批，零代码。外部证据沿用 P-246 [RESEARCH §3/§5](../arc-stage10-failure-modes/RESEARCH.md)（Temporal/Airflow/K8s Lease/Nomad/Ray/MLflow/Argo/systemd/fencing/idempotency 等），本批不重复引用。

## 1. 现状盘点（以当前仓为准）

| 能力 | 现状 | 证据 | 与 P-246 假设的差异 |
|---|---|---|---|
| alignment 判官 | 生成模型同款 `llm.chat`，`max_tokens=1024`；main.py 截断 12k，其余文件只给 import/签名；缺省 `aligned=true`；最多 2 次整项目重生成 | [_code_generation.py](../../researchclaw/pipeline/stage_impls/_code_generation.py#L2644-L2757) | P-247 后持久失配已降为软 gate，但 A1/A2/A3 与独立 reviewer 仍未实现 |
| reviewer 工厂 | `build_reviewer_llm(config)` 已存在；`llm.reviewer_model` 为空时回退生成模型 | [llm/__init__.py](../../researchclaw/llm/__init__.py#L98)；[config.py](../../researchclaw/config.py#L219-L236) | W3 可直接接线，无需新建 LLM 工厂 |
| probe 结果 | `ProbeResult` 只有 `ok/failed_step/error/steps/raw`；任何失败都按硬失败处理 | [integration_probe.py](../../researchclaw/pipeline/integration_probe.py#L23-L33) | 缺三层分类（hard/soft/unknown） |
| monitor 判据 | `score()` 常数一次即 `std=0` 硬失败；非有限值硬失败 | [integration_probe.py](../../researchclaw/pipeline/integration_probe.py#L371-L387) | P-246 D-6 要求「连续两次常数才失败」，当前一次即杀 |
| monitor 输入 | 直接传 `(model, ds, history)`，无生成侧协商 | [integration_probe.py](../../researchclaw/pipeline/integration_probe.py#L390-L410) | 缺 `build_monitor_inputs` 路径 |
| 可选依赖 | 探针无 `ModuleNotFoundError.name` 白名单 | 同文件导入/加载路径 | 缺 D-6 的可选依赖分类 |
| lease | 有 owner/pid/acquired_at/expires_at/fencing/released、跨进程锁、TTL、fencing 单调 | [lease.py](../../researchclaw/runtime/lease.py#L38-L55) | 缺 boot_id / pid_start_time / ready_proof |
| 判活 | `is_pid_alive(pid)` 仅按 PID | [lease.py](../../researchclaw/runtime/lease.py#L251) | PID 复用仍会误判活 |
| supervisor | 有过期/死 PID 的 stale lease 回收、exit code 重试预算、admission | [supervisor.py](../../researchclaw/runtime/supervisor.py#L104-L116) | 回收前不校验 boot 身份 |
| exit 分类 | `classify_error` 按错误文本匹配；`classify_results` 只看 status/error | [exit_codes.py](../../researchclaw/runtime/exit_codes.py#L53-L72) | 未消费 P-247 的 `StageResult.exit_class` |
| pending ops | 已有 event-log 派生的 outbox：`pending/log`、`enqueue`、`run_pending`（幂等 key） | [outbox.py](../../researchclaw/runtime/outbox.py#L35-L98) | P-246 的 pending_ops 已是半成品，W5 只需启动 reconciler |
| 事件日志 | 已有 hash chain（`prev_sha256`）、分段/配额/摘要、`rebuild_checkpoint` | [event_log.py](../../researchclaw/runtime/event_log.py#L1-L45) | W6 应做投影，不新建第二条链 |
| 其他账本 | `stage_events.jsonl`（阶段/attempt/loop guard）与 `attempts/`（尝试记录）已存在 | [stage_events.py](../../researchclaw/runtime/stage_events.py#L24-L63)；[attempt.py](../../researchclaw/runtime/attempt.py#L89-L171) | 缺按 `(stage, attempt)` 的 run frame 折叠 |
| 缺口 | 无 `run_frame.json`、`orphaned`、`ready_proof`、frame digest | 全仓检索 | W5/W6 的主要新增点 |

## 2. 差距到方案的映射

| 工作流 | 缺口 | 落点 | 依赖 | 验收 |
|---|---|---|---|---|
| W3 | 判官同模型、输入截断、缺省放行、无校准 | 新增 `stage10_alignment.py`；硬检查 + 结构证据 + 独立 reviewer 评分表 | P-247 gate_report | E1：FPR≤10%、FNR≤20%、unknown≤20% 才可硬门 |
| W4 | 探针一刀切硬失败、monitor 输入不匹配、常数一次即杀 | `integration_probe` 三层结果 + 输入协商 + 可选依赖白名单 | P-247 probe gate | E2 10/10 捕获；E3 5 变体 0 误报 |
| W5 | PID 判活、无 ready 证明、无 orphaned、exit_class 未落到进程退出码 | lease 身份、ready proof、orphan reconciler、exit_class 桥接、复用 outbox | P-247 exit_class | B 站演练 R1/R3/R4/R9 |
| W6 | 有事件链但无 frame 投影/复算 | `runtime/frame.py` 投影 + digest + verify CLI | W5 事件 + P-247 gate_report | F2/F4/F9/F10 |

## 3. 关键约束

1. 不引入 Temporal/Argo；W5/W6 复用现有 event log、outbox、supervisor，不另建编排器。
2. W3 在 E1 校准通过前只能记 warn/unknown，不得做硬门（P-246 D-3/E1）。
3. W4 只有 `hard_fail` 阻断；`soft_warn/unknown` 必须落报告并继续，否则会重演 v3 误杀。
4. W5 的身份校验必须先于 lease 回收；先回收再校验等于没有解决 PID 复用。
5. W6 是事件日志的**投影**，`events.jsonl` 仍是唯一真值源；frame 必须可重算、幂等。
6. 所有开关默认保持旧行为（v1/off），按批次灰度；每批独立回滚。

## 4. 非目标

- 本批零代码、不部署 B 站、不重跑 Stage 10。
- 不改变 P-247 已完成的 W1/W2 语义；W3–W6 的批次号是建议值，立项时以 PROGRESS 为准。
- 不重复 P-246 的外部调研；本批只补当前仓的基线锚点与实施设计。

## 5. 验收（本批）

| ID | 判据 |
|---|---|
| A-1 | W3–W6 每条都有目标、决策、接口、改动面、红用例、验收与回滚 |
| A-2 | 每条都能映射到 P-246 的 E1–E3 / R1/R3/R4/R9 / F2/F4/F9/F10 |
| A-3 | W5 明确复用 `outbox.run_pending`、`lease`、`supervisor`，不新建队列/编排器 |
| A-4 | W6 明确复用 `event_log` 的 hash chain 与配额，不复制真值源 |
| A-5 | 批次依赖图给出可并行项与顺序项 |
| A-6 | 零代码变更；文档锚点可在当前仓解析 |

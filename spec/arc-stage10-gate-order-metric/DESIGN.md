---
id: arc-stage10-gate-order-metric-DESIGN
type: design
version: 1.0
status: verified
date: 2026-12-01
depends: [arc-stage10-gate-order-metric-RESEARCH]
upstream: arc-stage10-gate-order-metric-RESEARCH
---

# 设计：Stage 10 门顺序与指标契约（P-247）

## 1. 决策

| ID | 决策 | 被拒替代 | 理由 |
|---|---|---|---|
| D-1 | `stage10_gate_order_v2` 默认开启：alignment 持久失配只记 `gate=alignment warn` 与 `exit_class=alignment_quality`，阶段继续执行 probe/metric；关闭开关恢复旧的 FAILED + 整阶段重试 | 把 alignment 块整体移到 probe 之后 | 移动整块会重排重生成/符号修复的商业逻辑；软 gate 化即可让硬证据先执行，改动面最小 |
| D-2 | `StageResult.exit_class` 可选；`should_retry` 仅对 `infra/server/capacity` 返回 True，`None` 保持历史重试 | 所有失败统一单次 attempt | 其他阶段尚未分类，统一策略会把可恢复的 infra 失败也停掉 |
| D-3 | 新增 `gate_report.json`，每门 `status/exit_class/reason/anchors/extra` 原子追加 | 只写散落日志 | 失败原因与门序可机读，供 E5/复算使用 |
| D-4 | 新增 `metric_contract.validate_metrics`，在 Stage 12 产出指标后校验 finite/n_eval/source/baseline；失败写 `metric_contract.json` 并返回 `metric_invalid` | 只在 Stage 10 做静态扫描 | 真实 0 与吞异常后的 0 在源码层不可区分，必须看运行值 |
| D-5 | 新增 `metric_scan.scan_source`：宽泛 `except` 的 `pass`、任意 `except` 返回 `0/0.0/None` 记 fail；窄类型 `pass` 记 warn | 所有 `pass` 一刀切 fail | 保留 `except ImportError: pass` 的可选依赖场景，同时满足 E4 的 3/3 拒绝 |
| D-6 | `stage10_metric_contract` 默认开启；关闭时 Stage 12 只记录 `warn`，Stage 10 扫描不阻断 | 无开关直接硬门 | 指标契约需要一周 warn 观察（P-246 §9） |
| D-7 | Stage 12 的 `n_eval`/`baseline` 仅从 `results.json` 最佳努力读取，缺省不伪造 | 从 stdout 猜测 | 没有结构化字段时，契约只校验值本身，避免误杀 |

## 2. 接口

```python
# researchclaw/pipeline/stage10_gates.py
RETRYABLE_EXIT_CLASSES = frozenset({"infra", "server", "capacity"})
def should_retry(exit_class: str | None) -> bool: ...
def record_gate(stage_dir, gate, status, *, exit_class=None, reason="", anchors=None, extra=None) -> dict: ...
def read_gate_report(stage_dir) -> dict: ...

# researchclaw/pipeline/metric_contract.py
def validate_metrics(metrics, *, metric_key, direction="", source="unknown", n_eval=None, baseline=None) -> MetricContractResult: ...

# researchclaw/pipeline/metric_scan.py
def scan_source(code: str) -> list[ScanFinding]: ...
def has_hard_findings(findings) -> bool: ...

# researchclaw/pipeline/_helpers.py
StageResult.exit_class: str | None = None
```

## 3. 行为

```text
Stage 10
  → 硬结构 / 入口 / 符号（既有）
  → alignment（软 gate）：warn + alignment_quality，继续
  → metric_scan.json：宽泛 pass / return 0|0.0|None → fail
  → smoke → probe(hard) → entrypoint → evidence
  → gate_report.json 记录每一门

Stage 12
  → effective_metrics + results.json
  → validate_metrics：missing / non-finite / n_eval<=0 / fallback-zero /
     higher-zero-unverified / not-better-than-baseline
  → metric_contract.json + gate=metric_contract
  → fail：FAILED + exit_class=metric_invalid（不整阶段重试）
```

## 4. 非目标

- 不实现 W3–W6；不新增 `METRICS_JSON` prompt；不实现 canary。
- 不改变 probe 判据、白名单与修复轮数。
- 不改变其他阶段的失败重试行为（`exit_class=None`）。

## 5. 验收

见 [RESEARCH §4](./RESEARCH.md) A-1..A-7；实现与结果见 [IMPLEMENTATION](./IMPLEMENTATION.md) 与 [CHECKLIST](./CHECKLIST.md)。

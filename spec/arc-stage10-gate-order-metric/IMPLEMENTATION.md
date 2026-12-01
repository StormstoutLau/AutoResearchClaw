---
id: arc-stage10-gate-order-metric-IMPLEMENTATION
type: design
version: 1.0
status: verified
date: 2026-12-01
depends: [arc-stage10-gate-order-metric-DESIGN]
upstream: arc-stage10-gate-order-metric-DESIGN
---

# 实施：Stage 10 门顺序与指标契约（P-247）

## 1. 交付

| 文件 | 内容 |
|---|---|
| `researchclaw/pipeline/stage10_gates.py` | 新增 `GATE_REPORT`、`should_retry`、`record_gate`、`read_gate_report` |
| `researchclaw/pipeline/metric_contract.py` | 新增 `MetricIssue`/`MetricContractResult`/`validate_metrics` |
| `researchclaw/pipeline/metric_scan.py` | 新增 `ScanFinding`/`scan_source`/`has_hard_findings` |
| `researchclaw/pipeline/_helpers.py` | `StageResult.exit_class`（默认 None，保持历史重试） |
| `researchclaw/pipeline/executor.py` | `_call_with_retries` 接入 `should_retry` |
| `researchclaw/config.py` | 新增 `stage10_gate_order_v2` / `stage10_metric_contract`（默认 True） |
| `researchclaw/pipeline/stage_impls/_code_generation.py` | alignment 软 gate；metric_scan/smoke/probe/entrypoint/evidence 写 gate_report 与 exit_class |
| `researchclaw/pipeline/stage_impls/_execution.py` | Stage 12 运行期 `validate_metrics` + `metric_contract.json` |
| `tests/test_stage10_gates.py` | 重试分级与 gate report 读写 |
| `tests/test_metric_contract.py` | missing/non-finite/fallback-zero/higher-zero/baseline/n_eval/合法 0 |
| `tests/test_metric_scan.py` | 宽泛 pass、return 0/0.0/None、窄类型 pass、语法错误 |
| `tests/test_fabrication_guards.py` | Stage 12 拒绝 higher 零指标；合法 0 放行 |
| `tests/test_rc_config.py` | 两个开关的默认值与解析 |

## 2. 实现要点

- **W1 门顺序**：`_code_generation.py` 的 alignment 块改为软 gate——`stage10_gate_order_v2` 开启时仅 `warn` + `exit_class=alignment_quality`，阶段继续执行 metric_scan/smoke/probe/entrypoint/evidence；关闭时保持旧 FAILED 且不设 `exit_class`，恢复整阶段重试。
- **W1 失败分级**：`StageResult.exit_class` 默认 `None`；`should_retry` 仅放行 `infra/server/capacity`；Stage 10 的 contract/quality 失败均带显式类，因此不整阶段重试。
- **W1 证据**：每门通过 `record_gate` 追加到 `stage-10/gate_report.json`（原子写），含 `status/exit_class/reason/anchors/extra`。
- **W2 静态扫描**：`scan_source` 只看「整个 handler 只有一条语句」的形态；宽泛 `except` 的 `pass` 与任意 `except` 返回 `0/0.0/None` 记 fail，窄类型 `pass` 记 warn；findings 写 `stage-10/metric_scan.json`。
- **W2 运行期契约**：Stage 12 在 sandbox/docker 分支产出 `effective_metrics` 后调用 `validate_metrics`；`source=stdout_parsed`，`n_eval`/`baseline` 从 `results.json` 读取；失败写 `stage-12/metric_contract.json` 并返回 `FAILED + metric_invalid`；开关关闭时只记 warn。
- **合法 0**：`minimize` 的 0 放行；`higher/maximize` 的 0 需 baseline=0；`fallback` 的 0 一律拒绝；baseline 为 0 且指标为 0 时跳过「未优于基线」判定。

## 3. 与 W1/W2 的对应

| 工作流 | 决策 | 证据 |
|---|---|---|
| W1 | alignment 软 gate、exit_class、按类重试 | `_code_generation.py` alignment 块；[executor.py](../../researchclaw/pipeline/executor.py#L614)；`test_stage10_gates.py` |
| W2 | metric contract + 静默失败扫描 | [metric_contract.py](../../researchclaw/pipeline/metric_contract.py#L73)；[metric_scan.py](../../researchclaw/pipeline/metric_scan.py#L45)；Stage 12 `metric_contract.json` |

## 4. 测试

- 定向 73 passed：`test_stage10_gates.py` + `test_metric_contract.py` + `test_metric_scan.py` + `test_rc_config.py` + `test_fabrication_guards.py`。
- 受影响回归 367 passed：`test_evidence_gate_hardening.py`、`test_codegen_evidence.py`、`test_generation_budget_contract.py`、`test_simulated_guard.py`、`test_entrypoint_contract.py`、`test_rc_executor.py`。
- E4 覆盖：宽泛 `except: pass`、`return 0.0`、`return None` 三例均 hard fail；`minimize` 0 与 `higher` 0 + baseline 0 放行。

## 5. 边界

- 未实现 W3–W6；未新增 `METRICS_JSON` 生成侧提示与 canary。
- 未重放 B 站 v3 产物、未重新部署；E5 以 `should_retry` 测试与代码路径核验替代现场重放。
- `metric_scan` 为 AST 形态扫描，不做数据流分析；修复回路仍由既有 Stage 10 修复机制承担。

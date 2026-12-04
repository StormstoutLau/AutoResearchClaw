---
id: arc-stage10-probe-diagnostics-IMPLEMENTATION
type: design
version: 1.0
status: verified
date: 2026-12-04
depends: [arc-stage10-probe-diagnostics-DESIGN]
upstream: arc-stage10-probe-diagnostics-DESIGN
---

# 实施：Stage 10 失败可诊断性（P-290）

## 1. 交付

| 文件 | 内容 |
|---|---|
| `researchclaw/pipeline/stage_impls/_code_generation.py` | 新增 `_write_protocol_profile_best_effort`；原实现改名 `_execute_code_generation_impl`，入口包装器在 `finally` 写 profile；探针硬失败写 `probe_report.json` 并补 artifacts/gate 锚点与 extra；DONE 路径只登记 artifact 名 |
| `researchclaw/pipeline/integration_probe.py` | 新增 `PROBE_REPORT_NAME`、`build_probe_diagnostics`、`write_probe_diagnostics` 与步骤契约映射 |
| `tests/test_stage10_probe_report.py` | 新增 3 例：诊断字段（期望契约/实际签名/target/traceback 尾部）、JSON 落盘、失败结果也写 profile |
| `spec/arc-stage10-probe-diagnostics/` | 本批四文档 |

## 2. 实现要点

- **D-290-1**：包装器保持公开函数名与签名不变，`finally` 内仅对非 agent 模式调用 `write_protocol_profile`；异常被吞并记 debug，`StageResult` 状态不受影响。DONE 路径删除了原来的内联写入，只保留 `artifacts.append("protocol_profile.json")`。
- **D-290-2**：`build_probe_diagnostics` 是纯函数，便于单测；`write_probe_diagnostics` 原子写并返回 `None` 表示失败。探针 `hard_fail` 分支在 `record_gate` 前调用它，成功时把 `stage-10/probe_report.json` 放在 anchors 首位，并追加 artifact。
- **签名提取**：`_TRAIN_SIGNATURE_RE` 复用探针错误文本中已有的 `train entry signature (...)`; 不重新执行生成代码。
- **traceback 尾部**：取最后一个 `ok=False` 且带 `traceback` 的步骤，保留末 20 行。

## 3. 测试

| 套件 | 结果 |
|---|---|
| `tests/test_stage10_probe_report.py` | 3 passed |
| `tests/test_integration_probe.py` | 36 passed |
| `tests/test_probe_layers.py` | 13 passed |
| `tests/test_isolation_profile.py` | 14 passed |
| 定向合计 | **66 passed** |
| 相关回归 `tests/test_rc_executor.py` + `tests/test_simulated_guard.py` | **235 passed** |

## 4. 边界

- profile 与 `probe_report.json` 都是观测产物：写入失败只影响证据完整度，不改变 Stage 10 判定。
- 只有探针**最终**硬失败才写 `probe_report.json`；一次修复后转 DONE 的 run 仍只有 `integration_probe.json`。
- 未回改历史 run，未重跑 B 站。

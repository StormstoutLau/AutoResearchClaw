---
id: arc-stage10-probe-multi-failure-and-block-edit-IMPLEMENTATION
type: design
version: 1.0
status: verified
date: 2026-12-06
depends: [arc-stage10-probe-multi-failure-and-block-edit-DESIGN]
upstream: arc-stage10-probe-multi-failure-and-block-edit-DESIGN
---

# 实施：Stage 10 探针批量失败项与块编辑修复（P-300）

## 1. 改动

| 文件 | 变更 |
|---|---|
| `researchclaw/pipeline/integration_probe.py` | 探针脚本 monitor 循环改为“记录并继续”，`_result` 输出 `failures`；`ProbeResult.failures`、解析与报告写入；新增 `repair_issues_for_target` / `repair_issues_all` |
| `researchclaw/pipeline/stage_impls/_code_generation.py` | `_next_probe_repair_round` 返回目标列表；探针修复循环改为逐目标修复 + 单次重跑；新增 `_probe_block_edit_repair`；`_request_repair_response` 改为续写 |
| `tests/test_probe_multi_failure.py` | 新增 8 例：按目标取失败、`repair_issues_all`、报告含 `failures`、块编辑成功/协议违规、脚本含累积逻辑 |
| `tests/test_stage10_probe_report.py` | 更新预算用例为列表返回，新增“返回全部失败文件”用例 |
| `tests/test_probe_layers.py` | 更新预算用例为列表返回 |
| `tests/test_codegen_truncation.py` | 截断用例改为断言续写而非重发 |

## 2. 行为

- 多个 monitor 同时失败 → 一次探针返回全部失败，`files` 为并集，`failures` 逐项列出；一轮修复覆盖全部失败文件后只重跑一次探针。
- 大文件（> 12 000 字节）探针修复 → 先请求 `@@EDIT`/`@@INSERT` 块，失败再回退整文件。
- 修复回复截断 → 续写（保留已生成内容）而不是重发同一提示。

## 3. 验证

- 定向 75 passed（`test_probe_multi_failure` + `test_integration_probe` + `test_probe_layers` + `test_stage10_probe_report`）。
- 相关回归 451 passed（`-k "stage10 or codegen or probe or validator or entrypoint or monitor or import"`）。

## 4. 边界

- import/data/train 依赖链仍遇错即停；预算仍为 3 轮；单个目标失败只跳过该文件；不自动改写生成代码。

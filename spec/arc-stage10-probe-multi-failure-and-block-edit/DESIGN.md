---
id: arc-stage10-probe-multi-failure-and-block-edit-DESIGN
type: design
version: 1.0
status: verified
date: 2026-12-06
depends: [arc-stage10-probe-multi-failure-and-block-edit-RESEARCH]
upstream: arc-stage10-probe-multi-failure-and-block-edit-RESEARCH
---

# 设计：Stage 10 探针批量失败项与块编辑修复（P-300）

## 1. 决策

| ID | 决策 | 理由 |
|---|---|---|
| D-300-1 | 探针脚本收集全部 monitor 失败，`_result` 输出 `failures`，`ProbeResult.failures` 承载；`failed_step`/`error` 保持首个失败 | 兼容既有调用方，同时让一轮修复看到全部问题 |
| D-300-2 | `_next_probe_repair_round` 返回目标列表；单轮逐目标修复并各自过 P-299 回归门，全部处理后只重跑一次探针；`repair_issues_for_target` 按目标取对应失败 | 轮次预算不变，但每轮覆盖全部失败文件 |
| D-300-3 | 大文件（`_is_large_file`）的探针修复改用 `@@EDIT`/`@@INSERT` 块编辑；截断改为续写（`_continue_truncated`）而非重发 | 块回复与修复量成正比，续写保留已生成内容 |

## 2. 判定规则

- D-300-1：仅 monitor 循环改为“记录并继续”；import/data/train 等依赖链仍遇错即停。
- D-300-2：目标列表去重且只取存在于 sources 的文件；单个目标失败（无块、语法错误、回归）只跳过该文件，其余继续；本轮无任何文件写入则结束。
- D-300-3：块编辑失败（协议违规/锚点缺失/语法错误）回退到整文件请求；续写后仍截断则按截断处理。

## 3. 接入点

1. 探针脚本 `run()` monitor 循环与 `_result`。
2. `integration_probe`：解析 `failures`、写入报告、`repair_issues_for_target` / `repair_issues_all`。
3. `_code_generation`：`_next_probe_repair_round`、探针修复循环、`_probe_block_edit_repair`、`_request_repair_response`。

## 4. 非目标

- 不改 v1/v2 分层判定；不改 `PROBE_REPAIR_ROUNDS`；不引入 editor 子代理；不自动改写生成代码。

## 5. 验收

见 [CHECKLIST](./CHECKLIST.md)。

---
id: arc-stage10-probe-diagnostics-RESEARCH
type: design
version: 1.0
status: verified
date: 2026-12-04
depends: [arc-verification-hardening-roadmap-IMPLEMENTATION]
upstream: arc-verification-hardening-roadmap-IMPLEMENTATION
---

# 调研：Stage 10 失败可诊断性收口（P-290）

> **背景**：B 站 2026-12-04 以 main `8784ff8` 单跑 Stage 10（g7-baseline，ival）失败，
> 耗时 7220s、exit 65。`gate_report.json` 记录 probe=`fail`、
> `exit_class=probe_contract`、reason=`train: ValueError: cannot reshape array of
> size 1 into shape (16,) (train entry signature (config, dataset: dict); contract
> requires (config, dataset))`。该 run 暴露两处证据缺口。

## 1. 问题与证据

| ID | 问题 | 证据 |
|---|---|---|
| D-290-1 | `protocol_profile.json` 只在 Stage 10 最终 DONE return 前写入；失败 return 直接退出，profile 缺失 | `stage-10/repair_trace.jsonl` 有 16 行（whole_file 6、block_edit 1、unset 9；model `halogen-qwen3.8-flash-next` 9、unknown 7），但 `stage-10/protocol_profile.json` MISSING |
| D-290-2 | 探针硬失败只写 `integration_probe.json`（含 steps），失败归因需人工读 traceback：目标文件、期望契约、实际签名分散在 error 文本里 | `gate_report.json` 的 reason 只有一行拼接文本；`integration_probe.json` 无 `expected/actual/target/traceback_tail` 字段 |

## 2. 根因

- D-290-1：P-286 把 profile 写入放在「所有门禁通过之后」的 DONE 路径，属于观测点位置错误——观测数据应在任何终态都可获得。
- D-290-2：`ProbeResult.error` 是面向人的字符串；`train` 步骤的 `_signature_text()` 已算出真实签名，但没有结构化落盘，也没有与蓝图契约（`contract_registry` 的 `train_model(config, dataset)`）并列展示。

## 3. 范围

本批只做两项，且不改变 Stage 10 判定语义：

1. `protocol_profile.json` 在 DONE 与 FAILED 都写入（写失败不影响 StageResult）。
2. 探针硬失败时新增 `probe_report.json`，并让 `gate_report.json` 的 probe 记录带锚点与 `failed_step/target`，`StageResult.artifacts` 列出该文件。

## 4. 关键事实

1. `write_protocol_profile(stage_dir)` 只读 `repair_trace.jsonl`，纯观测，幂等；trace 不存在时产出空 `models`。
2. `_execute_code_generation` 有多个 FAILED 早退分支（validation/alignment/metric/smoke/entry/probe/entrypoint/evidence），逐个加写入点易漏；在入口包一层 `try/finally` 可覆盖全部终态。
3. agent-backed 模式（collider_agent / `_AGENT_PLAN_SPECS`）不生成也不修复 Python，不写 profile。
4. `ProbeResult` 已含 `failed_step/code/layer/error/steps/files`；`steps[*].traceback` 保留完整 traceback，可截尾。
5. 现有 `write_probe_report` 已原子写 `integration_probe.json`，诊断文件沿用同一写入方式。

## 5. 非目标

- 不自动改写生成代码，不把真实失败降级为 soft。
- 不改变 probe 判定、白名单、修复轮次数。
- 不回改历史 run，不重跑 B 站。

## 6. 验收（本批）

| ID | 判据 |
|---|---|
| A-1 | Stage 10 返回 DONE 或 FAILED 后，`stage-10/protocol_profile.json` 都存在（非 agent 模式） |
| A-2 | profile 写失败不改变 StageResult 状态，仅 debug 日志 |
| A-3 | 探针硬失败写出 `probe_report.json`，含 `failed_step/target/expected/actual/error/traceback_tail/anchors` |
| A-4 | `train` 签名不匹配时 `expected` 为 `train_model(config, dataset)` 契约，`actual` 为探针实测签名 |
| A-5 | `gate_report.json` 的 probe=fail 记录含 `stage-10/probe_report.json` 锚点与 `failed_step/target` extra |
| A-6 | 失败 StageResult 的 `artifacts` 含 `probe_report.json` 与 `protocol_profile.json` |
| A-7 | 既有 DONE 行为不变：`integration_probe.json`、`codegen_evidence.json` 等仍正常产出 |

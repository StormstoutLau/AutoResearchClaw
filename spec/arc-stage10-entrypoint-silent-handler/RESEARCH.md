---
id: arc-stage10-entrypoint-silent-handler-RESEARCH
type: design
version: 1.0
status: verified
date: 2026-12-02
depends: [arc-stage10-probe-repair-completeness-IMPLEMENTATION]
upstream: arc-stage10-probe-repair-completeness-IMPLEMENTATION
---

# 调研：Stage 10 入口契约静默异常（P-263）

## 1. 现状

| 事实 | 证据 |
|---|---|
| P-262 复跑（b13）Stage 10 失败，耗时 10,784.99s，`exit_class=metric_invalid` | 站上 `stage-10/stage_health.json` |
| 失败原因是 `metric_scan` 的 7 个 `silent_except_pass`，行号 7/25/36/39/97/98/129 | 站上 `stage-10/metric_scan.json` 与 `gate_report.json` |
| 该门在 smoke 与 probe 之前执行，因此 P-262 的完整性门与 monitor 契约本轮未被触达 | `gate_report.json` 仅有 alignment 与 metric_scan 两条记录；无 `integration_probe.json` |
| 生成的新 `data.py` 通过 P-262 完整性检查 | 本地对站上 b13 `data.py` 运行 `check_entry_completeness` → `[]` |
| `main.py` 是入口契约修复生成的防御式代码，含 `try: ... except Exception: pass` 兜底 | 站上 `experiment/main.py` L7、25、36、39、97、98、129 |
| 旧 `entrypoint_issues` 只检查语法、`__main__` guard 与 `METRIC_DEF`，因此该候选被接受 | [entrypoint_contract.py](../../researchclaw/pipeline/entrypoint_contract.py#L77) 旧实现 |
| 入口生成提示没有禁止静默异常处理 | [entrypoint_contract.py](../../researchclaw/pipeline/entrypoint_contract.py#L171) 旧提示 |
| 窄异常处理器（如 `except ValueError: pass`）在 metric scan 中只是 warn，不应阻断 | [metric_scan.py](../../researchclaw/pipeline/metric_scan.py#L62) |

## 2. 关键事实

1. 本次失败发生在代码生成末端的指标扫描门，与数据入口、探针和 monitor 无关。
2. `metric_scan` 与入口契约各自维护判断逻辑；入口修复阶段不知道最终会被扫描门拒绝。
3. 把扫描门的 hard findings 提前纳入入口契约，可在候选写入前触发已有的重生成循环，而不是数小时后整阶段失败。
4. `metric_scan.scan_source` 已实现 broad/narrow 区分与 `pass`/常量 fallback 判定，直接复用可避免规则漂移。
5. 真实 b13 `main.py` 用新契约检查得到 7 条 issue，行号与门禁读数完全一致。

## 3. 非目标

- 不修改 `metric_scan` 的判定规则、severity 或 `stage10_metric_contract` 开关。
- 不修改数据入口、探针、monitor 与 Stage 11/12 逻辑。
- 不在本批重跑完整 Stage 10-12（合并部署后另行执行）。

## 4. 验收

| ID | 判据 |
|---|---|
| A-1 | `entrypoint_issues` 对 broad `except: pass` 返回 hard issue，指出行号与修法 |
| A-2 | 对 `except ...: return 0/0.0/None` 返回 hard issue |
| A-3 | 窄异常 `except ValueError: pass` 不被判 hard |
| A-4 | 入口生成提示明确禁止静默异常处理并要求 `WARN:` |
| A-5 | 带静默处理的候选被 `_ensure_entrypoint` 拒绝并触发重生成 |
| A-6 | 真实 b13 `main.py` 被新契约命中 7 条，行号与 metric_scan 一致 |
| A-7 | 定向与相关回归全绿 |

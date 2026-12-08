---
id: arc-stage10-contract-preflight-IMPLEMENTATION
type: design
version: 1.0
status: verified
date: 2026-12-08
depends: [arc-stage10-contract-preflight-DESIGN]
upstream: arc-stage10-contract-preflight-DESIGN
---

# 实施：P-330 改动清单（B-38 M1）

## 1. 实施概述

新增 `stage10_preflight.py` 作为写盘侧唯一静态契约入口，并把入口基础契约改为结构化来源；`_code_generation.py` 只做薄接入：写盘前增量拦截、修复轮后统一复检与报告。所有检查复用 `codegen_evidence` 与 `entrypoint_contract` 的现有实现，不执行生成代码。

## 2. 代码

| 文件 | 内容 |
|---|---|
| `researchclaw/pipeline/stage10_preflight.py`（新增） | `PreflightIssue`、14 个稳定码、`validate_stage10_candidate`、`introduced_preflight_issues`、`write_preflight_report`；支持 `exp_dir` 磁盘合入与去重 |
| `researchclaw/pipeline/entrypoint_contract.py` | 新增 `EntrypointIssue` 与 `entrypoint_issue_details`；`entrypoint_issues` 改为返回其 detail，字符串行为不变；`_SYNTH_TEMPLATE` 改为字面量 `METRIC_DEF` |
| `researchclaw/pipeline/stage_impls/_code_generation.py` | 新增 `_PREFLIGHT_DIFF_CODES`、`_preflight_regressions`；`_new_contract_issues` 追加新覆盖码；evidence 之前统一复检、写 `preflight.json`、记录 `repair_trace(phase="preflight")` |
| `tests/test_p330_stage10_preflight.py`（新增） | 14 例：好候选零误报、名称错误/不可解析、缺声明文件、缺符号、签名漂移、调用点缺参/未知 kwarg、config-only、`exp_dir` 合入、增量差集、`_new_contract_issues` 接入、报告稳定码 |

无新增依赖：只使用标准库与既有 `codegen_evidence` / `entrypoint_contract`。

## 3. 行为变化

1. 写盘前拒收新增覆盖：声明文件缺失、签名漂移、入口调用与蓝图 arity 不一致、`METRIC_DEF` 不可解析、compute 标记消失。均为“新增回归”才拒收。
2. 入口合成兜底现在输出字面量 `METRIC_DEF: <metric>`，可被名称解析与统一预检接受。
3. 修复轮结束后新增一次统一复检并写 `stage-10/preflight.json`；只记录与告警，evidence 仍是最终裁决。
4. `entrypoint_issues` 返回的字符串、顺序与内容不变。
5. probe、metric 数值契约、evidence 失败语义均不变。

## 4. 验证

- 定向 `tests/test_p330_stage10_preflight.py`：14 passed。
- Stage 10 相关回归（entrypoint/truncation/import/late-write/P-303/P-321/P-325/P-326/P-327/P-328/signature/data-entry/evidence/generation-budget/gate-registry）：268 passed。
- 全量与门禁：见 [CHECKLIST](./CHECKLIST.md)。

## 5. 边界

- 不合并修复循环预算，不做修复事务回滚与无进展逃逸（M3）。
- 不处理蓝图 metric 占位符（M2）。
- 本批不部署 B 站；p323/p327 产物作为离线回归样本。

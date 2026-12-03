---
id: arc-paper-version-lineage-roadmap-IMPLEMENTATION
type: design
version: 1.1
status: in-review
date: 2026-12-04
depends: [arc-paper-version-lineage-roadmap-DESIGN]
upstream: arc-paper-version-lineage-roadmap-DESIGN
---

# 实施计划：论文版本控制与血缘审计（登记批，未实施）

> 本文件只登记计划，**没有代码改动、没有测试结果**。

## 1. P-276 论文版本控制

| 文件 | 计划内容 |
|---|---|
| `researchclaw/pipeline/paper_versions.py`（新） | 版本登记、manifest、diff、rollback |
| `researchclaw/pipeline/stage_impls/_paper_writing.py` | Stage 17 结束后登记版本 |
| `researchclaw/pipeline/stage_impls/_review_publish.py` | Stage 19/20/22 结束后登记版本 |
| `researchclaw/cli/*` | `paper versions` / `paper diff` / `paper rollback` |
| `tests/test_paper_versions.py` | 幂等、parent、diff、rollback |

## 2. P-277 血缘与审计接线

| 文件 | 计划内容 |
|---|---|
| `researchclaw/pipeline/runner.py` | 每阶段写 checksum manifest；LLM Stage 写 action ledger；登记失败写 `E_ARTIFACT_REGISTER`；使用真实 attempt |
| `researchclaw/evidence/artifact_node.py` | 目录递归登记；逐文件 inputs/outputs 边；manifest 写入时序 |
| `researchclaw/cli/*` | `audit lineage` 只读校验 |
| `tests/test_lineage_audit.py` | manifest、目录递归、DAG、ledger、event 链差异检测 |
| `tests/test_artifact_lineage.py` | 目录跳过回归、登记失败可见、attempt 正确 |

## 3. 边界

- P-276 与 P-273 的接口在 P-273 实施时对齐。
- P-277 只读审计，不阻断 Stage。
- 两批均未开始，PROGRESS 状态为 `planned`。

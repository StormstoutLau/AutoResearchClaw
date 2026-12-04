---
id: arc-paper-version-lineage-roadmap-IMPLEMENTATION
type: design
version: 1.3
status: in-review
date: 2026-12-04
depends: [arc-paper-version-lineage-roadmap-DESIGN]
upstream: arc-paper-version-lineage-roadmap-DESIGN
---

# 实施计划：论文版本控制与血缘审计（P-276 / P-277 均已实施）

> P-276 与 P-277 均已实施并收口。

## 1. P-276 论文版本控制

| 文件 | 计划内容 |
|---|---|
| `researchclaw/pipeline/paper_versions.py`（新） | 版本登记、manifest、diff、rollback |
| `researchclaw/pipeline/runner.py` | Stage 17/19/20/22 DONE 后统一登记版本 |
| `researchclaw/cli.py` | `paper versions` / `paper diff` / `paper rollback` |
| `tests/test_paper_versions.py` | 幂等、parent、diff、rollback |

**实施（P-276）**：新增 `researchclaw/pipeline/paper_versions.py`：`register_version`
按 `PAPER_FILE_PRIORITY` 选取阶段内论文文件，复制为 `paper_versions/vNNNN/` 下的
`paper.md` 与原始文件名，写 `manifest.json`（逐文件 SHA256、primary_sha256、parent、
source_stage）与 `meta.json`；主内容相同返回 `duplicate=True`，不新增目录；`list_versions`
/ `diff_versions` / `rollback` 提供只读历史与 `run_dir/paper.md` 回滚。登记由 `runner.py`
在 Stage 17/19/20/22 DONE 后统一挂钩，失败只记 warning；CLI 新增
`researchclaw paper versions|diff|rollback`。P-273 的 `stage-19_vN` 轮次目录保持不变，
每轮 Stage 19 重跑都会产生新的内容版本。定向 7 tests passed，相关回归 84 passed。

## 2. P-277 血缘与审计接线

| 文件 | 计划内容 |
|---|---|
| `researchclaw/pipeline/runner.py` | 每阶段写 checksum manifest；LLM Stage 写 action ledger；登记失败写 `E_ARTIFACT_REGISTER`；使用真实 attempt |
| `researchclaw/evidence/artifact_node.py` | 目录递归登记；逐文件 inputs/outputs 边；manifest 写入时序 |
| `researchclaw/cli/*` | `audit lineage` 只读校验 |
| `tests/test_lineage_audit.py` | manifest、目录递归、DAG、ledger、event 链差异检测 |
| `tests/test_artifact_lineage.py` | 目录跳过回归、登记失败可见、attempt 正确 |

**实施（P-277）**：新增 `researchclaw/evidence/lineage.py`：`write_stage_manifest`
写 `stage-NN/manifest.json`（过滤缓存/临时/blob 与 manifest 自身）；
`register_stage_lineage` 递归登记阶段目录内文件、写入 ArtifactNode 的
`input_files` 逐文件边、把 `stage-NN/llm_calls.jsonl` 汇总为 `actions.jsonl`
的 `stage.llm_chat` 记录（模型、prompt/response digest、输入/输出 hash、
event seq 区间）；失败写 `lineage_report.json` 与 `gate_report.json` 的
`lineage` gate（`E_ARTIFACT_REGISTER`），默认 `warn`，`strict` 时 runner 将阶段
置为 FAILED。新增 `researchclaw/evidence/llm_trace.py`，在 `executor.execute_stage`
中给 LLM 客户端套上只记录 digest 的透明代理。`artifact_node.py` 增加目录递归、
`input_files` 字段与审计校验；`config.py` 新增 `lineage.policy`；`gate_registry.py`
注册 `lineage` gate；CLI 新增 `researchclaw audit lineage`（只读）。
定向 8 tests passed；相关回归 448 passed。

## 3. 边界

- P-276 与 P-273 的接口：`stage-19_vN` 作为轮次目录，`paper_versions` 作为内容真值。
- P-277 只读审计，不阻断 Stage；`strict` 仅作用于登记失败。
- P-276 与 P-277 均已实施（PROGRESS `done`）。

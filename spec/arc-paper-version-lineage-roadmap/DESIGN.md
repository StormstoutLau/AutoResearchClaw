---
id: arc-paper-version-lineage-roadmap-DESIGN
type: design
version: 1.3
status: in-review
date: 2026-12-04
depends: [arc-paper-version-lineage-roadmap-RESEARCH]
upstream: arc-paper-version-lineage-roadmap-RESEARCH
---

# 设计：论文版本控制与血缘审计（P-276 / P-277，均已实施）

## 1. P-276 论文版本控制与回滚（P1）

| ID | 决策 |
|---|---|
| D-276-1 | 版本库 `run_dir/paper_versions/vNNNN/`，保存该版 `paper.md`、`manifest.json`（文件 SHA256）、`meta.json`（来源 Stage、parent 版本、时间） |
| D-276-2 | Stage 17/19/20/22 完成后自动登记新版本；同一内容重复登记幂等 |
| D-276-3 | CLI：`researchclaw paper versions`、`paper diff <v1> <v2>`、`paper rollback <vN>`；rollback 只复制回当前 paper 文件，不改历史 |
| D-276-4 | P-273 的评审返修轮次消费本版本库（`stage-19_vN` 作为轮次目录，`paper_versions` 作为内容真值） |
| D-276-5 | 默认开启；版本库只追加，不删除 |

**实施（P-276）**：新增 `paper_versions.py`，Stage 17/19/20/22 DONE 时由 runner 自动登记
`paper_versions/vNNNN/`（`paper.md` + 原文件 + `manifest.json` + `meta.json`）；主内容
SHA256 相同则幂等返回；CLI 提供 `paper versions|diff|rollback`，rollback 只写回
`run_dir/paper.md`。P-273 的 `stage-19_vN` 轮次目录继续作为轮次快照，版本库是内容真值。

## 2. P-277 血缘与审计接线（P2）

| ID | 决策 |
|---|---|
| D-277-1 | 每个 DONE Stage 自动写 `stage-NN/manifest.json`（复用 `hitl/checksums.py`） |
| D-277-2 | 普通 LLM Stage 也写 action ledger：模型、prompt/response digest、输入/输出 artifact hash、event seq 区间（不存原文） |
| D-277-3 | ArtifactNode 增加逐文件边：`inputs` 记录实际读取的文件 hash，`outputs` 记录写入文件 hash；保留阶段级 parent |
| D-277-4 | 新增只读命令 `researchclaw audit lineage`：校验 manifest、节点 DAG、action ledger、event 链，输出差异 |
| D-277-5 | 审计命令不接硬门禁；失败只报告，不影响 Stage 成功语义 |
| D-277-6 | ArtifactNode 递归登记目录内文件（`experiment/`、`runs/`），排除 `artifacts/blobs`、缓存与临时文件；locator 保留 run 内相对路径 |
| D-277-7 | 登记失败写 `E_ARTIFACT_REGISTER` 到阶段 gate report；`lineage.policy=warn`（默认）只记录，`strict` 才阻断 |
| D-277-8 | `attempt` 使用真实阶段尝试号；`manifest.json` 在阶段标记 DONE 前写入；`audit lineage` 校验 manifest 与节点一致 |

**实施（P-277）**：新增 `evidence/lineage.py`（manifest、目录递归节点、逐文件
inputs 边、action ledger、失败报告）与 `evidence/llm_trace.py`（prompt/response
digest 代理）；`runner.py` 在 DONE 块按 `config.lineage.policy` 登记；CLI 增加
`audit lineage`；`E_ARTIFACT_REGISTER` 写入阶段 `gate_report.json` 的 `lineage`
gate。默认 `warn`，`strict` 才阻断；审计命令保持只读。

## 3. 边界

- P-276 不实现评审返修逻辑（P-273 负责）。
- P-277 不引入新依赖、不执行外部命令。
- P-277 的 `strict` 仅作用于阶段登记失败，不改变 `audit lineage` 的只读语义。
- 两批均默认不改变既有 Stage 1–23 的成功/失败语义。

## 4. 非目标

- P-276 与 P-277 均已实施；本 spec 不再新增阶段语义。
- 不处理数学—算法—程序一致性（auto_prover 接线另议）。

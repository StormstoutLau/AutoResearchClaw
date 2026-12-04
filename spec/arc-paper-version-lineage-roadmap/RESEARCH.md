---
id: arc-paper-version-lineage-roadmap-RESEARCH
type: design
version: 1.2
status: in-review
date: 2026-12-04
depends: [arc-academic-reasoning-roadmap-IMPLEMENTATION]
upstream: arc-academic-reasoning-roadmap-IMPLEMENTATION
---

# 调研：论文版本控制与血缘审计缺口（P-276 / P-277）

## 1. 背景

对“论文版本控制、数据/算法/程序/表述血缘追溯、一致性、学术推理规范”的核查
发现：运行级血缘与数值/引用一致性已有基础设施，但论文没有显式版本序列，
审计工具存在但未接线。本批只登记 P-276/P-277，不实施。

## 2. 现状证据

| 事实 | 证据 |
|---|---|
| Stage 17 写 `paper_draft.md`，Stage 19 写 `paper_revised.md`，Stage 20 写质量报告，Stage 22 导出 | `_paper_writing.py` / `_review_publish.py` |
| 每个 DONE Stage 的顶层文件注册为内容寻址 ArtifactNode（parent=上一阶段全部产物） | [runner.py](../../researchclaw/pipeline/runner.py#L1060-L1074)、[artifact_node.py](../../researchclaw/evidence/artifact_node.py#L120-L166) |
| 事件流为哈希链；动作账本记录输入/输出 hash、参数摘要、环境/seed | [event_log.py](../../researchclaw/runtime/event_log.py#L1)、[action_ledger.py](../../researchclaw/runtime/action_ledger.py#L1-L20) |
| 每阶段 SHA256 manifest 工具存在，但主流程不调用 | [checksums.py](../../researchclaw/hitl/checksums.py#L53-L116) |
| 写授权、steps.jsonl、attempt/repair trace 提供文件级摘要 | `runtime/grant.py`、`pipeline/step_journal.py` |
| 普通 LLM Stage 不写 action ledger；ArtifactNode 无逐文件 input→output 边 | 代码检索 |

## 3. 缺口

1. **论文版本**：没有 `paper_vN` 版本库、没有 diff/rollback；重跑覆盖 Stage 目录，
   只能靠 ArtifactNode 的 hash/blob 间接找回内容。
2. **血缘审计**：checksum manifest 未自动写；action ledger 不覆盖普通 LLM Stage；
   ArtifactNode 的 parent 是阶段级，无法回答“这段论文表述来自哪次实验/哪个文件”。
3. **一致性**：数值/引用已有门禁；数学—算法—程序一致性仍弱，但不在本批范围。

## 4. 登记范围

| 批次 | 主题 | 优先级 |
|---|---|---|
| P-276 | 论文版本控制与回滚 | P1 |
| P-277 | 血缘与审计接线 | P2 |

## 5. v1.1 升级：目录递归与登记可见性（2026-12-04）

| 事实 | 证据 |
|---|---|
| `register_stage_artifacts` 只登记 `is_file()`，`experiment/`、`runs/` 目录被跳过 | [artifact_node.py](../../researchclaw/evidence/artifact_node.py#L208-L250) |
| 阶段产物登记异常只 warning，不写 gate/审计记录 | [runner.py](../../researchclaw/pipeline/runner.py#L1060-L1074) |
| 登记 attempt 固定为 1，重试产物与首次产物同标识 | [runner.py](../../researchclaw/pipeline/runner.py#L1064-L1070) |

升级范围：D-277-6..8；仍只读审计，不接硬门禁。

## 6. v1.2 实施：血缘与审计接线（2026-12-04）

P-277 已按 D-277-1..8 实施：`evidence/lineage.py` 在每阶段 DONE 时写
`stage-NN/manifest.json`、递归登记目录内文件并记录逐文件 inputs 边；
`evidence/llm_trace.py` 只保存 prompt/response digest，runner 汇总为
`actions.jsonl` 的 `stage.llm_chat` 记录；登记失败写 `E_ARTIFACT_REGISTER`
到阶段 gate report，`lineage.policy=warn` 默认只告警、`strict` 才阻断；
`researchclaw audit lineage` 为只读校验，不接硬门禁。

## 7. 非目标

- P-276 不实现评审返修轮次（归 P-273）；P-277 不接入硬门禁（只读审计）。

## 8. 验收（登记与实施）

| ID | 判据 |
|---|---|
| A-1 | P-276/P-277 在 PROGRESS 登记并标记 `done` |
| A-2 | 四份文档齐全，实施范围与边界明确 |
| A-3 | 每批 5/5 session 与 digest 绑定 |
| A-4 | 登记批与实施批门禁全绿 |

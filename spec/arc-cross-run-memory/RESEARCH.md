---
id: arc-cross-run-memory-RESEARCH
type: design
version: 0.1
status: draft
date: 2026-12-09
depends: [arc-stage10-tooling-and-skills, arc-stage10-last-good-entrypoint]
upstream: arc-master-roadmap
---

# 调研（草案）：跨 run 经验记忆（B-40）

> **编号说明**：用户建议编号 B-36，但 B-36 已被「Stage 10 repair 层可用性」占用，
> 按登记顺序顺延为 **B-40**。
> **本批只登记**：不实现、不改配置；为后续记忆批次提供证据与决策锚点。

## 1. 问题

ARC 已有 Stage 10 失败经验写入与 prompt 注入，但没有 Hermes / OpenClaw 式的持久记忆：
无统一 durable store、无跨项目隔离、无检索/衰减、无“有效修复”验证，`memory/` 模块完整实现
却零消费者。

## 2. 已核事实

| # | 事实 | 证据 |
|---|---|---|
| E-1 | Stage 10 失败会写 `run_dir/evolution/lessons.jsonl` | `record_stage_lesson`（[evolution.py L271](../../researchclaw/evolution.py#L271)）；p343 现有 **19** 条 Stage 10 lessons |
| E-2 | 跨 run 读取已存在但很窄 | `_cross_run_contract_rules` 扫 `run_dir.parent/*/evolution/lessons.jsonl`，只取 `stage_num==10` 的最近 5 条、每条 200 字（[_code_generation.py L588-L626](../../researchclaw/pipeline/stage_impls/_code_generation.py#L588-L626)），注入生成 prompt（L3266） |
| E-3 | 本轮修复读取当前 run | `_run_lessons_summary`（L629）注入 per-file/probe 修复 prompt（L3556/L4903） |
| E-4 | 无项目/主题隔离 | 同上，扫描同机所有 sibling run；p343 的 lessons 含 2026-12-04 的旧 reshape 失败与 p342 的 hard_validation 记录 |
| E-5 | 记忆库未接线 | `researchclaw/memory/`（store/decay/embeddings/retriever + 三类记忆）无外部消费者；`EvolutionStore.export_to_memory` 无调用者 |
| E-6 | 经验→技能默认关闭 | `MetaClawBridgeConfig.enabled=False`；B 站无 `~/.metaclaw`；`lesson_to_skill` 仅在 bridge 启用时调用 |
| E-7 | kill 会丢收尾总结 | p342 被停止后未执行 run 结束的经验提取；仅保留过程中写入的记录 |
| E-8 | overlay 命名误导 | `build_overlay` 标题写 “Lessons from Prior Runs”，实际读当前 run 的 `lessons.jsonl`（[evolution.py L541-L603](../../researchclaw/evolution.py#L541-L603)） |

## 3. 对照 Hermes / OpenClaw

| 维度 | ARC 现状 | Hermes | OpenClaw |
|---|---|---|---|
| 载体 | 每 run `lessons.jsonl` 自由文本 | durable memory + skill + nudge engine | workspace Markdown（`MEMORY.md` + 日记），文件即真相 |
| 写入 | 失败时写；kill 无收尾 | 任务后验证→保存 lesson→必要时改 skill | 会话中写文件 |
| 读取 | 生成/修复 prompt 注入最近 5 条 | 行动前检索记忆/技能 | 会话开始读昨日/今日 |
| 检索/衰减 | 无 | FTS5 + 记忆管理插件 | SQLite 语义索引 + 日记归档 |
| 技能化 | 已实现但默认关闭 | 一等公民（skill patch） | 插件化 |
| 隔离 | 同机 sibling run 全扫 | 用户/项目级 | agent workspace 级 |

来源：Hermes 自改进指南（hermes-agent.ai）、阿里云 Hermes 源码拆解、Hermes FTS5 记忆插件、
OpenClaw Memory 文档（docs.openclaw.ai/concepts/memory）。

## 4. 风险

| ID | 风险 | 后果 |
|---|---|---|
| R-1 | 陈旧/跨主题经验被注入 | 负迁移：把别的主题/旧版本的失败当成当前约束 |
| R-2 | 只有失败描述，没有“修复是否有效” | 错误归因被固化 |
| R-3 | 自由文本无去重/衰减 | prompt 膨胀，相关性下降 |
| R-4 | kill/崩溃丢收尾总结 | 关键教训缺失 |
| R-5 | 全局库若不做隔离 | 跨项目信息泄漏 |

## 5. 决策锚点（M-1..M-7）

| ID | 锚点 | 触发条件 | 可测量验收 |
|---|---|---|---|
| M-1 | 记忆键 = project/topic + stage + 错误签名（code/file/gate） | 接全局存储前 | 跨主题误命中率可测 |
| M-2 | durable store：复用 `memory/`（JSONL + decay + embeddings），落 `~/.researchclaw/memory` | M-1 定稿 | 重启后仍可召回；衰减可配置 |
| M-3 | 写入：失败即写 + run 结束汇总；kill 不丢 | 任一 run | 失败后 1 分钟内可查；汇总幂等 |
| M-4 | 读取：行动前 top-k 召回（token 上限），按相关性而非“最近” | M-2 完成 | 注入预算 ≤ N 字；误导率对比 |
| M-5 | 效果验证：lesson→修复→是否复现；无效经验降权 | 修复闭环 | 复发率下降可测 |
| M-6 | 技能蒸馏：lesson→skill（MetaClaw 或本地） | 同类错误重复 ≥3 | 新 skill 命中且不复现 |
| M-7 | 隔离与脱敏：按项目分区，禁止跨项目检索 | 全局库启用 | 跨项目泄漏 = 0 |

## 6. 分级方案

| 级别 | 内容 |
|---|---|
| A（最小） | 修 R-1：`_cross_run_contract_rules` 按 topic/project 过滤 + 经验条数/长度上限；修正 overlay 标题 |
| B（推荐） | A + 接通 `memory/`（M-2）+ 行动前召回（M-4）+ 失败即写/收尾汇总（M-3） |
| C（后续） | 效果验证（M-5）与技能蒸馏（M-6），依赖重复失败样本 ≥3 |

## 7. 非目标

- 不训练/微调模型；不引入向量数据库依赖（优先复用现有 JSONL + 可选 embeddings）。
- 不把记忆当门禁判据；不替代 M1/M2/M3 的机械校验。
- 不跨项目共享原始失败文本。

## 8. 验收（立项层）

| ID | 判据 |
|---|---|
| R-1 | E-1..E-8 均有文件/日志锚点 |
| R-2 | Hermes/OpenClaw 对照有可回源链接 |
| R-3 | M-1..M-7 均有触发条件与可测量验收 |
| R-4 | A/B/C 可比较，B 的成本与回退点明确 |
| R-5 | 不改变 evidence/Stage 10 运行时语义（纯登记） |

## 9. 来源

- Hermes 自改进指南：https://hermes-agent.ai/blog/self-improving-ai-guide
- 阿里云 Hermes 源码拆解：https://www.alibabacloud.com/blog/deep-dive-into-source-code-how-hermes-agent-achieves-self-improving_603216
- Hermes FTS5 记忆插件：https://hermes-agent.nousresearch.com/marketplace/hermes-self-healing-context
- OpenClaw Memory：https://docs.openclaw.ai/concepts/memory
- OpenClaw 记忆解析：https://provision.ai/openclaw-memory

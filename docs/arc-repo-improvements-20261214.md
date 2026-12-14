# 本仓库相对原 ARC 项目的改进盘点（2026-12-14）

> **性质**：Layer-0 盘点文档，零代码 / 零门禁变更。本文只记录可复核的事实与增量范围，不新增实施承诺。
> **基线**：上游 `aiming-lab/AutoResearchClaw` v0.5.0（本仓库 `pyproject.toml` 声明版本同为 0.5.0）；本仓库 origin 为 `StormstoutLau/AutoResearchClaw`。
> **口径**：v0.4 的人机协同（HITL 六模式）、v0.5 的多领域实验代理与 ARC-Bench、技能库等能力来自上游主线，**不计入**本仓库增量。增量仅统计 `spec/arc-*` 批次、`docs/` 现场取证与对应代码/门禁改动。
> **取证**：`git log`（697 提交，末次 2026-12-13）、[PROGRESS.md](PROGRESS.md)（P-001…P-348）、[arc-master-roadmap.md](../arc-master-roadmap.md)（G0a–G8b）、`spec/` 目录清单（230 个，含 `templates`，其中 `arc-*` 229 个）、`docs/` 96 份 Markdown。

---

## 1. 结论摘要

1. 原 ARC 解决的是「**能不能自动写完一篇论文**」：23 阶段管线 + 多智能体 + 沙箱 + HITL。
2. 本仓库补的是「**在真实长跑、跨机器、可审计的生产条件下，结果是否可信、失败是否可恢复、改动是否可追溯**」——即工程治理、运行时可靠性与实验链硬化。
3. 增量的主要重量在 **Stage 10 生成链硬化**（约百个 `arc-stage10-*` 批次）与 **G1 运行时可恢复**，其次是 **G0b 治理基座**与 **G2 学术证据内核**。
4. 治理形态本身是最大的结构差异：每批改动必须有四文档（RESEARCH/DESIGN/IMPLEMENTATION/CHECKLIST）、五步决策流（research → design → implement → verify → finalize）、会话留痕（`tools/spec_runner/sessions/specwf-*.jsonl`）与 10 个 pre-commit 机械门禁。

---

## 2. 增量总表

| # | 方向 | 原项目基线 | 本仓库增量 | 代表批次 |
|---|---|---|---|---|
| 1 | 治理基座 | CI + 测试 | Spec 工作流五步决策流、四文档强制、grandfather 棘轮策略、派生视图（`docs/CONSOLE.md`、`docs/REPO_STATS.md` 由脚本生成、禁止手改）、覆盖率闭合门禁（R=0） | G0a/G0b：P-001、P-021、P-024 |
| 2 | 安全与卫生 | 无专项 | 私有端点/凭据扫描钩子、私网地址环境变量化、历史提交全量脱敏（filter-repo 重写 323 提交、全历史 0 命中）、门禁 fail-closed | G-1：P-006、P-009、P-010 |
| 3 | 运行时可靠性 | checkpoint 续跑 | 事件内核（信封 + 链哈希 + fsync + 滚动/配额/保留）、supervisor 与租约续期、退出码契约（含 85 暂停）、SSE 游标 / `Last-Event-ID` / `stream.gap`、checkpoint 事件重建、真实子进程重启、Windows 安全探活 | G1：P-027、P-029、P-031、P-033、P-040 |
| 4 | 学术证据内核 | 无 | 学术八条判据机械化（AR-01..08）、C1–C7 JSON Schema 契约与正反 fixture、auto_prover 65 项依赖闭包 vendor（许可四件套 + 逐文件 sha256）、Lean 4 sidecar 与降级矩阵、离线审计 | G2：P-047–P-049、M3/M5 |
| 5 | 生产脊柱与血缘 | 无专项 | claim spine、阶段事件、产物血缘、治理 K5、缩进/制表符等文档一致性修复 | G3 系列 |
| 6 | 工具与沙箱边界 | 内置工具 | 工具注册表与动态工具、tool 事件、沙箱资源上限、宿主边界、MCP 对齐 | G4：P-099–P-106 |
| 7 | 知识接入 / 预算治理 | — | Grounded QA 知识接入；模型分层与预算治理 | G5：P-155；G6：P-158 |
| 8 | 长时程与并发 | 单进程串行 | 双平面并发、HITL 上下文压缩、run-id 稳定性、漂移守卫、soak 压测 | G7（13/15） |
| 9 | 研究计划 | 单次计划 | 研究计划生成与计划演进（plan evolution） | G8a：P-152；G8b：P-156 |
| 10 | Stage 10 生成链硬化 | 基础代码生成 + repair | 蓝图完整性/分段/预算、上下文压缩、入口与符号契约、monitor 构造契约、repair 停损/最小编辑/事务化、截断续写、工作区卫生、跨 run 契约规则、discovered-monitors 常量分修复等 | `arc-stage10-*` 全系（约百个批次） |
| 11 | Stage 12 指标契约 | `metric_key` 只读 `config.experiment.metric_key`，默认占位符 `primary_metric` ⇒ 真实实验被判 `metric_invalid` | 四档解析链（metric_source → exp_plan → expectation → config）、名称形态归一、层级区分（path/mean/top）、显式失败码（ambiguous / degenerate / missing / placeholder）、审计五字段写入 `stage-12/metric_contract.json` | P-348（当前分支） |
| 12 | 多节点现场验证 | 无 | B 站独立 live 验证：LLM 端点/1M 上下文实测、Stage 10/11/12 逐阶段取证、`git archive` 包 + `PYTHONPATH` 零侵入部署、混合生成器守卫（`deploy_manifest.json`）的运维口径 | P-007/P-008、`docs/arc-b-site-*.md` |

---

## 3. 可复核的量化事实

| 项 | 读数 | 取证方式 |
|---|---|---|
| 提交总数 | 697（末次 2026-12-13） | `git log --oneline \| wc -l` |
| 批次规格目录 | 230（`arc-*` 229 + `templates`） | `ls spec/` |
| P 级任务登记 | P-001…P-348（[PROGRESS.md](PROGRESS.md)） | 表格行 |
| 现场取证文档 | 96 份 Markdown（`docs/`） | `ls docs/*.md` |
| pre-commit 门禁 | 10 个（DC 契约、M7 证据账本、Repo stats、Step 决策流、CONSOLE 生成、CLI 黑盒、私有端点、code-agent 接线、rework 图、CI 覆盖率） | `pre-commit run` 输出 |
| 运行时预算 | 磁盘 1.8T 中已用 768G（B 站，2026-12-14） | `df -h /home` |

---

## 4. 与上游的关系与边界

- **同源**：`researchclaw` 包名、23 阶段枚举、CLI、HITL、领域执行器与 ARC-Bench 均沿用上游；本仓库未改写这些能力的对外接口。
- **分叉点**：本仓库把「门禁、证据、恢复、审计」做成了一等公民——`scripts/spec/`（10 钩子与派生视图）、`researchclaw/pipeline/{events,supervisor,repro_manifest,stage_snapshot}`、`researchclaw/vendor/auto_prover`、`spec/arc-*` 均为上游没有的结构。
- **未计入**：上游 v0.4/v0.5 的新增能力、上游自带测试与文档，不计入本文任何一行。
- **诚实边界**：本文不做「改进幅度百分比」的量化；无统一基准可对齐（上游无对应验收项），故只列方向、批次与代码锚点。

---

## 5. 关联

- 路线与状态真值：[arc-master-roadmap.md](../arc-master-roadmap.md)
- 任务登记：[PROGRESS.md](PROGRESS.md)
- 当前批次：[spec/arc-metric-contract-resolution/](../spec/arc-metric-contract-resolution/)（P-348，DESIGN v1.5 / IMPLEMENTATION v1.2 / CHECKLIST v1.5）
- B 站取证：[arc-b-site-stage12-metric-contract-20261212.md](arc-b-site-stage12-metric-contract-20261212.md)、[arc-b-site-housekeeping-20261212.md](arc-b-site-housekeeping-20261212.md)、[arc-b-site-stage10-postmortem-20261126.md](arc-b-site-stage10-postmortem-20261126.md)
- P-348 现场重跑记录：[arc-b-site-p348-stage12-rerun-20261214.md](arc-b-site-p348-stage12-rerun-20261214.md)

---
id: arc-stage10-research-tools-web-fetch-RESEARCH
type: design
version: 1.0
status: verified
date: 2026-12-07
depends: []
upstream: null
---

# 调研：免 key 学术检索与 WebFetch（P-313）

## 1. 问题（P-305 缺口 A-1..A-6 的网络部分）

P-312 已能机械校验证据，但没有真正的 T1 生产者：p312 的 `research_evidence.json` 只有 3 条降级（`no_repositories_found`、`code_search_skipped_no_token`、`no_reference_code`），`claims` 为空。代码检索依赖 `GITHUB_TOKEN` 且只能产出 T3，所以证据门禁永远不会被真实证据触发。

## 2. 证据与依据

- arXiv（Atom API）、OpenAlex、Crossref 均提供免 key、稳定标识（`arXiv id` / `DOI`）的 REST 接口，可作为 T1/T2 来源。
- p312 B 站产物：`research_evidence.json` 446 B，claims 空 + 三条降级，说明「引用需求」存在但供给为零。
- 学术依据：arXiv 2310.01798 指出无外部反馈的自我纠错会退化；2407.01489（Agentless）与 2405.15793（SWE-agent）证明「先检索定位、再最小修改」优于一次性生成；2406.10279 报告包/API 幻觉约 21.7%，需要可核验的外部引用。

## 3. 约束

- 不要求任何 API key；不新增第三方依赖（仅 stdlib `urllib`/`xml`）。
- WebFetch 只允许 https、公网主机，拒绝 localhost/私网/保留地址；单次 8s、2MB、8000 字符上限。
- 工具不可用或模型不调用时降级，不得让 Stage 10 崩溃。
- 只有产出 claim 时才启用阻断（fail-closed），空证据仍只告警，避免历史 run 全部卡死。

## 4. 验收

| ID | 判据 |
|---|---|
| R-1 | arXiv/OpenAlex 结果带 `ref/date/layer=T1`；Crossref 为 T2 |
| R-2 | 仅当去重后 ≥2 个独立 `ref` 才生成 claim，否则记降级 |
| R-3 | 工具失败/无调用均落 degradation（含 tool/reason/fallback） |
| R-4 | WebFetch 拒绝非 https 与私网地址，正文截断到上限 |
| R-5 | research_tools 产出 claims 且其校验有问题时 Stage 10 阻断；T3-only 代码检索证据不阻断 |

---
id: arc-stage10-research-tools-web-fetch-DESIGN
type: design
version: 1.0
status: verified
date: 2026-12-07
depends: [arc-stage10-research-tools-web-fetch-RESEARCH]
upstream: arc-stage10-research-tools-web-fetch-RESEARCH
---

# 设计：免 key 检索工具与 T1 证据生产（P-313）

## 1. 工具

| 工具 | 来源 | Layer | 输入 |
|---|---|---|---|
| `search_arxiv` | `export.arxiv.org/api/query`（Atom） | T1 | `{query, limit}` |
| `search_openalex` | `api.openalex.org/works` | T1 | `{query, limit}` |
| `lookup_crossref` | `api.crossref.org/works/{doi}` | T2 | `{doi}` |
| `fetch_url` | 任意公开 https 页面 | T3 | `{url}` |

## 2. 安全规则

| ID | 规则 |
|---|---|
| S-1 | 仅 `https`；拒绝 `localhost`、`*.local`、`*.internal` 与保留主机 |
| S-2 | IP 直连时拒绝 private/loopback/reserved 地址 |
| S-3 | 超时 8s，响应体 ≤2MB，WebFetch 文本 ≤8000 字符 |

## 3. 证据聚合

| ID | 规则 |
|---|---|
| A-1 | 每个成功结果转 source：`ref/layer/date/version/verified` |
| A-2 | 按 `ref` 去重；≥2 个独立 `ref` 才生成一条 claim |
| A-3 | 成功但来源不足 → degradation（`fewer than two independent sources`） |
| A-4 | 调用失败或模型零调用 → degradation，`fallback=code_search` |

## 4. 决策

| ID | 决策 | 理由 |
|---|---|---|
| D-313-1 | 工具预算 `max_rounds=2, max_calls=4, max_tokens=2048` | 与 P-310 工具循环上限一致，避免调研吞掉生成预算 |
| D-313-2 | 与 P-312 已有证据合并后统一 `validate_evidence` | 单一校验入口，代码检索 T3 与学术 T1 共存 |
| D-313-3 | 仅当 research_tools 产出 claims 且其校验有问题 → `RuntimeError`；P-312 的 T3 代码检索 claim 仅告警 | T3-only claim 永远缺 T1，若按合并结果阻断会拒绝所有有仓库命中的 run |
| D-313-4 | 工具异常吞掉只记 debug，`RuntimeError` 原样抛出 | 网络不可用不应阻断生成，契约违规必须阻断 |

## 5. 边界

- 不做 PDF 全文解析、不做网页爬取、不发送任何凭证。
- 不评价 claim 语义质量；只保证来源形态与标识可核验。
- 证据文件仍为 `stage-10/research_evidence.json`。

## 6. 验收

见 [CHECKLIST](./CHECKLIST.md)。

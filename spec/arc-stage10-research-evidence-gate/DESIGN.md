---
id: arc-stage10-research-evidence-gate-DESIGN
type: design
version: 1.0
status: verified
date: 2026-12-07
depends: [arc-stage10-research-evidence-gate-RESEARCH]
upstream: arc-stage10-research-evidence-gate-RESEARCH
---

# 设计：证据契约（P-312）

## 1. 契约

```json
{
  "claims": [{
    "statement": "...",
    "sources": [{"ref": "...", "layer": "T1|T2|T3", "date": "YYYY-MM-DD",
                 "version": "...", "verified": true}]
  }],
  "degradations": [{"tool": "...", "reason": "...", "fallback": "..."}],
  "generated_at": "YYYY-MM-DD"
}
```

## 2. 规则

| ID | 规则 |
|---|---|
| V-1 | 每个 claim ≥2 个不同 `ref` |
| V-2 | 每个 claim ≥1 个 `layer == T1` |
| V-3 | 每个 source 必须有 `ref`、合法 layer、`YYYY-MM-DD` 日期、`verified == true` |
| V-4 | 每条 degradation 必须有 `tool`/`reason`/`fallback` |
| V-5 | `claims` 为空且 `degradations` 为空 → fail-closed |

## 3. 决策

| ID | 决策 | 理由 |
|---|---|---|
| D-312-1 | 校验器纯函数 `validate_evidence(payload) -> list[str]` | 可测试、可复用，无副作用 |
| D-312-2 | `write_evidence` 先校验再写，问题返回给调用方 | 一份文件同时承载结论与问题 |
| D-312-3 | 代码检索结果转 T3 证据（URL/日期/updated_at） | 现有唯一可落盘的生产者 |
| D-312-4 | 本批写盘 + 告警，不阻断 | T3-only 证据必然缺 T1，阻断会卡死所有现有 run；等 P-313 接入多源检索后开启阻断 |

## 4. 边界

- 不解析 URL 可达性（离线环境无法保证）。
- 不评价 claim 内容质量，只校验形态。
- 证据文件位于 `stage-10/research_evidence.json`。

## 5. 验收

见 [CHECKLIST](./CHECKLIST.md)。

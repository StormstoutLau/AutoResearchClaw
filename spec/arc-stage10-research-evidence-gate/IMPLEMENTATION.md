---
id: arc-stage10-research-evidence-gate-IMPLEMENTATION
type: design
version: 1.0
status: verified
date: 2026-12-07
depends: [arc-stage10-research-evidence-gate-DESIGN]
upstream: arc-stage10-research-evidence-gate-DESIGN
---

# 实施：P-312 改动清单

## 1. 代码

| 文件 | 内容 |
|---|---|
| `researchclaw/pipeline/research_evidence.py`（新增） | `SOURCE_LAYERS`、`validate_evidence`、`build_evidence`、`evidence_from_code_search`、`write_evidence`、`load_evidence` |
| `researchclaw/pipeline/stage_impls/_code_generation.py` | 代码检索后生成并写入 `stage-10/research_evidence.json`，问题数与首条告警入日志 |

## 2. 测试

`tests/test_p312_research_evidence.py`（8 例）：

- 合法证据通过；
- 来源不足、缺 T1、日期/验证缺失、空证据 fail-closed、降级字段缺失；
- 代码检索转 T3 证据并保留降级；
- 写/读往返与缺失文件。

## 3. 验证

- 定向 8 passed；相关回归 199 passed（8 skipped 为既有平台跳过）。
- 门禁：dc / step-gate / verify-anchor / backflow / step_enforce / console / repo_stats / pre-commit。

## 4. 边界

- 本批不阻断（见 D-312-4）。
- 不修改代码检索本身与探针逻辑。

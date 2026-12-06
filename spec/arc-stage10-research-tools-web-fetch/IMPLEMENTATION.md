---
id: arc-stage10-research-tools-web-fetch-IMPLEMENTATION
type: design
version: 1.0
status: verified
date: 2026-12-07
depends: [arc-stage10-research-tools-web-fetch-DESIGN]
upstream: arc-stage10-research-tools-web-fetch-DESIGN
---

# 实施：P-313 改动清单

## 1. 代码

| 文件 | 内容 |
|---|---|
| `researchclaw/agents/research_tools.py`（新增） | `_safe_url`（https/公网校验）、`_http_get`（8s、2MB）、`search_arxiv`、`search_openalex`、`lookup_crossref`、`fetch_url`、`tool_specs`、`execute_tool`、`claims_from_tool_calls`、`collect_research_evidence` |
| `researchclaw/pipeline/stage_impls/_code_generation.py` | P-312 证据块之后调用 `collect_research_evidence`，与现有证据合并、校验、写盘；research_tools 产出 claims 且校验有问题时 `RuntimeError` 阻断（T3-only 代码检索证据仍只告警） |

## 2. 测试

`tests/test_p313_research_tools.py`（14 例）：

- arXiv/OpenAlex/Crossref 解析与 layer 标注；
- 去重后不足两个来源 → 降级；工具失败 → 降级；零调用 → 降级；
- WebFetch 拒绝 http/私网/保留地址，正文截断；
- `execute_tool` 未知工具与参数错误返回 `success=False`。

## 3. 验证

- 定向 14 passed；相关回归（research/evidence/tool_loop）164 passed, 8 skipped。
- 门禁：dc / step-gate / verify-anchor / backflow / step_enforce / console / repo_stats / pre-commit。

## 4. 边界

- 网络不可用时工具返回失败并降级，Stage 10 继续。
- 不修改 `LLMClient`、P-310 工具循环与 P-312 校验规则。

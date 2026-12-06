---
id: arc-stage10-dependency-evidence-IMPLEMENTATION
type: design
version: 1.0
status: verified
date: 2026-12-07
depends: [arc-stage10-dependency-evidence-DESIGN]
upstream: arc-stage10-dependency-evidence-DESIGN
---

# 实施：P-309 改动清单

## 1. 代码

| 文件 | 改动 |
|---|---|
| `researchclaw/agents/dependency_evidence.py`（新增） | `_installed_modules`、`_distribution_summary`、`mentioned_packages`、`module_signatures`、`build_dependency_evidence` |
| `researchclaw/pipeline/stage_impls/_code_generation.py` | CodeAgent 调用前生成 `_dep_evidence` 并追加到 `pkg_hint` |

## 2. 测试

`tests/test_p309_dependency_evidence.py`（5 例）：

- 提及匹配（SciPy/torch）与不匹配；
- 渲染包含版本、Summary 与签名；
- 字符预算截断；
- 未提及时返回空串；
- 真实模块 `json` 的签名抽取。

## 3. 验证

- 定向 5 passed；相关回归 143 passed。
- 门禁：dc / step-gate / verify-anchor / backflow / step_enforce / console / repo_stats / pre-commit。

## 4. 边界

- 不引入网络调用。
- 不改变 `pkg_hint` 的既有内容，只追加。

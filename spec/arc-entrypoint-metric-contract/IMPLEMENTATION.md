---
id: arc-entrypoint-metric-contract-IMPLEMENTATION
type: design
version: 1.0
status: verified
date: 2026-12-08
depends: [arc-entrypoint-metric-contract-DESIGN]
upstream: arc-entrypoint-metric-contract-DESIGN
---

# 实施：P-328 改动清单

## 1. 代码

| 文件 | 内容 |
|---|---|
| `researchclaw/pipeline/stage_impls/_code_generation.py` | 新增 `_entrypoint_contract_issues`；`_generate_entrypoint` / `_ensure_entrypoint` 改用该 helper；`_new_contract_issues` 增加可选 `metric` 参数并在 before/after 比较中使用；4 处调用传入 metric |
| `tests/test_p328_entrypoint_metric_contract.py`（新增） | 4 例：错误名称写盘前修复、重试收到名称原因、一致时不生成、仅拦截新增不一致 |
| `spec/arc-entrypoint-metric-contract/` | 本批四文档 |

无新增依赖：复用 `entrypoint_metric_name` 与 `normalize_metric`。

## 2. 行为变化

1. 入口候选的 `METRIC_DEF` 名称与蓝图 metric 不一致时，在写盘前被拒绝。
2. P-326 的重试提示携带实际名称与期望名称，模型可定向修正。
3. 名称一致或 metric 为空时行为不变。
4. evidence gate 仍作为最终兜底，语义不变。

## 3. 验证

- 定向 `tests/test_p328_entrypoint_metric_contract.py`：4 passed。
- 定向合计（P-303/P-306/P-321/P-325/P-326/P-327/P-328/entrypoint/truncation/probe）：128 passed。
- 全量与门禁：见 [CHECKLIST](./CHECKLIST.md)。

## 4. 边界

- 不处理蓝图 metric 为 `primary_metric` 占位符的上游问题。
- 不修改 evidence gate、probe 与静态门禁。
- 本批不部署 B 站；p327 结果作为基线。

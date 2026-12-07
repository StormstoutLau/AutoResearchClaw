---
id: arc-call-site-missing-arguments-IMPLEMENTATION
type: design
version: 1.0
status: verified
date: 2026-12-08
depends: [arc-call-site-missing-arguments-DESIGN]
upstream: arc-call-site-missing-arguments-DESIGN
---

# 实施：P-327 改动清单

## 1. 代码

| 文件 | 内容 |
|---|---|
| `researchclaw/pipeline/codegen_evidence.py` | `call_site_issues` 在未知 kwarg 检查后新增“缺少必填位置参数”判定：按位置实参映射形参名并合并关键字名，报告未提供的必填参数；变参调用/定义继续跳过 |
| `tests/test_p327_call_site_missing_args.py`（新增） | 6 例：全缺参、部分缺参、关键字/混合提供、默认值、变参跳过、`_new_contract_issues` 集成 |
| `spec/arc-call-site-missing-arguments/` | 本批四文档 |

无新增依赖：复用既有 AST 解析与调用点解析。

## 2. 行为变化

1. 直接导入调用的函数若缺少必填位置参数，会在写盘前报告 `[call_site] ... missing required argument(s) ...`。
2. `_new_contract_issues` 会将其视为新增契约问题，入口候选因此被拒绝。
3. P-326 的拒绝原因回灌自动把该问题带入下一次入口生成提示。
4. 参数过多、未知 kwarg、变参跳过与静态门禁行为不变。

## 3. 验证

- 定向 `tests/test_p327_call_site_missing_args.py`：6 passed。
- 定向合计（P-303/P-306/P-321/P-325/P-326/P-327/entrypoint/truncation/probe）：124 passed。
- 全量与门禁：见 [CHECKLIST](./CHECKLIST.md)。

## 4. 边界

- 不检测必填 keyword-only 参数。
- 不改变 `_new_contract_issues` 的增量拦截策略。
- 本批不部署 B 站；p323 结果作为旧版基线。

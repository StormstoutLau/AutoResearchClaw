---
id: arc-stage10-symbol-contract-repair-IMPLEMENTATION
type: design
version: 1.0
status: verified
date: 2026-12-07
depends: [arc-stage10-symbol-contract-repair-DESIGN]
upstream: arc-stage10-symbol-contract-repair-DESIGN
---

# 实施：P-318 改动清单

## 1. 代码

| 文件 | 内容 |
|---|---|
| `researchclaw/pipeline/code_agent.py` | `_symbol_only_repair` 新增 `violations` 参数；待修名由缺失名与 `X signature` 违规共同组成；新增 `_merge_symbol_definitions`（AST 顶层定义映射、装饰器行范围、原位替换/追加、可编译校验）；模块生成处传入 `violations` |
| `tests/test_p318_symbol_contract_repair.py`（新增） | 7 例：签名替换、常量追加、混合违规、无可修名跳过、片段缺名拒绝、装饰器替换、base 不可解析 |
| `spec/arc-stage10-symbol-contract-repair/` | 本批四文档 |

无新增依赖：仅用标准库 `ast`/`compile` 与既有契约工具。

## 2. 行为变化

1. `models.py` 同时缺常量与签名错误时，一次片段修复即可满足契约。
2. 已存在的函数/类按蓝图签名原位替换，旧定义不残留。
3. 片段缺少任一请求名时拒绝，不产生半修复。
4. 只剩 call-site 违规时不再发起无意义调用。

## 3. 验证

- 定向 `tests/test_p318_symbol_contract_repair.py`：7 passed；与 P-314 合计 20 passed。
- symbol/contract 相关回归：513 passed。
- 全量 `pytest tests -q`：见 CHECKLIST。
- 门禁：见 CHECKLIST。

## 4. 边界

- 未处理跨文件 call-site 违规。
- 未增加多轮片段修复。

---
id: arc-import-check-annotated-exports-IMPLEMENTATION
type: design
version: 1.0
status: verified
date: 2026-12-07
depends: [arc-import-check-annotated-exports-DESIGN]
upstream: arc-import-check-annotated-exports-DESIGN
---

# 实施：P-320 改动清单

## 1. 代码

| 文件 | 内容 |
|---|---|
| `researchclaw/pipeline/code_agent.py` | `_hard_validate` 的导出名收集：`FunctionDef` → `(FunctionDef, AsyncFunctionDef)`；新增 `AnnAssign`（`Name` 目标且 `value is not None`） |
| `tests/test_p320_import_annotated_exports.py`（新增） | 5 例：注解赋值导出、普通赋值导出、`async def` 导出、无值注解不算导出、真实缺失名仍告警 |
| `spec/arc-import-check-annotated-exports/` | 本批四文档 |

无新增依赖：仅用标准库 `ast`。

## 2. 行为变化

1. `CONDITIONS: Dict[str, Dict] = {...}` 这类模块级注解赋值不再被误判为未定义。
2. `async def` 导出的名字不再被误判。
3. 只写 `X: T`（无值）仍不算导出，真实缺失名继续报 CRITICAL。
4. p318 中重复三轮回合的 `CONDITIONS` 误报在重新部署后应消失；修复预算不再被该告警消耗。

## 3. 验证

- 定向 `tests/test_p320_import_annotated_exports.py`：5 passed（修复前 2 failed / 3 passed，红-绿完整）。
- 相关回归 `test_code_agent` + `test_progress_heartbeat` + `test_p318_symbol_contract_repair` + 本批：53 passed。
- 全量 `pytest tests -q`：见 CHECKLIST。
- 门禁：见 CHECKLIST。

## 4. 边界

- 未改动 `_hard_validate` 的其他检查项与修复轮调度。
- 未支持 `from x import y` 再导出；留待出现实测样本。
- B 站生产验证需在 p318 运行结束后部署本批并重跑 Stage 10。

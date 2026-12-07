---
id: arc-import-check-annotated-exports-DESIGN
type: design
version: 1.0
status: verified
date: 2026-12-07
depends: [arc-import-check-annotated-exports-RESEARCH]
upstream: arc-import-check-annotated-exports-RESEARCH
---

# 设计：导出名收集对齐 Python 绑定语义（P-320）

## 1. 规则

| ID | 规则 |
|---|---|
| E-1 | 导出集合收录 `ClassDef`、`FunctionDef`、`AsyncFunctionDef` 的名字 |
| E-2 | 导出集合收录 `Assign` 的每个 `Name` 目标 |
| E-3 | 导出集合收录 `AnnAssign` 的 `Name` 目标，且仅当 `value is not None`（`X: T` 不绑定） |
| E-4 | 其余节点不改变现有判定；真正的缺失符号仍报 CRITICAL |

## 2. 失败语义

| ID | 规则 |
|---|---|
| F-1 | 目标文件不可解析 → 跳过该文件（与现状一致，语法错误已由语法检查报出） |
| F-2 | 命中真实缺失名 → 保留 `ImportError: 'X' not defined in 'Y' — will crash` 文本，修复轮逻辑不变 |

## 3. 决策

| ID | 决策 | 理由 |
|---|---|---|
| D-320-1 | 只修导出名收集，不改修复提示词与目标文件选择 | 误报是唯一已证实根因；扩大改动面会引入新风险 |
| D-320-2 | `AnnAssign` 必须要求 `value is not None` | 对齐模块级绑定语义，避免把纯注解误判为导出 |
| D-320-3 | 同时补 `AsyncFunctionDef` | 同类绑定形态，单分支修复成本极低，避免下一次误报 |

## 4. 边界

- 不执行生成代码，不引入 `importlib` 校验。
- 不改变 `ast.walk` 的宽松口径（嵌套定义仍被视作可见）。
- 不处理 `from x import y` 的再导出；本批未观察到该形态。

## 5. 验收

见 [CHECKLIST](./CHECKLIST.md)。

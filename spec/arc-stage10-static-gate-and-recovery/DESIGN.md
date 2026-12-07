---
id: arc-stage10-static-gate-and-recovery-DESIGN
type: design
version: 1.0
status: verified
date: 2026-12-07
depends: [arc-stage10-static-gate-and-recovery-RESEARCH]
upstream: arc-stage10-static-gate-and-recovery-RESEARCH
---

# 设计：静态门禁、符号补齐与精简蓝图（P-314）

## 1. 静态门禁（pylint）

| ID | 规则 |
|---|---|
| S-1 | 只启用 `E0601`/`E0602`/`E0611`/`E1120`/`E1121`/`E1123`/`W0201`/`W0231`，其余全部 `--disable=all` |
| S-2 | 生成文件写入临时目录后以 `python -m pylint --output-format=json` 调用，结果转 `StaticIssue` |
| S-3 | pylint 不可导入、调用失败、超时、输出非 JSON → `available=False` + reason，调用方降级 |
| S-4 | 结果写入 `stage-10/static_gate.json`，并追加 `validation_log` |

## 2. 修复接线

| ID | 规则 |
|---|---|
| R-1 | 静态问题以 `severity="error"`、`category="static"` 折进 `CodeValidation`，驱动既有逐文件修复循环 |
| R-2 | 修复后按单文件重跑门禁，刷新该文件的静态问题 |
| R-3 | `category="static"` 不属于阻断用的 `syntax`/`import` CRITICAL 类，误报不会让阶段失败 |
| R-4 | 复用 P-308 的「无新诊断即停」「修复后错误增加即回滚」规则，不新增循环语义 |

## 3. 缺失符号补齐（symbol-only）

| ID | 规则 |
|---|---|
| M-1 | 整文件定向修复失败后，再发一次「只输出缺失顶层定义」的请求（`max_tokens=min(budget, 8192)`） |
| M-2 | 片段追加到候选模块尾部，必须 `compile()` 通过 |
| M-3 | 合并后重新跑 `file_contract_violations`；仍违规则走原有失败路径，并在诊断中记录 `symbol_only_repair` |
| M-4 | 模型不调用、片段为空或语法错误 → 返回空串，保持既有失败语义 |

## 4. 精简蓝图

| ID | 规则 |
|---|---|
| B-1 | ladder 发生升级（说明答案被截断）后，追加一次「同 schema、压缩描述、总长 < 20000 字符」的重发 |
| B-2 | 仅当精简蓝图可解析、**且文件数不少于原蓝图**时才采用，否则保留原蓝图 |
| B-3 | 记录 `blueprint_compact_retry = applied / rejected` |

## 5. 决策

| ID | 决策 | 理由 |
|---|---|---|
| D-314-1 | 接入 pylint 而非自研 AST 检查 | 规则成熟、覆盖更全，符合「标准工具优先」 |
| D-314-2 | 静态问题只作修复源、不作阻断 | 误报会卡死 run；真问题仍会被探针与既有 CRITICAL 类拦住 |
| D-314-3 | 缺失符号用「只补定义」而非再要整文件 | p313 证明整文件重发无效；小回答不会因体积截断 |
| D-314-4 | 蓝图只做精简重试，不做分段生成 | 分段改动面大、需重写蓝图解析与契约，单独成批（P-315） |
| D-314-5 | 新增 `subprocess` 调用登记到 `tests/boundary_registry.yaml`（S-066） | 边界注册表守卫要求双向一致 |

## 6. 边界

- 不做完整蓝图分段生成（P-315）。
- 不改探针修复链（P-311）与证据门禁（P-312/P-313）。
- 不引入 pyright/Node 依赖。
- 静态门禁只在生成阶段生效，不参与晚写与探针阶段。

## 7. 验收

见 [CHECKLIST](./CHECKLIST.md)。

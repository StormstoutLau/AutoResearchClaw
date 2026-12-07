---
id: arc-stage10-symbol-contract-repair-RESEARCH
type: design
version: 1.0
status: verified
date: 2026-12-07
depends: []
upstream: null
---

# 调研：混合契约违规的定义级修复（P-318）

## 1. 问题（p317 实测）

| ID | 问题 | 证据 |
|---|---|---|
| Q-1 | `models.py` 同时缺 3 个模块级常量且存在签名违规 | 19:46:51 `4 declared contract violation(s) (missing symbol DEFAULT_LR; missing symbol DEFAULT_TRAIN_STEPS; missing symbol FROZEN_ATTR)`；最终错误只重复 3 个缺失符号，第 4 条为签名 |
| Q-2 | 整文件定向修复失败 | 19:46:51→19:49:25 约 2.5 分钟后仍不满足契约 |
| Q-3 | P-314 symbol-only 只补缺失定义 | `_symbol_only_repair` 仅追加片段，无法替换已存在但签名错误的函数/类 |
| Q-4 | 现有切片修复在另一层 | `_symbol_slice_repair`（P-311）在 `stage_impls/_code_generation.py`，code_agent 直接引用会形成分层倒置 |

## 2. 调研方法

### 2.1 使用的工具

| 工具 | 用途 |
|------|------|
| B 站 run 日志 | `g7-baseline-p317/p317-stage10.log` 的契约违规与耗时 |
| 本仓代码 | `file_contract_violations`、`missing_symbols`、`_symbol_only_repair`、`_symbol_slice_repair` |
| 标准库 | `ast` 顶层定义与行范围 |

### 2.2 调研范围

- **时间范围**: 2026-12-07（p317 run）
- **领域**: 模块生成后的契约修复
- **排除**: 跨文件调用点 arity（已有 `call_site_issues` 门禁）、蓝图生成

### 2.5 标准工具复用检查（立项前置）

| 问题域 | 候选标准工具 | 接入成本 | 许可 / 离线约束 | 判定 |
|--------|-------------|---------|----------------|------|
| 语法/未定义名检测 | pylint `E0602`、`compile` | 零 | 已接入 | 直接复用 |
| 函数定义替换 | `ast` 行范围 + 源码切片 | 低 | 标准库 | 直接复用 |
| 蓝图签名语义 | `file_contract_violations`（本框架） | 零 | 已有 | 直接复用 |
| 「部分定义合并进模块」 | 无标准实现 | — | — | **自研** |

- **自研理由**：标准工具能检测问题，但不能把模型返回的「仅缺失/需改的定义片段」安全合并进现有模块。
- **未采用工具的证据**：pylint 无法判断蓝图声明的签名；P-311 的 `_symbol_slice_repair` 位于 stage 层，直接复用会造成 code_agent 反向依赖。

## 3. 调研发现

1. 契约违规分两类：缺失顶层名（可追加）与签名不匹配（必须原位替换）。
2. 两类同时出现时，只追加永远无法满足契约，P-314 的修复因此必然失败。
3. AST 顶层定义映射可以同时覆盖函数、类、`Assign`、`AnnAssign`；装饰器行需要纳入替换范围。
4. 修复片段若缺少任一请求名，说明回答不完整，应直接拒绝，避免半修复。

## 4. 综合分析

| 方案 | 评价 |
|---|---|
| 再发一次整文件请求 | p317 已证明失败且慢 |
| 只追加缺失名 | 签名违规无法消除 |
| 定义级替换 + 追加（本批） | 与违规类型一一对应，片段小、可编译校验 |
| 跨层复用 `_symbol_slice_repair` | 分层倒置，需先重构公共模块，成本高于本批 |

## 5. 验收（调研层）

| ID | 判据 |
|---|---|
| R-1 | 每个问题有日志/代码锚点 |
| R-2 | 标准工具检查覆盖 AST、pylint、契约检测 |
| R-3 | 自研范围仅限「片段合并」，不重复检测逻辑 |
| R-4 | 明确不处理跨文件 call-site 违规 |

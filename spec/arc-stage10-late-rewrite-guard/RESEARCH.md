---
id: arc-stage10-late-rewrite-guard-RESEARCH
type: design
version: 1.0
status: verified
date: 2026-12-07
depends: []
upstream: null
---

# 调研：晚写回归保护（P-317）

## 1. 问题（p316 实测）

| ID | 问题 | 证据 |
|---|---|---|
| Q-1 | Review 阶段的重写把 data.py 写成语法错误 | 18:28:58 `contract broken after late rewrite`；`static_gate.json`：`data.py:118 E0001 Parsing failed: expected ':'` |
| Q-2 | 同一次重写丢掉 7 个声明符号 | `data.py: FinancialDataLoader, MarketDataset, RegimeInjector, get_dataset, inject_regimes, make_windows, simulate_prices` |
| Q-3 | 现有保护只覆盖 main.py | `_protect_entrypoint` 仅检查入口契约；data.py 无任何保护 |
| Q-4 | 大文件符号修复无法在语法错误输入上工作 | 18:30:56 `large symbol repair ... (truncated_after_escalation)`；`_symbol_slice_repair` 依赖 AST 行范围 |
| Q-5 | 修复链随后失效 | data.py 修复返回空代码 + `no new diagnosis` 停损；Stage 10 阻断并重试 |

## 2. 调研方法

### 2.1 使用的工具

| 工具 | 用途 |
|------|------|
| B 站 run 日志 | `g7-baseline-p316/p316-stage10.log` 时间线与晚写证据 |
| `stage-10/static_gate.json` | 语法错误与文件定位 |
| 本仓代码 | `_protect_entrypoint`、`_ensure_symbol_contract`、`_symbol_slice_repair` |

### 2.2 调研范围

- **时间范围**: 2026-12-07（p316 run）
- **领域**: Review 重写合并、符号契约、修复链
- **排除**: 探针链、静态门禁检测规则、蓝图生成

### 2.5 标准工具复用检查（立项前置）

| 问题域 | 候选标准工具 | 接入成本 | 许可 / 离线约束 | 判定 |
|--------|-------------|---------|----------------|------|
| 语法回归检测 | Python `compile` / pylint `E0001` | 零 | 标准库 / 已接入 | 直接复用 |
| 符号契约回归 | `file_contract_violations`（本框架） | 零 | 已有 | 直接复用 |
| 「重写是否更差」判定 | 无标准实现 | — | — | **自研** |
| 大文件修复 | `_symbol_slice_repair`（P-311） | 零 | 已有 | 直接复用 |

- **自研理由**：标准工具只能判断「新文件是否合法」，不能判断「相对旧文件是否退化」；保留旧版本属于交付策略。
- **未采用工具的证据**：pylint 对 data.py 报错时，文件已经被写入交付物，缺少「拒绝合并」这一层。

## 3. 调研发现

1. Review 合并点是 `files.update(fixed)` + `_protect_entrypoint`，后者只保护 `main.py`。
2. 判据应当相对旧文件：旧文件可解析而新文件不可 → 退化；旧文件满足契约而新文件破坏 → 退化。
3. 拒绝后保留旧文件比事后修复便宜：p316 为这次退化花了约 5 分钟修复 + 一次整阶段重试。
4. 诊断需要落盘（文件、原因、前后字节数），否则只能从日志反推。

## 4. 综合分析

| 方案 | 评价 |
|---|---|
| 只在 `_ensure_symbol_contract` 事后修复 | p316 已证明修复会截断，且语法错误让切片失效 |
| 重写前校验 + 拒绝合并（本批） | 成本最低，直接保住上一版可运行文件 |
| 禁止 Review 重写 | 过度收紧，Review 修复仍有价值 |

## 5. 验收（调研层）

| ID | 判据 |
|---|---|
| R-1 | 每个问题有日志/代码锚点 |
| R-2 | 标准工具检查覆盖语法与契约检测 |
| R-3 | 复用 `compile`、`file_contract_violations`，不新增依赖 |
| R-4 | 明确不禁止 Review 重写，只拒绝退化 |

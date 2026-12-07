---
id: arc-stage10-late-rewrite-guard-DESIGN
type: design
version: 1.0
status: verified
date: 2026-12-07
depends: [arc-stage10-late-rewrite-guard-RESEARCH]
upstream: arc-stage10-late-rewrite-guard-RESEARCH
---

# 设计：晚写回归保护（P-317）

## 1. 保护范围

| ID | 规则 |
|---|---|
| G-1 | Review 合并后，对 `before`/`after` 中内容发生变化的全部文件执行校验 |
| G-2 | 只作用于「旧文件存在」的重写；新增文件直接放行 |
| G-3 | 未变化文件不做任何检查，不产生诊断 |

## 2. 退化判据

| ID | 条件 | 动作 |
|---|---|---|
| D-1 | 旧文件可 `compile`，新文件不可 | 回退旧文件，记 `syntax_regression` |
| D-2 | 旧文件无契约违规，新文件有契约违规 | 回退旧文件，记 `symbol_regression` |
| D-3 | 两种退化同时出现 | 回退旧文件，两条原因都记录 |
| D-4 | 新文件至少与旧文件一样好 | 接受新文件 |

## 3. 诊断

| ID | 规则 |
|---|---|
| R-1 | 写 `stage-10/late_rewrite_guard.json`：文件名、reasons、bytes_before、bytes_after |
| R-2 | 日志输出 `Late rewrite rejected: data.py (syntax_regression/symbol_regression)` |
| R-3 | 写盘失败只降级为 debug 日志，不影响交付 |

## 4. 接线

| ID | 规则 |
|---|---|
| W-1 | 在 `_review_loop` 的 `files.update(fixed)` 之后、`_protect_entrypoint` 之前调用 `_guard_rewrites` |
| W-2 | 保留 `_ensure_symbol_contract` 作为最后一道事后修复；本批不改变其逻辑 |
| W-3 | 不改变 Review 提示词与轮数 |

## 5. 决策

| ID | 决策 | 理由 |
|---|---|---|
| D-317-1 | 相对旧文件判定退化，而不是只看新文件合法性 | 合法但丢符号的新文件同样不可交付 |
| D-317-2 | 拒绝合并而不是事后修复 | p316 证明事后修复会截断，且语法错误使切片失效 |
| D-317-3 | 覆盖全部模块而非只保护 main.py | data.py 是实际受害者 |
| D-317-4 | 诊断落盘 | 日志只能看到结果，无法复盘重写前后差异 |

## 6. 边界

- 不禁止 Review 重写；只拒绝严格更差的版本。
- 不改变语法/契约检测规则本身。
- 不处理 stage 级 `_extract_valid_repair_files` 的合并（已有语法校验）。

## 7. 验收

见 [CHECKLIST](./CHECKLIST.md)。

---
id: arc-stage10-repair-recovery-paths-DESIGN
type: design
version: 1.0
status: verified
date: 2026-12-07
depends: [arc-stage10-repair-recovery-paths-RESEARCH]
upstream: arc-stage10-repair-recovery-paths-RESEARCH
---

# 设计：确定性恢复与符号切片（P-307）

## 1. 决策

| ID | 决策 | 理由 |
|---|---|---|
| D-307-1 | 入口被拒后依次尝试 `patched previous`、`synthesized driver` | 先保留原代码，再退到薄驱动；两者都是确定性构造 |
| D-307-2 | 恢复候选必须再过一次 `_new_contract_issues`，且只允许改 `main.py` | 不绕过门禁，不产生新回归 |
| D-307-3 | 大文件块编辑失败后调用 `_symbol_slice_repair`，每符号一次请求，最多 4 个 | 回复规模小，避开截断 |
| D-307-4 | 切片只接受 AST 解析通过、且确实定义目标名字的代码块；只追加到文件末尾 | 不改既有字节，杜绝半成品 |
| D-307-5 | 违规行 `missing symbol Foo` 先经 `_symbol_names` 归一化为标识符 | 避免把整句当符号名 |
| D-307-6 | 全部失败时保持原行为并记录原因 | 可审计，不放宽门禁 |

## 2. 流程

入口：
```
candidate rejected
  → patched previous (guard/metric)  → 契约通过？写盘
  → synthesized driver               → 契约通过？写盘
  → 保持原文件，记录日志
```

大文件符号：
```
block_edit 失败 (truncated / protocol)
  → 每符号请求最小定义 → AST 校验 → 追加 → compile
  → 成功则返回全文；否则返回 None
```

## 3. 边界

- 切片请求本身失败或超时：跳过该符号，不中断其他符号。
- `main.py` 走 `_valid_single_file`，入口契约不满足时整份切片结果丢弃。
- 不改变 `_repair_one_file_for_symbols` 的既有整文件路径。

## 4. 验收

见 [CHECKLIST](./CHECKLIST.md)。

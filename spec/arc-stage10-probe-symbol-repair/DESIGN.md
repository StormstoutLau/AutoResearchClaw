---
id: arc-stage10-probe-symbol-repair-DESIGN
type: design
version: 1.0
status: verified
date: 2026-12-07
depends: [arc-stage10-probe-symbol-repair-RESEARCH]
upstream: arc-stage10-probe-symbol-repair-RESEARCH
---

# 设计：探针单定义替换（P-311）

## 1. 决策

| ID | 决策 | 理由 |
|---|---|---|
| D-311-1 | 从 `probe.code` 取 `monitor:<Class>` 的符号名 | 探针已给出失败符号，不依赖模型判断 |
| D-311-2 | 仅当 `probe.target` 等于当前文件时启用 | 避免把 A 文件的符号拼进 B 文件 |
| D-311-3 | `_replace_symbol` 用 AST 行范围替换（含装饰器） | 其余行逐字节保留 |
| D-311-4 | 替换块必须定义同名顶层类/函数，且整文件 `_is_parseable` | 结构性校验，不信任模型自述 |
| D-311-5 | 顺序：块编辑 → 单定义替换 → 整文件兜底 | 先最小改动，再放大 |
| D-311-6 | 单定义请求 `max_tokens=16384` | 一个类足够，避免超预算 |

## 2. 流程

```
probe failed (monitor:X, target=monitors.py)
  → block_edit 失败？
  → 请求仅重写类 X 的 ```python 块
  → AST: 替换 monitors.py 中 X 的 [start, end] 行
  → compile 通过 → 写盘；否则回退整文件
```

## 3. 边界

- 不处理同一文件多个失败符号（探针一次只报一个失败步骤）。
- 不做跨文件移动。
- 不修改 P-300 的块编辑实现。

## 4. 验收

见 [CHECKLIST](./CHECKLIST.md)。

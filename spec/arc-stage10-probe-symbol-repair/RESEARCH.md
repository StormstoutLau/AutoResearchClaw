---
id: arc-stage10-probe-symbol-repair-RESEARCH
type: design
version: 1.0
status: verified
date: 2026-12-07
depends: []
upstream: null
---

# 调研：探针修复按定义切片（P-311）

## 1. 问题

p304（2026-12-07 01:45）探针前 7 步全部通过，最后卡在 `OutputVolatilityMonitor.score() is constant (std=0)`。探针修复预算 3 轮全部耗尽：

```
01:30:18  response truncated — continuing from 3548 chars
01:33:28  response truncated — continuing from 3982 chars
01:36:55  response truncated — continuing from 4113 chars
01:45:40  probe repair budget exhausted after 3 round(s)
```

目标 `monitors.py` 有 600 行，整文件重写在输出预算内无法完成；块编辑（P-300）也未产出可用补丁。修复只差一个类，却按整个文件修复。

## 2. 证据

- 同一次 run 中，P-307 的「按符号切片」思路在符号修复场景已经落地（`_symbol_slice_repair`）。
- 探针 payload 已经携带 `code: monitor:OutputVolatilityMonitor` 与 `target: monitors.py`，足以定位到单个定义，无需模型自行判断。
- Aider 基准与 SWE-agent 经验一致：编辑单元越小，弱模型成功率越高。

## 3. 约束

- 只替换目标文件中的同名顶层定义，其余行逐字节保留。
- 替换结果必须 `compile` 通过，且替换块确实定义目标名字。
- 仅在块编辑失败后启用；不改变既有整文件兜底。

## 4. 验收

| ID | 判据 |
|---|---|
| R-1 | 只替换目标定义，其他定义与模块级代码不变 |
| R-2 | 替换块未定义目标名字时拒绝 |
| R-3 | 仅在探针 `target` 与当前文件一致时启用 |
| R-4 | 结果不可解析时返回 None，不写盘 |

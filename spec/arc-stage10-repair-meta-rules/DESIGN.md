---
id: arc-stage10-repair-meta-rules-DESIGN
type: design
version: 1.0
status: verified
date: 2026-12-07
depends: [arc-stage10-repair-meta-rules-RESEARCH]
upstream: arc-stage10-repair-meta-rules-RESEARCH
---

# 设计：停滞门槛、回滚与格式分级（P-308）

## 1. 决策

| ID | 决策 | 理由 |
|---|---|---|
| D-308-1 | `_no_new_diagnosis(previous, current)`：诊断摘要相同即停止该文件 | 无新信息不重试，省预算与时间 |
| D-308-2 | 诊断摘要取 `errors_only` 的 `format_issues_for_llm` 文本摘要 | 与发给模型的诊断一致，不含注入的 lessons |
| D-308-3 | `_repair_regressed(before, after)`：`after > before` 时回滚 | 只接受严格不更差的修复 |
| D-308-4 | 回滚保留原文件、记录 `repair_rolled_back` trace，并计入无效返回 | 可审计，且触发既有的 2 次中止规则 |
| D-308-5 | `_is_small_file(source)`：≤120 行且非空 | 小文件用整文件重写 |
| D-308-6 | `select_repair_protocol` 的 `switch` 仅对非小文件生效 | Aider 数据：弱模型整文件更稳 |

## 2. 流程

```
validation failed
  → diagnosis = digest(errors_only)
  → 与上一轮相同？ → 记录 repair_stalled，结束该文件
  → 请求修复
  → 可解析？
       → error 数增加？ → 记录 repair_rolled_back，保留原文件
       → 否则接受
```

## 3. 边界

- 第一次修复不受停滞门槛影响（previous 为空）。
- 停滞中止不改变 `all_valid`，后续仍按既有规则阻塞。
- 回滚只比较 error 数，不比较 warning 数（warning 不阻塞）。

## 4. 验收

见 [CHECKLIST](./CHECKLIST.md)。

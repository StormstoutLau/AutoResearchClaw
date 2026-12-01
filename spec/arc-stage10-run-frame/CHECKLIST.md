---
id: arc-stage10-run-frame-CHECKLIST
type: design
version: 1.1
status: accepted
date: 2026-12-01
depends: [arc-stage10-run-frame-IMPLEMENTATION]
upstream: arc-stage10-run-frame-IMPLEMENTATION
---

# 检查表：Stage 10 Run Frame（P-252 / W6）

## 1. 行为核验

| ID | 检查项 | 判据 | 结果 |
|---|---|---|---|
| C-1 | 投影字段 | fold 输出 status/exit_class/gates/artifacts/event_seq_range | ✅ |
| C-2 | 幂等 | 同一 `(stage,attempt)` 连续构建 digest 相同且不重复 | ✅ |
| C-3 | verify | 未篡改 → True；追加事件后 → False | ✅ |
| C-4 | 历史 gate | 无 attempt 记录只进入最新 attempt 帧 | ✅ |
| C-5 | artifacts | 小文件 sha256；>50MB 记 skipped | ✅ |
| C-6 | gate attempt | `record_gate(attempt=...)` 写入记录；调用点经包装注入当前 attempt | ✅ |
| C-10 | 只读投影 | fold/verify 不 mkdir、不截断 events；torn tail 仅报告 | ✅ |
| C-7 | CLI | `frame build/verify --help` 正常 | ✅ |
| C-8 | 不改变真值源 | frame 构建不改写 events.jsonl | ✅ |
| C-9 | 新增测试 | 4 passed；相关回归 15 passed | ✅ |
| C-10 | Grant | 未实现（P2 尾项） | ⏳ |

## 2. 门禁

| 门禁 | 结果 |
|---|---|
| dc_validator | 0 违规（四文档） |
| step-gate | 5/5 |
| verify-anchor | 全真实（0 硬性） |
| backflow-audit | 0 待回写 |
| step_enforce | 通过（batch，digest_bound=1） |
| console_gen | 一致 |
| repo_stats | 一致（`--write` 后） |
| pre-commit | 全绿 |

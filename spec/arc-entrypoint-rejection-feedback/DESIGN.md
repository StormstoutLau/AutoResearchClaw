---
id: arc-entrypoint-rejection-feedback-DESIGN
type: design
version: 1.0
status: verified
date: 2026-12-08
depends: [arc-entrypoint-rejection-feedback-RESEARCH]
upstream: arc-entrypoint-rejection-feedback-RESEARCH
---

# 设计：入口候选跨文件拒绝原因回灌（P-326）

## 1. 提示通道（C-1）

| ID | 规则 |
|---|---|
| C-1-1 | `_generate_entrypoint` 新增 `extra_issues: list[str] \| None`，与当前 `main.py` 的入口问题合并后传入 `previous_issues` |
| C-1-2 | `extra_issues` 只进入提示，不参与新回复的验收判定；新回复仍只按 `_entrypoint_issues` 与 `missing_symbols` 检查 |
| C-1-3 | 多次尝试时，本轮的拒绝原因继续与 `extra_issues` 合并，避免重试丢失首次拒收信息 |

## 2. 一次定向重试（C-2）

| ID | 规则 |
|---|---|
| C-2-1 | `_ensure_entrypoint` 在 `_new_contract_issues` 判定候选被拒后，若 `llm` 可用，调用一次 `_generate_entrypoint(..., max_attempts=1, extra_issues=problems)` |
| C-2-2 | 重试候选必须重新通过同一 `_new_contract_issues` 校验；通过才写入并返回 |
| C-2-3 | 重试失败（空回复或仍有新增问题）不写盘，进入原有 P-307 确定性恢复 |
| C-2-4 | 只重试一次，不形成循环，不与符号修复争抢更多预算 |

## 3. 记录与兼容（C-3）

| ID | 规则 |
|---|---|
| C-3-1 | 拒收日志保留原 `problems`；重试成功新增一条 `entrypoint retry with rejection reasons accepted` 日志 |
| C-3-2 | 不新增 `repair_trace` phase，不改变 `repair_aborted` 阈值 |
| C-3-3 | 确定性恢复、写盘、进度日志与其他入口路径行为不变 |

## 4. 决策

| ID | 决策 | 理由 |
|---|---|---|
| D-326-1 | 复用 `_generate_entrypoint` 的 `previous_issues` 通道 | 不新增生成函数或第二套提示模板 |
| D-326-2 | 重试放在 `_new_contract_issues` 之后 | 只有完整跨文件校验才能给出真实拒绝原因 |
| D-326-3 | 重试上限 1 次 | p323 的预算被后续修复占用；一次定向修正足够验证机制 |
| D-326-4 | 重试失败仍走 P-307 恢复 | 保证入口可运行，同时不掩盖模型侧失败 |

## 5. 边界

- 不修改 `call_site_issues` 的检测规则与误报控制。
- 不修改蓝图生成、符号修复、静态门禁与 `max_repair` 阈值。
- 不改变 `_generate_entrypoint` 的入口契约判定与截断升级策略。

## 6. 验收

见 [CHECKLIST](./CHECKLIST.md)。

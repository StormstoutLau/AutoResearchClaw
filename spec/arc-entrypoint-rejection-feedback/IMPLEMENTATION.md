---
id: arc-entrypoint-rejection-feedback-IMPLEMENTATION
type: design
version: 1.0
status: verified
date: 2026-12-08
depends: [arc-entrypoint-rejection-feedback-DESIGN]
upstream: arc-entrypoint-rejection-feedback-DESIGN
---

# 实施：P-326 改动清单

## 1. 代码

| 文件 | 内容 |
|---|---|
| `researchclaw/pipeline/stage_impls/_code_generation.py` | `_generate_entrypoint` 新增 `extra_issues` 参数，与当前入口问题合并后进入 `previous_issues`；`_ensure_entrypoint` 在候选被 `_new_contract_issues` 拒绝后带 `problems` 重试一次，重试候选重新校验，失败仍走 P-307 确定性恢复 |
| `tests/test_p326_entrypoint_rejection_feedback.py`（新增） | 3 例：拒绝原因进入重试提示、重试仍失败回退确定性恢复、首次候选通过不额外调用 |
| `spec/arc-entrypoint-rejection-feedback/` | 本批四文档 |

无新增依赖：复用既有 `_generate_entrypoint`、`_new_contract_issues` 与 `_entrypoint_recovery_candidates`。

## 2. 行为变化

1. 入口候选若引入跨文件调用错误（如未知 kwarg），模型会在下一次生成提示中看到完整拒绝原因。
2. 重试只发生一次，且重试候选必须重新通过同一跨文件校验才会写盘。
3. 重试仍失败时保持原有 P-307 恢复顺序（补 guard → 合成薄驱动），不会写回被拒候选。
4. `_generate_entrypoint` 的入口契约判定、截断升级与其他调用方行为不变。

## 3. 验证

- 定向 `tests/test_p326_entrypoint_rejection_feedback.py` + `tests/test_p321_entrypoint_recovery.py` + `tests/test_entrypoint_contract.py`：61 passed。
- Stage 10 相关回归（P-303/P-306/probe/truncation/P-325）：57 passed。
- 全量与门禁：见 [CHECKLIST](./CHECKLIST.md)。

## 4. 边界

- 不修改 `call_site_issues` 的检测语义与蓝图层。
- 不改变入口生成预算（32768/65536）与截断升级策略。
- 本批不部署 B 站；p323 当前运行继续使用旧版，结果作为下一轮验证基线。

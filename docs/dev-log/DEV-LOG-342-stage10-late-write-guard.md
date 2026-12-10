# DEV-LOG-342：Stage 10 晚期写入守卫与入口 last-good

> 批次：P-342（B-39 后续，方案 B）｜日期：2026-12-09｜执行：Trae（GLM-5.3-Flash）
> Spec：[spec/arc-stage10-last-good-entrypoint/](../../spec/arc-stage10-last-good-entrypoint/)

## 做了什么

1. **Step 1-2（P-341）**：B 站 `g7-baseline-p340` 取证复盘。主因：exec-fix 整文件兜底合并无守卫，12:03 合格的 `main.py`（`sha256=adcc…`）被逐字节等于 `config.py` 的版本覆盖（快照 2 `78e5…`），且无 last-good 可恢复；M3 白名单不匹配 `train_model`、指标名缺字面量、M2 采样未覆盖入口路径。外部 7 条 T1（Coherence Collapse / If It's Not Buggy 直接支撑 last-good 方向）。
2. **Step 3-4**：DESIGN（统一写入守卫 + 快照 + 入口采样 + 字面量注入），独立 pass 17 项机械复核全过、4 项 P3 修正。
3. **Step 5-6**：IMPLEMENTATION，独立 pass 抓出虚构 helper `_failure_dict`（T1）等 4 项，修正为 DR-3。
4. **Step 7-8**：CHECKLIST（59 项）+ 四文档一致性 pass，7 项漂移裁决修正。
5. **Step 9**：TDD 实施。红 = `ImportError`；绿 = 18 passed；P-3xx 276 passed；全量 5050/7 既有失败/111 skipped。
6. **Step 10**：ADD 审计发现 14 项（P2×5/P3×9，零 P1），P2 全部修复复测；取证矩阵 E1/E2/E3/E4 绑定；验收通过（56/58，2 项兼容性待办）。

## 决策依据

- 守卫采用 **delta 语义**（只拒绝新增问题）：继承问题不阻断，避免 P-234 前的「合法修复被无关损坏拖死」复发。
- 快照放 `stage-10/` 而非 `experiment/`：不进交付目录、不被 Stage 12 误执行。
- 采样只作用于 Stage 入口重写（CodeAgent 不采样）：避免双路径计费。
- 指标名**不引入模糊匹配**：精确字面量注入 + 拒绝附 `expected_literal`，evidence 真值源不动。

## 遇到的问题与修复

| 问题 | 处置 |
|---|---|
| 快照 meta 漏 `schema` 字段，load 全拒 | T-5/T-6 首轮抓住，save 补写 |
| 采样判据含跨文件契约，抢占 P-326 拒绝回传时序（回归 1 项） | DR-5：判据收窄为入口+声明符号；跨文件留在写盘前 |
| `exp_dir.parent` 推断 stage_dir，pytest 共享父目录快照泄漏 | DR-6：显式 `stage_dir` 参数，未传不读写 |
| **ADD F-1**：守卫判据异常会穿透（DESIGN §7 承诺 fail-safe 但未实现） | T-18 + try/except fail-safe（保旧文件 + judge_error） |
| **ADD F-1..F-5**（字面量半覆盖/trace 缺失/双基准缺失等 P2×5） | 全部修复并复测 |

## 验收读数

- 定向 18 passed；P-3xx 276 passed；全量 **5050 passed / 7 failed / 111 skipped**（7 项既有：Keras×4、shell hook、bash sentinel、soak 时序——HEAD@68cd5df worktree 复现）。
- 对账：collected 5150→5168（+18），failed 6→7（+soak），passed 5033→5050（+18−1）✓。
- 性能：守卫合并 7 文件中位 **0.63 ms**（目标 ≤50 ms）。

## 下一步

- PR 提交（等用户确认，不自行合并）。
- C-2（Py3.12）/C-4（B 站 Linux 部署验证）为待办 2 项。
- B 站复测建议：部署本批后重跑 `g7-baseline` 观察 Stage 10（入口覆盖应被守卫拦截 + 终局恢复）。

## 后续发现（P-343，2026-12-09）

B 站 `g7-baseline-p342` 复测暴露 P0 解析器缺陷：
`_METRIC_DEF_RE` 在第一个空格截断，正确全名 `Change-point detection F1 score` 被读成
`Change-point`，导致入口修复连续误拒（模型与合成模板实际都打印了全名）。
P-342 的守卫/快照/采样均按设计工作（`late_write_rejected` 5 次、`entrypoint_sample` 4 次、
快照 10723 B 落盘），但入口校验被解析器假阴性卡死。修复与重跑方案见
[P-343 RESEARCH](../../spec/arc-stage10-metric-def-parser/RESEARCH.md)。

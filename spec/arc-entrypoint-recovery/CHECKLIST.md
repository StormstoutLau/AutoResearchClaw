---
id: arc-entrypoint-recovery-CHECKLIST
type: design
version: 1.0
status: accepted
date: 2026-12-07
depends: [arc-entrypoint-recovery-IMPLEMENTATION]
upstream: arc-entrypoint-recovery-IMPLEMENTATION
---

# 检查表：P-321

## 1. 功能

| ID | 检查项 | 判据 | 结果 |
|---|---|---|---|
| C-1 | 磁盘对账 | 内存落后时采用 `experiment/main.py`，零 LLM 调用 | ✅ |
| C-2 | 对账安全 | 磁盘有语法错误、问题更多或丢蓝图符号时不采用 | ✅ |
| C-3 | 静默处理器（多行） | 插入 WARN，契约清零，返回语义不变 | ✅ |
| C-4 | 静默处理器（内联） | 拆行后插入 WARN，可解析 | ✅ |
| C-5 | 标记剥离 | `main.py:` / `filename: main.py` 不再造成 line 1 语法错误 | ✅ |
| C-6 | 首轮问题注入 | 第一次生成提示包含当前 `main.py` 的违规 | ✅ |
| C-7 | 退出门择版 | 内存/磁盘取问题更少者，平票取磁盘 | ✅ |
| C-8 | 既有行为 | 入口契约原有测试全部通过 | ✅ |

## 2. 测试

| 套件 | 结果 |
|---|---|
| `tests/test_p321_entrypoint_recovery.py` | 12 passed（新增 12） |
| 定向（本批 + 入口契约） | 58 passed |
| 相关回归 | 161 passed |
| 全量 `tests` | 4917 passed / 111 skipped / 6 failed（6 项均为本机环境既有失败：Keras 3 ×4、Windows bash 路径、shell hook；较 P-320 的 4894 增加 10 条 P-319、12 条本批与 1 条此前偶发项复跑通过） |

## 3. 门禁

| 门禁 | 结果 |
|---|---|
| dc_validator | ✅ 4 文件 0 违规 |
| step-gate | ✅ 5/5 步一致 |
| verify-anchor | ✅ 11 锚点真实 / 0 硬性 / 0 软性 |
| backflow-audit | ✅ 0 待回写 |
| step_enforce | ✅ batch P-321，digest_bound=1 |
| console_gen | ✅ 已刷新 |
| repo_stats | ✅ 一致（P 批次=316） |
| pre-commit | ✅ 10 hooks 全部通过 |

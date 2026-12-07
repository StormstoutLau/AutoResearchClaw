---
id: arc-stage10-symbol-contract-repair-CHECKLIST
type: design
version: 1.0
status: accepted
date: 2026-12-07
depends: [arc-stage10-symbol-contract-repair-IMPLEMENTATION]
upstream: arc-stage10-symbol-contract-repair-IMPLEMENTATION
---

# 检查表：P-318

## 1. 功能

| ID | 检查项 | 判据 | 结果 |
|---|---|---|---|
| C-1 | 签名替换 | 已存在函数按片段原位替换，旧定义不残留 | ✅ |
| C-2 | 常量追加 | 缺失顶层名追加到模块末尾 | ✅ |
| C-3 | 混合违规 | 同一片段同时完成替换与追加 | ✅ |
| C-4 | 片段完整性 | 缺少任一请求名即拒绝 | ✅ |
| C-5 | 装饰器 | 替换范围包含装饰器行，且不重复 | ✅ |
| C-6 | 失败降级 | base 不可解析、片段为空、调用异常 → 空串 | ✅ |

## 2. 测试

| 套件 | 结果 |
|---|---|
| `tests/test_p318_symbol_contract_repair.py` | 7 passed |
| 与 P-314 合计 | 20 passed |
| symbol/contract 相关回归 | 513 passed |
| 全量 `tests` | 4890 passed / 111 skipped / 6 failed（与本机环境既有失败同 P-314..P-317） |

## 3. 门禁

| 门禁 | 结果 |
|---|---|
| dc_validator | ✅ 0 违规 |
| step-gate | ✅ 5/5 步一致 |
| verify-anchor | ✅ 8 锚点真实 |
| backflow-audit | ✅ 0 待回写 |
| step_enforce | ✅ 会话定位成功 |
| console_gen | ✅ 已刷新 |
| repo_stats | ✅ 一致（P 批次=313） |
| pre-commit | ✅ 全部通过 |

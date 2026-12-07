---
id: arc-acp-mode-hardening-impl-CHECKLIST
type: design
version: 1.0
status: accepted
date: 2026-12-07
depends: [arc-acp-mode-hardening-impl-IMPLEMENTATION]
upstream: arc-acp-mode-hardening-impl-IMPLEMENTATION
---

# 检查表：P-319

## 1. 功能

| ID | 检查项 | 判据 | 结果 |
|---|---|---|---|
| C-1 | 会话隔离 | 不同 run_id 会话名不同；同一 run_id 稳定；空 run_id 保持前缀 | ✅ |
| C-2 | 用量可观测 | `LLMResponse` 字符/耗时非零；trace 行包含三字段 | ✅ |
| C-3 | JSON 约束 | `json_mode=True` 时提示词含“one JSON object” | ✅ |
| C-4 | 长度约束 | `max_tokens=64` 时提示词含“256 characters” | ✅ |
| C-5 | 工具禁用 | 无选项调用也含“Do NOT use tools” | ✅ |
| C-6 | cwd 注入 | executor 传 run_dir；配置默认值仍为 `.` | ✅ |
| C-7 | 独立性标注 | 健康检查详情含 `independent_reviewer=false` | ✅ |
| C-8 | 端到端冒烟 | 如实记录 ACP 认证阻塞，不伪造通过 | ⚠️ BLOCKED |

## 2. 测试

| 套件 | 结果 |
|---|---|
| `tests/test_p319_acp_hardening.py` | 10 passed |
| 全量 `tests` | 4900 passed / 111 skipped / 6 failed（6 项为本机环境既有失败：Keras 3 ×4、Windows bash 路径 ×1、shell hook ×1；较 P-318 的 4890 增加 10 条新测试） |

## 3. 门禁

| 门禁 | 结果 |
|---|---|
| dc_validator | ✅ 4 文件 0 违规 |
| step-gate | ✅ 5/5 步一致 |
| verify-anchor | ✅ 11 锚点真实 / 0 硬性 / 0 软性 |
| backflow-audit | ✅ 0 待回写 |
| step_enforce | ✅ batch P-295/P-319，digest_bound=2 |
| console_gen | ✅ 已刷新 |
| repo_stats | ✅ 一致（P 批次=314） |
| pre-commit | ✅ 10 hooks 全部通过 |

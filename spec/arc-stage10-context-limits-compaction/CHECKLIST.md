---
id: arc-stage10-context-limits-compaction-CHECKLIST
type: design
version: 1.0
status: accepted
date: 2026-11-30
depends: [arc-stage10-context-limits-compaction-IMPLEMENTATION]
upstream: arc-stage10-context-limits-compaction-IMPLEMENTATION
---

# 检查表：限额注册表、输出阶梯与上下文预算（P-240）

## 1. 决策核验

| ID | 检查项 | 判据 | 结果 |
|---|---|---|---|
| C-1 | 限额来自端点 | `/v1/models` 解析 `context_length` / `max_tokens_cap` / `max_tokens_default` | ✅ `parse_models_payload` |
| C-2 | 未知端点保守 | 无元数据时 `8,192 / 32,768`，无 65,536 | ✅ `UNKNOWN_LIMITS` |
| C-3 | 阶梯只按 length 升级 | 非 `length` 不升级 | ✅ `test_stop_is_not_escalated` |
| C-4 | 阶梯受 cap 截断 | 16,384 cap → 只有 8,192 一档 | ✅ `test_small_cap_stops_the_ladder` |
| C-5 | 修复链未改 | 16,384→32,768→拆分的新旧断言不变 | ✅ 200 passed 定向回归 |
| C-6 | 输入预算 token 化 | 1M → 750k 字符；100k → 75k；未知 → 140k | ✅ `test_input_budget` |
| C-7 | 文件预算下限 | 小窗口仍保 60k 字符 | ✅ `test_small_window_scales_down` |
| C-8 | ledger 只落盘 | 代码中无 ledger → prompt 的读取路径 | ✅ grep 仅写/读 API |
| C-9 | ledger 有界 | 最多 20 轮、12 条问题、240 字符 | ✅ `test_attempt_ledger` |
| C-10 | 遥测字段完整 | finish_reason/max_tokens/context_length/truncated/耗时 | ✅ `test_llm_call_telemetry` |
| C-11 | 遥测不阻塞调用 | 无 run 目录/写失败不抛 | ✅ `test_no_run_dir_writes_nothing` |
| C-12 | 配置可覆盖 | `llm.limits` 解析为 pairs 并生效 | ✅ `TestConfigParsing`、`test_override_beats_the_endpoint` |

## 2. 兼容性

| ID | 检查项 | 判据 | 结果 |
|---|---|---|---|
| C-13 | P-228 预算行为 | `test_context_budget.py` 全绿 | ✅ |
| C-14 | P-231 拆分/停止 | `test_generation_budget_contract.py` 全绿 | ✅ |
| C-15 | P-235 续写 | 续写拼接用例全绿 | ✅ |
| C-16 | P-236 块编辑 | 修复验收/块编辑用例全绿 | ✅ |
| C-17 | P-238 规划预算 | 蓝图拆分用例全绿 | ✅ |
| C-18 | 客户端 payload | `extra_body` 透传与干净 payload 用例全绿 | ✅ |

## 3. 边界

| ID | 检查项 | 判据 | 结果 |
|---|---|---|---|
| C-19 | 未接服务端压缩 API | 无 `compaction` / `clear_tool_uses` 调用 | ✅ |
| C-20 | 未改 cost_log schema | `cost_tracker.py` 无改动 | ✅ |
| C-21 | 未部署重跑 | 只提交代码与测试 | ✅ |
| C-22 | 无网络依赖测试 | 所有新用例 monkeypatch `urlopen` | ✅ |
| C-23 | 部署冒烟 | 端点限额 1M/65,536/8,192；阶梯三档；`__main__` 被过滤 | ✅ B 站实测 |
| C-24 | Stage 10 跑通 | `status=done`、`codegen_evidence.ok=true`、产物 4 项 | ✅ 5575.8s |
| C-25 | 遥测落地 | `llm_calls.jsonl` 31 行，含 3 次 65,536 调用 | ✅ |
| C-26 | 台账落地 | `attempt_summary.json` 记录 46→12→2 与 stop-loss | ✅ |
| C-27 | 部署期缺陷修复 | `__main__` 伪符号 + `filename:` 围栏各一例回归 | ✅ 66 passed |

## 4. 门禁

| 门禁 | 结果 |
|---|---|
| 新增用例 | 34 passed |
| 定向回归 | 200 passed / 9 skipped |
| 全量 pytest | 6 failed / 4337 passed / 108 skipped（6 项为既有环境类） |
| dc_validator | 0 违规（四文档） |
| step-gate | 5/5 |
| verify-anchor | 10 真实 / 0 硬性 / 0 软性 |
| backflow-audit | 0 待回写 |
| step_enforce | 通过（batch，digest_bound=1） |
| console_gen | 一致 |
| repo_stats | 一致（代码 385 文件 / 111317 行；测试 220 / 61486；P 批次 236） |
| pre-commit | 10/10 |

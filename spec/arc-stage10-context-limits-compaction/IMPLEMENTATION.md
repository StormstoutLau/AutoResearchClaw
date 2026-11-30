---
id: arc-stage10-context-limits-compaction-IMPLEMENTATION
type: design
version: 1.0
status: verified
date: 2026-11-30
depends: [arc-stage10-context-limits-compaction-DESIGN]
upstream: arc-stage10-context-limits-compaction-DESIGN
---

# 实施：限额注册表、输出阶梯与上下文预算（P-240）

## 1. 交付

| 文件 | 内容 |
|---|---|
| `researchclaw/llm/limits.py`（新） | `ModelLimits`、`/v1/models` 解析、按 `(base_url,model)` 缓存、override、`output_ladder`、`input_budget_tokens`、`prompt_budget_chars` |
| `researchclaw/llm/telemetry.py`（新） | `llm_calls.jsonl` 追加与读取，写入失败静默 |
| `researchclaw/pipeline/attempt_ledger.py`（新） | `attempt_summary.json` 原子写、最多 20 轮、问题截断 |
| `researchclaw/llm/client.py` | `limits` / `limits_for()`；`chat()` 记录遥测；`LLMConfig.limits_override` |
| `researchclaw/config.py` | `LlmConfig.limits_override` 与 `llm.limits` 解析 |
| `researchclaw/pipeline/code_agent.py` | `_chat_with_ladder`（W-2）、`_prompt_budget_chars` / `_files_budget_chars`（W-3）、ledger 钩子（W-4） |
| `tests/test_model_limits.py` 等 5 个文件 | 34 个新用例 |

## 2. 行为变化

### 2.1 输出阶梯（W-2）

- 蓝图与单模块生成从 `default_output_tokens` 起，仅在 `finish_reason=length` 时按 `32,768 → 65,536` 升级。
- 台阶由端点 `max_tokens_cap` 截断：B 站自报 65,536 → 三档；未知端点保持两档（与 P-240 前一致）。
- 思考参数（`extra_body`）在每一档都转发。
- 修复链（`_repair_critical_issues` / `_repair_by_edits` / `_repair_files_individually`）**不变**：16,384→32,768→按文件拆分（D-8）。

### 2.2 输入预算（W-3）

- `prompt_budget_chars = min(0.25×context, 250k) × 3.0` 字符；context 未知时 140,000。
- 修复 prompt 的硬上限、`_format_files` 的全文/摘要分层预算都改为该值；文件预算 `max(60k, 0.4×prompt)`。
- 分层规则沿用 P-228：目标文件全文、其余 CodeMem 摘要、超限中截。

### 2.3 尝试 ledger（W-4）

- `_hard_validate_and_repair` 每轮写一行：`round / phase / files / issues / outcome / max_tokens / truncated`。
- 终态 `passed / exhausted / stopped` 各写一行；不可写时返回 False，不影响修复。
- **不注入**后续 prompt（D-6）。

### 2.4 遥测（W-5）

- `LLMClient.chat()` 成功后向 `<run_dir>/llm_calls.jsonl` 追加：token 用量、`finish_reason`、`truncated`、请求的 `max_tokens`、模型 `context_length`、耗时、stage、role。
- 无 run 目录时不写；写失败只记 debug。

## 3. 与 P-239 设计的差异

| P-239 | 本批 | 原因 |
|---|---|---|
| W-2 覆盖修复链 | 只覆盖蓝图/模块 | P-231 的"同 prompt 第三次重发无效"仍成立；大文件已走块编辑 |
| W-4 摘要注入 | 只落盘 ledger | 无多轮历史；失败文本回放有反噬风险（用户裁决） |
| W-3 七层优先级 | 沿用 P-228 三层（目标/摘要/中截） | 现有分层已满足"系统与契约永不丢"；不重复造层级 |

## 4. 测试

- 新增 34 例：限额解析/缓存/回退/override（11）、阶梯与蓝图接线（7）、输入预算（4）、ledger（7）、遥测（5）。
- 定向回归 200 passed / 9 skipped（code_agent、blueprint、repair、client、config）。
- 全量回归 **6 failed / 4337 passed / 108 skipped**（4337 = 4303 基线 + 34 新增）；6 项均为已知环境类（Win32 shell hook、Keras 3 / tf-keras、bash 路径）。

## 5. 部署与 Stage 10 实跑（2026-11-30）

- B 站部署 7 个运行时文件（limits / telemetry / attempt_ledger / client / config / code_agent / codegen_evidence）。
- 冒烟：解析端点 `1,048,576 / 65,536 / 8,192`，阶梯 `[8192, 32768, 65536]`，蓝图 `__main__` 不再计入符号。
- Stage 10（`--from-stage CODE_GENERATION --to-stage CODE_GENERATION`）：21:38 启动，23:11 完成，**5575.8s，status=done**，`codegen_evidence.json` 为 `{"ok": true, "failures": []}`。
- 现场读数（`llm_calls.jsonl`）：31 次调用；`max_tokens` 分布 8,192×11 / 32,768×7 / 65,536×3 / 16,384×5 / 4,096×3；`finish_reason=length` 13 次；prompt 41.3 万 tokens、completion 41.5 万 tokens。
- 蓝图路径完整走完三档：8,192 截断 → 32,768 截断 → 65,536 成功（40,751 字符 / 7 文件），是 W-2 的直接证据。
- `attempt_summary.json`：硬校验轮次问题数 46 → 12 → 2，随后在 `monitors.py` 触发 stop-loss；台账可读且未被注入 prompt。
- 实跑暴露并修复两处门禁缺陷：
  1. 蓝图把 `if __name__ == "__main__"` 记为名为 `__main__` 的函数，符号门要求它存在 → 任何正确的 main.py 都会失败；`_declared_symbols` 现过滤 `__main__`。
  2. 入口重生成若按仓库的 `filename:main.py` 围栏作答，`_extract_code_block` 会把标记行当代码，报 `invalid syntax (line 1)`；`_generate_entrypoint` 现先用 `_extract_named_block`。
- 本次入口在 attempt 2 成功（5,665 字符），未依赖第 2 项修复；但该修复针对的是同一可复现失败（attempt 1），保留为护栏。

## 6. 边界

- 未改 P-238 规划阈值、P-236 块编辑、P-235 续写。
- 限额探测为启动后首次调用时的 5 秒 GET；端点不可达时该次进程内所有调用使用保守档。
- 未把 Stage 10 之后的阶段（11+）纳入本批验收。

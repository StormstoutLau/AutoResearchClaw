---
id: arc-repair-truncation-continuation-DESIGN
type: design
version: 1.0
status: verified
date: 2026-12-08
depends: [arc-repair-truncation-continuation-RESEARCH]
upstream: arc-repair-truncation-continuation-RESEARCH
---

# 设计：per-file 修复截断续写（P-325）

## 1. 请求预算（C-1）

| ID | 规则 |
|---|---|
| C-1-1 | 新增 `_FILE_REPAIR_MAX_TOKENS = 16384`，与符号修复路径的初始预算一致 |
| C-1-2 | per-file 静态修复请求显式传该预算，不再使用模型默认值 |

## 2. 续写接线（C-2）

| ID | 规则 |
|---|---|
| C-2-1 | 新增 `_request_file_repair(llm, prompt)`，内部调用既有 `_request_repair_response(llm, prompt.system, prompt.user, max_tokens=...)` |
| C-2-2 | per-file 静态修复循环统一调用该助手（原 `_chat_with_prompt` 调用点） |
| C-2-3 | 首轮截断时按既有策略续写，续写预算 `max(32768, 初始预算)` |
| C-2-4 | 续写后仍截断则返回 `truncated=True`，保持既有 `repair_rejected`/`invalid_returns` 语义 |

## 3. 记录与兼容（C-3）

| ID | 规则 |
|---|---|
| C-3-1 | `repair_trace` 继续记录最终 `truncated` 标志；续写成功时记录为完整回复 |
| C-3-2 | 不新增 trace phase，不改变 `repair_aborted` 阈值（连续 2 次 unusable） |
| C-3-3 | 其他修复路径（主循环、符号修复、regen、ablation）行为不变 |

## 4. 决策

| ID | 决策 | 理由 |
|---|---|---|
| D-325-1 | 复用 `_request_repair_response` 而非新写续写 | 三条修复路径共享同一策略，避免行为漂移 |
| D-325-2 | 初始预算取 16384 | 与符号修复一致；p323 的 3.3k 截断有充足余量 |
| D-325-3 | 不重发同一提示 | P-300 已在 run S/p297 证伪 |
| D-325-4 | 续写失败保持拒绝 | 不把仍截断的代码写入工程 |

## 5. 边界

- 不修改模型侧 `max_tokens` 配置与 B 站端点。
- 不改变蓝图生成、入口生成、符号修复与静态门禁规则。
- 不改变 abort 阈值，只让截断回复获得一次续写机会。

## 6. 验收

见 [CHECKLIST](./CHECKLIST.md)。

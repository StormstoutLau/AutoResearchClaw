---
id: arc-repair-truncation-continuation-RESEARCH
type: design
version: 1.0
status: verified
date: 2026-12-08
depends: []
upstream: null
---

# 调研：per-file 静态修复的截断续写（P-325）

## 1. 问题（p323 生产证据）

| ID | 问题 | 证据 |
|---|---|---|
| Q-1 | per-file 静态修复请求没有输出预算，也没有截断续写 | `_code_generation.py` 原 L3197 直接 `_chat_with_prompt(llm, rp.system, rp.user)`（无 `max_tokens`、无续写） |
| Q-2 | 截断回复被直接计为 unusable，提前中止该文件修复 | p323 `repair_trace.jsonl`：02:31:45 `data.py` repair_request `response_chars=3365, truncated=true` → repair_rejected `reason=truncated`；随后 `models.py`/`training.py`/`evaluate.py` 出现 empty/invalid，`invalid_returns` 达 2 即 abort |
| Q-3 | 同一文件内的其他修复路径已经有续写能力 | 主修复循环用 `_request_repair_response`（B-28/P-300，L591）；符号修复用 `_continue_truncated`（P-235，L1236）；只有 per-file 静态修复例外 |
| Q-4 | B 站模型在默认预算下会截断 | repair_trace 记录 `model=halogen-qwen3.8-flash-next`，3.3k 字符即 `finish_reason=length` |

## 2. 调研方法

### 2.1 使用的工具

| 工具 | 用途 |
|------|------|
| B 站 `stage-10/repair_trace.jsonl` | 复现截断回复与拒绝原因 |
| B 站 `p323-stage10.log` | 确认后续 empty/invalid 与 abort 行为 |
| 本仓 `_code_generation.py` | 对比三条修复路径的请求方式 |
| 既有 `test_codegen_truncation.py` | 确认 `_request_repair_response` 的续写契约与测试形态 |

### 2.2 调研范围

- **时间范围**: 2026-12-08（p323 Stage 10 运行期间）
- **领域**: Stage 10 代码修复请求、截断处理、修复预算
- **排除**: 模型侧 max_tokens 配置、B 站端点、蓝图与入口生成

### 2.5 标准工具复用检查（立项前置）

| 问题域 | 候选标准工具 | 接入成本 | 许可 / 离线约束 | 判定 |
|--------|-------------|---------|----------------|------|
| 截断续写 | 本仓 `_request_repair_response`（B-28/P-300） | 零 | 已有单测 | 直接复用 |
| 分段拼接 | 本仓 `_continue_truncated`（P-235） | 零 | 已有单测 | 直接复用 |
| 重发同一提示 | 无（P-300 已证伪） | — | 会产生同样截断 | 不采用 |
| 外部代理/网关 | 无必要 | 高 | 改变部署面 | 不采用 |

- **自研理由**：只需把 per-file 请求接到既有续写助手，不需要新机制。
- **未采用重发的证据**：P-300 注释记录 run S 与 p297 重发均再次截断。

## 3. 调研发现

1. per-file 静态修复是三条修复路径中唯一没有 `max_tokens` 与续写的路径。
2. p323 的 `data.py` 回复在 3365 字符处被截断；该文件约 9k 字符，正常完整回复应远超此长度。
3. 截断被计为 unusable 后，`invalid_returns` 很快达到 2，触发 `repair_aborted`，后续文件也失去修复机会。
4. 主修复循环的续写日志在 p323 中已实际出现（02:38 `response truncated — continuing from 3830 chars`），说明该机制在 B 站模型上有效。
5. 续写失败时仍应保留原有拒绝语义，不能把仍截断的回复当作完整文件。

## 4. 综合分析

| 方案 | 评价 |
|---|---|
| 只提高 `max_tokens` | 降低概率但不处理已发生的截断；模型仍可能触顶 |
| 重发同一提示 | P-300 已证伪：同样截断，浪费一轮 |
| 复用 `_request_repair_response`（本批） | 与主修复/符号修复同一策略，改动最小 |
| 新建独立续写实现 | 重复代码，三处行为易漂移 |

## 5. 验收（调研层）

| ID | 判据 |
|---|---|
| R-1 | 截断证据与代码锚点齐全 |
| R-2 | §2.5 覆盖既有续写助手、重发证伪与外部方案 |
| R-3 | 明确续写失败仍按 unusable 拒绝 |
| R-4 | 不改变其他修复路径与模型配置 |

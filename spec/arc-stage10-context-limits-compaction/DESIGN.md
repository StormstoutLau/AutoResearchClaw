---
id: arc-stage10-context-limits-compaction-DESIGN
type: design
version: 1.0
status: verified
date: 2026-11-30
depends: [arc-stage10-context-limits-compaction-RESEARCH]
upstream: arc-stage10-context-limits-compaction-RESEARCH
---

# 设计：限额注册表、输出阶梯与上下文预算（P-240）

## 1. 决策

| ID | 决策 | 被拒替代 | 理由 |
|---|---|---|---|
| D-1 | 限额由 `GET /v1/models` 解析，按 `(base_url, model)` 缓存；失败缓存为 fallback | 写死 1M/65,536 | 换端点即失效；失败缓存避免每次调用都探测 |
| D-2 | 未知端点保持保守：`default=8,192`、`cap=32,768`、无输入预算 | 默认假设 65,536 | 严格 provider 会因超限返回 400；只有端点自报才启用第三档 |
| D-3 | 输出阶梯 `default → 32,768 → 65,536`，仅在 `finish_reason=length` 升级，且不超过 cap | 默认直接 65,536 | 探针 A1/A2：32,768 不足，65,536 0 截断；非截断失败不升级 |
| D-4 | 输入预算 `min(0.25×context, 250k)` tokens，字符折算 3.0 chars/token；未知端点回退 140k 字符 | 固定 140k 字符 | P-239 E1 实测代码语料 ≈2.7 chars/token；250k 上限防 context rot |
| D-5 | 文件上下文预算 `max(60k, 0.4×prompt_budget)` 字符，沿用 CodeMem 分层（目标文件全文、其余摘要、超限中截） | 整仓灌入 | P-228 已验证的分层；只换预算来源 |
| D-6 | `attempt_summary.json` 只落盘、不注入后续 prompt | 摘要注入（P-239 原文） | ARC 无多轮历史；失败文本回放有反噬风险（P-236 *Feedback That Backfires*） |
| D-7 | 遥测写 `llm_calls.jsonl`（run 级），与 `cost_log.jsonl` 并存 | 扩展 cost_log | 关注点不同：金额 vs 为何停止；成本表 schema 不动 |
| D-8 | 修复链保持 16,384→32,768→按文件拆分 | 修复也加 65,536 | P-231 的"同 prompt 不第三次重发"仍成立；大文件走 P-236 块编辑 |
| D-9 | 不接服务端压缩 API | 调 `compaction` / `clear_tool_uses` | B 端点是本地 OpenAI 兼容层，不保证存在 |

## 2. 接口

```python
# researchclaw/llm/limits.py
@dataclass(frozen=True)
class ModelLimits:
    context_length: int
    max_output_tokens: int
    default_output_tokens: int
    source: str  # endpoint | override | fallback | default

def parse_models_payload(payload, model) -> ModelLimits | None: ...
def resolve_limits(model, base_url, *, api_key="", timeout=5.0,
                   override=None, use_cache=True) -> ModelLimits: ...
def output_ladder(limits, *, start=8192) -> list[int]: ...
def input_budget_tokens(limits, *, ratio=0.25, max_tokens=250_000) -> int: ...
def prompt_budget_chars(limits, *, fallback_chars=140_000) -> int: ...

# researchclaw/llm/telemetry.py
def record_call(*, model, role, prompt_tokens, completion_tokens,
                max_tokens, finish_reason, truncated, elapsed_sec,
                context_length, ...) -> None: ...
def load_calls(run_dir) -> list[dict]: ...

# researchclaw/pipeline/attempt_ledger.py
def record(stage_dir, *, round_no, phase, files, issues, outcome,
           max_tokens=0, truncated=False, extra=None) -> bool: ...
def load(stage_dir) -> dict: ...
```

`LLMClient.limits` 为惰性属性；`CodeAgent._model_limits()` 对无 `limits` 属性的测试替身返回 `UNKNOWN_LIMITS`。

## 3. 行为

```text
蓝图/模块: start=limits.default_output_tokens (通常 8192)
  if finish_reason == length and cap >= 32768: retry 32768
  if finish_reason == length and cap >= 65536: retry 65536
  else stop  # 超时/空响应/解析失败不升级

输入: budget_tokens = min(floor(ctx*0.25), 250_000)
      hard_cap_chars = budget_tokens*3  或 140_000（ctx 未知）
      files_budget   = max(60_000, 0.4*hard_cap_chars)
```

## 4. 非目标

- 不改修复链的 16k→32k→拆分；不把 65,536 用于整文件修复。
- 不把 ledger 摘要注入 prompt；不做聊天式 `/compact`。
- 不引入服务端压缩/上下文编辑 API。
- 不改 `cost_log.jsonl` schema。
- 不改 P-238 的 400 行规划阈值。

## 5. 验收

| ID | 判据 |
|---|---|
| A-1 | 端点自报 65,536 时，蓝图/模块阶梯为 `[8192, 32768, 65536]`；未知端点仍为 `[8192, 32768]` |
| A-2 | 非 `length` 停止不触发升级 |
| A-3 | 1M 端点 prompt 预算 750k 字符、文件预算 300k；未知端点 140k/60k |
| A-4 | 每轮硬校验写一行 ledger；文件损坏/不可写不抛异常 |
| A-5 | 每次成功调用写一行 `llm_calls.jsonl`（含 finish_reason/max_tokens/context_length） |
| A-6 | 既有 P-228/P-231/P-236 定向测试全绿（行为不回退） |

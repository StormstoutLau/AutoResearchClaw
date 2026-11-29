---
id: arc-stage10-context-budget-compaction-DESIGN
type: design
version: 1.0
status: verified
date: 2026-11-30
depends: [arc-stage10-context-budget-compaction-RESEARCH]
upstream: arc-stage10-context-budget-compaction-RESEARCH
---

# 设计：长上下文预算与压缩（P-239）

> **基于调研**: [RESEARCH.md](./RESEARCH.md) v1.0
> **本批性质**：只做设计裁决与探针定义，不写实现。实现另开批次。

## 1. 决策

| ID | 决策 | 被拒替代 | 理由 |
|---|---|---|---|
| D-1 | 输入预算与输出预算分离建模：1M 只约束 `prompt+output` 总量；截断只看单次 `max_tokens` | 用 `context_length` 当 `max_tokens` | 二者语义不同（S-1/S-2）；现场截断发生在 8,192/32,768，输入仅约 20k |
| D-2 | 新增模型限额注册表：启动时读 `/v1/models`，缓存 `context_length / max_tokens_cap / max_tokens_default`，配置可覆盖 | 把 1M/65,536 写死 | 换端点即失效；入口已依赖 65,536 但无统一来源（L-5） |
| D-3 | 输出阶梯 `default → 32,768 → 65,536`，仅在 `finish_reason=length` 时升级，且 `min(65536, max_tokens_cap)` | 默认直接 65,536 | 长输出有延迟/质量风险；只在失败时付费 |
| D-4 | 输入预算 token 化：`min(0.25 × context_length, 250k)`，按七层优先级裁剪，系统与契约永不丢 | 固定 140k 字符；或整仓灌入 | 1M 窗口下字符上限过保守；整仓灌入触发 context rot（S-4/S-5） |
| D-5 | 新增 `attempt_summary.json`：摘要 + 最近 2 轮原文；机器契约块永远原文 | 全历史重放；纯 LLM 摘要替换一切 | 控制修复历史增长，同时避免摘要漂移破坏符号门 |
| D-6 | 不依赖服务端压缩/上下文编辑 API | 直接调用 `compaction` / `clear_tool_uses` | B 端点是本地 OpenAI 兼容层，S-12/S-13 的能力不保证存在 |
| D-7 | 探针先行：A 输出上限、B 输入预算、C 压缩等价物、D 长上下文位置、E 1M 实用边界 | 直接改默认值 | 65,536 与 1M 的实际可用性必须实测 |
| D-8 | 与既有机制分层：P-238 拆分 > P-235 续写 > P-236 块编辑 > 本文预算/摘要 | 用大预算替代拆分 | 拆分是结构性解法，预算只是兜底 |

## 2. 接口（未来实现）

```python
# researchclaw/llm/limits.py (new)
@dataclass(frozen=True)
class ModelLimits:
    context_length: int
    max_output_tokens: int
    default_output_tokens: int

def resolve_limits(model: str, base_url: str, override: dict) -> ModelLimits: ...

# researchclaw/pipeline/code_agent.py
def _output_max_tokens(attempt: int, limits: ModelLimits) -> int: ...
def _input_budget_tokens(limits: ModelLimits) -> int: ...
def _assemble_prompt(tiers: list[PromptTier], budget: int) -> str: ...
def _write_attempt_summary(...)-> None
```

## 3. 探针与门槛

| ID | 探针 | 通过门槛（建议） |
|---|---|---|
| A1 | 同一蓝图 prompt：32,768 vs 65,536，各 3 次 | 65,536 截断率 0，解析成功率不降，尾延迟可接受 |
| A2 | 同一 600 行模块：32,768 vs 65,536，各 3 次 | 同上；否则维持 32,768 + 续写 |
| B1 | 同一修复轮：140k 字符 vs 250k vs 400k | prompt-too-long 率下降，修复成功率不降 |
| C1 | 5 轮模拟修复：全历史 vs 摘要+最近 2 轮 | 输入 token 显著下降，符号丢失 0 |
| D1 | 同一依赖放头/中/尾（约 100k token） | 中部不出现显著下降，否则输入预算需更保守 |
| E1 | 100k/300k/600k 输入单调用 | 延迟/显存可接受，确定实用上限 |

- A 类任一不达标 → D-3 只保留 32,768。
- D1 若显示明显中部衰减 → D-4 的 250k 上限下调，并按相关性重排。
- C1 若摘要导致符号/签名丢失 → D-5 退回"最近 3 轮原文 + 更短摘要"。

## 4. 非目标

- 不实现任何代码（本批）。
- 不把 1M 设为默认输入。
- 不接入服务端压缩 API。
- 不替代 P-238 拆分、P-235 续写、P-236 块编辑。
- 不做聊天式 `/compact`。

## 5. 依赖关系

- 上游：P-238（蓝图层拆分）决定"多大文件才需要 65,536"。
- 下游：W-1/W-2 完成后，W-3/W-4 才有可靠的预算基数。
- 观测：W-5 的 `llm_calls.jsonl` 是 A/B/C 探针的主要数据源。

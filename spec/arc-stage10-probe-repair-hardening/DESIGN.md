---
id: arc-stage10-probe-repair-hardening-DESIGN
type: design
version: 1.0
status: verified
date: 2026-12-01
depends: [arc-stage10-probe-repair-hardening-RESEARCH]
upstream: arc-stage10-probe-repair-hardening-RESEARCH
---

# 设计：探针修复回路加固（P-243）

## 1. 决策

| ID | 决策 | 被拒替代 | 理由 |
|---|---|---|---|
| D-1 | 把修复提示构造抽成 `integration_probe.repair_issues(result, target)` 纯函数；`train` 文案仅在 `result.error.startswith(MISSING_TRAIN_ENTRY)` 时追加，运行期异常只保留原始错误 + traceback | 在接入层继续内联并判断 `failed_step`；或给 `train` 新增独立 `failed_step` | 纯函数可直接单测两种语义；新增 step 会改变探针契约与既有测试/文档口径 |
| D-2 | 探针修复回复复用 `_request_repair_response(..., max_tokens=_code_max_tokens)` | 继续裸 `_chat_with_prompt`；或固定 32768 起手 | 与 B-28 其他修复点一致；默认档起步、仅在截断时升级，避免无条件高成本 |
| D-3 | 修复代码只取 `_extract_named_block(content, target)`；空/歧义即返回空串，接入层记 warning 并跳过本轮修复 | 保留 `or _extract_code_block(...)` 裸回退；或对裸块做「全文可 parse 即接受」的启发式 | 歧义回复写错文件的代价高于少修一轮；单块无名围栏仍由 P-231 约定处理 |
| D-4 | 不改探针判据、`data_entry` 提示、D-11 修复轮数与 `main.py` 禁改约束 | 顺带扩大白名单/增加修复轮 | 本批只修复审发现的 3 个 Major，避免范围蔓延 |

## 2. 接口

```python
# researchclaw/pipeline/integration_probe.py
MISSING_TRAIN_ENTRY = "no white-listed training entry found"

def repair_issues(result: ProbeResult, target: str) -> str: ...

# researchclaw/pipeline/stage_impls/_code_generation.py
def _probe_repair_code(content: str, target: str) -> str: ...
```

## 3. 行为

```text
probe fail
  → repair_issues(result, target)
       data_entry            → get_dataset 契约提示（不变）
       train + 缺入口         → train_model 契约提示
       train + 运行期异常     → 仅原始错误 + traceback   （H-1）
  → _request_repair_response(max_tokens=_code_max_tokens)（H-2）
  → _probe_repair_code：命名块命中才返回，否则空串
       空串 → warning，跳过写回与重探针                       （H-4）
       命中 → compile → 写回 → 重探针一次
```

## 4. 非目标

- 不实现 H-3/H-5/H-6/H-7/H-8/H-9。
- 不改变 `ProbeResult` 字段与 `failed_step` 枚举。
- 不评价指标质量（R-3）。

## 5. 验收

见 [RESEARCH §5](./RESEARCH.md) A-1..A-6；实现与结果见 [IMPLEMENTATION](./IMPLEMENTATION.md) 与 [CHECKLIST](./CHECKLIST.md)。

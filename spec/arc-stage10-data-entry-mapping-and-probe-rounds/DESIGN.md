---
id: arc-stage10-data-entry-mapping-and-probe-rounds-DESIGN
type: design
version: 1.0
status: verified
date: 2026-12-05
depends: [arc-stage10-data-entry-mapping-and-probe-rounds-RESEARCH]
upstream: arc-stage10-data-entry-mapping-and-probe-rounds-RESEARCH
---

# 设计：数据入口返回类型与探针修复预算（P-293）

## 1. 决策

| ID | 决策 | 被拒替代 | 理由 |
|---|---|---|---|
| D-293-1 | 新增 `validate_data_entry_return`：数据入口的返回注解或 `return Class(...)` 指向本地类，且该类不继承 `dict/Mapping`、也不定义 `__getitem__/__iter__/__len__` → `error/logic` | 放宽探针为 duck typing | 探针契约是 Mapping；静默容忍会让后续 monitor 拿到不可下标对象，错误更晚 |
| D-293-2 | 将探针修复改为 `while` 循环，`PROBE_REPAIR_ROUNDS = 2`；每轮用 `_next_probe_repair_round` 重算目标 | 无上限重试；只靠生成阶段校验 | 修一轮后可能暴露下一层契约失败；固定预算兼顾覆盖与成本 |
| D-293-3 | 目标/提示每轮重算，gate 记录 `repair_rounds` | 复用首轮变量 | 与 P-292 的目标重算一致，保证诊断与修复同源 |

## 2. 接口

```python
# researchclaw/experiment/validator.py
def validate_data_entry_return(code: str) -> CodeValidation: ...

# researchclaw/pipeline/stage_impls/_code_generation.py
PROBE_REPAIR_ROUNDS = 2

def _next_probe_repair_round(
    rounds_done: int, probe: Any, sources: dict[str, str], llm: Any,
) -> str | None: ...
```

## 3. 行为

```text
validate_code
  → validate_data_entry_return
       收集本地类与其基类 / 映射协议方法
       数据入口函数：注解名或 return 的构造类名
       命中本地非映射类 → error/logic（指出函数与类型）

探针硬失败
  → while rounds < 2:
       target = _next_probe_repair_round(rounds, probe, sources, llm)
       target 为空 → 记录原因并退出
       rounds += 1
       重新生成 issues / 上下文 → 请求修复 → 编译校验 → 写盘
       probe = run_probe(...) → write integration_probe.json
  → 仍失败：写 probe_report.json + gate（含 repair_rounds）
```

## 4. 非目标

- 不自动修复返回类型；不调整探针 Mapping 判定。
- 不改变生成提示词与蓝图契约。

## 5. 验收

见 [RESEARCH §6](./RESEARCH.md) A-1..A-4；结果见 [IMPLEMENTATION](./IMPLEMENTATION.md) 与 [CHECKLIST](./CHECKLIST.md)。

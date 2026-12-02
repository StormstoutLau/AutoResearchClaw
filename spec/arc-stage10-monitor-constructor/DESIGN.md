---
id: arc-stage10-monitor-constructor-DESIGN
type: design
version: 1.0
status: verified
date: 2026-12-02
depends: [arc-stage10-monitor-constructor-RESEARCH]
upstream: arc-stage10-monitor-constructor-RESEARCH
---

# 设计：Stage 10 monitor 构造参数契约（P-264）

## 1. 决策

| ID | 决策 | 被拒替代 | 理由 |
|---|---|---|---|
| D-1 | 新增 `_construct_monitor(cls, config, ds, model)`，用 `inspect.signature(cls).bind` 选择候选参数 | 继续只调 `cls(config)` + 事后猜测 | 生成侧基类要求 `(config, model, dataset)`，固定一参会误判 |
| D-2 | 候选顺序：`(config, model, ds)`、`(config, ds, model)`、`(config, ds)`、`(config, model)`、`(config,)` | 固定三参 | 需同时兼容旧式 `(config)` 与中间形态 |
| D-3 | 新增 `_ConstructorMismatch`：全部候选都无法 bind 时抛出，消息含类名与真实签名 | 抛 `TypeError` | 需要区分"参数形状不符"与"构造内部异常" |
| D-4 | 候选 bind 成功后直接调用；内部异常原样上抛（保留自身文本） | 内部异常也尝试下一个候选 | P-244 H-8：构造器内部错误不能被误报为契约形状错误 |
| D-5 | 删除 `_constructor_accepts_config` 与 "(window)" 文案 | 保留旧函数 | 旧逻辑已被签名绑定取代，保留会漂移 |
| D-6 | 不改 `fit_calibration`/`score` 调度、monitor 基类与生成提示 | 同时改生成侧 | 本轮只需对齐探针；hook 调度已由 P-261 覆盖 |

## 2. 接口

```python
# PROBE_SCRIPT 内
class _ConstructorMismatch(Exception): ...

def _construct_monitor(cls, config, ds, model): ...
```

## 3. 行为

```text
monitor loop
  → _construct_monitor(cls, config, ds, model)
      → signature.bind 依次尝试 5 种候选
      → 命中：cls(*args)；内部异常保留自身文本
      → 全部失败：_ConstructorMismatch（类名 + signature）
  → _monitor_inputs / _call_hook（P-261，不变）
  → _check_scores
```

## 4. 非目标

- 不修改生成侧 monitor 基类、构造契约与生成提示。
- 不处理 `score()` 非有限值/`-inf` 哨兵的 test split 语义。
- 不在本批重跑完整 Stage 10-12。

## 5. 验收

见 [RESEARCH §4](./RESEARCH.md) A-1..A-6。

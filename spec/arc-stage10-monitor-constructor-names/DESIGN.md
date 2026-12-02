---
id: arc-stage10-monitor-constructor-names-DESIGN
type: design
version: 1.0
status: verified
date: 2026-12-03
depends: [arc-stage10-monitor-constructor-names-RESEARCH]
upstream: arc-stage10-monitor-constructor-names-RESEARCH
---

# 设计：Stage 10 monitor 构造参数名映射（P-265）

## 1. 决策

| ID | 决策 | 被拒替代 | 理由 |
|---|---|---|---|
| D-1 | `_construct_monitor` 优先按参数名构造 kwargs：`config/cfg → config`，`model/net/network/lnn → model`，`data/dataset/ds → dataset` | 继续位置候选 | 生成侧同时存在 `(config, model, dataset)` 与 `(model, config)` 两种顺序 |
| D-2 | 用 `sig.bind(**kwargs)` 校验后调用；缺失必填参数时不强行构造 | 直接 `cls(**kwargs)` 并捕获 TypeError | bind 预检可避免把内部 TypeError 误判为契约问题 |
| D-3 | 位置候选作为兜底，并补充 `(model, config, ds)`、`(model, config)` 两种顺序 | 只保留 config-first | 兼容参数名不可识别的生成代码 |
| D-4 | 全部候选失败仍抛 `_ConstructorMismatch`（类名 + 签名）；bind 成功后内部异常保留自身文本 | 放宽为任意异常 | P-244 H-8 语义不变 |
| D-5 | 不改生成侧基类、hook 调度与 score 语义 | 同时改生成侧 | 本轮只需修正探针的参数映射 |

## 2. 接口

```python
# PROBE_SCRIPT 内
def _construct_monitor(cls, config, ds, model):
    # 1) name-based kwargs
    # 2) positional fallback (config-first + model-first)
    # 3) _ConstructorMismatch
```

## 3. 行为

```text
_construct_monitor
  → signature parameters
      → 按名称收集 kwargs（config/model/dataset）
      → sig.bind(**kwargs) 通过：cls(**kwargs)
  → 否则位置候选：
      (config, model, ds) / (config, ds, model) / (model, config, ds)
      / (model, config) / (config, model) / (config, ds) / (config,)
  → 全部失败：_ConstructorMismatch（类名 + signature）
```

## 4. 非目标

- 不修改生成侧 monitor 基类/构造契约/hook 调度。
- 不处理 `score()` 常数/非有限值。
- 不在本批重跑完整 Stage 10-12。

## 5. 验收

见 [RESEARCH §4](./RESEARCH.md) A-1..A-6。

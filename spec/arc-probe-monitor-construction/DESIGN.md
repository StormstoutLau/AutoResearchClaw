---
id: arc-probe-monitor-construction-DESIGN
type: design
version: 1.0
status: verified
date: 2026-12-08
depends: [arc-probe-monitor-construction-RESEARCH]
upstream: arc-probe-monitor-construction-RESEARCH
---

# 设计：monitor 构造的签名感知回退（P-323）

## 1. 构造顺序

| ID | 规则 |
|---|---|
| C-1 | 参数名映射：`*config*`/`cfg` → config，`*model*`/`net`/`network`/`lnn` → model，`*data*`/`dataset`/`ds` → dataset |
| C-2 | 名称映射生成 kwargs 后，先 `sig.bind(**kwargs)`，通过则尝试 `cls(**kwargs)`；运行期 TypeError 不直接抛出，继续后续候选 |
| C-3 | 无可映射参数时，先尝试无参构造：`sig.bind()` 通过则 `cls()`；运行期 TypeError 继续 |
| C-4 | 位置候选仍按 `(config, model, ds)`、`(config, ds, model)`、`(model, config, ds)`、`(model, config)`、`(config, model)`、`(config, ds)`、`(config,)` 依次尝试 |
| C-5 | 每个位置候选先 `sig.bind(*args)`，通过后 `cls(*args)`；运行期 TypeError 记录并继续 |
| C-6 | 全部失败抛 `_ConstructorMismatch`，消息含“or no arguments”、签名与最后一次 TypeError |

## 2. 安全与语义

| ID | 规则 |
|---|---|
| S-1 | 不把 config/model/dataset 注入调参参数（`window`/`tau`/`levels`/`bins` 等） |
| S-2 | 无参构造只使用 monitor 自身默认值；不伪造数据集或模型 |
| S-3 | 构造成功后的 score/threshold 契约仍由探针既有步骤判定 |
| S-4 | 失败信息进入 `integration_probe.json`，供后续修复轮使用 |

## 3. 决策

| ID | 决策 | 理由 |
|---|---|---|
| D-323-1 | 无参构造优先于位置猜测 | 调参型签名没有语义可映射参数，默认值是其正确用法 |
| D-323-2 | 运行期 TypeError 不作为候选终止 | `sig.bind` 只看形态；p321 的 `int(_ProbeConfig)` 只有调用时才暴露 |
| D-323-3 | 失败消息携带最后一次 TypeError | 把“构造契约失败”与“monitor 语义失败”区分开，便于修复定位 |

## 4. 边界

- 不改变 monitor 的 `fit_calibration`/`score` 调用方式。
- 不为调参参数推断取值（如 window=16），只使用类默认值或无参构造。
- 不改变探针修复轮数与预算。

## 5. 验收

见 [CHECKLIST](./CHECKLIST.md)。

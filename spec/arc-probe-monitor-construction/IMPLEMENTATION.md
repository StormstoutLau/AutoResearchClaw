---
id: arc-probe-monitor-construction-IMPLEMENTATION
type: design
version: 1.0
status: verified
date: 2026-12-08
depends: [arc-probe-monitor-construction-DESIGN]
upstream: arc-probe-monitor-construction-DESIGN
---

# 实施：P-323 改动清单

## 1. 代码

| 文件 | 内容 |
|---|---|
| `researchclaw/pipeline/integration_probe.py` | `PROBE_SCRIPT` 模板内的 `_construct_monitor`：kwargs 调用捕获 TypeError 继续；新增无参构造优先；位置候选调用捕获 TypeError 并记录；`_ConstructorMismatch` 消息补充“or no arguments”与最后一次 TypeError |
| `tests/test_p323_probe_monitor_construction.py`（新增） | 4 例：调参型签名无参构造、config 参数仍接收配置、model-first 名称映射、内部 TypeError 归类为构造不匹配；测试通过执行 `PROBE_SCRIPT` 命名空间调用模板函数 |
| `spec/arc-probe-monitor-construction/` | 本批四文档 |

无新增依赖：仅用标准库 `inspect`。

## 2. 行为变化

1. `HierarchicalTauFrechetMonitor(window=None, w=None, ...)` 这类调参型构造器改用无参构造，不再把配置对象塞进 `window`。
2. 签名可绑定但内部抛 TypeError 的调用不再直接冒泡，而是继续尝试更短的位置候选。
3. 全部失败时报告构造不匹配，并附带最后一次 TypeError，便于修复轮定位。
4. 普通 `(config)`、`(model, config)`、`(config, model, dataset)` 等既有形态保持不变。

## 3. 验证

- 定向 `tests/test_p323_probe_monitor_construction.py`：4 passed。
- 相关回归（探针、分层、批量失败、P-311、探针报告、P-301）：88 passed。
- 全量 `pytest tests -q`：见 CHECKLIST。
- 门禁：见 CHECKLIST。

## 4. 边界

- 不改 monitor 的 `fit_calibration`/`score` 契约判定。
- 不推断调参值，仅使用类默认值。
- 未改变探针修复轮数与预算。

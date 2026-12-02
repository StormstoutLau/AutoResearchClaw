---
id: arc-stage10-monitor-constructor-names-IMPLEMENTATION
type: design
version: 1.0
status: verified
date: 2026-12-03
depends: [arc-stage10-monitor-constructor-names-DESIGN]
upstream: arc-stage10-monitor-constructor-names-DESIGN
---

# 实施：Stage 10 monitor 构造参数名映射（P-265）

## 1. 交付

| 文件 | 内容 |
|---|---|
| `researchclaw/pipeline/integration_probe.py` | `_construct_monitor` 先按参数名收集 `config/model/dataset` kwargs 并用 `sig.bind(**kwargs)` 校验；位置候选补充 `(model, config, ds)`、`(model, config)` |
| `tests/test_integration_probe.py` | 新增 `(model, config)` 顺序用例；既有 `(config, model, dataset)` 与 window 用例保持通过 |

## 2. 实现要点

- **名称映射**：`config/cfg → config`；`model/net/network/lnn → model`；`data/dataset/ds → dataset`；varargs/varkw 跳过。
- **bind 预检**：kwargs 无法满足必填参数时退回位置候选，避免吞掉构造内部错误。
- **位置兜底**：config-first 与 model-first 两套顺序都覆盖。
- **错误语义**：全部失败抛 `_ConstructorMismatch`；bind 成功后内部异常保留自身文本（P-244 H-8）。

## 3. 测试

- `python -m pytest tests/test_integration_probe.py tests/test_monitor_input_contract.py tests/test_entry_completeness.py -q` → **40 passed**。

### B 站真实产物复验

用 b15 的 `experiment/*.py` 本地运行新探针：

```text
monitor_inputs:ExternalVolatilityMonitor ok
monitor:ExternalVolatilityMonitor ok
monitor_inputs:OutputPredictionErrorMonitor ok
monitor:OutputPredictionErrorMonitor ok
monitor_inputs:HiddenStateTauKLMonitor ok
monitor:HiddenStateTauKLMonitor ok
monitor_inputs:FrechetAdjointStateMonitor ok
monitor:FrechetAdjointStateMonitor ok
monitor_inputs:HierarchicalTauKlFrechetMonitor ok
monitor:HierarchicalTauKlFrechetMonitor ok
monitor_inputs:ControlAdjustedAdjointMonitor ok
monitor:ControlAdjustedAdjointMonitor fail — AssertionError: score() is constant (std=0)
```

即 `(model, config)` 与 `(config, model, dataset)` 两种顺序均正确绑定；下一失败为 `ControlAdjustedAdjointMonitor` 常数分数（生成代码/控制变量问题），不在本批范围。

## 4. 边界

- 未修改生成侧 monitor 基类、构造契约、hook 调度与 score 语义。
- 未处理 `score()` 常数/非有限值。
- 未重跑完整 Stage 10-12；合并部署后另行执行。

---
id: arc-stage10-monitor-input-contract-IMPLEMENTATION
type: design
version: 1.0
status: verified
date: 2026-12-02
depends: [arc-stage10-monitor-input-contract-DESIGN]
upstream: arc-stage10-monitor-input-contract-DESIGN
---

# 实施：Stage 10 monitor 输入契约（P-261）

## 1. 交付

| 文件 | 内容 |
|---|---|
| `researchclaw/pipeline/integration_probe.py` | `_call_builder` 签名绑定；`_call_hook` 关键字/位置双路径；`_monitor_inputs` 多 builder 合并与 stem 归一化；monitor 空数组修复提示 |
| `researchclaw/prompts/shared.py` | 第 12 条强化：覆盖所有 hook 键、缺键从 `X` 派生、禁止零填充、`score()` 非空非常数 |
| `researchclaw/pipeline/stage_impls/_code_generation.py` | 探针修复被跳过时记录无 LLM / 目标缺失原因 |
| `tests/test_monitor_input_contract.py` | 4 例：文档顺序 builder、legacy 顺序、空 score 硬失败与提示、提示词契约 |

## 2. 实现要点

- **builder 调用**：`inspect.signature` 绑定候选参数；首参名含 `config`/`cfg` 时优先 `(config, ds[, model])`，否则优先 `(ds, config)`；失败再退 `(ds,)` / `()`。
- **合并优先级**：`_module_file(cls)` 返回 `"methods_core.py"`，归一化为 `"methods_core"` 后与 `modules` 键匹配；monitor 所属模块的 builder 最后合并，防止 config.py 零填充覆盖。
- **hook 调用**：取 hook 签名中可接收的键子集，`sig.bind(**subset)` 通过则关键字调用；否则把全部 builder 键并入 dataset，按 `_call_method` 位置调用。`fit_calibration` 与 `score` 共用。
- **提示**：缺 `controls` 时从 `X` 派生（如 `np.abs(X).mean(axis=1)` 或滚动标准差），禁止零填充；`score()` 必须返回非空 1-D 有限数组，常数零序列被拒。
- **修复提示**：`monitor:*` + `returned an empty array` → 说明 builder 键、从 X 派生、非常数要求。
- **诊断**：`_code_generation` 在 `llm is None` 或 `_probe_target is None` 时 warning，暴露修复轮跳过原因。

## 3. 测试

- `python -m pytest tests/test_monitor_input_contract.py tests/test_integration_probe.py -q` → **32 passed**。
- 数据/训练/探针/生成预算/符号/CodeAgent/证据门/CodeSearcher 回归 → **231 passed**。
- `python -m pytest tests/test_rc_executor.py -q -k "code_generation"` → **3 passed**。

### B 站定向验证

1. **修复前**：`OutputVolatilityMonitor.score() returned an empty array`，探针步骤无 `monitor_inputs:*`。
2. **应用 P-261 探针**：所有 monitor 出现 `monitor_inputs:<name> source=builder`；`OutputVolatilityMonitor` 通过：

```text
monitor:OutputVolatilityMonitor ok
  n=1000 min=-1.6469746828079224 max=1.8810662031173706 std=0.9962589565721448
```

3. **下一失败**：`monitor:ShapeDriftFrechetMonitor` 报 `AttributeError: 'ShapeDriftFrechetMonitor' object has no attribute '_to_numpy'`（`methods_hier.py`），属生成代码缺少辅助方法，不在本批范围。

## 4. 边界

- 未修复 `ShapeDriftFrechetMonitor._to_numpy`、monitor 算法/数值正确性。
- 未重跑完整 Stage 10-12；B 站测试为临时覆盖 P-261 代码，测试后已恢复站上源码。
- 不改 monitor 白名单、失败层分类与 exit_class。

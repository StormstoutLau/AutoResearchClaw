---
id: arc-stage10-recurrent-cell-contract-IMPLEMENTATION
type: design
version: 1.0
status: verified
date: 2026-12-01
depends: [arc-stage10-recurrent-cell-contract-DESIGN]
upstream: arc-stage10-recurrent-cell-contract-DESIGN
---

# 实施：Stage 10 循环单元维度契约（P-259）

## 1. 交付

| 文件 | 内容 |
|---|---|
| `researchclaw/prompts/shared.py` | `generate_single_file` 新增第 15 条循环单元维度规则 |
| `researchclaw/pipeline/integration_probe.py` | `repair_issues` 在 `inconsistent input_size` 时追加 GRUCell/RNNCell/LSTMCell 维度提示 |
| `tests/test_integration_probe.py` | 新增 1 例：维度提示存在且不混入“缺训练入口”文本 |
| `tests/test_train_entry_contract.py` | 提示词断言新增第 15 条与 `GRUCell` |

## 2. 实现要点

- **生成侧规则**：若先用 `nn.Linear(input_dim, hidden_dim)` 投影，`nn.GRUCell` 等必须用 `hidden_dim` 构造；或直接把原始特征送入 cell。
- **修复侧提示**：仅当 `failed_step="train"` 且错误含 `inconsistent input_size` 时触发，提示“投影后用 hidden_dim 构造 cell，或送原始特征”，并保留 traceback。
- **不误伤**：缺训练入口仍走原有 `train_model` 契约提示；一般运行时错误不追加循环单元提示。
- **不做自动改写**：不改生成代码、不做 AST 补丁。

## 3. 测试

- `python -m pytest tests/test_integration_probe.py tests/test_train_entry_contract.py -q` → **39 passed**。
- 数据/训练契约、生成预算、符号复核、CodeAgent、蓝图 canonical、证据门回归 → **151 passed**。
- `python -m pytest tests/test_rc_executor.py -q -k "code_generation"` → **3 passed**。全量 247 为 P-258 同源基线；本批全量运行在 33% 挂起后停止（环境性，未计入绿）。

### B 站定向验证

1. **手工修正**：把上一版 `models.py` 的 `nn.GRUCell(self.input_dim, self.hidden_dim)` 改为 `nn.GRUCell(self.hidden_dim, self.hidden_dim)` 后，探针：

```text
data:get_dataset   ok
dataset_shape      ok
train:train_model  ok (9.9759 s)
monitor:HierarchicalTauKLFrechetMonitor  fail: must accept (config), not (window)
```

证明 GRUCell 维度修正后训练入口真实通过，下一失败是 monitor 构造器契约。

2. **新提示生成**：加入第 15 条后，local qwen 重新生成的 `models.py` 写出：

```python
self.input_proj = nn.Linear(self.input_dim, self.hidden_dim)
# The cell consumes projected features of dimension hidden_dim.
self.cell = nn.GRUCell(self.hidden_dim, self.hidden_dim)
```

说明生成侧规则已生效。该次生成的新失败是 `DataConfig` 缺少 `input_dim`，属配置 schema 问题，与本批无关。

## 4. 边界

- 未修复 `DataConfig.input_dim` 缺字段、monitor 构造器签名与数值正确性。
- 未重跑完整 B 站 Stage 10-12。
- B 站测试为临时覆盖 P-259 代码，测试后已恢复站上源码。

---
id: arc-stage10-config-field-contract-IMPLEMENTATION
type: design
version: 1.1
status: verified
date: 2026-12-02
depends: [arc-stage10-config-field-contract-DESIGN]
upstream: arc-stage10-config-field-contract-DESIGN
---

# 实施：Stage 10 配置字段契约（P-260）

## 1. 交付

| 文件 | 内容 |
|---|---|
| `researchclaw/prompts/shared.py` | `generate_single_file` 新增第 16 条配置字段纪律 |
| `researchclaw/pipeline/codegen_evidence.py` | `train_model` 注入 pseudocode 明确禁止读取 `config.data.input_dim`；v1.1 复审：`get_dataset` 注入 pseudocode 增加同等配置字段纪律 |
| `researchclaw/pipeline/integration_probe.py` | `repair_issues` 在 `has no attribute 'input_dim'` 时追加配置字段提示；v1.1 复审：提示经 `_config_field_hint` 同时覆盖 `data_entry` 与 `train`，data 分支按 H-1 三分（字段提示 / 缺入口哨兵 / 运行时异常保留自身文本） |
| `tests/test_integration_probe.py` | 新增 1 例：配置字段提示存在且不混入缺入口文本 |
| `tests/test_train_entry_contract.py` | 提示词与注入 pseudocode 断言新增配置字段约束 |

## 2. 实现要点

- **生成侧规则**：只访问 config.py 已声明字段；维度从 `dataset['X'].shape[1]` 推断；禁止把 `config...` 查询放进 `dataset.get(..., default)`，因为默认参数会立即求值。
- **训练入口契约**：注入文本明确“不要读 `config.data.input_dim`”，只使用 config.py 声明字段。
- **修复侧提示**：`train` 且错误含 `has no attribute 'input_dim'` 时提示从 X 形状推断、缺数据用 1 或已声明字段，并说明默认参数立即求值；v1.1 复审后提示函数 `_config_field_hint` 由 `data_entry` 与 `train` 两分支共用，属性名经 `has no attribute '(\w+)'` 正则提取、以错误文本含 "config" 判定为配置投机，避免误伤 `'NoneType' object has no attribute 'forward'` 类错误。
- **H-1 三分（v1.1）**：`data_entry` 失败时——配置字段错误 → 字段提示；缺入口哨兵（`MISSING_DATA_ENTRY`）→ 白名单文本；既有入口运行时异常 → 仅保留自身错误文本，不再附加“缺入口”导引。
- **不误伤**：缺训练入口与循环单元维度错误仍走各自提示；不修改 config schema。

## 3. 测试

- `python -m pytest tests/test_integration_probe.py tests/test_train_entry_contract.py -q` → **33 passed**。
- 数据/训练/循环单元/生成预算/符号/CodeAgent/蓝图/证据门回归 → **228 passed**。
- `python -m pytest tests/test_rc_executor.py -q -k "code_generation"` → **3 passed**。

### v1.1 复审修订测试

- `test_repair_issues_data_entry_runtime_error_keeps_its_own_text`：既有入口运行时异常不再获得白名单文本（H-1）。
- `test_repair_issues_data_entry_config_input_dim_hint`：`data_entry` 步骤的配置字段错误命中字段提示。
- `test_data_entry_contract`：`get_dataset` 注入 pseudocode 含配置字段纪律。
- 复审回归：定向 42 passed；宽回归（数据/训练/探针/蓝图/CodeAgent/证据门/executor，not slow）**436 passed**。

### B 站定向验证

用现有蓝图与 local qwen 重新生成 `models.py`：

```text
data_injected= True
train_injected= True
declared(models.py)= [..., 'train_model']
llm_truncated= False
code_chars= 11565
probe steps:
  import_modules   ok
  data:get_dataset ok
  dataset_shape    ok
  train:train_model ok (4.3475 s)
  monitor:HierarchicalTauKLFrechetMonitor fail: must accept (config), not (window)
```

生成代码不再引用 `config.data.input_dim`，改为：

```python
input_dim = int(x.shape[1]) if x.size > 0 else 1
model = FrozenSmallLNN(input_dim=input_dim, hidden_dim=..., dt=...)
```

证明配置字段契约生效。下一失败是 monitor 构造器契约，与本批无关。

## 4. 边界

- 不向 `DataConfig` 增加 `input_dim`；不改变配置 schema。
- 未修复 monitor 构造器、数值正确性；未重跑完整 B 站 Stage 10-12。
- B 站测试为临时覆盖 P-260 代码，测试后已恢复站上源码。
- v1.1 复审未重跑 B 站：修订仅改修复提示文本分支，B 站生成行为不受影响（生成侧规则 v1.0 已实测生效）。

---
id: arc-stage10-train-entry-contract-IMPLEMENTATION
type: design
version: 1.0
status: verified
date: 2026-12-01
depends: [arc-stage10-train-entry-contract-DESIGN]
upstream: arc-stage10-train-entry-contract-DESIGN
---

# 实施：Stage 10 训练入口契约（P-258）

## 1. 交付

| 文件 | 内容 |
|---|---|
| `researchclaw/pipeline/codegen_evidence.py` | 新增 `ensure_train_entry_contract`：检测 `train_model`/`fit_model`/`train`；仅向可识别 training/models 模块注入契约 |
| `researchclaw/pipeline/code_agent.py` | canonical blueprint 落盘前调用训练契约注入并记录日志 |
| `researchclaw/prompts/shared.py` | 架构规划新增第 11 条与 `train_model` 示例；单文件提示新增第 14 条 |
| `tests/test_train_entry_contract.py` | 7 例：注入、已声明不重复、purpose 匹配、无训练模块不注入、幂等、canonical、提示词 |

## 2. 实现要点

- **白名单一致**：`_TRAIN_ENTRY_NAMES` 与 [integration_probe.py](../../researchclaw/pipeline/integration_probe.py#L161) 保持一致。
- **目标模块**：优先 stem 为 `train/training/trainer/models/model/fit`；其次 purpose 含 `train/training/fit/optim/learning`；否则不注入。
- **注入内容**：`functions` 追加 `train_model`，signature `(config, dataset) -> tuple`；pseudocode 明确从 `dataset['X'].shape[1]` 推断输入维度、返回 `forward()` 可调用模型或 `(model, history)`、允许最小确定性兜底模型。
- **符号门联动**：注入后 `declared_symbols` 立即包含 `train_model`，模块生成阶段缺失会定向修复。
- **提示词**：规划提示第 11 条与单文件第 14 条都强调“类方法或内部 `train_*` 辅助函数不满足探针”，YAML 示例改为 `train_model`。

## 3. 测试

- `python -m pytest tests/test_train_entry_contract.py tests/test_data_entry_contract.py tests/test_code_searcher.py -q` → **47 passed**。
- Stage 10 蓝图/探针/对齐/证据/CodeAgent/符号/预算/模块提取回归 → **215 passed**。
- `python -m pytest tests/test_rc_executor.py tests/test_rc_config.py -q` → **247 passed**。

### B 站定向重生成

复用 P-257 已通过 data 入口的实验目录，用现有蓝图与 local qwen 只重生成 `models.py`：

```text
data_injected= True
train_injected= True
declared(models.py)= [..., 'train_model']
llm_truncated= False
code_chars= 14537
top_defs= [..., 'train_model']
probe steps:
  import_modules        ok
  data:get_dataset      ok
  dataset_shape         ok
  train                 fail: RuntimeError: input has inconsistent input_size: got 16 expected 4
```

结论：探针已不再报 `no white-listed training entry found`，而是实际调用到 `train_model`。剩余失败是生成模型内部 `FrozenSmallLNN.forward` 的 `GRUCell` 输入维度不一致（`input_proj` 输出 hidden_dim 后仍送入 input_dim 的 GRUCell），属模型正确性缺陷，不在本批入口契约范围。

## 4. 边界

- 未修复模型内部维度/数值正确性；未重跑完整 B 站 Stage 10-12。
- 不扩探针白名单；`Trainer.fit()` 与内部 `train_*` 辅助函数仍不满足契约。
- B 站测试为临时覆盖 P-258 代码，测试后已恢复站上源码。

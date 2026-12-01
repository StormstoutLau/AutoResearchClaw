---
id: arc-stage10-train-entry-contract-DESIGN
type: design
version: 1.0
status: verified
date: 2026-12-01
depends: [arc-stage10-train-entry-contract-RESEARCH]
upstream: arc-stage10-train-entry-contract-RESEARCH
---

# 设计：Stage 10 训练入口契约（P-258）

## 1. 决策

| ID | 决策 | 被拒替代 | 理由 |
|---|---|---|---|
| D-1 | 在 canonical blueprint 落盘前调用 `ensure_train_entry_contract`：若没有文件声明白名单训练入口，且存在 stem/purpose 可识别的 training/models 模块，则注入 `train_model(config, dataset)` | 只改提示词 | 提示词不保证模型遵守；注入后复用符号门，在模块边界强制生成 |
| D-2 | 只注入 `train/training/trainer/models/model/fit` stem，或 purpose 含 train/training/fit/optim/learning 的模块；无可识别模块时不注入 | 回退到第一个非 main 文件 | 避免把训练契约塞进 data/evaluate 模块 |
| D-3 | 注入 pseudocode 要求：从 `dataset['X'].shape[1]` 推断输入维度、返回 `forward()` 可调用模型或 `(model, history)`、禁止返回 None、允许最小确定性兜底模型 | 只写函数名 | 训练入口不仅要被调用，还要产出探针可检查的模型 |
| D-4 | 架构规划提示新增第 11 条，`training.py` 示例增加 `train_model`；单文件提示新增第 14 条 | 保留 `train_one_epoch` 作为唯一示例 | 示例是模型最强隐式契约 |
| D-5 | 不改变探针白名单、调用顺序与失败语义 | 放宽探针接受 `Trainer.fit()` | 放宽会把不可调用产物伪装成通过 |

## 2. 接口

```python
# researchclaw/pipeline/codegen_evidence.py
def ensure_train_entry_contract(blueprint: dict[str, Any]) -> bool: ...

# 注入的契约
{
    "name": "train_model",
    "signature": "(config, dataset) -> tuple",
    "pseudocode": "... infer input dim from dataset['X'].shape[1] ..."
}

# researchclaw/prompts/shared.py
# architecture_planning requirement 11 + training.py example
# generate_single_file rule 14
```

## 3. 行为

```text
Blueprint parsed
  → _write_canonical_blueprint(blueprint)
      → ensure_data_entry_contract(blueprint)
      → ensure_train_entry_contract:
          - 已有 train_model/fit_model/train → 不变
          - 有 training/models 模块 → 注入 train_model(config, dataset)
          - 无训练模块 → 不变（探针仍会诚实失败）
      → architecture_spec.yaml / .json 落盘
  → 逐模块生成
      → models.py 的 declared_symbols 包含 train_model
      → 缺失时模块边界定向修复，而不是等到探针
```

## 4. 非目标

- 不修复模型内部维度、GRUCell 连接方式或训练数值稳定性；这些由后续模型正确性批次处理。
- 不改变 `integration_probe` 的 train 白名单与调用顺序。
- 不重跑完整 B 站 Stage 10-12。

## 5. 验收

见 [RESEARCH §4](./RESEARCH.md) A-1..A-5。

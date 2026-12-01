---
id: arc-stage10-config-field-contract-DESIGN
type: design
version: 1.1
status: verified
date: 2026-12-02
depends: [arc-stage10-config-field-contract-RESEARCH]
upstream: arc-stage10-config-field-contract-RESEARCH
---

# 设计：Stage 10 配置字段契约（P-260）

## 1. 决策

| ID | 决策 | 被拒替代 | 理由 |
|---|---|---|---|
| D-1 | 单文件生成提示新增第 16 条：只访问 config.py 已声明字段，禁止假设 `config.data.input_dim`；维度从 `dataset['X'].shape[1]` 推断；禁止把 config 查询放进 `dataset.get(..., default)` | 给 `DataConfig` 增加 `input_dim` | 蓝图未声明该字段；补字段会掩盖生成假设，且维度应由数据决定 |
| D-2 | 训练入口注入 pseudocode 明确写“不要读 `config.data.input_dim`” | 只靠通用配置规则 | 训练函数是实际出错点，注入文本是最强信号 |
| D-3 | `repair_issues` 在 `train` 且错误含 `has no attribute 'input_dim'` 时追加定向说明：从 X 形状推断、缺数据用 1 或已声明字段、默认参数会立即求值 | 只附 traceback | 探针只有一次修复轮，必须给出可操作方向 |
| D-4 | 不改变配置 schema、不自动补字段、不 AST 改写 | 生成后自动加字段 | 自动补字段可能制造第二真值源 |
| D-5（v1.1 复审） | `repair_issues` 的配置字段提示同时覆盖 `data_entry` 与 `train`；`data_entry` 分支按 H-1 三分：配置字段错误 → 字段提示；缺入口哨兵 → 白名单文本；既有入口运行时异常 → 保留自身错误文本 | 提示保持 train-only；data 分支维持无条件白名单文本 | `_call_dataset` 会吞掉 `get_dataset` 内异常并以 `data_entry` 上报，投机字段查询最常发生在数据模块；无条件白名单文本会让模型去添加已存在的入口（P-243 H-1 同类缺陷） |

## 2. 接口

```python
# researchclaw/prompts/shared.py — generate_single_file rule 16
"16. CONFIG FIELD DISCIPLINE: ... never assume config.data.input_dim ..."

# researchclaw/pipeline/codegen_evidence.py — train pseudocode
"Do not read `config.data.input_dim`; only use fields declared in config.py."

# researchclaw/pipeline/integration_probe.py
elif result.failed_step == "train" and "has no attribute 'input_dim'" in result.error:
    issues += "\n\nConfig field mismatch: ..."
```

## 3. 行为

```text
models.py generation
  → prompt rule 16 + train pseudocode: no speculative config fields
  → input_dim = dataset['X'].shape[1], fallback 1

probe train failure with has no attribute 'input_dim'
  → repair_issues adds the config-field hint + traceback
  → one repair round targets models.py
```

## 4. 非目标

- 不增加 `DataConfig.input_dim` 或修改 config schema。
- 不修复 monitor 构造器、数值正确性或 `config.data.window_len` 等已声明/带 fallback 的字段。
- 不自动改写生成代码。

## 5. 验收

见 [RESEARCH §4](./RESEARCH.md) A-1..A-5。

## 6. 复审修订（v1.1）

- **Major-1**：P-260 v1.0 的配置字段提示只挂在 `train`；`get_dataset` 内同类投机查询经 `_call_dataset` 上报为 `data_entry`，且旧 data 分支无条件附加“缺入口”文本，指向修复错误方向。修订为 D-5：提示两步骤共用（`_config_field_hint`，正则 `has no attribute '(\w+)'` + 错误文本含 config 判定），data 分支按 H-1 三分。
- 依据：[integration_probe.py `_call_dataset`](../../researchclaw/pipeline/integration_probe.py#L272) 吞异常返回 `last_error`；[P-243 H-1 原则](../arc-stage10-probe-layers/RESEARCH.md)。

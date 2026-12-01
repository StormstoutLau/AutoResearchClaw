---
id: arc-stage10-recurrent-cell-contract-DESIGN
type: design
version: 1.0
status: verified
date: 2026-12-01
depends: [arc-stage10-recurrent-cell-contract-RESEARCH]
upstream: arc-stage10-recurrent-cell-contract-RESEARCH
---

# 设计：Stage 10 循环单元维度契约（P-259）

## 1. 决策

| ID | 决策 | 被拒替代 | 理由 |
|---|---|---|---|
| D-1 | 单文件生成提示新增第 15 条：`nn.GRUCell`/`nn.RNNCell`/`nn.LSTMCell` 的输入维度必须等于送入张量的最后一维；若先用 `Linear(input_dim, hidden_dim)` 投影，cell 用 `hidden_dim` 构造，或直接送原始特征 | 只依赖运行时探针 | 生成侧规则能避免大部分同类缺陷，成本最低 |
| D-2 | `repair_issues` 在 `train` 且错误含 `inconsistent input_size` 时追加定向说明：投影后用 `hidden_dim` 构造 cell，或送原始特征 | 只附 traceback | 探针只有一次修复轮，必须给出可操作方向 |
| D-3 | 定向提示仅匹配 `inconsistent input_size`，不影响“缺训练入口”或一般运行时错误文本 | 对所有 train 错误统一加提示 | 避免把模型引向错误修复 |
| D-4 | 不新增代码级 AST 重写或自动补丁 | 生成后自动改写 GRUCell | 规则+探针修复已足够；自动改写风险高于收益 |

## 2. 接口

```python
# researchclaw/prompts/shared.py — generate_single_file rule 15
"15. RECURRENT CELL DIMENSIONS: ... construct the cell with hidden_dim ..."

# researchclaw/pipeline/integration_probe.py
def repair_issues(result: ProbeResult, target: str) -> str:
    elif result.failed_step == "train" and "inconsistent input_size" in result.error:
        issues += "\n\nRecurrent cell input size mismatch. ..."
```

## 3. 行为

```text
models.py generation
  → prompt rule 15: projected features use hidden_dim for GRUCell
  → if the model still emits input_dim, probe fails at train

probe train failure with inconsistent input_size
  → repair_issues adds the GRUCell hidden_dim hint + traceback
  → one repair round targets models.py and fixes the cell size
```

## 4. 非目标

- 不修复 `DataConfig.input_dim` 缺字段、monitor 构造器签名或数值正确性。
- 不改变探针白名单与失败语义。
- 不自动改写生成代码。

## 5. 验收

见 [RESEARCH §4](./RESEARCH.md) A-1..A-5。

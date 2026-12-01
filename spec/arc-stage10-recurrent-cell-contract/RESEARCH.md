---
id: arc-stage10-recurrent-cell-contract-RESEARCH
type: design
version: 1.0
status: verified
date: 2026-12-01
depends: [arc-stage10-train-entry-contract-IMPLEMENTATION, arc-stage10-data-entry-contract-IMPLEMENTATION]
upstream: arc-stage10-train-entry-contract-IMPLEMENTATION
---

# 调研：Stage 10 循环单元维度契约（P-259）

## 1. 现状

| 事实 | 证据 |
|---|---|
| P-258 修复训练入口后，B 站 `train_model` 被实际调用，但内部 `FrozenSmallLNN.forward` 报 `input has inconsistent input_size: got 16 expected 4` | B 站 `/home/scott-lau/arc-p258-train-test/experiment` 探针输出 |
| 生成代码用 `nn.Linear(input_dim, hidden_dim)` 投影特征，随后把投影结果送入 `nn.GRUCell(input_dim, hidden_dim)` | 站上 `models.py` L54 与 L26-L31 |
| 投影后张量最后一维是 `hidden_dim`，而 GRUCell 期望 `input_dim`，二者不一致 | 同上；traceback 指向 `h_next = self.cell(u, h)` |
| 单文件生成提示没有循环单元输入维度约束 | [shared.py](../../researchclaw/prompts/shared.py#L1139-L1150) |
| 探针修复提示只附 traceback，没有指出应把 GRUCell 输入改为 `hidden_dim` | [integration_probe.py](../../researchclaw/pipeline/integration_probe.py#L96-L143) |

## 2. 关键事实

1. 这是生成模型的内部维度缺陷，不是入口缺失；P-258 已证明 `train_model` 存在且被探针调用。
2. 手工把 `nn.GRUCell(self.input_dim, self.hidden_dim)` 改为 `nn.GRUCell(self.hidden_dim, self.hidden_dim)` 后，探针 `train:train_model` 通过（9.98 s），下一失败为 monitor 构造器。
3. 新提示规则加入后，local qwen 重新生成的 `models.py` 已写出 `nn.GRUCell(self.hidden_dim, self.hidden_dim)`，证明提示层修复有效。
4. 探针的一次修复轮应获得可操作的维度提示，而不是只看到 traceback。
5. 该缺陷与 `DataConfig.input_dim` 缺失、monitor 构造器契约是不同问题，不应混在同一批修复。

## 3. 非目标

- 不修复 `DataConfig` 缺字段、monitor 构造器签名或后续数值正确性。
- 不改变探针白名单、失败层分类或 exit_class。
- 不重跑完整 B 站 Stage 10-12。

## 4. 验收

| ID | 判据 |
|---|---|
| A-1 | 单文件生成提示包含循环单元维度规则：投影后用 `hidden_dim` 构造 cell，或直接把原始特征送入 cell |
| A-2 | 探针修复提示在 `inconsistent input_size` 时包含 `GRUCell` 与 `hidden_dim` 的可操作说明，且不误加“缺训练入口”文本 |
| A-3 | 手工修正 GRUCell 维度后，探针 `train:train_model` 通过 |
| A-4 | 新提示下 local qwen 生成的 `FrozenSmallLNN` 使用 `hidden_dim` 构造 GRUCell |
| A-5 | 定向与 Stage 10/executor 回归全绿 |

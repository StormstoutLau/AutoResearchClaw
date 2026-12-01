---
id: arc-stage10-config-field-contract-RESEARCH
type: design
version: 1.1
status: verified
date: 2026-12-02
depends: [arc-stage10-recurrent-cell-contract-IMPLEMENTATION, arc-stage10-train-entry-contract-IMPLEMENTATION]
upstream: arc-stage10-recurrent-cell-contract-IMPLEMENTATION
---

# 调研：Stage 10 配置字段契约（P-260）

## 1. 现状

| 事实 | 证据 |
|---|---|
| P-259 新提示下生成的 `models.py` 修正了 GRUCell 维度，但 `train` 报 `AttributeError: 'DataConfig' object has no attribute 'input_dim'` | B 站 `/home/scott-lau/arc-p258-train-test/experiment` 探针输出 |
| 生成代码在 `dataset.get("X", np.zeros((0, int(config.data.input_dim))))` 的默认参数里读取 `config.data.input_dim` | 站上 `models.py` `_dataset_to_splits` |
| 默认参数会被立即求值，因此即使 `dataset['X']` 存在，缺失的配置字段仍会先抛异常 | Python 语义；traceback 指向 `_dataset_to_splits` |
| 生成的 `config.py` 只有 `DataConfig`/`ModelConfig`/`MonitorConfig`/`EvalConfig`/`Config`，没有 `input_dim` | 站上 `config.py` 第 13/46/61/78/85 行 |
| `train_model` 的兜底分支也写了 `int(config.data.input_dim)` | 站上 `models.py` `train_model` |
| 单文件生成提示此前没有“只使用 config.py 已声明字段”的约束 | [shared.py](../../researchclaw/prompts/shared.py#L1145-L1156) |
| P-260 v1.0 的 `input_dim` 修复提示只覆盖 `failed_step == "train"`；而同样的投机字段查询更常出现在 `get_dataset` 内部，异常经 `_call_dataset` 捕获后以 `data_entry` 步骤上报，此时旧分支无条件附加“缺入口”文本，违反 H-1 | [integration_probe.py](../../researchclaw/pipeline/integration_probe.py#L272)；[repair_issues](../../researchclaw/pipeline/integration_probe.py#L96) |

## 2. 关键事实

1. 根因不是配置缺字段应补齐，而是生成代码假设了一个蓝图从未声明的字段。
2. P-258/P-259 已要求从 `dataset['X'].shape[1]` 推断维度，但模型仍把 `config.data.input_dim` 用作 `dataset.get` 的默认值。
3. 正确的修复方向是禁止读取未声明字段，并在缺数据时使用 1 或已声明字段兜底；不是给 `DataConfig` 增加 `input_dim`。
4. B 站复测证明：加入配置字段规则后，`train_model` 改为 `input_dim = int(x.shape[1]) if x.size > 0 else 1`，`train:train_model` 通过（4.35 s）。
5. 下一失败是 monitor 构造器契约，与本批无关。

## 3. 非目标

- 不向 `DataConfig` 增加 `input_dim` 或任何新字段。
- 不修复 monitor 构造器 `(config)` 契约与数值正确性。
- 不改变探针白名单、失败层分类或 exit_class。

## 4. 验收

| ID | 判据 |
|---|---|
| A-1 | 单文件生成提示包含配置字段纪律：只访问 config.py 已声明字段，禁止假设 `config.data.input_dim` |
| A-2 | 训练入口注入 pseudocode 明确禁止读取 `config.data.input_dim`，要求从 `dataset['X'].shape[1]` 推断 |
| A-3 | 探针修复提示在 `has no attribute 'input_dim'` 时给出可操作说明，且不误伤缺训练入口/循环单元错误；`data_entry` 步骤的同类错误同样命中该提示，且运行时异常不得附加“缺入口”文本（H-1，v1.1 复审扩展） |
| A-4 | B 站新提示生成不再引用 `config.data.input_dim`，`train:train_model` 通过 |
| A-5 | 定向与 Stage 10/executor 回归全绿 |

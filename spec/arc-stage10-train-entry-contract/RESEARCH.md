---
id: arc-stage10-train-entry-contract-RESEARCH
type: design
version: 1.0
status: verified
date: 2026-12-01
depends: [arc-stage10-data-entry-contract-IMPLEMENTATION, arc-stage10-reliability-drills-IMPLEMENTATION]
upstream: arc-stage10-data-entry-contract-IMPLEMENTATION
---

# 调研：Stage 10 训练入口契约（P-258）

## 1. 现状

| 事实 | 证据 |
|---|---|
| 探针只接受模块级 `train_model` / `fit_model` / `train`，并按 `(config, dataset)` / `(dataset)` / `()` 调用 | [integration_probe.py](../../researchclaw/pipeline/integration_probe.py#L161)；[调用点](../../researchclaw/pipeline/integration_probe.py#L580-L620) |
| 探针要求返回值是 model 或 `(model, history)`，且 `model.forward()` 可调用 | 同上 L603-L610 |
| B 站生成的 `models.py` 只有 `train_frozen_model` / `train_adjoint_head`，没有白名单入口 | 站上 `stage-10/experiment/models.py` |
| 蓝图 `models.py` 声明类与内部训练辅助函数，未声明 `train_model` | 站上 `stage-10/architecture_spec.json` 第 230 行起 |
| P-257 修复 data 入口后，探针在 `train` 步骤失败：`no white-listed training entry found` | B 站 `/home/scott-lau/arc-p257-data-test` 定向重生成结果 |
| 架构规划提示的 `training.py` 示例只有 `train_one_epoch` / `evaluate`，没有 `train_model` | [shared.py](../../researchclaw/prompts/shared.py#L1017-L1040) |

## 2. 关键事实

1. 这是 data 入口之后的下一处确定性失败；data 入口已由 P-257 修复并实测通过 `data:get_dataset` 与 `dataset_shape`。
2. 根因与 data 同构：模型按类/内部辅助函数组织训练，探针按模块级函数调用；蓝图没有在生成前声明探针契约。
3. 训练入口还隐含形状契约：返回模型必须接受 `dataset['X']` 的特征维度；提示若不显式要求，模型容易把 `config` 中的维度硬编码。
4. 探针白名单只需保持 `train_model`/`fit_model`/`train`，不应为兼容类方法而放宽。
5. B 站 local qwen 已证明能生成 `train_model` 并让探针调用到它；剩余失败是模型内部 `GRUCell` 维度不一致，属独立缺陷。

## 3. 非目标

- 不修复 `FrozenSmallLNN.forward` 的内部维度不一致；本批只保证训练入口存在且可被探针调用。
- 不改变探针白名单、调用顺序、失败层分类或 exit_class。
- 不重跑完整 B 站 Stage 10-12。

## 4. 验收

| ID | 判据 |
|---|---|
| A-1 | 蓝图缺少训练入口且存在可识别 training/models 模块时，canonical blueprint 自动获得 `train_model(config, dataset)` 契约 |
| A-2 | 蓝图已有 `fit_model`/`train` 等白名单入口时不重复注入；无可识别训练模块时不向无关模块注入 |
| A-3 | 注入与提示均要求从 `dataset['X'].shape[1]` 推断输入维度，并返回 `forward()` 可调用的模型或 `(model, history)` |
| A-4 | B 站定向重生成能生成 `train_model`，探针不再报 `no white-listed training entry found` |
| A-5 | 定向与 Stage 10/executor 回归全绿 |

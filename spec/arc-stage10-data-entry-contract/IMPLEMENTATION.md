---
id: arc-stage10-data-entry-contract-IMPLEMENTATION
type: design
version: 1.0
status: verified
date: 2026-12-01
depends: [arc-stage10-data-entry-contract-DESIGN]
upstream: arc-stage10-data-entry-contract-DESIGN
---

# 实施：Stage 10 数据入口契约与 GitHub 检索降噪（P-257）

## 1. 交付

| 文件 | 内容 |
|---|---|
| `researchclaw/pipeline/codegen_evidence.py` | 新增 `ensure_data_entry_contract`：检测白名单数据入口；仅向可识别 data 模块注入 `get_dataset(config)` 契约 |
| `researchclaw/pipeline/code_agent.py` | canonical blueprint 落盘前调用注入；日志记录 `Probe data contract injected` |
| `researchclaw/prompts/shared.py` | 架构规划提示新增第 10 条与 `get_dataset` 示例；单文件提示新增第 13 条数据入口契约 |
| `researchclaw/agents/code_searcher/github_client.py` | `search_code` 无 token 直接返回 `[]`；401 响应提示设置 `GITHUB_TOKEN` |
| `researchclaw/agents/code_searcher/agent.py` | 无 token 时只记一条 info 并跳过 code search 循环 |
| `tests/test_data_entry_contract.py` | 7 例：注入、已声明不重复、purpose 匹配、无 data 模块不注入、幂等、canonical 落盘、提示词 |
| `tests/test_code_searcher.py` | 增 3 例：无 token 时 `search_code` 零 HTTP；401 提示 `GITHUB_TOKEN`；agent 跳过 code search |

## 2. 实现要点

- **白名单一致性**：`_DATA_ENTRY_PREFIXES`/`_DATA_ENTRY_SUFFIX` 与 [integration_probe.py](../../researchclaw/pipeline/integration_probe.py#L159-L161) 保持一致，避免两套契约漂移。
- **目标模块**：优先 stem 为 `data/dataset/datasets/feature/features/pipeline/data_pipeline`；其次 purpose 含 `data/dataset/preprocess/feature`；否则不注入。
- **注入内容**：`functions` 追加 `{name: get_dataset, signature: "(config) -> dict", pseudocode: ...}`，明确 `X` 2-D、`y_next`、可选 mask、禁止 `None` 与类方法替代。
- **触发点**：`_write_canonical_blueprint` 在 YAML/JSON 落盘前调用，覆盖初次解析、YAML 修复、超尺寸拆分三条路径；同一 blueprint 幂等。
- **符号门联动**：注入后 `declared_symbols` 立即包含 `get_dataset`，模块生成阶段缺失会触发定向修复，而不是等到 Stage 10 末尾探针。
- **GitHub 降噪**：agent 层先判 `has_token`，避免逐 query 调用；client 层兜底保证直接调用者也不会发出必然 401 的请求；401 分支给出可操作提示。
- **提示词**：保留「`get_dataloaders` 不等于契约」的负向说明，但 YAML 示例改为 `get_dataset(config)`，避免模型照抄错误模板。

## 3. 测试

- `python -m pytest tests/test_data_entry_contract.py tests/test_code_searcher.py -q` → **40 passed**。
- Stage 10 蓝图/探针/对齐/证据/CodeAgent/CodeSearcher/通用生成回归 → **184 passed**。
- 数据契约、生成预算、符号复核、证据门、模块提取、工作区卫生回归 → **108 passed**。
- `python -m pytest tests/test_rc_executor.py tests/test_rc_config.py -q` → **247 passed**。
- B 站定向重生成（非完整 Stage 10）：用现有 `architecture_spec.json` 与 local qwen 只重生成 `data.py`，11 322 chars、未截断；probe steps = `import_modules` ok → `data:get_dataset` ok → `dataset_shape` ok → `train` 失败（`no white-listed training entry found`）。数据入口已生效，下一契约是 `train`。

## 4. 边界

- 未重跑完整 B 站 Stage 10-12；只计划用现有 `architecture_spec.json` 验证注入、用本地/站上脚本验证无 token 跳过。
- 不扩探针白名单，不放宽 `data_entry` 硬失败；类方法或 `get_dataloaders` 仍不满足契约。
- 未配置 `GITHUB_TOKEN` 时 code search 直接跳过，因此不会产生检索收益；这是有意的确定性降级。
- main.py 是否实际调用 `get_dataset` 不在本批范围；本批只保证探针可调用数据入口。

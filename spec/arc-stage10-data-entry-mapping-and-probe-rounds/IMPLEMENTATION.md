---
id: arc-stage10-data-entry-mapping-and-probe-rounds-IMPLEMENTATION
type: design
version: 1.0
status: verified
date: 2026-12-05
depends: [arc-stage10-data-entry-mapping-and-probe-rounds-DESIGN]
upstream: arc-stage10-data-entry-mapping-and-probe-rounds-DESIGN
---

# 实施：数据入口返回类型与探针修复预算（P-293）

## 1. 交付

| 文件 | 内容 |
|---|---|
| `researchclaw/experiment/validator.py` | 新增 `validate_data_entry_return` 与映射类判定辅助；接入 `validate_code` 第 4 步 |
| `researchclaw/pipeline/stage_impls/_code_generation.py` | 新增 `PROBE_REPAIR_ROUNDS=2`、`_next_probe_repair_round`；探针修复改为有界循环；gate 记录 `repair_rounds` |
| `tests/test_rc_validator.py` | 新增 2 例：本地 dataclass 返回被拦截、映射协议/字典子类不误报 |
| `tests/test_stage10_probe_report.py` | 新增 2 例：第二轮预算、状态/来源门控 |
| `spec/arc-stage10-data-entry-mapping-and-probe-rounds/` | 本批四文档 |

## 2. 实现要点

- **D-293-1**：`validate_data_entry_return` 先构建本地类集合与「映射类」集合（继承 `dict/Mapping/...` 或具备 `__getitem__/__iter__/__len__`）；数据入口函数检查返回注解（Name/Attribute/字符串常量）与 `return X(...)` 构造，命中本地非映射类即报错。
- **D-293-2**：`_next_probe_repair_round` 统一判断预算、失败层、LLM 与目标是否在磁盘；循环每轮重新计算 issues 与上下文；未取到 block、编译失败即停止本轮，避免无效重试。
- **D-293-3**：gate `extra` 增加 `repair_rounds`，便于复盘。

## 3. 测试

| 套件 | 结果 |
|---|---|
| `tests/test_rc_validator.py` | 包含新增 2 例 |
| `tests/test_stage10_probe_report.py` | 包含新增 2 例 |
| `tests/test_integration_probe.py` / `test_probe_layers.py` / `test_entry_point_validation.py` | 67 passed |
| 定向合计 | **175 passed** |

## 4. 边界

- 静态检查只覆盖显式注解与直接 `return Class(...)`；通过变量间接构造的返回不在本批。
- 探针修复预算固定 2 轮，不做按模型/失败类型自适应。

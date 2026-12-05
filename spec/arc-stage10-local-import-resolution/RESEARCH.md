---
id: arc-stage10-local-import-resolution-RESEARCH
type: design
version: 1.0
status: verified
date: 2026-12-05
depends: []
upstream: null
---

# 调研：Stage 10 本地导入解析（P-296）

## 1. 现象

B 站 run `g7-baseline-p294`（2026-12-05）：

- 生成目录只有 `config.py`，其中定义 `Config`；
- `main.py:3`、`monitors_ext.py:8`、`training.py:7` 仍写 `from experiment_config import Config`；
- 探针 `import_modules` 失败：`monitors_ext: ModuleNotFoundError: No module named 'experiment_config'`；
- 17:50:30 的 `import smoke warning` 已看到同一错误，但仅告警；
- 两轮探针修复（P-293 上限 2）被用于 `data.py`、`evaluate.py`，最终预算耗尽。

## 2. 现有机制

| ID | 事实 | 证据 |
|---|---|---|
| F-1 | `_smoke_modules` 只在缺失模块本身是生成文件时判失败，否则仅 warning | [\_code_generation.py](../../researchclaw/pipeline/stage_impls/_code_generation.py#L469-L556) |
| F-2 | 导入解析检查（本批新增）与符号契约检查分离：前者查跨文件 import 指向，后者查蓝图导出 | [codegen_evidence.py](../../researchclaw/pipeline/codegen_evidence.py#L681-L730) |
| F-3 | 探针硬失败会按 `ProbeResult.files` 触发最多 2 轮修复（P-293） | [\_code_generation.py](../../researchclaw/pipeline/stage_impls/_code_generation.py#L3551-L3600) |

## 3. 缺口

| ID | 缺口 | 影响 |
|---|---|---|
| G-1 | 重命名模块后，旧 import 指向不存在的本地模块，静态阶段不报错 | 浪费探针修复预算，失败信息滞后 |
| G-2 | import smoke 对“本地模块改名”与“第三方缺包”不区分 | 改名的真实缺陷被降级为 warning |

## 4. 验收（调研层）

| ID | 判据 |
|---|---|
| A-1 | 失败链条有代码锚点与运行证据 |
| A-2 | 两个缺口都能映射到具体函数 |

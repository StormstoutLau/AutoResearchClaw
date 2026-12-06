---
id: arc-stage10-late-write-import-guard-RESEARCH
type: design
version: 1.0
status: verified
date: 2026-12-06
depends: []
upstream: null
---

# 调研：Stage 10 晚写路径导入守卫（P-297）

## 1. 现象

B 站 run `g7-baseline-p296-r2`（2026-12-06）：

- `EXIT=65`，5502.9s，失败信息 `Code smoke check failed: import failed: data.py import missing local module 'experiment_config' (delivered module is 'config.py')`；
- 13:04:40 深度质检对蓝图文件 `config.py` 给出改名建议（`config_config.py` / `experiment_config.py`），并被计为 critical；
- 13:13:55 修复回报提出新文件 `experiment_config.py`（被 `ignoring unknown file` 丢弃），同时把 `data.py` 改成 `from experiment_config import Config`；
- 13:14:05 import smoke 命中 P-296 的本地改名守卫，硬失败。

## 2. 现有机制

| ID | 事实 | 证据 |
|---|---|---|
| F-1 | `check_filename_collisions` 对任意同名文件给出改名指令，不区分蓝图声明文件 | [validator.py](../../researchclaw/experiment/validator.py#L1380-L1407) |
| F-2 | 深度修复提示词直接指示把 `config.py` 改名为 `experiment_config.py` 并更新所有 import | [\_code_generation.py](../../researchclaw/pipeline/stage_impls/_code_generation.py#L2712-L2714) |
| F-3 | 修复回报只接受已存在文件，新文件被丢弃；跨文件导入无法原子改名 | [\_code_generation.py](../../researchclaw/pipeline/stage_impls/_code_generation.py#L2724-L2726) |
| F-4 | `import_resolution_issues` 只在深度修复之前运行；修复合并后只复查深警告与符号契约 | [\_code_generation.py](../../researchclaw/pipeline/stage_impls/_code_generation.py#L2660-L2663) / [L2780-L2786](../../researchclaw/pipeline/stage_impls/_code_generation.py#L2780-L2786) |
| F-5 | `dataset_shape` 的 `must be a mapping` 失败只带 traceback，没有 mapping 契约提示 | [integration_probe.py](../../researchclaw/pipeline/integration_probe.py#L230-L316) |

## 3. 缺口

| ID | 缺口 | 影响 |
|---|---|---|
| G-1 | 对蓝图声明文件建议改名，且提示词要求“更新所有 import”，但管线无法接受新文件 | 产生只改一半的坏导入，直接毁掉本轮 |
| G-2 | 深度修复/入口修复/对齐重生成等晚写路径可引入陈旧 import，静态检查不再运行 | 只能等 smoke 硬失败，没有修复机会 |
| G-3 | 数据入口返回 dataclass 时，修复提示未说明必须返回 dict | 探针修复方向不明确（p296 首轮 dataset_shape 失败） |

## 4. 验收（调研层）

| ID | 判据 |
|---|---|
| A-1 | 失败链条有日志、代码锚点与生成代码证据 |
| A-2 | 三个缺口都能映射到具体函数与行号 |
| A-3 | 与 P-296 的既有守卫边界清晰：本批不改变第三方缺包语义 |

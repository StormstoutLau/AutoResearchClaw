---
id: arc-stage10-local-import-resolution-IMPLEMENTATION
type: design
version: 1.0
status: verified
date: 2026-12-05
depends: [arc-stage10-local-import-resolution-DESIGN]
upstream: arc-stage10-local-import-resolution-DESIGN
---

# 实施：Stage 10 本地导入解析（P-296）

## 1. 改动

| 文件 | 变更 |
|---|---|
| `researchclaw/pipeline/codegen_evidence.py` | 新增 `_top_level_exports`、`import_resolution_issues` |
| `researchclaw/pipeline/stage_impls/_code_generation.py` | 生成后修复循环接入 `[imports]` 问题；`_smoke_modules` 增加本地改名映射与引用文件点名 |
| `tests/test_import_resolution.py` | 新增 6 例：静态检查 4 例、smoke 2 例 |

## 2. 行为

- `main.py` 写 `from experiment_config import Config` 且仅存在 `config.py` → 生成阶段即报 `[imports]` 并进入修复。
- 若漏到 smoke 阶段 → `import failed: main.py import missing local module 'experiment_config' (delivered module is 'config.py')`，不再降级为 warning。
- `import definitely_not_installed_xyz` → 仍为 warning，与既有测试一致。

## 3. 验证

- 定向 9 passed（新增 6 + 既有 smoke 3）。
- 相关回归 99 passed。

## 4. 边界

- 不自动改写生成代码；不改变第三方依赖处理；不改探针判定。

---
id: arc-stage10-local-import-resolution-DESIGN
type: design
version: 1.0
status: verified
date: 2026-12-05
depends: [arc-stage10-local-import-resolution-RESEARCH]
upstream: arc-stage10-local-import-resolution-RESEARCH
---

# 设计：Stage 10 本地导入解析（P-296）

## 1. 决策

| ID | 决策 | 理由 |
|---|---|---|
| D-296-1 | 新增 `import_resolution_issues(files)`：`from X import Y` 中 X 不在生成文件、Y 在另一生成模块顶层定义时，报 `[imports]` 关键问题并给出 `from Z import Y` | 高精度：只有符号确实在本地存在才报，不误伤第三方 |
| D-296-2 | `_smoke_modules` 对缺失模块名做本地映射（`experiment_config` → `config` 等前缀/后缀/下划线规则）；命中时判失败并点名引用文件，第三方缺包仍为 warning | 保留现有第三方告警语义，只升级“改名残留”这一真实缺陷 |

## 2. 判定规则

- D-296-1 跳过：相对导入、`__future__`、标准库、`importlib.util.find_spec` 可解析的模块、`*` 导入、符号不在任何生成模块。
- D-296-2 本地映射：完全同名、`experiment_`/`arc_`/`project_` 前缀、`_<stem>` 后缀、`<stem>_` 前缀。
- 只报第一个可解析别名，避免同一 import 重复刷屏。

## 3. 接入点

1. 生成后修复循环：`critical_deep` 追加 `[imports]` 项，随现有 2 轮修复处理。
2. import smoke：在探针之前失败，目标文件即引用缺失模块的文件。

## 4. 非目标

- 不自动改写 import（保持“报错+修复”而非静默改语义）。
- 不改第三方依赖安装逻辑。

## 5. 验收

见 [CHECKLIST](./CHECKLIST.md)。

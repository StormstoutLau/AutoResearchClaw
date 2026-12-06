---
id: arc-stage10-dependency-evidence-DESIGN
type: design
version: 1.0
status: verified
date: 2026-12-07
depends: [arc-stage10-dependency-evidence-RESEARCH]
upstream: arc-stage10-dependency-evidence-RESEARCH
---

# 设计：离线依赖证据（P-309）

## 1. 决策

| ID | 决策 | 理由 |
|---|---|---|
| D-309-1 | 新模块 `researchclaw/agents/dependency_evidence.py` | 与 code_searcher 解耦，可独立测试 |
| D-309-2 | `_installed_modules()` 用 `importlib.metadata` + `top_level.txt`，`lru_cache` | 一次扫描，避免重复开销 |
| D-309-3 | `mentioned_packages(text)` 用词边界匹配已安装模块名，按提及顺序取前 4 个 | 只为本任务相关的包生成证据 |
| D-309-4 | `module_signatures(module)` 用 AST 读 `__init__`/`def`，单文件模块只读该文件，包最多 120 个文件 | 不 import，控制耗时 |
| D-309-5 | `build_dependency_evidence(text)` 渲染「包名 版本 — Summary」+ 签名列表，超预算截断 | 提示可控 |
| D-309-6 | 接入 CodeAgent 的 `pkg_hint`，输入为 topic + exp_plan | 生成前生效 |

## 2. 输出形态

```
## Installed dependency API reference (offline, authoritative)
### scipy 1.14.1 — Fundamental algorithms for scientific computing in Python
- scipy.optimize.minimize(fun, x0, args=..., method=...)
```

## 3. 边界

- 只覆盖「已安装」的包；未安装的包不会给出证据（生成时应失败而非猜测）。
- 元数据只有 Summary，不含完整文档；完整文档抓取属 A-6 的网络部分，延后。
- 不改变 code_searcher 的社区检索路径。

## 4. 验收

见 [CHECKLIST](./CHECKLIST.md)。

---
id: arc-stage10-static-gate-and-recovery-RESEARCH
type: design
version: 1.0
status: verified
date: 2026-12-07
depends: []
upstream: null
---

# 调研：标准静态门禁与缺失符号恢复（P-314）

## 1. 问题（p312 / p313 实测）

| ID | 问题 | 证据 |
|---|---|---|
| Q-1 | 子类未初始化基类属性，运行时才炸 | p312 探针 `AttributeError: 'FrechetAdjointChangePointMonitor' object has no attribute 'probes'` |
| Q-2 | 蓝图声明的模块级符号缺失，一次定向修复失败即拒绝整个模块 | p313 `main.py: declared contract still violated after repair (missing symbol CONDITION_REGISTRY)` → `ModuleExtractionError`，EXIT=75 |
| Q-3 | 蓝图两次截断（32768 → 65536），最终 46,431 字符 | p313 日志 `Blueprint truncated (finish_reason=length)` ×2，耗时约 18 分钟 |

Q-1 与 Q-2 都是「静态可判定、却等到运行时或直接放弃」的问题；Q-3 是提示词体积与预算策略问题。

## 2. 调研方法

### 2.1 使用的工具

| 工具 | 用途 | 查询 |
|------|------|------|
| B 站 run 日志 | 失败面取证 | `~/arc-runs/g7-baseline-p312/p312-stage10.log`、`g7-baseline-p313/p313-stage10.log` |
| 本仓代码检索 | 现有修复路径 | `code_agent._phase2_sequential_generate`、`codegen_evidence.file_contract_violations` |
| 依赖清单 | 标准工具可用性 | `pyproject.toml`、`~/arc-venv/bin/pip list` |

### 2.2 调研范围

- **时间范围**: 2026-12-07（p312/p313 两轮实测）
- **领域**: Stage 10 代码生成、静态契约、提示词预算
- **排除**: 探针修复链（P-311 已交付，本轮只做验证）

### 2.5 标准工具复用检查（立项前置）

| 问题域 | 候选标准工具 | 接入成本 | 许可 / 离线约束 | 判定 |
|--------|-------------|---------|----------------|------|
| 子类未调基类初始化、属性在 `__init__` 外定义 | pylint `W0231`、`W0201` | 低（`pip install pylint`，纯 Python） | GPL-2.0，仅作为外部进程调用、不链接；可离线 | **直接接入** |
| 未定义名、调用 arity 错误 | pylint `E0601`/`E0602`/`E0611`/`E1120`/`E1121`/`E1123` | 低 | 同上 | **直接接入** |
| 同上（备选） | pyright `reportMissingSuperCall` | 中 | MIT，但需要 Node 运行时，B 站与 CI 均无 | 排除 |
| 同上（备选） | ruff | 低 | MIT，但规则集不含 `W0231` | 排除 |
| 缺失符号的补齐 | 无（linter 只能报缺失，不能按蓝图补定义） | — | — | **自研** |
| 蓝图截断 | 无（提示词体积与预算策略，非工具问题） | — | — | **自研（精简重试）** |

- **自研理由**：`CONDITION_REGISTRY` 这类缺失只能由本框架的蓝图契约补齐，标准工具无法生成定义；蓝图截断属于提示词与预算策略，没有可接入的现成组件。
- **未采用工具的证据**：`~/arc-venv/bin/pip list | grep -Ei 'pylint|ruff|mypy|jedi|pyright'` 返回空（B 站当前无任何 linter），因此门禁必须在工具缺失时降级而非失败；`pyproject.toml` 新增 `lint = ["pylint>=3.0"]` 可选依赖，部署时安装。

## 3. 调研发现

1. 现有 `validate_code` 只覆盖语法/安全/导入/少量逻辑检查，不含子类初始化与未定义名；p312 的 `self.probes` 在生成阶段完全无感。
2. 定向修复只做「整文件重发」一轮，失败即 `ModuleExtractionError`；而缺失的往往只是几行模块级定义，整文件重发恰好是最容易失败的方式。
3. 蓝图截断后 ladder 逐级加预算（8192 → 32768 → 65536），最终得到 46k 字符的超大蓝图；下游契约漂移与体积正相关。
4. 仓库已有边界注册表守卫（`tests/boundary_registry.yaml`），任何新增 `subprocess` 调用都必须登记。

## 4. 综合分析

| 方案 | 评价 |
|---|---|
| 继续自研 AST 检查 | 违反「标准工具优先」，且覆盖不全 |
| 接入 pylint 作为修复源 | 复用成熟规则，误报只驱动修复、不阻断（category=`static` 不属于 CRITICAL 类） |
| 缺失符号再要一次整文件 | 已被 p313 证明无效 |
| 只补缺失定义（symbol-only） | 回答体量小、不会因文件大小截断，且可编译性可本地校验 |
| 蓝图完整分段生成 | 改动面大、风险高，本轮只做精简重试，完整分段留 P-315 |

## 5. 验收（调研层）

| ID | 判据 |
|---|---|
| R-1 | 每条问题有日志/代码锚点 |
| R-2 | 标准工具检查表覆盖全部三个问题域，并给出排除证据 |
| R-3 | 自研项写明「无标准工具可接入」的理由 |
| R-4 | 明确本轮不做的边界（完整蓝图分段、探针修复链） |

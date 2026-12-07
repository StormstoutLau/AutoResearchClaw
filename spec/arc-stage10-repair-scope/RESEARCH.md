---
id: arc-stage10-repair-scope-RESEARCH
type: design
version: 1.0
status: verified
date: 2026-12-07
depends: []
upstream: null
---

# 调研：硬校验修复的作用域与提示来源（P-316）

## 1. 问题（p314 实测）

| ID | 问题 | 证据 |
|---|---|---|
| Q-1 | 文件名正则漏掉行号，修复范围从 2 个文件膨胀到 7 个 | `[data.py:48]` / `[experiment_harness.py:60]` 不匹配 `\[([^\]]+\.py)\]`；日志显示 `Repair rejected config.py / data.py / evaluate.py / methods.py / models.py`，这些文件与 CRITICAL 无关 |
| Q-2 | 每轮对每个「受影响」文件发一次整文件请求 | [code_agent.py#L3361-L3376](../../researchclaw/pipeline/code_agent.py#L3361-L3376)，`max_tokens=16384`；本地模型 2–6 分钟/次 → 单轮约 28 分钟 |
| Q-3 | 修复提示重新解析原始 transport YAML，sanitize 失败日志误导 | 16:18 / 16:47 每轮出现一次 `Blueprint YAML parse error`，但原始版本解析成功；canonical 蓝图已在 `stage-10/architecture_spec.yaml` |
| Q-4 | 同类 UnboundLocal 在文件间迁移 | data.py → experiment_harness.py → training.py；确定性修复只在第一轮生效 |
| Q-5 | 整文件重写引入回归 | `main.py` 修复返回 `syntax_error: '(' was never closed (line 274)` 被拒，`__main__` 缺失持续 |

## 2. 调研方法

### 2.1 使用的工具

| 工具 | 用途 |
|------|------|
| B 站 run 日志 | `g7-baseline-p314/p314-stage10.log` 时间线与修复范围取证 |
| 本仓代码 | `_critical_files`、`_repair_critical_issues`、`_repair_files_individually`、`_parse_blueprint` |
| 生成文件 | `stage-10/agent_runs/attempt_001/training.py` 等 |

### 2.2 调研范围

- **时间范围**: 2026-12-07（p314 run）
- **领域**: 硬校验修复的调度、提示词与蓝图来源
- **排除**: 探针链、静态门禁（P-314）、蓝图分段（P-315）

### 2.5 标准工具复用检查（立项前置）

| 问题域 | 候选标准工具 | 接入成本 | 许可 / 离线约束 | 判定 |
|--------|-------------|---------|----------------|------|
| 问题检测（UnboundLocal / 未定义名） | pylint `E0601`、现有 `check_variable_scoping` | 零 | 已接入 | 直接复用 |
| 修复范围调度 / 停损 | 无（属编排策略） | — | — | **自研** |
| 蓝图读取 | PyYAML、`codegen_evidence.load_blueprint` | 零 | 已在依赖内 | 直接复用 |
| 提示词压缩 | LangChain `OutputFixingParser` 模式 | 已采用 | — | 保留 |

- **自研理由**：标准工具只负责「发现问题」，不负责「决定修哪些文件、修几轮、用哪份蓝图」；这些是本框架的阶段编排语义。
- **未采用工具的证据**：pylint 只能报 `used-before-assignment`，无法阻止 `_repair_critical_issues` 把无关文件加入修复集。

## 3. 调研发现

1. `_critical_files` 与 `_repair_critical_issues` 各写了一份正则，两处都漏 `:LINE`；P-304 曾为确定性修复加过「全量文件」兜底，说明该缺陷此前已被绕开而非修复。
2. 无文件名时扩到全量是合理的项目级兜底，但缺少上限；7 个文件 × 单文件请求 = 单轮 28 分钟，且重写无关文件会引入回归。
3. canonical 蓝图（34,670 字符）已在磁盘且可解析，但修复提示仍解析 48,230 字符的原始 YAML；sanitize 失败与 raw 成功各一次，日志只记录了失败。
4. `training.py` 的 `mask` 问题说明 `_conditional_scoping_risks` 只扫描函数体顶层语句，嵌套在 `with`/`try` 内的 if 可能漏检；本轮不改检测器，留作后续。

## 4. 综合分析

| 方案 | 评价 |
|---|---|
| 只修正则 | 解决主因，但无文件名时仍可能全量重写 |
| 正则 + 上限 + canonical 蓝图 | 单轮从 7 文件降到 1–3 个点名文件，提示词契约稳定 |
| 重写整个修复调度器 | 改动面过大，当前失败面不需要 |

## 5. 验收（调研层）

| ID | 判据 |
|---|---|
| R-1 | 每个问题有日志/代码锚点 |
| R-2 | 标准工具检查覆盖检测、调度与蓝图读取 |
| R-3 | 明确复用现有检测器与 `load_blueprint`，不新增依赖 |
| R-4 | 嵌套作用域检测、同类停损明确不在本轮范围 |

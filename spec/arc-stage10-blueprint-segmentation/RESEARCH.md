---
id: arc-stage10-blueprint-segmentation-RESEARCH
type: design
version: 1.0
status: verified
date: 2026-12-07
depends: []
upstream: null
---

# 调研：蓝图分段生成（P-315）

## 1. 问题

| ID | 问题 | 证据 |
|---|---|---|
| Q-1 | 蓝图反复被输出上限截断，ladder 一路升到 65536 | p313 日志 `Blueprint truncated (finish_reason=length)` ×2，最终 46,431 字符、耗时约 18 分钟 |
| Q-2 | 超大蓝图使下游契约漂移 | P-231 已记录 54 KB 蓝图在提示词摘要里只出现第一个模块；p313 随后出现 `CONDITION_REGISTRY` 契约缺失 |
| Q-3 | P-314 的精简重试只是缓解 | 精简重试本身仍可能被截断或被拒绝（文件数减少），没有结构性兜底 |

## 2. 调研方法

### 2.1 使用的工具

| 工具 | 用途 |
|------|------|
| B 站 run 日志 | `g7-baseline-p312`、`g7-baseline-p313` 的截断与耗时取证 |
| 本仓代码 | `code_agent._phase1_blueprint`、`_compact_blueprint_retry`、`_parse_blueprint` |
| 依赖清单 | `pyproject.toml`（yaml 已在用，无新增依赖） |

### 2.2 调研范围

- **时间范围**: 2026-12-07（p312/p313/p314 实测）
- **领域**: 蓝图规划、结构化输出、长文本分段
- **排除**: 模块级代码生成（P-238 的按文件拆分已覆盖）与探针链

### 2.5 标准工具复用检查（立项前置）

| 问题域 | 候选标准工具 | 接入成本 | 许可 / 离线约束 | 判定 |
|--------|-------------|---------|----------------|------|
| 结构化输出约束 | OpenAI Structured Outputs / JSON Schema | 中 | 依赖 provider 支持；本地端点未声明支持 | 排除 |
| 结构校验 + 重试 | Instructor / PydanticAI / LangChain `OutputFixingParser` | 低 | MIT/开源，可离线 | 部分复用（现有 `_repair_blueprint_yaml` 即 OutputFixingParser 模式） |
| 分段/层次化生成 | RepoAgent / RepoCoder 等研究方法 | 高 | 无即插即用库，需重写规划器 | 排除 |
| YAML 解析 | PyYAML | 零 | 已在依赖内 | 直接复用 |

- **自研理由**：Structured Outputs 与 Instructor 都只保证「单个对象符合 schema」，不改变对象体积，无法解决「对象本身超出输出上限」；分层生成没有可直接接入的库，且本框架的蓝图 schema 与契约门禁是定制的。
- **未采用工具的证据**：现有 `_repair_blueprint_yaml` 已经采用 OutputFixingParser 式一次修复，p313 仍失败；本地模型端点未开启 structured outputs。

## 3. 调研发现

1. 截断发生在「一次性输出完整蓝图」这一步，而不是解析或契约阶段；只要单次回答仍包含全部 pseudocode，体积问题就存在。
2. 蓝图可分两部分：**文件级骨架**（name/order/deps/purpose/max_lines，很小）与**文件级契约**（classes/functions/required_symbols，可逐文件生成）。
3. 下游契约只依赖 `files[].name/generation_order/dependencies/classes/functions/required_symbols`（`contract_registry._SYMBOL_KEYS`），因此分段合并只要保住这些键即可。
4. `generation_order` 与 `dependencies` 是全局一致性信息，必须由骨架唯一拥有，细节调用不得改写。

## 4. 综合分析

| 方案 | 评价 |
|---|---|
| 继续提高 ladder 上限 | 已到 65536 仍截断，且单次延迟极高 |
| 只保留 P-314 精简重试 | 仍是单次大输出，无法保证成功 |
| 骨架 + 按文件契约（本批） | 单次回答恒定很小，可并行化，失败可局部降级 |
| 完全重写为 JSON Schema + 流式 | 改动面大、依赖 provider 能力，留待后续 |

## 5. 验收（调研层）

| ID | 判据 |
|---|---|
| R-1 | 每个问题有日志/代码锚点 |
| R-2 | 标准工具检查覆盖结构化输出与分段生成，并给出排除证据 |
| R-3 | 明确复用 PyYAML 与现有解析器，不新增依赖 |
| R-4 | 明确本轮不做 provider 级 structured outputs |

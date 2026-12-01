---
id: arc-stage10-data-entry-contract-RESEARCH
type: design
version: 1.0
status: verified
date: 2026-12-01
depends: [arc-stage10-reliability-drills-IMPLEMENTATION, arc-stage10-grant-metric-residual-IMPLEMENTATION]
upstream: arc-stage10-reliability-drills-IMPLEMENTATION
---

# 调研：Stage 10 数据入口契约与 GitHub 检索降噪（P-257）

## 1. 现状

| 事实 | 证据 |
|---|---|
| B 站 local qwen 生成的 `data.py` 只有 `FinancialRegimeDataset.build()` 与 `make_windows`，没有模块级 `get_dataset`/`load_dataset`/`make_dataset`/`build_dataset` | 站上 `/home/scott-lau/arc-runs/g7-baseline/stage-10/experiment/data.py` |
| 蓝图 `data.py` 只声明 `RegimeShiftGroundTruth` / `FinancialRegimeDataset` 类与 `make_windows`，未声明数据入口函数 | 站上 `stage-10/architecture_spec.json` 第 155-233 行 |
| integration probe 在 6827.8 s 后硬失败：`layer=hard_fail`、`code=data_entry`、`error="no white-listed data entry found"` | 站上 `stage-10/integration_probe.json`；`p254-stage10.log` 第 242-244 行 |
| 探针白名单仅接受 `get_/load_/make_/build_` 前缀且 `dataset` 后缀的模块级函数 | [integration_probe.py](../../researchclaw/pipeline/integration_probe.py#L159-L161) |
| 架构规划提示的 `data.py` 示例是 `get_dataloaders`，与探针契约不一致 | [shared.py](../../researchclaw/prompts/shared.py#L961-L979) |
| GitHub code search 无 `GITHUB_TOKEN` 时逐查询返回 401，同一 Stage 10 出现 3 条 WARNING | `p254-stage10.log` 第 13-15 行；[github_client.py](../../researchclaw/agents/code_searcher/github_client.py#L204) |
| 代码搜索 agent 对每个 query 都调用 `search_code`，无 token 前置判断 | [agent.py](../../researchclaw/agents/code_searcher/agent.py#L189-L196) |

## 2. 关键事实

1. 这不是探针误报：生成代码确实没有可调用入口；alignment 门也已记录 `core_data_missing`（`p254-stage10.log` 第 238 行）。
2. 根因在规划提示与蓝图结构：模型按类组织数据加载，探针按函数调用；两者契约没有在生成前对齐。
3. 探针失败发生在 Stage 10 末尾（约 114 分钟），模块级符号门本可在 `data.py` 生成后分钟级拦截。
4. `GitHubClient` 已支持 `GITHUB_TOKEN` 环境变量；问题是无 token 时仍发起已知会 401 的 code search 请求。
5. GitHub code search 自 2023 起要求认证；仓库搜索在无 token 时仍可用（B 站本次仓库搜索未 401）。

## 3. 非目标

- 不扩展探针白名单去接受类方法或 `get_dataloaders`；契约保持单一。
- 不改变 `integration_probe` 的失败语义、层分类或 exit_class。
- 不新增 GitHub token 配置字段；继续使用 `GITHUB_TOKEN` 环境变量。
- 不在本批重跑完整 B 站 Stage 10-12（约 2 小时）；只用现有产物验证注入与跳过行为。

## 4. 验收

| ID | 判据 |
|---|---|
| A-1 | 蓝图缺少白名单数据入口且存在可识别 data 模块时，canonical blueprint 自动获得模块级 `get_dataset(config)` 契约 |
| A-2 | 蓝图已声明 `load_dataset` 等白名单入口时不重复注入；无可识别 data 模块时不向无关模块注入 |
| A-3 | 架构规划提示与单文件生成提示均显式要求 `get_dataset(config)` 与 `X`/`y_next` 返回结构 |
| A-4 | 无 `GITHUB_TOKEN` 时 `GitHubClient.search_code` 不发起 HTTP 请求，agent 只记录一条跳过信息 |
| A-5 | 401 响应有可操作的 `GITHUB_TOKEN` 提示，不再出现裸状态码 WARNING |
| A-6 | 定向与 Stage 10/executor 回归全绿，既有符号门/探针测试不回归 |

---
id: arc-import-check-annotated-exports-RESEARCH
type: design
version: 1.0
status: verified
date: 2026-12-07
depends: []
upstream: null
---

# 调研：跨文件导入校验的注解赋值误报（P-320）

## 1. 问题（p318 实测）

| ID | 问题 | 证据 |
|---|---|---|
| Q-1 | `main.py` 从 `config.py` 导入 `CONDITIONS`，被硬校验判为未定义 | p318 日志 21:01:34、21:06:04、21:10:05 三次 `CRITICAL: [main.py] ImportError: 'CONDITIONS' not defined in 'config.py' — will crash` |
| Q-2 | `config.py` 实际定义了 `CONDITIONS` | `stage-10/agent_sandbox/_project_1/config.py:69` 为 `CONDITIONS: Dict[str, Dict] = {...}` |
| Q-3 | 修复轮无法消除该告警，最终预算停止 | 21:10:05 `Repair budget stop (no_progress)`；期间出现 `Repair response truncated` 与 `protocol_violation` |
| Q-4 | 导出名收集漏掉注解赋值与异步函数 | [code_agent.py](../../researchclaw/pipeline/code_agent.py#L2829-L2839) 仅处理 `ClassDef`/`FunctionDef`/`Assign` |

## 2. 调研方法

### 2.1 使用的工具

| 工具 | 用途 |
|------|------|
| B 站 run 日志与产物 | 定位告警文本、次数与最终处置 |
| 标准库 `ast` | 复核 `AnnAssign` 与模块级绑定语义 |
| 本仓 `_hard_validate` | 跨文件导入一致性检查 |

### 2.2 调研范围

- **时间范围**: 2026-12-07（p318 run）
- **领域**: Stage 10 生成后硬校验的跨文件导入检查
- **排除**: 修复提示词的协议层（`protocol_violation` 已有独立处理）、真正的缺失符号

### 2.5 标准工具复用检查（立项前置）

| 问题域 | 候选标准工具 | 接入成本 | 许可 / 离线约束 | 判定 |
|--------|-------------|---------|----------------|------|
| 模块导出名收集 | `ast`（标准库） | 零 | 离线 | 直接复用 |
| 导入可解析性 | pylint `E0401`/`E0602` | 低 | 已接入静态门禁，但只对单文件/已安装包 | 不覆盖本地跨文件符号 |
| 真实导入执行 | `importlib` 执行目标模块 | 中 | 需构造依赖环境，生成代码可能执行副作用 | 不采用 |
| 注解赋值绑定判定 | Python 语义（`X: T = v` 绑定，`X: T` 不绑定） | 零 | 语言规范 | 直接复用 |

- **自研理由**：本检查是“源码级跨文件符号一致性”，不执行生成代码；pylint 无法在不导入的情况下确认本地模块属性。
- **未采用工具的证据**：p318 中 pylint 静态门禁未报该项；`_hard_validate` 是唯一产生该告警的路径。

## 3. 调研发现

1. `CONDITIONS: Dict[str, Dict] = {...}` 的 AST 节点是 `AnnAssign`，当前导出集合不收录。
2. 只写 `X: T`（无值）在模块级不产生绑定，不能算导出；修复时必须区分 `value is None`。
3. `async def` 同样是模块级绑定，当前也被漏收，会产生同类误报。
4. 误报的代价不是“多一条警告”：它触发定向修复轮，三轮回合被截断/协议拒绝后以 `no_progress` 停止，浪费预算并污染诊断。
5. 用最小 AST 分支修复即可，不需要引入新依赖或执行生成代码。

## 4. 综合分析

| 方案 | 评价 |
|---|---|
| 忽略该告警 | 误报仍消耗修复预算，且掩盖真正的缺失符号 |
| 让模型改 `main.py` 的导入 | 语义错误：定义在 `config.py`，改导入只会制造新问题 |
| 补全导出名收集（本批） | 与 Python 绑定语义一致，改动局部、可单测 |
| 改为执行 `importlib` 校验 | 需要依赖环境与副作用隔离，成本远高于本批 |

## 5. 验收（调研层）

| ID | 判据 |
|---|---|
| R-1 | 四个问题均有日志/代码锚点 |
| R-2 | §2.5 覆盖 ast、pylint、importlib 三类候选 |
| R-3 | 明确注解无值不算导出 |
| R-4 | 不改修复提示词与 Stage 10 调度 |

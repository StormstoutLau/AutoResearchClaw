---
id: arc-entrypoint-recovery-RESEARCH
type: design
version: 1.0
status: verified
date: 2026-12-07
depends: []
upstream: null
---

# 调研：入口生成恢复路径（P-321）

## 1. 问题（p318 实测，EXIT=65）

| ID | 问题 | 证据 |
|---|---|---|
| Q-1 | 内存中的 `main.py` 与磁盘不一致：修复面向内存版（缺 guard/METRIC_DEF），磁盘版已有 guard 与 METRIC_DEF | p318 日志 21:31:28、21:57:25 报 `missing __main__ block; never prints METRIC_DEF`；`stage-10/agent_sandbox/_project_1/main.py` 337 行，含 `def main()`（L240）与尾部 guard |
| Q-2 | 退出门先信内存、磁盘仅作空值兜底 | [\_code_generation.py](../../researchclaw/pipeline/stage_impls/_code_generation.py#L4584-L4594) 原实现 `files.get("main.py")` 优先；其下方 P-202 注释却声明“磁盘才是 Stage 12 执行的文件” |
| Q-3 | 磁盘版本的真正违规是两个静默异常处理器 | 磁盘 `main.py` L236 `silent_fallback_return`、L331 `silent_except_pass`（`entrypoint_issues` 复核） |
| Q-4 | 入口重生成两次都以 `invalid syntax (line 1)` 被拒 | 日志 22:03:35、22:10:19；原始回复未持久化。`_strip_leading_filename_line` 只剥离裸 `main.py`，不剥离 `main.py:` 变体 |
| Q-5 | 入口生成首轮不知道当前文件哪里违规 | [\_code_generation.py](../../researchclaw/pipeline/stage_impls/_code_generation.py#L978-L982) 原 `issues=None`，只在被拒后才带上问题 |

## 2. 调研方法

### 2.1 使用的工具

| 工具 | 用途 |
|------|------|
| B 站 run 日志与产物 | 定位入口修复时间线、退出码与磁盘文件状态 |
| `entrypoint_issues` / `metric_scan` | 复核磁盘 `main.py` 的真实违规 |
| 本仓 `_ensure_entrypoint` / `_generate_entrypoint` | 跟踪内存与磁盘的分叉路径 |

### 2.2 调研范围

- **时间范围**: 2026-12-07（p318 run）
- **领域**: Stage 10 入口修复与退出门
- **排除**: 模块生成、消融修复、探针修复

### 2.5 标准工具复用检查（立项前置）

| 问题域 | 候选标准工具 | 接入成本 | 许可 / 离线约束 | 判定 |
|--------|-------------|---------|----------------|------|
| 静默处理器检测 | `metric_scan.scan_source`（本框架，基于 `ast`） | 零 | 已有 | 直接复用 |
| 处理器定位与改写 | `ast` 行号/列号 | 低 | 标准库 | 直接复用 |
| 文件名标记剥离 | 既有 `_strip_leading_filename_line` | 零 | 已有 | 扩展变体 |
| 入口契约判定 | `entrypoint_issues` | 零 | 已有 | 直接复用 |
| 执行期真相 | `experiment/main.py` 磁盘文件 | 零 | 已有 | 直接复用 |

- **自研理由**：没有标准工具能在不执行生成代码的前提下，把“静默处理器”确定性地改写为可审计形式；`ast` + `metric_scan` 已提供最小充分信息。
- **未采用工具的证据**：pylint 不检查“异常处理器静默吞掉指标失败”；`importlib` 执行生成代码会引入依赖与副作用。

## 3. 调研发现

1. 入口契约的“执行真相”是 `experiment/main.py`；内存 `files` 可能因 Review/修复合并不写盘而与磁盘分叉。
2. p318 的磁盘 `main.py` 已有 guard 与 METRIC_DEF，只差两个静默处理器；但修复始终面向内存版，等于修错了对象。
3. 静默处理器的修复是确定性的：在其单语句 body 中插入一条 `WARN:` 输出即可让 `metric_scan` 不再判 fail，控制流与返回语义不变。
4. `main.py:`、`filename: main.py` 等前导标记变体不会被现有剥离器处理，足以制造 `invalid syntax (line 1)`；由于原始回复未落盘，先修正变体并在拒收时记录首行，供下一次取证。
5. 首轮生成提示不携带当前文件的违规列表，模型无法针对性修复。

## 4. 综合分析

| 方案 | 评价 |
|---|---|
| 只改退出门为磁盘优先 | 能暴露真实问题，但不会自动修复静默处理器 |
| 只加静默处理器改写 | 修复仍面向内存版，可能覆盖磁盘上更完整的文件 |
| 磁盘对账 + 静默处理器改写 + 首轮问题注入 + 标记剥离（本批） | 对应 Q-1..Q-5 各自的失败面，全部可单测 |
| 完全改为磁盘单一真值 | 需重构写入时序，风险高于本批 |

## 5. 验收（调研层）

| ID | 判据 |
|---|---|
| R-1 | 五个问题均有日志/代码/产物锚点 |
| R-2 | §2.5 覆盖 ast、metric_scan、既有剥离器与执行真相 |
| R-3 | 静默处理器改写只增加 WARN，不改变返回/控制流 |
| R-4 | 未持久化的原始回复明确标注为假设边界 |

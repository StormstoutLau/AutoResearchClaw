---
id: arc-probe-monitor-construction-RESEARCH
type: design
version: 1.0
status: verified
date: 2026-12-08
depends: []
upstream: null
---

# 调研：探针 monitor 构造与调参签名（P-323）

## 1. 问题（p321 实测，EXIT=65）

| ID | 问题 | 证据 |
|---|---|---|
| Q-1 | 探针在构造 `HierarchicalTauFrechetMonitor` 时把配置对象传进了 `window` | `TypeError: int() argument must be ... not '_ProbeConfig'`；`methods.py` 签名为 `__init__(self, window=None, w=None, tau=0.1, levels=3, bins=32, **kwargs)` |
| Q-2 | 参数名映射覆盖不到调参型构造器 | 生成探针脚本的 `_construct_monitor` 只按参数名匹配 config/model/data（[\_code_generation 探针模板](../../researchclaw/pipeline/integration_probe.py#L730-L740)） |
| Q-3 | 位置回退 `(config, model, dataset)` 被 `sig.bind` 接受，运行期才炸 | 签名 `(window, w, tau, ...)` 可接受 3 个位置参数；`cls(config, ...)` 在 `int(window)` 处抛 TypeError（[模板](../../researchclaw/pipeline/integration_probe.py#L766-L787)） |
| Q-4 | 3 轮探针修复未能消除，最终 `probe_contract` 失败 | p321 日志 00:09–00:27 三轮 probe repair，最终 `probe repair budget exhausted after 3 round(s)` |

## 2. 调研方法

### 2.1 使用的工具

| 工具 | 用途 |
|------|------|
| p321 日志与 `integration_probe.json` | 定位失败步骤、异常与修复轮次 |
| 生成项目 `methods.py` | 复核 monitor 构造签名 |
| `inspect.signature` | 复核探针的参数绑定行为 |
| 本仓 `PROBE_SCRIPT` 模板 | 定位 `_construct_monitor` 实现 |

### 2.2 调研范围

- **时间范围**: 2026-12-08（p321 run）
- **领域**: Stage 10 集成探针的 monitor 实例化
- **排除**: monitor 算法正确性、score/threshold 语义、探针修复提示词

### 2.5 标准工具复用检查（立项前置）

| 问题域 | 候选标准工具 | 接入成本 | 许可 / 离线约束 | 判定 |
|--------|-------------|---------|----------------|------|
| 构造签名解析 | `inspect.signature` | 零 | 标准库 | 直接复用 |
| 参数名映射 | 模板既有 config/model/data 匹配 | 零 | 已有 | 扩展 |
| 无参构造探测 | `sig.bind()` + `cls()` | 零 | 标准库 | 直接复用 |
| 语义实例化 | 无标准实现 | — | — | **自研**（参数映射） |

- **自研理由**：标准库只能描述签名，无法判断“哪个参数应接收 config”；映射规则必须由探针维护。
- **未采用工具的证据**：`sig.bind` 只保证参数数量/类型形态匹配，无法发现 `int(window)` 这类运行期语义错误。

## 3. 调研发现

1. 调参型构造器（`window`/`tau`/`levels`/`bins`）没有任何 config/model/dataset 参数，正确用法是无参构造或关键字传调参值。
2. 现有位置回退对“参数名不匹配但位置数量足够”的签名过于激进，会把 config 塞进第一个调参槽位。
3. `sig.bind` 成功不代表调用成功；需要在 `cls(*args)` 外捕获 TypeError 并尝试下一个候选。
4. 若所有候选都失败，应抛出 `_ConstructorMismatch` 并携带最后一次 TypeError，便于探针报告与修复定位。
5. 模板测试不能直接 import `_construct_monitor`（它位于 `PROBE_SCRIPT` 字符串内），需执行模板命名空间后测试。

## 4. 综合分析

| 方案 | 评价 |
|---|---|
| 把 config 注入 `window` 等调参参数 | 语义错误，必然 `int()` 失败 |
| 仅捕获 TypeError 后继续 | 能降级为构造失败，但调参型 monitor 仍不可用 |
| 无参构造优先 + 捕获运行期 TypeError（本批） | 覆盖调参型签名，且失败信息可行动 |
| 要求生成器统一 monitor 签名 | 模型不可控，且会引入新的契约面 |

## 5. 验收（调研层）

| ID | 判据 |
|---|---|
| R-1 | 四个问题均有日志/代码锚点 |
| R-2 | §2.5 覆盖 inspect、既有映射与自研边界 |
| R-3 | 明确无参构造的正确性与适用条件 |
| R-4 | 不改变 monitor 的 score/契约判定 |

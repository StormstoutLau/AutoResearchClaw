---
id: arc-stage10-deterministic-fix-targets-RESEARCH
type: design
version: 1.0
status: verified
date: 2026-12-06
depends: []
upstream: null
---

# 调研：M1 确定性修复目标文件丢失（P-304）

## 1. 现象（p303，2026-12-06 23:46）

- Phase 2.5 报出 4 个 CRITICAL，全部在 `models.py`：`[models.py:26]`、`[models.py:72]`、`[models.py:74]`、`[models.py:123]`，均为「变量只在 if 分支赋值、分支外使用」。
- 日志下一行直接是 `Targeted repair for critical issues`，没有任何 `Deterministic repair applied` 记录。
- 结果：P-303 的 M1（确定性修复前置）在真实运行中等于未上线。

## 2. 根因

| ID | 事实 | 证据 |
|---|---|---|
| F-1 | `_apply_deterministic_fixes` 用 `_critical_files(critical)` 取目标文件 | [code_agent.py](../../researchclaw/pipeline/code_agent.py#L2176-L2196) |
| F-2 | `_critical_files` 的正则只匹配 `[file.py]`，不匹配 `[file.py:26]` | [code_agent.py](../../researchclaw/pipeline/code_agent.py#L2196-L2205) |
| F-3 | 变量作用域检查的行格式带行号 `[fname:lineno]` | [validator.py](../../researchclaw/experiment/validator.py#L1094-L1101) |
| F-4 | `_repair_critical_issues` 有「取不到文件就回退全部 .py」的兜底，M1 没有复制 | [code_agent.py](../../researchclaw/pipeline/code_agent.py#L2384-L2392) |

## 3. 缺口

| ID | 缺口 | 后果 |
|---|---|---|
| G-1 | 解析失败时目标集合为空，修复器空转 | 确定性修复被跳过，模型继续手工修 |
| G-2 | 无带行号 issue 的测试覆盖 | 单元测试用 `[m.py]` 通过，真实格式未被覆盖 |

## 4. 定位

S1 缺陷型：现象、根因、修复点均可在本机复现与验证；不引入外部依赖，不改变契约语义。

## 5. 验收（调研层）

| ID | 判据 |
|---|---|
| A-1 | p303 日志可证明 4 个 CRITICAL 与缺失的确定性修复 |
| A-2 | 正则与行格式的错配可用代码行号直接核对 |
| A-3 | 修复只影响目标选择，不改变修复器本身 |

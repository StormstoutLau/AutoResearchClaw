---
id: arc-stage10-filename-echo-compile-gate-RESEARCH
type: design
version: 1.0
status: verified
date: 2026-12-03
depends: [arc-stage10-ablation-repair-guard-IMPLEMENTATION]
upstream: arc-stage10-ablation-repair-guard-IMPLEMENTATION
---

# 调研：Stage 10 文件名回显与 compile 校验缺口（P-268）

## 1. 现场事实（B 站 b17）

| 事实 | 证据 |
|---|---|
| b17（attempt 21）Stage 10 耗时 9,441s 后失败，`exit_class=hard_contract` | 站上 `stage-10/stage_health.json`、`attempts/stage-10/attempt-21.json` |
| 失败门为 smoke：`adjoint_monitors.py: from __future__ imports must occur at the beginning of the file (line 18)` | 站上 `stage-10/gate_report.json` |
| `experiment/adjoint_monitors.py` 第 1 行是裸的 `adjoint_monitors.py`，docstring 后才到 `from __future__` | 站上 `sed -n '1,25p' experiment/adjoint_monitors.py` |
| 15:06:17 定向修复已准确命中该错误（`Targeted repair: adjoint_monitors.py:18`） | 站上 `b17-stage10-12-p267.log` |
| 16:00 / 16:28 的后续修复分别 `not_returned` / `no_change` 被拒，16:45 的重写又写回带首行文件名的版本 | 同上 |
| 16:57:30 P-267 防护生效：`Ablation repair produced no usable file (truncated=True) — keeping the previous files` | 同上 |

## 2. 代码根因

| 事实 | 证据 |
|---|---|
| `ast.parse` 接受“首行文件名 + 错位 `__future__`”，只有 `compile()` 拒绝（本地实测：`ast_ok` 后 `SyntaxError`） | 本地 `python -c` 实测 |
| `_extract_single_file_code` 直接返回代码块内容，不剥离模型回显的文件名行 | [code_agent.py](../../researchclaw/pipeline/code_agent.py#L1857) |
| `_extract_multi_file_blocks` 同样保留块内首行；修复路径因此可写入该版本 | [\_helpers.py](../../researchclaw/pipeline/_helpers.py#L690) |
| 硬校验 `validate_syntax` 只用 `ast.parse`，`_is_parseable` / `_valid_single_file` 亦然 | [validator.py](../../researchclaw/experiment/validator.py#L314)、[\_code_generation.py](../../researchclaw/pipeline/stage_impls/_code_generation.py#L159) |
| 模块生成后没有 `compile()` 边界检查，错误只能等到阶段末 smoke 门暴露 | [code_agent.py](../../researchclaw/pipeline/code_agent.py#L1746) |

## 3. 影响

1. 一个首行回显把失败推迟约 2.5 小时，并消耗多轮修复调用。
2. 该错误可出现在生成、单文件修复、多文件修复任一入口。
3. P-265 仍未进入 probe，无法验证 monitor 构造修复。

## 4. 结论

在提取层剥离“仅命名当前文件”的首行；在语法校验层用 `compile()` 补充 `ast.parse`；并在模块生成边界提前 compile，失败即停，避免把错误留到阶段末。

## 5. 非目标

- 不修改生成/修复提示词与模型调用预算。
- 不放宽 `main.py` 入口契约与符号契约。
- 不在本批重跑完整 Stage 10-12。

## 6. 验收

| ID | 判据 |
|---|---|
| A-1 | 首行裸文件名 / `# filename:` / `filename:` 回显被剥离 |
| A-2 | 真实代码首行不受影响 |
| A-3 | `ast.parse` 通过但 `compile()` 失败的代码被语法校验判红 |
| A-4 | 模块生成边界 compile 失败即抛 `ModuleExtractionError(syntax_error)` |
| A-5 | 单文件/多文件修复不再接受含错位 `__future__` 的回复 |
| A-6 | 定向与相关回归全绿 |

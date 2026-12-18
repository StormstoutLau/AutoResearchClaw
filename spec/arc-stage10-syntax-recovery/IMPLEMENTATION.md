---
id: arc-stage10-syntax-recovery-IMPLEMENTATION
type: design
version: 1.2
status: verified
date: 2026-12-17
depends: [arc-stage10-syntax-recovery-DESIGN, arc-stage10-syntax-recovery-RESEARCH]
upstream: arc-stage10-syntax-recovery-DESIGN
---

# 实施：生成期语法故障恢复（P-A：S-2 确定性上移 + S-1 回灌修复 + S-3 提示规则；P-B：S-4 异常重试 + S-5 诊断）

> **Feature**: arc-stage10-syntax-recovery（P-386 T1 实施 P-A；P-387 T1 实施 P-B）
> **创建日期**: 2026-12-17
> **状态**: verified（P-A：S-1/S-2/S-3；P-B：S-4/S-5；C 站 P-C 待做）
> **修订**: v1.1（2026-12-17，异构复核修复 R-1/R-2/R-3：非 future 行比对改按 AST 行号集合；`SYNTAX_REPAIR_ROUNDS` 按计数循环；移除不可达递归幂等自检；测试 21→23 例）；v1.2（2026-12-17，P-387 实施 P-B：S-4/S-5 落地，新增 §7）
> **Spec 步骤**: Step 5-6 / Step 9
> **基于设计**: [DESIGN.md](./DESIGN.md) §3.1-§3.3、§4、§9
> **基于调研**: [RESEARCH.md](./RESEARCH.md) §3.1、§5

---

## 1. 实施概述

P-386（T1）实施 P-385 设计的 **P-A**：在 Stage 10 CodeAgent Phase 2 模块边界的 `compile()` 检查处，从「直接 fail-fast」升级为「先确定性恢复、再有界回灌修复、仍失败才 fail-fast」三件套：

- **S-2**：对错位 `from __future__` 的固定编译错误提供零 LLM 的确定性上移（纯函数，保序 + compile 复验 + 非 future 行不变 + 幂等）；
- **S-1**：对其它生成期语法错误提供至多 1 轮定向回灌修复（错误行号/消息回灌；截断可升级 32768；须通过提取/compile/契约校验）；
- **S-3**：`generate_single_file` 生成提示追加 future import 位置规则，作为软预防。

零新增第三方依赖；不改门禁/退出码表，不改 P-268 compile 门与 fail-fast 最终语义，不改 P-314/P-346 符号契约、P-375 截断拒绝、P-384 预验语义。

## 2. 改动清单

| # | 文件 | 改动 |
|---|---|---|
| 1 | [code_agent.py](../../researchclaw/pipeline/code_agent.py) | 新增模块级开关 `SYNTAX_HOIST_ENABLED = True`（[L109](../../researchclaw/pipeline/code_agent.py#L109)）与 `SYNTAX_REPAIR_ROUNDS = 1`（[L110](../../researchclaw/pipeline/code_agent.py#L110)）；`_syntax_error(code, file_name)`（[L117](../../researchclaw/pipeline/code_agent.py#L117)）；`hoist_late_future_imports(code)`（[L142](../../researchclaw/pipeline/code_agent.py#L142)）；`_phase2_sequential_generate` 的 compile 边界块（[L2423](../../researchclaw/pipeline/code_agent.py#L2423) 起）改为 S-2 → S-1 → fail-fast |
| 2 | [shared.py](../../researchclaw/prompts/shared.py) | `generate_single_file` 的 CRITICAL Rules 追加第 20 条 `FUTURE IMPORTS`（[L1314](../../researchclaw/prompts/shared.py#L1314)） |
| 3 | [test_p386_syntax_recovery.py](../../tests/test_p386_syntax_recovery.py)（新） | 新增 23 例（复核修复后 +2）：S-2 12 例（含 R-1 双空格 future 上移）、S-1 9 例（含 R-2 轮数计次）、S-3 2 例 |

## 3. 接口与回退点

| 接口 / 行为 | 实现要点 | 回退点 |
|---|---|---|
| `hoist_late_future_imports(code) -> tuple[str, list[int]]` | 严格触发：`compile()` 抛 `SyntaxError` 且 `msg == "from __future__ imports must occur at the beginning of the file"`、`ast.parse` 成功；解析顶层 `tree.body`，识别 docstring 与连续前置 future；只收集首个其它语句之后的顶层 `ImportFrom(module="__future__")`；仅接受单行且不含 `;` 的语句；按原行抽出并插到前置 future 之后 / docstring 之后 / 首个非空非注释行之前；保序、其它行字节不变；复验 compile + 非 future 行序列（按 AST future 节点行号集合比对，复核 R-1）+ 幂等（结构保证，复核 R-3），失败返回原文与 `[]` |
| `_syntax_error(code, file_name)` | `compile(code, file_name, "exec")` 捕获 `SyntaxError` 返回之，否则 `None`（S-1/S-2 复用；5-c 后续可复用） | 删除调用即回 P-268 行为 |
| Phase 2 compile 边界 | `compile` 失败 → 若 `SYNTAX_HOIST_ENABLED` 尝试 hoist（接受则记 `syntax_hoist` 的 moved_lines/before_digest/after_digest 并继续）→ 仍失败且 `SYNTAX_REPAIR_ROUNDS>0` 按 `range(1, SYNTAX_REPAIR_ROUNDS+1)` 逐轮修复（默认 1 轮；沿用 `sp.system`/`sp.user` + 当前错误行号/消息；截断且 budget<32768 升级 32768 一次；回复须非空、未截断、经 `synthesize_constant_defaults` 后 compile + `file_contract_violations` 通过即接受并跳出）→ 接受则替换 `code`/`resp`，记 `syntax_repairs`、`attempt_ledger.record(phase="syntax_repair", outcome="repaired", round_no=实际轮次)`、无 outputs 的 `syntax_repair` progress 行 → 否则按原错误消息记 `module_failures` 并 `raise ModuleExtractionError(reason="syntax_error")` | `SYNTAX_HOIST_ENABLED=False` 关闭 hoist；`SYNTAX_REPAIR_ROUNDS=0` 关闭修复；删除新增 helper/常量/块即回 P-268 直接 fail-fast |
| `generate_single_file` 规则 20 | `FUTURE IMPORTS: If you use "from __future__ import ...", place it immediately after the module docstring (if any) and before all other imports and statements. If you do not need it, omit it.` | 删除该规则行 |

## 4. TDD 红→绿记录（Step 9）

| 阶段 | 命令 | 读数 |
|---|---|---|
| **红**（先写测试，未实现） | `python -m pytest tests/test_p386_syntax_recovery.py -q` | collection **ImportError**（`cannot import name '_syntax_error'`，0.42 s） |
| **绿**（实现后，修正测试断言：提取结果尾随换行被 strip；契约拒绝用例按 `file_contract_violations` monkeypatch 隔离） | 同上 | **21 passed**（1.35 s） |
| **相关回归 1**（16 文件：p386/module_extraction_fallback/codegen_truncation/codegen_evidence/code_agent/output_ladder/p340/p381/generation_budget_contract/blueprint_size_budget/p377/p375/p311/p316/p384/p358） | `pytest ... -q` | **279 passed**（9.42 s） |
| **相关回归 2**（3 文件：p382/p383/p380 提示与相邻守卫） | `pytest ... -q` | **31 passed**（3.66 s） |
| **异构复核修复后**（R-1/R-2/R-3：AST 行号集合比对、轮数计次循环、移除死递归；+2 测试） | `python -m pytest tests/test_p386_syntax_recovery.py -q` | **23 passed**（1.35 s） |
| **复核修复后回归 1**（同上 16 文件） | `pytest ... -q` | **281 passed**（8.88 s） |
| **复核修复后回归 2**（同上 3 文件） | `pytest ... -q` | **31 passed**（3.67 s） |

## 5. 低效操作排除

| 潜在低效 | 排除措施 |
|---|---|
| hoist 每次失败都做 AST/compile 复验 | 仅当首轮 `compile()` 报固定 future 位置消息时进入；纯 AST/字符串操作，无 LLM 调用；改写后复验 compile + 非 future 行 + 幂等均在本地毫秒级完成 |
| 修复回合烧 token | 每模块至多 1 轮（`SYNTAX_REPAIR_ROUNDS=1`）；仅当 hoist 不适用或仍失败才触发；截断只在 `budget < 32768` 时升级一次；修复回复仍须通过提取/compile/契约检查，否则不写盘并保持 fail-fast |
| `_syntax_error` 复用 | S-1/S-2 共用单次 `compile()` 包装，不重复编译（hoist 内部复验除外） |

## 6. 未覆盖与回退

- **未实施（P-B）**：S-4 异常路径显式 `exit_class="hard_contract"` 与重试分类（`_call_with_retries` 异常捕获 + Stage 10 wrapper）；S-5 诊断补齐（`module_failures.jsonl` syntax_error 明细、`stage_verdict._attempts` 数字排序、`_accept_repair_files` compile 校验）。
- **未做（P-C）**：C 站部署 `arc-p386-src` 重跑 Stage 10 取现场读数（是否触发 `syntax_hoist`/`syntax_repairs` 与 G-3/G-4 数据）。
- **未做**：修复回复中的错位 future 不做 hoist（按 DESIGN §3.2 边界，仍由 `_valid_single_file`/`_extract_valid_repair_files` 按 P-268 拒收）。
- **回退**：见 §3 回退点；无配置/schema/门禁变更。

## 7. P-387 实施记录（P-B：S-4 异常重试分类 + S-5 诊断补齐）

> **实施批**：P-387（T1，`feat/p387-syntax-recovery-retry-diag`，基于 P-386 提交 `38ab257`）。零新增第三方依赖；不改 `exit_codes.py` 码表、`RETRYABLE_EXIT_CLASSES`、gate_registry 与门禁清单。

### 7.1 改动清单

| # | 文件 | 改动 |
|---|---|---|
| 1 | [executor.py](../../researchclaw/pipeline/executor.py) | `_TRANSIENT_EXCEPTION_NAMES` + `_exception_exit_class(exc)`；`_call_with_retries` `try/except Exception` 转失败 `StageResult(exit_class=...)` 后走 `should_retry`；外层 `execute_stage` `except` 补 `exit_class=_exception_exit_class(exc)` |
| 2 | [\_code_generation.py](../../researchclaw/pipeline/stage_impls/_code_generation.py) | `_execute_code_generation` 捕获 `ModuleExtractionError` 返回 `StageResult(stage=Stage.CODE_GENERATION, status=StageStatus.FAILED, artifacts=(), error=str(exc), decision="retry", exit_class="hard_contract")`；其它异常重抛；`finally` 仍写 protocol profile |
| 3 | [code_agent.py](../../researchclaw/pipeline/code_agent.py) | `ModuleExtractionError.exit_class = "hard_contract"`；syntax_error 失败传 `details={line,message,repair_attempted,hoisted}` 写 `module_failures.jsonl`；新增 `_write_codegen_diag_summary` 写 `codegen_diag.json`（成功路径在 `_write_blueprint_size` 后、失败路径在 `_record_module_failure` 内）；`_accept_repair_files` 在 `ast.parse` 后用 `_syntax_error` 做 compile 校验 |
| 4 | [stage_verdict.py](../../researchclaw/pipeline/stage_verdict.py) | `_attempts` 按 `attempt-(\d+)\.json` 数字取最大，修复字典序把 `attempt-9.json` 当 last_attempt 导致 `exit_class` 误报 `ok` |
| 5 | [test_p387_syntax_recovery_retry_diag.py](../../tests/test_p387_syntax_recovery_retry_diag.py)（新） | 新增 12 例：S-4 8 例（TimeoutError 重试成功/耗尽 infra、ModuleExtractionError 不重试 hard_contract、未知异常不重试、显式 exit_class 优先、wrapper 返回与其它异常重抛）、S-5-b 1 例（attempt-10 胜过 attempt-9）、S-5-a/c/d 3 例（module_failures 明细+diag、hoist diag 落盘、修复回复 compile 校验拒绝错位 future/接受合法 future） |

### 7.2 行为变化与注意事项

- **D-3 裁决落地**：`ModuleExtractionError` 经 wrapper 返回显式 `exit_class="hard_contract"` → `classify_results` 映射 `DATA`/退出码 **65**（原错误文本兜底 75/retryable）；`supervisor.is_retryable(65)=False`，不再自动重启该 stage（P-247 意图）。已在 CHECKLIST §6 标注。
- **异常重试**：`TimeoutError`/`ConnectionError`/常见瞬态客户端异常类名 → `"infra"`（可重试）；显式 `exit_class` 属性优先；其它/未知异常 → `"hard_contract"`（不重试）；正常返回 `StageResult` 的路径与 `should_retry(None)` 兼容语义不变。
- **5-d 落盘**：`codegen_diag.json`（`schema_version=1`）仅含 `syntax_hoist`/`syntax_repairs`/`module_failures` 摘要，不落代码正文；成功与失败均可审计。

### 7.3 测试与回归

| 阶段 | 命令 | 读数 |
|---|---|---|
| 新文件 | `python -m pytest tests/test_p387_syntax_recovery_retry_diag.py -q` | **12 passed**（0.98 s） |
| 相关回归（20 文件：p387/p386/stage_retries/stage_verdict/module_extraction_fallback/g1b_runtime/runtime_reliability/gate_fail_closed/stage10_gates/stage10_alignment/p377/p384/p311/p316/p375/p381/p314/output_ladder/generation_budget_contract/codegen_evidence） | `pytest ... -q` | **291 passed**（13.33 s） |
| 全量测试 | `python -m pytest -q` | **5438 passed, 6 failed, 111 skipped**（311.26 s）；6 个失败均为本机环境相关（`test_shell_hooks` WinError 193、4×`test_memory_system` Keras 3/tf-keras、`test_sentinel_script_is_valid_bash` Git Bash 路径转义），与本批改动无关 |

### 7.4 未覆盖与回退

- **未做（P-C）**：C 站部署 `~/arc-p387-src`（含 P-A+P-B）重跑 Stage 10，取 `codegen_diag.json`/`module_failures.jsonl`/`stage_verdict`/attempt/退出码与 G-3/G-4 数据。
- **已知边界**：瞬态异常按标准库类型 + 客户端类名集合匹配，无新增依赖；未来接入新客户端异常类名需补充 `_TRANSIENT_EXCEPTION_NAMES`。
- **回退**：按 DESIGN §10.4 逐项移除（wrapper 捕获、`_call_with_retries` 捕获与 `_exception_exit_class`、外层 except exit_class、数字排序、compile 校验、`codegen_diag.json` 写入、syntax_error details、测试文件即回退）；无配置/schema/门禁变化。

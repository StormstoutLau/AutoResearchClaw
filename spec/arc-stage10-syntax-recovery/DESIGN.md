---
id: arc-stage10-syntax-recovery-DESIGN
type: design
version: 1.4
status: draft
date: 2026-12-17
depends: [arc-stage10-syntax-recovery-RESEARCH]
upstream: arc-stage10-syntax-recovery-RESEARCH
---

# 设计：Stage 10 生成期语法故障恢复与重试诊断——回灌修复、确定性上移、提示约束、异常重试与诊断补齐

> **Feature**: arc-stage10-syntax-recovery（P-385 立项批，T3 / Layer-0；P-386 实施 P-A；P-387 实施 P-B）
> **创建日期**: 2026-12-17
> **状态**: draft（P-386 已实施 S-1/S-2/S-3 见 §9；P-387 已实施 S-4/S-5 见 §10；C 站 P-C 待做）
> **修订**: v1.1（2026-12-17，P-385 异构复审订正：R-2 §3.4/D-3 明示 exit_code 75→65 与 supervisor 不自动重启；R-3 §4 伪代码补 `stage=Stage.CODE_GENERATION`；R-4 §3.2 明示 S-2 不用于修复回复路径）；v1.2（2026-12-17，P-386 实施 P-A：新增 §9 实施记录）；v1.3（2026-12-17，P-386 异构复核修复：R-1 非 future 行比对改按 AST 行号集合、R-2 修复轮数按 `SYNTAX_REPAIR_ROUNDS` 循环计次、R-3 移除不可达递归幂等自检）；v1.4（2026-12-17，P-387 实施 P-B：新增 §10 实施记录，S-4/S-5 落地）
> **Spec 步骤**: Step 3-4（本批只落设计；实施留后续 T1 批）
> **基于调研**: [RESEARCH.md](./RESEARCH.md)

---

## 1. 设计目标

把 P-384 现场暴露的 Stage 10 生成期语法失败（`main.py` 错位 `from __future__`，44 min / 48.65M tokens 报废）及其连带缺口，收敛为五个可独立回退的机制单元：**S-1 生成期语法错误回灌修复、S-2 错位 `from __future__` 确定性上移、S-3 生成提示位置规则、S-4 异常路径与重试/退出类对齐、S-5 诊断补齐**；本批只落调研与设计，不改生产代码、不改门禁。

## 2. 设计依据

### 2.1 调研结论到设计决策

| 调研发现（RESEARCH） | 设计决策 | 依据 |
|---|---|---|
| §3.1.1：`main.py` 生成 response 完整（`finish_reason=stop`、6329 completion tokens），但 `compile()` 在 line 30 报 `from __future__ imports must occur at the beginning of the file`，Phase 2 直接 `ModuleExtractionError` | **S-1 + S-2**：对本可恢复的语法错误先在模块边界做确定性上移，再做 1 轮回灌修复，仍失败才 fail-fast | RESEARCH §3.1.1、§3.2.1、§3.2.2；S-1、S-5、S-6、S-8..S-13、S-16 |
| §3.1.3：P-268 compile 门已生效（避免 2.5 h 拖延），但 Phase 2.5 的 SyntaxError 定向修复与 `_exec_fix_loop` 均在 raise 之后，不可达；确定性修复器只有 unbound-locals/param-resets | **S-1**：把「回灌 1 轮」放回 Phase 2 边界内，复用既有 `_chat` + 提取 + compile + 契约校验；**S-2**：对固定错误消息提供零 LLM 的 stdlib hoist | RESEARCH §3.1.3；[P-268 设计](../arc-stage10-filename-echo-compile-gate/DESIGN.md)；S-8、S-12、S-13 |
| §3.1.3/§3.1.2：蓝图/提示无 future import 位置规则；同一模型约 6% 生成文件带合法 future import、两周内两次位置类错误 | **S-3**：`generate_single_file` 增加一条位置约束（软预防，配套非替代） | RESEARCH §3.1.2、§3.2.1；S-1、S-2、S-11 |
| §3.1.3/§3.1.4：`_call_with_retries` 不捕获异常，`ModuleExtractionError` 绕过 `max_retries=2`；`stage_verdict.exit_class` 因字符串排序误报 `ok`；`exit_class=None` 遗留语义 | **S-4 + S-5**：异常转为显式 `StageResult(exit_class=...)` 并进入重试决策（只重试 transient；生成期确定性错误映射 `hard_contract` 不整阶段重试）；修正 attempt 排序与诊断字段 | RESEARCH §3.1.3、§3.1.4、§3.2.4；S-15；P-247/P-251 exit_class 政策 |
| §3.2.4：Aider 在 AI 编辑后把 lint/test 错误回灌模型修复；Azure 指南要求先分类故障再重试 | **S-1 + S-4**：局部 1 轮编译反馈修复替代整阶段重试；异常分类显式化，不盲重试 | RESEARCH §3.2.4；S-6、S-15 |
| §3.2.1：autopep8 PR #851 显示确定性 import 移动若未处理多 future 语句块会制造同错 | **S-2 不变式**：只移动 future 语句、保持相对顺序、改写后 compile 复验与非 future 行不变性检查，失败不应用 | RESEARCH §3.2.1；S-16；S-3、S-4、S-5 |
| §2.5：pylint/ruff/autopep8/LibCST/SynCode 均需新增依赖或改解码层 | **全部单元**只用 stdlib + 既有代码；外部工具仅作口径/先例 | RESEARCH §2.5、§6.2 |

### 2.2 相关 ADR

| ADR | 决策 | 对本设计的影响 |
|---|---|---|
| ADR-0010（吸收三问，规范内联于 [SPEC_PROCESS.md](../SPEC_PROCESS.md)） | 放哪层 / 激活条件 / 未激活副作用 = 0 | 本设计属 Layer-1 运行时行为增强（Phase 2 恢复、executor 异常分类、诊断），由后续 T1 实施批激活；本批零代码，不 import/不启动/不扫描，既有行为不变 |
| P-247/P-251 exit_class 政策（[stage10_gates.py](../../researchclaw/pipeline/stage10_gates.py#L24-L35)） | 仅重试 infra/server/capacity；Stage 10 显式分类避免确定性失败被当瞬态重试 | S-4 必须遵守：异常路径补显式分类，不把 `ModuleExtractionError` 当 transient 整阶段重试 |
| P-268 compile 门（[DESIGN](../arc-stage10-filename-echo-compile-gate/DESIGN.md) D-3/D-5） | `ast.parse + compile` 校验，模块边界 fail-fast | S-1/S-2 是「先恢复再保留 fail-fast」，失败后仍抛 `ModuleExtractionError(syntax_error)`，不放宽校验 |

### 2.3 职责边界

- **职责内**：Stage 10 CodeAgent Phase 2 模块生成边界的语法错误恢复（确定性 future hoist + 1 轮编译错误回灌修复）、`generate_single_file` 提示规则、executor 异常路径的 exit_class/重试决策与 Stage 10 wrapper 分类、syntax_error/attempt/stage_verdict/repair 验收诊断补齐。
- **职责外**：P-268 compile 门判据、P-314/P-346 符号契约修复、P-375 截断防护、P-384 G-3/G-4 probe 预验语义、B-42/评测场景护栏、Stage 09/11–15、门禁清单/退出码映射表；本批零代码、零门禁。

## 3. 机制设计（单元切分）

### 3.1 S-1 生成期语法错误回灌修复

- **落点**：[code_agent.py `_phase2_sequential_generate`](../../researchclaw/pipeline/code_agent.py#L2276-L2304) 的 compile 边界检查（`compile(code, file_name, "exec")`）。
- **流程**（每个模块、每次生成至多触发一次）：
  1. `compile()` 失败 → 先尝试 **S-2 确定性上移**；若改写后 compile 通过且满足 S-2 不变式，则采用新代码，记录 `syntax_hoist` diag，继续后续步骤。
  2. 若仍失败（或 S-2 不适用），进入 **1 轮定向回灌修复**：
     - 构造修复提示：沿用本模块原始 `sp.system` 与 `sp.user`，追加类似既有 symbol-contract 修复段的错误说明：
       `The previous response failed to compile as <file_name> at line <lineno>: <msg>. Re-emit the COMPLETE file "<file_name>" fixing only this syntax error. Keep every function, class, constant and behavior intact.`
     - 调用 `self._chat(sp.system, repair_user, max_tokens=budget, **_extra_kwargs)`；若回复 `truncated` 且 `budget < 32768`，按既有契约修复口径升级一次 `max_tokens=32768`。
     - 用 `_extract_single_file_code(resp2.content, file_name)` 提取；必须满足：非空、未截断（或未触发截断拒收）、`compile()` 通过、`file_contract_violations(blueprint, file_name, code2)` 为空（并可复用 `synthesize_constant_defaults`）。
     - 通过则接受 `code = code2`/`resp = resp2`，在 `self._codegen_diag["syntax_repairs"]` 记 `{file, line, message, repaired: true}`，journal 进度并继续；不通过则保持原 `ModuleExtractionError(syntax_error)` fail-fast。
- **边界**：最多 1 轮（常量 `SYNTAX_REPAIR_ROUNDS = 1`，可置 0 关闭）；不改 `reason`/异常类型；不写盘（文件仍只在阶段成功时落盘）；不改变 P-375 截断拒绝语义。
- **trace/诊断**：`_codegen_diag["syntax_repairs"]` + `attempt_ledger` 追加 `phase="syntax_repair"` 行（若 T1 核对 `attempt_ledger` 在 CodeAgent 可用则复用；否则写入 `steps.jsonl` 进度行 + `module_failures.jsonl` 失败明细）；不记录完整代码正文。
- **回退点**：删除 S-1 调用块与 helper；或将 `SYNTAX_REPAIR_ROUNDS = 0`（恢复 P-268 立即 fail-fast）。

### 3.2 S-2 错位 `from __future__` 确定性上移

- **触发条件（严格）**：`compile()` 抛出 `SyntaxError`，且 `exc.msg == "from __future__ imports must occur at the beginning of the file"`；且 `ast.parse(code)` 成功（该错误下 `ast.parse` 通常成功）。
- **算法草案（stdlib `ast` + 行操作）**：
  1. 解析顶层 `tree.body`：若首个节点是字符串常量表达式（module docstring），记录其 `end_lineno` 作为插入基准行；否则插入基准行为文件开头（在 leading comments/blank 之后）。
  2. 收集顶层 `ImportFrom(module == "__future__")` 语句（`stmt.lineno`..`stmt.end_lineno`），识别其中位于首个非 future/非 docstring 语句之后的错位项（保持出现顺序）。若不存在错位项或存在无法安全切分的行（如与其它语句同行 `;`），放弃返回原文。
  3. 按原文行精确抽出错位 future 语句行并从原位置移除；插入到 module docstring 之后（若 docstring 存在）或文件首个非空/非注释行之前；保留 future 语句之间的相对顺序与原有空行风格。仅移动这些行，其它行顺序与字节不变。
  4. 复验：`compile(rewritten, file_name, "exec")` 成功；非 future 行序列（忽略空行差异）与原代码一致；重复执行返回同一结果（幂等）；任一不满足则返回原文并让流程继续。
- **返回与记录**：返回 `(rewritten_code, moved_lineno_list)`；接受时 `self._codegen_diag["syntax_hoist"]` 记 `{file, moved_lines, before_digest, after_digest}`（digest 用 `hash_text`），不记录代码正文。
- **不做**：不处理其它 SyntaxError；不处理嵌套/类内 future；不处理 `import __future__`；不改变 docstring 内容与位置。
- **不应用于修复回复路径**：S-2 只在生成期 Phase 2 模块边界触发；修复回复（`_valid_single_file` / `_extract_valid_repair_files` 等）仍按 P-268 拒收含错位 future 的回复，不自动 hoist，避免顺带放宽既有修复验收口径。
- **外部先例与反例**：JetBrains `PyFromFutureImport` quick-fix 做同类上移（S-5）；autopep8 PR #851 说明多 future 语句/注释场景必须保序 + compile 复验（S-16）。
- **回退点**：设 `SYNTAX_HOIST_ENABLED = False` 或删除 helper 与调用（恢复直接进入 S-1 或 fail-fast）。

### 3.3 S-3 生成提示的 future import 位置规则

- **落点**：[shared.py `generate_single_file`](../../researchclaw/prompts/shared.py#L1206-L1318) 的 CRITICAL Rules（现有 1-19 条；P-381 追加的是 17-19）。
- **文案草案**（追加一条，编号在 T1 按当时规则数续号）：
  `FUTURE IMPORTS: If you use "from __future__ import ...", place it immediately after the module docstring (if any) and before all other imports and statements. If you do not need it, omit it.`
- **边界**：仅改这一处生成提示；不修改修复提示（由 S-1 的 SyntaxError 文本覆盖）；不改 `_DEFAULT_SUB_PROMPTS` 其它键；提示长度增加一行，需跑 prompt 相关回归（含 P-381 提示测试）。
- **回退点**：删除新增规则行。

### 3.4 S-4 异常路径与重试/退出类对齐

- **问题链（RESEARCH §3.1.3/§3.1.4）**：
  1. `_call_with_retries`（[executor.py L615-L637](../../researchclaw/pipeline/executor.py#L615-L637)）只对**返回的** `StageResult` 判定 `should_retry`，不捕获 `call()` 异常；
  2. `ModuleExtractionError` 从 `_execute_code_generation_impl` 冒到 `execute_stage` 外层 `except`（[L755-L763](../../researchclaw/pipeline/executor.py#L755-L763)），此时重试循环已退出，构造的 `StageResult` 未设 `exit_class`（默认 `None`）；
  3. runner 事后按错误文本给 attempt-30 记 `exit_class="retryable"`、`exit_code=75`，但进程内 `max_retries=2` 从未生效；若未来简单地把异常当 `exit_class=None` 捕获，`should_retry(None)` 返回 True 会触发最多 2 次整阶段重试（每次 ~44 min / ~48M tokens，成本不可接受）。
- **设计决策（提案，边界待 D-3 裁决）**：
  1. **Stage 10 wrapper 显式分类**：`_execute_code_generation`（[code_agent.py 调用外层](../../researchclaw/pipeline/stage_impls/_code_generation.py#L2798)）捕获 `ModuleExtractionError`（及同类生成契约错误）→ 返回 `StageResult(stage=Stage.CODE_GENERATION, status=FAILED, decision="retry", exit_class="hard_contract", error=str(exc))`，使生成期确定性错误显式归为 data 类（不重试）且 `stage_verdict.exit_class` 正确记录。
     - **退出码与 supervisor 影响（须知）**：显式 `exit_class="hard_contract"` 后，runner `_record_attempt`（`classify_results`）按 [exit_codes.py L71](../../researchclaw/runtime/exit_codes.py#L71) 映射为 `DATA`/退出码 **65**；而现状该失败走错误文本兜底记为 `retryable`/退出码 **75**（C 站 p384 现场 `attempts/stage-10/attempt-30.json`）。因此 S-4 落地后同一失败的进程退出码由 **75→65**，G1b supervisor `is_retryable(65)=False`（[supervisor.py L195](../../researchclaw/runtime/supervisor.py#L195)）**不再自动重启该 stage**——这正是 P-247「确定性失败不整阶段重跑」的意图，但属可见行为变化，需在 T1 批的检查单/发布说明中显式标注，避免被误判为回归。
  2. **`_call_with_retries` 捕获异常**：在 `execute_stage._invoke`/`_call_with_retries` 内捕获 `Exception`，构造 `StageResult(FAILED, error=str(exc), decision="retry", exit_class=<class>)` 并走 `should_retry` 判定；`<class>` 取值：
     - 异常自带 `exit_class` 属性（如自定义异常）→ 用之；
     - 已知瞬态网络/超时/LLM 客户端错误（`TimeoutError`、`ConnectionError`、相应客户端瞬态异常）→ `"infra"`；
     - 其它未知/确定性异常 → `"hard_contract"`（保守不重试，并保留 traceback 日志）。
  3. **不改**：`exit_codes.py` 的码表、`RETRYABLE_EXIT_CLASSES`、gate_registry 与 Stage 10 gate 清单、`should_retry(None)` 历史兼容语义（由上述显式分类避免 None 进入重试判定）。
- **测试（T1）**：executor 回归：可重试异常（如 `TimeoutError`）触发重试直至成功；`ModuleExtractionError`/未知异常不重试、`stage_verdict.exit_class="hard_contract"`、attempt 记录一致；既有 stage 重试测试不变。
- **回退点**：移除 wrapper 分类与 `_call_with_retries` 异常捕获（恢复现状）；两处独立可回退。

### 3.5 S-5 诊断补齐

| 子项 | 落点 | 设计 |
|---|---|---|
| 5-a `module_failures.jsonl` 明细 | [code_agent.py `_record_module_failure` L1315-L1370](../../researchclaw/pipeline/code_agent.py#L1315-L1370) 与 [L2291-L2299](../../researchclaw/pipeline/code_agent.py#L2291-L2299) | `syntax_error` 调用传 `details={"line": exc.lineno, "message": exc.msg}`（可加 `repair_attempted`/`hoisted` 标记），使 `module_failures.jsonl` 落盘；不存完整代码正文 |
| 5-b attempt 数字排序 | [stage_verdict.py `_attempts` L104-L112](../../researchclaw/pipeline/stage_verdict.py#L104-L112) | 对 `attempt-*.json` 用 `re.fullmatch(r"attempt-(\d+)\.json")` 取数字最大者为 last_attempt（无匹配回退排序）；修复 `exit_class` 误报 `ok` 与 `last_attempt` 错位 |
| 5-c 修复回复 compile 校验 | [code_agent.py `_accept_repair_files` L4015-L4022](../../researchclaw/pipeline/code_agent.py#L4015-L4022) | 用 `ast.parse + compile`（可复用 `_parses`/新增 `_syntax_error` helper 以保留 `syntax_error: {msg} (line N)` 拒绝原因）；关闭 P-268 A-5 残留口径差 |
| 5-d 失败时 diag 可见性（可选） | Phase 2 失败路径 | 评估在 `ModuleExtractionError` 抛出前落盘 `codegen_diag` 的 `syntax_repairs`/`syntax_hoist` 摘要（或并回 5-a），由 T1 决定；至少保证 `module_failures.jsonl` 有行 |

## 4. 接口草案

```python
# code_agent.py（T1 实施）
SYNTAX_HOIST_ENABLED = True
SYNTAX_REPAIR_ROUNDS = 1

def hoist_late_future_imports(code: str) -> tuple[str, list[int]]:
    """Move top-level misplaced `from __future__` imports after the module
    docstring. Returns (code, moved_linenos); returns the original code and
    [] when the pattern is not safely applicable. Caller must compile() the
    returned code before accepting it."""

def _syntax_error(code: str, file_name: str) -> SyntaxError | None:
    """compile() wrapper returning SyntaxError or None (for S-1/S-2/5-c)."""

# _phase2_sequential_generate（伪代码）
if compile fails:
    if SYNTAX_HOIST_ENABLED:
        new_code, moved = hoist_late_future_imports(code)
        if moved and _compile_ok(new_code) and preserves_non_future_lines(code, new_code):
            code = new_code; record syntax_hoist
    if still fails and SYNTAX_REPAIR_ROUNDS > 0:
        resp2 = _chat(..., repair_user_with_syntax_error(...), budget/ladder)
        code2 = _extract_single_file_code(resp2.content, file_name)
        if code2 and compiles(code2) and not file_contract_violations(...):
            code = code2; record syntax_repairs
    if still fails:
        record module_failures details; raise ModuleExtractionError(...)

# executor.py（T1 实施；行为待 D-3 定稿）
def _exception_exit_class(exc: BaseException) -> str:
    """explicit attr -> transient network/timeout -> 'infra' -> default 'hard_contract'"""

# stage_impls/_code_generation.py（T1 实施）
try: return _execute_code_generation_impl(...)
except ModuleExtractionError as exc:
    return StageResult(
        stage=Stage.CODE_GENERATION,
        status=FAILED, decision="retry", exit_class="hard_contract", error=str(exc),
    )
```

## 5. 替代方案与拒绝理由

| 方案 | 描述 | 拒绝理由 | 代价 |
|---|---|---|---|
| 只加 prompt 位置规则（不做 S-1/S-2） | 在生成提示写一句「future import 放顶部」 | 软约束不可核验；P-381 的 17-19 条已证明模型遵循不稳定；无法修复已生成错误 | 0 恢复能力，仍整阶段失败 |
| 整阶段自动重试 2 次兜底（让 `max_retries=2` 对所有异常生效） | `_call_with_retries` 捕获所有异常并重试 | 每次重跑 ~44 min / ~48M tokens；确定性错误重复率高；掩盖根因；与 P-247 只重试 transient 的意图冲突 | 成本不可接受，且本次也不一定修好 |
| 放宽 compile 门（退回只 `ast.parse`） | 允许错位 future 进入后续流程 | 错误延迟到 smoke/入口 smoke，重演 P-268 前 2.5 h 浪费；且 probe/执行阶段必然失败 | 低改动但回归已知事故 |
| 引入 Ruff/Pylint/autopep8/LibCST 作为运行时检测/修复 | 调用外部 linter/IDE 修复 | 违反零新增第三方依赖；autopep8 PR #851 证明 codemod 本身也会制造该错；离线打包成本 | 新依赖 + 引入新错误源 |
| SynCode 语法约束解码（arXiv:2403.01632） | 解码期 CFG mask 保证语法正确 | 需改推理端点/解码层，ARC 使用本地 OpenAI 兼容端点不可控；新增引擎/依赖 | 架构侵入大、无法落地 |
| 删除 `ModuleExtractionError` 改回 `continue` 生成其它模块 | 忽略失败模块继续 | 缺失模块必致后续失败/契约破坏；与 B-34 M1-b / P-268 fail-fast 明确相反 | 错误更晚暴露、诊断更差 |
| 只做确定性 hoist，不做 LLM 回灌 | 仅处理 future 位置错误 | 其它生成期语法错误仍整阶段失败；hoist 覆盖面窄 | 覆盖率不足 |

## 6. 不变式（Invariants）

1. **只恢复、不放宽**：S-1/S-2 失败后仍抛 `ModuleExtractionError(syntax_error)`，P-268 compile 门与 fail-fast 语义不变。
2. **确定性改写可证明**：S-2 只移动顶层 future import 语句、保持相对顺序、compile 复验、非 future 行不变、幂等；任一检查失败返回原文不应用。
3. **成本上限**：S-1 每模块至多 1 轮回灌（`SYNTAX_REPAIR_ROUNDS=1`），S-2 零 LLM；不得把整阶段重试作为生成语法错误的恢复手段。
4. **退出类与重试克制**：S-4 只重试明确瞬态类；生成期确定性错误显式归为 `hard_contract`（不重试）；不修改 `exit_codes` 表、gate_registry 与门禁清单。
5. **诊断合规**：只落盘行号/消息/digest/摘要，不落完整代码正文（延续 I-2）；旧 run 的 trace/attempt 文件读取保持兼容。
6. **零新增第三方依赖**：只用 stdlib + 既有代码。

## 7. 与既有约束对账及实施顺序

| 既有约束 | 对账结论 |
|---|---|
| 零新增第三方依赖（[pyproject.toml](../../pyproject.toml)） | 满足：仅用 `ast`、`re`、既有 `_chat`/校验/JSONL 读写；不引入 lint/IDE/codemod/SynCode 依赖 |
| 不改 P-268/P-314/P-346/P-375/P-384 语义 | 满足：S-1/S-2 位于 compile 门失败后、保留最终 fail-fast；不改符号契约/截断整包拒绝/probe 预验判据 |
| 不改门禁/退出码表 | 满足：不改 gate_registry、门禁序号、`exit_codes.py` 码表与 `RETRYABLE_EXIT_CLASSES`；S-4 仅补异常路径的 `StageResult.exit_class` 赋值与决策读取 |
| 可回退 | 满足：S-1/S-2 常量开关、S-3 规则行、S-4 两处独立块、S-5 三个子项均独立可回退 |
| 机械可核验 | 满足：S-2 正例/反例/幂等、S-1 成功/失败/截断用例、S-4 retryable/non-retryable、S-5 排序/明细/compile 拒绝均可写单测 |
| T1 实施批需有 IMPLEMENTATION/CHECKLIST | 后续 T1 批按 Spec_Workflow 补齐四文档并重绑本批 session digest |

**建议实施顺序（后续 T1 批）**：

1. **P-A（S-2 + S-1 + S-3）**：生成期恢复三件套。先写 TDD 单测：错位 future hoist 正例/多 future 保序（对照 autopep8 PR #851）/幂等/非目标不适用；S-1 1 轮回灌成功、修复仍失败/截断/丢声明符号时保持 fail-fast；提示规则与相关 prompt 回归。
2. **P-B（S-4 + S-5）**：异常路径 exit_class 与重试决策（retryable transient vs non-retryable `ModuleExtractionError`；stage_verdict attempt 数字排序与 exit_class 正确性）；`module_failures.jsonl` syntax_error 明细；`_accept_repair_files` compile 校验；相关 executor/gate 回归。
3. **P-C（现场验证与 G-3/G-4 读数衔接）**：部署 `arc-p385-src` 到 C 站并重跑 Stage 10（新 run，复用 Stage-09 计划），核对是否触发 S-1/S-2 及 `syntax_hoist`/`syntax_repairs` 字段，同时取此前缺少的 G-3/G-4 产出（`probe_candidate_preflight`、`failed_steps`、`alignment_hard_failures`、`evaluation_report.json`）；若未触发则如实记录未触发，不人为制造触发。

## 8. 未决项与回退

### 8.1 未决项（四元块）

- **D-1 S-1 修复回合的协议与预算**
  - **判据**：T1 单测中错位 future 或其它单点编译错误可在 1 轮内修复；修复仍失败/截断/丢声明符号时不写盘且按 P-268 fail-fast；单次修复成本显著低于整阶段重跑
  - **触发条件**：后续 T1 实施批设计与回归测试
  - **当前倾向**：1 轮整文件重发（沿用 `sp.system`/`sp.user` + SyntaxError 行号/消息；截断时沿用 32768 升级；用 `_extract_single_file_code` + compile + `file_contract_violations` 校验）；不引入多轮循环
  - **证据等级**：E1（现场失败链）+ E2（设计推断）+ 外部摘要 S-6/S-8/S-12/S-13

- **D-2 S-2 错位上移的安全边界**
  - **判据**：正例（future 在 import 块中）移动后 compile 通过且非 future 行字节不变；反例（其它 SyntaxError、无 future、多行/分号 future、嵌套/非顶层）不改；重复应用幂等
  - **触发条件**：T1 实现与单测（含 autopep8 PR #851 的多 future + 注释场景）
  - **当前倾向**：仅处理 `exc.msg == "from __future__ imports must occur at the beginning of the file"` 且 `ast.parse` 通过的输入；只移动顶层 `ImportFrom(module="__future__")`，保序插到 module docstring 后；改写后 compile 复验 + 非 future 行序列比对；失败返回原文
  - **证据等级**：E1（规则与现场）+ 外部文档/PR（S-1、S-4、S-5、S-16）

- **D-3 S-4 异常分类与重试边界**
  - **判据**：瞬态异常仍可重试（或保持既有路径）；`ModuleExtractionError`/确定性契约错误显式非重试；其它阶段回归全绿；不再出现 `stage_verdict.exit_class` 与 attempt 记录矛盾；不会因异常触发 2 次整阶段重跑；T1 测试同时断言 `ModuleExtractionError` 路径的 `exit_class="hard_contract"` 与退出码映射为 `DATA`/65（非 75），并注明 supervisor 不再自动重启属预期变化
  - **触发条件**：后续 T1 实施批 executor/stage10 单测与回归
  - **当前倾向**：Stage 10 wrapper 捕获 `ModuleExtractionError` → `StageResult(exit_class="hard_contract")`；`_call_with_retries` 捕获异常并按「异常自带 exit_class 优先 → 已知瞬态网络/超时 infra → 其余 hard_contract」构造结果并走 `should_retry`；不改 `exit_codes` 表与 gate 清单；`should_retry(None)` 兼容语义不用于捕获异常路径
  - **证据等级**：E1（现场绕过重试循环）+ 外部文档 S-15 + E2

- **D-4 S-3 提示文案/位置与现场验证安排**
  - **判据**：新增提示规则不破坏 prompt 相关测试；部署修复合入后 C 站重跑 Stage 10 时（若再遇错位 future）能观察到 `syntax_hoist`/`syntax_repairs` 留痕并继续执行，同时产出 G-3/G-4 数据
  - **触发条件**：T1 实施批 prompt 回归 + 修复合入后 C 站部署重跑
  - **当前倾向**：只在 `generate_single_file` CRITICAL Rules 追加一条位置约束（编号续现有 19 之后）；不改修复提示；C 站另起新 run 复用 Stage-09 计划并记录触发与否
  - **证据等级**：E2 + 外部摘要 S-1/S-2

### 8.2 回退确认

- 本批（P-385）零代码、零门禁改动：删除 `spec/arc-stage10-syntax-recovery/` 两个文档与 PROGRESS P-385 行即可完全回退。
- 后续实施批的每个单元回退点见 §3；S-1..S-5 均可独立关闭/回退（S-2 `SYNTAX_HOIST_ENABLED=False`、S-1 `SYNTAX_REPAIR_ROUNDS=0`、S-3 删规则行、S-4 两处独立块、S-5 三个子项）。

## 9. P-386 实施记录（P-A：S-2 / S-1 / S-3）

> **实施批**：P-386（T1，`feat/p386-syntax-recovery-runtime`）。实施 §3.1 S-1、§3.2 S-2、§3.3 S-3；S-4（异常路径与重试/退出类对齐）与 S-5（诊断补齐）留 P-B。零新增第三方依赖；不改门禁/退出码表/P-268/P-314/P-346/P-375/P-384 语义。

### 9.1 改动清单

| # | 文件 | 改动 |
|---|---|---|
| 1 | [code_agent.py](../../researchclaw/pipeline/code_agent.py) | 新增开关 `SYNTAX_HOIST_ENABLED=True` / `SYNTAX_REPAIR_ROUNDS=1`、`_syntax_error(code, file_name)`（compile 包装）、`hoist_late_future_imports(code)`（S-2 纯函数）；Phase 2 模块边界 compile 检查改为「确定性 hoist → 1 轮定向回灌修复 → 仍失败才 `ModuleExtractionError(syntax_error)` fail-fast」 |
| 2 | [shared.py](../../researchclaw/prompts/shared.py) | `generate_single_file` CRITICAL Rules 追加第 20 条 `FUTURE IMPORTS`（紧跟 module docstring、位于所有其它 import/语句之前，不需要则省略） |
| 3 | [test_p386_syntax_recovery.py](../../tests/test_p386_syntax_recovery.py)（新） | 新增 23 例（复核修复后 +2）：S-2 正例/多 future 保序/无 docstring 注释前缀/非 future 行保留/幂等/其它语法错/合法代码/多行/分号/`__future__` 普通 import/触发消息/双空格 future 上移（R-1）；S-1 hoist 免修复/repair 成功/截断升 32768/失败 fail-fast/32768 仍截断拒绝/修复丢声明符号拒绝/关闭修复/关闭 hoist 回落修复/轮数常量计次（R-2）；S-3 规则 20 与 P-381 17-19 共存 |

### 9.2 实现口径与偏差

| # | 偏差 / 口径 | 处置 |
|---|---|---|
| V-1 | S-2 触发与安全边界收口：helper 自身复核 `compile()` 精确错误消息、`ast.parse` 成功、误位 future 为顶层单行且不含 `;`；仅接受非空 `moved`、改写后 compile 通过、非 future 行序列一致（按 AST future 节点行号集合比对，兼容 `from  __future__` 非常规空格；复核 R-1 修复）且幂等，任一失败返回原文/空列表 | D-2 收口；多行/分号/`import __future__`/其它 SyntaxError 反例及双空格正例有测试 |
| V-2 | S-1 修复验收：修复按 `SYNTAX_REPAIR_ROUNDS` 循环计次（默认 1；置 0 关闭；复核 R-2 修复），每轮回复须非空、未截断（含 32768 升级后仍截断即拒绝）、经 `synthesize_constant_defaults` 后 `compile()` 与 `file_contract_violations` 均通过；全部轮次失败则保持原 `ModuleExtractionError(syntax_error)` fail-fast | D-1 收口；不放宽 P-268/P-375 |
| V-3 | 诊断：接受 hoist 时 `_codegen_diag["syntax_hoist"]` 记 `{file, moved_lines, before_digest, after_digest}`；接受修复时记 `_codegen_diag["syntax_repairs"]`（`{file, line, message, repaired: true}`）、`attempt_ledger` 追加 `phase="syntax_repair"`/`outcome="repaired"` 行（`round_no` 为实际成功轮次）、`steps.jsonl` 追加无 outputs 的 `syntax_repair` 进度行；均不落代码正文 | I-2 合规；不改变 `generate_file` resume 语义 |
| V-4 | S-3 规则编号取 20（承接 P-381 的 17-19）；文案按 §3.3 草案 | D-4 收口 |
| V-5 | 幂等由结构保证（重写后 `compile()` 通过即不再触发 hoist），移除不可达的递归幂等自检（复核 R-3 修复），由单测 `test_idempotent_on_already_fixed_code` 守住 | 无行为变化；少一次冗余编译 |

### 9.3 未实施与回退

- **未实施**：S-4（异常路径显式 `exit_class` 与重试分类、wrapper 捕获）、S-5（`module_failures.jsonl` syntax_error 明细、attempt 数字排序、`_accept_repair_files` compile 校验）留 P-B；C 站现场验证与 G-3/G-4 读数衔接（P-C）；D-3 仍开放。
- **回退**：`SYNTAX_HOIST_ENABLED=False` 或 `SYNTAX_REPAIR_ROUNDS=0`；删除两个 helper/常量、Phase 2 恢复旧 compile 块、删除 shared.py 规则 20 与测试文件即完全回退；无配置/schema/门禁变化。

## 10. P-387 实施记录（P-B：S-4 / S-5）

> **实施批**：P-387（T1，`feat/p387-syntax-recovery-retry-diag`，基于 P-386 提交 `38ab257`）。实施 §3.4 S-4 与 §3.5 S-5（含可选 5-d）。零新增第三方依赖；不改 `exit_codes.py` 码表、`RETRYABLE_EXIT_CLASSES`、gate_registry 与门禁清单。

### 10.1 改动清单

| # | 文件 | 改动 |
|---|---|---|
| 1 | [executor.py](../../researchclaw/pipeline/executor.py) | 新增 `_exception_exit_class`（显式异常 `exit_class` 优先 → `TimeoutError`/`ConnectionError`/常见客户端瞬态类名 → `"infra"` → 其它 `"hard_contract"`）；`_call_with_retries` 捕获 `call()` 异常并构造失败 `StageResult` 走 `should_retry`；外层 `execute_stage` `except` 同步补 `exit_class=_exception_exit_class(exc)` |
| 2 | [\_code_generation.py](../../researchclaw/pipeline/stage_impls/_code_generation.py) | `_execute_code_generation` wrapper 捕获 `ModuleExtractionError` → 返回 `StageResult(stage=Stage.CODE_GENERATION, status=StageStatus.FAILED, artifacts=(), error=str(exc), decision="retry", exit_class="hard_contract")`；其它异常继续上抛；`finally` 仍写 protocol profile |
| 3 | [code_agent.py](../../researchclaw/pipeline/code_agent.py) | `ModuleExtractionError.exit_class = "hard_contract"`；`_record_module_failure` 的 syntax_error 调用传 `details={line,message,repair_attempted,hoisted}` 写 `module_failures.jsonl`；新增 `_write_codegen_diag_summary` 在成功（`_write_blueprint_size` 后）与失败（`_record_module_failure` 内）落盘 `codegen_diag.json`（5-d）；`_accept_repair_files` 在 `ast.parse` 后用 `_syntax_error` 做 `compile()` 校验 |
| 4 | [stage_verdict.py](../../researchclaw/pipeline/stage_verdict.py) | `_attempts` 用 `re.fullmatch(r"attempt-(\d+)\.json")` 数字取最大（无匹配回退原排序），修复 `attempt-9.json` 字典序压过 `attempt-30.json` 导致 `exit_class` 误报 `ok` |
| 5 | [test_p387_syntax_recovery_retry_diag.py](../../tests/test_p387_syntax_recovery_retry_diag.py)（新） | 新增 12 例：S-4 异常分类/重试/wrapper/外层路径 8 例，S-5-b 数字排序 1 例，S-5-a/c/d 诊断与 compile 校验 3 例 |

### 10.2 行为变化（D-3 裁决与须知）

- **退出码 75→65**：S-4 落地后，`ModuleExtractionError` 经 wrapper 显式 `exit_class="hard_contract"`，runner `_record_attempt`（`classify_results`）映射为 `DATA`/退出码 **65**；此前走错误文本兜底为 `retryable`/退出码 **75**。G1b supervisor `is_retryable(65)=False`，**不再自动重启该 stage**——符合 P-247「确定性失败不整阶段重跑」的意图，属可见行为变化，已在 CHECKLIST §6 显式标注。
- **异常重试边界**：`TimeoutError`/`ConnectionError`/常见瞬态客户端异常（按 MRO 类名匹配 `TimeoutException`、`ConnectError`、`APITimeoutError`、`APIConnectionError`、`RateLimitError` 等）归 `"infra"` 并按 `max_retries` 重试；带 `exit_class` 属性的异常用其值；其它未知/确定性异常归 `"hard_contract"` 不重试。其它阶段正常返回 `StageResult` 的重试路径不变；`should_retry(None)` 历史兼容语义不变。
- **诊断落盘**：`codegen_diag.json` 成功与失败均写，内容只含 `syntax_hoist`/`syntax_repairs`/`module_failures` 摘要（行号、消息、digest），不落代码正文；`module_failures.jsonl` 的 syntax_error 行含 `line`/`message`/`repair_attempted`/`hoisted`。

### 10.3 偏差与收口

| # | 口径 | 处置 |
|---|---|---|
| V-6 | S-4 外层 `execute_stage` except 同步设置 `exit_class=_exception_exit_class(exc)`（避免非 `_invoke` 异常落回 `None`） | 比 §3.4 两处块多覆盖一处，保守方向；属独立可回退行 |
| V-7 | 瞬态异常按标准库类型 + 客户端类名集合匹配，无新增依赖；若未来接入新客户端类型名需补集合 | 已知边界，列入检查单风险项 |
| V-8 | 5-d 采用独立 `codegen_diag.json`（schema_version=1）而非并入 `blueprint_size.json` | 语义独立且不改既有 telemetry 结构 |

### 10.4 未实施与回退

- **未做（P-C）**：C 站部署 `~/arc-p387-src` 重跑 Stage 10 取现场读数与 G-3/G-4 数据。
- **回退**：移除 wrapper `except ModuleExtractionError` 块、`executor._call_with_retries` 异常捕获与 `_exception_exit_class`（含外层 except 的 exit_class 行）、`stage_verdict._attempts` 数字排序、`_accept_repair_files` 的 `_syntax_error` 校验、`_write_codegen_diag_summary` 与 syntax_error `details` 传参、测试文件；无配置/schema/门禁变化。

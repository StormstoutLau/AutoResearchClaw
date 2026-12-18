---
id: arc-stage10-generation-resume-gates-IMPLEMENTATION
type: design
version: 1.3
status: verified
date: 2026-12-18
depends: [arc-stage10-generation-resume-gates-DESIGN, arc-stage10-generation-resume-gates-RESEARCH]
upstream: arc-stage10-generation-resume-gates-DESIGN
---

# 实施：Stage 10 生成期续跑复用、逐文件运行期验证与能力感知预算

> **Feature**: arc-stage10-generation-resume-gates（P-388 设计 → P-389 T1 实施）
> **创建日期**: 2026-12-18
> **状态**: verified（P-389 已按 §4 实现并完成 Step 9 红→绿、Step 10 ADD 审查验收（0 P1）与 C-31 C 站现场验证）
> **修订**: v1.1（2026-12-18，P-389 实施：新增 §9 实施记录、偏差登记与红→绿/回归读数）；v1.2（2026-12-18，Step 10 ADD 审计：新增 V-8..V-11、F-1/F-6 修复与复审读数）；v1.3（2026-12-18，C-31 C 站现场验证读数）
> **Spec 步骤**: Step 5-6 / Step 9（实施计划与 TDD 实现）；Step 10 审查验收与 C-31 现场验证均已完成（见 CHECKLIST §8/§9）
> **基于设计**: [DESIGN.md](./DESIGN.md) §3-§4、§9（v1.2）
> **基于调研**: [RESEARCH.md](./RESEARCH.md) §3-§4

---

## 1. 实施概述与边界

本实施计划覆盖 P-388 设计的五个可独立回退单元，拟在一个 T1 实施批（P-389）中按 **P-A → P-B → P-C** 的检查点顺序落地：

- **S-1**：蓝图断点复用与最终入账（`_try_resume_blueprint` + `_finalize_blueprint`）
- **S-2**：逐文件轻量运行期 smoke（初始 `observe`，可配置 `enforce`）
- **S-3**：能力感知输出预算起步（`ladder_start_for_role` + 运行内黏性升级 + `ladder_history`）
- **S-4**：文件级失败隔离与续跑预算（复用 P-266 journal，补齐复用/失败诊断，先验证 attempt 连续性）
- **S-5**：生成效率诊断扩展（`codegen_diag.json` schema v2：`phase_timings`/`ladder_history`/`resume`/`file_sizes`）

**边界与约束（实施时始终成立）**：

- Python 下限 `requires-python >= 3.11`（[pyproject.toml](../../pyproject.toml)）；仅使用 stdlib（`ast`/`subprocess`/`tempfile`/`dataclasses`/`json`/`hashlib`/`pathlib`/`time`）与仓内既有的 PyYAML / `steps.jsonl` / `ModelLimits` / `agent_sandbox`，**零新增第三方依赖**。
- 不改 `exit_codes.py` 码表、`RETRYABLE_EXIT_CLASSES`、`gate_registry`、pre-commit/CI 门禁；不改 P-268 compile 门判据、P-314/P-315 蓝图紧凑/分段算法、P-375 截断拒绝、P-384 probe 事务预验/回归、P-386/P-387 语法恢复/`ModuleExtractionError`→`hard_contract` 语义。
- 本批（P-388）仍为 T3 / Layer-0 文档批；本文件是实施前 Step 5 产物，**不包含代码改动、测试读数或验收结论**，所有待执行项在下文明确标注。

## 2. 任务拆解与实施顺序

> 一份文档含 5 个独立能力（≥3），按依赖关系拆成 3 个检查点；每个单元可独立关闭/回退。

| 阶段 | 单元 | 主要文件 | 依赖 | 主要验证读数 |
|---|---|---|---|---|
| **P-A** | S-1 + S-5 基础诊断 | `code_agent.py`、`tests/test_p388_generation_resume_gates.py` | 无（S-5 先提供 `resume`/`phase_timings` 观测） | 同输入重入 Phase 1 零 LLM 调用；`steps.jsonl` final 摘要 == 磁盘 canonical；`codegen_diag.json` 在 happy path 存在且无代码正文 |
| **P-B** | S-3 + S-2（observe） | `researchclaw/llm/limits.py`、`code_agent.py`、测试 | S-5（`ladder_history`/`file_smoke` 诊断） | 蓝图/模块截断升级次数下降；未知 limits 行为不变；S-2 observe 不改变阶段结果、记录 pass/deferred/fail |
| **P-C** | S-4 + S-2（enforce 评估） | `code_agent.py`（必要时 runner/journal 边界）、测试 | S-1 + S-5 + P-B | attempt/stage 重试 journal 连续性结论；复用命中读数；失败文件不重复成功模块；enforce 仅按配置启用 |

## 3. 改动清单（计划）

| # | 文件 | 计划改动 |
|---|---|---|
| 1 | [code_agent.py](../../researchclaw/pipeline/code_agent.py) | 新增常量 `BLUEPRINT_RESUME_ENABLED=True`、`FILE_SMOKE_GATE="observe"`、`FILE_SMOKE_TIMEOUT_SEC=15`、`LADDER_START_POLICY_ENABLED=True`；新增 `_latest_blueprint_done`（L~891 前）、`_try_resume_blueprint`、`_finalize_blueprint`；`_phase1_blueprint`（[L891-L1042](../../researchclaw/pipeline/code_agent.py#L891-L1042)）入口插入 resume、结束处统一 finalize；`_chat_with_ladder`（[L4870-L4900](../../researchclaw/pipeline/code_agent.py#L4870-L4900)）增加 role/历史记录；`_phase2_sequential_generate`（[L2148](../../researchclaw/pipeline/code_agent.py#L2148)）接入 `_file_smoke_check`；`_write_codegen_diag_summary`（[L1710-L1739](../../researchclaw/pipeline/code_agent.py#L1710-L1739)）升 schema v2 并始终落盘；`_record_module_failure`/`_try_resume_module` 诊断字段 |
| 2 | [limits.py](../../researchclaw/llm/limits.py) | 新增纯函数 `ladder_start_for_role(role, limits, *, est_output_tokens=0, sticky_floor=0)` 与 `BLUEPRINT_START_FLOOR=32_768`（放在 [L158-L174](../../researchclaw/llm/limits.py#L158-L174) `output_ladder` 附近）；不改 `output_ladder` 现有语义 |
| 3 | `tests/test_p388_generation_resume_gates.py`（新，待 Step 9 创建） | 计划新增 ~25 例（见 §5 fixture 矩阵）：S-1 6 例、S-5 3 例、S-3 5 例、S-2 6 例、S-4 4 例；全部用 tmp_path/ScriptedClient/FakeLLM，无网络/LLM 实调 |
| 4 | 文档/记录 | 实施完成后：DESIGN 增实施记录、CHECKLIST 填实测读数与结论、PROGRESS 加 P-389 行、P-389 session 5/5、P-388 session digest 重绑；本文件当前为 Step 5 先行版 |

## 4. 接口与实现细节（签名 + 回退点）

### 4.1 S-1 蓝图断点复用与最终入账

```python
# code_agent.py 模块级
BLUEPRINT_RESUME_ENABLED = True

def _latest_blueprint_done(steps: list[dict[str, Any]]) -> dict[str, Any] | None:
    """反向扫描 step_id=='blueprint'、status=='done'、未截断且 outputs 非空的最新行。"""

# CodeAgent 方法
def _try_resume_blueprint(
    self, *, inputs_digest: str, prompt_version: str,
) -> tuple[str, dict[str, Any]] | None: ...

def _finalize_blueprint(
    self, arch_spec: str, blueprint: dict[str, Any], *,
    inputs_digest: str, prompt_version: str,
) -> None: ...
```

- **实现要点**：
  1. `_phase1_blueprint` 在构造完 `sp`（含 domain context/skills 注入、得到 `prompt_version`）后、任何 `_chat_with_ladder` 之前调用 `_try_resume_blueprint`；命中则直接返回并记 `_codegen_diag["resume"]["blueprint"]={"hit": True, "reason": "digest_match"}`，不发起模型调用。
  2. `_try_resume_blueprint` 严格顺序：`BLUEPRINT_RESUME_ENABLED` 且 `resume_from_journal` → 取 `steps`（`self._journal_steps` 为空时 `step_journal.load_steps(self._stage_dir)`）→ `_latest_blueprint_done`（不直接用 `step_journal.last_done`，因其要求精确 `variant`，见 DESIGN v1.1）→ 读 `architecture_spec.yaml`（缺失则 miss）→ `step_journal.should_skip`（`files_on_disk={"architecture_spec.yaml": hash_text(yaml_text)}`、既有 `inputs_digest`/`prompt_version`/`code_version`）→ `yaml.safe_load` + `_parse_blueprint` + `_is_valid_blueprint` → 执行 `ensure_metric_declaration`/`ensure_data_entry_contract`/`ensure_train_entry_contract` → `_blueprint_source="resumed"`、`_write_blueprint_size(blueprint)` → 返回 `(yaml_text, blueprint)`。
  3. 任一失败只记 `resume={"blueprint": {"hit": False, "reason": ...}}` 并按原路径生成；`reason` 取 `no_journal`/`missing_file`/`digest_mismatch`/`invalid_blueprint`/`disabled`。
  4. 生成路径保留 `_persist_blueprint` 早期崩溃保护（[L949-L954](../../researchclaw/pipeline/code_agent.py#L949-L954)），但在所有 compact/segmented/yaml_repair/size_split/ensure_* 结束后统一调用 `_finalize_blueprint`：canonical YAML dump → 原子写 `architecture_spec.yaml` + `architecture_spec.json` → `append_step(step_id="blueprint", variant="final", status="done", inputs_digest=..., outputs={"architecture_spec.yaml": hash_text(final_yaml)}, prompt_version=...)`。替换现有 `_write_canonical_blueprint` 在 `_phase1_blueprint` 中的收口调用（[L1011](../../researchclaw/pipeline/code_agent.py#L1011)），`_write_canonical_blueprint` 保留给其他调用方或改为内部复用。
  5. `_finalize_blueprint` 同时更新内存 `self._journal_steps`（append 返回行）与 `blueprint_size.json`（若尚未写）；`resume` 命中时不要重复追加 `final` 行（避免无意义 journal 增长）。
- **回退点**：`BLUEPRINT_RESUME_ENABLED=False` 关闭 resume；删除 `_try_resume_blueprint` 调用并恢复 `_finalize_blueprint` 为原 `_write_canonical_blueprint` 即回 P-315 行为；无配置/schema/门禁变更。
- **测试关注**：journal 匹配/磁盘变更/输入变化/prompt 版本变化/无效 YAML/disabled/compact→segmented 后 final 摘要一致。

### 4.2 S-2 逐文件轻量运行期 smoke

```python
# code_agent.py
FILE_SMOKE_GATE = "observe"      # off | observe | enforce
FILE_SMOKE_TIMEOUT_SEC = 15

@dataclass(frozen=True)
class FileSmokeResult:
    status: str                  # pass | deferred | fail | skipped
    detail: str = ""
    elapsed_sec: float = 0.0

def _file_smoke_check(
    self, file_name: str, code: str, *,
    generated_files: dict[str, str], blueprint: dict[str, Any],
) -> FileSmokeResult: ...
```

- **实现要点**：
  1. 调用位置：`_phase2_sequential_generate` 单模块通过 compile 门（P-268）与契约校验（P-314/P-346）之后、把模块加入 `generated_files` 之前；`FILE_SMOKE_GATE=="off"` 直接 `skipped`。
  2. 依赖判定：从蓝图该文件 spec 的 `dependencies` 列表检查是否全部已在 `generated_files`（含当前文件自身）；未就绪则 `deferred`（`detail="dependency_not_generated"`），不阻塞。
  3. 运行方式：在 `self._stage_dir / "agent_sandbox"` 下建临时子目录（`tempfile.TemporaryDirectory(dir=...)`），写入当前文件与已生成依赖的 `.py` 文件（沿用 `_run_in_sandbox` 的路径安全校验），用 `subprocess.run([sys.executable, "-c", <script>], cwd=tmp, timeout=FILE_SMOKE_TIMEOUT_SEC, capture_output=True, text=True)` 导入模块并检查蓝图声明符号（类/函数/required_symbols 的并集）。**不执行 `__main__`**、不写 `experiment/`、不调用 LLM。
  4. 结果分类：`returncode==0` 且符号断言通过 → `pass`；`ModuleNotFoundError` 指向蓝图外未安装库/外部依赖 → `deferred`（`detail` 截断到 200 字符）；其它 import 异常/符号缺失 → `fail`；超时/启动异常 → `deferred`（`detail="timeout"`/`"sandbox_unavailable"`）；`agent_sandbox` 不可用 → `deferred`。
  5. 记录：`_codegen_diag.setdefault("file_smoke", []).append({...})`；`fail` 时通过 `_record_module_failure` 同款 JSONL 明细写 `module_failures.jsonl`（`file/reason/detail/elapsed_sec`，无代码正文）。
  6. 失败语义：`observe` 只记录不改变生成流程；`enforce` 时 `fail` 在模块边界抛出带 `details` 的 `ModuleExtractionError(reason="file_smoke_failed")`（复用 P-387 wrapper 的 `hard_contract` 分类），并阻止下游继续生成。T1 先以 observe 上线，enforce 需经 CHECKLIST 数据评估后启用。
- **回退点**：`FILE_SMOKE_GATE="off"`，或删除 `_file_smoke_check` 调用即完全回退；不修改 P-268/P-384/Phase 2.5 probe 判据。
- **测试关注**：pass、未生成依赖 deferred、外部库缺失 deferred、语法/符号 fail、observe 不阻断、enforce 抛错、off 跳过、超时降级。

### 4.3 S-3 能力感知输出预算起步

```python
# limits.py
BLUEPRINT_START_FLOOR = 32_768

def ladder_start_for_role(
    role: str,                        # "blueprint" | "codegen" | "repair" | "generic"
    limits: ModelLimits | None,
    *,
    est_output_tokens: int = 0,
    sticky_floor: int = 0,
) -> int:
    """返回该角色的起始 max_tokens，clamp 到 [default, max_output_tokens]；未知 limits 回退默认。"""

# code_agent.py
LADDER_START_POLICY_ENABLED = True

def _chat_with_ladder(
    self, system: str, user: str, *,
    start: int = DEFAULT_OUTPUT_TOKENS,
    extra_body: dict[str, Any] | None = None,
    label: str = "response",
    role: str = "generic",             # 新增，用于 ladder_history
) -> tuple[Any, int]: ...
```

- **实现要点**：
  1. `ladder_start_for_role` 规则：
     - `limits is None` 或 `limits.source in ("default", "fallback")`（未知端点）→ 返回 `DEFAULT_OUTPUT_TOKENS`（8,192），完全保持 pre-P-240 行为；
     - `role=="blueprint"`：`floor = max(BLUEPRINT_START_FLOOR, sticky_floor)`，`start = min(cap, max(default, floor))`；
     - `role=="codegen"`：`est = max(0, est_output_tokens)`，`start = min(cap, max(default, int(est * 1.2), sticky_floor))`（`est==0` 时只用 default/sticky）；预算估算复用 `blueprint_size`/`file_spec` 的 `est_lines`（不引入新依赖）；
     - `role=="repair"`：沿用调用方传入的失败 `budget`（不重算），只记录；
     - 最终 clamp 到 `[default, max_output_tokens]`；未知 `cap<=0` 时用 `UNKNOWN_LIMITS` 保守值。
  2. `_phase1_blueprint` 的 `_start`（[L930-L935](../../researchclaw/pipeline/code_agent.py#L930-L935)）改用 `ladder_start_for_role("blueprint", self._model_limits(), sticky_floor=self._ladder_sticky.get("blueprint", 0))`；模块生成 `_start`（[L2298-L2304](../../researchclaw/pipeline/code_agent.py#L2298-L2304)）用 `role="codegen"` + 由该文件 `est_lines`/`BLUEPRINT_MAX_OUTPUT_TOKENS` 估算 `est_output_tokens`；`LADDER_START_POLICY_ENABLED=False` 时全部回退 `default_output_tokens or DEFAULT_OUTPUT_TOKENS`。
  3. 运行内黏性升级：`_chat_with_ladder` 收到 `resp.truncated=True` 且尚未到 cap 时，更新 `self._ladder_sticky[role] = min(cap, next_rung)`；同 role 后续调用 `_start` 使用该 floor（不重复从低档试探）。
  4. 每次 `_chat_with_ladder` 调用（含 0 次升级）追加 `ladder_history`：`{label, role, start, rungs: steps, budget, truncated_count, calls, elapsed_sec}`（用 `time.perf_counter()` 包裹；不强制输出 token 数，取不到则省略）；保存在 `_codegen_diag` 并由 S-5 落盘。
  5. `output_ladder` 函数与 `ModelLimits` 解析逻辑不改；只在调用侧选择更高 `start`，保证所有请求 ≤ cap。
- **回退点**：`LADDER_START_POLICY_ENABLED=False` 恢复固定 `default` 起步；`BLUEPRINT_START_FLOOR` 可调（改回 8192 即原行为）；不修改 `output_ladder`/`limits.py` 既有函数。
- **测试关注**：已知 endpoint 64k cap 时 blueprint 起步 32768；unknown/default limits 保持 8192；unknown cap 不超过；codegen 估算 clamp；截断后黏性升级且 ≤ cap；`ladder_history` 记录字段；policy off 恢复。

### 4.4 S-4 文件级失败隔离与续跑预算

```python
# code_agent.py（复用现有接口与 journal，不新增公开 API）
FILE_GENERATION_FAILURE_CLASSES = (
    "syntax_error", "contract_violation", "truncated",
    "file_smoke_failed", "exception",
)
```

- **实现要点**：
  1. **前置验证**：T1 编码前用本地 fixture/只读检查确认 Stage 10 重试/attempt 重试是否共享同一 `stage-10/steps.jsonl`；结论写入 CHECKLIST（如 attempt 目录隔离，先做最小 journal 汇聚/复制，遵守摘要纪律，不改 `checkpoint` 公开语义）。
  2. 依赖 S-1：蓝图 resume 成功后 `file_spec_str`/`dep_code` 摘要稳定；在 `_try_resume_module` 调用处（[L2254-L2269](../../researchclaw/pipeline/code_agent.py#L2254-L2269)）记录 `resume["files"].append({"file": file_name, "hit": True/False, "reason": "digest_match"/...})`；不修改 `should_skip` 判据（[step_journal.py L238-L273](../../researchclaw/pipeline/step_journal.py#L238-L273)）。
  3. 失败分类：在 `_record_module_failure` 的 `details` 中补 `failure_class`（语法/契约/截断/`file_smoke_failed`/exception 映射）；`module_failures.jsonl` 与 `codegen_diag` 均不含代码正文；保留 `status="failed"` 行（`should_skip` 本来不可复用）。
  4. 汇总字段：`resume["files"]`、`file_smoke`、`ladder_history` 汇总由 S-5 统一落盘；不新增隐式 stage 重试、不改变失败抛出/退出码/`resume_from_journal=False` 行为。
- **回退点**：删除新增汇总字段/记录逻辑，或 `resume_from_journal=False`；不触碰 `_try_resume_module`/`should_skip` 既有逻辑。
- **测试关注**：journal 跨 attempt 复用（若共享）、失败文件不复用、`resume` 命中记录、`resume_from_journal=False` 全量行为、failure class 写入。

### 4.5 S-5 生成效率诊断扩展

```python
# code_agent.py
CODEGEN_DIAG_KEYS = (
    "syntax_hoist", "syntax_repairs", "module_failures",
    "phase_timings", "ladder_history", "resume", "file_sizes",
)

def _write_codegen_diag_summary(self) -> None: ...
```

- **实现要点**：
  1. `_codegen_diag` 初始化新增 `phase_timings={}`, `ladder_history=[]`, `resume={"blueprint": {}, "files": []}`, `file_sizes=[]`; 保留既有 `syntax_hoist`/`syntax_repairs`/`module_failures`。
  2. 计时：`_phase1_blueprint` 入口/返回记 `phase1_sec`；`_phase2_sequential_generate` 入口/结束记 `phase2_sec` + `per_file`（复用 `time.perf_counter()`，失败也记录）；`phase25_sec`/`repair_sec` 如能在现有阶段收口处获得则记录，否则留空。
  3. `file_sizes`：在 `_write_blueprint_size`（[L1676-L1708](../../researchclaw/pipeline/code_agent.py#L1676-L1708)）已有 planned `est_lines` 基础上，生成/恢复模块后补充 `actual_lines`/`est_tokens`（`len(code.splitlines())`、按既有 `CHARS_PER_TOKEN=3.0` 估算），只记录数值。
  4. `_write_codegen_diag_summary` 改为**始终写盘**（即使扩展键为空结构也写 `{"schema_version": 2, ...}`），使用 tmp+replace 原子替换；保留现有成功/失败调用点并补 Phase 1 结束、Phase 2 每文件完成后的 best-effort 调用；`OSError` 只 warning，不破坏生成。
  5. 不含模型原文/提示/代码正文；`ladder_history` 只含 label/role/数值；测试断言 JSON 中无生成代码片段。
- **回退点**：删除新增键并恢复 `if not payload: return`（P-387 行为）；不改变既有 `syntax_*` 键语义。
- **测试关注**：happy path（无语法恢复键）也生成 schema v2 文件；字段存在且类型正确；原子写失败不影响阶段；无代码正文；旧读者忽略未知键。

## 5. TDD 计划（Step 9，待执行；当前无测试读数）

> 遵循 Step 9：先写会失败的测试（红），再写实现（绿）；下表仅为 fixture 矩阵与预期失败点，**不预填结果**。

| 用例组 | 测试名（计划） | fixture / 输入 | 预期红（实现前） | 预期绿（实现后） |
|---|---|---|---|---|
| S-1 | `test_blueprint_resume_hits_when_journal_and_disk_match` | tmp `stage-10/`：journal `blueprint` done + 匹配 canonical YAML + FakeLLM（调用即抛） | `_try_resume_blueprint` 不存在/未调用 → 失败 | FakeLLM 未被调用，返回同一蓝图，`resume.blueprint.hit=True` |
| S-1 | `test_blueprint_resume_rejects_digest_mismatch` | journal 摘要与磁盘 YAML 不一致 | 失败 | 不命中并走模型生成，`reason="digest_mismatch"` |
| S-1 | `test_blueprint_resume_rejects_invalid_yaml` | journal/磁盘摘要匹配但 YAML 无效或文件 <2 | 失败 | 不命中，`reason="invalid_blueprint"` |
| S-1 | `test_blueprint_finalize_journal_matches_canonical_disk` | Phase 1 走 compact 或 segmented 路径 | 无 final 行/摘要不一致 → 失败 | `final` 行输出摘要 == 磁盘 canonical YAML sha256 |
| S-1 | `test_blueprint_resume_disabled_keeps_old_path` | `BLUEPRINT_RESUME_ENABLED=False` | 失败 | 照常调用 LLM，无 resume |
| S-1 | `test_latest_blueprint_done_scans_any_variant` | journal 依次 `first/retry/final` | helper 不存在 → 失败 | 取最新 done 行；忽略 failed/truncated |
| S-5 | `test_codegen_diag_written_on_happy_path_schema_v2` | 无语法恢复的生成流程 | 当前三键为空不写 → 失败 | 文件存在，`schema_version=2`，含 `phase_timings`/`ladder_history`/`resume`/`file_sizes` |
| S-5 | `test_codegen_diag_contains_no_code_body` | 生成模块内容含唯一 marker | 失败 | JSON 中不出现 marker/模型原文 |
| S-5 | `test_codegen_diag_best_effort_write_failure` | 写盘注入 `OSError` | 失败 | 生成继续，仅 warning |
| S-3 | `test_ladder_start_for_role_blueprint_known_cap` | endpoint limits cap=65536/default=8192 | 函数不存在 → 失败 | 返回 32768（floor） |
| S-3 | `test_ladder_start_for_role_unknown_limits_keeps_default` | `UNKNOWN_LIMITS` | 失败 | 返回 8192 |
| S-3 | `test_ladder_start_never_exceeds_cap` | cap=16384 等 | 失败 | 返回值 ≤ cap |
| S-3 | `test_ladder_sticky_escalation_after_truncation` | ScriptedClient 首次 length 截断 | 失败 | 后续同 role start 升到下一 rung 且 ≤ cap；`ladder_history` 含 `truncated_count` |
| S-3 | `test_ladder_policy_disabled_keeps_default` | `LADDER_START_POLICY_ENABLED=False` | 失败 | 起步仍为 8192 |
| S-2 | `test_file_smoke_pass_with_deps_importable` | 两个可导入模块 | 失败 | `status="pass"` |
| S-2 | `test_file_smoke_deferred_when_dependency_not_generated` | 依赖不在 generated_files | 失败 | `status="deferred"` |
| S-2 | `test_file_smoke_deferred_on_missing_external_library` | import 抛出蓝图外 `ModuleNotFoundError` | 失败 | `status="deferred"` |
| S-2 | `test_file_smoke_fail_on_generated_import_error` | 生成模块 import 抛 `NameError`/`ImportError` | 失败 | `status="fail"`，写 `module_failures.jsonl` 明细（无代码正文） |
| S-2 | `test_file_smoke_observe_does_not_fail_generation` | `FILE_SMOKE_GATE="observe"` + fail 模块 | 失败 | 流程继续，仅记诊断 |
| S-2 | `test_file_smoke_enforce_raises_and_off_skips` | `enforce`/`off` 两分支 | 失败 | enforce 抛 `ModuleExtractionError`；off 返回 `skipped` |
| S-4 | `test_module_resume_records_hit_and_failure_class` | journal done 模块 + 失败模块 | 失败 | `resume.files` 命中/未命中明确；failure_class 记录 |
| S-4 | `test_failed_module_not_reused` | journal `status=failed` | 失败 | `should_skip` 不命中（既有语义守住） |
| S-4 | `test_resume_from_journal_false_disables_all` | 配置 False | 失败 | blueprint/files 均不复用 |
| S-4 | `test_stage_attempt_journal_continuity_fixture` | runner/attempt 目录 fixture（若共享） | 失败/待实测定 | 记录连续性结论；若隔离则验证汇聚方案 |

## 6. Step 6 实施文档评审（自检表）

> 按 [SPEC_PROCESS.md](../SPEC_PROCESS.md) Step 6 对齐 DESIGN 与可实施性；本表是实施前自检，不是 Step 8/10 验收结论。

| 检查项 | 结果 | 证据 / 说明 |
|---|---|---|
| DESIGN 每个机制单元在 IMPLEMENTATION 有对应实施 | 通过（计划） | S-1 §4.1、S-2 §4.2、S-3 §4.3、S-4 §4.4、S-5 §4.5；DESIGN §3 与 §4 接口逐项映射 |
| 接口签名可实现、无虚构库/函数 | 通过（计划） | 全部基于既有 `code_agent`/`step_journal`/`limits` API；`should_skip`/`append_step`/`last_done` 已在 [step_journal.py](../../researchclaw/pipeline/step_journal.py#L180-L273) 核实（`last_done` 要求精确 variant 已在 DESIGN v1.1 修正） |
| 依赖版本真实存在 | 不适用（无新增三方依赖） | `requires-python >=3.11`（[pyproject.toml](../../pyproject.toml)）；仅 stdlib + 既有 PyYAML；`subprocess.run(timeout=)`/`dataclasses`/`tempfile` 在 3.11 可用 |
| stdlib API 下限 | 通过（计划） | `subprocess.run`、`dataclasses`、`pathlib.Path`、`hashlib`、`json`、`time.perf_counter` 均 3.11 可用；不使用 3.12+ API |
| 兼容性声明 | 通过（计划） | `codegen_diag.json` 仅新增键（schema 2），旧读者忽略；`steps.jsonl` 追加 `final` 行，旧行保留；不改既有门禁/退出码/schema |
| 低效操作排除 | 通过（计划） | 见 §7 低效排除表（非空） |
| 与 DESIGN/既有证据冲突项 | 已标注 | DESIGN v1.1 修正 `last_done` variant 细节；拒绝方案（编辑协议/骨架/structured outputs/外部框架）在 DESIGN §5 明确，不在实现中重开 |

## 7. 兼容性、依赖与低效排除

| 潜在低效 | 排除措施 |
|---|---|
| S-1 每次 Phase 1 都读 journal/算 hash | 仅在 `resume_from_journal=True` 且 `BLUEPRINT_RESUME_ENABLED=True` 时执行；一次 `should_skip` 校验后立即返回或继续；不发起 LLM 调用 |
| S-1 重复解析/重复写 canonical | resume 命中只读一次 YAML + 解析 + 必要 `ensure_*` 注入；生成路径最终只由 `_finalize_blueprint` 统一写盘，避免多次 dump/覆盖 |
| S-2 每个文件都起子进程/写盘 | 仅依赖就绪且 `FILE_SMOKE_GATE != "off"` 时执行；未就绪直接 `deferred`；超时上限 15s；只写 `agent_sandbox` 临时目录，不写 `experiment/`，不调用 LLM |
| S-2 外部库缺失误报 fail | `ModuleNotFoundError` 指向非生成模块时降级 `deferred`；只有生成文件自身的 import/符号错误判 fail |
| S-3 每个文件重复从低档试探 | 运行内黏性升级（每 role 记录 floor）+ 角色化起步；无截断时不额外调用；`ladder_history` 只记录数值，开销 O(1) |
| S-3 预算超端点上限 | 所有起步/rung 由 `ModelLimits.max_output_tokens` clamp；未知 limits 直接返回 8192；不修改 `output_ladder` 既有 rung 语义 |
| S-5 每个文件频繁写 JSON | 仅用已有 best-effort 点位（Phase 1 结束、文件完成/失败、阶段收口）并以 tmp+replace 原子写；写失败只 warning，不阻塞生成 |
| S-4 重复成功模块生成 | 复用既有 `_try_resume_module` + `should_skip`（摘要/盘上文件/版本匹配）；不新增隐式重试；失败行不进入复用集合 |

## 8. 待完成步骤与回退

**执行状态（P-389 更新）**：

1. **Step 7-8**：已完成。CHECKLIST 已建立并做 Step 8 文档一致性 Review（见 [CHECKLIST.md](./CHECKLIST.md) §6/§6.1）；P-389 实施回填见 §9 与 CHECKLIST §7。
2. **Step 9 TDD 实现**：已完成。先写 `tests/test_p388_generation_resume_gates.py` 得红（collection ImportError），再改 `limits.py`/`code_agent.py` 得绿（25 passed）；详见 §9.3。
3. **Step 10 审查验收**：ADD 四阶段审计与取证矩阵已完成（见 [CHECKLIST.md](./CHECKLIST.md) §8；P1=0；F-1/F-6 修复，F-2..F-5 登记偏差 V-8..V-11）；C 站现场验证（C-31）待后续执行。
4. **C 站现场（C-31）**：按 P-A→P-B→P-C 落地后待部署验证（S-1 复用命中、phase/ladder 读数、S-2 observe 数据）；`FILE_SMOKE_GATE` 维持默认 `observe`。

**回退总则**：每单元常量开关（`BLUEPRINT_RESUME_ENABLED` / `FILE_SMOKE_GATE` / `LADDER_START_POLICY_ENABLED` / `resume_from_journal`）可独立关闭；删除新增 helper/诊断键并恢复原有 `_write_codegen_diag_summary`/`_write_canonical_blueprint` 调用即回到 P-387 行为；无配置/schema/门禁/退出码变化。

## 9. P-389 实施记录（Step 9 TDD）

> **实施批**：P-389（T1，`feat/p389-generation-resume-gates`，基于 P-387 提交 `07a955d`）。零新增第三方依赖；不改 `exit_codes.py`/`RETRYABLE_EXIT_CLASSES`/`gate_registry`/pre-commit/CI 门禁，不改 P-268/P-314/P-315/P-375/P-384/P-386/P-387 语义。

### 9.1 改动清单（实际）

| # | 文件 | 改动 |
|---|---|---|
| 1 | [limits.py](../../researchclaw/llm/limits.py) | 新增 `BLUEPRINT_START_FLOOR = 32_768` 与 `ladder_start_for_role(role, limits, *, est_output_tokens=0, sticky_floor=0)`：未知（`None`/`default`/`fallback`）返回 8192；已知端点 blueprint floor / codegen `est*1.2` / repair 沿用 / generic，最终 clamp `[default, max_output_tokens]`；`cap<=0` 用 UNKNOWN 保守 cap；`output_ladder` 未改 |
| 2 | [code_agent.py](../../researchclaw/pipeline/code_agent.py) | S-1：`BLUEPRINT_RESUME_ENABLED=True`、`_latest_blueprint_done`、`_try_resume_blueprint`、`_finalize_blueprint`；`_phase1_blueprint` 入口 resume（零 LLM），生成路径统一 finalize（canonical YAML/JSON 原子写 + `variant="final"` journal 行）；`_write_canonical_blueprint` 返回 canonical 文本；保留 `_persist_blueprint` 早期保护 |
| 3 | [code_agent.py](../../researchclaw/pipeline/code_agent.py) | S-2：`FILE_SMOKE_GATE="observe"`、`FILE_SMOKE_TIMEOUT_SEC=15`、`FileSmokeResult`、`_file_smoke_check`、`_record_file_smoke_result`；compile/契约后调用；依赖/外部库/超时/沙箱降级 `deferred`；生成模块错误 `fail` 写 JSONL 明细；observe 只记录，enforce 抛 `ModuleExtractionError(file_smoke_failed)` 并 journal failed step |
| 4 | [code_agent.py](../../researchclaw/pipeline/code_agent.py) | S-3：`LADDER_START_POLICY_ENABLED=True`、`_ladder_sticky`；`_chat_with_ladder(role="generic")` 记录 `ladder_history` + 截断后同 role 黏性升级；Phase 1 用 `blueprint` 角色、Phase 2 用 `codegen` 角色按 est_lines 估算起步；repair 沿用 budget |
| 5 | [code_agent.py](../../researchclaw/pipeline/code_agent.py) | S-4：`FILE_GENERATION_FAILURE_CLASSES`、`_failure_class_for_reason`；`_record_module_failure` JSONL 明细与 diag `module_failures` 补 `failure_class`；`_try_resume_module_detailed` 返回 `(code, reason)`，Phase 2 记录 `resume.files`；不改变 `should_skip`/failed 行既有语义 |
| 6 | [code_agent.py](../../researchclaw/pipeline/code_agent.py) | S-5：`CODEGEN_DIAG_KEYS`；`_write_codegen_diag_summary` schema v2 始终落盘（tmp+replace，OSError warning）；`phase_timings`/`ladder_history`/`resume`/`file_sizes` 常驻，`file_smoke` 与既有 syntax 键非空写入；`blueprint_size.json` 与 `file_sizes` 合并 planned/actual |
| 7 | [test_p388_generation_resume_gates.py](../../tests/test_p388_generation_resume_gates.py)（新） | 25 例（S-1 6、S-5 3、S-3 5、S-2 7、S-4 4） |
| 8 | 既有测试预期更新 | `test_blueprint_persistence.py`/`test_blueprint_size_budget.py`/`test_blueprint_yaml_repair.py`/`test_evidence_gate_hardening.py` 的 blueprint variant 列表补 `final`；`test_p387_syntax_recovery_retry_diag.py` 的 JSONL 期望行补 `failure_class="syntax_error"` |
| 9 | [boundary_registry.yaml](../../tests/boundary_registry.yaml) | 新增 `S-067` 注册 `CodeAgent._file_smoke_check#1` 子进程调用（category A / env inherit / owner P-106 / expires null），boundary coverage 17 passed |

### 9.2 口径与偏差

与 DESIGN §9.2 一致：`file_smoke` 诊断键（V-1）、S-2 写入全部已生成文件以支持传递导入（V-2）、codegen 估算公式 `est_lines*12000/400`（V-3）、既有测试预期加性更新（V-4）、enforce catch 记 failed step 不重复 JSONL（V-5）、C-24 共享 journal 连续性结论（V-6）、resume miss 原因词表（V-7）。

Step 10 ADD 审计补充：V-8（S-4 每文件汇总以 `module_failures[].failure_class` + `resume.files[].{hit,reason}` + `file_sizes` 表达；R-D13）、V-9（S-2 使用 `agent_sandbox/smoke_*` 临时目录 + `sys.executable -c`，边界 S-067；R-D14）、V-10（resume `yaml.safe_load` 快速路径 + `_is_valid_blueprint` 恒执行；R-D15）、V-11（`phase_timings` 省略 `phase25_sec`/`repair_sec`；R-D16）。审计修复：F-1 syntax repair 调用追加 `ladder_history` 条目（`role="repair"`，不改预算/升级行为）；F-6 smoke 失败 JSONL 行补 `failure_class="file_smoke_failed"`。

### 9.3 TDD 红→绿与测试读数

| 阶段 | 命令 | 读数 |
|---|---|---|
| **红**（先写测试，未实现） | `python -m pytest tests/test_p388_generation_resume_gates.py -q` | collection **ImportError**（`cannot import name 'BLUEPRINT_START_FLOOR' from researchclaw.llm.limits`，0.39 s） |
| **绿**（实现后） | 同上 | **25 passed**（3.26 s） |
| 相关回归 1（18 文件：p386/p387/p315/output_ladder/blueprint_persistence/blueprint_canonical/blueprint_size_budget/blueprint_yaml_repair/data_entry_contract/train_entry_contract/codegen_truncation/resume_handoff/step_journal/module_extraction_fallback/generation_budget_contract/progress_heartbeat/evidence_gate_hardening/p358） | `pytest ... -q` | **277 passed**（9.78 s） |
| 相关回归 2（14 文件：p384/stage10_probe_report/stage10_alignment/stage10_gates/p330_stage10_preflight/integration_probe/codegen_evidence/p303_codegen_invariants/universal_codegen_integration/context_budget/repair_guardrails_fixture/entrypoint_contract/p340_model_output_quality/stage_verdict） | `pytest ... -q` | **229 passed**（11.88 s） |
| boundary coverage | `python -m pytest tests/test_boundary_coverage.py -q` | **17 passed**（7.92 s；`S-067` 登记后） |
| 全量测试 | `python -m pytest -q` | **5463 passed, 6 failed, 111 skipped**（258.23 s）；6 项均为本机既有环境失败（`test_hitl_advanced` WinError 193、4×`test_memory_system` Keras 3/tf-keras、`test_sentinel_script_is_valid_bash` Git Bash 路径转义），与本批无关 |
| Step 10 ADD 修复（F-1/F-6） | `python -m pytest tests/test_p388_generation_resume_gates.py -q` | 红 **2 failed / 24 passed**（3.33 s）→ 绿 **26 passed**（3.12 s）；13 文件回归 **176 passed**（18.35 s） |
| **C-31 C 站现场验证** | `~/arc-runs/p389-onsite-stage10` 首轮 + 同目录直接重入 | Stage 10 **5462.2 s vs p387 11896.0 s（-54.1%）**；blueprint `final` 摘要==磁盘 canonical；`file_smoke` 5/5 pass；重入 blueprint hit（0.016 s）+ 4/5 模块 hit（1–3 ms，main.py 失配未复用）；详见 CHECKLIST §9 |

### 9.4 未覆盖与回退

- **C-31 C 站现场验证（2026-12-18，已完成）**：commit `73450bc` 部署 `~/arc-p389-src`；run `~/arc-runs/p389-onsite-stage10` 首轮 `codegen_diag.json`（schema v2）与 p387 基线对比 + 同目录直接重入复核；读数见 CHECKLIST §9。`FILE_SMOKE_GATE` 保持 `observe`，enforce 待后续现场数据评估；`phase25_sec`/`repair_sec` 仍无既有收口点位未写入。
- **Step 10 审查验收（2026-12-18）**：ADD 四阶段 + 取证矩阵见 CHECKLIST §8；P1=0；F-1/F-6 已修复并复审；F-2..F-5 登记为 V-8..V-11。
- **回退**：按 DESIGN §9.4/§8.2；各常量开关可独立关闭，删除新增 helper/诊断键并恢复旧 `_write_codegen_diag_summary`/`_write_canonical_blueprint` 调用即回 P-387 行为。

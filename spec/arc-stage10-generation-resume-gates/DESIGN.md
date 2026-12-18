---
id: arc-stage10-generation-resume-gates-DESIGN
type: design
version: 1.4
status: draft
date: 2026-12-17
depends: [arc-stage10-generation-resume-gates-RESEARCH]
upstream: arc-stage10-generation-resume-gates-RESEARCH
---

# 设计：Stage 10 生成期续跑复用、逐文件运行期验证与能力感知预算

> **Feature**: arc-stage10-generation-resume-gates（P-388 立项批，T3 / Layer-0；P-389 实施 T1 S-1..S-5）
> **创建日期**: 2026-12-17
> **状态**: draft（P-388 立项批设计定稿；P-389 已实施 S-1..S-5 并完成 Step 10 ADD 审查验收（0 P1）与 C-31 C 站现场验证见 §9；实施文档见 [IMPLEMENTATION.md](./IMPLEMENTATION.md)，验收清单见 [CHECKLIST.md](./CHECKLIST.md)）
> **修订**: v1.1（2026-12-18，Step 5 实施文档对齐：`step_journal.last_done` 需精确 `variant`，S-1 改为本地 helper 反向扫描 `step_id=="blueprint"` 的最新 done 行，兼容 `first/retry/final`）；v1.2（2026-12-18，P-389 实施 S-1..S-5：新增 §9 实施记录、偏差与实测读数）；v1.3（2026-12-18，Step 10 ADD 审计：补 V-8..V-11、F-1/F-6 修复与复审读数）；v1.4（2026-12-18，C-31 C 站现场验证：补现场读数与 p387 对比）
> **Spec 步骤**: Step 3-4（设计）；Step 9-10（P-389 实施与验收）
> **基于调研**: [RESEARCH.md](./RESEARCH.md)

---

## 1. 设计目标

把 P-387 现场暴露的 Stage 10「生成期成本与失败粒度」问题，收敛为五个可独立回退的机制单元：**S-1 蓝图断点复用与最终入账、S-2 逐文件轻量运行期 smoke、S-3 能力感知输出预算起步、S-4 文件级失败隔离与续跑预算、S-5 生成效率诊断扩展**；本批只落调研与设计，不改生产代码、不改门禁。

目标不是重写生成协议，而是补齐 p387 现场已证实的四个缺口：蓝图 journal 与磁盘不一致/无 resume 入口、预算固定从 8192 起步、运行期问题发现晚、happy path 缺诊断；同时明确拒绝与既有证据冲突的默认化方案（编辑协议/骨架/结构化输出）。

## 2. 设计依据

### 2.1 调研结论到设计决策

| 调研发现（RESEARCH） | 设计决策 | 依据 |
|---|---|---|
| §3.1.1：p387 蓝图 Phase 1 花费 30m56s（3 次调用）；`steps.jsonl` blueprint 摘要 `d330acf9…` 与磁盘 canonical `a9c99fc7…` 不一致；`_phase1_blueprint` 无读取蓝图 journal/磁盘入口，每次重入重新规划；后续模块 digest 以新蓝图输入计算 | **S-1**：`_try_resume_blueprint` + 最终蓝图统一入账（`_finalize_blueprint`），校验 inputs/prompt/code version/磁盘摘要/schema 合法性；失败严格回退生成 | RESEARCH §3.1.1、§3.1.2、§3.2.1、§3.3；S-1、S-2、S-4 |
| §3.1.1：p387 Phase 2 6 文件 73m08s，7 次截断升级；`main.py` 832 行、1462s；Phase 2 只有 compile/契约，运行期 import/entry/probe 在 Phase 2.5 才执行（22:49 后才暴露修复周期） | **S-2**：模块生成/恢复后做轻量运行期 smoke（依赖就绪时 import + 必需符号可见性；未生成依赖 `deferred`；子进程/超时隔离）；初始 `observe`，可配置 `enforce`；不替代 probe 主门 | RESEARCH §3.1.1、§3.1.2、§3.2.1、§3.2.3；S-4、S-11 |
| §3.1.1/§3.1.2：ModelLimits 已知 `default=8192`/`cap=65536`，但 `_phase1_blueprint` 与模块生成都固定 `start=default`；`output_ladder` 仅追加 rungs；p387 蓝图 2 次截断 + 模块 7 次截断升级 | **S-3**：角色化输出起步预算（blueprint/planning、codegen、repair），由 `ModelLimits`、模块计划估算与本次运行截断历史决定；不超 `cap`；未知端点回退现状；记录 ladder history | RESEARCH §3.1.1、§3.1.2、§3.2.2；S-1、S-8 |
| §3.1.2/§4.3：P-266 `resume_from_journal` 默认 True，但仅模块 `generate_file` 有复用入口；无蓝图复用；attempt/stage 重试的 journal 目录连续性尚未实测 | **S-4**：在 S-1 稳定蓝图摘要基础上，保持已有模块复用链路；显式登记文件级失败分类与复用命中；T1 先验证 attempt 重试是否共享 stage-10 journal，再决定是否需要汇入/复制；不新增隐式 stage 重试 | RESEARCH §3.1.2、§6.4；[intra-stage-checkpoint DESIGN](../arc-stage10-intra-stage-checkpoint/DESIGN.md) |
| §3.1.1/§3.1.2：`_write_codegen_diag_summary` 仅在 `syntax_hoist`/`syntax_repairs`/`module_failures` 非空时写；p387 成功路径无 `codegen_diag.json`，无 phase timing/ladder/resume/size 数据 | **S-5**：扩展 `codegen_diag.json`（始终落盘，含 `phase_timings`/`ladder_history`/`resume`/`file_sizes`，保留既有 syntax 键；不含代码正文） | RESEARCH §3.1.1、§3.1.2、§3.3；P-387 S-5-d |
| §3.2.2/§4.2：Aider/搜索-替换 vs Diff-XYZ 小模型收益有限；P-237 AB 基线否决骨架默认、P-315 D-315-1 拒 structured outputs、P-235 拒 diff 补丁 | **非目标**：不默认采用初始生成 SEARCH-REPLACE/diff；不重开骨架；不引入 Pydantic/provider structured outputs；不引入外部 agent 框架/语法解码/新依赖 | RESEARCH §2.5、§3.2.2、§4.2、§6.5；[P-237 AB_BASELINE](../arc-stage10-skeleton-generation/AB_BASELINE.md)、[P-315 D-315-1](../arc-stage10-blueprint-segmentation/DESIGN.md) |
| §3.2.5：外部科研 agent benchmark 只提供任务/瓶颈证据，无现成科学有效性护栏 | 本批不混入 P-378 评测场景护栏；其 golden/回归测试另行维护 | RESEARCH §3.2.5；[arc-eval-scenario-guardrails](../arc-eval-scenario-guardrails/DESIGN.md) |

### 2.2 相关 ADR

| ADR | 决策 | 对本设计的影响 |
|---|---|---|
| ADR-0010（吸收三问，规范内联于 [SPEC_PROCESS.md](../SPEC_PROCESS.md) §自包含口径） | 放哪层 / 激活条件 / 未激活副作用 = 0 | 本设计属 Layer-1 运行时行为增强（CodeAgent Phase 1/2 复用、验证、预算、诊断），由后续 T1 实施批激活；本批零代码，不 import/不启动/不扫描，既有行为不变 |
| P-266 / B-33 续跑 ADR（[intra-stage-checkpoint DESIGN](../arc-stage10-intra-stage-checkpoint/DESIGN.md) D-4..D-11） | 步骤身份复合键；账本只存 sha256 摘要；失败/空 outputs 不可复用；盘上文件缺失/变更即 cache miss | S-1/S-4 必须沿用同一 `steps.jsonl` 语义：蓝图最终入账记录 final digest；复用前校验盘上摘要/输入/版本；不新增第二套 journal |
| P-240 模型能力表（[limits.py](../../researchclaw/llm/limits.py#L1-L19)） | 端点能力注册，未知端点保守 8192/32768；调用不得超 cap | S-3 必须以 `ModelLimits.max_output_tokens` 为硬上限；未知 limits 回退 pre-P-240 ladder |
| P-268 compile 门（[filename-echo-compile-gate DESIGN](../arc-stage10-filename-echo-compile-gate/DESIGN.md)） | 模块边界 compile/AST 校验 fail-fast | S-2 是 compile 之后、probe 之前的新增轻量运行期检查，不修改/放宽 compile 判据 |
| P-315 蓝图分段（[DESIGN](../arc-stage10-blueprint-segmentation/DESIGN.md) T-1..T-4） | 只在 ladder 升级后分段；happy path 零额外调用；不做 provider structured outputs | S-1 的 resume 必须与 segmented/compact/split 产物共存；最终入账覆盖所有路径；S-3 只改起步预算，不改分段触发条件 |

### 2.3 职责边界

- **职责内**：Stage 10 CodeAgent Phase 1 蓝图复用/最终入账；Phase 2 模块生成后的轻量运行期 smoke 与文件级失败记录；模型输出预算起步与 ladder 历史；`codegen_diag.json` 生成效率诊断扩展；与 `steps.jsonl`/checkpoint 的续跑衔接。
- **职责外**：P-268 compile 门判据、P-314/P-315 蓝图紧凑/分段算法、P-236/P-235 修复与续写协议、P-237 骨架、P-375 截断防护、P-384 probe 事务预验/回归、P-378 评测场景护栏、P-386/P-387 语法恢复/exit_class、门禁清单与退出码映射表；本批零代码、零门禁。

## 3. 机制设计（单元切分）

### 3.1 S-1 蓝图断点复用与最终入账

- **落点**：[code_agent.py `_phase1_blueprint`](../../researchclaw/pipeline/code_agent.py#L891-L1042) 入口与结束处；[`_persist_blueprint`](../../researchclaw/pipeline/code_agent.py#L1589-L1625)；`_try_resume_module`（[L1994-L2028](../../researchclaw/pipeline/code_agent.py#L1994-L2028)）作为接口参照。
- **恢复算法**（在发起任何蓝图 LLM 调用前）：
  1. 读取本阶段 `steps.jsonl`，用本地 helper `_latest_blueprint_done(steps)` 反向扫描 `step_id=="blueprint"`、`status=="done"` 且 `truncated` 为假的最新行（兼容任意 variant：`first/retry/yaml_repair/size_split/final`；`step_journal.last_done(steps, "blueprint")` 需精确 `variant`，不能直接取任意 variant），且 `outputs` 非空。
  2. 校验 `inputs_digest`（topic/exp_plan/metric 的既有摘要）、`prompt_version`（architecture_planning 子 prompt version）、`code_version` 与当前一致。
  3. 读取磁盘 `architecture_spec.yaml`（必要时 `architecture_spec.json`），校验其 sha256 与 journal 最终输出摘要一致；缺文件/缺失摘要/不一致 → 不复用。
  4. `yaml.safe_load` + `_parse_blueprint` + `_is_valid_blueprint` 校验；通过后再执行既有确定性契约注入（`ensure_metric_declaration`/`ensure_data_entry_contract`/`ensure_train_entry_contract`，见 [L1627-L1645](../../researchclaw/pipeline/code_agent.py#L1627-L1645)），恢复 `_blueprint_source="resumed"`，写 `blueprint_size.json`（重算 planned），记录诊断 `resume={"blueprint": True, "reason": "digest_match"}`。
  5. 任一校验失败 → 记录 `resume={"blueprint": False, "reason": ...}` 并走原生成路径；**不静默使用坏/旧蓝图**。
- **最终入账（修复当前 digest mismatch）**：
  - 在所有蓝图改写链结束处（`compact`、`segmented`、`yaml_repair`、`size_split`、canonical dump、`ensure_*` 注入之后）调用 `_finalize_blueprint(arch_spec, blueprint, inputs_digest, prompt_version)`：
    - 原子写 `architecture_spec.yaml`（canonical YAML）、`architecture_spec.json`；
    - 追加一条 `step_id="blueprint"`、`variant="final"`、`status="done"` 的 journal 行，`outputs={"architecture_spec.yaml": hash_text(final_yaml)}`；
    - 旧 `variant="retry"` 行保留为历史，最终 `last_done` 为 `final`，与磁盘一致。
  - 若 T1 认为追加行会增加 journal 长度，可在实现时改为更新最新 blueprint 行（但必须保证 `last_done` 返回 final 摘要）；本设计倾向追加 `final` 行，保持 append-only journal 纪律。
- **边界**：只在 `resume_from_journal=True` 时启用；不改变 `inputs_digest` 口径；不改变 compact/segmented/split 算法与触发条件；`blueprint` 复用不发起模型调用；不写入代码正文。
- **诊断/回退**：`_codegen_diag["resume"]` 与 `phase_timings.phase1_sec`；回退删除 `_try_resume_blueprint` 调用/`_finalize_blueprint` 改回 `_persist_blueprint` 即可恢复 P-315 原行为；开关 `BLUEPRINT_RESUME_ENABLED=True`。
- **预期读数**：同输入重入时 Phase 1 30m56s → 0 模型调用；p387 类 digest mismatch 不再出现；模块复用不再因新蓝图文本漂移而全量 miss（E2 推断，T1 验证）。

### 3.2 S-2 逐文件轻量运行期 smoke

- **落点**：Phase 2 模块生成/恢复后、写入 `generated_files`/继续下一个文件之前；[`_phase2_sequential_generate`](../../researchclaw/pipeline/code_agent.py#L2148) 内、compile 门与契约检查之后。
- **检查分级**（始终零新增第三方依赖）：
  1. **静态层（已有）**：`compile(code)`（P-268）与 `file_contract_violations`（P-314/P-346）。
  2. **运行期层（S-2 新增）**：仅当该文件的蓝图依赖均已生成并存在于 `generated_files` 时，在隔离临时目录（复用 `agent_sandbox` 目录/子进程工厂与超时，默认 10–15s）写入**仅该文件 + 依赖模块**，执行 `python -c "import <module>; assert hasattr..."` 风格检查：
     - 导入成功且蓝图声明的必需符号可见 → `file_smoke=pass`；
     - 依赖未就绪/外部库缺失/非 import 侧可判定 → `file_smoke=deferred`（记录原因，不阻塞）；
     - import 失败或必需符号缺失 → `file_smoke=fail`，明细写入 `module_failures.jsonl`（`file/reason/detail/elapsed_sec`）并记诊断；不记录代码正文。
  3. 不执行 `if __name__ == "__main__"` 逻辑；不运行训练/探测；不改写 `experiment/` 正式目录。
- **失败语义**：
  - 初始开关 `FILE_SMOKE_GATE="observe"`（默认）：只记录诊断/失败明细，不改变既有生成继续/失败流程；
  - `FILE_SMOKE_GATE="enforce"`（T1 后续可选）：`fail` 立即终止当前模块（触发既有失败记录/`ModuleExtractionError` 或局部修复接口，具体由 T1 核对是否复用语法修复路径；不得绕过 P-268 compile 门），且不得让下游依赖继续生成。T1 可先在本地/现场验证误报率后再决定默认值。
- **边界**：不替代 Phase 2.5 `smoke`/`entry_contract`/`probe`（[_code_generation.py](../../researchclaw/pipeline/stage_impls/_code_generation.py#L5006-L5045)）；不改变 probe/回归语义；`agent_sandbox` 不可用时 `deferred`；不与 P-384 事务预验冲突（那是候选写盘前的 probe 预验）。
- **诊断/回退**：`module_failures.jsonl` + `codegen_diag.json` (`file_smoke`)；`FILE_SMOKE_GATE="off"` 或删除调用块即可完全回退（P-388 之前行为）。

### 3.3 S-3 能力感知输出预算起步

- **落点**：`_chat_with_ladder`（[code_agent.py L4870-L4900](../../researchclaw/pipeline/code_agent.py#L4870-L4900)）与两个调用点：Phase 1 `_start`（[L930-L935](../../researchclaw/pipeline/code_agent.py#L930-L935)）、Phase 2 模块 `_start`（[L2298-L2304](../../researchclaw/pipeline/code_agent.py#L2298-L2304)）；能力输入来自 [`ModelLimits`/`output_ladder`](../../researchclaw/llm/limits.py#L44-L63)（[L158-L174](../../researchclaw/llm/limits.py#L158-L174)）。
- **角色策略**（常量可调、可回退）：
  - `role="blueprint"`：`start = min(cap, max(default, BLUEPRINT_START_FLOOR))`；已知 `cap >= 32768` 时至少 `32768`，若本次运行/历史记录 blueprint 在 32768 仍截断则直接 `min(cap, 65536)`（即从下一档起步）；未知 limits 保持 `default`。
  - `role="codegen"`：从 `blueprint_size`/`est_lines` 推导 `est_tokens`（复用已有 `CHARS_PER_TOKEN=3.0`/行估算或 `BLUEPRINT_MAX_OUTPUT_TOKENS`），`start = clamp(est_tokens_with_margin, default, cap)`；若 `_module_line_budget` 已知且文件计划线数低于默认预算，可保持 `default`；不因估算超 cap 而超 cap 请求。
  - `role="repair"`：沿用当前失败的 `budget`（已有行为），仅记录历史。
  - **运行内粘性升级**：同一 role 在本次运行出现 `truncated=True` 后，后续同 role 调用起点提升到下一 rung（受 `cap` 限制），避免每个文件重复从低档试探。
- **不变式**：所有 max_tokens ≤ `limits.max_output_tokens`（未知 limits 沿用 `output_ladder` 旧行为）；不改变 `output_ladder` 的 rung 计算函数本身（只是传入更高 `start`）；每次调用把 `{label, role, start, rungs, budget, truncated_count, calls}` 记入 `ladder_history`（S-5）。
- **诊断/回退**：`_codegen_diag["ladder_history"]`；`LADDER_START_POLICY_ENABLED=False` 恢复固定 `default` 起步；常量 `BLUEPRINT_START_FLOOR=32768`（按 T1 实测可调）。

### 3.4 S-4 文件级失败隔离与续跑预算

- **落点**：[`_phase2_sequential_generate`](../../researchclaw/pipeline/code_agent.py#L2148)、[`_try_resume_module`](../../researchclaw/pipeline/code_agent.py#L1994-L2028)、[`_record_module_failure`](../../researchclaw/pipeline/code_agent.py#L1487-L1543)、[`steps.jsonl` 设计](../arc-stage10-intra-stage-checkpoint/DESIGN.md)。
- **规则**：
  1. **先验证 attempt 连续性**：T1 实施前用本地 fixture 确认 Stage 10 重试/新 attempt 共享同一 `stage-10/steps.jsonl`（或明确 attempt 目录隔离行为）；若隔离，先在 runner/checkpoint 边界做 journal 汇聚/复制（保持摘要纪律），否则复用不生效。该检查结论写 T1 CHECKLIST。
  2. **以 S-1 为前提**：蓝图 resume 保证跨重入 `file_spec_str`/`dep_code` 的 `inputs_digest` 稳定，使 `_try_resume_module` 的模块复用真实命中；记录 `resume={"files": [{file, hit, reason}]}`。
  3. **失败保温与隔离**：模块失败时沿用 `generate_file status="failed"` 行 + `module_failures.jsonl`（P-346/P-387 已有）；在 `codegen_diag` 汇总每文件 `{attempts, last_failure_class, resumed}`；不新增隐式无限重试，不改变 `ModuleExtractionError` → `hard_contract` 退出码（P-387 语义）。
  4. **不重复生成已成功模块**：重入时对 `status=done` 且 digest/盘上摘要匹配的 `generate_file` 直接复用；失败文件与仍缺失/变更的下游文件重新生成；不修改 `_try_resume_module` 的 `should_skip` 判据。
  5. **续跑开关**：沿用 `resume_from_journal`（默认 True）；`False` 时恢复旧的全量行为；不引入新的环境变量/第三方依赖。
- **诊断/回退**：`resume` 摘要、`module_failures.jsonl`；删除 S-4 汇总逻辑或置 `resume_from_journal=False` 回退。

### 3.5 S-5 生成效率诊断扩展

- **落点**：[`_write_codegen_diag_summary`](../../researchclaw/pipeline/code_agent.py#L1710-L1739)；调用时机：Phase 1 结束、Phase 2 每文件完成/失败后（或阶段收口时统一）、阶段成功/失败收口；写入需原子临时文件替换，best-effort 不影响生成。
- **payload 结构（仅摘要/数值，无代码正文）**：
  - 保留既有 `syntax_hoist`/`syntax_repairs`/`module_failures`；
  - `phase_timings`: `{phase1_sec, phase2_sec, phase25_sec, repair_sec, per_file: {name: sec}}`（可得时写，未知则为空）；
  - `ladder_history`: 每条 `{label, role, start, rungs, budget, truncated_count, elapsed_sec, completion_tokens?}`（token 可从现有 resp usage 取，取不到省略）；
  - `resume`: `{blueprint: {hit, reason}, files: [{file, hit, reason}]}`；
  - `file_sizes`: `[{file, planned_lines, actual_lines, est_tokens}]`（来自 `blueprint_size` 与生成代码行数）。
- **行为变化**：即使 payload 仅含 `phase_timings`/`ladder_history`/`resume`/`file_sizes` 也落盘 `codegen_diag.json`（现状三键为空不写导致 happy path 无文件）；`schema_version` 升为 2 或兼容 1（T1 可保留 `schema_version: 1` + 新键或升至 2，需测试读端兼容；本设计倾向 `schema_version: 2` 并在 CHECKLIST 注明）。
- **诊断/回退**：删除新增键/恢复 `if not payload: return` 即回退；不记录模型原文/代码正文，遵守 I-2/I-4 摘要纪律。

## 4. 接口草案

```python
# S-1：蓝图复用与最终入账（CodeAgent 私有方法）
BLUEPRINT_RESUME_ENABLED = True

def _try_resume_blueprint(
    self, *, inputs_digest: str, prompt_version: str,
) -> tuple[str, dict[str, Any]] | None:
    """扫描 steps.jsonl 最新 blueprint done 行（任意 variant）+ 磁盘摘要 + schema 校验通过时返回 (yaml, blueprint)。"""

def _finalize_blueprint(
    self, arch_spec: str, blueprint: dict[str, Any], *,
    inputs_digest: str, prompt_version: str,
) -> None:
    """在 compact/segmented/yaml_repair/size_split/canonical/ensure_* 之后统一写盘并追加 final journal 行。"""

# S-2：逐文件运行期 smoke
FILE_SMOKE_GATE = "observe"   # off | observe | enforce
FILE_SMOKE_TIMEOUT_SEC = 15

@dataclass(frozen=True)
class FileSmokeResult:
    status: str               # pass | deferred | fail | skipped
    detail: str = ""
    elapsed_sec: float = 0.0

def _file_smoke_check(
    self, file_name: str, code: str, *,
    generated_files: dict[str, str], blueprint: dict[str, Any],
) -> FileSmokeResult: ...

# S-3：角色化输出预算起步
LADDER_START_POLICY_ENABLED = True
BLUEPRINT_START_FLOOR = 32_768

def ladder_start_for_role(
    role: str, limits: ModelLimits, *,
    est_output_tokens: int = 0, sticky_floor: int = 0,
) -> int:
    """blueprint/codegen/repair 的 start；clamp 到 [默认, cap]，未知 limits 回退默认。"""

# S-4：文件级失败/复用摘要（复用既有 _record_module_failure/_try_resume_module）
FILE_GENERATION_FAILURE_CLASSES = (
    "syntax_error", "contract_violation", "truncated",
    "file_smoke_failed", "exception",
)

# S-5：codegen_diag.json schema（schema_version=2）
CODEGEN_DIAG_KEYS = (
    "syntax_hoist", "syntax_repairs", "module_failures",
    "phase_timings", "ladder_history", "resume", "file_sizes",
)
```

- 所有接口都是**局部副作用/纯函数**（临时目录/JSONL/JSON 原子替换），不新增线程/进程常驻、不新增第三方依赖。

## 5. 替代方案与拒绝理由

| 方案 | 描述 | 拒绝/暂缓理由 | 代价 |
|---|---|---|---|
| 初始生成默认改为 SEARCH-REPLACE/diff 编辑协议 | 学 Aider 局部编辑 | Diff-XYZ（S-8）显示大模型生成强但 apply 弱、小模型收益小；P-235 已拒 diff；P-237 的 whole 路径真实 3/3；本项目当前模型为 verbose/小输出档，换协议无收益保证 | 解析器/提示/回退复杂度高，且可能引入新的畸形编辑失败面 |
| 重开 P-237 骨架 + 逐函数填充 | 先生成骨架再逐单元填充 | P-237 AB：骨架 0/2、19–38 次调用、输入成本约 40x；唯一重开判据未被 p387 明确满足（虽 actual 超 400 行） | 大量额外调用与协议脆弱性 |
| 引入 provider structured outputs / Pydantic | 蓝图/文件用 JSON schema 约束 | P-315 D-315-1 已判本地端点能力不确定且 schema 不解决体积；新增依赖/端点风险 | 兼容性与依赖成本 |
| 直接引入 OpenHands SDK / LangGraph / Temporal | 用成熟 agent 状态机/durable execution | 违反零新增第三方依赖、离线运行约束；本仓已有 journal/checkpoint；需迁移整条流水线 | 高迁移成本、供应链/离线风险 |
| 接入 SynCode/语法约束解码 | 保证输出语法 | 需控制 logits/推理栈；C 站端点不可控；P-386/P-387 已覆盖主要语法失败面 | 推理栈改造/性能成本 |
| 引入学习 verifier / best-of-N（CodeMonkeys/SWE-Gym） | 多候选+验证器选优 | 需要额外采样/训练/成本；本仓无验证器；确定性的 compile/import/contract/probe 更符合当前阶段 | 成本与基础设施；可留 P2 评估 |
| 全局把 `max_tokens` 提到 65536 | 一次给足输出 | 可能鼓励 verbose 输出、增加推理成本（尤其 codegen/repair）；应角色化起步而非全局最大 | 成本/延迟不可控 |
| 仅加提示词/继续放宽上限 | 提示模型写短 | 无机械约束，p387 已证明模型会超 est_lines；必须有预算/验证/诊断 | 复发风险 |

## 6. 不变式（Invariants）

1. **续跑安全**：S-1 复用蓝图前必须同时通过 journal 摘要、磁盘摘要、inputs_digest、prompt_version、code_version、`_parse_blueprint` + `_is_valid_blueprint`；任一失败即走完整生成，禁止静默回退到坏蓝图。
2. **账本一致与摘要纪律**：`steps.jsonl` 最终 `blueprint` 行输出摘要必须与磁盘 canonical `architecture_spec.yaml` 一致；只存 sha256/数值/最小字段，不存模型原文或代码正文（I-2/I-4）。
3. **验证层次不变**：S-2 不替代/不放宽 P-268 compile 门、Phase 2.5 `smoke`/`entry_contract`/`probe` 或 P-384 事务预验；observe 模式绝不改写交付文件/阶段结果；enforce 模式失败仍走既有失败路径。
4. **预算上限**：S-3 任何起步/rung 不得超过 `ModelLimits.max_output_tokens`；未知 limits 行为与 P-240 之前一致；不得因起步策略改变 `output_ladder` rung 列表语义。
5. **文件级恢复**：S-4 不新增隐式无限重试、不改变 `ModuleExtractionError`→`hard_contract` 退出码（P-387）或 supervisor 重试分类；`resume_from_journal=False` 恢复旧全量行为。
6. **诊断不破坏主流程**：S-5 写盘失败仅告警，不影响生成/门禁结果；诊断键只增不删既有语义。
7. **零新增依赖与不越界**：只用 stdlib + 既有组件；不改门禁/退出码表/P-268/P-314/P-315/P-375/P-384/P-386/P-387 语义；本批零代码、零门禁。

## 7. 与既有约束对账及实施顺序

| 既有约束 | 对账结论 |
|---|---|
| 零新增第三方依赖（[pyproject.toml](../../pyproject.toml)） | 满足：仅用 stdlib + 既有 `steps.jsonl`/`agent_sandbox`/`ModelLimits`/JSON/YAML |
| 不改 P-268/P-314/P-315/P-375/P-384/P-386/P-387 语义 | 满足：本设计只增复用入口、轻量 smoke、预算起步、诊断键；不修改既有判据/退出码/门禁 |
| 可回退 | 满足：每单元独立常量开关（`BLUEPRINT_RESUME_ENABLED`/`FILE_SMOKE_GATE`/`LADDER_START_POLICY_ENABLED`/`resume_from_journal`/诊断键） |
| 机械可核验 | 满足：S-1 digest/无调用可测；S-2 pass/deferred/fail 可测；S-3 阶梯次数/耗时可测；S-4 复用命中可测；S-5 可读 JSON |
| 离线/零框架 | 满足：不引入 OpenHands/LangGraph/Temporal/Pydantic/SynCode/tree-sitter |

**建议实施顺序（后续 T1 批）**：

1. **P-A（S-1 + S-5 基础诊断）**：先修蓝图最终入账与 resume，加 `phase_timings`/`ladder_history`/`resume`/`file_sizes` 落盘；用本地 fixture + p387 现场读数验证 `steps.jsonl` 与磁盘摘要一致、重入 Phase 1 零调用。
2. **P-B（S-3 + S-2 observe）**：角色化预算起步 + 逐文件 smoke observe 模式；在 C 站/本地对比 ladder 次数与耗时，确认 observe 不改变阶段结果。
3. **P-C（S-4 + S-2 enforce 评估）**：验证 attempt/stage 的 journal 连续性、文件级失败分类与复用命中；根据 observe 数据决定是否启用 enforce；随后做 C 站验证 run。

## 8. 未决项与回退

### 8.1 未决项（四元块）

- **D-1 蓝图断点复用的校验维度与最终入账**
  - **判据**：同输入重入 Phase 1 零模型调用；`steps.jsonl` 最终 `blueprint` 摘要与磁盘 canonical YAML 一致；输入/版本/盘上摘要任一不匹配或解析失败时完整生成；p387 类 digest mismatch 不再出现。
  - **触发条件**：T1 实施 S-1 的第一轮测试（含 compact/segmented/yaml_repair/size_split/resume 组合）；任何后续蓝图改写链未更新 final 行即判失败。
  - **当前倾向**：`_latest_blueprint_done` 反向扫描任意 variant + `_try_resume_blueprint` + `_finalize_blueprint` 追加 `variant="final"` journal 行；所有改写链结束后统一入账；保留旧行作历史。
  - **证据等级**：E1（p387 现场 digest mismatch + 代码路径）+ E2（机制设计）

- **D-2 逐文件运行期 smoke 的边界与失败语义**
  - **判据**：S-2 在依赖就绪时给出 import/符号 pass/deferred/fail 读数；单文件检查 ≤ 超时上限且不写正式 `experiment/`；不改变 observe 模式下的阶段结果；enforce 若启用则失败定位到文件且不绕过 P-268。
  - **触发条件**：T1 实施 S-2 原型时在本地与 C 站对生成模块做误报/耗时测量；若 stub/外部库缺失导致大量 deferred，则先只保留静态层与 observe。
  - **当前倾向**：`FILE_SMOKE_GATE="observe"` 默认；依赖未就绪标 `deferred`；`enforce` 作为后续可选开关；失败明细入 `module_failures.jsonl`/`codegen_diag`，不改 probe 主门。
  - **证据等级**：E2（SWE-agent/CodeMonkeys 类比 + 工程推断）

- **D-3 能力感知输出预算起步策略**
  - **判据**：已知 `cap` 且 verbose 模型场景下，blueprint/模块截断重试次数与阶段耗时有下降，且未知 limits 行为不变；所有请求 ≤ cap；成本/延迟无不可接受恶化。
  - **触发条件**：T1 实施 S-3 前用 p387 历史 ladder 与本地/现场小样本校准 `BLUEPRINT_START_FLOOR`/codegen 估算；出现输出膨胀/成本上升即回退 default。
  - **当前倾向**：仅角色化起步（blueprint floor、codegen 估算、repair 沿用）、运行内黏性升级、`ladder_history` 落诊断；保留 `output_ladder` 兜底。
  - **证据等级**：E1（p387 3 次蓝图调用/7 次模块截断升级）+ E2（成本权衡）

- **D-4 文件级失败隔离、续跑与 attempt 连续性**
  - **判据**：Stage 10 失败重入时（含 attempt 重试）蓝图 + 已完成模块均可复用，failed 文件只重跑自身/下游；`steps.jsonl` 摘要校验通过；不改变 stage 失败/退出码语义。
  - **触发条件**：T1 实施 S-4 前检查 runner/supervisor/attempt 目录与 `steps.jsonl` 是否共享；若 attempt 隔离，先设计 journal 汇聚/复制；否则先只做诊断不改重试。
  - **当前倾向**：以 S-1 稳定蓝图为前提复用 P-266；不加隐式重试；记录 `resume`/failure class；`resume_from_journal=False` 回旧行为。
  - **证据等级**：E1（`resume_from_journal`/`_try_resume_module` 代码）+ E2（跨 attempt 目录未实测）

### 8.2 回退确认

- 本批（P-388）零代码、零门禁改动：删除 `spec/arc-stage10-generation-resume-gates/` 两个文档、`docs/PROGRESS.md` P-388 行与 session 记录即可完全回退。
- 后续实施批每单元回退开关见 §3 与 §6：S-1 `BLUEPRINT_RESUME_ENABLED`、S-2 `FILE_SMOKE_GATE`、S-3 `LADDER_START_POLICY_ENABLED`、S-4 `resume_from_journal`、S-5 诊断键可增删（不改变生成逻辑）。

## 9. P-389 实施记录（S-1..S-5，T1）

> **实施批**：P-389（T1，`feat/p389-generation-resume-gates`，基于 P-387 提交 `07a955d`）。按 P-A（S-1+S-5）→ P-B（S-3+S-2 observe）→ P-C（S-4 + S-2 enforce 评估）落地全部五个单元。零新增第三方依赖；不改 `exit_codes.py`/`RETRYABLE_EXIT_CLASSES`/`gate_registry`/pre-commit/CI 门禁，不改 P-268/P-314/P-315/P-375/P-384/P-386/P-387 语义。

### 9.1 改动清单

| # | 文件 | 改动 |
|---|---|---|
| 1 | [limits.py](../../researchclaw/llm/limits.py) | 新增 `BLUEPRINT_START_FLOOR = 32_768` 与纯函数 `ladder_start_for_role(role, limits, *, est_output_tokens=0, sticky_floor=0)`：未知 limits（`None`/`source in ("default","fallback")`）返回 `DEFAULT_OUTPUT_TOKENS`(8192)；已知端点按角色（blueprint floor / codegen `est*1.2` / repair 沿用 budget / generic）起步并 clamp 到 `[default, max_output_tokens]`，`cap<=0` 回退 UNKNOWN 保守值；不改 `output_ladder` 语义 |
| 2 | [code_agent.py](../../researchclaw/pipeline/code_agent.py) | S-1：`BLUEPRINT_RESUME_ENABLED=True`、`_latest_blueprint_done`、`_try_resume_blueprint`、`_finalize_blueprint`；`_phase1_blueprint` 入口 resume（命中零 LLM 调用），生成路径在所有 compact/segmented/yaml_repair/size_split 后统一 canonical 写盘 + `append_step(step_id="blueprint", variant="final", outputs={"architecture_spec.yaml": hash_text(canonical)})`；`_write_canonical_blueprint` 返回 canonical 文本并原子写 JSON twin；保留早期 `_persist_blueprint` 崩溃保护 |
| 3 | [code_agent.py](../../researchclaw/pipeline/code_agent.py) | S-2：`FILE_SMOKE_GATE="observe"`（off/observe/enforce）、`FILE_SMOKE_TIMEOUT_SEC=15`、`FileSmokeResult`、`_file_smoke_check`、`_record_file_smoke_result`；编译/契约后加入 `generated_files` 前调用，临时目录位于 `agent_sandbox`，子进程 `import` + `declared_symbols` 检查；依赖未生成/外部库 `ModuleNotFoundError`/超时/沙箱不可用 → `deferred`；生成模块 import/符号错误 → `fail` 并写 `module_failures.jsonl`（`file/reason/detail/elapsed_sec`，无代码正文）；observe 只记录，enforce 抛 `ModuleExtractionError(reason="file_smoke_failed")` 并经 Phase 2 catch 记 failed step |
| 4 | [code_agent.py](../../researchclaw/pipeline/code_agent.py) | S-3：`LADDER_START_POLICY_ENABLED=True`、`_ladder_sticky`；`_chat_with_ladder(..., role="generic")` 记录 `ladder_history`（label/role/start/rungs/budget/truncated_count/calls/elapsed_sec）并在截断后升级同 role 黏性 floor（≤cap）；蓝图以 `blueprint` 角色起步、模块以 `codegen` 角色按 `est_lines*(12000/400)` 估算起步；repair 沿用当前 budget |
| 5 | [code_agent.py](../../researchclaw/pipeline/code_agent.py) | S-4：`FILE_GENERATION_FAILURE_CLASSES`、`_failure_class_for_reason`；`_record_module_failure` 的 JSONL 明细补 `failure_class`；diag `module_failures` 条目补 `failure_class`；`_try_resume_module_detailed` 返回 `(code, reason)`（保留 `_try_resume_module` 原签名），Phase 2 为每个文件记录 `resume.files` `{file,hit,reason}`；不改变 `should_skip`/failed 行语义 |
| 6 | [code_agent.py](../../researchclaw/pipeline/code_agent.py) | S-5：`CODEGEN_DIAG_KEYS`、`codegen_diag.json` schema v2 始终落盘（tmp+replace，OSError 仅 warning）；必含 `phase_timings`/`ladder_history`/`resume`/`file_sizes`，既有 syntax 键与 `file_smoke` 非空时写入；`phase_timings` 记 `phase1_sec`/`phase2_sec`/`per_file`；`_write_blueprint_size` 合并 planned+actual 到 `file_sizes`，`_record_actual_module_size` 以 `CHARS_PER_TOKEN=3.0` 补 `actual_lines`/`est_tokens` |
| 7 | [test_p388_generation_resume_gates.py](../../tests/test_p388_generation_resume_gates.py)（新） | 新增 25 例：S-1 6、S-5 3、S-3 5、S-2 7（含超时降级）、S-4 4；全部用 tmp_path/假 LLM，无网络/LLM 实调 |
| 8 | [boundary_registry.yaml](../../tests/boundary_registry.yaml) | 新增 `S-067` 注册 `researchclaw/pipeline/code_agent.py` `CodeAgent._file_smoke_check#1` 的 host Python 子进程调用（category A / env inherit / owner P-106 / expires null），满足 boundary 双向一致性门（R1/R2/R4）；`test_boundary_coverage` 17 passed |

### 9.2 实现口径与偏差

| # | 偏差 / 口径 | 处置 |
|---|---|---|
| V-1 | `codegen_diag.json` schema v2 额外包含可选键 `file_smoke`（§4.5 的 `CODEGEN_DIAG_KEYS` 未列出） | 支撑 C-19/C-31 从磁盘读取 S-2 observe 读数；仍仅摘要/数值/路径，无代码正文；已在 CHECKLIST R-D8 登记 |
| V-2 | S-2 临时目录写入当前文件 + 全部已生成文件（不仅直接依赖） | 避免传递导入（A→B→C）误报 fail；依赖就绪判定仍只检查蓝图直接 `dependencies`；路径安全校验沿用 `is_relative_to`；R-D9 |
| V-3 | codegen `est_output_tokens = _estimate_module_lines(file_spec) * BLUEPRINT_MAX_OUTPUT_TOKENS / BLUEPRINT_MAX_FILE_LINES`（400 行→12000，函数内再 ×1.2） | 复用既有 P-238 估算与常量，不引入新依赖；R-D10 |
| V-4 | 既有测试的预期更新：`test_blueprint_persistence`/`test_blueprint_size_budget`/`test_blueprint_yaml_repair`/`test_evidence_gate_hardening` 的 blueprint variant 列表补 `final`；`test_p387_syntax_recovery_retry_diag` 的 `module_failures.jsonl` 期望行补 `failure_class="syntax_error"` | 均为本批显式行为（C-4 最终入账 / C-21 失败分类）的加性变化，非语义放宽；R-D11 |
| V-5 | S-2 enforce 在 Phase 2 由 catch 调 `_record_module_failure`（`details=None`，不重复写 JSONL）以补 `generate_file` failed journal 行 | smoke helper 已写明细行；避免重复明细；observe 不触发 |
| V-6 | C-24 连续性结论：`execute_stage` 每次 attempt 复用同一 `run_dir/stage-10`（`steps.jsonl` 共享），attempt 记录单独写 `run_dir/attempts/stage-10/attempt-N.json`（[executor.py](../../researchclaw/pipeline/executor.py)、[attempt.py](../../researchclaw/runtime/attempt.py)）；`_call_with_retries` 重跑同一 stage_dir | 无需 journal 汇聚/复制；fixture 验证第二次 attempt Phase 1 零 LLM 命中；R-D12 |
| V-7 | `_try_resume_blueprint` miss 原因词表 `disabled/no_journal/missing_file/digest_mismatch/invalid_blueprint`；`_try_resume_module_detailed` miss 原因 `disabled/no_done/missing_file/digest_mismatch` | 仅用于诊断，不改变 `should_skip` 判据；C-1/C-2/C-3/C-21 |
| V-8 | Step 10 ADD F-2：S-4 未单列每文件 `{attempts, last_failure_class, resumed}` 汇总键 | 由 `module_failures[].failure_class` + `resume.files[].{hit,reason}` + `file_sizes` 等价表达；模块级 fail-fast 使 attempts 恒为 1，stage attempts 在 `attempts/stage-NN/`；不新增键以免破坏 C-21 schema 断言；R-D13 |
| V-9 | Step 10 ADD F-3：S-2 未复用 sandbox 工厂，改为 `stage_dir/agent_sandbox/smoke_*` 临时目录 + `sys.executable -c`（超时 15s，边界登记 S-067） | 保证本地 Python 导入且生成文件可见，避免 Docker/远程工厂依赖；目录/超时沿用设计；R-D14 |
| V-10 | Step 10 ADD F-4：S-1 resume 走 `yaml.safe_load` 快速路径，失败才回落 `_parse_blueprint`；`_is_valid_blueprint` 恒执行 | 磁盘为 canonical `safe_dump` 产物，等价解析；C-3 覆盖无效 YAML 拒绝；R-D15 |
| V-11 | Step 10 ADD F-5：`phase_timings` 未写 `phase25_sec`/`repair_sec`（无既有收口点位） | 未知省略而非伪造 0；已写 `phase1_sec`/`phase2_sec`/`per_file`；R-D16 |

### 9.3 测试与回归读数

| 阶段 | 命令 | 读数 |
|---|---|---|
| **红**（先写测试，未实现） | `python -m pytest tests/test_p388_generation_resume_gates.py -q` | collection **ImportError**（`cannot import name 'BLUEPRINT_START_FLOOR' from researchclaw.llm.limits`，0.39 s） |
| **绿**（实现后） | 同上 | **25 passed**（3.26 s） |
| 相关回归 1（18 文件：p386/p387/p315/output_ladder/blueprint_persistence/blueprint_canonical/blueprint_size_budget/blueprint_yaml_repair/data_entry_contract/train_entry_contract/codegen_truncation/resume_handoff/step_journal/module_extraction_fallback/generation_budget_contract/progress_heartbeat/evidence_gate_hardening/p358） | `pytest ... -q` | **277 passed**（9.78 s） |
| 相关回归 2（14 文件：p384/stage10_probe_report/stage10_alignment/stage10_gates/p330_stage10_preflight/integration_probe/codegen_evidence/p303_codegen_invariants/universal_codegen_integration/context_budget/repair_guardrails_fixture/entrypoint_contract/p340_model_output_quality/stage_verdict） | `pytest ... -q` | **229 passed**（11.88 s） |
| C-24 连续性 | 只读核对 `executor.execute_stage`（`stage_dir = run_dir / f"stage-{int(stage):02d}"`）与 `runtime.attempt.attempts_dir`（`run_dir/attempts/stage-NN`）+ fixture | steps.jsonl 跨 attempt 共享；attempt 文件隔离在 attempts 目录 |
| boundary | `python -m pytest tests/test_boundary_coverage.py -q` | **17 passed**（7.92 s；`S-067` 登记 `CodeAgent._file_smoke_check#1` 后双向一致） |
| 全量测试 | `python -m pytest -q` | **5463 passed, 6 failed, 111 skipped**（258.23 s）；6 项均为本机既有环境失败（`test_hitl_advanced` WinError 193、4×`test_memory_system` Keras 3/tf-keras、`test_sentinel_script_is_valid_bash` Git Bash 路径转义），与本批无关 |
| Step 10 ADD 修复（F-1 repair ladder 历史 + F-6 smoke JSONL `failure_class`） | `python -m pytest tests/test_p388_generation_resume_gates.py -q` | **红 2 failed/24 passed**（3.33 s）→ **绿 26 passed**（3.12 s）；13 文件相关回归 **176 passed**（18.35 s）；P1=0，F-2..F-5 登记 V-8..V-11 |
| **C-31 C 站现场验证**（commit `73450bc` 部署 `~/arc-p389-src`，run `~/arc-runs/p389-onsite-stage10`） | 首轮 `p389-stage10.log` + `codegen_diag.json`；同目录直接重入 `stage-10.direct-resume.codegen_diag.json` | Stage 10 **5462.2 s vs p387 11896.0 s（-54.1%）**；phase1 1331.692 s / phase2 1233.817 s；截断重试 **2 vs 9**（blueprint start=32768，models 8192→32768，monitors/main sticky 32768）；blueprint `final` 摘要==磁盘 canonical（`sha256:40ba9196…`，p387 为失配）；`file_smoke` 5/5 pass（0.048–0.127 s）；重入 blueprint hit `digest_match`（0.016 s）+ 4/5 模块 hit（1–3 ms，main.py 摘要失配未复用）；详见 CHECKLIST §9 |

### 9.4 未实施与回退

- **C-31 C 站现场验证（2026-12-18，已完成）**：commit `73450bc` 部署 `~/arc-p389-src`，run `~/arc-runs/p389-onsite-stage10` 首轮采集 `codegen_diag.json`（schema v2：resume/ladder/phase_timings/file_sizes/file_smoke）并与 p387 基线对比，另做同目录直接重入复核；读数见 CHECKLIST §9。`FILE_SMOKE_GATE` 保持默认 `observe`，enforce 待后续现场数据评估；Stage 10 最终仍因模型生成的 monitor 契约缺失以 `probe_contract` 失败（与 p387 同类，非本批回归）。
- **Step 10 审查验收（2026-12-18）**：ADD 四阶段审计 + 取证矩阵见 CHECKLIST §8；P1=0；F-1（repair 未记 `ladder_history`）与 F-6（smoke JSONL 缺 `failure_class`）已修复并复审；F-2..F-5 登记为 V-8..V-11 / R-D13..R-D16。
- **回退**：`BLUEPRINT_RESUME_ENABLED=False` 关闭 S-1；`FILE_SMOKE_GATE="off"` 关闭 S-2；`LADDER_START_POLICY_ENABLED=False` 关闭 S-3；`resume_from_journal=False` 关闭 S-1/S-4 复用；删除 S-5 新增键并恢复 `if not payload: return` 回到 P-387 诊断行为；无配置/schema/门禁/退出码变化。

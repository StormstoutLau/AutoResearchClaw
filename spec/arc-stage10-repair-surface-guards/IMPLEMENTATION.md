---
id: arc-stage10-repair-surface-guards-IMPLEMENTATION
type: design
version: 1.1
status: verified
date: 2026-12-17
depends: [arc-stage10-repair-surface-guards-DESIGN, arc-stage10-repair-surface-guards-RESEARCH]
upstream: arc-stage10-repair-surface-guards-DESIGN
---

# 实施：G-1 符号替换结构保全 + G-2 类内方法级 anchor（P-377）/ G-3 预验事务 + G-4 回归可观测（P-384）

> **Feature**: arc-stage10-repair-surface-guards（P-377 / P-384 T1 实施批）
> **创建日期**: 2026-12-16（P-384 增补 2026-12-17）
> **状态**: verified（G-1/G-2 已于 P-377 实施，G-3/G-4 已于 P-384 实施；G-5 未实施）
> **Spec 步骤**: Step 5-6 / Step 9
> **基于设计**: [DESIGN.md](./DESIGN.md) §3.1-§3.4、§9、§10
> **基于调研**: [RESEARCH.md](./RESEARCH.md) §3.1.2

---

## 1. 实施概述

P-377（T1）只实施 P-376 设计中的 **G-1 符号替换结构保全校验** 与 **G-2 类内方法级 anchor**。目标是阻止 p375 现场暴露的机制缺口：`_probe_symbol_repair` 整类重写后静默丢失 `nn.Module` 基类与 helper 方法；以及 `@@INSERT after=` 只解析顶层定义导致类内方法 `_bool_mask` 不可达。零新增第三方依赖；不改 U-1..U-5、P-373..P-375 语义；不改 pre-commit/CI 门禁。

## 2. 改动清单

| # | 文件 | 改动 |
|---|---|---|
| 1 | [_code_generation.py](../../researchclaw/pipeline/stage_impls/_code_generation.py) | 新增 `_class_surface`（[L825-855](../../researchclaw/pipeline/stage_impls/_code_generation.py#L825-L855)）与 `class_surface_regressions`（[L857-884](../../researchclaw/pipeline/stage_impls/_code_generation.py#L857-L884)）；`_replace_symbol`（[L886-935](../../researchclaw/pipeline/stage_impls/_code_generation.py#L886-L935)）在 `_is_parseable` 后校验类表面，丢失则 WARN + 返回 `None`；`_probe_symbol_repair` 重写提示加保留基类/方法/属性要求；`_probe_block_edit_repair` 协议提示改为 `<definition name or Class.method>`（[L787](../../researchclaw/pipeline/stage_impls/_code_generation.py#L787)） |
| 2 | [patch_edit.py](../../researchclaw/pipeline/patch_edit.py) | 新增 `_definition_nodes` / `_resolve_insert_anchor`（[L206-248](../../researchclaw/pipeline/patch_edit.py#L206-L248)）：支持 `Class.method` 点分路径、嵌套类路径、唯一裸类成员回退、歧义报错；`_insert_after`（[L250-287](../../researchclaw/pipeline/patch_edit.py#L250-L287)）对类成员 anchor 做 dedent + 按 `col_offset` 缩进并作为同级类成员插入；顶层 anchor 行为不变 |
| 3 | [test_p377_repair_surface_guards.py](../../tests/test_p377_repair_surface_guards.py) | 新增 11 例（G-1 6 例 + G-2 5 例） |

## 3. 接口与回退点

| 接口 / 行为 | 实现要点 | 回退点 |
|---|---|---|
| `_class_surface(code, symbol) -> dict \| None` | 顶层 `ClassDef` 的 `bases`（含 `keywords`）、方法名集合、`Assign/AnnAssign` 类属性集合 | 删除函数 + 恢复 `_replace_symbol` 调用行 |
| `class_surface_regressions(before, after, symbol) -> list[str]` | 非类目标返回 `[]`；类目标检查 after 仍为同名类且 before 的 bases/methods/attrs 为 after 子集；返回人类可读回归码 | 同上；或仅移除 `_replace_symbol` 中调用 |
| `_replace_symbol` 结构保全 | 在 `_is_parseable(merged)` 后调用；有回归则 `logger.warning(...)` 并返回 `None` | 删除调用即回到 P-311 原行为 |
| `_resolve_insert_anchor(tree, anchor) -> ast.AST \| None` | 顶层优先；点分逐层类体解析；裸名唯一类成员回退；多命中抛 `PatchError("anchor_missing", ...)` | 恢复旧 `_insert_after` 的顶层循环 |
| `_insert_after` 类成员缩进 | `col_offset > 0` 时 `dedent` + 按 anchor 缩进前缀；否则原样 block | 同上 |

## 4. TDD 红→绿记录（Step 9）

| 阶段 | 命令 | 读数 |
|---|---|---|
| **红**（先写测试，未改实现） | `python -m pytest tests/test_p377_repair_surface_guards.py -q` | **7 failed, 4 passed**（0.95 s）：method/base/attr loss 未拒绝、`_probe_symbol_repair` 回归未拒绝、dotted/bare class anchor `anchor_missing`、probe block edit 返回 None |
| **绿**（实现后） | 同上 | **11 passed**（0.83 s） |
| **相关回归** | `pytest tests/test_p311_probe_symbol_repair.py tests/test_patch_edit.py tests/test_probe_multi_failure.py tests/test_p375_truncated_repair_guard.py tests/test_codegen_truncation.py tests/test_p316_repair_scope.py -q` | **73 passed**（1.57 s） |

## 5. 低效操作排除

| 潜在低效 | 排除措施 |
|---|---|
| 每次类替换额外完整解析整文件多次 | 仅当 `_replace_symbol` 已解析 source/replacement 后，对已拼好的 `merged` 做两次轻量 `ast.parse`（毫秒级；只发生在 probe 符号修复路径） |
| 类成员搜索 O(类数 × 成员数) | 仅在顶层未命中且 anchor 无点时触发；单文件类/成员数有限；`_definition_nodes` 单次遍历 |
| 既有整文件/块编辑路径回退风险 | 顶层 `@@INSERT` 走原逻辑；类成员分支仅在 `col_offset > 0` 时追加缩进；回归 73 例覆盖 |

## 6. 未覆盖与回退

- **未实施**（P-377 时点）：G-3（候选 probe 事务化预验）、G-4（回归识别 / trace 扩展）、G-5（经验指南与事件账本）；D-1/D-2 保持开放（DESIGN §8/§9.3）。G-3/G-4 已于 P-384 落地，见 §7；G-5 仍未实施。
- **未做**：C 站现场 Stage 10 重跑（部署 `arc-p377-src` 后执行，见 CHECKLIST O-1）。
- **回退**：回退 `_code_generation.py` 中 `_class_surface`/`class_surface_regressions`/`_replace_symbol` 校验/两处提示词、`patch_edit.py` anchor 解析与缩进、删除 `tests/test_p377_repair_surface_guards.py` 即完全回退；无配置/schema 变更。

## 7. P-384 增补（G-3 + G-4）

> **实施批**：P-384（T1，`feat/p384-repair-probe-transaction`）。实施 DESIGN §3.3 G-3（候选 probe 事务化预验）与 §3.4 G-4（修复回归识别与可观测）；零新增第三方依赖；不改门禁/退出类/P-377 行为。

### 7.1 改动清单

| # | 文件 | 改动 |
|---|---|---|
| 1 | [stage10_probe_transaction.py](../../researchclaw/pipeline/stage10_probe_transaction.py)（新） | 步骤映射纯函数 `probe_step_status`/`probe_failed_steps`/`step_regressions`（pass→fail 或丢失）/`step_fixes`（先前失败转 ok）/`candidate_digest`（`sha256:` 前缀）/`alignment_hard_codes`；`CandidateVerdict`（`accepted`/`reason`/`regressions`/`fixed`/`steps_before`/`steps_after`/`failed_before`/`failed_after`/`candidate_digest`/`elapsed_sec`/`error`/`probe`，`diff_text()` 与 `as_dict()` 以 `verdict*` 前缀避开 trace 保留键）；`validate_probe_candidate` 将候选写入 `exp_dir` 的临时副本（`shutil.copytree` 忽略 `__pycache__`/`*.pyc`）后跑 `run_probe`，按 timeout → regression → no_progress → accepted 顺序判定，**原 `exp_dir` 不被候选写入** |
| 2 | [_code_generation.py](../../researchclaw/pipeline/stage_impls/_code_generation.py) | 新增 `PROBE_CANDIDATE_PREFLIGHT = True`（回退开关）/`PROBE_CANDIDATE_TIMEOUT_SEC = 180`、`_probe_issues_with_alignment`、`_preflight_probe_candidate`（调 `validate_probe_candidate` 后写 `repair_trace.jsonl` 的 `probe_candidate_preflight` 行）；probe repair 循环：循环前算 `_probe_alignment_hard = _alignment_hard_codes(alignment_report)`，`probe_repair_round` trace extra 追加 `failed_steps` 与 `alignment_hard_failures`，修复 issue 文本经 `_probe_issues_with_alignment` 附注硬失败码，在 `_new_contract_issues` 之后、`files[_probe_target] = _probe_fixed` 之前调用 `_preflight_probe_candidate`，拒绝则 WARN（含 `diff_text()`）并 `continue` 不写盘 |
| 3 | [test_p384_repair_probe_transaction.py](../../tests/test_p384_repair_probe_transaction.py)（新） | 新增 7 例：步骤映射/回归/修复/对齐码；accepted 且 `exp_dir` 不变且候选只在副本；regression 拒绝与 `diff`；no_progress/timeout/probe_error；`_preflight_probe_candidate` 落 trace 行；`_probe_issues_with_alignment`；循环源码守卫（preflight 位于写盘之前 + 常量/字段在位） |

### 7.2 接口与回退点

| 接口 / 行为 | 实现要点 | 回退点 |
|---|---|---|
| `probe_step_status(probe)` / `probe_failed_steps(probe)` | 由 `probe.steps[*].ok` 构造 `{step: ok}`；`probe.ok is False` 时补入 `probe.failed_step`；结果排序 | 删除新模块 + 恢复 import/调用 |
| `step_regressions(previous, candidate)` / `step_fixes(previous, candidate)` | 先前 ok 而候选非 ok（含步骤丢失）⇒ 回归；先前失败而候选 ok ⇒ 修复 | 同上 |
| `CandidateVerdict.as_dict()` | 键以 `verdict`/`verdict_accepted`/`verdict_reason` 前缀，附 `regressions`/`fixed`/`steps_before`/`steps_after`/`failed_before`/`failed_after`/`diff`/`candidate_digest`/`elapsed_sec`/`error` | 同上 |
| `validate_probe_candidate(files, *, exp_dir, previous_probe, run_probe_fn, timeout_sec, min_samples, layers, expected_monitors)` | 临时目录复制 `exp_dir`（忽略 `__pycache__`/`*.pyc`）→ `safe_join` 写候选 → `run_probe(candidate_dir, ...)`；异常 ⇒ `probe_error`；判定顺序 timeout → regression → no_progress → accepted（允许仍有其它失败步骤） | 调用处 `PROBE_CANDIDATE_PREFLIGHT = False` 即恢复旧直接写盘路径 |
| `_preflight_probe_candidate(...)` | 调 `validate_probe_candidate` + `repair_trace.record(phase="probe_candidate_preflight", accepted/rejected=文件列表, extra=verdict.as_dict())` | 删除调用块 + helper |
| probe 循环接线 | 对齐硬失败文本附注 + trace 两字段 + 拒绝 `continue` 不写 `exp_dir`/`files`/`_probe_sources` | 删 import/常量/两 helper/循环块/两 trace 字段/issue 附注即回 P-377 行为 |
| 对齐硬失败进入修复输入（G-4） | `alignment_hard_codes(alignment_report)` 提取 `hard_failures[*]["code"]` 去重；以 `Alignment hard failures: ...` 附到 issue 文本上；alignment 门保持 warn 语义 | 删除 `_probe_issues_with_alignment` 调用与 `_probe_alignment_hard` |

### 7.3 TDD 红→绿与回归读数（Step 9）

| 阶段 | 命令 | 读数 |
|---|---|---|
| **红**（先写测试，未建模块） | `python -m pytest tests/test_p384_repair_probe_transaction.py -q` | collection **ImportError**（`cannot import name 'stage10_probe_transaction'`，0.53 s） |
| **绿**（实现后） | 同上 | **7 passed**（0.73 s） |
| **相关回归 1**（10 文件：p384/p311/p377/p375/p316/p325/p334/p338/late_write_contract_gate/probe_multi_failure） | `pytest ... -q` | **60 passed**（1.56 s） |
| **相关回归 2**（9 文件：probe_layers/stage10_probe_report/repair_trace/repair_budget/repair_guardrails_fixture/p342/p381/p382/p383） | `pytest ... -q` | **104 passed**（11.49 s） |
| **相关回归 3**（8 文件：codegen_truncation/blueprint_size_budget/p340/p301/data_entry/train_entry/monitor_input/integration_probe） | `pytest ... -q` | **128 passed**（10.69 s） |

### 7.4 低效操作排除

| 潜在低效 | 排除措施 |
|---|---|
| 每次候选都完整复制 `exp_dir` | 仅当预验开启且候选已过 compile/契约检查才执行；复制忽略 `__pycache__`/`*.pyc`；`exp_dir` 为 Stage 10 实验目录（少量源码文件，无数据体） |
| 每候选一次 `run_probe` 的耗时 | 单次硬超时复用 `PROBE_CANDIDATE_TIMEOUT_SEC=180`，超时按拒绝处理（不无限重试）；`PROBE_CANDIDATE_PREFLIGHT` 常量可一键关闭 |
| 回归判定重复扫描 steps | 步骤映射为 O(steps) 的字典构造，回归/修复判定均为集合运算 |

### 7.5 未覆盖与回退

- **未实施**：G-5（经验指南与事件账本，D-2 台账形态待定）；C 站现场 Stage 10 重跑（D-1 现场耗时/回滚读数与 `evaluation_report.json` 观察仍未取）。
- **未做**：`stage10_repair_transaction.py` 的 `issue_digest`/`NoProgressTracker` 与本批判定未合并（本批以 probe 步骤集合口径判进展；两个口径并存，不互相替代）。
- **回退**：见 §7.2 回退点；删除 `stage10_probe_transaction.py`、`tests/test_p384_repair_probe_transaction.py`，移除 `_code_generation.py` 中对应 import/常量/两 helper 与循环 preflight 块、两 trace 字段与 issue 附注即回到 P-377 行为；无配置/schema/门禁变更。

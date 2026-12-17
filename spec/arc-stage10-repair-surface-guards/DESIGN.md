---
id: arc-stage10-repair-surface-guards-DESIGN
type: design
version: 1.2
status: verified
date: 2026-12-16
depends: [arc-stage10-repair-surface-guards-RESEARCH]
upstream: arc-stage10-repair-surface-guards-RESEARCH
---

# 设计：Stage 10 修复护栏——结构保全、类内编辑、事务化预验与经验指南

> **Feature**: arc-stage10-repair-surface-guards（P-376 立项批，T3 / Layer-0；零代码 / 零门禁）
> **创建日期**: 2026-12-16
> **状态**: verified（G-1/G-2 已于 P-377 实施；G-3/G-4 已于 P-384 实施，见 §10；G-5 待后续批）
> **Spec 步骤**: Step 3-4（本批只落设计；实施留后续 T1 批）
> **基于调研**: [RESEARCH.md](./RESEARCH.md)

---

## 1. 设计目标

把 P-375 现场暴露的 Stage 10「修复机制缺少结构保全与验证」问题，收敛为五个可独立回退的护栏单元：**G-1 符号替换结构保全、G-2 类内方法级编辑、G-3 候选 probe 事务化预验、G-4 修复回归识别、G-5 经验指南与事件账本增强**；本批只落设计与调研，不改生产代码。

## 2. 设计依据

### 2.1 调研结论到设计决策

| 调研发现（RESEARCH） | 设计决策 | 依据 |
|---|---|---|
| §3.1.2 机制缺失 1/2：`_replace_symbol` 只校验语法与符号名，`_new_contract_issues` 不覆盖类方法/基类/属性，BaseMonitor 被替换后丢方法与 `nn.Module` | **G-1**：对「同符号重写」增加类表面不变式（基类、方法集、类属性）替换前后 diff，丢失即拒绝 | RESEARCH §3.1.2、§6.1 G-1；E-14 拒绝部分写入 |
| §3.1.2 机制缺失 3：`patch_edit` anchor 只解析顶层 `tree.body`，类内方法 `_bool_mask` 不可达而被迫升级到危险整符号替换 | **G-2**：块编辑支持类内方法级 anchor（或等价的最小块定位），保持未编辑字节不变 | RESEARCH §3.1.2、§6.1 G-2；E-10..E-12 |
| §3.1.2 机制缺失 4：probe 先跑 `train` 掩盖 monitor 回归；3 轮预算耗尽后坏文件留在交付集 | **G-3/G-4**：候选写临时目录先跑 probe 预验；回归即拒绝/回滚；失败步骤与 issue_digest 变化必须可观测 | RESEARCH §3.1.2、§6.1 G-3/G-4；E-1..E-4 |
| §3.1.3：`_cross_run_contract_rules` 1441 字符合成召回但为裸失败摘要；`_prior_success_block` 因 metric 精确匹配为空；tool_events 只记 research tools | **G-5**：经验教训结构化（条件→规则）；metric 归一/多键召回；修复决策事件入统一账本 | RESEARCH §3.1.3、§4.1-4；E-5..E-9 |
| §3.1.2/§2.5：零新增依赖、已有 `ast`/`contract_delta_problems`/`patch_edit`/`run_probe` 可复用 | 全部单元只用 stdlib `ast` + 仓内既有组件；不引入 LibCST/tree-sitter/pylint 到运行时 | RESEARCH §2.5、§6.2 |

### 2.2 相关 ADR

| ADR | 决策 | 对本设计的影响 |
|---|---|---|
| ADR-0010（吸收三问，规范内联于 [SPEC_PROCESS.md](../SPEC_PROCESS.md) §自包含口径） | 放哪层 / 激活条件 / 未激活副作用 = 0 | 本设计 = Layer-1 运行时行为增强，由后续 T1 实施批激活；本批零代码，不 import/不启动/不扫描；原 `_probe_symbol_repair` 行为不变 |

### 2.3 职责边界

- **职责内**：Stage 10 代码修复路径的写入边界（`_probe_symbol_repair`、`_probe_block_edit_repair`、`patch_edit`、修复候选验证与 `repair_trace`）、经验与事件注入相关的文本结构/检索键增强。
- **职责外**：Stage 09/Stage 10 可识别性门（U-1..U-5）、Stage 11–15、模型/服务层、pre-commit/CI 门禁（不改任何门禁）、阶段外的手工编辑。

## 3. 机制设计（单元切分）

### 3.1 G-1 符号替换的结构保全校验

- **作用位置**：`_probe_symbol_repair` 返回后、`_replace_symbol` 拼接前后（[_code_generation.py](../../researchclaw/pipeline/stage_impls/_code_generation.py#L825-L902)）。
- **规则**：仅当目标顶层节点为 `ast.ClassDef` 时：
  - 提取 before/after 该类的 `bases`（含全限定文本）、`body` 中 `FunctionDef/AsyncFunctionDef` 名集合、`Assign/AnnAssign` 目标名集合；
  - **before 有的每一项必须在 after 中存在**（保持超集）；基类序列不得变短/变名；新增允许；
  - 违反 ⇒ 返回 `None`（拒绝替换）并记录 `repair_trace` 理由（如 `surface_regression`），保留原文件。
- **理由**：本次事故中 `BaseMonitor(nn.Module)` 的新版本丢了 `nn.Module` 与 11 个 helper；任何「整类重写」都可能复现，校验必须在工具边界机械执行。
- **回退点**：单函数开关/删除该校验函数即可回到 P-311 原行为。

### 3.2 G-2 类内方法级编辑（anchor 扩展）

- **作用位置**：`patch_edit._insert_after` / `_locate`（[patch_edit.py](../../researchclaw/pipeline/patch_edit.py#L206-L231)）与 `_probe_block_edit_repair`（[_code_generation.py](../../researchclaw/pipeline/stage_impls/_code_generation.py#L766-L779)）。
- **规则**：anchor 解析支持 `ClassName.method_name`（或 `@@EDIT` 通过全限定定位）——在目标类 `body` 内匹配 `FunctionDef` 节点后使用其 `lineno/end_lineno`；顶层 anchor 行为不变；`@@INSERT after=Class.method` 插入到该方法的 `end_lineno` 之后。
- **理由**：`_bool_mask` 是类内方法，顶层 anchor 解析失败 (`anchor_missing`) 让安全块编辑失效，迫使整符号替换；类内 anchor 让精确修复成为首选。
- **回退点**：只在新代码路径使用时生效，旧顶层 anchor 逻辑不动；可单独回退解析分支。

### 3.3 G-3 候选 probe 事务化预验

- **作用位置**：probe repair 循环（[_code_generation.py](../../researchclaw/pipeline/stage_impls/_code_generation.py#L4989-L5018)）与 `run_probe` 调用点；复用 `experiment` 目录的临时副本。
- **规则**：候选 `files` 不直接写 `exp_dir`；先写入临时目录（或复用 `agent_sandbox` 结构），对候选执行 `run_probe`（至少包含当前失败步骤 + 修复前已通过步骤集合），
  - 若修复前失败步骤变为 ok 且**没有任何先前通过步骤变 fail** ⇒ 接受并事务化写回；
  - 若引入回归（先前通过步骤 fail / 新失败）或预验超时 ⇒ 拒绝并回滚原文件；
  - 每次预验记录结果摘要到 `repair_trace`（候选 digest、步骤前后状态、耗时、接受/拒绝/回滚）。
- **理由**：单测/probe 当前只验证「这次失败」；Smith 2015 证明单一 oracle 会过拟合并破坏其他行为；SWE-bench/Agentless 的 PASS_TO_PASS + validate 闭环是外部共识。
- **回退点**：预验可降级为只跑失败步骤或完全关闭（保留旧写盘路径）；由配置/常量控制。

### 3.4 G-4 修复回归识别与可观测

- **作用位置**：`NoProgressTracker`、`issue_digest`、probe repair 预算循环、`repair_trace`（[_code_generation.py](../../researchclaw/pipeline/stage_impls/_code_generation.py)）。
- **规则**：
  - 记录候选相对于当前快照的「失败步骤集合变化」：若某步由 pass→fail（回归）或失败步骤集合未变/恶化，不计为进展并触发回滚；
  - 当候选在 `train` 步失败但替换目标是 `BaseMonitor` 这类基础类时，probe 错误文本应包含回归 diff（新增/丢失步骤），避免 `parameters` 报错掩盖根因；
  - 对齐门硬失败（如 `core_monitor_missing`）在 Stage 10 修复循环内可见（供 probe repair 的 target 选择或 issue 列表参考）；保持 alignment 门本身为 warn 语义不变。
- **理由**：本次 `issue_digest` 三轮相同、train 失败掩盖 monitor 回归，预算被烧光；需要「回归感知」和可审计 trace。
- **回退点**：新字段追加到 `repair_trace`（旧消费者忽略未知字段），不改既有文件格式的必填部分。

### 3.5 G-5 经验指南与事件账本增强（P2，可分批）

- **作用位置**：`_run_lessons_summary`（[L616-660](../../researchclaw/pipeline/stage_impls/_code_generation.py#L616-L660)）、`_cross_run_contract_rules`（[L585-614](../../researchclaw/pipeline/stage_impls/_code_generation.py#L585-L614)）、`_prior_success_block`（[L662-686](../../researchclaw/pipeline/stage_impls/_code_generation.py#L662-L686)）、`tool_events.jsonl`（[tool_events.py](../../researchclaw/pipeline/tool_events.py#L32)）。
- **规则**：
  1. 经验摘要从「原始报错串」升级为「条件（触发场景）→ 护栏规则」短句（参 AutoGuide 条件结构），保留 `lesson_id`/evidence 指针；原始日志不丢失；
  2. CodeAgent 内部 exec-fix / Phase 4 review 也获得当前 run 的短规则（当前仅 pkg_hint 的 recall + curated），避免「修复后半段才知道教训」；
  3. `_prior_success_block` 检索对 metric 做规范化（小写、token 集合、指标别名）或按 topic+stage 兜底并显式标注不确定；本次 `precision` 对 p343 `Change-point Detection F1 score` 为空即典型案例；
  4. 修复决策（candidate/validate/accept/reject/rollback）写入统一事件账本：在 `tool_events` 事件行增加可选 `kind/stage/file/outcome` 字段（或独立 `repair_events.jsonl`，二选一在实施批评审），保证审计不吃两套互相脱节的日志。
- **理由**：经验注入与工具账本机制已运行但证据形态不足（RESEARCH §3.1.3）；外部 Reflexion/ExpeL/AutoGuide/OpenHands 指向条件化指南 + 可靠反馈 + 统一事件流。
- **回退点**：全部为追加字段/文本格式演进；旧 lessons/tool_events 读取需兼容（缺失字段默认值）。

## 4. 接口草案

```python
# G-1：结构保全（纯函数，stdlib ast）
def class_surface(code: str, symbol: str) -> dict[str, Any]:
    """返回目标类 {bases: list[str], methods: set[str], attrs: set[str]}。"""

def symbol_replacement_regressions(
    before_code: str, after_code: str, symbol: str,
) -> list[str]:
    """before 的基类/方法/类属性在 after 中缺失时返回回归码；否则 []。"""

# G-2：类内 anchor（patch_edit 扩展；保持既有顶层语义）
#   @@EDIT methods.py ClassName.method_name
#   @@INSERT methods.py after=ClassName.method_name
def _locate_anchor(tree: ast.Module, anchor: str) -> ast.AST | None: ...

# G-3：候选预验（事务化）
def validate_probe_candidate(
    files: dict[str, str], *, exp_dir: Path, previous_probe: ProbeResult | None,
) -> CandidateVerdict:
    """临时目录写候选 -> run_probe -> 返回 accepted/regression/timeout 与步骤 diff。"""

# G-5：结构化经验摘要（文本）
def render_guideline_block(run_dir: Path, *, budget_chars: int) -> str: ...
def normalize_metric_key(metric: str) -> tuple[str, ...]: ...
```

- 所有接口都是**纯函数或局部副作用**（临时目录/JSONL），不新增线程/进程常驻、不新增第三方依赖。
- 每个接口都有独立回退：删函数 + 调用点恢复旧路径。

## 5. 替代方案与拒绝理由

| 方案 | 描述 | 拒绝理由 | 代价 |
|---|---|---|---|
| 只加 prompt 约束（口头要求模型「不要丢方法」） | 在修复提示加一行「保留所有类成员」 | 不可机械核验；本次模型已在合规 prompt 下丢方法；SPEC_PROCESS 要求硬约束可核验 | 0 改动、复发概率不变 |
| 引入 LibCST/Bowler/tree-sitter 做 CST 编辑 | 用 CST 局部修改类内方法 | 违反零新增第三方依赖约束；离线需 vendoring；仍需自写成员面不变式 | 新依赖 1 个 + 打包/离线成本 |
| 只把 probe 提前/加严，不做 G-1/G-2 | 仅改 probe 顺序或阈值 | `train` 先失败仍会掩盖 monitor 回归；且修复工具仍会把坏替换写盘；无法阻止类方法丢失 | 低改动但事故仍可复现 |
| 回退到只允许整文件重写（禁止整符号替换） | 删 `_probe_symbol_repair` | p374/p375 现场大文件整文件回复频繁截断（P-267/P-375 防护会整包丢弃），修复几乎总空转 | 修复成功率显著下降 |
| 每轮都跑完整 probe 全步骤 + 全部候选重写 | 预验成本最大化 | 本地 probe 每次 0.5–10 s 且多轮修复（3 轮 × 多个类）会挤压预算；应只跑失败步骤 + 已通过步骤回归 | 时间预算不可控 |

## 6. 不变式（Invariants）

1. **写入边界的不变性**：任何候选代码在写入 `exp_dir` 前必须通过语法检查 + 现有契约检查 + **新增结构保全/回归校验**（G-1/G-3/G-4）；不通过的候选不得改变磁盘上的交付文件。
2. **截断整包拒绝**（P-375 既有不变式）：`truncated=true` 或 `finish_reason=length` 的修复回复不得合并。
3. **安全路径优先**：当类内 anchor 可用时，不得自动升级为整符号替换；升级必须经过 G-1 结构保全校验。
4. **经验读取兼容**：lessons/tool_events 新字段可选，旧文件/旧 run 仍可读取与回放。
5. **零新增依赖 & 不改门禁**：运行时只依赖 stdlib + 既有包；不新增/弱化 pre-commit/CI 门禁判据。

## 7. 与既有约束对账及实施顺序

| 既有约束 | 对账结论 |
|---|---|
| 零新增第三方依赖（[pyproject.toml](../../pyproject.toml#L6-L14)） | 满足：只用 `ast`、既有 `patch_edit`、既有 `run_probe`、既有 JSONL 读写 |
| 不改 U-1..U-5 / D-7 / P-373..P-375 语义 | 满足：本设计未触及 identifiability / truncated-repair-guard 判据 |
| 不新增/弱化门禁 | 满足：G-1..G-5 属 Stage 10 运行时修复路径；非 pre-commit/CI 门禁 |
| 可回退 | 满足：每个单元有独立回退点（§3），接口纯函数/追加字段 |
| 机械可核验 | 满足：G-1/G-3/G-4 均可写回归测试（正例/反例 + 读数字段） |

**建议实施顺序（后续 T1 批）**：

1. **P-A（G-1 + G-2）**：结构保全校验 + 类内 anchor（最直接阻止本次事故；测试：构造丢方法/基类的替换块应被拒、类内 `_bool_mask` anchor 可编辑）
2. **P-B（G-3 + G-4）**：候选预验事务化 + 回归识别与 trace（读数字段在 `repair_trace`；测试：回归候选回滚、原文件不变）
3. **P-C（G-5，可拆）**：结构化指南 + metric 归一 + 决策事件账本（先离线单测再现场）

## 8. 未决项与回退

### 8.1 未决项（四元块）

- **D-1 G-3 预验的步骤集合与超时预算**
  - **判据**：实施批给出每次预验的运行时间与回滚次数读数，并证明不增加现场 run 总耗时超过既定阈值
  - **触发条件**：后续 T1 实施批的第一轮回归测试；超时/预算超限即改策略
  - **当前倾向**：只复验「失败步骤 + 修复前已通过步骤」；单次预验硬超时（复用 probe timeout）后按拒绝处理
  - **证据等级**：E2（设计推断）

- **D-2 G-5 事件账本形态（扩展 tool_events 还是独立文件）**
  - **判据**：选择一种形态后，`tool_events` 既有消费者/加载器单测保持通过，且新事件可被审计脚本读取
  - **触发条件**：实施 P-C 前（或 P-C 第一轮设计细化）
  - **当前倾向**：优先扩展 `tool_events` 可选字段（不新增文件、不破坏旧行 schema）；若字段语义冲突再落 `repair_events.jsonl`
  - **证据等级**：E2

### 8.2 回退确认

- 本批（P-376）零代码、零门禁改动：删除 `spec/arc-stage10-repair-surface-guards/` 两个文档与 PROGRESS P-376 行即可完全回退。
- 后续实施批的每个单元回退点见 §3；G-1/G-2/G-3/G-4/G-5 均可独立关闭/回退。

## 9. P-377 实施记录（G-1 / G-2）

> **实施批**：P-377（T1，`feat/p377-repair-surface-guards`）。本批只实施 G-1 与 G-2；G-3/G-4/G-5 未实施，D-1/D-2 仍开放。

### 9.1 G-1 实现（结构保全校验）

- 新增 `_class_surface(code, symbol)`：解析顶层 `ClassDef` 的 `bases`（含 `keywords`）、类体内 `FunctionDef/AsyncFunctionDef` 方法名集合、`Assign/AnnAssign` 类属性集合（[_code_generation.py L825-855](../../researchclaw/pipeline/stage_impls/_code_generation.py#L825-L855)）。
- 新增 `class_surface_regressions(before, after, symbol)`：before 非类目标 → 返回 `[]`（函数替换维持 P-311 原语义）；类目标要求 after 仍为同名类且 before 的 bases/methods/attrs 全部保留（允许新增/改 body），否则返回回归码列表（[L857-884](../../researchclaw/pipeline/stage_impls/_code_generation.py#L857-L884)）。
- `_replace_symbol` 在 `_is_parseable(merged)` 之后执行该校验，失败 WARN 并返回 `None`（[L886-935](../../researchclaw/pipeline/stage_impls/_code_generation.py#L886-L935)）；`_probe_symbol_repair` 的重写提示同步增加 "Preserve every existing base class, method, and class attribute."。
- 覆盖全部 `_replace_symbol` 调用（仅 `_probe_symbol_repair` 一处）。

### 9.2 G-2 实现（类内方法级 anchor）

- 新增 `_definition_nodes(body)` 与 `_resolve_insert_anchor(tree, anchor)`（[patch_edit.py L206-248](../../researchclaw/pipeline/patch_edit.py#L206-L248)）：支持顶层名、点分路径（`Class.method` / `Outer.Inner.method` 逐层解析）；裸名在顶层找不到时回退到顶层类成员搜索，唯一命中采用，多个命中抛 `anchor_missing` 并提示用 `Class.method`。
- `_insert_after`（[L250-287](../../researchclaw/pipeline/patch_edit.py#L250-L287)）对类成员 anchor 采用 `dedent` 后按 anchor `col_offset` 重新缩进，把 block 作为同级类成员插入 anchor `end_lineno` 之后；顶层 anchor 保持原行为。
- `_probe_block_edit_repair` 协议提示更新为 `after=<definition name or Class.method>`（[_code_generation.py L787](../../researchclaw/pipeline/stage_impls/_code_generation.py#L787)）。

### 9.3 偏差与边界

- **偏差 V-1**：G-1 落在 `_replace_symbol` 而非 `_probe_symbol_repair` 外层（DESIGN §3.1 原写「返回后」）；好处是所有调用者都受保护，函数替换不变。
- **偏差 V-2**：G-2 增加「裸类成员名唯一匹配」回退（原 DESIGN 仅写 `Class.method`）；p375 现场模型发出的就是裸名 `after=_bool_mask`，不兼容裸名则 G-2 解不了现场形态；歧义时拒绝。
- **未实施**：G-3（候选 probe 事务化预验）、G-4（回归识别/trace 扩展）、G-5（经验指南/事件账本）。

## 10. P-384 实施记录（G-3 / G-4）

> **实施批**：P-384（T1，`feat/p384-repair-probe-transaction`）。本批实施 §3.3 G-3（候选 probe 事务化预验）与 §3.4 G-4（修复回归识别与可观测）；G-5 与 D-1/D-2 保持开放。

### 10.1 落地内容

| # | 内容 | 位置 |
|---|---|---|
| 1 | 新增 `stage10_probe_transaction.py`：`probe_step_status` / `probe_failed_steps` / `step_regressions`（pass→fail 或丢失步骤）/ `step_fixes`（先前失败步骤转 ok）/ `candidate_digest` / `alignment_hard_codes` / `CandidateVerdict`（含 `verdict`/`verdict_accepted`/`verdict_reason`/`steps_before`/`steps_after`/`failed_before`/`failed_after`/`regressions`/`fixed`/`diff`/`candidate_digest`/`elapsed_sec`）；`validate_probe_candidate` 把候选写入 `exp_dir` 的临时副本（忽略 `__pycache__`/`*.pyc`）再跑 probe，判定 accepted / regression / no_progress / timeout / probe_error，原 `exp_dir` 不被候选写入 | [stage10_probe_transaction.py](../../researchclaw/pipeline/stage10_probe_transaction.py) |
| 2 | `_code_generation.py` 新增常量 `PROBE_CANDIDATE_PREFLIGHT = True` / `PROBE_CANDIDATE_TIMEOUT_SEC = 180`、`_preflight_probe_candidate`（预验 + 写 `repair_trace` 的 `probe_candidate_preflight` 行：`accepted`/`rejected` 文件列表由 trace 保留，verdict 字段以 `verdict_*` 前缀避免冲突）、`_probe_issues_with_alignment`（把对齐硬失败如 `core_monitor_missing` 附到修复 issue 文本） | [_code_generation.py](../../researchclaw/pipeline/stage_impls/_code_generation.py) |
| 3 | probe repair 循环接线：计算 `_probe_alignment_hard = _alignment_hard_codes(alignment_report)`；`probe_repair_round` trace extra 追加 `failed_steps` 与 `alignment_hard_failures`；修复 issue 文本经 `_probe_issues_with_alignment`；在 `_new_contract_issues` 契约检查之后、写盘之前调用 `_preflight_probe_candidate`，拒绝（regression/no_progress/timeout/probe_error）时 `continue` 不写 `exp_dir`/`files`，日志带 `diff_text()`（含 regressed/fixed 步骤）；接受后才写回原文件并计 `_probe_repaired` | 同上 |
| 4 | 新增 `tests/test_p384_repair_probe_transaction.py` **7 例**：步骤映射/回归/修复/对齐码纯函数；accepted 且 `exp_dir` 原文件不变、候选只在临时副本；regression 拒绝且 `diff` 含回归步骤；no_progress/timeout/probe_error；`_preflight_probe_candidate` 落 trace 行（verdict 字段 + candidate_digest + steps_before/after + elapsed）；`_probe_issues_with_alignment`；循环源码守卫（preflight 在写盘之前 + 常量/字段在位） | [test_p384_repair_probe_transaction.py](../../tests/test_p384_repair_probe_transaction.py) |

### 10.2 偏差与边界

- **偏差 V-3**：`CandidateVerdict.as_dict()` 的布尔/原因键以 `verdict`/`verdict_accepted`/`verdict_reason` 命名，避免覆盖 `repair_trace.record()` 的 `accepted`/`rejected`（文件列表）与 `reason` 字段（初版撞键由测试发现并修正）。
- **偏差 V-4**：验收判定取「修复至少一个先前失败步骤且无 pass→fail 回归」，允许仍有其它失败步骤（多轮修复可继续推进）；timeout/runner 异常一律视为拒绝（不写盘）。
- **偏差 V-5**：预验在每个候选上执行一次 `run_probe`（临时副本），整轮接受后仍走既有整轮复跑；由 `PROBE_CANDIDATE_PREFLIGHT` 常量可一键回退到旧直接写盘路径；单次预验超时复用 `PROBE_CANDIDATE_TIMEOUT_SEC=180`，超时按拒绝处理（对应 D-1 倾向）。
- **偏差 V-6**：对齐硬失败（如 `core_monitor_missing`）以文本附注 + trace 字段进入修复循环与 issue 列表参考；alignment 门仍为 warn 语义，未改任何门禁/退出类。
- **未实施**：G-5（经验指南与事件账本，D-2 台账形态待定）；C 站现场 run；D-1 的现场耗时/回滚读数。

### 10.3 TDD 红→绿与回归读数

| 阶段 | 命令 | 读数 |
|---|---|---|
| **红**（先写测试） | `python -m pytest tests/test_p384_repair_probe_transaction.py -q` | collection **ImportError**（`stage10_probe_transaction` 未创建，0.53 s） |
| **绿**（实现后） | 同上 | **7 passed**（0.73 s） |
| **相关回归 1**（10 文件：p384/p311/p377/p375/p316/p325/p334/p338/late_write_contract_gate/probe_multi_failure） | `pytest ... -q` | **60 passed**（1.56 s） |
| **相关回归 2**（9 文件：probe_layers/stage10_probe_report/repair_trace/repair_budget/repair_guardrails_fixture/p342/p381/p382/p383） | `pytest ... -q` | **104 passed**（11.49 s） |
| **相关回归 3**（8 文件：codegen_truncation/blueprint_size_budget/p340/p301/data_entry/train_entry/monitor_input/integration_probe） | `pytest ... -q` | **128 passed**（10.69 s） |
| **回退点** | 删除 `stage10_probe_transaction.py` 与 P-384 测试、移除 `_code_generation.py` 的 import/常量/两 helper 与循环 preflight 块、恢复 `probe_repair_round` trace extra 两字段、去掉 issue 文本附注即回到 P-377 行为；无配置/schema/门禁变更。 |  |

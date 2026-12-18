---
id: arc-stage10-monitor-contract-DESIGN
type: design
version: 1.0
status: draft
date: 2026-12-18
depends: [arc-stage10-monitor-contract-RESEARCH, arc-stage10-repair-surface-guards-DESIGN, arc-stage10-generation-resume-gates-DESIGN]
upstream: arc-stage10-monitor-contract-RESEARCH
---

# 设计：Stage 10 monitor 契约上游约束、探针发现预检与修复演进

> **Feature**: arc-stage10-monitor-contract（P-390 立项批，T3 / Layer-0；本批只出调研与设计草案，零生产代码 / 零门禁；后续 T1 实施）
> **创建日期**: 2026-12-18
> **状态**: draft（Step 3-4 设计草案；P-391 已实施 S-1..S-4，C 站现场复验登记见 §9）
> **Spec 步骤**: Step 3-4（设计）
> **基于调研**: [RESEARCH.md](./RESEARCH.md)
> **修订**: v1.1（2026-12-18，C 站现场复验登记：§7 现场行更新、新增 §9 现场结果与后续机制观察）

---

## 1. 设计目标

把 P-389 现场暴露的「蓝图不声明 monitor 运行时契约 → 生成代码无 hook → 探针只给粗粒度失败 → 修复提示不具体 → 预验把粗→细进展误判为 no_progress」链路，收敛为四个可独立回退的机制单元：

| 单元 | 一句话 | 主要落点 |
|---|---|---|
| **S-1 上游契约** | 蓝图与单文件生成必须声明 monitor 的 `score`/校准 hook/`build_monitor_inputs`/构造契约，并在 canonical 蓝图写盘与 resume 重放时确定性补齐 | `shared.py` 提示词、`codegen_evidence.py` 新增 `ensure_monitor_entry_contract`、`code_agent.py` 接线 |
| **S-2 探针发现与口径统一** | 探针按结构化契约发现 monitor（允许继承 `score`）、对蓝图声明做全量覆盖与逐类缺失诊断；alignment 静态检查与探针同口径 | `integration_probe.py`（`PROBE_SCRIPT` + 主进程）、`stage10_alignment.py` |
| **S-3 修复指引** | 探针修复与 alignment regen 在 monitor 契约失败时给出可操作 contract checklist，而非裸错误串 | `integration_probe.py:repair_issues`、`_code_generation.py` regen 提示 |
| **S-4 预验进展** | P-384 候选预验认可 monitor 粗粒度失败→类级失败的推进，同时保持严格回归判定与有限轮数 | `stage10_probe_transaction.py` |

**非目标（沿用调研 §6.5）**：不放宽 monitor 运行期评分/常数判据，不改 `_construct_monitor`/`_call_method`/`build_monitor_inputs` 调用语义，不改退出码/门禁/P-268/P-294/P-314/P-315/P-375/P-384/P-386/P-387/P-389 语义，不引入第三方依赖，不自动重写生成后的 Python 代码，不把 alignment 改为硬门禁。

## 2. 设计依据

### 2.1 调研发现到设计决策

| 调研发现（RESEARCH） | 设计决策 | 依据 |
|---|---|---|
| G-1 蓝图提示词只有 data/train/metric/identifiability 四项硬契约，无 monitor 契约；G-2 单文件规则 #12 仅在“已定义 hooks”时要求 builder；p389 蓝图 7 类只有 `update/detect`，生成 378 行 7 类无 hook | **S-1**：蓝图 Requirements 新增 monitor 硬契约；单文件规则 #12 改为 monitor 类必须项；新增 `ensure_monitor_entry_contract` 确定性注入 | RESEARCH §3.1.2 G-1/G-2、§4.1、§4.2；内部先例 [P-261](../arc-stage10-monitor-input-contract/RESEARCH.md)、[P-294](../arc-stage10-monitor-inheritance-and-declared-monitors/RESEARCH.md) |
| G-3 已有 `ensure_data_entry_contract` / `ensure_train_entry_contract` / `ensure_metric_declaration`，在 canonical 写盘与 resume 重放注入，**缺 monitor** | **S-1**：新增幂等纯函数并接入 `_write_canonical_blueprint` 与 `_try_resume_blueprint` 同一两处；注入只补缺失方法/函数不删既有 `update/detect` | [codegen_evidence.py](../../researchclaw/pipeline/codegen_evidence.py#L457-L660)、[code_agent.py](../../researchclaw/pipeline/code_agent.py#L1838-L1840)、[codegen_evidence.py](../../researchclaw/pipeline/codegen_evidence.py#L1304) |
| G-4 `_monitor_classes` 要求本地 `score`；只在零可测类时报错；部分声明缺 hook 静默跳过；`probe_report.expected` 为空 | **S-2**：接受继承的 `score`（本地定义时仍须非 stub）；对蓝图声明做全量覆盖；逐类产生 `missing_class`/`missing_score`/`missing_fit`/`stub` 诊断；`_EXPECTED_BY_STEP` 补 `monitors` | [integration_probe.py](../../researchclaw/pipeline/integration_probe.py#L849-L895)、[L1305-L1331](../../researchclaw/pipeline/integration_probe.py#L1305-L1331)、[L1761-L1794](../../researchclaw/pipeline/integration_probe.py#L1761-L1794)；PEP 544（RESEARCH S-6） |
| G-5 alignment `core_monitor_missing` 要求 `fit_calibration`+`score` 或 `evaluate_monitor`，与探针（`score` + `fit|fit_calibration`）不一致；p389 触发 25 分钟无定向 regen | **S-2**：alignment monitor 检查改为与探针同口径（`score` + 校准 hook，允许 `fit`）；不再把探针不消费的 `evaluate_monitor` 作为等价放行；保留 alignment warn 语义 | [stage10_alignment.py](../../researchclaw/pipeline/stage10_alignment.py#L254-L271)、[L38-L39](../../researchclaw/pipeline/stage10_alignment.py#L38-L39)、RESEARCH §3.1.1（alignment_report 读数） |
| G-6 `repair_issues` 无 `monitors` 分支，修复输入只有裸 error + `Alignment hard failures: core_monitor_missing`；G-8 alignment regen 仅 “Fix: core_monitor_missing” | **S-3**：共享 `monitor_contract_issue_text()` 契约 checklist，`repair_issues` 的 `monitors`/monitor-contract 分支输出它；alignment regen 当硬失败含 `core_monitor_missing` 时附带同一清单；既有分支文本不变 | [integration_probe.py](../../researchclaw/pipeline/integration_probe.py#L225-L406)、[_code_generation.py](../../researchclaw/pipeline/stage_impls/_code_generation.py#L4513-L4536)、RESEARCH §3.1.1（12:22:30 日志）、CRITIC/Self-Debugging（S-1/S-2） |
| G-7 预验按 step 名精确比对：`monitors` 失败消失、`monitor:DriftMonitor` 失败出现 ⇒ `fixed=[]` ⇒ `no_progress`；候选不写盘、循环 `break`，1/3 轮耗尽 | **S-4**：新增 monitor 域粗→细进展判定 `monitor_contract_progress`，只有“旧失败含 `monitors` 且候选已发现 monitor（无 `monitors` 失败或出现 `monitor:*`/`monitor_inputs:` 步骤）且无回归”才记 `progressed`；accepted 条件并入；新增 `progressed` 字段；可通过常量回退 | [stage10_probe_transaction.py](../../researchclaw/pipeline/stage10_probe_transaction.py#L26-L67)、[L200-L228](../../researchclaw/pipeline/stage10_probe_transaction.py#L200-L228)、[_code_generation.py](../../researchclaw/pipeline/stage_impls/_code_generation.py#L5227-L5228)、RESEARCH §3.1.1（repair_trace 行） |
| G-9 p389 的 S-1..S-5 生效；p387 失败不同（monitor 运行期 TypeError） | 本批不触碰 P-389 续跑/smoke/预算/诊断；不改变 P-294/P-250/P-298 的评分判据 | [DESIGN P-389](../arc-stage10-generation-resume-gates/DESIGN.md)、RESEARCH §3.2.4 |

### 2.2 相关 ADR / 既有约束

| 约束 | 内容 | 对本设计的影响 |
|---|---|---|
| ADR-0010（吸收三问，全文内联于 [SPEC_PROCESS](../../spec/SPEC_PROCESS.md) §自包含口径） | 放哪层 / 激活条件 / 未激活副作用 = 0 | 全部属 Layer-1 运行时行为（Stage 10 规划/生成/探针/预验），由 T1 实施批修改；本批零代码；S-4 有独立常量开关，关闭后恢复 P-384 原始行为 |
| P-388/P-389 续跑与最终入账 | `_finalize_blueprint`/`_write_canonical_blueprint` 统一 canonical 摘要；resume 命中需 digest 一致 | S-1 注入在 `_write_canonical_blueprint` 内、resume 重放处调用，保证注入后的 canonical YAML 与最终入账一致 |
| P-268 compile 门、P-314/P-315 蓝图分段、P-375 截断拒绝 | 模块边界/AST/截断判据 | S-1 的蓝图 YAML 序列化不得假设非紧凑格式；不改变截断/分段/compile 判据；注入必须容错（非字典/缺键不崩） |
| P-294 monitor 强制与继承 | blueprint 声明 monitor 时不允许空跳过；`fit` 可继承 | S-2 扩展 `score` 继承并补全量声明校验，方向与 P-294 一致；不削弱 `_class_files` 失败定位 |
| P-250/P-298/P-261/P-264/P-265/P-301/P-323/P-345 | 常数/空分数、builder、构造、参数绑定 | 不改评分/构造/调用逻辑；S-1 注入的伪代码只表达既有契约 |
| P-376/P-384 修复表面守卫 | 预验只接受有进展且无回归的候选；已有 `steps_before/steps_after/fixed/regressions/verdict_reason` | S-4 保留字段与回归/无进展判据；只新增同域细化进展与 `progressed` 字段 |
| 零新增第三方依赖 / 不改门禁与退出码 | 既有红线 | S-1..S-4 仅用 stdlib（`ast`、`hashlib` 等）与仓内模块；不改 `exit_codes.py`/`RETRYABLE_EXIT_CLASSES`/`gate_registry`/pre-commit/CI |

## 3. 机制设计

### 3.1 S-1 上游契约：提示词 + 确定性蓝图注入

**位置**：
- `researchclaw/prompts/shared.py` `architecture_planning` 的 Requirements（现有 L941-L1013，四项硬契约之后）新增第 14 项 **MONITOR ENTRY CONTRACT (hard)**；Blueprint Format/示例补充 monitor 类与 `build_monitor_inputs` 声明形态（不强制示例长度膨胀，可给 1 个紧凑类）。
- 同文件 `generate_single_file` CRITICAL Rules 的 Rule 12（L1250-L1258）改写：由「若定义 hooks 才要求 builder」改为「monitor 模块/类必须项」。
- `researchclaw/pipeline/codegen_evidence.py` 新增 `ensure_monitor_entry_contract(blueprint)`（纯函数，返回 `bool` 表示是否发生注入；模块级常量 `MONITOR_METHOD_NAMES`）。
- `researchclaw/pipeline/code_agent.py`：在 `_write_canonical_blueprint`（现 L1943-L1954 三处 ensure 调用之后）和 `_try_resume_blueprint` 重放链（现 L1838-L1840）追加调用；记录事件/日志（注入方法与类名，不含代码正文）。

**契约定义（S-1 新增，对应既有探针/构造契约）**：
- 触发判据：蓝图 `files[].classes[]` 中存在类名以 `Monitor` 结尾且不以 `Base` 开头的类（与 `_blueprint_monitor_names` 同口径）；无此类则直接返回 `False`，不改蓝图。
- 对每个触发类，向该类的 `methods`（缺失时创建列表）中：
  - 若没有名为 `score` 的条目，追加 `{"name": "score", "signature": "(self, ...)", "pseudocode": "... return per-step finite float scores (len == n_test_steps), non-constant ..."}`；
  - 若既没有 `fit_calibration` 也没有 `fit`，追加 `fit_calibration`（`(self, ...) -> self` 或 None，按 calibration split 拟合校准参数）；
  - 既有 `update`/`detect`/`reset` 等方法与顺序保持在前，不删除、不重命名。
- 对承载 monitor 类的文件（优先文件名含 `monitor` 或 purpose 含 monitor 的第一个），确保其 `functions` 列表含 `build_monitor_inputs`（signature `(dataset, config=None) -> dict`；pseudocode 说明返回供 fit/score 使用的 kwargs 字典：如 `train_scores`/`cal_scores`/`test_scores` 等按项目约定）；若 `functions` 不存在则创建。
- 幂等：已含 `score`、`fit_calibration`/`fit`、`build_monitor_inputs` 的蓝图不产生第二次追加；注入不改变其他类/文件/键；异常形状（非 dict / methods 非 list）跳过并保持原对象，不抛出到主流程。
- **理由**：与 data/train/metric 的既有模式对称（先在规划层让模型写真实实现，再确定性兜底缺失声明），避免在生成期或之后自动改写 Python 代码。

**与 resume/finalize 的一致**：`_write_canonical_blueprint` 生成的 canonical YAML 包含注入结果，`_finalize_blueprint`（L1850-L1891）入账的摘要即注入后内容；`_try_resume_blueprint` 在 digest/输入校验通过后重放同一 ensure 链（P-389 逻辑），不会出现 resume 命中蓝图却无契约的路径。

### 3.2 S-2 探针 monitor 发现契约、全量声明覆盖与 alignment 对齐

**位置**：`integration_probe.py` 的 `PROBE_SCRIPT` 模板（`_monitor_classes`，L849-L895；`_monitor_missing_failure`/`run()` monitors 分支，L1305-L1331）、`_EXPECTED_BY_STEP`（L1761-L1794）、模块级诊断 helper（新增）；`stage10_alignment.py`（`MONITOR_HOOKS`/`MONITOR_ALT` L38-L39；`hard_checks` L254-L271）。

**发现判据（模板内）**：
1. 对每个蓝图声明 monitor 名字 `expected_monitors` 与工程中定义的类做对应：
   - 类不存在 → `reason="missing_class"`；
   - 类存在：用运行时 `getattr(cls, "score", None)` 检查可调用（允许继承）；若缺失/不可调用 → `missing_score`；
   - 本地 `__dict__`/AST 中若存在 `score`/`fit`/`fit_calibration` 定义但体为 stub（`pass`/`...`/纯 `return None` 等，沿用 P-294 的 stub 判据）→ `stub`；
   - `fit_calibration`/`fit` 均不可调用 → `missing_fit`；若本地定义均 stub → `stub`；
   - 以上通过 → `ok`。
2. 发现集合 `monitors` 包含所有有效类（保留 P-294 的“父类存在且子类有效时排除父类”规则），既含蓝图声明也含额外定义的 monitor 类。
3. `monitors` 步骤：
   - 若 `expected_monitors` 非空且任一声明不是 `ok`（或发现的 `monitors` 为空）→ 追加 step `"monitors"` `ok=False`，error=`monitor contract unmet: <declared> but missing: <Class(reason), …>`，并在 step 详情中附 `missing` 列表（不破坏现有 `steps[].name/ok` 结构；T1 需同步更新 `_EXPECTED_BY_STEP["monitors"]` 文案）。
   - 若 `expected_monitors` 为空且没有任何 monitor 类 → 保持现有跳过行为（无 monitor 实验不受影响）；若 `expected_monitors` 为空但发现任意有效 monitor → 照常测试。
   - 若所有声明均 `ok` → 按现有逐类 probe 流程（`monitor_inputs`/`fit`/`score`/`monitor:<Class>`）；若后续某类运行期失败，`monitors` 步骤可不追加或 `ok=True`（与现有“无 monitors 摘要步”语义兼容，见 S-4 进展判定使用两组信号）。
4. **自洽性/性能**：`monitor_contract_status` 只做 AST + `getattr`/`inspect`，不执行用户代码；`PROBE_SCRIPT` 保持独立脚本无 researchclaw import（与当前注入方式一致）。

**alignment 对齐（主进程）**：
- `stage10_alignment.hard_checks` 的 `monitor_expected` 分支不再用“必须同时字面命中 `fit_calibration` 与 `score` 或 `evaluate_monitor`”的宽松/不一致判据，改为调用与探针同语义的静态辅助 `monitor_contract_status`（基于 `files` AST 类定义 + 方法名；允许继承 `fit`/`fit_calibration`；允许 `score` 在基类被继承；本地 stub 仍判缺失）；只要所有蓝图声明 monitor 不满足 → `hard_failures` 仍产出 `core_monitor_missing`（保持既有 code 名与 warn 语义不变；detail 可附逐类缺失原因）。
- 说明：探针端（模板字符串）与主进程静态 helper 共享同一规则常量（通过 `_PROBE_CONTRACT_HEADER` 注入 `MONITOR_CALIBRATION_HOOKS = ("fit_calibration", "fit")` 等），避免再次漂移。

### 3.3 S-3 修复指引：monitor 契约 checklist

**位置**：`integration_probe.py` 的 `repair_issues`（L225-L406，新增 `failed_step == "monitors"` 或 error 含 `"monitor contract unmet"` 分支）；`_code_generation.py` alignment regen 提示拼接处（L4513-L4536，在 `SUGGESTIONS` 处追加 monitor 定向指引）；复用同一文本构造函数（可放 `integration_probe.py` 模块级 `monitor_contract_issue_text(expected_monitors, missing=None)` 并在 `stage_impls` import；如需避免循环依赖可在 `stage10_alignment.py` 或轻量新模块放置，T1 决定但须单一真值源）。

**文本骨架（中文/英文与现有 prompt 语言一致，英文为主）**：
```
monitor contract is unmet. Blueprint declares monitors: <names>.
Required runtime contract for EVERY concrete monitor class:
- Keep existing class names and update()/detect()/reset() APIs unchanged.
- Define score(self, ...) returning a non-empty, finite, non-constant 1-D float array
  over the test split (one score per test timestep/step).
- Define fit_calibration(self, ...) (or fit(self, ...)) called on the calibration split;
  it may store thresholds/parameters and return self or None.
- Constructor must remain compatible with (config, model, dataset) by name or a
  valid subset (tuning-only / no-arg fallbacks are accepted by the probe).
- Keep a module-level build_monitor_inputs(dataset, config=None) -> dict if monitor
  hooks are used (returns kwargs for fit/score).
Missing per class: <Class: reason, ...>   # 若 S-2 提供
Do not remove classes or wrap monitor output in model/tensor objects; return plain floats.
```
- 既有 `data_entry/dataset_none/dataset_shape/train/constant/empty/ctor` 分支文本与顺序不变；`_probe_issues_with_alignment` 仍追加 `Alignment hard failures: <codes>`（P-376/P-384 测试不变）。
- `probe_report.json`：`failed_step="monitors"` 时 `expected` 非空（来自 `_EXPECTED_BY_STEP["monitors"]`），`error` 仍保留核心 message（原测试若对 message 子串断言需兼容：S-2 的错误消息保留 `"monitor contract unmet"` 前缀与声明列表，追加 `missing:` 后缀）。

### 3.4 S-4 P-384 预验：monitor 粗→细进展识别

**位置**：`researchclaw/pipeline/stage10_probe_transaction.py`（现有 L26-L67 纯函数、L144-L228 `validate_probe_candidate` 与 `CandidateVerdict`）；`stage_impls/_code_generation.py` 修复循环（L5227-L5228）无需修改——当 verdict accepted 且写入成功时 `_probe_repaired` 计数递增，自然进入下一轮探针/修复；若 S-2 后探针再次返回失败，下一轮修复面对 `monitor:DriftMonitor` 类级错误。

**判定规则（在 `probe_candidate_preflight` 内，不改变既有字段）**：
- 输入 `previous`、`candidate` 的 `steps`（与现有 `probe_step_status` 同源）。
- 定义 monitor 域步骤：
  - 粗步骤名 `monitors`（S-2 的契约发现/总检）；
  - 细步骤名以 `monitor:` 或 `monitor_inputs:` 开头（现有每类步骤，[_code_generation.py L304-L319](../../researchclaw/pipeline/stage_impls/_code_generation.py#L304-L319) 前缀约定）。
- `regressions`：仍按既有 `step_regressions(previous, candidate)`（先前 `ok=True` 且候选明确 `ok=False` 的步骤）判定，**不变**。
- 新增 `monitor_contract_progress(previous, candidate) -> list[str]`（纯函数）：
  - 仅当 previous 的失败步包含 `monitors`（`probe_step_status(previous)["monitors"] is False`）时启用；
  - 若 candidate 的 `monitors` 步不存在或为 `True`，且存在至少一个 `monitor:*`/`monitor_inputs:*` 步骤（任意 ok 状态），或 candidate 的 `monitors` step 附带的发现数 `discovered >= 1` → 返回 `["monitors->monitor_discovery"]` 作为进展信号；
  - 若 candidate 仍是 `monitors=False`（契约仍 unmet）→ 返回 `[]`（无进展）。
  - 其他外域新失败（如 data/train/entrypoint）不视为进展（除非它不在 previous 通过集因 previous 提前退出而未执行——此时按 P-384 原逻辑处理：未通过集外的失败仍会阻止 “accepted”？见下）。
- **accepted 条件**：`not regressions and (bool(step_fixes) or bool(progressed))`；另为避免“把回归换名当进展”，要求 `step_regressions` 为空；对 candidate 中出现的、既不在 previous 通过集也不在 previous 失败集的新域失败（如 previous 因 `monitors` 早停而 candidate 发现了 monitor 但 entrypoint 失败），**仅允许 monitor 域细化步骤**视为进展；若同时出现非 monitor 域新失败，T1 应继续按原 P-384 no_progress 处理（保守；p389 候选仅出现 `monitor:DriftMonitor`，满足条件）。
- `CandidateVerdict` 新增字段 `progressed: list[str]`（默认 `[]`），`as_dict()`/trace 行同步写入；`verdict_reason` 在只有 progressed 无 fixed 时使用 `"progress"`（或 `"accepted_progress"`，T1 固定单一口径并在测试中钉死）；现有字段 `fixed`/`regressions`/`accepted`/`verdict_reason` 语义保持不变；无 monitor 场景输出与原版逐字段一致。
- **回退开关**：`MONITOR_PREFLIGHT_PROGRESS_ENABLED = True`（模块常量）；置 `False` 时 `monitor_contract_progress` 直接返回 `[]`，行为回到 P-384 原样。轮数仍受 `PROBE_REPAIR_ROUNDS=3` 限制，不新增重试。

## 4. 接口 / 回退点（实施批 T1 对齐用）

```python
# S-1 codegen_evidence.py（纯函数；不改写已存在键；异常形状返回 False）
MONITOR_HOOK_CALIBRATION_NAMES: tuple[str, ...] = ("fit_calibration", "fit")
def ensure_monitor_entry_contract(blueprint: dict[str, Any]) -> bool: ...

# S-1 code_agent.py 接线（两处）
# _write_canonical_blueprint: 现有 ensure_* 后新增 monitor 注入 + 日志
# _try_resume_blueprint: 重放 ensure_* 时同样包含 monitor

# S-2 integration_probe.py 模块级静态 helper（主进程 alignment + 诊断复用）
def monitor_contract_status(files: dict[str, str], expected_monitors: list[str]) -> list[dict[str, str]]:
    """返回 [{name, file, reason: ok|missing_class|missing_score|missing_fit|stub}]；纯 AST。"""

# S-2 PROBE_SCRIPT（raw string 内同步实现同语义；经 _PROBE_CONTRACT_HEADER 注入常量）
MONITOR_CALIBRATION_HOOKS = ("fit_calibration", "fit")
def _monitor_classes(project, expected=None) -> tuple[dict[str, type], list[dict[str, str]]]: ...

# S-2 _EXPECTED_BY_STEP 新增
#   "monitors": "All blueprint-declared concrete monitor classes expose score() with fit_calibration()/fit()"

# S-3 integration_probe.py
def monitor_contract_issue_text(expected_monitors: list[str],
                                missing: list[dict[str, str]] | None = None) -> str: ...
# repair_issues(): 若 failed_step == "monitors" 或 "monitor contract unmet" in error → 使用上述文本

# S-4 stage10_probe_transaction.py
MONITOR_PREFLIGHT_PROGRESS_ENABLED: bool = True
def monitor_contract_progress(previous: dict[str, Any], candidate: dict[str, Any]) -> list[str]: ...
# CandidateVerdict 增加 progressed: list[str]；accepted = not regressions and (fixed or progressed)
```

**回退点**：

| 单元 | 回退方式 | 回退后行为 |
|---|---|---|
| S-1 | 禁用 ensure 调用（或只保留 prompt 改动） | 蓝图无确定性 monitor 注入，回到 P-389 行为（提示词改动可独立保留/回退） |
| S-2 | 模板/静态判据各留开关（T1 可加 `MONITOR_DISCOVERY_STRICT`）；关闭后回到本地要求 `score`、零可测才失败 | 与 P-294 当前行为一致 |
| S-3 | 文本 helper 仅在新增分支调用；回退分支即回原裸错误串 | P-376/P-384 文本不变 |
| S-4 | `MONITOR_PREFLIGHT_PROGRESS_ENABLED=False` | 完全回到 P-384 预验判定（p389 类候选仍判 no_progress） |

## 5. 被拒绝的替代方案（含代价）

| 替代 | 拒绝理由 | 代价 |
|---|---|---|
| 仅强化提示词（不改蓝图注入/探针/修复/预验） | p389 模型已忠实实现蓝图；提示易漏且无法覆盖 resume 旧蓝图；修复与预验缺陷仍在 | 改动最小但成功不确定，需多轮现场试错 |
| 在 Phase 2 后自动 AST 注入 monitor 方法 | monitor 类有基类/子类与算法语义，自动生成的实现易是 stub/常数分数，违反防虚假跳过（P-250/P-294/P-298）且引入不可预期运行时行为 | 表面省 token，实际引入伪通过风险与维护黑洞 |
| 放宽探针接受 `update()` 返回 float | 无法验证标定分割与测试分割语义，`update` 返回值不是 monitor 质量分数；等于取消 monitor 覆盖 | 会放过无信息 monitor；与 P-294 反虚假跳过冲突 |
| 把 alignment 改 hard 门禁直接阻断 Stage 10 | 改变门禁语义/退出码分类（红线）；且 alignment 是 LLM/文本判据易误杀，P-376 已定 warn 语义 | 引入新失败路径与既有测试回归 |
| 仅提高 `PROBE_REPAIR_ROUNDS` | 预验拒绝第一步候选且循环 `break`，加轮数不生效；宽松无界重试放大成本 | 无效且更贵 |
| 预验接受任意新失败步 | 会放过破坏已通过步骤或引入无关故障的候选（P-376 G-3/G-4 的初衷） | 回归无法拦截 |
| 用 `typing.Protocol` runtime_checkable 替代探针 AST/执行检查 | 只能检查成员存在，不检查 stub/返回非空有限非常数/构造签名/覆盖率 | 弱化契约，且无法验证行为 |
| 引入 pydantic/jsonschema 强校验蓝图 schema | 第三方面依赖违背零依赖红线；蓝图是生成式开放 YAML，严格 schema 会引入大量误拒与修复噪声 | 重工程量，超出本批 |

## 6. 不变式与验证口径

1. **零新增依赖**：仅 stdlib + 仓内模块；不改 `pyproject.toml`/requirements。
2. **零门禁/退出码变更**：`exit_codes.py`、`RETRYABLE_EXIT_CLASSES`、`gate_registry`、pre-commit、CI 不动；alignment 仍 warn 语义；本批零代码。
3. **既有语义保持**：P-268 compile/AST 门、P-314/P-315 蓝图 compact/segmented、P-375 截断拒绝、P-384 候选临时副本与回归拒绝、P-386/P-387 语法恢复/exit_class、P-389 S-1..S-5（resume/smoke/预算/诊断）逐项不变；本批不改 `_check_scores`、`_construct_monitor`、`_call_method`、`build_monitor_inputs` 调用。
4. **确定性**：`ensure_monitor_entry_contract` 对同一蓝图幂等；输入不修改/不抛异常；`monitor_contract_status`/`monitor_contract_progress` 纯函数、无 IO、无随机；`PROBE_SCRIPT` 内外判据同常量同语义。
5. **诚实边界**：S-1 注入只保证蓝图声明了契约方法，生成代码仍可能写出 stub/错误实现；那部分由 S-2 探针（score 非空/非常数、fit/ctor）与后续修复/预验（S-3/S-4）兜底，不在本设计宣称“生成必正确”。
6. **未来 T1 验收锚点（供 Step 5/7 细化）**：
   - S-1：fixture 蓝图缺 hook → 注入 `score`+`fit_calibration`+`build_monitor_inputs`、二次调用不变、无 monitor 蓝图不变、resume 重放一致、canonical digest == 磁盘（既有 P-389 断言不变）。
   - S-2：继承 `score` 的 monitor 可被发现并跑 score；声明 3 类仅 1 类有 hook → failed_step=`monitors` 且 missing 列出 2 类；stub score → 报 `stub`；alignment `fit()+score()` 不误报、仅 `evaluate_monitor` 不再放行；`probe_report.expected` 非空；P-294 既有测例保持通过。
   - S-3：`failed_step="monitors"` 的 `repair_issues` 含完整契约 checklist 与缺失类名；data/train/ctor 分支文本回归不变。
   - S-4：p389 形状 `steps_before` 含 `monitors:false` → `steps_after` 含 `monitor:DriftMonitor:false` 且无回归 → accepted、`progressed` 非空、候选写盘、下一轮可继续（总轮 ≤3）；仍为 `monitors:false` 或 `monitors` 无变化 → no_progress；先前通过步骤变 false → regression 拒绝；无 monitor 场景 trace 与原版一致；开关关闭回 P-384 原判。

## 7. 与既有约束对账及建议实施顺序

| 阶段 | 单元 | 理由（依赖顺序） |
|---|---|---|
| T1-a | S-1（提示词 + ensure 接线） | 先阻断源头：后续现场运行才可能产出带 hook 的蓝图/生成代码；不依赖探针改动 |
| T1-b | S-2（探针发现/诊断 + alignment 口径 + expected 文案） | 为 S-3 提供逐类 missing 诊断、为 S-4 提供稳定步骤/发现信号；同批改 `PROBE_SCRIPT` 与静态 helper |
| T1-c | S-3（修复指引） | 依赖 S-2 的缺失原因/契约文本；改动 `repair_issues` 与 regen 提示，注意 issue_digest 变化与既有测试 |
| T1-d | S-4（预验进展） | 依赖 S-2 的步骤命名/诊断；单独加回退常量与纯函数单测，最后验证与 P-384 回归共存 |
| 现场 | C 站复验（2026-12-18 已执行，后续批 C-20，见 §9） | 部署 commit `0c110c5` 重跑 Stage 10：S-1 提示词与 S-2 alignment 生效，但现场失败于 `dataset_shape`、segmented blueprint detail 丢失、probe 修复续写编译失败即 break；S-3/S-4 未触发 |

**本批（P-390）范围**：仅 Step 1-4（RESEARCH + DESIGN 草案）+ 会话决策流 + PROGRESS/CONSOLE/REPO_STATS 同步；Step 5-7（IMPLEMENTATION/CHECKLIST）与 Step 9 T1 实施另行立项/授权后执行。

## 8. 未决项与回退（四元块摘要，详见 RESEARCH §6）

| ID | 判据 / 触发 / 倾向 / 证据 | 回退 |
|---|---|---|
| D-1 | 判据：monitor 蓝图注入覆盖 `score`+校准 hook+`build_monitor_inputs`，幂等、无 monitor 不变、resume 一致；触发：T1 S-1；倾向：`ensure_monitor_entry_contract` + 提示词；证据：E1+E2 | 关闭两处接线回到 P-389 行为 |
| D-2 | 判据：继承 score 可发现、全量声明覆盖、逐类 missing reason、alignment 同口径、expected 非空、既有评分判据不变；触发：T1 S-2；倾向：模板与主进程 helper 同常量；证据：E1+E2 | 关闭严格发现开关回 P-294 行为 |
| D-3 | 判据：`monitors` 修复提示含完整契约 checklist + 缺失类；alignment regen 带同一清单；数据/训练分支不变；触发：T1 S-3；倾向：共享文本 helper；证据：E1+E2 | 仅停用新增分支回原裸错误串 |
| D-4 | 判据：`monitors` 粗失败→`monitor:<Class>` 细失败且无回归 = 进展可写盘；无变化/回归仍拒；轮数不变；触发：T1 S-4；倾向：`monitor_contract_progress` + `progressed` + 常量开关；证据：E1+E2 | `MONITOR_PREFLIGHT_PROGRESS_ENABLED=False` |

## 9. C 站现场复验结果与后续机制观察（2026-12-18，后续批 C-20）

> 详细读数见 [CHECKLIST.md](./CHECKLIST.md) §9；实施记录见 [IMPLEMENTATION.md](./IMPLEMENTATION.md) §10。

- **现场结果**：commit `0c110c5` 部署 `~/arc-p391-src`，run `~/arc-runs/p391-onsite-stage10`（7387.4 s / 50.77M tokens，`exit_class=probe_contract`）：`failed_step=dataset_shape`（`dataset has no 'X' key`）。生成 `monitors.py` 573 行/9 类含继承 `score`/`fit_calibration` 与 `build_monitor_inputs`；alignment 硬失败无 `core_monitor_missing`；但原 run 未到达 `monitors` 探针；隔离诊断补合法 data/models 后 `run_probe` 通过 7 个 monitor 类与 entrypoint。
- **S-1..S-4 对应**：S-1 单文件提示词生效但确定性注入因蓝图 segmented detail 丢失（`monitors.py` 无 `classes`）未触发；S-2 alignment 生效、探针原 run 未触发；S-3/S-4 现场未触发。
- **现场暴露的三个机制缺口**（后续批做根因/机制更新 vs 补丁决策）：
  1. `_segmented_blueprint` 的 detail 调用 YAML 解析失败被静默跳过，`_merge_blueprint_details` 只合并非空 list；`_is_valid_blueprint` 不要求每文件含细节，致 `ensure_*`/`expected_monitors` 失明。
  2. 数据入口契约仅按 `DATA_ENTRY_PREFIXES`/`SUFFIX` 名称匹配：`ensure_data_entry_contract` 因蓝图有 `load_dataset`（返回 `dict[str, DataLoader]`）短路，未补 `get_dataset`；探针 `_call_dataset` 按模块变量首匹配选中 `load_dataset`，不检查形状，忽略后续合法 `get_dataset`。
  3. probe 修复 `_request_repair_response` 对截断回复续写拼接未做语法/边界校验，编译失败后 `_probe_repaired=0` 使循环在第 1 轮 `break`（预算 3 轮），且失败候选不进入 P-384 preflight/P-391 progressed trace。

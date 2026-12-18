---
id: arc-stage10-monitor-contract-IMPLEMENTATION
type: design
version: 1.1
status: verified
date: 2026-12-18
depends: [arc-stage10-monitor-contract-DESIGN, arc-stage10-monitor-contract-RESEARCH]
upstream: arc-stage10-monitor-contract-DESIGN
---

# 实施：Stage 10 monitor 契约上游约束、探针发现预检与修复演进

> **Feature**: arc-stage10-monitor-contract（P-390 设计 → P-391 T1 实施）
> **创建日期**: 2026-12-18
> **状态**: verified（P-391 实施完成，见 §9；C 站现场复验登记见 §10）
> **Spec 步骤**: Step 5-6（实施文档与评审）；Step 9（TDD 实现）
> **基于设计**: [DESIGN.md](./DESIGN.md) §3-§4
> **基于调研**: [RESEARCH.md](./RESEARCH.md) §3-§4、§6
> **修订**: v1.1（2026-12-18，新增 §10 C 站现场复验记录：首轮读数、S-1..S-4 现场核对与缺口登记）

---

## 1. 实施概述与边界

本实施计划把 P-390 设计的 S-1..S-4 在 T1 批 P-391 落地，顺序 **T1-a S-1 → T1-b S-2 → T1-c S-3 → T1-d S-4**：

| 阶段 | 单元 | 文件 | 目标 |
|---|---|---|---|
| T1-a | S-1 上游契约 | [shared.py](../../researchclaw/prompts/shared.py)、[codegen_evidence.py](../../researchclaw/pipeline/codegen_evidence.py)、[code_agent.py](../../researchclaw/pipeline/code_agent.py) | 蓝图/单文件 prompt 增 monitor 契约；新增幂等 `ensure_monitor_entry_contract` 并接入 canonical 写盘 + resume 重放 |
| T1-b | S-2 发现/口径 | [integration_probe.py](../../researchclaw/pipeline/integration_probe.py)、[stage10_alignment.py](../../researchclaw/pipeline/stage10_alignment.py) | 探针允许继承 `score`、全量校验蓝图声明、逐类 missing 诊断、`expected` 补 `monitors`；alignment 同口径（支持 `fit`，不再以 `evaluate_monitor` 放行） |
| T1-c | S-3 修复指引 | [integration_probe.py](../../researchclaw/pipeline/integration_probe.py)、[_code_generation.py](../../researchclaw/pipeline/stage_impls/_code_generation.py) | `repair_issues` 增 `monitors` 分支 + 共享 `monitor_contract_issue_text`；alignment regen 附 monitor 定向指引 |
| T1-d | S-4 预验进展 | [stage10_probe_transaction.py](../../researchclaw/pipeline/stage10_probe_transaction.py) | `monitor_contract_progress` 认可 `monitors` 粗失败→`monitor:*` 细失败（无回归、无外域新失败）；新增 `progressed` 字段与回退常量 |

**边界**：零新增第三方依赖；不改 `exit_codes.py`/`RETRYABLE_EXIT_CLASSES`/`gate_registry`/pre-commit/CI；不改 P-268/P-294/P-314/P-315/P-375/P-384/P-386/P-387/P-389 与 P-250/P-261/P-264/P-265/P-298/P-301/P-323/P-345 既有语义；只改运行时已批准单元与新增测试。

## 2. 任务拆解与实施顺序

1. **T1-a（S-1）**：新增 `tests/test_p391_monitor_contract.py` 中 S-1 用例（红）→ 改 prompt 与 ensure 接线（绿）。
2. **T1-b（S-2）**：S-2 探针/alignment 用例（红）→ 改 `PROBE_SCRIPT`、`monitor_contract_status`、`stage10_alignment.hard_checks`、`_EXPECTED_BY_STEP`（绿）。
3. **T1-c（S-3）**：S-3 修复文本用例（红）→ 加 `monitor_contract_issue_text`、`repair_issues` 分支、regen 指引（绿）。
4. **T1-d（S-4）**：S-4 预验用例（红）→ 加 `monitor_contract_progress`、`CandidateVerdict.progressed`、accepted 条件与常量开关（绿）。
5. 回归：`test_integration_probe.py`、`test_stage10_alignment.py`、`test_p384_repair_probe_transaction.py`、data/train/metric entry contract、prompt hygiene、`test_p301/p323/p344/p345`、smoke/validator 相关。
6. Step 10：ADD 审计、CHECKLIST 回填、session/PROGRESS/派生视图与全门禁。

## 3. 改动清单（计划）

| 文件 | 改动类型 | 说明 |
|---|---|---|
| `researchclaw/prompts/shared.py` | 改 | `architecture_planning` Requirements 增第 14 项 MONITOR ENTRY CONTRACT；`generate_single_file` Rule 12 改为 monitor 类必须项 |
| `researchclaw/pipeline/codegen_evidence.py` | 改 | 新增 `MONITOR_HOOK_CALIBRATION_NAMES`、`ensure_monitor_entry_contract`（纯函数，幂等） |
| `researchclaw/pipeline/code_agent.py` | 改 | import 并接入 `_write_canonical_blueprint`、`_try_resume_blueprint` |
| `researchclaw/pipeline/integration_probe.py` | 改 | 模块级 `MONITOR_CALIBRATION_HOOKS`、`monitor_contract_status`、`monitor_contract_issue_text`；`PROBE_SCRIPT` 的 `_discover_monitor_classes`（保留 `_monitor_classes` 兼容签名）+ run() 全量校验/诊断；`_EXPECTED_BY_STEP["monitors"]`；`repair_issues` 新分支 |
| `researchclaw/pipeline/stage10_alignment.py` | 改 | `hard_checks` monitor 判据改为调用 `monitor_contract_status`；保留 `core_monitor_missing` 码与 warn 语义 |
| `researchclaw/pipeline/stage_impls/_code_generation.py` | 改 | import `monitor_contract_issue_text`；alignment regen 提示在 `core_monitor_missing` 硬失败时附契约 checklist |
| `researchclaw/pipeline/stage10_probe_transaction.py` | 改 | 新增 `MONITOR_PREFLIGHT_PROGRESS_ENABLED`、`monitor_contract_progress`；`CandidateVerdict` 增 `progressed` 并参与 accepted/diff/as_dict |
| `tests/test_p391_monitor_contract.py` | 新增 | S-1..S-4 红→绿用例 + 回归不变式 |
| `docs/PROGRESS.md` / `docs/CONSOLE.md` / `docs/REPO_STATS.md` | 改 | P-391 登记与派生视图刷新 |
| `spec/arc-stage10-monitor-contract/{IMPLEMENTATION,CHECKLIST}.md` | 新增 | Step 5-7/10 文档与实测回填 |

## 4. 接口与实现细节（签名 + 回退点）

### 4.1 S-1 上游契约

- `shared.py`：`architecture_planning` Requirements 第 13 项之后追加：
  `14. MONITOR ENTRY CONTRACT (hard): when the plan/topic uses monitor classes (e.g. drift/change monitors), the blueprint MUST declare a dedicated monitor module (prefer monitors.py) where EVERY concrete monitor class (name ending Monitor, excluding abstract Base*) exposes score(...) returning a non-empty finite non-constant 1-D array over the test split and fit_calibration(...) (or fit(...)) for calibration; the module MUST declare build_monitor_inputs(dataset, config=None) -> dict; constructors must accept (config, model, dataset) or a compatible subset; update()/detect()-only classes do NOT satisfy the runtime probe.`（不删除 `update/detect`，只补契约方法）
- `shared.py` Rule 12 改为 `MONITOR CONTRACT`：若文件定义名称以 `Monitor` 结尾的类，每个具体 monitor 类必须定义 `score` + `fit_calibration`/`fit`（否则仅 update/detect 不算契约）、构造函数兼容 `(config, model, dataset)`；若定义 monitor hooks 则定义 `build_monitor_inputs(dataset, config=None)`；保留关键词 `fit_calibration`/`score`/`build_monitor_inputs`/`constant zero series is rejected`。Rule 13-20 原文与编号不动。
- `codegen_evidence.py`：
  ```python
  MONITOR_HOOK_CALIBRATION_NAMES: tuple[str, ...] = ("fit_calibration", "fit")
  def ensure_monitor_entry_contract(blueprint: dict[str, Any]) -> bool: ...
  ```
  规则：用 `_blueprint_file_entries`；识别 `classes[].name` 以 `Monitor` 结尾且不以 `Base` 开头（与 `_blueprint_monitor_names` 同口径）；无命中返回 False；对每个命中类补齐 `methods` 中缺失的 `score`/`fit_calibration`（仅追加、保留既有顺序与 `update/detect`）；对承载 monitor 类的文件（优先含 monitor 前缀/首个）若全蓝图没有 `build_monitor_inputs` 函数声明则追加到 `functions`；非法结构跳过不抛；返回是否修改。
- `code_agent.py`：`_try_resume_blueprint` 重放链与 `_write_canonical_blueprint` 在 train ensure 后调用；`_write_canonical_blueprint` 注入时 `_log_event("  Probe monitor contract injected: score() + fit_calibration()/fit()")`。
- **回退点**：移除两处 ensure 调用即回 P-389 行为；prompt 改动可独立保留/回退。

### 4.2 S-2 探针发现与 alignment 对齐

- `integration_probe.py` 模块级：
  ```python
  MONITOR_CALIBRATION_HOOKS: tuple[str, ...] = ("fit_calibration", "fit")

  def monitor_contract_status(
      files: Mapping[str, str], expected_monitors: list[str] | None = None,
  ) -> list[dict[str, str]]: ...
  ```
  返回 `[{"name","file","reason"}]`，reason ∈ `ok|missing_class|missing_score|missing_fit|stub`；纯 AST：
  - 仅扫描 `.py`（跳过 `main.py`，与探针一致）；解析类、局部方法、基类名（项目内可解析的继承链）。
  - 方法有效性：本地有定义时非 stub（`pass`/`...`/`raise`/纯常量/仅 docstring 视为 stub）；本地没有时沿项目内基类查找继承实现；`score` 需有效；`fit_calibration` 或 `fit` 任一有效。
  - expected 非空时按名字逐个给 reason；expected 为空时目标为所有名称以 `Monitor` 结尾且不以 `Base` 开头的类；无目标返回 `[]`。
- `PROBE_SCRIPT`：`_PROBE_CONTRACT_HEADER` 注入 `MONITOR_HOOKS = ('fit_calibration', 'fit')`；将 `_monitor_classes` 拆为 `_discover_monitor_classes(project, modules, expected_monitors=None)` 返回 `(found, status_by_name, missing)`，并保留 `_monitor_classes(project, modules)` 兼容包装（返回 `found`）。
  - 继承 `score` 可接受（`getattr(cls, "score")` 可调用），但本地若定义了 `score`/`fit_calibration`/`fit` 仍按 P-294 检查非 stub；父类过滤规则保持（found 中某类的项目内基类被排除）。
  - 状态按原始有效类判定（父类被过滤出 `found` 仍可对 expected 报 `ok`；但若 expected 只有父类且 found 非空则正常）。
  - `run()`：`expected_monitors` 非空时，任一 expected 状态非 `ok` → 追加 `monitors` 失败步，`error="monitor contract unmet: blueprint declares <names> but missing: <Name(reason), ...>"`（保留原有 `monitor contract unmet` 前缀与 `DeclaredMonitor` 名称），step 附 `missing` 列表；`files` 用 `_class_files(project, expected)` 或包含 monitor 类的文件；返回 `_result(False, "monitors", ...)`。
  - `expected_monitors` 为空且无任何可测类 → 保留 `skipped: no monitor classes`；`expected_monitors` 为空但发现有效类 → 按原流程逐类 probe。
  - 新增 `_EXPECTED_BY_STEP["monitors"] = "all blueprint-declared concrete monitor classes expose score() with fit_calibration()/fit()"`。
- `stage10_alignment.py`：`hard_checks` 中 `monitor_expected` 判断保持不变；改为：
  - 从 blueprint 提取 monitor 类名（`files[].classes[]` 中 `endswith("Monitor")` 且非 `Base*`；兼容 `symbols` 中 `*Monitor` 名）；
  - `statuses = monitor_contract_status(files, expected or None)`；
  - 若蓝图声明了 monitor 类：任一 expected 状态非 ok → `failures.append({"code": "core_monitor_missing", "detail": "monitor expected but contract unmet: <Name(reason)>..."})`；`evaluate_monitor` 不能掩盖已声明类的缺失；
  - 若蓝图未声明具体 monitor 类：保留旧 `evaluate_monitor` 兼容（P-254 对齐校准夹具 `monitor_alt_metric` 与 4 个语义用例已锁定该标签），否则以 `monitor_contract_status` 自动目标判定；无有效 hooks 仍报 `core_monitor_missing`；
  - `MONITOR_HOOKS`/`MONITOR_ALT`/`CORE_NAMES` 保留供 evidence body 提取。
  - **实施时偏差登记（P-391）**：P-390 DESIGN §3.2 原意是「`evaluate_monitor` 不再放行」；实施首轮红→绿测试暴露 `test_alignment_calib.py` 4 个用例（含 aligned 夹具 `monitor_alt_metric`）依赖该兼容路径。为不改变既有 P-254 E1 校准基准/标签与指标断言，本批将「不再放行」限定在**蓝图声明具体 monitor 类**的场景（p389 场景命中），未声明类时保留 legacy 兼容；已登记于 CHECKLIST §3。
- **回退点**：探针 strict 校验由 `MONITOR_DISCOVERY_STRICT`（模板内常量，默认为 True）控制；置 False 时恢复旧 `_monitor_classes` 行为（仅本地 score、零可测才报错）。

### 4.3 S-3 修复指引

- `integration_probe.py`：
  ```python
  def monitor_contract_issue_text(
      expected_monitors: list[str] | None = None,
      missing: list[dict[str, str]] | None = None,
  ) -> str: ...
  ```
  输出 DESIGN §3.3 的契约 checklist：保留既有类名与 `update/detect/reset`；`score()` 返回非空有限非常数 1-D float 数组（test split）；`fit_calibration()`（或 `fit()`）用于校准；构造兼容 `(config, model, dataset)`；模块级 `build_monitor_inputs(dataset, config=None)`；列出 expected 名称与 missing 原因；不得把 monitor 输出包成 model/tensor。
- `repair_issues`：新增分支 `elif result.failed_step == "monitors" or "monitor contract unmet" in str(result.error or "")`：从 failed `monitors` step 的 `missing` 取逐类原因（若无则空），从错误串解析 `blueprint declares ... but` 的声明名（若无则由调用方 `repair_issues_for_target` 保留）；追加 `monitor_contract_issue_text(expected, missing)`。既有分支文本与顺序（data/train/ctor/constant/empty 等）不变；最后 traceback 追加逻辑不变。
- `_code_generation.py`：import `monitor_contract_issue_text`；alignment regen prompt 构造处新增：若 `alignment_report.hard_failures` 含 `core_monitor_missing`，在 `CRITICAL CONSTRAINTS` 后追加 `MONITOR CONTRACT GUIDANCE:\n<monitor_contract_issue_text()>`（初始与重算后的 hard_failures 均生效）。
- **回退点**：`repair_issues` 新增分支独立；去掉 regen 指引块即回 P-389 文本（`_probe_issues_with_alignment` 既有文本不变）。

### 4.4 S-4 预验粗→细进展

- `stage10_probe_transaction.py`：
  ```python
  MONITOR_PREFLIGHT_PROGRESS_ENABLED: bool = True
  def monitor_contract_progress(previous_probe: Any, candidate_probe: Any) -> list[str]: ...
  ```
  判定：
  1. 开关关闭 → `[]`；
  2. `previous_probe` 的失败步集合（`probe_failed_steps`）不含 `monitors` → `[]`；
  3. 候选仍有 `monitors: False` 或 `candidate.failed_step == "monitors"` → `[]`（契约仍 unmet）；
  4. 候选 `steps` 至少出现一个 `monitor:*`、`monitor_inputs:*` 或 `monitor_repeat:*` 步骤（任意 ok 状态）；
  5. 候选失败步集合中所有名字均须属于 monitor 域（`monitor:`/`monitor_inputs:`/`monitor_repeat:` 前缀）；出现其他域失败（entrypoint/train/data/import 等）→ `[]`（保守，沿用 DESIGN §3.4）；
  6. 满足 → `["monitors->monitor_discovery"]`。
- `CandidateVerdict` 新增 `progressed: list[str] = field(default_factory=list)`；`diff_text()` 在 `fixed` 后追加 `progressed: ...`；`as_dict()` 增 `"progressed": list(self.progressed)`。
- `validate_probe_candidate`：计算 `progressed = monitor_contract_progress(previous_probe, candidate_probe)`；判定：
  - timeout → `reason="timeout"`；
  - `regressions` 非空 → `reason="regression"`（优先级不变）；
  - `not fixed and not progressed` → `reason="no_progress"`；
  - 否则 `accepted=True`，`reason=""`（仅有 progressed 无 fixed 时仍 accepted，`progressed` 字段区分）。**注意**：若 `fixed` 非空且同时 `progressed` 非空也 accepted；`reason` 保持 `""` 以兼容既有 accepted 语义；trace 通过 `progressed` 数组辨识。
- 循环接线无需改动 `_code_generation.py`：accepted ⇒ `_probe_repaired += 1` ⇒ 写盘并重新 `run_probe`，下一轮面对 `monitor:<Class>` 类级失败，仍受 `PROBE_REPAIR_ROUNDS=3` 约束。
- **回退点**：`MONITOR_PREFLIGHT_PROGRESS_ENABLED = False` 使 `monitor_contract_progress` 返回 `[]`，逐字段回到 P-384 行为。

## 5. TDD 计划（Step 9）

新增 `tests/test_p391_monitor_contract.py`，覆盖：

- **S-1**：缺 monitor 契约的蓝图 → 注入 `score`+`fit_calibration`+`build_monitor_inputs`；已有 `fit`/已有 `build_monitor_inputs` 不重复；幂等；无 monitor 类蓝图不变；`Base*` 跳过；resume/canonical 路径装载后含注入（仿 `test_train_entry_contract`）；prompt 文本含 MONITOR ENTRY CONTRACT 与规则 12 新措辞。
- **S-2**：继承 `score` 的 monitor 被探针发现并测试；蓝图声明 3 类仅 1 类有 hook → `failed_step=="monitors"`、missing 列出 2 类及原因；stub score 报 `stub`；`probe_report.expected` 非空（`_expected_contract("monitors")`/build_probe_diagnostics）；`monitor_contract_status` 对 `fit()+score()` 返回 ok、对 `update/detect` 返回 missing_score、对 `evaluate_monitor`-only 无有效类；alignment `hard_checks`：`fit()+score()` 不报 `core_monitor_missing`、`evaluate_monitor`-only 报 `core_monitor_missing`、`update/detect` 报。
- **S-3**：`repair_issues` 对 `failed_step="monitors"` 输出契约 checklist 与缺失类；保留 data/train/ctor 既有行为（由既有测试回归覆盖）；regen 指引接入（源码断言或 helper 测试）。
- **S-4**：`monitor_contract_progress`：`monitors:false` → `monitor:DriftMonitor:false` 无回归 ⇒ progressed（accepted，`reason==""`，`progressed` 非空、as_dict 含该字段）；候选仍 `monitors:false` ⇒ no_progress；候选同时新增 entrypoint 失败 ⇒ no_progress；先前通过步变 false ⇒ regression 优先；开关关闭 ⇒ progressed 空；无 monitor 场景 trace 行为不变。
- **回归**：`tests/test_integration_probe.py`、`tests/test_stage10_alignment.py`、`tests/test_p384_repair_probe_transaction.py`、`tests/test_data_entry_contract.py`、`tests/test_train_entry_contract.py`、`tests/test_monitor_input_contract.py`、`tests/test_p301_contract_rules.py`、`tests/test_p323_probe_monitor_construction.py`、`tests/test_p344_parameter_reset_guard.py`、`tests/test_p345_probe_binding_and_adjoint_grad.py`、`tests/test_stage10_probe_report.py`、`tests/test_probe_multi_failure.py` 等。

## 6. Step 6 实施文档评审（自检表）

| 检查项 | 结果 |
|---|---|
| 每个接口有签名与回退点 | 是（§4.1-§4.4 各项均列签名 + 回退开关/移除点） |
| 依赖版本真实存在 | 无新增第三方依赖；仅 stdlib `ast`/`re`/`hashlib` 等 |
| 签名可实现、与现有测试兼容 | 是（`_monitor_classes` 保留兼容包装；alignment 保持 code/warn；P-384 既有字段不变） |
| 不改门禁/退出码/既有语义 | 是（§1 边界；逐项在 §5 回归） |
| 低效排除 | 见 §7 |

## 7. 兼容性、依赖与低效排除

- 无新增依赖，无新配置文件，无新门禁。
- 不遍历全仓代码做重型静态检查：`monitor_contract_status` 只解析传入的 `files` 字典（通常 ≤8 个生成文件），O(类×基类深度)。
- 探针模板不引入额外子进程/额外执行：发现阶段仅做 AST + `getattr`/`inspect`，不调用 hook；全量声明校验只在 `expected_monitors` 非空时增加少量字典比较。
- 不自动改写生成代码；不增加重试轮数；不新增 LLM 调用（regen 指引只是文本追加）。
- `stage10_alignment` 不在无 monitor 线索时新增检查；`monitor_expected` 触发条件保持原文。

## 8. 待完成步骤与回退

- 步骤：Step 9 红→绿（写入本节 §9）、Step 10 审查验收与 CHECKLIST 回填、PROGRESS P-391/session/派生视图/门禁。
- 回退：S-1 关 ensure 调用/回退 prompt；S-2 关 `MONITOR_DISCOVERY_STRICT` 或回退 alignment 分支；S-3 停用 `repair_issues` 新分支与 regen 指引；S-4 关 `MONITOR_PREFLIGHT_PROGRESS_ENABLED`。

## 9. P-391 实施记录（Step 9 TDD）

**红（TDD 先行）**：新增 `tests/test_p391_monitor_contract.py` 后首跑 collection 失败（`ImportError: cannot import name 'monitor_contract_issue_text'` / 新接口尚未实现），确认测试先于实现建立。

**绿（实现后）**：

- 新增测试：`23 passed`（test_p391_monitor_contract.py；含 S-1..S-4 与回退/不变式）。
- 关键相关回归：`189 passed`（alignment_calib、data/train entry contract、hep_prompt_hygiene、integration_probe、monitor_input_contract、p301/p311/p323/p344/p345/p384、p391、probe_layers、probe_multi_failure、stage10_alignment、stage10_probe_report）。
- 收敛后定向复跑：`tests/test_p391_monitor_contract.py tests/test_integration_probe.py tests/test_stage10_alignment.py tests/test_p384_repair_probe_transaction.py tests/test_alignment_calib.py` → `97 passed`。
- 全量回归：`5487 passed, 111 skipped, 6 failed`；6 项失败均为环境性既有失败（Windows `pre_stage_08.sh` WinError 193、`test_memory_system` Keras 3 / tf-keras 缺失 4 项、`test_rc_sentinel` bash 路径解析失败），与本批改动无关。
- 实施中发现的真实偏差 1 项（见 §4.2）：alignment 的 `evaluate_monitor` 兼容在「蓝图未声明 monitor 类」时保留，以保护既有 P-254 校准夹具与 `test_alignment_calib.py` 4 个断言；蓝图声明具体 monitor 类时（p389 形态）仍强制逐类契约。

**实际改动文件（7 生产文件 + 1 新测试，+608/-14）**：

- `researchclaw/prompts/shared.py`（+24/-…）：蓝图 Requirements 第 14 项 MONITOR ENTRY CONTRACT；单文件 Rule 12 改为 MONITOR CONTRACT。
- `researchclaw/pipeline/codegen_evidence.py`（+107）：`MONITOR_HOOK_CALIBRATION_NAMES`、`_method_names`、`ensure_monitor_entry_contract`。
- `researchclaw/pipeline/code_agent.py`（+6）：import + canonical 写盘/resume 重放接线与日志。
- `researchclaw/pipeline/integration_probe.py`（+337）：`MONITOR_CALIBRATION_HOOKS`、`monitor_contract_issue_text`、`monitor_contract_status`、`_monitor_stub_body`、`_PROBE_CONTRACT_HEADER` 注入、`_discover_monitor_classes`（含 `MONITOR_DISCOVERY_STRICT` 与 legacy 包装）、run() 全量声明校验与逐类 `missing`、`_EXPECTED_BY_STEP["monitors"]`、`repair_issues` monitors 分支。
- `researchclaw/pipeline/stage10_alignment.py`（+65）：import `monitor_contract_status`、`_declared_monitor_names`、hard_checks 同口径 + P-254 legacy 限定。
- `researchclaw/pipeline/stage_impls/_code_generation.py`（+24）：import `monitor_contract_issue_text`、`_alignment_contract_guidance`、regen prompt 追加 MONITOR CONTRACT GUIDANCE。
- `researchclaw/pipeline/stage10_probe_transaction.py`（+59）：`MONITOR_PREFLIGHT_PROGRESS_ENABLED`、`monitor_contract_progress`、`CandidateVerdict.progressed`、accepted/diff/as_dict 更新。
- `tests/test_p391_monitor_contract.py`（新增）：23 用例。

**Step 9 结论**：S-1..S-4 实现完成，红→绿闭环，零新增依赖，零门禁/退出码改动，既有语义回归通过（除环境性失败）。Step 10 ADD 与门禁读数见 [CHECKLIST.md](./CHECKLIST.md) §7-§8。

## 10. C 站现场复验记录（2026-12-18，后续批 C-20）

> 详细读数与与 p389 基线对比见 [CHECKLIST.md](./CHECKLIST.md) §9。环境：C 站 `<C-STATION-HOST>`；部署树 `~/arc-p391-src`（commit `0c110c5` 的 `git archive` 包）；run `~/arc-runs/p391-onsite-stage10`（复制自 p387 基线 run 并清空 `stage-10`/`attempts/stage-10`）；日志 `p391-stage10.log`（17:31:57–19:35:05 CST，7387.4 s / 50.77M tokens）。

**首轮结果**：Stage 10 `status=failed` / `exit_class=probe_contract`，根因 `dataset_shape: AssertionError: dataset has no 'X' key`；`probe_report.json` 步骤 `import_modules=True`、`data:load_dataset=True`、`dataset_shape=False`。

**逐单元现场核对**：

- **S-1（提示词部分生效，确定性注入未触发）**：生成 `monitors.py` 573 行/9 类，`BaseDriftMonitor` 实现 `fit_calibration()`/`score()`，具体 monitor 子类继承；模块级存在 `build_monitor_inputs(dataset=None, config=None)`。但最终蓝图走 segmented 路径且 2 次 detail 调用 YAML 解析失败被跳过，最终 `architecture_spec.yaml` 的 `monitors.py` 条目仅含 `name/generation_order/dependencies/purpose/max_lines`，`expected_monitors=[]`，无 `Probe monitor contract injected` 日志 → `ensure_monitor_entry_contract` 因无 `classes` 未触发。
- **S-2（alignment 生效；原 run 探针未到达 monitors）**：`alignment_report.json` 硬失败仅 `blueprint_symbol_missing`（config/data 常量），无 `core_monitor_missing`；`monitor_contract_status` 对生成文件 5 个声明 monitor 类全 `ok`。隔离 `/tmp` 副本以最小合法 data/models 驱动 `run_probe` 得到 `ok=True`，`monitor_inputs:*`/`monitor:*` 对 7 个具体 monitor 类通过、`entrypoint` 通过。
- **S-3/S-4（现场未触发）**：失败步为 `dataset_shape` 非 `monitors`；`repair_trace.jsonl` 仅 `probe_repair_round` 行，无 `probe_candidate_preflight` 行；data.py 修复 round 1/3 续写损坏编译失败后循环 break，未进入 preflight/第 2-3 轮。

**现场暴露的后续输入**：`data.py` 生成 `load_dataset`（蓝图声明返回 `dict[str, torch.utils.data.DataLoader]`，定义早于合法 `get_dataset`）被 `_call_dataset` 首匹配选中且无 `'X'`；`ensure_data_entry_contract` 因 `load_dataset` 名称匹配短路未注入 `get_dataset`；segmented blueprint detail 失败静默跳过；probe 修复续写/编译失败即放弃剩余轮次。根因与机制更新/补丁决策见后续批分析。

---
id: arc-stage10-monitor-contract-CHECKLIST
type: design
version: 1.0
status: accepted
date: 2026-12-18
depends: [arc-stage10-monitor-contract-IMPLEMENTATION]
upstream: arc-stage10-monitor-contract-IMPLEMENTATION
---

# 验收清单：Stage 10 monitor 契约上游约束、探针发现预检与修复演进

> **Feature**: arc-stage10-monitor-contract（P-390 设计 → P-391 T1 实施）
> **创建日期**: 2026-12-18
> **状态**: accepted（P-391 实施完成；Step 10 验收与门禁读数见 §7-§8）
> **Spec 步骤**: Step 7（验收清单）→ Step 8（一致性 Review）→ Step 9（TDD）→ Step 10（审查验收）
> **基于设计**: [DESIGN.md](./DESIGN.md) §3-§6
> **基于实施**: [IMPLEMENTATION.md](./IMPLEMENTATION.md) §4-§7

> **状态约定**：本版在编码前建立，不预填 ✅；DoR/DoD 均可机械核验；P-391 完成 Step 9/10 后回填状态、证据与偏差。

---

## 1. 功能验收清单（S-1..S-4）

### 1.1 S-1 上游契约（prompt + 确定性注入）

- [x] **C-1 蓝图提示词 monitor 硬契约**
  - DoR：`shared.py architecture_planning` Requirements 含 data/train/metric/identifiability 四项；无 monitor 项。
  - DoD：prompt 用户文本新增第 14 项 MONITOR ENTRY CONTRACT（含 `score`、`fit_calibration`/`fit`、`build_monitor_inputs`、构造兼容、仅 `update/detect` 不算契约）；既有 #1-#13 文本保留。
- [x] **C-2 单文件生成规则 #12 改为 monitor 类必须项**
  - DoR：现 Rule 12 为「若定义 hooks 才要求 `build_monitor_inputs`」。
  - DoD：Rule 12 要求名称以 `Monitor` 结尾的类必须定义 `score` + `fit_calibration`/`fit`，并保留 `build_monitor_inputs(dataset, config=None)`、`constant zero series is rejected` 等既有约束；Rule 13-20 不变。
- [x] **C-3 `ensure_monitor_entry_contract` 注入语义**
  - DoR：无该函数；`codegen_evidence.py` 有 data/train ensure 先例。
  - DoD：缺契约 monitor 蓝图调用返回 `True`，每个 concrete monitor 类（`*Monitor` 非 `Base*`）补齐 `score` 与 `fit_calibration`（若无 `fit`），承载文件补齐 `build_monitor_inputs`（signature 含 `dataset, config=None`）；已有 `fit`/已有函数时不重复；破坏旧 `update/detect`；非法结构不抛异常返回 `False`。
- [x] **C-4 幂等 / 无 monitor 不变 / `Base*` 不注入**
  - DoR：C-3 可调用。
  - DoD：同一蓝图第二次调用返回 `False` 且不新增条目；无 monitor 类蓝图返回 `False` 且对象逐键不变；仅 `BaseDriftMonitor` 蓝图返回 `False`。
- [x] **C-5 canonical 写盘与 resume 重放接线**
  - DoR：`_write_canonical_blueprint` L1943-L1954 与 `_try_resume_blueprint` L1838-L1840 仅三类 ensure。
  - DoD：两处均调用 `ensure_monitor_entry_contract`；`_phase1_blueprint` 产出的 canonical YAML 重新 `load_blueprint` 后 `declared_symbols` 含 monitor 类方法声明与 `build_monitor_inputs`（仿 `test_train_entry_contract.py` 的 canonical 测试）。

### 1.2 S-2 探针发现与 alignment 口径统一

- [x] **C-6 探针允许继承 `score` 并保留本地 stub 检查**
  - DoR：`_monitor_classes` 要求本地 `score`（L871）。
  - DoD：基类真实实现 `score`/`fit`、子类仅覆写 `update` 时探针发现并执行子类 `monitor:ChildMonitor`（父类按既有过滤不重复测试）；本地 `score`/`fit`/`fit_calibration` 为 stub 时不被接受（沿用 P-294）。
- [x] **C-7 蓝图声明全量覆盖与 `missing` 诊断**
  - DoR：`expected_monitors` 仅在零可测类时报错（L1305-L1331）。
  - DoD：蓝图声明 3 类仅 1 类有 hook → `run_probe(..., expected_monitors=[...])` `failed_step=="monitors"`、`error` 以 `monitor contract unmet` 开头并列出缺失类与原因（`missing_score` 等）、failed step 含 `missing` 列表、`files` 指向定义这些类的文件；全部声明 ok 时正常逐类测试；无 `expected_monitors` 且无 monitor 类时保持 `skipped: no monitor classes`。
- [x] **C-8 模块级 `monitor_contract_status` 纯 AST 判据**
  - DoR：alignment 使用文本 `_contains_name` 判据。
  - DoD：`monitor_contract_status(files, expected)` 返回每类 `reason ∈ {ok, missing_class, missing_score, missing_fit, stub}`；`fit`+`score` 判 ok、仅 `update/detect` 判 `missing_score`、stub 判 `stub`、声明不存在的类判 `missing_class`；无 expected 时自动目标为 `*Monitor` 非 `Base*`；无 monitor 类返回 `[]`；不改输入。
- [x] **C-9 alignment `core_monitor_missing` 同口径**
  - DoR：`stage10_alignment.hard_checks` 要求 `fit_calibration`+`score` 或 `evaluate_monitor`。
  - DoD：`fit()`+`score()` 的代码不再报 `core_monitor_missing`；仅 `update/detect` 报；**蓝图声明 monitor 类时**仅 `evaluate_monitor` 不能掩盖缺类/缺 hook → 报；**蓝图未声明具体 monitor 类时**保留旧 `evaluate_monitor` 兼容（P-254 校准夹具，见 §3 偏差 D-1）；`core_monitor_missing` 码名与 warning 语义保留；既有 `test_stage10_alignment` 与 `test_alignment_calib` 通过。
- [x] **C-10 `probe_report.expected` 对 `monitors` 非空**
  - DoR：`_EXPECTED_BY_STEP` 无 `monitors` 键。
  - DoD：`_EXPECTED_BY_STEP` / `_expected_contract("monitors")` / `build_probe_diagnostics` 对 `failed_step="monitors"` 返回非空契约文本（含 `score`、`fit_calibration`/`fit`）。

### 1.3 S-3 修复指引

- [x] **C-11 `monitor_contract_issue_text` 契约 checklist**
  - DoR：无统一文本 helper。
  - DoD：函数返回文本含：保留类/`update`/`detect`；`score` 返回非空有限非常数 1-D；`fit_calibration`/`fit`；构造 `(config, model, dataset)`；`build_monitor_inputs(dataset, config=None)`；列出声明 monitor 名称与缺失原因。
- [x] **C-12 `repair_issues` 增 monitor 契约分支**
  - DoR：`repair_issues` 无 `monitors` 分支；`failed_step="monitors"` 只输出裸 error。
  - DoD：`ProbeResult(failed_step="monitors", error="monitor contract unmet: blueprint declares A, B but ...", steps=[...missing...])` 传入 → 输出含 checklist、声明名与缺失原因；既有 `monitor:` 常数/空数组/构造/`data`/`train` 分支输出不变（既有单测回归通过）。
- [x] **C-13 alignment regen 附 monitor 定向指引**
  - DoR：regen prompt 仅 `MISALIGNMENT`/`SUGGESTIONS`。
  - DoD：当 `alignment_report.hard_failures` 含 `core_monitor_missing` 时 regen prompt 含 `monitor_contract_issue_text()` 内容（如 `build_monitor_inputs`、`fit_calibration`）；非 monitor 硬失败时不追加；`_probe_issues_with_alignment` 文本不变。

### 1.4 S-4 预验粗→细进展

- [x] **C-14 `monitor_contract_progress` 纯函数判定**
  - DoR：P-384 仅按 step 名精确比较 `step_fixes`。
  - DoD：前 `steps` 含 `monitors:false`、候选含 `monitor:DriftMonitor:false` 且无 `monitors:false` → 返回 `["monitors->monitor_discovery"]`；候选仍 `monitors:false` → `[]`；前不含 `monitors` 失败 → `[]`；候选同时含 `entrypoint:false` 等外域失败 → `[]`；`MONITOR_PREFLIGHT_PROGRESS_ENABLED=False` → `[]`。
- [x] **C-15 预验 accepted/回归优先级/trace 字段**
  - DoR：`CandidateVerdict` 无 `progressed`；`validate_probe_candidate` 仅 `fixed` 可接受。
  - DoD：monitor 粗→细候选 accepted=True、`reason=""`、`progressed` 非空、`as_dict()["progressed"]` 与 `diff` 含 progressed、`fixed==[]`；仍无变化 → `reason="no_progress"`；先前通过步骤变 false → `reason="regression"` 且 rejected；既有 P-384 测试（accept/regression/no_progress/timeout/probe_error）全绿。
- [x] **C-16 `_preflight_probe_candidate` 记录 progressed 并放行写盘**
  - DoR：`_preflight_probe_candidate` 通过 `verdict.as_dict()` 记录 trace。
  - DoD：`repair_trace.jsonl` 的 `probe_candidate_preflight` 行含 `progressed` 数组；accepted 候选由循环写入 `exp_dir` 并触发下一轮探针（源码路径断言 + 既有 preflight 测试不回归）。

## 2. 约束、回退与过程验收

- [x] **C-17 零新增第三方依赖 / 不改门禁与退出码**
  - DoD：`git diff` 不涉及 `exit_codes.py`、`gate_registry`、`.pre-commit-config.yaml`、CI、`pyproject.toml`/requirements；无新 import 第三方包。
- [x] **C-18 既有语义回归**
  - DoD：P-384 测试、integration probe、stage10 alignment、monitor input/constructor/constant/parameter binding、data/train/metric entry contract、prompt hygiene 相关测试全部通过（读数记录于 §7）。
- [x] **C-19 回退开关可验证**
  - DoD：源码存在 `MONITOR_PREFLIGHT_PROGRESS_ENABLED`（默认 True）与 `MONITOR_DISCOVERY_STRICT`（模板内默认 True）；测试验证关闭 S-4 开关后 progressed 为空。

## 3. 与 DESIGN 的偏差登记

- **D-1（alignment `evaluate_monitor` 兼容范围）**：DESIGN §3.2 原写「`evaluate_monitor` 不再作为通过替代」。TDD 发现 `tests/test_alignment_calib.py` 的 aligned 夹具 `monitor_alt_metric` 与 4 个语义用例（`single_monitor_anomaly`/`slotted_config`/`optional_dependency`/`bayesian_regression`）依赖该兼容路径（共 4 项校准断言）。为不改变 P-254 E1 校准基准标签/指标，实现改为：**蓝图声明具体 monitor 类时**（p389 形态）逐类严格判定、`evaluate_monitor` 不能掩盖缺类/缺 hook；**蓝图未声明具体 monitor 类时**保留旧 `evaluate_monitor` 兼容。其余无偏差。

## 4. 未覆盖与风险（实施后更新）

- S-1 注入只保证蓝图声明契约方法，生成代码仍可能写成 stub/错误实现（由探针与修复兜底；DESIGN §6.5 诚实边界）。
- 未在本批重跑 C 站 Stage 10（设计允许后续现场复验）；本批以单测 + 既有回归 + fixture 验证。

## 5. 回退确认

- S-1：删除两处 ensure 调用即回 P-389；
- S-2：`MONITOR_DISCOVERY_STRICT=False` 回旧发现判据；alignment 分支回退旧文本判据；
- S-3：停用 `repair_issues` 新分支与 regen 指引；
- S-4：`MONITOR_PREFLIGHT_PROGRESS_ENABLED=False` 回 P-384 预验。

## 6. Step 8 文档一致性 Review

四文档（RESEARCH → DESIGN → IMPLEMENTATION → CHECKLIST）对齐检查：

| 对齐轴 | 结果 | 证据 |
|---|---|---|
| RESEARCH G-1..G-9 → DESIGN S-1..S-4 / D-1..D-4 | 对齐 | 每项 G 在 DESIGN §2.1 有决策映射；D-1..D-4 四元块覆盖实施项 |
| DESIGN §4 接口/回退点 → IMPLEMENTATION §4 | 对齐（1 项偏差登记） | 接口签名/常量一致；`evaluate_monitor` 兼容范围见偏差 D-1 |
| IMPLEMENTATION §4/§5 → CHECKLIST C-1..C-19 | 逐项可测 | 19 条 C 均有 DoR/DoD，对应 §7 测试/门禁证据 |
| 机械校验器 | 通过 | 新文档 dc_validator 0 违规；session step-gate pass；verify-anchor 10/10；step_enforce digest_bound=1、`--base main` exit 0；console/repo_stats/blackbox/rework/ci_coverage/private_config/code_agent_wiring 均 exit 0 |

## 7. P-391 Step 9 实测记录

- **红**：新增 `tests/test_p391_monitor_contract.py` 首跑 collection 失败（新接口未实现，ImportError）——确认测试先行。
- **绿**：`python -m pytest tests/test_p391_monitor_contract.py -q` → **23 passed**。
- **关键回归**：17 个相关测试文件 → **189 passed**；收敛后定向复跑（p391/integration_probe/stage10_alignment/p384/alignment_calib）→ **97 passed**。
- **全量**：`python -m pytest -q` → **5487 passed, 111 skipped, 6 failed**；6 失败为环境性既有失败（WinError 193 shell hook 1、Keras 3/tf-keras 4、bash 路径 1），与本批无关。
- **改动规模**：7 个生产文件 + 1 个新测试文件（+608/-14 生产 diff），零新依赖、零门禁/退出码改动。
- **门禁读数**（落档后复跑）：见 §8。

## 8. Step 10 审查验收（ADD 审计与取证矩阵）

| 检查 | 读数 / 证据（E1） | 结论 |
|---|---|---|
| C-1..C-5（S-1） | test_p391：`test_prompts_require_monitor_contract`、`ensure_monitor_entry_contract` 4 用例、`test_canonical_blueprint_carries_monitor_contract` 通过；`code_agent.py` 两处接线 diff | pass |
| C-6..C-10（S-2） | test_p391 探针继承/全量覆盖/缺失类/stub/静态 status/alignment 3 用例/expected 文案通过；`test_integration_probe.py`、`test_stage10_alignment.py`、`test_alignment_calib.py` 回归通过 | pass（偏差 D-1） |
| C-11..C-13（S-3） | `test_repair_issues_monitors_contract_checklist`、`test_monitor_contract_issue_text_standalone`、`test_alignment_contract_guidance_only_for_monitor_hard_failure` 通过 | pass |
| C-14..C-16（S-4） | `test_monitor_contract_progress_*` 3 用例、`test_validate_accepts_monitor_progress_and_records_field`、回归优先级、开关关闭、`test_preflight_trace_row_records_progressed` 通过；`test_p384_repair_probe_transaction.py` 全绿 | pass |
| C-17 | `git diff --stat` 无 exit_codes/gate_registry/pre-commit/CI/pyproject；新增仅 stdlib | pass |
| C-18 | 17 相关文件 189 passed + 全量 5487 passed（6 环境性失败） | pass |
| C-19 | `stage10_probe_transaction.MONITOR_PREFLIGHT_PROGRESS_ENABLED` 存在且测试验证关闭；`integration_probe` 模板含 `MONITOR_DISCOVERY_STRICT = True` | pass |
| 代码盲区扫描 | 探针脚本与主进程静态判据共用 `MONITOR_CALIBRATION_HOOKS` 常量；`PROBE_SCRIPT` 保持独立无 researchclaw import；`ensure_monitor_entry_contract` 对 malformed/`Base*`/无 monitor 安全返回 False；回退分支均有单测或源码常量 | pass（0 P1） |

**Step 10 结论**：C-1..C-19 全部通过（D-1 已登记）；无 P1 缺陷；声明语义与 DESIGN 一致（除 D-1 兼容限定）；零新增依赖、门禁与退出码未改。可收口 P-391 并安排后续 C 站现场复验批。

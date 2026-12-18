---
id: arc-stage10-monitor-contract-CHECKLIST
type: design
version: 1.1
status: accepted
date: 2026-12-18
depends: [arc-stage10-monitor-contract-IMPLEMENTATION]
upstream: arc-stage10-monitor-contract-IMPLEMENTATION
---

# 验收清单：Stage 10 monitor 契约上游约束、探针发现预检与修复演进

> **Feature**: arc-stage10-monitor-contract（P-390 设计 → P-391 T1 实施）
> **创建日期**: 2026-12-18
> **状态**: accepted（P-391 实施完成；Step 10 验收与门禁读数见 §7-§8；后续批 C-20 C 站现场复验登记见 §9）
> **Spec 步骤**: Step 7（验收清单）→ Step 8（一致性 Review）→ Step 9（TDD）→ Step 10（审查验收）
> **基于设计**: [DESIGN.md](./DESIGN.md) §3-§6
> **基于实施**: [IMPLEMENTATION.md](./IMPLEMENTATION.md) §4-§7
> **修订**: v1.1（2026-12-18，C 站现场复验登记：新增 C-20、§4 现场结论、§8 现场行、§9 首轮读数与 p389 对比及 S-1..S-4 现场核对）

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

### 1.5 后续批 C 站现场复验登记

- [x] **C-20 C 站现场复验登记（后续批）**
  - DoR：P-391 已合并推送（commit `0c110c5`），C 站可部署源码树并重跑 Stage 10。
  - DoD：在 `<C-STATION-HOST>` 部署 `~/arc-p391-src` 并运行 `p391-onsite-stage10`；记录 `stage_verdict.json`/`codegen_diag.json`/`probe_report.json`/`alignment_report.json`/`repair_trace.jsonl`/生成 `monitors.py` 与 `data.py` 读数及 p389 基线对比（§9）；如实登记未通过项与未触发项（不宣称 S-3/S-4 现场通过）。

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
- C 站现场复验已执行（2026-12-18，后续批 C-20，见 §9）：现场验证了 S-1 提示词契约（Rule 12 生成 hooks）与 S-2 alignment 口径（无 `core_monitor_missing`）；但最终蓝图走 segmented 路径且 detail 调用两次 YAML 解析失败，导致 `models/monitors/main` 无声明、`expected_monitors=[]` 且 `ensure_monitor_entry_contract` 未触发；生成 `data.py` 的 `load_dataset`（返回 DataLoader 映射）定义早于合法 `get_dataset`，探针首匹配选中前者导致 `dataset_shape` 失败；probe 修复 round 1/3 续写损坏、编译失败后循环提前 break；S-3/S-4 现场未触发。问题根因与机制更新/补丁决策留后续批。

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
| C-20 C 站现场复验登记（后续批） | commit `0c110c5` 部署 `~/arc-p391-src`；run `~/arc-runs/p391-onsite-stage10`（7387.4 s，exit_class=`probe_contract` 失败于 `dataset_shape`）；读数与 p389 对比、S-1..S-4 现场核对及未触发项见 §9 | pass（登记完成；现场 Stage 10 未通过，如实记录） |

**Step 10 结论**：C-1..C-19 全部通过（D-1 已登记）；无 P1 缺陷；声明语义与 DESIGN 一致（除 D-1 兼容限定）；零新增依赖、门禁与退出码未改。后续批 C-20 现场复验已完成登记（§9）：S-1 提示词与 S-2 alignment 现场生效，现场 Stage 10 仍以 `probe_contract` 失败于 `data.py` 的 `dataset_shape`（入口选择歧义），`monitors` 探针未到达、S-3/S-4 未触发；根因与机制更新/补丁决策移交后续批。

## 9. C 站现场复验记录（2026-12-18，后续批 C-20）

> 环境：C 站 `<C-STATION-HOST>`；部署树 `~/arc-p391-src`（commit `0c110c5` 的 `git archive` 包，无 `.git`）；run `~/arc-runs/p391-onsite-stage10`（复制自 p387 基线 run 并清空 `stage-10`/`attempts/stage-10`，stage-01..09 同源）；`~/arc-venv/bin/python3`；日志 `p391-stage10.log`（17:31:57–19:35:05 CST）。本次复验只读核对 C 站产物，未改 C 站原 run 目录。

### 9.1 首轮现场读数（`stage-10/codegen_diag.json` schema v2）

| 指标 | P-389 现场（`p389-onsite-stage10`） | P-391 现场（`p391-onsite-stage10`） | 变化 / 结论 |
|---|---|---|---|
| Stage 10 总耗时 | 5462.2 s | **7387.4 s**（50.77M tokens） | +35.2% |
| `exit_class` / 根因 | `probe_contract`：`monitors: monitor contract unmet ...` | `probe_contract`：`dataset_shape: AssertionError: dataset has no 'X' key` | 失败点前移到 data 入口；非 monitor 契约 |
| Phase 1（blueprint） | 1331.7 s；compact 采纳 5 文件 | **1818.3 s**；32768→65536 截断→compact 失败→segmented 采纳 5 文件；2 次 detail 调用 YAML ParserError（未引号类型注解），detail 被静默跳过；blueprint final 摘要==磁盘 canonical | segmented 细节丢失使 `models/monitors/main` 仅剩骨架字段 |
| Phase 2（逐文件生成） | 1233.8 s；5 文件 | **2848.4 s**；per_file：config 398.9 / data 421.9 / models 458.6 / monitors **1103.9** / main 465.1 s；monitors 32768→65536 截断重试 1 次 | monitors 输出变大（573 行/9 类） |
| `file_smoke`（observe） | 5/5 pass | **5/5 pass**（0.04–0.10 s） | 仅 import/符号，不检查 data 返回形状 |
| 生成 `monitors.py` | 378 行/7 类；无 `score`/`fit_calibration`/`build_monitor_inputs` | **573 行/9 类**；`BaseDriftMonitor` 含 `fit_calibration()`/`score()`（子类继承），模块级 `build_monitor_inputs(dataset=None, config=None)` | **S-1 提示词 Rule 12 生效** |
| 蓝图 `monitors.py` 声明 | 7 类（无 hooks） | 无 `classes`/`functions`（仅骨架）；`expected_monitors=[]`；无 `Probe monitor contract injected` 日志 | segmented detail 失败导致 S-1 确定性注入未触发 |
| alignment | `core_monitor_missing`（触发 25 min 无定向 regen） | 硬失败仅 `blueprint_symbol_missing`（config/data 常量）；**无 `core_monitor_missing`**；`monitor_contract_status` 对 5 个生成类全 `ok` | **S-2 口径生效** |
| probe / 修复 | `monitors` 失败；预验判 `no_progress` 拒绝候选，仅用 1/3 轮 | `failed_step=dataset_shape`；`data.py` 修复 round 1/3：response truncated 续写→`unindent does not match ... line 142` 编译失败；`_probe_repaired=0` 触发循环 break；`repair_trace.jsonl` 无 `probe_candidate_preflight` 行 | 修复链阻断，S-3/S-4 未触发 |

### 9.2 S-1..S-4 现场核对

| 单元 | 现场观察 | 判定 / 说明 |
|---|---|---|
| S-1 提示词 | 生成 `monitors.py` 含 `score`/`fit_calibration`/`build_monitor_inputs`，具体子类继承 hook | 生效（单文件 Rule 12 命中） |
| S-1 确定性注入 | 最终蓝图 `monitors.py` 条目无 `classes`（segmented detail 失败被跳过），`ensure_monitor_entry_contract` 无目标、未注入 | 现场未覆盖（依赖蓝图保留类声明） |
| S-2 alignment | `hard_failures` 无 `core_monitor_missing`；静态 `monitor_contract_status(files, 5 声明名)` 全 `ok` | 生效 |
| S-2 探针 | 原 run 在 `dataset_shape` 提前返回，未到 `monitors`；隔离 `/tmp` 副本以最小合法 data/models 驱动 `run_probe`：`ok=True`，`monitor_inputs:*`/`monitor:*` 对 7 个具体 monitor 类通过、`entrypoint` 通过 | 原 run 未触发；隔离诊断确认生成 monitor 实现可通过勾子契约 |
| S-3 修复指引 | 无 `monitors` 失败步；repair trace 无 monitors 分支调用 | 现场未触发（单测覆盖） |
| S-4 预验进展 | 修复候选未过 compile 门即被丢弃，未进入 preflight，无 `progressed` 记录 | 现场未触发（单测覆盖） |

### 9.3 结论与后续登记

- **通过项**：S-1 提示词契约与 S-2 alignment 口径在现场真实产物上生效；生成 monitor 实现（继承 hook + builder）经静态判据与隔离探针复核可通过契约。
- **未通过项**：现场 Stage 10 以 `probe_contract` 失败于 `dataset_shape`，根因是生成 `data.py` 的 `load_dataset`（蓝图声明返回 `dict[str, DataLoader]`，定义早于合法 `get_dataset`）被探针 `_call_dataset` 首匹配选中且返回无 `'X'`；`ensure_data_entry_contract` 因 `load_dataset` 名称匹配而短路，未注入 `get_dataset`。
- **现场暴露的机制缺口**：(1) segmented blueprint detail 调用 YAML 解析失败被静默跳过，`ensure_*` 与 `expected_monitors` 均失明（`_is_valid_blueprint` 不检查每文件细节完整性）；(2) 数据入口契约只有名称前缀相似性，蓝图签名/返回语义与探针候选选择无单一真值源；(3) probe 修复续写拼接无语法校验、编译失败即 break 放弃剩 2 轮，且修复失败无 preflight trace。
- 后续：上述根因与「机制更新 vs 补丁」决策移交后续批登记与分析；本记录不改动 P-391 代码与 S-1..S-4 原验收结论。

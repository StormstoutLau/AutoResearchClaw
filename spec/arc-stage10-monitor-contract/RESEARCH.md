---
id: arc-stage10-monitor-contract-RESEARCH
type: design
version: 1.0
status: verified
date: 2026-12-18
depends: [arc-stage10-monitor-inheritance-and-declared-monitors-RESEARCH, arc-stage10-repair-surface-guards-DESIGN, arc-stage10-generation-resume-gates-DESIGN]
upstream: arc-stage10-generation-resume-gates-DESIGN
---

# 调研：Stage 10 monitor 契约上游约束、探针发现预检与修复指引——p389 现场失败链与契约边界

> **Feature**: arc-stage10-monitor-contract（P-390 立项批，T3 / Layer-0；零代码 / 零门禁）
> **创建日期**: 2026-12-18
> **状态**: verified（Step 1-2 调研完成；机制设计草案见 [DESIGN.md](./DESIGN.md)）
> **Spec 步骤**: Step 1-2（实施留后续 T1 批）

---

## 1. 调研目标

**核心问题**：

1. P-389 在 C 站部署并完成 Stage 10 首跑（`p389-onsite-stage10`）后，生成期 S-1..S-5 机制全部生效（蓝图/模块续跑命中、逐文件 smoke 5/5 pass、`codegen_diag.json` schema v2 落盘、总耗时 5462.2 s vs p387 11896.0 s），但 Stage 10 最终仍以 `exit_class=probe_contract` 失败：`monitors: monitor contract unmet: blueprint declares DriftMonitor, HierarchicalDriftMonitor, NoTauKLMonitor, NoFrechetMonitor, EuclideanEmbeddingMonitor but none expose score() with fit()/fit_calibration()`。**这条失败链的每一跳责任方是谁、在哪一层可以前移或修复？**
2. 上游蓝图为何声明了 7 个 monitor 类却没有一个 `score()`/`fit()`/`fit_calibration()`？生成提示词、蓝图契约注入与单文件生成规则各自是否要求了 monitor 运行时契约？
3. 运行期探针发现 monitor 类的判据是什么？声明了多个 monitor 类但部分缺失 hook 时会怎样？与 alignment 的 `core_monitor_missing` 判据是否同口径？
4. 探针修复轮 1/3 已经产出“补上 hook 后被探针识别”的候选，却被 P-384 候选预验判为 `no_progress` 并中止循环：**预验的“进展”定义是否覆盖从粗粒度契约失败到细粒度类级失败的推进？**
5. 面向后续 T1，哪些机制单元能以最小改动解决“上游不约束 → 探针发现粗粒度 → 修复提示不具体 → 预验误判无进展”这条链，且不改既有门禁、退出码与 P-268/P-294/P-314/P-315/P-375/P-384/P-386/P-387/P-389 语义？

## 2. 调研方法

### 2.1 使用的工具

| 工具 | 用途 | 查询 / 对象 |
|------|------|------------|
| 仓内 Read / Grep / Python | 本仓契约链代码入口、提示词、门禁与测试核对（E1） | [shared.py](../../researchclaw/prompts/shared.py)、[code_agent.py](../../researchclaw/pipeline/code_agent.py)、[codegen_evidence.py](../../researchclaw/pipeline/codegen_evidence.py)、[integration_probe.py](../../researchclaw/pipeline/integration_probe.py)、[stage10_alignment.py](../../researchclaw/pipeline/stage10_alignment.py)、[stage10_probe_transaction.py](../../researchclaw/pipeline/stage10_probe_transaction.py)、[_code_generation.py](../../researchclaw/pipeline/stage_impls/_code_generation.py)、[test_integration_probe.py](../../tests/test_integration_probe.py)、[test_stage10_alignment.py](../../tests/test_stage10_alignment.py)、[test_p384_repair_probe_transaction.py](../../tests/test_p384_repair_probe_transaction.py) |
| C 站只读取证（ssh + 只读脚本） | 读取 `p389-onsite-stage10` 的 `stage-10/` 产物与日志（E1） | `probe_report.json`、`integration_probe.json`、`alignment_report.json`、`repair_trace.jsonl`、`stage_verdict.json`、`architecture_spec.yaml`、`experiment/*.py`、`steps.jsonl`、`p389-stage10.log`；**未修改 C 站任何文件** |
| WebSearch | 契约/反馈/结构协议/快速失败外部锚点检索 | CRITIC、Self-Debugging、Training LLMs to Better Self-Debug、Design by Contract、PEP 544、Python typing runtime_checkable、Martin Fowler fail-fast、SWE-agent |
| WebFetch / arXiv API | 本批**未调用** | 外部条目仅按 WebSearch 命中摘要页/摘要摘录标注（见 §5.1、§5.3）；不声称全文/API 元数据核验 |

> 说明：C 站地址在文档中记作 `<C-STATION-HOST>`，不落私网 IP。外部证据均为 WebSearch 摘要级；内部证据来自本仓源码与 p389 现场只读读取。

### 2.2 调研范围

- **时间范围**: 2023–2026 外部文献/文档；本仓 2026-12-18 的 P-389 现场与当前代码基线（`feat/p389-generation-resume-gates`，HEAD `cc1ca41`）
- **领域**: Stage 10 蓝图规划提示词、蓝图确定性契约注入、单文件生成提示词、集成探针 monitor 发现、alignment 静态判据、探针修复提示文本、P-384 候选预验进展判定
- **排除**: 模型结构/训练算法正确性；monitor 数值质量；Stage 11–15；不改门禁/退出码/配置结构与任何第三方依赖

### 2.3 调研档位（S0 / S1 / S2）

- **档位**: **S2 探索型**（p389 新现场证据 + 多机制选项比较 + 外部契约/反馈/协议锚点）
- **最小来源**: 外部 ≥5 条且 ≥1 条 T1；**实际**: 外部 **8 条**（T1 8 条），另加内部 E1 现场读数、本仓代码锚点与既有 P-294/P-250/P-261/P-264/P-265/P-298/P-301/P-323/P-345/P-376/P-384/P-389 审计
- **豁免说明**（S1 必填）: 不适用（本批非 S1）

### 2.4 降级链

| 目标通道 | 实际走到 | 结果 |
|---------|---------|------|
| C 站现场（ssh 只读） | 读取 `p389-onsite-stage10/stage-10` 产物、蓝图 YAML、生成 `experiment/*.py` 的 AST 类/方法清单、日志与 `repair_trace.jsonl` | 命中（见 §3.1）；未修改 C 站文件/运行 |
| 本仓（Read/Grep） | 核对蓝图提示词、单文件生成提示词、`ensure_*` 注入、探针 `_monitor_classes`/`repair_issues`、alignment hard_checks、P-384 预验与修复循环 | 全部命中（见 §3.2） |
| 学术/官方网页（WebSearch） | 检索 CRITIC、Self-Debugging、Training LLMs to Better Self-Debug、Design by Contract、PEP 544、Python typing、Fowler fail-fast、SWE-agent | 均命中摘要/页面摘录；**未调用 arXiv API/WebFetch 抓全文**，仅作方向性依据 |
| 工程博客/二手来源 | 本批未依赖二手来源支撑结论 | 不适用 |

### 2.5 标准工具复用检查（立项前置）

| 问题域 | 候选标准工具 | 接入成本 | 许可 / 离线约束 | 判定 |
|--------|-------------|---------|----------------|------|
| 蓝图契约注入 | 已有 `ensure_data_entry_contract` / `ensure_train_entry_contract` / `ensure_metric_declaration`（[codegen_evidence.py](../../researchclaw/pipeline/codegen_evidence.py#L457-L660)） | 低（同构新增纯函数） | 仓内已有、离线、零新依赖 | **直接复用模式**；新增 `ensure_monitor_entry_contract` |
| Python 静态结构/方法检查 | stdlib `ast`（探针模板已在用） | 零 | 标准库 | **采用**；不引入 pylint/pyright/ruff（仅静态规则且依赖外部配置） |
| 运行时结构协议 | `typing.Protocol` + `@runtime_checkable`（PEP 544 / Python typing 文档） | 零（标准库） | 可离线 | **只作契约语义参照**；探针需要区分方法名/stub/签名，`isinstance` 只做浅层成员检查，不替换现有 AST 判定 |
| 签名解析 | `inspect.signature`（已有 `_construct_monitor`） | 零 | 标准库 | 沿用，不改构造参数映射（P-264/P-265/P-323 已固定） |
| 契约/结构校验库 | pydantic / jsonschema | 中 | 需新增依赖/引入第二套 schema 体系 | **排除**（违反零新增第三方依赖；蓝图是开放式 YAML，不是 JSON Schema） |
| 探针修复回答选择 | 已有 P-384 临时副本预验 + step 状态对比 | 低（纯函数扩展） | 仓内已有 | **复用并扩展进展判定**；不引入外部 agent/验证器框架 |

## 3. 调研发现

### 3.1 内部 E1：p389 现场失败链

#### 3.1.1 p389-onsite-stage10 运行摘要（只读）

> 现场：`<C-STATION-HOST>`，部署树 `~/arc-p389-src`（commit `73450bc` git-archive，无 `.git`），venv `~/arc-venv/bin/python3`，run `~/arc-runs/p389-onsite-stage10`；源 stage-01..09 与 p387 基线同源。P-389 机制读数为既有收口证据（C-31 已完成）：Stage 10 总耗时 5462.2 s（p387 11896.0 s），Phase 1 1331.692 s，Phase 2 1233.817 s，`codegen_diag.json` schema v2，`file_smoke` 5/5 pass（0.048–0.127 s），无 `module_failures.jsonl`。

| 时间（CST） | 事件 / 读数 | 关键事实 |
|---|---|---|
| 10:55:20 → 12:25:47 | Stage 10 首轮，失败 `exit_class=probe_contract` | 总耗时 5462.2 s；修复循环后仍失败 |
| 11:13:33 → 11:17:32 | blueprint retry/final 入账（steps.jsonl） | 蓝图含 6 文件；`monitors.py` 计划 `max_lines: 380`，purpose 为 “Condition-specific drift monitors; update returns float” |
| 11:27:42 → 11:31:36 | `monitors.py` 生成完成：378 行 / 7 类 | 蓝图声明了 `DriftMonitor`、`HierarchicalDriftMonitor`、`NoTauKLMonitor`、`NoFrechetMonitor`、`EuclideanEmbeddingMonitor`、`CusumMonitor`、`EwmaMonitor`；7 类全部只有 `update`/`detect`（+ 基类 `reset/_embed/_scalar/_tau_kl/_frechet_adjoint/_euclidean/_calibration_stats` 等），**无 `score`、无 `fit`、无 `fit_calibration`、无 `build_monitor_inputs`** |
| 11:38:06 → 11:45:00 | main.py 生成、hard_validation、entrypoint 首次校验 | 生成期成功；Phase 2.5 前段通过 |
| 11:45:00 → 11:57:23 | 代码审查/修复周期：main.py 入口契约修复（11:48 截断续写、11:49 空回复） | 11:57:23 修复主流程接受 main.py 前拒绝其入口契约破坏 |
| 11:57:23 | alignment：`Topic-experiment MISALIGNMENT detected: core_monitor_missing`；`Alignment regen attempt 1/1` 启动 | `alignment_report.json`（初始）：`verdict=misaligned`，`hard_failures=[{code: core_monitor_missing, detail: monitor expected but no fit_calibration/score or evaluate_monitor found}]`，`judge={}`，`independent=false`，`evidence_digest=sha256:005398d8…` |
| 11:57:23 → 12:22:26 | alignment regen 1/1 执行（约 25 分钟） | 期间重新生成 main.py 尝试、data.py 符号修复两次（12:17 截断、12:22 语法无效被拒、`data.py:get_dataset` 丢失） |
| 12:22:26 | `regen attempt 1 rejected (data.py: syntax error ('(' was never closed, line 73); symbol contract: data.py loses get_dataset) — restoring the previous files` | 恢复旧文件；`monitors.py` 始终无 hook（regen 未被要求补 monitor 契约） |
| 12:22:30 | alignment 以 `alignment_quality` 软门记录 `core_monitor_missing` | alignment 门本身为 warn 语义（不阻断）；probe repair round 1/3 for `monitors.py` 启动 |
| 12:22:30 → 12:24:39 | probe repair round 1/3：生成 `monitors.py` 候选（12:24:39 响应截断后续写） | 候选已添加 hook，使探针能识别 `DriftMonitor`（不再报 monitors contract unmet） |
| 12:25:47.748 | `probe repair for monitors.py rejected by preflight (no_progress): failed_steps: monitor:DriftMonitor` | P-384 候选预验拒绝；随后 `integration probe failed: monitors: monitor contract unmet: …`；Stage FAILED `probe_contract`，`not retrying` |
| 12:25:47.760 | runner 汇总：Stage 10 FAILED (5462.2 s) | 根因同 probe_report |

**探针/预验关键读数（E1）**：

1. `probe_report.json`：`failed_step="monitors"`，`target="monitors.py"`，`code="monitors"`，`layer="hard_fail"`，`expected=""`（`_EXPECTED_BY_STEP` 无 `monitors` 键），`error="monitor contract unmet: blueprint declares … but none expose score() with fit()/fit_calibration()"`，`traceback_tail=""`，`steps=[import_modules ✓, data:get_dataset ✓, dataset_shape ✓, train:train_model ✓, monitors ✗]`。
2. `integration_probe.json`：`ok=false`，`elapsed_sec=0.057`，`files=["monitors.py"]`，`failures=[]`（contract unmet 分支没有 per-class 失败明细）。
3. `repair_trace.jsonl`（`probe_candidate_preflight` 行）：`steps_before={import_modules:true, data:get_dataset:true, dataset_shape:true, train:train_model:true, monitors:false}`；`steps_after={…, monitor:DriftMonitor:false}`（**候选已无 `monitors` 失败步，但出现类级 `monitor:DriftMonitor` 失败**）；`failed_before=["monitors"]`，`failed_after=["monitor:DriftMonitor"]`，`fixed=[]`，`regressions=[]`，`verdict_reason="no_progress"`，`elapsed_sec=0.089`；`error` 截断显示 `monitor:DriftMonitor: TypeError: floa…`（候选已越过“零可测 monitor”契约，只因类内运行时错误未通过）。
4. `stage_verdict.json`：`status=failed`，`exit_class=probe_contract`，`gates=[alignment warn(core_monitor_missing), metric_scan pass, smoke pass, probe fail]`，`root_cause="integration probe failed: monitors: monitor contract unmet: blueprint declares …"`。
5. 修复预算只用了 **1/3 轮**：`_code_generation.py` 循环在 `_probe_repaired==0` 时 `break`（[L5227-L5228](../../researchclaw/pipeline/stage_impls/_code_generation.py#L5227-L5228)），预验拒绝即耗尽循环，没有进入下一轮用类级错误继续修复。

**蓝图 `monitors.py` 规格读数（E1）**：`architecture_spec.yaml` 中 `monitors.py` 的 7 个 `classes[].methods` 只有 `__init__/update/detect/reset/_embed/_scalar/_tau_kl/_frechet_adjoint/_euclidean` 等；类级 `differentiator`/`overrides` 写明 `update`/`detect` 覆写；`verification_criteria` 含 `- monitor.update always returns Python float, never model or tensor`，**没有任何方法要求 `score` 或 `fit_calibration`/`fit`**。

**生成代码 `experiment/monitors.py` 读数（E1）**：378 行 / 7 类；AST 方法清单：`DriftMonitor: [__init__, update, detect, reset, _get_config, _as_float, _embed, _scalar, _tau_kl, _frechet_adjoint, _euclidean, _calibration_stats]`；各子类均为 `[update, detect]`；`grep 'build_monitor_inputs\|fit_calibration\|def score' experiment/*.py` 无命中（`bash` 末尾 `\r` 仅影响该 grep 命令的换行，先前 Python AST 检查已独立确认全部文件类/方法）。

#### 3.1.2 代码缺口审计（本仓当前基线 E1）

| 缺口 | 事实与锚点 | 对 p389 失败链的作用 |
|---|---|---|
| **G-1 蓝图提示词无 monitor 契约要求** | `architecture_planning` 的 Requirements 仅列 data 入口（#10）、train 入口（#11）、metric（#12）、identifiability（#13），L957-L1013；Blueprint Format 与示例（L1015-L1203）无 monitor 类/方法示例 | 规划模型合法地只声明 `update/detect` 式 monitor，且 `purpose: update returns float` 强化了该形态；生成器忠实实现蓝图 |
| **G-2 单文件生成规则 #12 仅条件触发** | `generate_single_file` CRITICAL Rule 12（[shared.py L1250-L1258](../../researchclaw/prompts/shared.py#L1250-L1258)）：“If this file defines monitor hooks (`fit_calibration`/`score` or `evaluate_monitor`), also define `build_monitor_inputs(...)`…”——**没有说 monitor 类必须定义 hooks**；未定义 hook 时不触发 | 蓝图未要求 → 规则 12 前置条件不成立 → 生成 `update/detect` 类无任何提示约束；rule 18（L1303-L1307）只约束 `build_monitor_inputs` 放在唯一模块 |
| **G-3 蓝图确定性契约注入缺 monitor** | `codegen_evidence.py` 已有 `ensure_data_entry_contract`（L457-L532）、`ensure_train_entry_contract`（L602-L660）、`ensure_metric_declaration`（L1304）；[code_agent.py L1838-L1840](../../researchclaw/pipeline/code_agent.py#L1838-L1840)（resume 重放）与 [L1943-L1954](../../researchclaw/pipeline/code_agent.py#L1943-L1954)（canonical 写盘）只注入上述三类，**无 `ensure_monitor_entry_contract`** | 即使模型漏写契约，也没有确定性兜底；P-389 的 resume/finalize 路径同样不会补 |
| **G-4 探针发现判据要求本地 `score`，且只检查“至少一个”** | `_monitor_classes`（[integration_probe.py L849-L895](../../researchclaw/pipeline/integration_probe.py#L849-L895)）要求 `score` 在类自身 `methods`（不允许继承），`fit_calibration`/`fit` 可继承（P-294）；跳过无 hook 类后，只有 `run()` 发现 `monitors` 为空且 `expected_monitors` 非空才失败（[L1305-L1331](../../researchclaw/pipeline/integration_probe.py#L1305-L1331)） | 蓝图声明 5/7 类时只要 1 类有 hook，其余会静默跳过（虚假覆盖）；若基类有 `score`、子类继承则子类不被测试；报错只说“none expose …”，不给每类缺哪个方法 |
| **G-5 alignment `core_monitor_missing` 与探针契约不一致** | `hard_checks`（[stage10_alignment.py L254-L271](../../researchclaw/pipeline/stage10_alignment.py#L254-L271)）用文本名搜索要求同时出现 `fit_calibration` 与 `score`，或出现 `evaluate_monitor`；`MONITOR_HOOKS`/`MONITOR_ALT` 定义于 L38-L39。探针只接受 `score + (fit_calibration|fit)`，并不调用 `evaluate_monitor` | 合法用 `fit()+score()` 的实现会被误报 `core_monitor_missing` 并触发高成本 alignment regen；反之只有 `evaluate_monitor` 的代码 alignment 通过而探针失败 |
| **G-6 修复 issue 文本缺 monitor 契约可操作指引；`probe_report.expected` 为空** | `repair_issues`（[integration_probe.py L225-L406](../../researchclaw/pipeline/integration_probe.py#L225-L406)）对 `data_entry/dataset_none/dataset_shape/train/constant/empty/ctor` 有分支；**没有 `failed_step == "monitors"` / monitor contract unmet 分支**，只给裸错误串 + `Alignment hard failures: core_monitor_missing`（`_probe_issues_with_alignment` 在 [_code_generation.py L203-L208](../../researchclaw/pipeline/stage_impls/_code_generation.py#L203-L208)）；`_EXPECTED_BY_STEP`（[L1761-L1794](../../researchclaw/pipeline/integration_probe.py#L1761-L1794)）无 `monitors` 键 | 修复模型不知道要补 `score`+`fit_calibration`/`fit`+`build_monitor_inputs`+构造契约；预验拒绝后即使能续轮也缺少逐类缺失清单 |
| **G-7 P-384 候选预验把“粗→细”推进判为 no_progress** | `probe_step_status`/`probe_failed_steps`/`step_fixes`/`step_regressions`（[stage10_probe_transaction.py L26-L67](../../researchclaw/pipeline/stage10_probe_transaction.py#L26-L67)）按 step 名称精确比较；`validate_probe_candidate` 判定（[L200-L228](../../researchclaw/pipeline/stage10_probe_transaction.py#L200-L228)）要求 `fixed` 非空才 accepted | 旧失败步 `monitors` 消失、新失败步 `monitor:DriftMonitor` 出现时，名称不相交 ⇒ `fixed=[]` ⇒ `no_progress`；候选未写盘、循环 `break`，3 轮预算只用了 1 轮 |
| **G-8 alignment regen 提示无 monitor 具体契约** | `_code_generation.py` alignment regen 块（[L4513-L4536](../../researchclaw/pipeline/stage_impls/_code_generation.py#L4513-L4536)）只拼接 `MISALIGNMENT: core_monitor_missing…` 与 `SUGGESTIONS: Fix: core_monitor_missing`，随后重写全项目文件 | p389 的 regen 1/1 耗时约 25 分钟，仍在 data.py 语法/符号上失败被恢复；monitors.py 始终没有 hook，预算被高成本非定向重写消耗 |
| **G-9 P-389 现场不是本批回归** | P-389 的 `codegen_diag.json` schema v2、resume、file_smoke 与 phase timings 均按设计生效；失败点与 p387 同在 Stage 10 生成后期 probe（p387 为 monitor 运行期 TypeError，p389 为 monitor 契约未声明） | 本批目标是 Stage 10 monitor 契约链；不改 S-1..S-5 语义 |

### 3.2 外部锚点与工程做法

#### 3.2.1 契约前置与快速失败（Design by Contract / fail-fast）

- **Design by Contract**（Meyer，经典 Eiffel 文章/章节，S-3/S-4）：把方法义务写成可检查的前置/后置条件（`require`/`ensure`），调用双方共享精确规范；其价值在于“在设计/接口层说清契约”，而不是在失败后猜测。映射到本仓：蓝图是生成器的“契约文档”，data/train/metric 已有确定性契约注入与提示要求，monitor 也应同样显式声明 `score`/`fit` 方法与返回语义。
- **Fail Fast**（Fowler，IEEE Software 文章，S-7；S-8 摘要）：用断言/校验尽早把不正确状态暴露出来，避免问题传播后难以定位。映射：上游提示/注入 + 探针前的静态可解释诊断比等到 probe 仅报一句“none expose…”更早；但本仓已有 probe 仅 0.057 s，真正瓶颈是“生成前没约束 + 修复引导不具体 + 预验进展误判”，因此重点是契约文本/注入与预验，而不是新增大门禁。

#### 3.2.2 外部工具反馈与自修复（CRITIC / Self-Debugging）

- **CRITIC**（Gou et al., arXiv:2305.11738，ICLR 2024，S-1）摘要明确：LLM 仅靠自身反馈往往不可靠，接入外部工具验证后再根据 critique 修正才能持续改进。映射：探针就是外部验证工具；它给出的 critique 必须可操作（具体缺失方法/类名/文件），否则修复轮无效——对应 G-6。
- **Self-Debugging**（Chen et al., ICLR 2024，arXiv:2304.05128，S-2）与 **Training LLMs to Better Self-Debug and Explain Code**（arXiv:2405.18649v1，S-5）：执行结果 + 代码解释反馈能显著提升修正成功率，尤其有单元测试/执行反馈时。映射：p389 候选已因探针反馈改出 hook（说明反馈起效），但 P-384 预验在反馈链路上错误截断（G-7），同时修复提示未给方法清单（G-6）。
- **SWE-agent ACI**（arXiv:2405.15793v2，S-9，P-388 已引用）：接口的 guardrail 与即时、具体反馈决定 agent 能否可靠编辑；映射：`repair_issues` 应是结构化契约 checklist，而非裸错误串。

#### 3.2.3 结构契约与静态协议（PEP 544 / typing）

- **PEP 544 Protocols**（S-6）与 Python `typing` 文档的 `@runtime_checkable`（S-10）：Python 支持结构化子类型——对象只要实现协议成员即兼容，运行时 `isinstance` 只做浅层成员存在检查。映射：monitor 的运行时契约本质是结构化协议（`score` + 校准 hook + 构造形状），探针应接受继承得到的成员（结构兼容），并明确列出每类缺失成员；但 `runtime_checkable` 不能检测 stub 或返回语义，仍沿用 AST/执行探针。

#### 3.2.4 与既有批次的边界

| 既有批 | 已覆盖 | P-390 不重复/不改变的部分 |
|---|---|---|
| P-294 | blueprint 声明 monitor 类时不允许空跳过；`_monitor_classes` 接受 `fit`/`fit_calibration`、`fit` 可来自基类；`_class_files` 定位失败文件 | 本批不改变 `expected_monitors` 的构造来源（`_blueprint_monitor_names`）；不重写 monitor 构造/评分判据，只补发现一致性、全量声明校验与诊断 |
| P-250/P-298 | 常数分数判定（v2 重采样）与常数修复提示 | 不改 `_check_scores` 判据与常数提示 |
| P-261 | `build_monitor_inputs(dataset, config=None)` 契约与 `_call_hook` 调度 | 不改 builder 调用顺序与合并规则；只在上游提示/注入与修复提示中引用既有契约 |
| P-264/P-265/P-301/P-323 | monitor 构造按参数名映射 `(config, model, dataset)`/兼容子集/无参/调参型兜底 | 不改 `_construct_monitor`；`ensure_monitor_entry_contract` 仅在蓝图 pseudocode 中重申构造契约，不改变运行期映射 |
| P-345 | monitor hook 按参数名/arity 绑定调用 | 不改 `_call_method` |
| P-376/P-384 | 候选临时副本预验、回归识别、align 硬失败进入 issue 文本、trace 字段 | 保留全部既有行为与字段；只扩展 monitor 粗→细进展识别（S-4）与 issue 文本（S-3） |
| P-388/P-389 | 蓝图/模块续跑、逐文件 smoke、能力预算、`codegen_diag` schema v2 | 不改 S-1..S-5 任何语义；本批零代码，实施批只改 monitor 契约链 |

### 3.3 空白点总结

1. **上游没有任何 monitor 运行时契约**：蓝图提示词无要求、蓝图示例无 monitor 形态、确定性注入链缺 monitor、单文件生成规则 #12 只是条件式 `build_monitor_inputs`，不要求 monitor 类定义 `score`/`fit`。p389 的蓝图与生成代码正是这一空白的直接产物。
2. **探针发现与声明校验过松且诊断不足**：发现条件要求本地 `score`；仅在零可测类时检查 `expected_monitors`；缺失类/方法没有逐类原因，`probe_report.expected` 为空。
3. **alignment 静态判据与探针不同口径**：文本搜索不接受 `fit`，却接受探针不消费的 `evaluate_monitor`；p389 被触发一个 25 分钟、无 monitor 定向指引的整项目 regen，且最终被 data.py 回归拒绝。
4. **修复提示未针对 monitor 契约**：`repair_issues` 缺分支，修复模型只看到一句通用 error + 一个 alignment code。
5. **P-384 预验进展判定不识别粗→细失败迁移**：候选已把“无可用 monitor”推进到“某类运行期 TypeError”，却被 `no_progress` 拒绝且循环终止，修复预算 1/3 即耗尽。

## 4. 综合分析

### 4.1 从现象到根因

```
p389 Stage 10 probe_contract 失败（5462.2 s；P-389 续跑/smoke/诊断均生效）
├─ 上游生成
│  ├─ 蓝图: monitors.py 7 类只有 update/detect（purpose: update returns float）
│  │   ← 蓝图 prompt 只有 data/train/metric/identifiability 四项硬契约（G-1）
│  │   ← 无 ensure_monitor_entry_contract 确定性注入（G-3）
│  └─ 生成: 单文件规则 #12 仅“若定义 hooks 才要求 build_monitor_inputs”（G-2）
│      → monitors.py 378 行 / 7 类无 score/fit/fit_calibration/build_monitor_inputs
├─ 探针前与探针
│  ├─ alignment hard_checks 文本找 fit_calibration+score/evaluate_monitor（G-5）
│  │   → misaligned/missing → 启动 regen 1/1（11:57→12:22，约 25 min，G-8）
│  │   → regen 因 data.py 语法/符号回归被拒恢复；monitors.py 无 hook 不变
│  └─ probe 0.057s：_monitor_classes 要求本地 score，7 类全不识别（G-4）
│      → failed_step=monitors，error 只一句“none expose …”，failures=[]，expected=""
└─ 修复与预验
   ├─ repair_issues 无 monitor 契约分支（G-6）→ 模型只看到通用 error + core_monitor_missing
   ├─ 修复轮 1/3 候选补 hook 后被探针识别（进展），但下一类级 TypeError monitor:DriftMonitor
   └─ P-384 预验按 step 名精确比对：monitors 消失 ≠ fixed（G-7）
       → no_progress → 不写盘 → _probe_repaired==0 → break（1/3 轮耗尽）
```

### 4.2 备选方案对比

| 方案 | 证据 | 结论 |
|---|---|---|
| 只改提示词“请写 score/fit”（不加确定性注入） | p389 已证明模型会忠实执行蓝图；P-237/P-388 经验表明提示无机械约束易漏 | **不足**；提示必须改，但需确定性注入兜底（S-1） |
| 只加 `ensure_monitor_entry_contract` 不改 prompt | 注入可覆盖模型遗漏；但蓝图若已经写了无 hook 的方法列表，注入需补充而非覆盖，且生成时仍按 blueprint 方法伪代码执行；prompt 缺要求会让模型写出 stub `score` | **不足**；两条腿一起做 |
| 放宽探针接受 `update/detect` 作为 monitor 契约 | 会削弱 Stage 10 对 monitor 的运行时覆盖（P-294 原本就是防虚假跳过）；`update` 返回 float 无法验证标定/测试分割语义 | **拒绝**；不放宽验证，改上游与引导 |
| 在 Phase 2 生成后自动改写 monitor 文件注入 hook | 自动重写算法易破坏生成代码结构与缩进；现有类结构复杂（基类+子类）无法可靠生成正确实现 | **拒绝**；只做蓝图规划层注入，让生成模型写真实实现 |
| 把 alignment 改为 hard 门禁阻止继续 | 违反 P-376/P-384 设计（alignment 保持 warn 语义，不改门禁/退出码）；且可能误杀有效实现 | **拒绝**；只把硬检查口径对齐探针并定向提示 |
| 仅把 `PROBE_REPAIR_ROUNDS` 提到更多轮 | 预验仍拒绝第一步候选，循环 `break`，加轮数无效；且无界重试有成本风险 | **拒绝**；修进展语义而非加预算 |
| 把 P-384 改成接受任意新失败 | 会放过真正回归/破坏（如 drop 声明符号、破坏已通过步骤），违背 P-376 G-3/G-4 | **拒绝**；只把同一 monitor 域的粗→细推进记为进展，仍严格拒绝已通过步骤回归 |
| 引入 `typing.Protocol` 运行时 `isinstance` 替换探针 AST 检查 | 只能查成员存在，不能查 stub、返回非空/非常数、构造签名/参数绑定、coverage 全声明 | **不替换**；只作为契约设计语义参照 |
| **S-1 上游契约（prompt + ensure） + S-2 探针发现/对齐一致性 + S-3 修复指引 + S-4 预验粗→细进展** | p389 失败链每一跳都有对应根因与可机械验证读数；零新依赖、不改门禁/退出码；每项可独立回退 | **采纳（推荐）** |

### 4.3 对设计的输入

- 设计应先把**上游契约**做实（S-1）：蓝图提示词新增 monitor 硬要求、单文件生成规则 #12 改为 monitor 类必须项，并新增幂等的 `ensure_monitor_entry_contract(blueprint)` 接入 canonical 写盘与 resume 重放路径。
- 再把**探针发现与静态/对齐判据统一**（S-2）：允许继承 `score`、逐类原因诊断、校验全部蓝图声明 monitor、`probe_report.expected` 补 `monitors` 文案、alignment monitor 检查与探针同口径（支持 `fit`）。
- 再补**修复提示**（S-3）：`repair_issues` 的 `monitors` 分支给出完整契约 checklist，alignment regen 带 monitor 定向指引。
- 最后修**预验进展语义**（S-4）：在 `stage10_probe_transaction` 中把 `monitors → monitor:<Class>` 等粗→细迁移识别为进展并可写盘继续下一轮，但不放宽回归判定、不增加预算。
- 所有变更须保留独立回退点/常量开关，不改 P-268/P-294/P-314/P-315/P-375/P-384/P-386/P-387/P-389 既有语义；不得把外部框架/新依赖带入运行时。

## 5. 幻觉抑制审查

### 5.1 外部来源核验表

> 均经 WebSearch 命中页面/摘要；**未调用 arXiv API/WebFetch 抓全文**；以下仅声明搜索摘录可见的主张，不扩展为全文结论。访问日期：2026-12-18。

| ID | 来源（标题） | 层级 | 链接 | 核验方式 / 状态 |
|---|---|---|---|---|
| S-1 | CRITIC: Large Language Models Can Self-Correct with Tool-Interactive Critiquing（Gou et al., arXiv:2305.11738；alphaXiv 标 v4 / ICLR 2024） | T1 | https://arxiv.org/abs/2305.11738 | WebSearch 命中 arXiv 摘要与 alphaXiv 摘要；摘要含“external tools … verify-then-correct”“exclusive reliance on self-correction without external feedback may yield modest improvements or even deteriorate performance”；未抓全文 |
| S-2 | Teaching Large Language Models to Self-Debug（Chen et al., ICLR 2024，arXiv:2304.05128） | T1 | https://arxiv.org/pdf/2304.05128 | WebSearch 命中 proceedings 页面与摘要：模型通过执行结果与代码解释反馈调试；具体数值仅见摘要级 |
| S-3 | Design by Contract（Bertrand Meyer，Eiffel 经典文章） | T1 | https://archive.eiffel.com/doc/manuals/technology/contract/ | WebSearch 命中作者原站文章：precondition/postcondition 与契约义务描述；未标版本/日期 |
| S-4 | Design by Contract chapter（Meyer，ETH Zurich 章节 PDF，require/ensure 语法） | T1 | https://se.inf.ethz.ch/~meyer/publications/old/dbc_chapter.pdf | WebSearch 命中 PDF 摘录，`require`/`ensure` 与 block 说明可见 |
| S-5 | Training LLMs to Better Self-Debug and Explain Code（arXiv:2405.18649v1） | T1 | https://arxiv.org/abs/2405.18649v1 | WebSearch 命中 v1 摘要：执行验证与解释链提升自调试；未抓全文 |
| S-6 | PEP 544 – Protocols: Structural subtyping (static duck typing) | T1 | https://peps.python.org/pep-0544/ | WebSearch 命中 PEP 页面摘录：结构子类型定义（成员兼容即子类型） |
| S-7 | Fail Fast（Martin Fowler，IEEE Software 文章 PDF） | T1 | https://martinfowler.com/ieeeSoftware/failFast.pdf | WebSearch 命中 PDF 摘录：“Assertions are the key to failing fast”；页面日期/版本未在摘录显示 |
| S-8 | Python typing 文档 — `typing.runtime_checkable` | T1 | https://docs.python.org/3/library/typing.html | WebSearch 命中官方文档摘录（页面标 3.15.3）：`@runtime_checkable` 允许 `isinstance()/issubclass()` 的浅层结构检查 |
| S-9 | SWE-agent: Agent-Computer Interfaces Enable Automated Software Engineering（arXiv:2405.15793v2，NeurIPS 2024） | T1 | https://arxiv.org/abs/2405.15793v2 | WebSearch 命中摘要与 PDF 摘录：ACI guardrails 与即时具体反馈（P-388 已引用） |
| S-10 | Fail Fast Principle 工程说明（LambdaTest 术语页） | T2 | https://www.lambdatest.com/learning-hub/fail-fast | WebSearch 命中摘要，仅作 T2 工程背景，不支撑关键结论 |

### 5.2 技术声明核验

| 声明 | 依据 | 状态 |
|---|---|---|
| 外部工具验证后的 critique 比纯自反馈更可靠 | S-1 摘要 | 已核验（摘要级） |
| 执行结果 + 代码解释反馈可提升 LLM 代码修复 | S-2、S-5 摘要 | 已核验（摘要级；未复算数值） |
| Design by Contract 主张在接口/方法层写明前置与后置条件 | S-3、S-4 摘录 | 已核验（原文摘录） |
| PEP 544 以结构成员兼容定义协议子类型；typing 运行时检查仅浅层 | S-6、S-8 摘录 | 已核验（官方页面摘录） |
| fail-fast 主张尽早暴露错误并给出明确诊断 | S-7 摘录、S-10（T2 背景） | 已核验（文章摘录） |
| SWE-agent 的 ACI 含 guardrail 与具体反馈 | S-9 摘要/PDF 摘录 | 已核验（摘要级） |
| p389 蓝图 7 个 monitor 类无 score/fit/fit_calibration；生成 `monitors.py` 378 行/7 类仅有 update/detect 等；probe 失败步 `monitors`；预验候选 `failed_before=["monitors"]`→`failed_after=["monitor:DriftMonitor"]` 判 `no_progress`；alignment 判 misaligned/core_monitor_missing；regen 1/1 25 分钟被拒 | C 站只读 ssh 读取 `architecture_spec.yaml`/`experiment/monitors.py`/`probe_report.json`/`repair_trace.jsonl`/`alignment_report.json`/`p389-stage10.log`（§3.1） | E1 实测 |
| 蓝图提示词无 monitor 契约；单文件规则 #12 仅条件触发；无 `ensure_monitor_entry_contract`；`_monitor_classes` 要求本地 `score`；`repair_issues` 无 monitors 分支；`_EXPECTED_BY_STEP` 无 monitors；预验 step 精确比对 | 本仓 Read/Grep 与行号（§3.1.2） | E1 实测 |

### 5.3 局限与待修正项

1. 外部来源仅 WebSearch 摘要级，未抓取全文/未调用 arXiv API；未引用具体准确率/成本数字，只使用方向性结论。
2. C 站为只读证据；未在 C 站重跑或修改任何文件；`repair_trace` 中候选错误串被截断（`TypeError: floa…`），因此不推断该候选的具体异常原因。
3. `p389-onsite-stage10` 的 `alignment_report.json` 是初始判定结果；regen 期间产生的中间文件未保留在最终 stage-10 目录，只能据日志判定其被拒绝并恢复。
4. 本批零代码：S-1..S-4 的收益需在后续 T1 实施批用单测 + 本地 fixture + C 站现场验证；本调研不声称外部结论可无条件迁移到本地小模型。

## 6. 对设计输入（四元块）

### 6.1 D-1 上游 monitor 契约的注入边界

- **判据**：蓝图声明名称以 `Monitor` 结尾（排除 `Base*`）的类时，canonical 蓝图写入前每个 concrete monitor 类均含 `score` 方法声明与 `fit_calibration`/`fit` 之一；承载 monitor 类的模块含 `build_monitor_inputs(dataset, config=None)` 函数声明；无 monitor 类的蓝图不变；重复调用幂等；resume 重放后同样生效。
- **触发条件**：T1 实施 S-1 时；任何后续蓝图改写（compact/segmented/yaml_repair/size_split/canonical/resume）路径。
- **当前倾向**：在 `codegen_evidence.py` 新增纯函数 `ensure_monitor_entry_contract(blueprint)`，镜像 data/train 注入；在 `_write_canonical_blueprint` 与 `_try_resume_blueprint` 调用；提示词侧新增 monitor 硬要求并改写单文件规则 #12。
- **证据等级**：E1（p389 蓝图与生成代码实测 + 现有 ensure_* 代码）+ E2（机制设计）

### 6.2 D-2 探针 monitor 发现与声明完整性/口径统一

- **判据**：继承自基类的 `score` 可被探针接受（与 `fit` 继承一致）；蓝图声明的每个 concrete monitor 类都被发现并测试，缺失类/缺 `score`/缺校准 hook/stub 各自有稳定原因；`probe_report.json` 对 `monitors` 步骤给出非空 `expected`；alignment `core_monitor_missing` 接受 `score + (fit_calibration|fit)` 且不再接受探针不支持的 `evaluate_monitor` 作为放行替代；既有 P-294 防跳过与常数/空分数判据不变。
- **触发条件**：T1 实施 S-2 时；必须同步修改 `PROBE_SCRIPT` 字符串模板与主进程静态辅助；不得放宽评分/回归判据。
- **当前倾向**：在探针模板中把 `_monitor_classes` 改为运行时 `getattr` 检查 `score`/fit 可调用（本地有定义时检查非 stub），增加逐类发现诊断；`run()` 对 `expected_monitors` 做全量覆盖检查并把缺失原因写入 `monitors` step；alignment `hard_checks` 用 AST/定义检查对齐同一契约；`_EXPECTED_BY_STEP` 增 `monitors`。
- **证据等级**：E1（p389 probe_report/AST 读数 + 代码锚点）+ E2（协议结构子类型类比）

### 6.3 D-3 修复提示的 monitor 契约清单

- **判据**：`failed_step=="monitors"` 或 error 含 monitor contract unmet 时，`repair_issues` 输出逐项契约 checklist（保留既有类/方法、`score` 返回非空有限非常数 1-D 数组、`fit_calibration()`/`fit()`、构造 `(config, model, dataset)` 兼容、`build_monitor_inputs(dataset, config=None)`、列出蓝图声明的 monitor 名）；alignment regen 当硬失败含 `core_monitor_missing` 时同样带该清单；既有 data/train/constant/ctor 分支文本不变。
- **触发条件**：T1 实施 S-3 时；与 `probe_candidate_preflight` 的 issue_digest 协同（文本变化会改变 digest，属预期）。
- **当前倾向**：新增共享 helper 生成 monitor 契约文本（由 `repair_issues` 与 alignment regen 共用）；不改 `code_repair` 系统提示与 `_probe_issues_with_alignment` 既有硬失败附注。
- **证据等级**：E1（p389 日志 12:22:30 修复轮输入仅通用 error；repair_trace issues_text 仅 1746 字符）+ E1/E2（CRITIC/Self-Debugging 反馈具体性）

### 6.4 D-4 预验对 monitor 粗→细推进的认可

- **判据**：旧探针失败 `monitors`（contract unmet）、候选探针已能发现至少一个声明的 monitor 类（不再报 `monitors` 失败，或出现 `monitor:<Class>`/`monitor_inputs:` 步骤）且无先前通过步骤回归时，预验 accepted 并记录 `progressed`（即使候选随后在 `monitor:<Class>` 失败）；真正无变化（仍 `monitors` 失败或同名失败步）仍 no_progress；任何先前通过步骤 pass→fail 仍 regression；`PROBE_REPAIR_ROUNDS=3` 不变，循环有限。
- **触发条件**：T1 实施 S-4 时；与 S-2 的新步骤/诊断结构一起设计测试。
- **当前倾向**：在 `stage10_probe_transaction.py` 新增纯函数 `monitor_contract_progress(previous, candidate)`（或更一般的同域细化判断），只在预验 verdict 合并进 accepted 条件；保留 `fixed`/`regressions` 原字段，新增 `progressed` 字段；常量 `MONITOR_PREFLIGHT_PROGRESS_ENABLED=True` 可回退；不把任意外域新失败视为进展。
- **证据等级**：E1（p389 repair_trace `steps_before/after` 与日志）+ E2（机制设计）

### 6.5 非目标（明确不做）

- 不改 `exit_codes.py` / `RETRYABLE_EXIT_CLASSES` / `gate_registry` / pre-commit / CI；不把 alignment 改为硬门禁；不放宽 `_check_scores`（空/非常数）与 monitor 运行期判据；不改 `_construct_monitor`/`_call_method`/`build_monitor_inputs` 调用语义；不引入 pydantic/jsonschema/外部 agent 框架/新依赖；不改 P-268/P-294/P-314/P-315/P-375/P-384/P-386/P-387/P-389 既有语义；不自动改写生成后的 Python 代码。

## 7. 参考文献

- [S-1] CRITIC: Large Language Models Can Self-Correct with Tool-Interactive Critiquing — https://arxiv.org/abs/2305.11738 （alphaXiv 摘要页：https://www.alphaxiv.org/overview/2305.11738v4）
- [S-2] Teaching Large Language Models to Self-Debug (ICLR 2024) — https://arxiv.org/pdf/2304.05128 ；https://proceedings.iclr.cc/paper_files/paper/2024/hash/2460396f2d0d421885997dd1612ac56b-Abstract-Conference.html
- [S-3] Bertrand Meyer — Building bug-free O-O software: An introduction to Design by Contract — https://archive.eiffel.com/doc/manuals/technology/contract/
- [S-4] Bertrand Meyer — Design by Contract chapter (ETH Zurich) — https://se.inf.ethz.ch/~meyer/publications/old/dbc_chapter.pdf
- [S-5] Training LLMs to Better Self-Debug and Explain Code — https://arxiv.org/abs/2405.18649v1
- [S-6] PEP 544 – Protocols: Structural subtyping (static duck typing) — https://peps.python.org/pep-0544/
- [S-7] Martin Fowler — Fail Fast — https://martinfowler.com/ieeeSoftware/failFast.pdf
- [S-8] Python documentation — typing (runtime_checkable) — https://docs.python.org/3/library/typing.html
- [S-9] SWE-agent: Agent-Computer Interfaces Enable Automated Software Engineering — https://arxiv.org/abs/2405.15793v2
- [S-10] LambdaTest — What Is the Fail Fast Principle in Software Development — https://www.lambdatest.com/learning-hub/fail-fast
- 内部：P-388/P-389 [DESIGN](../arc-stage10-generation-resume-gates/DESIGN.md)、[RESEARCH](../arc-stage10-generation-resume-gates/RESEARCH.md)；P-376/P-384 [DESIGN](../arc-stage10-repair-surface-guards/DESIGN.md)；P-294 [RESEARCH](../arc-stage10-monitor-inheritance-and-declared-monitors/RESEARCH.md)；P-261 [RESEARCH](../arc-stage10-monitor-input-contract/RESEARCH.md)；P-264 [RESEARCH](../arc-stage10-monitor-constructor/RESEARCH.md)

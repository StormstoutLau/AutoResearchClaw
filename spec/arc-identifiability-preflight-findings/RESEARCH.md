---
id: arc-identifiability-preflight-findings-RESEARCH
type: design
version: 0.6
status: draft
date: 2026-12-15
depends: [arc-identifiability-preflight-evidence-RESEARCH]
upstream: arc-master-roadmap
---

# 补证结论（第一批）：G-C 门禁与重入语义 / G-B 现有能力清点

> **状态**：E-C1..E-C5、E-B1..E-B4 **已取证并回填**；G-A / G-D / G-E / G-F / G-H **未执行**。
> **Spec 步骤**：T3 轻批（Layer-0：本文件 + session + PROGRESS 行 + 总纲登记；**只读取证**，零代码 / 零门禁）。
> **依据**：[B-43 取证清单](../arc-identifiability-preflight-evidence/RESEARCH.md)；上游 [B-42 立项](../arc-identifiability-gates-and-forced-tooling/RESEARCH.md)。
> **留证**：全部结论带 `文件:行号`；无外部来源（纯仓内取证，S1 缺陷型）。

## 1. 结论摘要与对 B-42 的影响

| # | 结论 | 影响 B-42 | 建议动作 |
|---|---|---|---|
| F-1 | Stage 09 **已有**「缺 baselines / proposed_methods / ablations → PAUSED(decision=schema_deficient)」；缺 metric 已被 P-348（Q1 = option 2）降级为 warn | §4.2 Stage 09 判据、Q-1 | **已裁决**：改三分（整体残缺 PAUSED / 缺对照基线口径 FAILED+`unidentifiable` / 可补救 PAUSED），见 §4 与 B-42 §9.1 |
| F-2 | 审批型门会被静默绕过：`auto_approve_gates=True` 时 executor 不产生 BLOCKED_APPROVAL；`project.mode=full-auto` 自动开启；HITL 下 `stop_on_gate=False` | Q-1、Q-2 | **已裁决**：硬门只能用 FAILED / PAUSED 或 profile-level invariant（写入 B-42 §9.1 Q1-C1） |
| F-3 | PAUSED 的唯一出路是 START / RESUME → RUNNING **同阶段**；runner 对 PAUSED 无条件 break | Q-1「人工补声明」 | 补声明 = 重入 Stage 09（重跑 LLM + 覆写 `exp_plan.yaml` + 重跑 plan 校验） |
| F-4 | Stage 14 机械草稿**已有现成实现**：`experiment_diagnosis.py`（14 类 DeficiencyType + 11 个检查 + `to_dict()` + `PaperMode.NEGATIVE_RESULT`） | §4.2 Stage 14、Q-5 | 挂载并前移调用时机 + 增「不可识别」类，不新写草稿器 |
| F-5 | 可识别性声明应挂既有产物（`exp_plan.yaml` / `plan_meta.json` / `metric_declaration.json` / claims / `domain_profile.json`），不新建并行 `identifiability/*.json` | §4.2 产物路径 | 扩展既有 schema |
| F-6 | 校验器骨架可复用 `stage10_preflight.py`（14 稳定码 + `PreflightIssue` + validate / introduced / write_report）；新 gate 必须在 `gate_registry.py` 注册（`require()` 对未注册 id 抛 KeyError） | §4.2 Stage 10、P0 实施 | 新增「identifiability_*」码族 + 注册 gate（owner 区分阶段） |
| F-7 | Stage 10 四类判据基本缺失：自参考/泄漏、阈值标定来源、声明-实现一致三类**未检索到**；参数重置与伴随梯度检查在 `experiment/validator.py`（非 codegen_evidence） | §2.3 A-1..A-4、C 类 | A-1..A-4 与 C 类需新增；可复用 preflight 骨架 |
| F-8 | 证据契约已存在：`research_evidence.py`（claim 须可代码检查来源、≥2 独立来源且 ≥1 T1、日期化 verified、失败记 fallback） | M-1 / M-3 | 复用而非新写，避免两套证据契约 |
| F-9 | `stage_verdict.py` 已聚合 `exit_class` / `root_cause` / `gates` / `attempts` / `repair` / `cost` | Q-2 | 新增 `unidentifiable` 须同步 verdict 与 `explain` 聚合面 |
| F-10 | `step_journal.py` 已有 append-only + seq 严格单调 + digest-only + 排他锁 | Q-4 | 独立 `tool_events.jsonl` 复用写入/锁/摘要纪律；但其 I-3「只有 done 可复用」与「全部可回放」语义不同，须显式区分 |

> **第二批（2026-12-15，P-352）**：G-A（E-A1..E-A5）与 G-D（E-D1..E-D4）已执行，见 §8-§11。三项纠正：① E-A1 端点 probe 虽本机不可执行，但 `tool_loop` 的文本协议使强制调用**不依赖** `tool_calls`，故由 P0 阻断降为部署站确认项；② B-35「`run_tool_loop` 无管线调用者」**已过时**——P-313 已接入 Stage 10；③ 无 token 时 GitHub **repo** 搜索仍可用，只有 **code** 搜索被跳过。

> **第三批（2026-12-15，P-353）**：G-E / G-F / G-H 已执行，见 §12-§15（含 6 条新增 T1 外部来源 S-10..S-15）。三项结论：① G-E 语料规格定为 **16 例**（11 正 + 4 负 + 1 clean），标定 kill criteria 为编造漏检率 0；② G-F 给出 p346 不可回放的**机制级原因**——`code_version` 只由 `git_commit` + **两个文件**决定，C 站部署非 git 仓库时 commit 为空，故「manifest 匹配 ≠ 当前代码生成」，替代基线取部署归档 digest 或合成语料；③ G-H 量化冲突——`_max_conditions` 三档 8/12/20，裁剪器**不认识 controls**，`hitl_guidance.md` 又在裁剪后重写 plan 且不再校验，处置取「对照不占名额但单独计预算 + 裁剪保护名单」。DESIGN 输入包 9 项**全部就绪**（含 U-11 的两项实施前置：语料与账本）。

## 2. G-C 门禁与重入语义

### 2.1 E-C1 转移矩阵（`researchclaw/pipeline/stages.py`）

| 事件 × 起始状态 | 结果 | 行号 |
|---|---|---|
| START × {PENDING, RETRYING, PAUSED} | RUNNING，**同阶段** | L267-275 |
| SUCCEED × RUNNING 且 `gate_required` | BLOCKED_APPROVAL（decision=block） | L277-286 |
| SUCCEED × RUNNING 且非 gate | DONE + NEXT_STAGE + checkpoint | L287-292 |
| APPROVE × BLOCKED_APPROVAL | DONE + NEXT_STAGE + checkpoint | L294-301 |
| REJECT × BLOCKED_APPROVAL | 回滚阶段 PENDING，decision=pivot | L303-312 |
| TIMEOUT × BLOCKED_APPROVAL | PAUSED + checkpoint | L314-322 |
| FAIL × RUNNING | FAILED + checkpoint + decision=retry | L324-332 |
| RETRY × FAILED | RETRYING | L334-341 |
| RESUME × PAUSED | RUNNING，**同阶段** | L343-347 |
| PAUSE × FAILED | PAUSED + checkpoint + decision=block | L349-357 |
| 其余组合 | `ValueError`（显式失败） | L359-361 |

补充：`GATE_STAGES = {LITERATURE_SCREEN, EXPERIMENT_DESIGN, QUALITY_GATE}`（L109-115）；`GATE_ROLLBACK[EXPERIMENT_DESIGN] = HYPOTHESIS_GEN`（L118-123）。

**结论**：PAUSED **没有**「补件后直接放行」的转移；只能重入该阶段。

### 2.2 E-C2 runner 对非 DONE 状态的处理（`researchclaw/pipeline/runner.py`）

| 状态 | 行为 | 行号 |
|---|---|---|
| FAILED | break（除非 `skip_noncritical` 且属 NONCRITICAL_STAGES） | L1519-1523 |
| PAUSED | 记 warning + **无条件 break** | L1525-1532 |
| REJECTED | break | L1535-1541 |
| BLOCKED_APPROVAL | 仅 `stop_on_gate=True` 时 break | L1543-1544 |
| 末结果非 DONE | 收尾记 `run.failed` | L1561-1563 |

### 2.3 E-C3 auto-approve 组合矩阵

| 事实 | 证据 |
|---|---|
| `gate_required` 命中时，`auto_approve_gates=True` **只写 memory、不改 result**；否则转 BLOCKED_APPROVAL + 通知 | `executor.py` L857-882 |
| `--auto-approve` → `stop_on_gate=False`；`project.mode == "full-auto"` → `auto_approve=True, stop_on_gate=False`；semi-auto / docs-first → `stop_on_gate=True` | `cli.py` L226-236 |
| HITL 开启 → `auto_approve=False, stop_on_gate=False`（HITL 直接处理 gate） | `cli.py` L340-343 |
| `hitl_required_stages = (5, 9, 20)`；`gate_required` 默认所有 gate 需审批，hep_ph 的 CODE_GENERATION 为 profile-level 强制 | `config.py` L340；`stages.py` L216-244 |

**结论**：审批型可识别性门在 full-auto / `--auto-approve` / HITL 三种配置下都会被绕过。硬门只能选 **FAILED / PAUSED**，或按 hep_ph 先例声明为 profile-level invariant。

### 2.4 E-C4 重入 Stage 09 的成本与幂等

| 事实 | 证据 |
|---|---|
| 重入即重新执行 `_execute_experiment_design`（读 `hypotheses.md`、域检测写 `domain_profile.json`、重新调用 LLM、`ensure_methods` 契约修复） | `_experiment_design.py` L139-182、L214+、L329-339 |
| `exp_plan.yaml` **无条件覆写**；claims 由 `write_stage9_claims` 重写 | L708-721 |
| 重跑 plan 双向一致性与预算校验，失败即 FAILED | L723-757 |
| `plan_meta.json` 只在 schema_deficient 分支写，重入会被新结果覆盖 | L442-458 |

**结论**：人工补声明的代价 = Stage 09 单阶段全量重跑（非「改字段后继续」）。

### 2.5 E-C5 补件载体

`plan_meta.json` 现有字段：`outcome` / `missing_required_keys` / `metric_gap` / `received_keys` / `note`（L442-458）——**无 `declared_by` / 证据锚点 / 时间字段**；`metric_declaration.json` 承载 metric 缺失 warn（P-348 Q1 = option 2，L475-485+）。

**结论**：载体存在但需新增「声明人 + 证据锚点 + 时间」，且必须与 `research_evidence.py` 的证据规则对齐（防「补件即编造」）。

## 3. G-B 现有能力清点

### 3.1 E-B1 Stage 09 出口与产物

四个出口（该文件全部 `return StageResult`）：

| 出口 | 状态 | artifacts | 触发 |
|---|---|---|---|
| L464-474 | PAUSED（decision=schema_deficient） | `plan_meta.json` | plan 缺 `baselines` / `proposed_methods` / `ablations` 任一（`_required_any` L432），或 metric gap |
| L739-745 | FAILED | — | research plan / exp_plan mismatch |
| L749-755 | FAILED | — | `validate_plan` 违规（含预算） |
| L761-767 | DONE | `exp_plan.yaml` + claim artifacts | 通过 |

产物：`exp_plan.yaml`、`plan_meta.json`、`metric_declaration.json`、`domain_profile.json`、claims（`write_stage9_claims` L708-716）、BaselineNavigator 落盘（读 `plan["baselines"]` / `plan["metrics"]`，L687-706）。

**关键缺口**：`_required_any` **不含阳性/阴性对照** ⇒ 现状只查基线 / 方法 / 消融，不查对照。

### 3.2 E-B2 十模块职责与冲突面

| 模块 | 职责（据 docstring / 结构） | 结构类型 | 与 B-42 的关系 |
|---|---|---|---|
| `gate_registry.py`（P-284） | 确定性 gate 注册表：id / order / severity / exit_class / shadow / owner；`require()` 对未注册 id 抛 KeyError（L74-82）；已含 stage12 的 `metric_quality` / `metric_contract`（L53-54） | 声明 + 契约 | 新 gate 必须在此注册；注册表**跨阶段**（owner 区分） |
| `contract_registry.py` | 蓝图 → 文件 / 符号 / 签名契约（`SignatureContract` / `parse_signature`） | 契约 | 可识别性声明的字段解析可参考 |
| `stage_verdict.py` | `stage_verdict.json` 聚合 status / verdict / decision / **exit_class** / root_cause / gates / attempts / repair / hooks / artifacts / cost，供 `explain` 只读消费（L174-218） | 判定 | Q-2 新增 exit_class 须同步 |
| `static_gate.py` | pylint 静态检查封装；linter 缺失降级 `available=False` 不阻断（L3-11）；`STATIC_CHECKS` 含未赋值使用 / 未定义变量 / 参数数量等（L27-39） | 判定 | 与「声明-实现一致」相邻但不覆盖 |
| `research_evidence.py` | 证据契约：claim 须可代码检查来源、≥2 独立来源且 ≥1 T1、日期化 verified、失败记 fallback；`validate_evidence()`（L38-89） | 证据 | **与 M-1 / M-3 重叠，应复用** |
| `verified_registry.py` | 从 `experiment_summary.json` / `refinement_log.json` 构建数字白名单，`is_verified()` 按相对容差判数字是否来自实验数据（L63-117） | 判定 | 可用于「结果数字可核验」 |
| `repro_manifest.py` | `deploy_manifest.json` 记录代码身份 / 配置摘要 / 模型 ID / 归档摘要，拒绝不同 `code_version` 的 resume | 契约 | 与 G-F 基线直接相关（B-41） |
| `attempt_ledger.py` | hard-validation 轮次 `attempt_summary.json`（文件 / issue / 阶段 / 结果 / 截断），只保留最近 20 轮，不注入历史 prompt | 账本 | 与工具事件账本语义不同（轮次 vs 调用） |
| `step_journal.py`（B-33 / L1） | `steps.jsonl` append-only、seq 严格单调、payload 只带 digest、仅 `status=="done"` 可复用、`should_skip` 纯函数（I-1..I-4） | 账本 | Q-4 可复用写入 / 锁 / 摘要纪律 |
| `experiment_diagnosis.py` | 见 §3.3 | 判定 + 证据 | Q-5 草稿器现成 |

**冲突面**：① 证据契约已存在（research_evidence）vs B-42 新写 M-1/M-3；② gate 注册表已跨阶段 vs B-42 另建门；③ verdict 已聚合 exit_class vs Q-2 新增类需同步；④ step_journal「仅 done 可复用」vs 工具事件「全部可回放」。

### 3.3 E-B3 `experiment_diagnosis.py` 复用面

| 结构 | 内容 | 行号 |
|---|---|---|
| `DeficiencyType`（14 类） | no_conditions / few_conditions / **no_baseline** / no_proposed / few_seeds / time_guard / synthetic_data / code_crash / missing_dep / **bad_hyperparams** / identical_conditions / permission_error / dataset_unavailable / gpu_oom | L23-39 |
| `Deficiency` | type / severity（critical \| major \| minor）/ description / affected_conditions / suggested_fix / error_message | L42-51 |
| `ExperimentDiagnosis` | deficiencies / repairable / reason / summary / conditions_completed / conditions_failed / total_planned / completion_rate；`has_critical()` / `to_repair_prompt()` / `to_dict()` | L54-114 |
| `PaperMode` | full_paper / preliminary_study / **negative_result** / technical_report | L122-128 |
| `diagnose_experiment(...)` | 入参：experiment_summary / refinement_log / stdout / stderr / experiment_plan / prior_diagnoses | L244-252 |
| 11 个检查 | missing_deps L344 / permission L368 / gpu_oom L391 / time_guard L406 / synthetic_data L435 / dataset_issues L459 / code_crashes L484 / **hyperparams L516** / **near_random_accuracy L546** / identical_conditions L598 / insufficient_seeds L622 | — |

**结论**：Q-5「Stage 14 只出机械草稿」应挂此模块（前移调用时机 + 增「不可识别」deficiency 类 + 纳入 near_random_accuracy 等），不新写草稿器。

### 3.4 E-B4 Stage 10 四类判据覆盖

检索范围：`stage10_preflight.py`、`stage10_gates.py`、`stage10_alignment.py`、`stage10_repair_transaction.py`（`stage10_*.py`）、`codegen_evidence.py`、`metric_scan.py`；检索模式 `leak|self_ref|reference_pool|overlap|disjoint|calibrat|threshold|dead_code|unused|hyperparam|n_train_steps`（忽略大小写）。

| 类别 | 结论 | 证据 |
|---|---|---|
| 自参考 / 数据泄漏 | **未检索到** | 上述文件对 `leak / self_ref / reference_pool / overlap / disjoint` 无命中 |
| 阈值标定来源 | **未检索到**；仅 alignment 层要求 monitor 含 `fit_calibration` / `score` | `stage10_alignment.py` L38、L262-269；`stage10_gates.py` L4 仅提「uncalibrated judgement」设计原则 |
| 声明-实现一致（注释 vs 实现 / 死代码 / 未用分支） | **未检索到** | `dead_code / unused` 无命中；`metric_scan.py` 只扫 broad except / return constant（L24-94） |
| 超参与设计一致 | **未检索到** | `hyperparam / n_train_steps` 无命中；`experiment/validator.py` L1147 `check_parameter_resets`、L1331 `check_adjoint_grad_stacked_input` 属实现缺陷类，非超参-设计一致性 |

现有判据族（供复用）：`codegen_evidence.py` 覆盖签名 / 符号 / 入口 / 指标 / 声明文件 / 常量合成（`signature_mismatches` L296、`check_symbol_contract` L1109、`contract_delta_problems` L1249、`check_metric_consistency` L1353）；`stage10_preflight.py` 14 稳定码（L47-61）+ `validate_stage10_candidate`（L182）+ `introduced_preflight_issues`（L259）+ `write_preflight_report`（L282）。

## 4. B-42 修订清单（Q-1 / Q-2 已就地裁决，其余待裁决）

> **2026-12-15 更新**：Q-1、Q-2 已由用户裁决并**就地写入** [B-42 §9 / §9.1](../arc-identifiability-gates-and-forced-tooling/RESEARCH.md)；本节对应行改为「已裁决」并回指。其余五项仍为待裁决修订建议。

| 裁决 / 条目 | 原口径 | 证据 | 处置 |
|---|---|---|---|
| Q-1 | 不可补救项 fail-fast；可补救项 PAUSED + 人工补声明 | F-1、F-2、F-3 | **已裁决（三分）**：① 计划整体残缺（`{}` / 缺 proposed_methods / ablations）→ 维持 `PAUSED` + `schema_deficient`；② 结构完整但缺不可补救项（对照 / 基线 / 真值口径）→ `FAILED` + `exit_class=unidentifiable`；③ 可补救项 → `PAUSED`。三条硬约束（禁自动 RETRY / 同批补映射与注册 / 同批改测试加正向用例）见 [B-42 §9.1](../arc-identifiability-gates-and-forced-tooling/RESEARCH.md#91-q-1--q-2-修订裁决的硬约束2026-12-15p-351-取证后) |
| Q-2 | 新增字符串级 `exit_class=unidentifiable` → `ExitClass.DATA` | F-9、`gate_registry.py` L53-54 | **已裁决（维持 + 不恢复 metric 硬门）**：新增映射须同步 `stage_verdict` 与 gate 注册声明（`_STAGE_EXIT_CLASS` 当前不含该项）；metric gap **维持 P-348 Q1 的 WARN**，不恢复为硬门，理由与防偷渡约束见 [B-42 §9.1](../arc-identifiability-gates-and-forced-tooling/RESEARCH.md#91-q-1--q-2-修订裁决的硬约束2026-12-15p-351-取证后) |
| Q-4 | 独立 `tool_events.jsonl` | F-10 | 维持；复用 step_journal 的 append-only / seq 单调 / digest-only / 排他锁，但须显式区分「仅 done 可复用」与「全部可回放」 |
| Q-5 | Stage 14 机械草稿 + Stage 15 复核 | F-4 | 改为**挂载 `experiment_diagnosis.py`** 而非新写草稿器；增「不可识别」deficiency 类；`PaperMode.NEGATIVE_RESULT` 可复用 |
| §4.2 产物 | 新建 `identifiability/*.json` | F-5 | 改为扩展既有产物（`exp_plan.yaml` / `plan_meta.json` / `metric_declaration.json` / claims） |
| §4.2 Stage 10 | 新增实现忠实度门 | F-6、F-7 | 复用 `stage10_preflight` 骨架 + 新增 identifiability 码族；gate 必须在 `gate_registry.py` 注册 |
| M-1 / M-3 | 新写外部断言工具取证规则 | F-8 | 改为复用 / 扩展 `research_evidence.py`，避免两套证据契约 |

## 5. DESIGN 输入包状态

| 输入 | 状态 |
|---|---|
| Stage 09 挂载点 | **已就绪**（§3.1 四出口 + 产物清单 + `_required_any` 缺口） |
| 门禁语义选型 | **已就绪**（§2.1-2.3：FAILED / PAUSED 可用，BLOCKED_APPROVAL 不可用） |
| 校验器骨架 | **已就绪**（§3.4：preflight 14 码 + `PreflightIssue` + 三件套；gate 注册要求） |
| Stage 14 草稿器 | **已就绪**（§3.3：`experiment_diagnosis` 现成） |
| 声明 schema | **草案就绪**（§9 E-D1..E-D3：四类声明字段 / 交叉验证规则 / 来源三分级） |
| 工具可用性与账本 | **部分就绪**（§8：机制可用且已接线、4 源实测；**账本缺失**——`tool_trace` 零消费者） |
| 标定语料与阈值 | **规格就绪**（§12：语料族 / 最小样本 / 标定协议 / 三条外部支撑） |
| 验收基线 | **替代方案就绪**（§13：p346 机制级不可回放原因 + 三条替代基线） |
| 条件名额影响 | **就绪**（§14：三档上限 / 裁剪顺序 / controls 无位 / HITL 旁路 + 处置方案 A） |

## 6. 未决与风险

| ID | 事项 |
|---|---|
| U-1 | `stage10_gates.record_gate` 是否接受非 Stage 10 的 stage_dir（写 `gate_report.json`）未核；若不接受，Stage 09 / 14 的 gate 需另设落盘 |
| U-2 | 与 P-348 Q1（metric gap 降级 warn）的冲突需裁决：不可补救项收紧时是否一并恢复 metric gap 为硬门 |
| U-3 | `plan_meta.json` 无 `declared_by` / 证据锚点 / 时间字段，补件留证需新增并与 `research_evidence` 规则对齐 |
| U-4 | G-A / G-D / G-E / G-F / G-H 未执行；现在开 DESIGN 只能覆盖 §5 的四项「已就绪」输入 |
| U-5 | `repro_manifest.py` / `attempt_ledger.py` 仅核到 docstring 级，`stage_verdict` / `static_gate` / `verified_registry` 核到关键结构级；逐函数细节按需在 DESIGN 阶段补 |

## 7. 非目标

- 不实现任何门禁 / 声明 / 账本；不改运行时、端点、模型、依赖。
- 不直接修改 B-42 已裁决项——只产出修订清单（§4 / §10）。
- 不执行 G-E / G-F / G-H。

## 8. G-A 工具可用性与检索源（E-A1..E-A5）

### 8.1 E-A1 端点能力 probe

**本机不可执行**：实测 `GITHUB_TOKEN` / `OPENAI_API_KEY` / `ANTHROPIC_API_KEY` 均未设置，`RESEARCHCLAW_CONFIG` 为空（只报存在性，未打印任何值）。属 §4 L-3 的「环境不可达」，记录降级链后转部署站执行。

**静态替代结论（消解阻断性）**：强制调用机制**不依赖**端点原生 `tool_calls`。

| 事实 | 证据 |
|---|---|
| `tool_loop.py` 设计前提即「端点不保证 OpenAI-style `tool_calls`，故用文本协议」 | [tool_loop.py L1-10](../../researchclaw/agents/tool_loop.py#L1-L10) |
| 协议 = 模型输出单个围栏 JSON `{"tool": ..., "arguments": {...}}` | 同上 L22-29 |
| `run_tool_loop` 只调 `llm.chat(messages, system=, max_tokens=, strip_thinking=)`，**不传 tools** | 同上 L126-129 |

⇒ E-A1 由「P0 阻断」降为「部署站确认项」：即使端点不支持 `tool_calls`，D-TOOL-1 的 probe 结论也不阻断实施。

### 8.2 E-A2 `LLMClient.chat` 扩展面

`chat()` 签名含 `messages / model / max_tokens / temperature / json_mode / system / strip_thinking / role / stage / attempts / gate / extra_body`，**无 `tools` / `tool_choice`**（[client.py L336-351](../../researchclaw/llm/client.py#L336-L351)）。与 B-35 结论一致，但因 §8.1 的文本协议，**不构成阻断**。`extra_body` 可透传 provider 特定键（L350、L369-375），可用作思考预算控制而非工具调用。

### 8.3 E-A3 检索源实测（2026-12-15，本机）

| 源 | 可用性 | 读数 |
|---|---|---|
| `tool_specs()` | 4 个工具 | `search_arxiv` / `search_openalex` / `lookup_crossref` / `fetch_url` |
| `search_arxiv` | **可用（偶发超时）** | 首测 10 099 ms 超时 1 次；重试 2/2 成功（1 839.7 ms / 152.3 ms，各 2 hits） |
| `search_openalex` | **不稳定** | 3 次中 2 成功（2 756 ms / 1 868 ms，各 3 hits）、1 次超时（10 728 ms） |
| `lookup_crossref` | 可用 | 1 669 ms，1 hit；**`layer` 硬编码 `"T2"`**（[research_tools.py L130](../../researchclaw/agents/research_tools.py#L130)） |
| `fetch_url` | 可用 | 452 ms / 713 ms；但对 arXiv API 端点 `has_entries=false`（HTML 化，不适合作结构化检索） |
| GitHub repo 搜索 | **可用（无 token 亦可）** | 2 148 ms，3 hits（`deepcharles/ruptures` 等） |
| GitHub code 搜索 | 无 token **静默空** | 0 ms，`[]`（[github_client.py L208-213](../../researchclaw/agents/code_searcher/github_client.py#L208-L213)） |
| `GITHUB_TOKEN` | **未设置** | 只读存在性 |

**聚合读数**：10 次外网调用 8 次成功（**80%**），单次超时上限约 10.7 s。

**结论**：判据「至少 1 源可稳定命中」**成立但无单一源 100% 可靠**；必须按源分档 + 换源重试，见 §10 Q-3′。另**纠正一项假设**：无 token 时 GitHub **repo** 搜索仍返回结果，只有 **code** 搜索被跳过——B-35 的「0 repos」归因需限定为 code search。

### 8.4 E-A4 有界循环与降级

| 事实 | 证据 |
|---|---|
| 默认边界 `max_rounds=3 / max_calls=5 / max_tokens=4096`；`collect_research_evidence` 收紧为 `2 / 4 / 2048` | [tool_loop.py L113-115](../../researchclaw/agents/tool_loop.py#L113-L115)；[research_tools.py L264-266](../../researchclaw/agents/research_tools.py#L264-L266) |
| 边界为**结构性**（轮数 / 调用数），非模型自述 | [tool_loop.py L9](../../researchclaw/agents/tool_loop.py#L9) |
| LLM 异常 → `exhausted=True` 并返回已有 calls（不静默） | 同上 L130-132 |
| 调用预算耗尽 → break + `exhausted=True` | 同上 L137-139 |
| 零调用 → `degradations` 记 `model made no tool call` + `fallback: code_search` | [research_tools.py L269-274](../../researchclaw/agents/research_tools.py#L269-L274) |
| **已接线 Stage 10**：`collect_research_evidence` → 合并进 `research_evidence.json` → `validate_evidence` | [_code_generation.py L3171-3202](../../researchclaw/pipeline/stage_impls/_code_generation.py#L3171-L3202)（P-313） |

**纠正 B-35**：`research_tools.run_tool_loop` **不是**「无管线调用者」——Stage 10 在 P-313 已接入。B-35 §6.1 该行应订正。

### 8.5 E-A5 账本落点

| 事实 | 证据 |
|---|---|
| `ToolLoopResult.tool_trace` 产出 `[{name, arguments, ok}]` | [tool_loop.py L55-60](../../researchclaw/agents/tool_loop.py#L55-L60) |
| **全仓零消费者**（仅定义处 1 处命中） | grep `tool_trace\|tool_events` → 1 hit |
| `collect_research_evidence` 只把 `calls` 转 claims，**工具元数据不落盘** | [research_tools.py L268](../../researchclaw/agents/research_tools.py#L268) |
| `step_journal` 已具备 append-only / seq 严格单调 / digest-only / 排他锁 | [step_journal.py L8-16](../../researchclaw/pipeline/step_journal.py#L8-L16) |
| `attempt_ledger` 为轮次账本（最近 20 轮），语义不同 | [attempt_ledger.py L3-15](../../researchclaw/pipeline/attempt_ledger.py#L3-L15) |

⇒ Q-4 的独立 `tool_events.jsonl` **必要且非重复实现**：`tool_trace` 无持久化，`step_journal` 记录的是阶段步骤而非工具调用。

## 9. G-D 声明契约与机械校验器（E-D1..E-D4）

### 9.1 E-D4 校验器骨架（可复用性已确认）

`stage10_preflight.py` 的形态可直接复制：`PreflightIssue(code, detail, file)`（L81）+ `CODES` frozenset 14 稳定码（L47-62）+ `validate_stage10_candidate` 主函数（L182-256）+ 去重 key `(code, detail, file)`（L249-255）+ `introduced_preflight_issues` 前后对比（L259）+ `write_preflight_report`（L282）。

⇒ 新增 `identifiability_*` 码族，复用同一结构、同一去重、同一「引入式」对比，**不新写框架**。

### 9.2 E-D1 声明 schema 草案（四类，均不入运行时）

| 声明 | 文件 | 必填字段 |
|---|---|---|
| 问题 | `identifiability/problem.json` | `falsifiable_statement` / `null_hypothesis` / `min_observable_effect`（数值 + 单位）/ `decision_direction`（枚举：higher_is_support \| lower_is_support） |
| 假设 | `identifiability/hypotheses.jsonl` | 每行 `hypothesis_id` / `if_true_observe`（可观测断言）/ `if_false_observe` / `required_controls`（数组，枚举 positive \| negative \| baseline）/ `required_data_traits` |
| 设计 | `identifiability/design.json` | `controls.{positive,negative}`（各含 `condition_ref` + `expected_direction`）/ `baselines[]`（`condition_ref` + `metric_ref`）/ `ground_truth.{definition,annotator,ambiguity_rule}` / `metric_definition.{name,detection_target(onset\|peak\|level),tolerance,tolerance_unit}` / `power.{seeds,min_effect,snr_assumption}` / `evaluation.{prediction_count_breakdown,detection_lag}` |
| 实现 | `identifiability/implementation.json` | `thresholds[]`（`name` / `value` / `calibration_source` 枚举 calibrated \| literature \| constant_justified）/ `calibration_split.{calibration, evaluation, disjoint(bool)}` / `hyperparams[]`（`name` / `design_value` / `code_value`）/ `claim_implementation[]`（`claim` / `code_ref`（file:line）/ `consistent(bool)`） |

### 9.3 E-D2 交叉验证规则（每条须机械可判）

| 码 | 规则 | 判定来源（确定性） |
|---|---|---|
| `identifiability_control_missing` | `controls.positive` / `controls.negative` 任一缺失 | 声明字段存在性 |
| `identifiability_control_not_in_plan` | `condition_ref` 不在 `exp_plan.yaml` 的条件集 | 读 `exp_plan.yaml`（L718-721 落盘） |
| `identifiability_baseline_not_in_plan` | `baselines[].condition_ref` 不在条件集 | 同上 |
| `identifiability_ground_truth_undefined` | `ground_truth.definition` 为空或 `ambiguity_rule` 为空 | 字段存在性 |
| `identifiability_tolerance_scale_mismatch` | `tolerance` 与声明的最小信号宽度 `min_observable_effect` 之比超出声明阈值 | 两个数值比较（纯算术） |
| `identifiability_threshold_uncalibrated` | `calibration_source == constant_justified` 且无 `justification_ref` | 字段组合 |
| `identifiability_split_overlap` | `calibration_split.disjoint != true` 或两段区间相交 | 区间比较 |
| `identifiability_hyperparam_drift` | `design_value != code_value` | 读 `exp_plan.yaml` + AST 常量 |
| `identifiability_claim_unimplemented` | `claim_implementation[].code_ref` 不存在或 `consistent=false` | `file:line` 可达性（同 verify-anchor 口径） |
| `identifiability_metric_undefined` | `metric_definition.detection_target` 缺失（且 metric 本身存在） | 字段存在性；**metric 本身缺失时只记 WARN**（B-42 §9.1 Q2-C1） |

### 9.4 E-D3 字段来源三分级（防「编造声明」）

| 级 | 含义 | 字段 |
|---|---|---|
| **D 确定性** | 只能从仓内产物 / 代码读，**禁止 LLM 填写** | 条件集（`exp_plan.yaml`）、seed 数、`code_ref`、`code_value`、`metric` 名称、`calibration_split` 的实际索引区间 |
| **L 模型填 + 必交叉验证** | 可由 LLM 起草，但必须有 D 级字段支撑，否则判红 | `falsifiable_statement`、`if_true_observe` / `if_false_observe`、`expected_direction`、`metric_definition.detection_target`、`ground_truth.definition` |
| **X 禁止** | 任何情况下不得由 LLM 声明为「已满足」 | 「对照存在」「基线存在」「split 不相交」「阈值已标定」四项的**结论位**——必须由 D 级计算得出 |

**关键约束**：X 类字段在 schema 中**不设 LLM 可写字段**，只保留校验器计算输出；LLM 只能引用，不能赋值。

## 10. B-42 第二轮修订（Q-3′ / R-1 已裁决，R-2 / R-3 登记）

> **2026-12-15（P-354）**：Q-3′ 与 R-1 已由用户裁决并**就地写入** [B-42 §9.2](../arc-identifiability-gates-and-forced-tooling/RESEARCH.md#92-q-3--r-1--r-3-裁决2026-12-15-第二轮修订p-353-取证后)；下表对应行改为「已裁决」并回指。R-2 保留为订正登记，R-3 为新登记缺陷。

| ID | 原口径 | 实测证据 | 处置 |
|---|---|---|---|
| Q-3′ | 回源率硬 100%；命中 0 即禁止下结论 | §8.3：10 次外网调用 8 次成功（80%），单次超时上限 10.7 s；无单一源 100% 可靠 | **已裁决**：拆 `existence_verified` / `content_verified` 两维；工具层失败不判红不阻塞、断言层编造判红；回源率 100% 只作用于声称 verified 的断言；换源 ≤3 次。否决「收紧 verified 为必须回原文」（会重演 P-348 strand）。详见 B-42 §9.2 |
| R-1 | — | `lookup_crossref` 对期刊 DOI 硬编码 `layer: "T2"`（L130），而 S-4 属 T1 | **已裁决**：按 Crossref `message.type` 推导 layer（journal/proceedings/book-chapter/posted-content → T1；dataset/peer-review/其他 → T2）；三源统一「按对象定级」；须先于 M-2 实施且独立成批（改运行时，不得并入 T3）。详见 B-42 §9.2 |
| R-2 | B-35 §6.1「`research_tools.run_tool_loop` 无管线调用者」 | §8.4：P-313 已接入 Stage 10（`_code_generation.py L3171-3202`） | **待订正**：订正 B-35 该行；「无 token → 0 repos」亦须限定为 **code** 搜索（repo 搜索无 token 可用） |
| R-3 | — | `"verified": bool(item.get("ref"))` 只表示「有 ref」，却被 `_validate_source` 当「已核验」使用（`research_tools.py` L215 + `research_evidence.py` L33-34） | **新登记**：命名与语义漂移，会诱导后续实现误用；在 R-1 批内一并改名或加文档约束 |

## 11. 第二批未决

| ID | 事项 |
|---|---|
| U-6 | E-A1 端点 probe 本机不可执行，需在部署站（B / C）按 §8.1 的静态结论做一次确认即可，不阻塞 |
| U-7 | `search_openalex` 33% 超时率与 `search_arxiv` 偶发超时的**根因**未查（本地网络 / 上游限流 / 无 User-Agent）；Q-3′ 的重试上限取值依赖该分布 |
| U-8 | §9.2 schema 为草案，尚未经独立评审；字段命名与既有 `exp_plan.yaml` / `research_evidence` 的对齐需在 DESIGN 阶段确认 |
| U-9 | ~~`lookup_crossref` 的 `layer` 缺陷（R-1）是否属 B-42 修复范围未定~~ → **已裁决（P-354）**：独立成批、先于 M-2、改运行时不得并入 T3 |
| U-10 | E-D2 的 `tolerance_scale_mismatch` 判据需要「最小信号宽度」的统一定义，当前仅能从声明读取，缺少与数据生成参数的对账 |
| U-11 | E-E2 语料与 E-A5 `tool_events.jsonl` 均**尚未建成**；DESIGN 可开工，但实施前必须先建二者，否则 Q-3 的标定与 M-1 的留证无载体 |
| U-12 | E-F2 的读数重算需 C 站 p346 产物（本地无），本批未执行；E-F3 的三条替代基线需在 DESIGN 阶段择一 |

## 12. G-E 标定语料与断言集（E-E1..E-E3）

### 12.1 E-E1 断言集来源清点

| 来源 | 可用量 | 说明 |
|---|---|---|
| 本仓 spec 文档已登记的外部来源 | 14 条（B-42 §6 的 S-1..S-9 + 本批 S-10..S-15 去重） | 可直接作为「已回源断言」的正例 |
| p34x 产物中的方法学断言 | **未清点**（本地无产物，见 U-12） | 需 C 站取数后补 |
| 可构造的编造断言 | 可枚举（虚构 DOI / 虚构 arXiv ID / 真实 ID 但结论相反 / 无 ID 断言） | 负例来源 |

### 12.2 E-E2 语料规格

复用 `tools/gate_replay/corpus/` 的目录形态（`architecture_spec.json` + `expected.json` + `files/`；现有 6 例全为 Stage 10 域）。

| 语料族 | 覆盖码 | 最小样本 |
|---|---|---|
| `identifiability-control-missing` | 缺阳性 / 缺阴性 / 缺基线（3 变体） | 3 正 + 1 负 |
| `identifiability-control-not-in-plan` | 对照引用的 condition 不在 `plan.conditions` | 1 正 |
| `identifiability-baseline-not-in-plan` | 基线引用的 condition 不在 `plan.conditions` | 1 正 |
| `identifiability-ground-truth-undefined` | `ground_truth.definition` 缺失（只有标注者 / 歧义规则） | 1 正 |
| `identifiability-claim-unimplemented` | `claim_implementation[].code_ref` 不可达或 `consistent=false` | 1 正 |
| `identifiability-metric-target-mismatch` | 检测目标 onset vs peak vs level 错配 | 2 正 + 1 负 |
| `identifiability-threshold-uncalibrated` | 硬编码阈值无标定来源 | 2 正 + 1 负 |
| `identifiability-split-overlap` | 校准段与评估段相交 | 2 正 + 1 负 |
| `identifiability-hyperparam-drift` | 声明值与代码值不一致 | 2 正 + 1 负 |
| `clean` | 全绿基线（防假阳性） | 1 |

**最小合计 20 例**（15 正 + 4 负 + 1 clean）。负例必须存在，否则无法度量误报。

> **P-364 / D-6 扩容**：原规格 16 例（11 正 + 4 负 + 1 clean）中，10 条码只有 6 条有正例；`control_not_in_plan` / `baseline_not_in_plan` / `ground_truth_undefined` / `claim_unimplemented` 四条无正例 ⇒ 「全部命中」不能证明这四条码的实现正确（B-42 DESIGN §10.2 F-3）。已各补 1 正例至 **20 例**，10/10 码有正例，并由 `scripts/identifiability_corpus_check.py` 的 **C-7** 守门（无正例的码报红）。

外部支撑（三条，均为 G-E 的设计依据）：

| 来源 | 支撑点 |
|---|---|
| Morris, White & Crowther 2019（DOI 10.1002/sim.8086） | 模拟研究必须声明 **aims / data-generating mechanisms / methods / estimands / performance measures** 五要素——语料构造按此五要素分层，缺任一即不可评估 |
| van den Burg & Williams 2022（arXiv:2003.06222） | 真实数据基准需 **多人标注** + **多真值评估指标**；单一真值不足以判定算法优劣 ⇒ 语料真值不得单一标注 |
| Hayes & Krippendorff 2007（*Answering the Call for a Standard Reliability Measure for Coding Data*） | Krippendorff's α 适用于任意标注者数、任意测量层级、允许缺失；用作**多标注一致性**判据，α 低于阈值则真值不可用 |

### 12.3 E-E3 标定协议与 kill criteria

| 步 | 内容 |
|---|---|
| 1 | 在 §12.2 语料上跑「回源率 + 引用 ID 存在性」检查，记录漏检（编造未被识别）与误报（真实被判编造） |
| 2 | 用 §12.1 的正/负例分别测，得到混淆矩阵 |
| 3 | **kill criteria**：编造漏检率必须为 **0**；若 >0，阈值退到 1.0（一律强制检索），并重测误报率 |
| 4 | 误报率容忍上限：由 3 次重复测定的上界决定，不得用单次读数 |

## 13. G-F 可复现基线（E-F1..E-F3）

### 13.1 E-F1 机制级解释：为什么 p346 不可回放

| 事实 | 证据 |
|---|---|
| `code_version = <包版本>+sha256(git_commit + 两文件)[:8]` | [step_journal.py L111-139](../../researchclaw/pipeline/step_journal.py#L111-L139) |
| 参与 digest 的文件**只有两个** | `_VERSION_FILES = ("code_agent.py", "stage_impls/_code_generation.py")`（[L51](../../researchclaw/pipeline/step_journal.py#L51)） |
| `git_commit()` 优先 `ARC_DEPLOY_COMMIT`，否则 `git rev-parse HEAD` | [L73-78](../../researchclaw/pipeline/step_journal.py#L73-L78) |
| `git_tree_hash()` 同类（`ARC_DEPLOY_TREE` 或 `HEAD^{tree}`） | [L81-86](../../researchclaw/pipeline/step_journal.py#L81-L86) |
| C 站部署源码 `~/arc-p348-src` **不是 git 仓库** | [B-11 验收登记 L4](../../docs/arc-b11-acceptance-20261215.md#L4) |

**推论（B-41 ② 的机制解释）**：非 git 部署且未设 `ARC_DEPLOY_COMMIT` 时 commit 为空 ⇒ digest 仅由两文件决定 ⇒ **不同代码树 × 相同两文件 × 空 commit ⇒ 相同 `code_version`**。因此「manifest 匹配」不蕴含「产物由当前代码生成」；`git_tree_hash` 在同一场景下同样失效。

### 13.2 E-F2 读数重算

需 C 站 `stage-10/experiment/results.json`（36 runs）与单条件复现脚本。**本地无产物 ⇒ 本批未执行**，按 L-3 记录降级（U-12）。

### 13.3 E-F3 验收基线替代方案

| 方案 | 内容 | 代价 |
|---|---|---|
| **A（推荐）** | 用 `ARC_DEPLOY_ARCHIVE` 部署归档 digest（`repro_manifest` 已支持）作为产物身份锚点 | 需部署时设环境变量并保留归档 |
| B | 把 `_VERSION_FILES` 扩到全包文件清单（或全量 hash manifest） | 改运行时；与 B-41 合并处置 |
| C | **用 §12.2 合成语料做 Stage 09 拦截验收**，不依赖 p346 | 不验证真实产物，但可独立变红 |

外部支撑：Pineau et al. 2020（arXiv:2003.12206，JMLR）ML Reproducibility Checklist 将 **code submission / 超参 / 运行次数**列入口径；ACM Artifact Review and Badging 定义 **Artifacts Available / Evaluated（Functional or Reusable）/ Results Validated（Reproduced or Replicated）**；ACM ESEC/FSE 2020 *Community Expectations for Research Artifacts*（DOI 10.1145/3368089.3409767）实测 **replicability 是 artifact 验收的最重要判据**。

## 14. G-H 条件名额与预算（E-H1..E-H2）

### 14.1 E-H1 名额上限与冲突量化

| 事实 | 证据 |
|---|---|
| `_max_conditions` = **8**（≤3600 s）/ **12**（>3600 s）/ **20**（>7200 s） | [_experiment_design.py L615-619](../../researchclaw/pipeline/stage_impls/_experiment_design.py#L615-L619) |
| 超限**裁剪**：proposed 先保（≤ max−4），剩余一半给 baseline（至少 1）、其余 ablation | 同上 L633-636 |
| 裁剪是**静默 trim + warning**，不失败 | 同上 L626-655 |
| **controls（阳性/阴性对照）无任何预留位** | 同上 L621-655（只处理 baselines / proposed / ablations） |
| `hitl_guidance.md` 存在时，在裁剪**之后**重写整个 plan，**无名额再校验** | 同上 L657-680 |

**冲突量化**：默认预算下 `proposed=4 + baseline=2 + ablation=2 = 8` 已达上限；再加 2 个对照 ⇒ 必然触发裁剪或超限。而裁剪器不认识 controls，若设计里已有对照组，它们会被当作 ablation 一起裁掉且只留 warning。

### 14.2 E-H2 处置方案

| 方案 | 内容 | 评价 |
|---|---|---|
| **A（推荐）** | controls **不占 `_max_conditions` 名额**，但在时间预算上单独计（`n_controls × per_condition_sec` 从 `time_budget_sec` 扣除），且裁剪器把 controls 列入**保护名单** | 语义正确：对照不是「实验条件」而是「设计必需项」；代价是单条件时间被压缩 |
| B | 上调 `_max_conditions` 三档 | 简单，但与「30+ 条件必然超时」的原始意图冲突 |
| C | 对照并入既有 baseline 槽 | **否决**：统计上不等价（阴性对照与基线的预期方向不同） |

外部支撑：Benjamini & Hochberg 1995（*J. R. Stat. Soc. B* 57(1):289-300，DOI 10.1111/j.2517-6161.1995.tb02031.x）——条件数增加会推高多重比较校正强度；Ioannidis 2005（PLoS Med 2(8):e124）——功效下降直接抬高「阳性结果不可信」的概率；Cao et al.（arXiv:2304.02377，*A Budget-Adaptive Allocation Rule for Optimal Computing Budget Allocation*）——预算规模本身改变最优分配策略，故「预算不足时的显式分配规则」是必需而非优化。

**结论**：取 A，并把「对照占用」写入 §9.2 的 `required_controls` 与条件集对账（`identifiability_control_not_in_plan`），同时新增一条裁剪守卫：**controls 不得被 trim**。

## 15. 第三批外部来源汇总

| # | 来源 | Layer | 日期 / 版本 | 用途 |
|---|---|---|---|---|
| S-10 | Pineau et al., *Improving Reproducibility in ML Research (NeurIPS 2019 Reproducibility Program)*, [arXiv:2003.12206](https://arxiv.org/abs/2003.12206) | T1 | 2020-03-27 / v4（2020-12-30），JMLR | G-F：可复现性清单口径 |
| S-11 | ACM, *Artifact Review and Badging*（现行政策） | T1 | 现行 | G-F：Artifacts Available / Evaluated / Results Validated 三级 |
| S-12 | *Community Expectations for Research Artifacts and Evaluation Processes*, ACM ESEC/FSE 2020, DOI 10.1145/3368089.3409767 | T1 | 2020 | G-F：replicability 为 artifact 验收最重要判据 |
| S-13 | Hayes & Krippendorff, *Answering the Call for a Standard Reliability Measure for Coding Data* | T1 | 2007 | G-E：多标注一致性（α）作真值可用性判据 |
| S-14 | Benjamini & Hochberg, *Controlling the False Discovery Rate*, JRSS-B 57(1):289-300, DOI 10.1111/j.2517-6161.1995.tb02031.x | T1 | 1995 | G-H：条件数 → 多重比较 → 功效 |
| S-15 | Cao et al., *A Budget-Adaptive Allocation Rule for Optimal Computing Budget Allocation*, [arXiv:2304.02377](https://arxiv.org/abs/2304.02377) | T1 | 2023-04-05 / v4（2025-04-11） | G-H：预算规模改变最优分配策略 |

S-10 经 arXiv abs 页回源（v4 2020-12-30，JMLR 在刊）；S-11/S-12/S-14 经出版方或二次引用回源确认 DOI/卷期；S-13 经 Penn 官方 PDF 回源；S-15 经 arXiv API 回源。**无记忆引用**。

---
id: arc-stage10-config-contract-and-probe-config-RESEARCH
type: design
version: 1.1
status: verified
date: 2026-12-19
depends: [arc-stage10-entry-completion-repair-IMPLEMENTATION, arc-stage10-entry-completion-repair-CHECKLIST, arc-stage10-entry-completion-repair-RESEARCH, arc-stage10-contract-guards-CHECKLIST]
upstream: arc-stage10-entry-completion-repair-CHECKLIST
---

# 调研：Stage 10 配置字段跨文件契约、探针配置发现与 exec-fix 失败收敛——C-18 现场失败链根因与机制缺口

> **Feature**: arc-stage10-config-contract-and-probe-config（P-396 立项批，T3 / Layer-0；S1 缺陷型；零生产代码 / 零门禁；后续 T1 小范围机制更新）
> **创建日期**: 2026-12-19
> **状态**: verified（Step 1-2 调研完成；机制设计草案见 [DESIGN.md](./DESIGN.md)）
> **Spec 步骤**: Step 1-2（实施留后续 T1 批）
> **上游**: [P-395 CHECKLIST §8 C-18 现场复验](../arc-stage10-entry-completion-repair/CHECKLIST.md#8-c-18-现场复验记录2026-12-19)

---

## 1. 调研目标

**核心问题**：

1. 在 P-395 部署后的 C 站现场复验（`p395-onsite-stage10`，后续批 C-18）中，P-395 S-2 已在现场生效并接受 `models.py` 单文件定向修复，但 Stage 10 最终以 `exit_class=probe_contract` 失败于 `data_entry: get_dataset: AttributeError: '_ProbeConfig' object has no attribute 'seed'`。**这条新失败链的直接根因、放大器和责任层分别是什么？**
2. 为什么既有机制（P-317/P-342/P-262/P-342/P-384/P-386/P-387/P-388/P-389/P-391/P-393/P-395）没有覆盖以下三个环节：
   - Phase 4 Review 第 1 轮将原本兼容 `ExperimentConfig` 的 `data.py`（7089B）改写为引用 `n_points`/`cal_fraction`/`changepoint_tolerance` 的版本（4985B），late-rewrite 守卫仅检查语法/入口/声明符号而放行；
   - Review 后 revalidation 的 sandbox 已报 `AttributeError: 'ExperimentConfig' object has no attribute 'n_points'`，但 exec-fix 修复候选连续被拒、循环耗尽后 CodeAgent 仍返回 `best_score=1.00`，未回滚到 Review 前已运行通过的版本；
   - integration probe 的 `_find_config()` 只查找 `Config`，而 blueprint/生成 `config.py` 声明的是 `ExperimentConfig`，导致 `_ProbeConfig(None)` 仅带 `REDUCED` 属性，最终把真实的 `n_points` 字段缺失掩盖成 `_ProbeConfig` 缺 `seed`。
3. 面向后续 T1 小范围机制更新，最小的可独立回退机制单元、接口、回退开关和与 P-262/P-375/P-384/P-386/P-387/P-388/P-389/P-391/P-393/P-395 的兼容边界是什么？哪些只能靠局部补丁，哪些必须机制更新？

## 2. 调研方法

### 2.1 使用的工具

| 工具 | 用途 | 查询 / 对象 |
|------|------|------------|
| 仓内 Read / Grep / Python | 审计 Review late-write 守卫、`contract_delta_problems`、`file_contract_violations`、`_exec_fix_loop`、CodeAgent score 路径、`_find_config`/`_ProbeConfig`、probe repair 预验与 S-1/S-2 接线（E1） | [code_agent.py](../../researchclaw/pipeline/code_agent.py)、[codegen_evidence.py](../../researchclaw/pipeline/codegen_evidence.py)、[integration_probe.py](../../researchclaw/pipeline/integration_probe.py)、[_code_generation.py](../../researchclaw/pipeline/stage_impls/_code_generation.py) |
| C 站只读取证（ssh + 只读拷贝） | 读取 `p395-onsite-stage10` 的 `stage-10/` 产物、日志、生成代码、`agent_runs/attempt_001..004`、蓝图、`repair_trace.jsonl` 与 guard JSON（E1）；只读，不修改原 run | `stage_verdict.json`、`integration_probe.json`、`probe_report.json`、`repair_trace.jsonl`、`late_write_guard.json`/`late_rewrite_guard.json`、`agent_runs/attempt_001..004/{config,data}.py`、`architecture_spec.yaml`、`p395-stage10.log` |
| 外部锚点（复用，不新增检索） | 复用 P-394 RESEARCH §3.2 已核验的 S-4（SWE-agent）、S-7（Self-Debugging）、S-8（CRITIC）、S-11（bug taxonomy）、S-12（LlmFix）作为设计取舍旁证 | [P-394 RESEARCH §3.2](../arc-stage10-entry-completion-repair/RESEARCH.md#32-外部案例锚点) |

> 说明：C 站地址在文档中记作 `<C-STATION-HOST>`，不落私网 IP；本批只读取 C 站产物，未修改原 run 目录。

### 2.2 调研范围

- **时间范围**: 2026-12-19 的 C-18 现场产物（部署 `origin/main` commit `acf9000`，含 P-395）与当前 `origin/main` 代码基线
- **领域**: Stage 10 Phase 4 Review 迟到重写守卫、config 类字段与跨文件属性读取契约、exec-fix 运行结果与回滚/score 语义、integration probe 配置发现与 `_ProbeConfig`、probe repair 预验
- **排除**: 模型质量/监测算法正确性；Stage 11–15；不改 P-395 S-1/S-2 设计结论；不改退出码/门禁/CI/配置结构/第三方依赖

### 2.3 调研档位（S0 / S1 / S2）

- **档位**: **S1 缺陷型**（根因由 C-18 现场 E1 产物与当前源码直接确定）
- **最小来源**: 内部 E1 ≥2 条；**实际**: C-18 现场只读证据（日志、`stage_verdict.json`、`integration_probe.json`、`probe_report.json`、`repair_trace.jsonl`、`late_write_guard.json`、`late_rewrite_guard.json`、`agent_runs/attempt_001..004` 生成 `data.py`/`config.py`、`architecture_spec.yaml`）＋本仓源码/既有单测锚点
- **豁免说明**: 本批为 S1 缺陷型，根因由本机与 C 站 E1 读数闭合；不新增外部检索。§3.2 仅复用 P-394 已核验的 5 条外部设计锚点作为取舍旁证，不把外部锚点当作 C-18 根因证据。

### 2.4 降级链

| 目标通道 | 实际走到 | 结果 |
|---------|---------|------|
| C 站现场（ssh 只读） | 读取 `p395-onsite-stage10/stage-10` 产物、日志与 `agent_runs` 快照 | 命中（见 §3.1）；原 run 未改 |
| 本仓（Read/Grep） | 核对 Review 守卫、`contract_delta_problems`、`_exec_fix_loop`、score、`_find_config`/`_ProbeConfig`、probe repair 预验及 P-395 S-1/S-2 接线 | 全部命中（见 §3.1.3） |
| 外部锚点（复用） | 读取 P-394 RESEARCH §3.2/§5.1 已核验条目 | 命中（复用 5 条，未新增检索） |

### 2.5 标准工具复用检查（立项前置）

| 问题域 | 候选标准工具 | 接入成本 | 许可 / 离线约束 | 判定 |
|--------|-------------|---------|----------------|------|
| 探针配置类发现 | 现有 `_find_config`/`_ProbeConfig`（[integration_probe.py](../../researchclaw/pipeline/integration_probe.py)，P-244/P-321） | 低 | 仓内已有、stdlib | **复用并扩展**：只扩展配置类发现与真实 base 保留，不重写 `_ProbeConfig` 契约 |
| 配置属性静态契约 | Python stdlib `ast`（仓内 `codegen_evidence.py` 已大量使用） | 低 | 标准库、可离线 | **自研窄规则**：只检查 `config/cfg/...` 属性读取 vs config 类字段；不引入 pylint/pyright 等新依赖 |
| Review 迟到重写守卫 | 现有 `_guard_rewrites`/`_merge_late_write`/`contract_delta_problems`（P-317/P-342） | 低 | 仓内已有 | **复用并新增一类回归问题**，不改既有语法/入口/符号问题文案 |
| exec-fix 结果与回滚 | 现有 `_exec_fix_loop`/`_run_in_sandbox`/`SolutionNode`（[code_agent.py](../../researchclaw/pipeline/code_agent.py)） | 低 | 仓内已有 | **复用** sandbox 结果与 Review 前快照；不引入新执行器 |
| probe repair 预验 | 现有 `_preflight_probe_candidate`/P-384 事务 | 零 | 仓内已有 | **保持不变**；本批不把预验 `no_progress` 改为自动重试（列为后续观察） |

## 3. 调研发现

### 3.1 C-18 现场失败链与内部 E1 证据

#### 3.1.1 `p395-onsite-stage10` 关键读数（只读）

> 现场：`<C-STATION-HOST>`，部署树 `~/arc-p395-src`（`origin/main` commit `acf9000`，无 `.git` 的 `git archive` 包），run `~/arc-runs/p395-onsite-stage10`，日志 `p395-stage10.log`（2026-12-19 14:33:15–16:40:52 CST，7657.4 s / 51,859,701 tokens）。基线对比：`p393-onsite-stage10` 5989.8 s 失败于 `entry_contract/hard_contract`；`p395-onsite-stage10` 已越过 `entry_contract` 并进入 probe。

| 项 | 现场读数 |
|---|---|
| Stage 10 结果 | `status=failed`, `exit_class=probe_contract`, `elapsed_sec=7657.4`, `tokens=51,859,701`, `decision=proceed` |
| 最终错误 | `probe`: `data_entry: get_dataset: AttributeError: '_ProbeConfig' object has no attribute 'seed'` |
| Gates | `alignment=pass`, `metric_scan=pass`, `smoke=pass`, `probe=fail`；`probe_report.json` anchors `stage-10/integration_probe.json` |
| P-395 S-1 | `codegen_diag.json` 无 `entry_completeness` 键；生成 `data.py` 的 `get_dataset` 有 `return`，未命中 S-1 |
| P-395 S-2 | `repair_trace.jsonl` 有 `phase="deep_repair_targeted"`, `file="models.py"`, `round=1`, `max_attempts=2`, `reason="project_repair_truncated"`, `accepted=["models.py"]`, `truncated=false`、`usage.completion_tokens=12701`；日志 `targeted single-file repair accepted models.py` |
| Blueprint / config | `architecture_spec.yaml` 声明 `config.py` 类名 `ExperimentConfig`，字段为 `T`、`feature_dim`、`calibration_start/end`、`true_changepoints` 等；生成 `config.py` 同名 `ExperimentConfig` |
| Probe repair | 日志 `Stage 10: probe repair round 1/3 for data.py` / `probe repair for data.py replaced get_dataset only`；预验 `no_progress`（`failed_before=["data_entry"]`、`failed_after=["dataset_shape"]`、`AssertionError: X must be 2-D, got shape ()`），未写盘 |

#### 3.1.2 现场时间线（E1）

| 时间（CST）/ 产物 | 事件 / 读数 | 关键事实 |
|---|---|---|
| 14:33:15 → 15:35:11 | Phase 1 蓝图 + Phase 2 逐文件生成 | `phase1_sec=2103.413`，`phase2_sec=1583.253`；`architecture_spec.yaml` 声明 7 文件；生成 `config.py` 定义 `@dataclass ExperimentConfig`，无 `Config` 别名 |
| 生成后快照（`agent_runs/attempt_001`） | 初始 `data.py` 为 7089B 兼容版本 | 使用 `getattr(config, "T", 512)`、`getattr(config, "feature_dim", 8)`、`getattr(config, "calibration_end", 200)`；与 blueprint/config 一致；15:40:24 `Exec-fix iter 0: code runs OK` |
| 15:41:32 → 15:45:47 | Review round 1 | `Review round 1: verdict=REVISE, score=4, critical_issues=6`；15:45:47 `Late rewrite rejected: main.py (symbol_regression), models.py (syntax_regression)`，**未拒绝 `data.py`**；`agent_runs/attempt_002` 起 `data.py` 变为 4985B 错误版本 |
| 错误 `data.py` 内容 | 字段契约漂移 | 4985B 版本使用 `T = int(config.n_points)`、`config.cal_fraction`、`config.changepoint_tolerance`；blueprint 与 `ExperimentConfig` 均无这些字段 |
| 15:47:10 → 15:51:46 | Review round 2 + revalidation | `Late rewrite rejected: data.py (syntax_regression/symbol_regression)`（`bytes_before=4985, bytes_after=3766`）、`main.py (symbol_regression)`；15:51:46 `Review changed files — revalidating` |
| 15:55:44 → 16:18:06 | Review 后 exec-fix | 15:55:44 `Exec-fix iter 0: crashed`；`Targeted repair: data.py:35 — AttributeError: 'ExperimentConfig' object has no attribute 'n_points'`；16:03:58/16:09:47/16:18:06 候选均被 `late_write_guard.json` 拒绝（`data.py` 语法错误且符号丢失，`main.py` 缺 `__main__`/`METRIC_DEF` 且符号丢失）；16:18:06 `CodeAgent.generate() done in 6262.2s — 33 LLM calls, 4 sandbox runs`，紧接着 `CodeAgent: 33 LLM calls, 4 sandbox runs, score=1.00` |
| 16:24:10 → 16:37:00 | Deep quality / 项目级 repair / P-395 S-2 | `2 critical code issues found — triggering repair cycle`；16:33:39 `project_repair` 响应截断（`finish_reason=length`, `response_chars=61159`）→ P-375 整回复拒绝；16:37:00 `deep_repair_targeted` 接受 `models.py`；`score=1.00` 在受损 `data.py` 仍存在时进入 probe |
| 16:37:09 → 16:40:52 | Integration probe + probe repair | `_find_config()` 找不到 `ExperimentConfig`（只查 `Config`）→ `_ProbeConfig(None)` 仅含 `REDUCED` → `data_entry` 抛 `_ProbeConfig` 无 `seed`；16:37:14 probe repair round 1/3 仅替换 `get_dataset`；16:40:52 预验 `dataset_shape` 失败（`X must be 2-D, got shape ()`）以 `no_progress` 拒绝回滚；最终 `integration probe failed: data_entry ...`，`stage_verdict` `probe_contract` |

#### 3.1.3 代码缺口审计（本仓当前基线 E1）

| 缺口 | 事实与锚点 | 对 C-18 失败链的作用 |
|---|---|---|
| **G-1 Review/迟到重写守卫只做语法/入口/声明符号静态检查，缺跨文件 config 字段契约** | [code_agent.py L3821-L3889](../../researchclaw/pipeline/code_agent.py#L3821-L3889) `_guard_rewrites`、[L3949-L4018](../../researchclaw/pipeline/code_agent.py#L3949-L4018) `_merge_late_write`、[codegen_evidence.py L1394-L1439](../../researchclaw/pipeline/codegen_evidence.py#L1394-L1439) `contract_delta_problems`、[L433-L449](../../researchclaw/pipeline/codegen_evidence.py#L433-L449) `file_contract_violations` 仅验证语法、entrypoint、blueprint 声明符号；不解析 `config.<attr>` 读取与 `config.py` 类字段的对应关系 | 4985B 的 `data.py` 语法完整、四个声明符号齐全，被 Review 第 1 轮接受；错误字段直到运行期 sandbox 才暴露 |
| **G-2 exec-fix 失败后未回滚到 Review 前已运行通过的快照，且 sequential `score` 仍为 1.0** | [code_agent.py L5133-L5150](../../researchclaw/pipeline/code_agent.py#L5133-L5150) `_exec_fix_loop` 只返回 `files`，不返回/不保留沙箱 `returncode` 结果；[L936-L938](../../researchclaw/pipeline/code_agent.py#L936-L938) sequential 分支硬编码 `runs_ok=True, score=1.0`；[L1020-L1028](../../researchclaw/pipeline/code_agent.py#L1020-L1028) Review 后 revalidation 仍以 `1.0 if best.files else 0.0` 置分；Review 前 `attempt_001` 已通过 sandbox（15:40:24），但无快照回退路径 | 15:55:44 已明确 sandbox 崩溃，exec-fix 4 次迭代未修复仍保留 4985B 损坏 `data.py` 并以 `score=1.00` 继续；Review 引入的语义回归没有确定性回退 |
| **G-3 `_find_config` 只识别 `Config`，不识别 blueprint 声明的 `ExperimentConfig`** | [integration_probe.py L811-L821](../../researchclaw/pipeline/integration_probe.py#L811-L821) `_find_config()` 仅 `getattr(module, "Config", None)`；生成 `config.py` 按 blueprint 声明定义 `ExperimentConfig`；`_find_config(modules)` 返回 `None` | `_ProbeConfig(None)` 无法复制真实配置字段；探针报错从真实 `n_points` 缺失变成 `_ProbeConfig` 缺 `seed` |
| **G-4 `_ProbeConfig(None)` 只注入 `REDUCED`，缺 `seed` 等常用配置字段** | [integration_probe.py L686-L694](../../researchclaw/pipeline/integration_probe.py#L686-L694) `REDUCED` 仅 7 个属性（`model_epochs/num_samples/seq_len/window_len/kl_mc_samples/adjoint_mc_samples/batch_size`）；[L824-L838](../../researchclaw/pipeline/integration_probe.py#L824-L838) `_ProbeConfig` 在 `base=None` 时只设 `REDUCED`；[L1531](../../researchclaw/pipeline/integration_probe.py#L1531) `config = _ProbeConfig(_find_config(modules))` | 探针在 `get_dataset(config)` 第一行 `config.seed` 立刻失败，掩盖真实配置类/字段契约问题；错误信息误导 probe repair 只围绕 `seed` 修 `get_dataset` |
| **G-5 probe repair 围绕被掩盖症状修复，候选只通过 `get_dataset` 但产出非法形状；预验拒绝后只跑 1 轮** | [_code_generation.py L5500-L5739](../../researchclaw/pipeline/stage_impls/_code_generation.py#L5500-L5739)：round 1/3 `_probe_symbol_repair` 替换 `get_dataset`；预验 `no_progress`（`dataset_shape: X must be 2-D, got shape ()`）；`_probe_retryable_rejections` 未增加，`if not _probe_repaired` 分支直接 `break`（L5721-L5731） | 预验回滚本身正确（保护 `exp_dir`），但因错误上下文失真与无预验重试，错失在 3 轮预算内修正 `data.py` 的机会；属次生放大器 |
| **G-6 P-395 S-1 未触发是判据范围正确** | [code_agent.py L3168-L3295](../../researchclaw/pipeline/code_agent.py#L3168-L3295) `ENTRY_COMPLETENESS_GUARD_ENABLED` 复用 P-262 `check_entry_completeness` 只检查 data entry 是否有 `return`；最终 `data.py` 的 `get_dataset` 有 `return` | S-1 不覆盖属性字段语义错误；本失败链不属于 P-394/P-395 S-1 回归 |
| **G-7 P-395 S-2 现场按设计生效** | 16:33:39 项目级 repair 截断被 P-375 拒绝；16:37:00 `deep_repair_targeted` 接受 `models.py`（`round=1`, `max_attempts=2`, `reason=project_repair_truncated`, `accepted=["models.py"]`） | 正向证据：P-395 S-2 无需回退；它只处理 deep quality issue 文件，无法修复当时未被静态发现的 `data.py` 配置字段问题 |
| **G-8 Review 重写可引入 blueprint/配置类未声明字段，缺少“配置类字段→消费者属性”静态契约** | `architecture_spec.yaml` 的 `config.py` 字段列表仅 `T/feature_dim/...`；错误 `data.py` 使用 `n_points/cal_fraction/changepoint_tolerance`；`file_contract_violations`/`check_symbol_contract` 不检查属性名（仅声明函数/类/签名） | 允许模型在 Review/修复重写中幻觉字段；与 G-1/G-2 共同构成上游根因 |

### 3.2 外部锚点复用与边界

> 本批为 S1 缺陷型，不新增外部检索；以下锚点均复用 [P-394 RESEARCH §3.2](../arc-stage10-entry-completion-repair/RESEARCH.md#32-外部案例锚点) 中已核验条目，仅用于支撑设计取舍和排除替代方案，不替代 §3.1 的 C-18 内部 E1 根因证据。

| 编号 | 来源（P-394 已核验） | 关键事实 | 对本设计的映射与边界 |
|---|---|---|---|
| S-4 | [SWE-agent arXiv:2405.15793](https://arxiv.org/abs/2405.15793) | 编辑器集成 linter 反馈，无效编辑被丢弃并提示重试 | 支持 S-1/S-2 用确定性契约检查拒绝候选并保留旧文件；边界：本仓是批量生成后的静态/运行反馈，不引入代理循环 |
| S-7 | [Self-Debugging arXiv:2304.05128](https://arxiv.org/abs/2304.05128) | 具体执行错误反馈提升修复效果 | 支持 S-1 让探针暴露真实配置错误（而不是 `_ProbeConfig` 假错误），从而给修复正确信号 |
| S-8 | [CRITIC arXiv:2305.11738](https://arxiv.org/abs/2305.11738) | 外部工具验证后再修正；无外部反馈自我修正收益有限 | 支持在 Review 迟到重写入前增加确定性 config 字段守卫，而非只改提示词 |
| S-11 | [What's Wrong with Your Code arXiv:2407.06153](https://arxiv.org/abs/2407.06153) | 语法通过≠运行时/功能正确，运行时 bug 常见 | 支持在静态守卫之外保留 sandbox/probe；对应 S-2 拦截跨文件 config 字段错误、S-3 用运行结果回滚 |
| S-12 | [LlmFix arXiv:2409.00676](https://arxiv.org/abs/2409.00676) | 规则静态修复只适合窄而确定的错误类 | 支持 S-2 只检查可静态枚举的配置类字段，不做泛化 AST 自动改写；同时提示不要用“给 `REDUCED` 补默认字段”掩盖错误 |

### 3.3 空白点总结

1. **配置字段跨文件契约空白**：Review/修复迟到重写只被语法/入口/声明符号守卫；没有把 `config.py` 配置类的字段与 `data.py` 等消费者的 `config.<attr>` 读取做静态对照，导致错误字段改写通过。
2. **故障收敛空白**：Review 前的可运行快照没有保存，exec-fix 失败后既不回滚也不反映到 `runs_ok`/`score`，使已知运行崩溃的项目继续流向 probe；错误上下文失真后 probe repair 难以一次修对。
3. **探针配置发现空白**：`_find_config` 只认 `Config`，不认 blueprint 常见命名 `ExperimentConfig`；发现失败时 `_ProbeConfig(None)` 只注入极简 `REDUCED`，既掩盖真实错误，也把修复引向错误方向。

## 4. 综合分析

### 4.1 从现象到根因

C-18 失败链可分解为四段：

1. **上游根因（Review 语义回归）**：初始 `data.py`（`attempt_001`, 7089B）使用 `getattr(config, "T", ...)` 等字段与 `ExperimentConfig` 兼容并通过首次 sandbox；Review round 1 重写多文件时，`main.py`/`models.py` 被 `_guard_rewrites` 拒绝，但 `data.py` 因语法合法且声明符号完整被接受；该版本改用 blueprint 与 `ExperimentConfig` 均未定义的 `n_points`/`cal_fraction`/`changepoint_tolerance`。
2. **静态守卫盲区（G-1/G-8）**：`_guard_rewrites`/`_merge_late_write`/`contract_delta_problems`/`file_contract_violations` 只检查语法、entrypoint、blueprint 声明符号（类/函数/签名）；既不检查配置类字段，也不检查跨文件属性读取，因而放行错误 `data.py`。
3. **修复与收敛放大器（G-2）**：Review 后 revalidation 的 sandbox 在 `data.py:35` 明确报 `AttributeError: 'ExperimentConfig' object has no attribute 'n_points'`；但 targeted/全文件修复候选连续语法/符号回退被拒，exec-fix 循环耗尽后仍保留 4985B 损坏 `data.py`；同时 sequential `SolutionNode` 硬编码 `runs_ok=True, score=1.0`，Review 后分数重置仍为 `1.0 if best.files`。Review 前已有的可运行快照未被保存/回滚。
4. **探针侧掩盖（G-3/G-4/G-5）**：`_find_config` 仅查 `Config`，找不到 blueprint 声明的 `ExperimentConfig`；`_ProbeConfig(None)` 只注入 `REDUCED`，连 `seed` 都没有，导致 probe 报出 `_ProbeConfig` 缺 `seed` 的二级假错误。probe repair round 1 根据错误替换 `get_dataset`，候选预验 `dataset_shape` 失败（`X must be 2-D, got shape ()`）并以 `no_progress` 回滚；由于预验拒绝未计入可重试拒绝，循环直接结束，最终以 `probe_contract` 失败。

**根因判定**：最终失败不是 P-395 S-1/S-2 回归，而是三层机制缺口叠加——(A) Review 迟到重写缺少 config 字段跨文件契约守卫；(B) exec-fix 失败后缺少 Review 前可运行快照回滚与 `score/runs_ok` 收敛；(C) probe 配置类发现与 `_ProbeConfig` 构造未适配 `ExperimentConfig` 命名，掩盖真实配置错误。仅在 `_find_config` 里加一个 `ExperimentConfig` 分支是必要但不充分的局部补丁：它会把错误从缺 `seed` 改为真实缺失字段 `n_points`（错误类型仍是探针包装 `_ProbeConfig`，因为访问的是包装实例），但仍无法阻止错误 Review 改写或 `score=1.0` 带病进入 probe，也无法保证后续不复发。

### 4.2 备选方案对比

| 方案 | 覆盖度 | 代价/风险 | 判定 |
|---|---|---|---|
| **仅修改 `_find_config` 识别 `*Config`** | 只让 probe 从缺 `seed` 改为暴露真实缺失字段 `n_points`（错误类型仍为 `_ProbeConfig` 包装实例），不阻止错误 Review 改写，不解决 exec-fix 失败后的回滚与 score=1.0 | 低；但上游根因仍存在，可能每次靠 probe 暴露再修复；若错误字段导致 probe repair 仍失败，仍阻塞 | **必要但不充分**；纳入 S-1，不作为唯一方案 |
| **给 `REDUCED` 补 `seed`/`T`/`feature_dim` 等通用字段** | 可能让探针继续运行 | 继续掩盖配置类/字段发现失败，甚至把错误字段问题推迟到更深步骤；属于治标掩盖 | **拒绝** |
| **仅改提示词要求 Review 保留 config 字段** | 提示词无约束力；外部 S-8/S-11 表明无确定性验证的自我修正不可靠 | 不增加静态检查；错误仍可通过 | **不足**；不能单独采用 |
| **自动 AST 改写 `config.n_points`→`config.T` 等** | 可机械改写部分名称 | 字段语义/缩放关系不保证等价；伪造语义；违反不自动改写生成代码语义边界 | **拒绝** |
| **Review 后 exec-fix 失败时无条件整项目回滚到 Review 前** | 能保留初始可运行版本 | 若 Review 同时修复了真实问题，整项目回滚会丢失有效修复；若初始也不可运行无快照可用；需限定为“Review 前已知运行通过 + Review 后重验仍失败”的回滚并记录诊断 | **采用为 S-3**（有快照、有开关、有 diag） |
| **三单元机制更新（本批建议）**：S-1 探针配置发现；S-2 config 字段跨文件回归守卫；S-3 Review 后 exec-fix 失败回滚与 score 收敛 | 覆盖整条失败链的三段机制缺口；各自独立常量可回退；保持既有门禁与 probe/事务语义 | 需新增配置字段 AST helper、配置类发现逻辑和 Review 快照跟踪；T1 实施可控 | **采用**（后续 T1 小范围实施） |
| **把 probe 预验 `no_progress` 也自动重试到 3 轮** | 可能给模型第二次机会 | 与本次根因无直接因果关系；可能放大错误猜测与调用成本；现有 P-384 语义明确 | **不在本批**；列为后续观察，不改变 P-384 行为 |

### 4.3 对设计的输入

- **S-1** 必须让 probe 在 `config.py` 类名为 `ExperimentConfig`/`SettingsConfig` 等合法命名时找到真实配置实例，并保留其字段后再叠加 `REDUCED`；不得用补充默认字段掩盖配置发现失败；回退开关恢复旧行为。
- **S-2** 必须在迟到重写（Review/targeted repair/exec-fix/探针候选）接受前检测新引入的 `config.<attr>` 未知字段访问，拒绝该文件并保留旧版本；只做保守的 AST 静态检查（可静态枚举配置类字段时启用），不自动改写代码，不误伤 `getattr(config, ...)` 或动态配置类；记录可定位的 trace/reason。
- **S-3** 必须保存 Review 前 sandbox 已运行通过的文件快照；Review 后 revalidation 仍 sandbox 失败且开关开启时恢复该快照并记录 `codegen_diag["review_rollback"]`；同时让 `SolutionNode.runs_ok`/`score` 反映最新 sandbox 结果（无 sandbox 时保持 legacy 行为）；不新增异常/退出类，终局由 probe/gates 判断。
- 三个单元各自独立开关且互不耦合；T1 实施时新增红→绿测试并保留既有 P-262/P-375/P-384/P-386/P-387/P-388/P-389/P-391/P-393/P-395 回归。

## 5. 幻觉抑制审查

### 5.1 内部 E1 证据核验表

| 声明 / 事实 | 证据 |
|---|---|
| `p395-onsite-stage10` 7657.4 s、`exit_class=probe_contract`、失败于 `_ProbeConfig` 缺 `seed` | C 站 `stage-10/stage_verdict.json`、`integration_probe.json`、`probe_report.json`、`p395-stage10.log`、`attempts/stage-10/attempt-1.json` |
| 初始 `data.py`（`attempt_001`, 7089B）与 `ExperimentConfig` 兼容，Review 后被替换为 4985B 错误版本 | C 站 `agent_runs/attempt_001/data.py` 与 `attempt_002..004/data.py` 对比；`late_write_guard.json` 仅记录 `exec_fix` 阶段拒绝，`late_rewrite_guard.json` 拒绝列表见 Round 2；`attempt_001` 对应 15:40:24 `Exec-fix iter 0: code runs OK` |
| `ExperimentConfig` 未定义 `n_points`/`cal_fraction`/`changepoint_tolerance` | C 站 `stage-10/experiment/config.py` 字段与 `architecture_spec.yaml` 的 `config.py` 声明；15:55:44 日志 `AttributeError: 'ExperimentConfig' object has no attribute 'n_points'` |
| `_find_config` 只查 `Config`，`_ProbeConfig(None)` 只有 `REDUCED` | 本仓 [integration_probe.py L811-L838](../../researchclaw/pipeline/integration_probe.py#L811-L821)、L686-L694、L1531；C 站生成 `config.py` 类名 `ExperimentConfig` |
| Review/迟到重写守卫只检查语法、entrypoint、声明符号 | 本仓 [code_agent.py L3821-L3889](../../researchclaw/pipeline/code_agent.py#L3821-L3889)、[L3949-L4018](../../researchclaw/pipeline/code_agent.py#L3949-L4018)、[codegen_evidence.py L1394-L1439](../../researchclaw/pipeline/codegen_evidence.py#L1394-L1439) |
| exec-fix 失败后仍 `score=1.00` | C 站日志 16:18:06 `CodeAgent.generate() done ...` / `score=1.00`；本仓 [code_agent.py L936-L938](../../researchclaw/pipeline/code_agent.py#L936-L938)、[L1020-L1028](../../researchclaw/pipeline/code_agent.py#L1020-L1028)、[L5133-L5150](../../researchclaw/pipeline/code_agent.py#L5133-L5150) |
| probe repair 替换 `get_dataset` 候选被预验 `no_progress` 拒绝回滚、只跑 1 轮 | C 站 `repair_trace.jsonl` `probe_candidate_preflight` 行（`verdict=no_progress`, `regressions=[]`, `steps_before`, `steps_after`, `failed_after=["dataset_shape"]`, `error="AssertionError: X must be 2-D, got shape ()"`）；日志 16:37:14–16:40:52；本仓 [_code_generation.py L5500-L5739](../../researchclaw/pipeline/stage_impls/_code_generation.py#L5500-L5739) |
| P-395 S-2 现场生效、S-1 未触发 | C 站 `repair_trace.jsonl` `deep_repair_targeted` 行 `accepted=["models.py"]`、日志 16:37:00；`codegen_diag.json` 无 `entry_completeness` |

### 5.2 技术声明核验

| 声明 | 证据 |
|---|---|
| C-18 是 P-395 后的新失败链而非 P-395 回归 | 现场 S-2 trace 接受 `models.py`；S-1 判据只查 `return` 且 `data.py` 有 `return`；错误由 Review 第 1 轮改写 `data.py` 与 probe 配置发现导致（§3.1.2） |
| Review 第 1 轮接受了错误 `data.py`，第 2 轮才拒绝后续错误改写 | `late_rewrite_guard.json` 仅记录第 2 轮 `data.py`（`bytes_before=4985`）和 `main.py` 拒绝；`attempt_001` 7089B 与 `attempt_002` 4985B 对比；日志 15:45:47 只列 `main.py models.py` 被拒 |
| exec-fix 已定位根因但未能修复并继续 `score=1.00` | 日志 15:55:44 `Targeted repair: data.py:35 — AttributeError: 'ExperimentConfig' object has no attribute 'n_points'`；16:03–16:18 候选均被 `late_write_guard.json` 拒绝；16:18:06 `score=1.00` |
| 最终错误由 `_find_config`/`_ProbeConfig` 链路产生 | 本仓 `_find_config` 只查 `Config`；C 站 `config.py` 类名 `ExperimentConfig`；`integration_probe.json` error 为 `_ProbeConfig` 缺 `seed` |
| 外部锚点仅复用 P-394 已核验来源 | 本批未新增 WebSearch/WebFetch；§3.2 每条链接与事实均来自 P-394 RESEARCH §3.2/§5.1 |

### 5.3 局限与待修正项

- 本批是 T3 立项（零代码）；S-1/S-2/S-3 的接口、白名单/字段枚举规则和测试夹具需在 T1 结合具体 fake-LLM 与 sandbox 夹具校准。
- C-18 只观察到一次 Review 语义回归/探针配置发现失败；S-1 现场未触发，不能以本批宣称 S-1 覆盖或未覆盖其他形态，只确认其判据范围。
- C-18 的 `probe repair` 候选代码未落盘到独立文件（仅 trace 摘要/日志），无法完整审阅候选 `get_dataset` 为何返回标量 `X`；该诊断缺口不改变 S-1/S-2/S-3 的根因判断，建议 T1 测试时保留候选摘要。
- `p395-onsite-stage10` 的基线 `run_mandate.json` 仍属于 `g7-baseline-p346`（复制历史基线的已知告警），不影响 Stage 10 行为与结论。
- 本批未把 `probe repair` 预验 `no_progress` 后的重试策略纳入单元；作为后续观察项，避免扩大 P-384 语义变更。

## 6. 对设计输入（四元块）

### 6.1 D-1 探针配置发现与 `_ProbeConfig` 完整性

- **决策**：在 `integration_probe.py` 中新增 `PROBE_CONFIG_DISCOVERY_ENABLED=True` 回退开关；`_find_config(modules)` 在保留 `Config` 优先级前提下，继续发现模块中名为 `*Config` 且可无参实例化的配置类（优先 `config/configs/settings/configuration` 模块与蓝图常见 `ExperimentConfig`）；`_ProbeConfig` 仍复制真实 base 实例属性后叠加 `REDUCED`，不在 `base=None` 时伪造 `seed` 等字段；必要时在 probe 诊断中记录发现的配置类名，不改变 probe 判定契约。
- **判据**：`config.py` 定义 `ExperimentConfig` 时 `_find_config` 返回其实例；旧 `Config` 仍优先；多个 `*Config` 按确定顺序尝试；不可无参实例化的类跳过；开关关闭时恢复仅查 `Config` 的旧行为；探针错误从 `_ProbeConfig` 缺 `seed` 变为真实配置字段错误或继续执行。
- **触发**：T1 S-1；**证据**：E1（C-18 `integration_probe.json`/`config.py`/`architecture_spec.yaml`；[integration_probe.py L811-L838](../../researchclaw/pipeline/integration_probe.py#L811-L838)）＋复用外部锚点 S-7/S-11（错误反馈要真实、语法/探针环境不能制造伪错误）；**反例**：直接给 `REDUCED` 补 `seed` 等字段只能掩盖发现失败，必须拒绝。

### 6.2 D-2 配置字段跨文件契约回归守卫

- **决策**：在 `codegen_evidence.py` 新增 `CONFIG_CONTRACT_GUARD_ENABLED=True` 与纯函数 `config_contract_delta_problems(before, after)`：从 `config.py`/`configs.py`/`settings.py` 的 `Config`/`*Config` 类静态抽取声明字段、方法与类属性；扫描其他 `.py` 中 `config`/`cfg`/`settings`/`conf`/`configuration` 名称的属性读取；仅在“可枚举配置类字段”且非动态配置类时，将迟到重写新引入的未知字段访问判为 `config_contract_regression`。接入 `_guard_rewrites`、`_merge_late_write`（以及 probe repair 的 `_new_contract_issues` 入口），拒绝该文件并保留旧版本，记录 `late_write_guard.json`/`late_write_rejected` trace。
- **判据**：Review/exec-fix/targeted repair 新引入 `config.n_points` 等未声明字段时该文件被拒且旧文件保留；使用已声明字段的改写被接受；`config.py` 删除仍被其他文件使用的字段时拒绝该 config 改写；`getattr(config, "x")`、动态 `__getattr__`、字段不可枚举时无误报；开关关闭时恢复旧行为且零新记录。
- **触发**：T1 S-2；**证据**：E1（`attempt_001` vs `attempt_002` `data.py`；`late_rewrite_guard.json`；[code_agent.py L3821-L3889](../../researchclaw/pipeline/code_agent.py#L3821-L3889)、[L3949-L4018](../../researchclaw/pipeline/code_agent.py#L3949-L4018)、[codegen_evidence.py L1394-L1439](../../researchclaw/pipeline/codegen_evidence.py#L1394-L1439)）＋复用外部锚点 S-4/S-8/S-11（确定性外部验证优于提示自纠；语法≠运行时正确）；**反例**：自动 AST 重写字段名会伪造语义，必须拒绝。

### 6.3 D-3 Review 后 exec-fix 失败回滚与 score 收敛

- **决策**：在 `code_agent.py` 新增 `REVIEW_ROLLBACK_ON_EXEC_FAIL_ENABLED=True`；`_exec_fix_loop` 记录最近一次沙箱运行结果（是否运行、`returncode`/是否成功、迭代次数）与最后一次成功快照；sequential 初始化 `SolutionNode` 的 `runs_ok`/`score` 不再硬编码为 `True/1.0`（无 sandbox 时保持 legacy）；Review 改变文件并重新 exec-fix 后，若 Review 前已有 sandbox 成功快照且 Review 后 exec-fix 运行失败仍未修复，则恢复 Review 前快照并写 `codegen_diag["review_rollback"]`（reason/digest/失败信息摘要，不落代码正文）；不新增异常/退出类，后续仍由 probe/门禁裁决。
- **判据**：初始 sandbox 通过、Review 引入坏改写、Review 后 sandbox 仍崩溃时恢复 Review 前文件并记录回滚 diag；Review 后修复成功则保留 Review 文件；初始无成功快照时不回滚且 `runs_ok=false`/`score=0.0`（有 sandbox 情况下）；无 sandbox 时保持 `score=1.0` legacy；开关关闭时保持原带病继续行为。
- **触发**：T1 S-3；**证据**：E1（C-18 15:40:24 首轮 `code runs OK`、15:55:44 崩溃、16:18:06 仍 `score=1.00`；[code_agent.py L936-L938](../../researchclaw/pipeline/code_agent.py#L936-L938)、[L1020-L1028](../../researchclaw/pipeline/code_agent.py#L1020-L1028)、[L5133-L5150](../../researchclaw/pipeline/code_agent.py#L5133-L5150)）＋复用外部锚点 S-4/S-8/S-11；**反例**：所有 Review 无条件回滚会丢失有效修复，故只在 Review 前已知可运行且 Review 后仍失败时回滚。

## 7. 结论

C-18 现场失败链的根因不是 P-395 S-1/S-2，而是三层机制缺口叠加：Review 迟到重写缺少配置字段跨文件契约守卫、exec-fix 失败后缺少 Review 前可运行快照回滚且 `score`/`runs_ok` 失真、integration probe 的 `_find_config`/`_ProbeConfig` 无法发现 `ExperimentConfig` 并掩盖真实配置错误。建议按三个可独立回退的小范围机制单元（S-1 探针配置发现、S-2 配置字段跨文件契约守卫、S-3 Review 后 exec-fix 失败回滚与 score 收敛）后续 T1 小范围实施，并保持 P-262/P-375/P-384/P-386/P-387/P-388/P-389/P-391/P-393/P-395 既有语义与退出码/门禁不变；设计详见 [DESIGN.md](./DESIGN.md)。

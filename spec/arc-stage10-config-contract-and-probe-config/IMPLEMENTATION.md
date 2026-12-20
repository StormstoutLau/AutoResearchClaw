---
id: arc-stage10-config-contract-and-probe-config-IMPLEMENTATION
type: design
version: 1.1
status: verified
date: 2026-12-19
depends: [arc-stage10-config-contract-and-probe-config-DESIGN, arc-stage10-config-contract-and-probe-config-RESEARCH]
upstream: arc-stage10-config-contract-and-probe-config-DESIGN
---

# 实施：Stage 10 配置字段跨文件契约、探针配置发现与 exec-fix 失败收敛

> **Feature**: arc-stage10-config-contract-and-probe-config（P-396 立项设计 → 同批 T1 小范围实施）
> **创建日期**: 2026-12-19
> **状态**: verified（S-1/S-2/S-3 已落盘，Step 10 读数见 §5-§6）
> **Spec 步骤**: Step 5-6（实施文档与评审）；Step 9（TDD 实现）；Step 10（审查验收）
> **基于设计**: [DESIGN.md](./DESIGN.md) §3-§6
> **基于调研**: [RESEARCH.md](./RESEARCH.md) §3-§6

---

## 1. 实施概述与边界

本实施把 P-396 设计的 S-1/S-2/S-3 在 T1 批落地，顺序 **T1-a S-1 → T1-b S-2 → T1-c S-3**：

| 阶段 | 单元 | 文件 | 目标 |
|---|---|---|---|
| T1-a | S-1 探针配置发现与 `_ProbeConfig` 完整性 | [integration_probe.py](../../researchclaw/pipeline/integration_probe.py) | `_find_config` 保留 `Config` 全局优先，并发现可无参实例化的 `*Config`（如 `ExperimentConfig`）；`_ProbeConfig` 复制真实 base 属性后叠加 `REDUCED`；不伪造字段；独立回退常量 `PROBE_CONFIG_DISCOVERY_ENABLED` |
| T1-b | S-2 配置字段跨文件契约回归守卫 | [codegen_evidence.py](../../researchclaw/pipeline/codegen_evidence.py)、[code_agent.py](../../researchclaw/pipeline/code_agent.py)、[_code_generation.py](../../researchclaw/pipeline/stage_impls/_code_generation.py) | 新增 `CONFIG_CONTRACT_GUARD_ENABLED` 与纯函数 `config_contract_delta_problems`（stdlib `ast`），检测迟到重写新引入的未声明 `config.<attr>` 读取；接入 `_guard_rewrites`、`_merge_late_write`（reason=`config_contract_regression`）与 probe 候选 `_new_contract_issues`；拒绝该文件并保留旧版本 |
| T1-c | S-3 Review 后 exec-fix 失败回滚与 score 收敛 | [code_agent.py](../../researchclaw/pipeline/code_agent.py) | 新增 `REVIEW_ROLLBACK_ON_EXEC_FAIL_ENABLED`；`_exec_fix_loop` 记录 `ran/ok/returncode/iterations/phase` 与最近成功快照；Review 前 sandbox 已知成功且 Review 后 revalidation 仍失败时恢复 Review 前快照并写 `codegen_diag["review_rollback"]`；正常路径 `runs_ok`/`score` 反映 sandbox 结果；无 sandbox 保持 legacy |

**边界**：零新增第三方依赖；不改 `exit_codes.py`/`RETRYABLE_EXIT_CLASSES`/`gate_registry`/pre-commit/CI；不改 P-262/P-375/P-384/P-386/P-387/P-388/P-389/P-391/P-393/P-395 既有语义与回退常量；不做自动 AST 字段改写；不给 `REDUCED` 伪造 `seed`；不改变 P-384 probe repair 预验 `no_progress` 重试策略；不改变 probe/gates 判定契约。

## 2. 任务拆解与实施顺序

1. **T1-a（S-1）**：在 [test_p396_config_contract_probe_config.py](../../tests/test_p396_config_contract_probe_config.py) 建立 `TestS1ProbeConfigDiscovery` 7 例 → `integration_probe.py` 增加模块常量/头部注入/发现逻辑 → 新测试通过。
2. **T1-b（S-2）**：建立 `TestS2ConfigContractGuard` 9 例 → `codegen_evidence.py` 新增 schema 抽取与 delta 守卫 → `code_agent.py` 接入 `_guard_rewrites`/`_merge_late_write` → `_code_generation.py` 接入 `_new_contract_issues` → 新测试通过。
3. **T1-c（S-3）**：建立 `TestS3ReviewRollback` 5 例 → `code_agent.py` 跟踪 `_last_exec_fix`、Review 前快照、Review 后回滚/diag 与 score 收敛 → 新测试通过。
4. **回归**：P-317/P-342/P-375/P-384/P-386/P-387/P-388/P-391/P-393/P-395 + probe/integration/entrypoint/code_agent/codegen_truncation 定向回归（307 passed）→ 全量 pytest（5533 passed / 6 既有环境性失败 / 111 skipped）。
5. **Step 10**：回填 CHECKLIST、更新 RESEARCH/DESIGN 实施细化说明、刷新 PROGRESS/session/派生视图并跑全门禁；C 站现场复验作为后续 C-19 安排。

## 3. 改动清单

| 文件 | 改动类型 | 说明 |
|---|---|---|
| `researchclaw/pipeline/integration_probe.py` | 改 | 新增模块常量 `PROBE_CONFIG_DISCOVERY_ENABLED=True` 并注入 `_PROBE_CONTRACT_HEADER`；`PROBE_SCRIPT` 内新增 `_CONFIG_MODULE_STEMS`、`_try_instantiate_config`；`_find_config` 在关闭开关时逐字恢复 `Config`-only 行为，开启时先按配置模块优先/模块名排序找全局 `Config`，再找 `*Config` 无参可实例化类（跳过 `Exception` 子类/抽象类/实例化失败）；`_ProbeConfig`/`REDUCED`/probe JSON 字段未改 |
| `researchclaw/pipeline/codegen_evidence.py` | 改 | 新增 `CONFIG_CONTRACT_GUARD_ENABLED=True`、`_CONFIG_MODULE_STEMS`、`_CONFIG_ALIASES`、`_ConfigSchema`；新增 `_config_class_fields`（AnnAssign/Assign/方法名/`self.<attr>`；`__getattr__`/`__getattribute__`/`**kwargs`/未知基类标 dynamic）、`_extract_config_schema`、`_config_attr_references`（仅 `config/cfg/settings/conf/configuration.<attr>` Load，忽略下划线属性与 `getattr`）、`config_contract_delta_problems(before, after, changed=None)`（只报新引入未知属性；`changed` 缺省归责消费者文件，config 改字段/删字段归责 config 文件） |
| `researchclaw/pipeline/code_agent.py` | 改 | 导入 `hashlib` 与 `config_contract_delta_problems`；新增 `REVIEW_ROLLBACK_ON_EXEC_FAIL_ENABLED=True` 与 `_files_digest`；`CODEGEN_DIAG_KEYS`/`_write_codegen_diag_summary` 可选键增加 `exec_fix`、`review_rollback`；`__init__` 初始化 `_last_exec_fix`/`_exec_fix_phase`；`_guard_rewrites` 追加 `config_contract_regression` 拒绝原因；`_merge_late_write` 优先以 `config_contract_regression` 拒绝并保留旧文件；sequential 初始 `SolutionNode` 的 `runs_ok/score` 反映 sandbox 结果（无 sandbox legacy）；Review 前捕获 `pre_review_ok`，Review 后失败时恢复 `before_review` 并写 `review_rollback`，否则按 sandbox 结果更新 `runs_ok/score`；`_exec_fix_loop` 新增可选 `phase` 与 `_last_exec_fix` 记录；`generate()` 末尾写 diag summary |
| `researchclaw/pipeline/stage_impls/_code_generation.py` | 改 | 导入 `config_contract_delta_problems`；`_new_contract_issues` 在既有 `contract_delta_problems` 后追加 `[config_contract] ...` 问题，使 probe repair 候选同样受 S-2 约束 |
| `tests/test_p396_config_contract_probe_config.py` | 新增 | 21 个测试（S-1 7、S-2 9、S-3 5）；文件为 untracked 新增，已纳入 indexed diff |

## 4. 单元实现详情

### 4.1 S-1 探针配置发现（T1-a）

- 实现与 DESIGN §3.1 对齐：`Config` 全局优先保留旧行为；`*Config` 先扫描 `config/configs/settings/configuration` 模块，再按模块名/属性名排序；实例化用 `_try_instantiate_config` 捕获异常；禁用开关时 `PROBE_SCRIPT` 中的 `PROBE_CONFIG_DISCOVERY_ENABLED` 为 `False`，走原 `Config`-only 路径。
- 端到端证据：
  - `test_probe_with_experiment_config_surfaces_real_missing_attr`：`ExperimentConfig` 存在、`data.py` 读取 `config.n_points` 时，probe 报 `has no attribute 'n_points'` 且不含 `seed`（错误类型仍是包装类 `_ProbeConfig`；见偏差 D-2）。
  - `test_probe_passes_with_experiment_config_using_seed`：`ExperimentConfig(seed=0, T=128)` 下 `data:get_dataset` 通过且 probe 整体 `ok=True`，证明真实 base 属性被保留，不再出现 `_ProbeConfig` 缺 `seed`。

### 4.2 S-2 配置字段跨文件契约守卫（T1-b）

- `_extract_config_schema` 仅解析 `config.py`/`configs.py`/`settings.py`/`configuration.py` 中 `Config`/`*Config` 类；支持 dataclass `AnnAssign`、类级 `Assign`、方法名与 `self.<attr>` 存储；遇到 `__getattr__`/`__getattribute__`、`__init__(**kwargs)` 或不可解析基类时 `dynamic=True` 并保守跳过。
- `config_contract_delta_problems` 只比较 `unknown_after - unknown_before`；`_guard_rewrites` 对 `changed` 集调用并追加 `config_contract_regression: ...` 原因；`_merge_late_write` 对单个 incoming 文件调用并以 `reason="config_contract_regression"` 写 `late_write_guard.json`；`_new_contract_issues` 以 `[config_contract]` 前缀并入 probe 候选问题集。
- 测试覆盖新增未知字段、合法字段、config 删字段归责、`getattr`/动态类无报错、回退开关、guard/merge 拒绝与 reason、probe 候选问题集。

### 4.3 S-3 Review 后 exec-fix 回滚（T1-c）

- `_exec_fix_loop` 记录 `_last_exec_fix`：成功时保存 `snapshot`/`digest`；失败时保留最近成功 snapshot 但 `ok=False`、`ran=True`；未运行 sandbox 时 `ran=False, ok=True`。
- `generate()` Review 路径保存 `before_review` 与 `pre_review_ok`；post-review revalidation 后若 `REVIEW_ROLLBACK_ON_EXEC_FAIL_ENABLED` 且满足 `best.files != before_review` + `pre_review_ok` + `post.ran` + `not post.ok`，恢复 `before_review`、`runs_ok=True`、`score=1.0`，写 `review_rollback` diag（`restored=true`, `reason=exec_fix_failed_after_review`, `restored_digest`, `failed_digest`, `exec_fix_iterations`, `sandbox_returncode`）并输出 `Review rollback` 日志。
- 开关关闭时恢复旧 score 行为且不写 `review_rollback`/`exec_fix` diag；sequential 初始路径仅在开关开启时按 `_exec_fix_ok_or_legacy()` 决定 `runs_ok/score`；无 sandbox 时 legacy `score=1.0`。

## 5. 偏差与实施决策（D-1..D-5）

| 编号 | 偏差 / 决策 | 原因与影响 |
|---|---|---|
| D-1 | S-1 未新增 probe raw `config_class`/`config_found` 诊断字段 | DESIGN 将该诊断列为可选；为保持既有 probe JSON schema/快照断言不变，T1 不落字段，发现效果由行为与错误体现；已回写 DESIGN §3.1 |
| D-2 | S-1 错误类型仍是 `_ProbeConfig` 包装实例，而非 `ExperimentConfig` | `config` 对象始终是 `_ProbeConfig` 包装；`_find_config` 修复后真实缺失字段从 `seed` 变为 `n_points`，不再误报 `seed`；已修正 RESEARCH/DESIGN 表述 |
| D-3 | `_exec_fix_loop` 的 `phase` 通过可选 kwarg + 实例属性 `_exec_fix_phase` 传递 | 保持既有 monkeypatch 形如 `lambda files: files` 的调用兼容（`generate()` 以单参数调用 post-review loop）；`_exec_fix_loop(files, phase="post_review")` 仍可直接调用 |
| D-4 | S-2 对未知基类/`__getattr__`/`**kwargs`/语法不可解析文件保守跳过；只报相对前态新引入未知属性 | 避免对动态/继承配置类误报；初始生成已存在的字段缺失仍交由 Phase 2.5/exec-fix/probe 处理；config 删字段导致的新违规定责 config 文件（测试覆盖） |
| D-5 | S-3 仅回滚“Review 前 sandbox 已知成功且 Review 后仍失败”；首轮失败无快照不回滚但 `runs_ok=false/score=0.0`；无 sandbox 保持 legacy | 不丢失 Review 有效修复的通用回滚场景；无 sandbox 的测试/离线路径保持 `score=1.0` 兼容；三个独立开关关闭时分别恢复 C-18 前行为 |

## 6. 测试与门禁读数

### 6.1 测试结果

| 范围 | 命令 | 结果 |
|---|---|---|
| P-396 新测试 | `python -m pytest tests/test_p396_config_contract_probe_config.py -q` | **21 passed**（1.31s） |
| 定向回归 | `python -m pytest tests/test_p317_late_rewrite_guard.py tests/test_p342_late_write_guard.py tests/test_p375_truncated_repair_guard.py tests/test_p384_repair_probe_transaction.py tests/test_p386_syntax_recovery.py tests/test_p387_syntax_recovery_retry_diag.py tests/test_p388_generation_resume_gates.py tests/test_p391_monitor_contract.py tests/test_p393_contract_guards.py tests/test_p395_entry_completion_repair.py tests/test_p396_config_contract_probe_config.py tests/test_integration_probe.py tests/test_probe_layers.py tests/test_probe_multi_failure.py tests/test_stage10_probe_report.py tests/test_entry_completeness.py tests/test_code_agent.py tests/test_codegen_truncation.py -q` | **307 passed**（16.80s） |
| 全量 pytest | `python -m pytest -q` | **5533 passed / 6 failed / 111 skipped**（268.45s）；6 项均为既有环境性失败（`test_hitl_advanced.py::TestHookRegistry::test_shell_hooks` WinError 193、`test_memory_system.py::TestEmbeddings` 4 项 Keras3/tf-keras、`test_rc_sentinel.py::TestSentinelScript::test_sentinel_script_is_valid_bash` Windows bash 路径），相对 P-395 基线 `5512 passed / 6 failed / 111 skipped` 净增 21 passed、无新增失败 |

### 6.2 门禁读数

| 门禁 | 读数 |
|---|---|
| `dc_validator`（P-396 4 文档：RESEARCH/DESIGN/IMPLEMENTATION/CHECKLIST） | 4 文件，0 结果，0 违规 |
| `step-gate --session specwf-p396-config-contract-and-probe-config --expect research design implement verify finalize` | pass（受控回边 verify/finalize 重入） |
| `verify-anchor --session specwf-p396-config-contract-and-probe-config` | 全真实，0 失效 |
| `step_enforce`（本地 + `--base main`） | pass（P-396 8 文档 digest 绑定：config-contract-and-probe-config 4 + entry-completion-repair 4；P-394/P-395 8 文档 digest 保持有效） |
| `console_gen --check` | 与源一致 |
| `repo_stats.py --check` | 一致（代码文件=428, 代码行=138754, 测试文件=324, 测试行=84641, P 批次=391） |
| `private_config_check` | exit 0（0 违规） |
| `grandfather_gate` | grandfathered=0 expired=0 violations=0 |
| `ci_coverage_check` | 覆盖闭合：L=319，R=0，C=319 |
| `rework_graph_check` | [PASS] sessions=417，登记表自洽、孤儿扫描为空 |
| `blackbox_check` | module=ok（0.3s），console=skip（console script not installed，CI packaging job 覆盖） |
| `code_agent_wiring_check` | PASS（providers=claude_code,codex,llm） |
| `roadmap_coverage_check` | accept=106 suite=70 declared=37 missing=0 |
| `git diff --cached --check` | pass |

## 7. C-19 现场复验记录（2026-12-20）

> 现场：`<C-STATION-HOST>`，`~/arc-p396-src`（commit `06bcc16`），run `~/arc-runs/p396-onsite-stage10`（2026-12-19 23:11:19–2026-12-20 00:06:04 CST，3286.6 s / 52,242,731 tokens）。只读产物：`stage_verdict.json`、`identifiability_report.json`、`architecture_spec.yaml`、`integration_probe.json`、`codegen_diag.json`、`late_rewrite_guard.json`、`repair_trace.jsonl`、生成 `experiment/{main,config,data}.py`、`experiment/results.json`、`stage-09/exp_plan.yaml`。

| 项 | 读数 |
|---|---|
| 结果 | `status=failed`, `exit_class=unidentifiable`, `decision=proceed` |
| 最终错误 | `identifiability gate failed: identifiability_baseline_not_in_plan; identifiability_control_not_in_plan` |
| Gates | alignment/metric_scan/smoke/probe/entrypoint/evidence **pass**；identifiability **fail**（唯一失败门禁） |
| 部署自检 | `S1_ENABLED True` / `S2_ENABLED True` / `S3_ENABLED True` / `P396_SOURCE_OK` |
| S-1 现场 | 生成 `config.py` 类名旧名 `Config`，`data.py` 读 `config.seed`；probe `ok=true`；`ExperimentConfig` 发现分支未触发（旧 `_ProbeConfig` 缺 `seed` 未复现） |
| S-2 现场 | `late_rewrite_guard.json` 仅记录既有语法/符号拒绝；无 `config_contract_regression`，S-2 分支未触发 |
| S-3 现场 | `codegen_diag.json`：`exec_fix.ran=true, ok=true, iterations=1, phase=initial`；无 `review_rollback`，S-3 分支未触发 |
| Repair | `repair_trace.jsonl`：accepted `main.py/models.py/monitors.py`，rejected `config.py/data.py`，`last_reason=truncated`，`rounds=4`；ablation repair `truncated=true` |
| Identifiability | `identifiability_report.json`：`status=fail`, `issue_count=4`, codes `identifiability_baseline_not_in_plan; identifiability_control_not_in_plan`；4 条 subject 为 `controls.positive`、`controls.negative`、`cusum`、`ewma` |

**根因与新失败链**：`exp_plan.yaml` 原始条件名（`CUSUM`/`EWMA`/`tau-KL coarse screening`/`remove tau-KL coarse screening` 等）与蓝图及代码 snake_case 条件 ID 精确匹配失败；`main.py` `REGISTRY` 与 `results.json` 显示 6 个条件全部实现并执行；`probe` 通过。这是独立的 `identifiability` 条件标识符规范化机制缺口，不是 P-396 回归。现场读数详见 [CHECKLIST.md §7](./CHECKLIST.md#7-c-19-现场复验记录2026-12-20)，根因调研见 P-397 [RESEARCH.md](../arc-stage10-identifiability-condition-keys/RESEARCH.md) §3-§4。

## 8. 遗留与后续

- P-396 本批为代码 + 文档 + 测试；C-19 现场复验已登记见 §7；新失败链 `identifiability` 条件标识符规范化已移交 P-397 根因调研。
- probe repair 预验 `no_progress` 后是否反馈重试、probe repair 候选摘要持久化，均按 DESIGN §1.3/§5 留作后续观察，不改 P-384 既有语义。
- 未执行 commit/push；工作区既有未跟踪 `researchclaw/data/code_search_cache/` 未触碰。

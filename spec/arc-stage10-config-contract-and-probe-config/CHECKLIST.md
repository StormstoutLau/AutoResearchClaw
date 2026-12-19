---
id: arc-stage10-config-contract-and-probe-config-CHECKLIST
type: design
version: 1.1
status: accepted
date: 2026-12-19
depends: [arc-stage10-config-contract-and-probe-config-IMPLEMENTATION]
upstream: arc-stage10-config-contract-and-probe-config-IMPLEMENTATION
---

# 验收清单：Stage 10 配置字段跨文件契约、探针配置发现与 exec-fix 失败收敛

> **Feature**: arc-stage10-config-contract-and-probe-config（P-396 立项设计 → 同批 T1 小范围实施）
> **创建日期**: 2026-12-19
> **状态**: accepted（S-1/S-2/S-3 已实施；Step 10 验收与门禁读数见 §5-§6）
> **Spec 步骤**: Step 7（验收清单）→ Step 8（一致性 Review）→ Step 9（TDD）→ Step 10（审查验收）
> **基于设计**: [DESIGN.md](./DESIGN.md) §3-§6
> **基于实施**: [IMPLEMENTATION.md](./IMPLEMENTATION.md) §3-§6

---

## 1. 功能验收清单（S-1..S-3）

### 1.1 S-1 探针配置发现与 `_ProbeConfig` 完整性

- [x] **C-1 `ExperimentConfig` 可被 `_find_config` 发现且保留真实字段**
  - DoR：`_find_config` 只查 `Config`，`ExperimentConfig` 返回 `None`，`_ProbeConfig(None)` 仅含 `REDUCED`。
  - DoD：`config.py` 定义 `ExperimentConfig(seed/T)` 时 `_find_config` 返回其实例；`_ProbeConfig` 含真实 `seed/T` + `REDUCED`；模块常量 `PROBE_CONFIG_DISCOVERY_ENABLED=True`。
  - 证据：`tests/test_p396_config_contract_probe_config.py::TestS1ProbeConfigDiscovery::{test_module_switch_default_is_enabled,test_find_config_discovers_experiment_config}`；[IMPLEMENTATION.md](./IMPLEMENTATION.md) §4.1

- [x] **C-2 旧 `Config` 优先与不可实例化 `*Config` 跳过、顺序确定**
  - DoR：无扩展发现逻辑。
  - DoD：同时存在 `Config` 与 `ExperimentConfig` 时仍选 `Config`；多个 `*Config` 不可无参实例化/抽象类被跳过并按模块名+属性名确定顺序选择下一个可实例化类。
  - 证据：`TestS1ProbeConfigDiscovery::{test_find_config_preserves_config_priority,test_find_config_skips_uninstantiable_and_orders_deterministically}`

- [x] **C-3 回退开关恢复旧 `Config`-only 行为**
  - DoR：无独立回退开关。
  - DoD：`PROBE_CONFIG_DISCOVERY_ENABLED=False` 时仅发现 `Config`，`ExperimentConfig` 返回 `None`；不新增 probe JSON 字段。
  - 证据：`TestS1ProbeConfigDiscovery::test_find_config_disabled_restores_legacy_config_only_lookup`

- [x] **C-4 探针暴露真实缺失字段，不再误报 `_ProbeConfig` 缺 `seed`**
  - DoR：`ExperimentConfig` 存在但 `data.py` 读 `config.n_points` 时探针报 `_ProbeConfig` 无 `seed`。
  - DoD：探针在 `data_entry` 阶段报 `has no attribute 'n_points'`，错误中不含 `seed`；`ExperimentConfig(seed=0, T=128)` 下 `data:get_dataset` 通过且 probe `ok=True`。
  - 证据：`TestS1ProbeConfigDiscovery::{test_probe_with_experiment_config_surfaces_real_missing_attr,test_probe_passes_with_experiment_config_using_seed}`

### 1.2 S-2 配置字段跨文件契约回归守卫

- [x] **C-5 新未知 `config.<attr>` 读取被识别并保留旧版本**
  - DoR：Review 迟到重写引入 `config.n_points` 无静态守卫。
  - DoD：`config_contract_delta_problems` 对新未知读取返回责任文件及 `config.n_points`/`ExperimentConfig` 文案；`_guard_rewrites` 拒绝改写并保留旧 `data.py`，`late_rewrite_guard.json` 记 `config_contract_regression`。
  - 证据：`TestS2ConfigContractGuard::{test_delta_flags_new_unknown_attr,test_guard_rewrites_rejects_config_contract_regression}`；[IMPLEMENTATION.md](./IMPLEMENTATION.md) §4.2

- [x] **C-6 已声明字段改写无误报**
  - DoR：无字段对照。
  - DoD：`data.py` 使用已声明 `config.feature_dim` 改写时 `config_contract_delta_problems` 返回 `{}`。
  - 证据：`TestS2ConfigContractGuard::test_delta_accepts_declared_field_rewrite`

- [x] **C-7 config 删除仍被使用的字段时归责 config 改写并拒绝**
  - DoR：config 类删除字段不检查。
  - DoD：`config.py` 移除 `T` 而 `data.py` 仍读 `config.T` 时返回 `{"config.py": [...]}`，文案指出 `data.py` 与 `config.T`。
  - 证据：`TestS2ConfigContractGuard::test_delta_flags_config_field_removal_and_blames_config_change`

- [x] **C-8 动态配置/`getattr` 保守跳过；回退开关恢复旧行为**
  - DoR：守卫可能对动态类误报或无法关闭。
  - DoD：`getattr(config, "n_points", ...)` 与含 `__getattr__` 的配置类返回 `{}`；`CONFIG_CONTRACT_GUARD_ENABLED=False` 时 helper 返回 `{}`，`_merge_late_write` 接受错误改写且不写 `late_write_guard.json`。
  - 证据：`TestS2ConfigContractGuard::{test_delta_ignores_getattr_and_dynamic_config_class,test_delta_rollback_switch_disables_guard,test_merge_late_write_rollback_switch_accepts_legacy}`

- [x] **C-9 `_merge_late_write` 与 probe 候选 `_new_contract_issues` 均拦截**
  - DoR：merge/probe 修复未接入 config 契约检查。
  - DoD：`_merge_late_write` 拒绝 `config.n_points` 改写并写 `reason="config_contract_regression"`；`_new_contract_issues` 返回含 `[config_contract]` 与 `config.n_points` 的问题。
  - 证据：`TestS2ConfigContractGuard::{test_merge_late_write_records_config_contract_reason,test_new_contract_issues_includes_config_contract}`

### 1.3 S-3 Review 后 exec-fix 失败回滚与 score 收敛

- [x] **C-10 Review 后 exec-fix 仍失败时回滚到 Review 前可运行快照**
  - DoR：Review 后 sandbox 仍崩时保留坏文件且 `score=1.00`。
  - DoD：初始 sandbox `rc=0`、Review 改写坏 `data.py`、post-review sandbox `rc=1` 且修复不成功时，恢复 Review 前 `data.py`，`best_score=1.0`，`codegen_diag["review_rollback"]` 记 `restored=true`/`reason=exec_fix_failed_after_review`/不同 digest，`exec_fix` diag 记 `ok=false`, `phase=post_review`，日志含 `Review rollback`。
  - 证据：`TestS3ReviewRollback::test_review_rollback_restores_pre_review_snapshot`；[IMPLEMENTATION.md](./IMPLEMENTATION.md) §4.3

- [x] **C-11 Review 后 sandbox 修复成功时保留 Review 文件且不触发回滚**
  - DoR：无区分条件可能误回滚有效修复。
  - DoD：post-review sandbox `rc=0` 时保留 Review 文件，`score=1.0`，diag 无 `review_rollback` 且 `exec_fix.ok=true`。
  - 证据：`TestS3ReviewRollback::test_review_success_keeps_reviewed_files_without_rollback`

- [x] **C-12 回退开关关闭时恢复 legacy 文件与 score，无新 diag**
  - DoR：无回退开关。
  - DoD：`REVIEW_ROLLBACK_ON_EXEC_FAIL_ENABLED=False` 时保留坏 Review 文件、`best_score=1.0`，`codegen_diag.json` 无 `review_rollback`/`exec_fix`。
  - 证据：`TestS3ReviewRollback::test_rollback_switch_off_keeps_legacy_files_and_score`

- [x] **C-13 初始 sandbox 失败且无快照时 score 如实为 0；无 sandbox 保持 legacy**
  - DoR：sequential 硬编码 `runs_ok=True, score=1.0`；无 sandbox 路径无测试。
  - DoD：sequential 初始 sandbox `rc=1` 且无成功快照时 `best_score=0.0`，diag `exec_fix.ok=false, phase=initial`；无 sandbox 时 `_exec_fix_loop` `ran=false`、`_exec_fix_ok_or_legacy()=true`（legacy score 1.0）。
  - 证据：`TestS3ReviewRollback::{test_sequential_initial_sandbox_failure_scores_zero,test_exec_fix_loop_without_sandbox_keeps_legacy_success}`

## 2. 非功能 / 红线验收

- [x] **C-14 零新依赖、不改退出码/门禁/CI 与既有语义**
  - DoD：仅使用 Python stdlib（`ast`/`hashlib`/`inspect`）；未改 `exit_codes.py`/`RETRYABLE_EXIT_CLASSES`/`gate_registry`/pre-commit/CI；未改 P-262/P-375/P-384/P-386/P-387/P-388/P-389/P-391/P-393/P-395 常量与契约；定向回归 307 passed（P-317/P-342/P-375/P-384/P-386/P-387/P-388/P-391/P-393/P-395 全绿）。
- [x] **C-15 三个独立回退开关与诊断摘要**
  - DoD：`PROBE_CONFIG_DISCOVERY_ENABLED`、`CONFIG_CONTRACT_GUARD_ENABLED`、`REVIEW_ROLLBACK_ON_EXEC_FAIL_ENABLED` 各自默认 `True` 且置 `False` 恢复对应基线；`CODEGEN_DIAG_KEYS`/summary 白名单新增 `exec_fix`/`review_rollback`；无事件不输出。
- [x] **C-16 全量测试无新增失败、文档准确记录行为与偏差**
  - DoD：全量 `5533 passed / 6 failed / 111 skipped`（6 项与基线相同）无新增失败；RESEARCH/DESIGN 回写 S-1 包装错误类型与可选诊断偏差；IMPLEMENTATION 记录 D-1..D-5；未引入私网 IP/凭证（C 站记 `<C-STATION-HOST>`）；未触碰既有未跟踪缓存。

## 3. 偏差记录（D-1..D-5）

与 [IMPLEMENTATION.md](./IMPLEMENTATION.md) §5 一致：

- D-1：S-1 未新增 probe raw `config_class` 诊断字段（可选设计，保持 schema 不变）。
- D-2：S-1 错误类型仍为 `_ProbeConfig` 包装实例，但缺失字段从 `seed` 修正为真实 `n_points`；RESEARCH/DESIGN 已同步。
- D-3：`_exec_fix_loop` 通过可选 kwarg + `_exec_fix_phase` 传递 post_review，兼容既有 `lambda files: files` monkeypatch。
- D-4：S-2 动态/未知基类/`**kwargs` 保守跳过；只报新引入未知属性；config 删字段归责 config。
- D-5：S-3 仅 Review 前 sandbox 已知成功且 post-review 仍失败时回滚；无快照失败 score 0；无 sandbox legacy score 1.0；开关关闭恢复 legacy 且不写新 diag。

## 4. 未覆盖 / 后续

- C 站现场复验已执行并登记为 C-19（见 §7）；P-396 本轮 `probe` 通过，但暴露新失败链 `identifiability` 条件标识符命名规范化问题，已移交 P-397 根因调研。
- probe repair 预验 `no_progress` 后重试策略与 probe repair 候选摘要持久化不在本批（DESIGN §1.3/§5 后续观察）。
- 未执行 commit/push。

## 5. 测试与门禁读数

| 项 | 读数 |
|---|---|
| 新测试 | `tests/test_p396_config_contract_probe_config.py`：21 passed（1.31s） |
| 定向回归 | P-317/P-342/P-375/P-384/P-386/P-387/P-388/P-391/P-393/P-395 + probe/integration/entry_completeness/code_agent/codegen_truncation：307 passed（16.80s） |
| 全量 pytest | 5533 passed / 6 failed（既有环境性）/ 111 skipped（268.45s） |
| `dc_validator` | 4 文件，0 结果，0 违规 |
| `step-gate` / `verify-anchor` / `step_enforce` | P-396 step-gate pass；verify-anchor 全真实 0 失效；step_enforce（本地/`--base main`）pass，P-396 8 文档 digest 绑定一致 |
| console/repo_stats/private/grandfather/ci_coverage/rework/blackbox/wiring/roadmap | 全绿：console 与源一致；repo_stats 一致（代码 428/138754，测试 324/84641，P 批次=391）；private exit 0；grandfather 0 violations；ci_coverage L=319/R=0/C=319；rework PASS sessions=417；blackbox module ok/console skip；wiring PASS；roadmap missing=0 |
| `git diff --cached --check` | pass |

## 6. 结论

S-1/S-2/S-3 三单元已经 TDD 落地并通过新测试（21 passed）、定向回归（307 passed）与全量基线对比（5533 passed / 6 既有环境性失败 / 111 skipped，无新增失败）；三个独立回退开关与偏差 D-1..D-5 已记录，所有门禁通过。本批 P-396 完成，C-19 现场复验已登记见 §7。

## 7. C-19 现场复验记录（2026-12-20）

> 现场：`<C-STATION-HOST>`，部署树 `~/arc-p396-src`（`origin/main` commit `06bcc16`，无 `.git` 的 `git archive` 包），run `~/arc-runs/p396-onsite-stage10`，日志 `p396-stage10.log`（2026-12-19 23:11:19–2026-12-20 00:06:04 CST，3286.6 s / 52,242,731 tokens）。只读取证，不修改原 run。基线来源：`p395-onsite-stage10`（Stage 01–09 复制，清理 stage-10/attempts/stage-10；复制历史 `run_mandate.json` 属 `g7-baseline-p346` 已知告警，不影响 Stage 10 判定）。

| 项 | 现场读数 |
|---|---|
| Stage 10 结果 | `status=failed`, `exit_class=unidentifiable`, `elapsed_sec=3286.6`, `tokens=52,242,731`, `decision=proceed` |
| 最终错误 | `identifiability gate failed: identifiability_baseline_not_in_plan; identifiability_control_not_in_plan` |
| Gates | `alignment=pass`, `metric_scan=pass`, `smoke=pass`, `probe=pass`, `entrypoint=pass`, `evidence=pass`, `identifiability=fail`（唯一失败门禁） |
| Probe | `integration_probe.json` `ok=true`；`import_modules`、`data:get_dataset`、`dataset_shape`、`train:train_model` 及全部 monitor 步骤通过 |
| 部署自检 | P-396 源码校验 `S1_ENABLED True`、`S2_ENABLED True`、`S3_ENABLED True`、`P396_SOURCE_OK` |
| P-396 S-1 | 生成 `config.py` 使用旧名 `class Config`，`data.py` 读取 `config.seed`；probe 通过；`ExperimentConfig` 发现分支未触发（旧 `_ProbeConfig` 缺 `seed` 未复现） |
| P-396 S-2 | `late_rewrite_guard.json`：Review 第 1/2 轮由既有 `syntax_regression`/`symbol_regression` 拒绝 `data.py`/`main.py`；无 `config_contract_regression`，S-2 分支未触发 |
| P-396 S-3 | `codegen_diag.json`：`exec_fix.ran=true, ok=true, iterations=1, phase=initial`；无 `review_rollback`（无 Review 改动通过后的 revalidation 失败场景），S-3 未触发 |
| Repair | `repair_trace.jsonl`：`accepted=[main.py, models.py, monitors.py]`, `rejected=[config.py, data.py]`, `last_reason=truncated`, `rounds=4`；ablation repair `truncated=true` |
| Identifiability | `identifiability_report.json`：`status=fail`, `issue_count=4`, `codes=[identifiability_baseline_not_in_plan, identifiability_control_not_in_plan]`；4 条分别为 `controls.positive`、`controls.negative`、`cusum`、`ewma` |
| 根因（只读） | Stage 09 `exp_plan.yaml` 原始条件名（`CUSUM`、`EWMA`、`tau-KL coarse screening`、`remove tau-KL coarse screening` 等）与 Stage 10 蓝图/代码 snake_case 条件 ID 精确匹配失败；`main.py` REGISTRY 与 `results.json` 显示全部 6 个条件已实现并执行；详见 P-397 [RESEARCH.md](../arc-stage10-identifiability-condition-keys/RESEARCH.md) §3-§4 |

**结论**：P-396 三单元部署启用且无回归；本轮 `probe` 已通过，越过 C-18 的 `probe_contract`；新失败链 `identifiability` 条件标识符规范化缺失已登记并移交 P-397 根因调研。

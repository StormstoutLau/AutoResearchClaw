---
id: arc-stage10-generation-resume-gates-CHECKLIST
type: design
version: 1.3
status: accepted
date: 2026-12-18
depends: [arc-stage10-generation-resume-gates-IMPLEMENTATION]
upstream: arc-stage10-generation-resume-gates-IMPLEMENTATION
---

# 验收清单：Stage 10 生成期续跑复用、逐文件运行期验证与能力感知预算

> **Feature**: arc-stage10-generation-resume-gates（P-388 设计 → P-389 T1 实施）
> **创建日期**: 2026-12-18
> **状态**: accepted（P-389 已实施 S-1..S-5 并完成 Step 9 TDD、Step 10 ADD 审查验收（0 P1）与 C-31 C 站现场验证；C-1..C-31 全部通过）
> **修订**: v1.1（2026-12-18，P-389 实施回填：C-1..C-30 实测状态/证据、R-D8..R-D12、§7 实测记录）；v1.2（2026-12-18，Step 10 ADD 审计与取证矩阵：§8 审计记录、F-1..F-6 发现与处置、R-D13..R-D16、O-7、§8.5 异构第二会话复核）；v1.3（2026-12-18，C-31 C 站现场验证回填：C-31 通过、§9 现场读数与 p387 基线对比、O-1/O-6/O-7 收口）
> **Spec 步骤**: Step 7（验收清单）→ Step 8（一致性 Review）→ Step 9（TDD）→ Step 10（审查验收）
> **基于设计**: [DESIGN.md](./DESIGN.md) §3-§4、§6-§9
> **基于实施**: [IMPLEMENTATION.md](./IMPLEMENTATION.md) §2-§7、§9

> **状态约定**：v1.0 在编码前建立，未预填 ✅；v1.1 按 P-389 实测证据回填（Step 9 红→绿与回归读数见 §7）；v1.3 回填 C-31 C 站现场验证（§9）。

---

## 1. 功能验收清单（S-1..S-5）

### 1.1 S-1 蓝图断点复用与最终入账

| # | 验收项 | DoR（就绪条件） | DoD（通过条件） | 计划证据 | 状态 |
|---|---|---|---|---|---|
| C-1 | journal 与磁盘摘要匹配时复用蓝图，Phase 1 零模型调用 | `stage-10/steps.jsonl` 有 `blueprint` done 行；磁盘 canonical YAML 摘要匹配；`inputs_digest`/`prompt_version`/`code_version` 匹配；FakeLLM（调用即抛） | `_try_resume_blueprint` 返回蓝图；FakeLLM 调用次数 0；`resume.blueprint.hit=true`；返回蓝图通过 `_is_valid_blueprint` | `test_blueprint_resume_hits_when_journal_and_disk_match` | ✅ 通过 |
| C-2 | journal 摘要与磁盘不一致时拒绝复用并走生成 | journal 摘要与磁盘 YAML 不一致 | 不命中，`resume.blueprint.hit=false`、`reason=digest_mismatch`；调用一次模型生成路径 | `test_blueprint_resume_rejects_digest_mismatch` | ✅ 通过 |
| C-3 | 磁盘蓝图不可解析/无效时拒绝复用 | journal/磁盘摘要匹配但 YAML 非法或文件 <2 | 不命中，`reason=invalid_blueprint`；不静默使用坏蓝图 | `test_blueprint_resume_rejects_invalid_yaml` | ✅ 通过 |
| C-4 | compact/segmented/yaml_repair/size_split/canonical 后 journal final 摘要与磁盘一致 | Phase 1 走 compact 或 segmented 路径（触发 ladder 升级/紧凑拒绝） | `steps.jsonl` 最新 `blueprint` final 行 `outputs["architecture_spec.yaml"]` == `sha256(architecture_spec.yaml)`（canonical）；磁盘 `architecture_spec.json` 同步 | `test_blueprint_finalize_journal_matches_canonical_disk` | ✅ 通过 |
| C-5 | 关闭开关时保持旧路径 | `BLUEPRINT_RESUME_ENABLED=False` 或 `resume_from_journal=False` | 不读取/复用蓝图 journal；照常调用模型；行为与 P-315/P-266 一致 | `test_blueprint_resume_disabled_keeps_old_path` | ✅ 通过 |
| C-6 | 任意 variant 扫描只取最新 done 且忽略 failed/truncated | journal 依次含 `first/retry/final/failed/truncated` | `_latest_blueprint_done` 返回最新合法 done 行；不返回 failed/truncated；与 `step_journal.last_done` 精确 variant 语义不冲突 | `test_latest_blueprint_done_scans_any_variant` | ✅ 通过 |

### 1.2 S-5 生成效率诊断扩展

| # | 验收项 | DoR（就绪条件） | DoD（通过条件） | 计划证据 | 状态 |
|---|---|---|---|---|---|
| C-7 | happy path（无语法恢复键）也写 `codegen_diag.json` schema v2 | 走不含 `syntax_hoist`/`syntax_repairs`/`module_failures` 的正常生成流程 | 文件存在；`schema_version=2`；含 `phase_timings`/`ladder_history`/`resume`/`file_sizes`；既有 syntax 键仍可缺省 | `test_codegen_diag_written_on_happy_path_schema_v2` | ✅ 通过 |
| C-8 | 诊断不记录代码正文/模型原文 | 生成模块含唯一测试 marker；模型回复含唯一文本 marker | `codegen_diag.json` 全文不包含任一 marker；只含摘要/数值/路径/行号 | `test_codegen_diag_contains_no_code_body` | ✅ 通过 |
| C-9 | 诊断写盘失败不破坏生成（best-effort） | 写盘注入 `OSError` | 生成流程继续/结果不变；仅记录 warning；不抛出影响阶段结果 | `test_codegen_diag_best_effort_write_failure` | ✅ 通过 |

### 1.3 S-3 能力感知输出预算起步

| # | 验收项 | DoR（就绪条件） | DoD（通过条件） | 计划证据 | 状态 |
|---|---|---|---|---|---|
| C-10 | 已知端点 cap 时 blueprint 按 floor 起步 | `ModelLimits(source=endpoint, default=8192, max_output_tokens=65536)` | `ladder_start_for_role("blueprint", limits)` 返回 32768（≤cap） | `test_ladder_start_for_role_blueprint_known_cap` | ✅ 通过 |
| C-11 | 未知 limits 回退 pre-P-240 默认起步 | `UNKNOWN_LIMITS` / source default/fallback | 返回 8192；不因 policy 强行提高；`output_ladder` 行为与现状一致 | `test_ladder_start_for_role_unknown_limits_keeps_default` | ✅ 通过 |
| C-12 | 任何角色/估算均不超 `max_output_tokens` | cap=16384 等小于 floor/sticky/估算的组合 | 返回值 ≤ cap 且 ≥ default（或 cap 更低时合法值）；不请求超 cap max_tokens | `test_ladder_start_never_exceeds_cap` | ✅ 通过 |
| C-13 | 截断后运行内黏性升级并写 `ladder_history` | ScriptedClient 首次 `finish_reason=length` 截断 | 同 role 后续 start 升至下一 rung（≤cap）；`ladder_history` 包含 `{label,role,start,rungs,budget,truncated_count,elapsed_sec}` | `test_ladder_sticky_escalation_after_truncation` | ✅ 通过 |
| C-14 | policy 关闭时完全回退默认起步 | `LADDER_START_POLICY_ENABLED=False` | 所有角色起步等于 `default_output_tokens or 8192`；不写错误起步读数 | `test_ladder_policy_disabled_keeps_default` | ✅ 通过 |

### 1.4 S-2 逐文件轻量运行期 smoke

| # | 验收项 | DoR（就绪条件） | DoD（通过条件） | 计划证据 | 状态 |
|---|---|---|---|---|---|
| C-15 | 依赖已生成且可导入时 pass | 生成文件及依赖齐全、可 import、声明符号存在；`FILE_SMOKE_GATE="observe"` | `_file_smoke_check` 返回 `status="pass"`；耗时 ≤ `FILE_SMOKE_TIMEOUT_SEC`；不写 `experiment/` | `test_file_smoke_pass_with_deps_importable` | ✅ 通过 |
| C-16 | 依赖未生成时 deferred 不阻塞 | 蓝图依赖尚未在 `generated_files` | 返回 `status="deferred"`、`detail="dependency_not_generated"`；阶段继续 | `test_file_smoke_deferred_when_dependency_not_generated` | ✅ 通过 |
| C-17 | 外部库缺失时 deferred 不误报 fail | 模块 import 抛出非生成模块的 `ModuleNotFoundError`（如可选外部库） | 返回 `status="deferred"`，`detail` 截断 ≤200 字符；不写失败明细 | `test_file_smoke_deferred_on_missing_external_library` | ✅ 通过 |
| C-18 | 生成模块自身 import/符号错误判 fail 并留明细 | 生成模块 import 抛 `NameError`/`ImportError` 或缺少蓝图声明符号 | 返回 `status="fail"`；`module_failures.jsonl` 有 `{file,reason,detail,elapsed_sec}` 且无代码正文 | `test_file_smoke_fail_on_generated_import_error` | ✅ 通过 |
| C-19 | observe 模式下 fail 不改变阶段结果 | `FILE_SMOKE_GATE="observe"` + C-18 fail 场景 | 记录诊断/明细；生成流程继续（阶段正常继续）；不因 smoke 提前终断 | `test_file_smoke_observe_does_not_fail_generation` | ✅ 通过 |
| C-20 | enforce / off 语义正确 | `enforce` 与 `off` 两分支 | enforce：fail 抛 `ModuleExtractionError(reason="file_smoke_failed")`，阻止下游生成，P-387 wrapper 仍映射 `hard_contract`；off：返回 `skipped` 且不启动子进程 | `test_file_smoke_enforce_raises_and_off_skips` | ✅ 通过 |

### 1.5 S-4 文件级失败隔离与续跑预算

| # | 验收项 | DoR（就绪条件） | DoD（通过条件） | 计划证据 | 状态 |
|---|---|---|---|---|---|
| C-21 | 模块复用命中与失败分类被记录 | journal 有 done 模块 + 失败模块；`resume_from_journal=True` | `resume.files` 记录 `{file,hit,reason}`；失败行含 `failure_class`（枚举内）；`codegen_diag` 汇总可见 | `test_module_resume_records_hit_and_failure_class` | ✅ 通过 |
| C-22 | 失败模块绝不被复用 | journal `generate_file status="failed"`（或 truncated） | `_try_resume_module` / `should_skip` 不命中；重新生成；既有语义不变 | `test_failed_module_not_reused` | ✅ 通过 |
| C-23 | `resume_from_journal=False` 全量回退 | 配置关闭 | blueprint 与模块均不复用；无 resume 命中；行为与旧版一致 | `test_resume_from_journal_false_disables_all` | ✅ 通过 |
| C-24 | attempt/stage 重试 journal 连续性结论 | 本地 runner/attempt fixture 或只读确认 attempt 目录结构 | 明确共享/隔离结论：若共享则验证复用命中；若隔离则记录汇聚/复制方案并验证摘要一致；结论写入 CHECKLIST/实施记录 | `test_stage_attempt_journal_continuity_fixture`（条件项） | ✅ 通过 |

## 2. 约束、回退与过程验收

| # | 验收项 | DoR（就绪条件） | DoD（通过条件） | 计划证据 | 状态 |
|---|---|---|---|---|---|
| C-25 | DESIGN↔IMPLEMENTATION↔CHECKLIST 三方对齐 | 四文档完稿（RESEARCH/DESIGN/IMPLEMENTATION/CHECKLIST） | §9 Step 8 一致性表全部通过；S-1..S-5 均在 DESIGN §3/§4、IMPLEMENTATION §4、CHECKLIST 各有对应；无文档矛盾 | §9 表；grep 计数 | ✅ Step 8 已复核；P-389 回填后仍对齐（DESIGN v1.2 §9 / IMPLEMENTATION v1.1 §9 / 本清单 §7） |
| C-26 | 零新增第三方依赖、不改既有语义/门禁 | 实施改动完成 | `pyproject.toml` 依赖清单未变；未改 `exit_codes.py`/`stage10_gates.py`/`gate_registry`/pre-commit；P-268/P-314/P-315/P-375/P-384/P-386/P-387 测试不回归 | `git diff` 清单 + 相关回归读数 | ✅ 通过（仅改 code_agent.py/limits.py + 测试；回归 277+229 passed） |
| C-27 | 五个回退开关可独立回退 | 实施完成 | `BLUEPRINT_RESUME_ENABLED=False`、`FILE_SMOKE_GATE="off"`、`LADDER_START_POLICY_ENABLED=False`、`resume_from_journal=False` 行为可测；`codegen_diag` 恢复旧行为 | 对应关闭测试 | ✅ 通过（`test_blueprint_resume_disabled_keeps_old_path`、`test_file_smoke_enforce_raises_and_off_skips`、`test_ladder_policy_disabled_keeps_default`、`test_resume_from_journal_false_disables_all`） |
| C-28 | 低效排除表非空且逐项有措施 | IMPLEMENTATION §7 | §7 至少 8 项措施与签名实现对应；无未排除的明显低效 | 文档比对 | ✅ Step 8 已复核（§7 共 8 项，实现与签名对应） |
| C-29 | TDD 红→绿记录与相关回归读数 | Step 9 编码完成 | 新测试先红后绿；相关回归（Stage 10/limits/step_journal/blueprint/repair/probe 等）全通过；全量测试结果记录 | pytest 读数（见 §7） | ✅ 通过（红 collection ImportError → 绿 25 passed；相关回归 277+229 passed；全量见 §7） |
| C-30 | 四文档/session/PROGRESS/派生视图与门禁收口 | 实施与验收完成 | CHECKLIST/IMPLEMENTATION 实测读数回填；PROGRESS P-389 行；P-389 session 5/5；P-388/P-389 session digest 重绑；dc/step-gate/verify-anchor/step_enforce/console/repo-stats/private-config 全绿 | 门禁读数（见 §7） | ✅ 通过（§7 门禁链读数） |
| C-31 | C 站现场验证（P-C） | 实施完成并部署新 commit | 记录 `codegen_diag.json`（resume/ladder/phase_timings/file_sizes）、蓝图/模块复用命中、截断升级次数、S-2 observe 读数；与 p387 基线对比 | §9 现场读数：schema v2 全键在位；Stage 10 5462.2 s vs p387 11896.0 s（-54.1%）；phase1 1331.7 s / phase2 1233.8 s；截断重试 2 vs 9；blueprint final 摘要==磁盘 canonical（sha256:40ba9196…）；5/5 smoke pass（≤0.13 s）；同目录直接重入 blueprint hit digest_match（0.016 s）+ 4/5 模块 hit（1–3 ms，main.py 摘要失配未复用） | ✅ 通过（2026-12-18，commit `73450bc` 部署 `~/arc-p389-src`，run `~/arc-runs/p389-onsite-stage10`；exit_class=probe_contract 与 p387 同因模型生成质量，非本批回归） |

## 3. 与 DESIGN 的偏差登记（P-389 已回填）

| # | 偏差 / 派生需求 | 来源 | 处置 / 验收关联 |
|---|---|---|---|
| R-D1 | `step_journal.last_done` 需精确 `variant`，S-1 增加 `_latest_blueprint_done` 反向扫描任意 variant | Step 5 对齐（DESIGN v1.1） | 已写回 DESIGN §3.1/§6.1；C-1/C-6 |
| R-D2 | `_finalize_blueprint` 以 `variant="final"` append-only 入账，保留旧行作历史 | DESIGN §3.1 | C-4；Step 8 复核 |
| R-D3 | S-2 初始默认 `FILE_SMOKE_GATE="observe"`，`enforce` 待实测评估后启用 | DESIGN §3.2/§6.2 | C-19/C-20/C-31 |
| R-D4 | `codegen_diag.json` 升 `schema_version=2`（仅新增键，旧读者忽略） | DESIGN §3.5 | C-7/C-8/C-9 |
| R-D5 | 未知端点识别采用 `limits.source in ("default","fallback")` 回退 8192；外部库 `ModuleNotFoundError` 降级 `deferred` | DESIGN §3.2/§3.3 + Step 5 细化 | C-11/C-17 |
| R-D6 | S-4 attempt journal 连续性为条件项：若 attempt 目录隔离需先设计汇聚/复制 | DESIGN §3.4/§6.4 | C-24 |
| R-D7 | `codegen_diag.json` 在 happy path 始终落盘（即使无 syntax 恢复键） | DESIGN §3.5 | C-7 |
| R-D8 | `codegen_diag.json` schema v2 额外包含可选键 `file_smoke`（支撑 observe 诊断落盘） | P-389 实现（DESIGN §9.2 V-1） | C-7/C-19/C-31 |
| R-D9 | S-2 临时目录写入当前文件 + 全部已生成文件（支持传递导入）；直接依赖就绪判定不变 | P-389 实现（DESIGN §9.2 V-2） | C-15/C-17 |
| R-D10 | codegen 估算 `est_output_tokens = est_lines * 12000 / 400`（400 行→12000；函数内 ×1.2 clamp） | P-389 实现（DESIGN §9.2 V-3） | C-10/C-12/C-13 |
| R-D11 | 既有测试预期加性更新：blueprint variants 补 `final`；P-387 JSONL 行补 `failure_class` | P-389 实现（DESIGN §9.2 V-4） | C-4/C-21/C-29 |
| R-D12 | C-24 结论：stage attempts 共享 `stage-10/steps.jsonl`，attempt 记录在 `attempts/stage-NN/attempt-N.json`；无需汇聚 | P-389 实测（DESIGN §9.2 V-6） | C-24 |
| R-D13 | S-4 未单列每文件 `{attempts, last_failure_class, resumed}` 汇总键：由 `module_failures[].failure_class` + `resume.files[].{hit,reason}` + `file_sizes` 等价表达；模块级 fail-fast 使 attempts 恒为 1，stage attempts 在 `attempts/stage-NN/` | Step 10 ADD（DESIGN §9.2 V-8，F-2） | C-21/C-30 |
| R-D14 | S-2 运行期 smoke 未复用 sandbox 工厂，改用 `stage_dir/agent_sandbox/smoke_*` 临时目录 + `sys.executable -c`（超时 15s，边界登记 S-067） | Step 10 ADD（DESIGN §9.2 V-9，F-3） | C-15..C-20 |
| R-D15 | S-1 resume 解析走 `yaml.safe_load` 快速路径，失败才回落 `_parse_blueprint`；`_is_valid_blueprint` 恒执行 | Step 10 ADD（DESIGN §9.2 V-10，F-4） | C-1..C-3 |
| R-D16 | S-5 `phase_timings` 未写 `phase25_sec`/`repair_sec`（无既有收口点位，未知省略不伪造 0）；已写 `phase1_sec`/`phase2_sec`/`per_file` | Step 10 ADD（DESIGN §9.2 V-11，F-5） | C-7/C-30 |

## 4. 未覆盖与风险（实施后更新）

| # | 事项 | 处置 |
|---|---|---|
| O-1 | 本地实现/测试与 C 站现场读数均已完成 | C-1..C-31 全部通过；C-31 现场读数见 §9，无预填结论 |
| O-2 | attempt journal 连续性已实测：共享 `stage-10/steps.jsonl`，attempt 记录隔离在 `attempts/stage-10/` | 无需汇聚/复制；见 DESIGN §9.2 V-6 与 `test_stage_attempt_journal_continuity_fixture` |
| O-3 | `FILE_SMOKE_GATE="enforce"` 误报率/耗时未现场测量 | 默认保持 `observe`；C 站收集 `file_smoke` 读数后再评估 enforce；误报/超时可退回 observe/off |
| O-4 | 外部库缺失分类依赖 `ModuleNotFoundError` 名称判断 | 已用生成模块缺失/外部库缺失/符号缺失/超时 4 类 fixture 验证；未知错误保守 `fail`（enforce）或 observe `deferred` 并留明细 |
| O-5 | 旧 `codegen_diag.json` 读者只认识 schema 1 | schema 2 仅新增键；既有 syntax 键语义保留；旧 run 无文件保持兼容 |
| O-6 | C 站现场验证已执行（2026-12-18，C-31，见 §9） | commit `73450bc` 部署 `~/arc-p389-src`；run `~/arc-runs/p389-onsite-stage10` 首轮 + 同目录直接重入复核；读数与 p387 基线对比见 §9 |
| O-7 | S-2 smoke 导入会执行生成模块顶层代码（不含 `__main__`），在 `agent_sandbox` 临时目录隔离运行；observe 默认不改阶段结果 | C-31 读数：5/5 pass（0.048–0.127 s），无 module_failures；本轮保持 `observe`，后续批可基于更多现场数据评估 `enforce` |

## 5. 回退确认

- P-389 实现已落地（`code_agent.py`/`limits.py`/测试）；回退以 DESIGN §8.2/§9.4 与 IMPLEMENTATION §8/§9.4 为准：
  - `BLUEPRINT_RESUME_ENABLED=False` 关闭 S-1；
  - `FILE_SMOKE_GATE="off"` 关闭 S-2；
  - `LADDER_START_POLICY_ENABLED=False` 关闭 S-3；
  - `resume_from_journal=False` 回退 S-4/S-1 复用；
  - 删除 S-5 新增诊断键并恢复 `if not payload: return` 即回退诊断扩展；
  - 无配置/schema 破坏、无门禁/退出码变更。

## 6. Step 8 文档一致性 Review

> 在四份文档（RESEARCH/DESIGN/IMPLEMENTATION/CHECKLIST）完稿后执行；本表只核对文档对齐与机械可验证项，不预填实现/验收结论。

| # | 检查项 | 结果 | 读数 / 证据 |
|---|---|---|---|
| V-8.1 | 四文档齐全、front matter 一致 | 通过 | `spec/arc-stage10-generation-resume-gates/` 下 `RESEARCH.md`/`DESIGN.md`/`IMPLEMENTATION.md`/`CHECKLIST.md` 共 4 个文件，均 noBOM（实测见 §6.1）；Step 8 时 DESIGN v1.1 互引 IMPLEMENTATION/CHECKLIST，IMPLEMENTATION 互引 CHECKLIST（CHECKLIST status=pending 符合 DC2）；P-389 后版本见 §7 |
| V-8.2 | RESEARCH 结论在 DESIGN 中使用 | 通过 | DESIGN §2.1 引用 RESEARCH §3.1.1/§3.1.2/§3.2.2/§3.2.5/§3.3/§6.4/§6.5；S-1..S-5 与 D-1..D-4 全覆盖 |
| V-8.3 | DESIGN 模块在 IMPLEMENTATION 中有对应实施 | 通过 | DESIGN §3.1→IMPLEMENTATION §4.1(S-1)；§3.2→§4.2(S-2)；§3.3→§4.3(S-3)；§3.4→§4.4(S-4)；§3.5→§4.5(S-5)；5/5 |
| V-8.4 | IMPLEMENTATION 功能点在 CHECKLIST 中有验收项 | 通过 | §4.1→C-1..C-6；§4.2→C-15..C-20；§4.3→C-10..C-14；§4.4→C-21..C-24；§4.5→C-7..C-9；§5→C-29；无遗漏 |
| V-8.5 | 派生需求已登记并单独验收 | 通过 | 本 CHECKLIST §3 R-D1..R-D7（Step 8 时）；P-389 实施新增 R-D8..R-D12 并回写 DESIGN §9.2 |
| V-8.6 | 术语与约束一致（无矛盾） | 通过 | `codegen_diag.json`/`steps.jsonl`/`resume`/`file_smoke`/`ladder_history` 在四文档同名同义；零新增依赖、不改 P-268/P-314/P-315/P-375/P-384/P-386/P-387 语义一致 |
| V-8.7 | 双向引用与相对链接 | 通过 | 四文档互引（RESEARCH↔DESIGN↔IMPLEMENTATION↔CHECKLIST）；`grandfather_gate` 实测 `grandfathered=0 expired=0 violations=0`（读数见 §6.1）；ADR-0010 内联于 [SPEC_PROCESS.md](../SPEC_PROCESS.md) §自包含口径（仓内无独立 ADR-0010 文件，按规范内联口径核验） |
| V-8.8 | 断言延续与拒绝方案一致 | 通过 | RESEARCH 的外部声明均按「摘要级/未抓全文」标注；DESIGN §5 拒绝方案（编辑协议/骨架/structured outputs/外部框架/学习 verifier）未被 IMPLEMENTATION/CHECKLIST 重开；无 RESEARCH→DESIGN 断言降级或矛盾 |
| V-8.9 | 低效排除表非空 | 通过 | IMPLEMENTATION §7 共 8 项排除措施，覆盖 S-1..S-5 |
| V-8.10 | 机械校验读数（本地） | 通过 | 实测读数见 §6.1 |

### 6.1 机械校验记录（Step 8 实测读数；P-389 终态读数见 §7.3）

| 校验 | 命令 | 读数 / 结论 |
|---|---|---|
| 文件/BOM | Python Path 检查 4 文档 | 4 文件均存在且 noBOM（`CHECKLIST.md`/`DESIGN.md`/`IMPLEMENTATION.md`/`RESEARCH.md`） |
| DC/链接校验 | `python scripts/spec/grandfather_gate.py` | `grandfathered=0 expired=0 violations=0` |
| step_enforce | `python scripts/spec/step_enforce.py` | `mode=batch pid=P-388 sessions=specwf-p388-generation-resume-gates`；`digest_bound=1`；exit 0 |
| step-gate | `python tools/spec_runner/spec_runner.py step-gate --session specwf-p388-generation-resume-gates --expect research design implement verify finalize` | `决策链一致 pass → exit 0`；`[REWORK] seq6/seq8 受控回边已受理`（文档阶段重入 verify，非真实返工） |
| verify-anchor | `python tools/spec_runner/spec_runner.py verify-anchor --session specwf-p388-generation-resume-gates` | `锚点 18 真实 / 0 硬性 / 0 软性`；`全部锚点真实 → exit 0` |
| 派生视图 | `python scripts/spec/console_gen.py --check`、`python scripts/spec/repo_stats.py --check` | 重跑 `console_gen` 后 `CONSOLE.md 与源一致`；`repo_stats: 一致（代码文件=428, 代码行=136213, 测试文件=319, 测试行=81214, P 批次=383）` |

## 7. P-389 Step 9 实测记录

### 7.1 TDD 红→绿与回归

| 项 | 命令 | 读数 |
|---|---|---|
| **红**（先写测试，未实现） | `python -m pytest tests/test_p388_generation_resume_gates.py -q` | collection **ImportError**（`cannot import name 'BLUEPRINT_START_FLOOR' from 'researchclaw.llm.limits'`，0.39 s） |
| **绿**（实现后） | 同上 | **25 passed**（3.26 s；S-1 6 / S-5 3 / S-3 5 / S-2 7 / S-4 4） |
| 相关回归 1（18 文件：p386/p387/p315/output_ladder/blueprint_persistence/blueprint_canonical/blueprint_size_budget/blueprint_yaml_repair/data_entry_contract/train_entry_contract/codegen_truncation/resume_handoff/step_journal/module_extraction_fallback/generation_budget_contract/progress_heartbeat/evidence_gate_hardening/p358） | `pytest ... -q` | **277 passed**（9.78 s） |
| 相关回归 2（14 文件：p384/stage10_probe_report/stage10_alignment/stage10_gates/p330_stage10_preflight/integration_probe/codegen_evidence/p303_codegen_invariants/universal_codegen_integration/context_budget/repair_guardrails_fixture/entrypoint_contract/p340_model_output_quality/stage_verdict） | `pytest ... -q` | **229 passed**（11.88 s） |
| C-24 连续性 | 只读核对 `executor.execute_stage`（`stage_dir = run_dir / f"stage-{int(stage):02d}"`）与 `runtime.attempt.attempts_dir`（`run_dir/attempts/stage-NN`）+ fixture | steps.jsonl 跨 attempt 共享；attempt 文件隔离目录；`test_stage_attempt_journal_continuity_fixture` 通过 |
| 全量测试 | `python -m pytest -q` | **5463 passed, 6 failed, 111 skipped**（258.23 s）；6 项均为本机既有环境失败：`test_hitl_advanced::test_shell_hooks`（WinError 193）、4×`test_memory_system`（Keras 3/tf-keras）、`test_sentinel_script_is_valid_bash`（Git Bash 路径转义），与本批无关 |

### 7.2 约束与回退核对

- 零新增第三方依赖：`pyproject.toml` 未改；新增代码仅用 stdlib（`subprocess`/`sys`/`tempfile`/`dataclasses`/`json`/`time`）与既有 PyYAML/`ModelLimits`/`steps.jsonl`/`agent_sandbox`。
- 宿主边界登记：`tests/boundary_registry.yaml` 新增 `S-067`（`CodeAgent._file_smoke_check#1`，category A / env inherit / owner P-106）；`tests/test_boundary_coverage.py` **17 passed**（R1/R2/R4 双向一致）。
- 未改 `exit_codes.py`/`RETRYABLE_EXIT_CLASSES`/`gate_registry`/pre-commit/CI；未改 P-268/P-314/P-315/P-375/P-384/P-386/P-387 语义。
- 开关验证：S-1 `BLUEPRINT_RESUME_ENABLED=False`（C-5）、S-2 `FILE_SMOKE_GATE="off"`（C-20）、S-3 `LADDER_START_POLICY_ENABLED=False`（C-14）、S-4 `resume_from_journal=False`（C-23）。
- 既有测试预期加性更新：blueprint `variant` 列表补 `final`（4 个测试文件）；P-387 `module_failures.jsonl` 期望行补 `failure_class="syntax_error"`（DESIGN §9.2 V-4/R-D11）。

### 7.3 门禁与 session 收口读数

- P-389 session `specwf-p389-generation-resume-gates` 5/5（research→design→implement→verify→finalize）；P-388 session 追加 seq10 verify + seq11 finalize 重绑（`metadata.rebind_reason` 在位）；P-389/P-388 末次 finalize 的 `evidence_digest` 均绑定四文档 sha256。
- `python scripts/spec/grandfather_gate.py` → `grandfathered=0 expired=0 violations=0`（exit 0）。
- `python scripts/spec/step_enforce.py` → `mode=batch pid=P-388,P-389 sessions=specwf-p388-generation-resume-gates,specwf-p389-generation-resume-gates features=arc-stage10-generation-resume-gates source=P-row`；`digest_bound=2`（exit 0）。
- `python tools/spec_runner/spec_runner.py step-gate --session specwf-p389-generation-resume-gates --expect research design implement verify finalize` → `决策链一致 pass → exit 0`；P-388 同命令 → `决策链一致 pass → exit 0`（`[REWORK] seq6/seq8/seq10 受控回边已受理`，文档阶段重入 verify）。
- `python tools/spec_runner/spec_runner.py verify-anchor --session specwf-p389-generation-resume-gates` → `锚点 10 真实 / 0 硬性 / 0 软性`；P-388 → `锚点 22 真实 / 0 硬性 / 0 软性`（均 exit 0）。
- `python scripts/spec/console_gen.py --check` → `CONSOLE.md 与源一致`；`python scripts/spec/repo_stats.py --check` → `一致（代码文件=428, 代码行=136925, 测试文件=320, 测试行=82352, P 批次=384）`。
- `python scripts/private_config_check.py` → exit 0；`python scripts/spec/ci_coverage_check.py` → `覆盖闭合：L=315，R=0，C=315`；`python scripts/spec/blackbox_check.py` → `module=ok(0.2s) console=skip`；`python scripts/code_agent_wiring_check.py` → `PASS (providers=claude_code,codex,llm)`。

## 8. Step 10 审查验收（ADD 审计与取证矩阵，P-389）

> 执行日期：2026-12-18；审计对象：DESIGN v1.3 §3/§4/§6 + P-389 工作区实现（基线 `07a955d`）；方法：ADD 四阶段（Iron Law：测试通过 ≠ 设计落地）+ 取证矩阵 E1-E5（规则 6）。审计只标记问题；修复后复审，审计结论不含 E5 推测。

### 8.1 ADD 四阶段结论

| 阶段 | 审计对象 | 结论 |
|---|---|---|
| Phase 0: Spec 质量门 | DESIGN §3.1-§3.5 / §4 / §6 | 通过：S-1..S-5 均有可测判据、接口签名、回退点与不变式；无「合理处理/适当时机」类不可审计措辞 |
| Phase 1: 完整性（design → code） | S-1..S-5 设计元素逐项对代码 | 5/5 单元落地；发现 2 项 P2 缺口（F-1、F-2）与 4 项 P3 口径差异（F-3..F-6）；无 P1 |
| Phase 2: 忠实度（双向对照） | 常量/字段/顺序/回落分支/诊断键 | 与 DESIGN §3/§4 一致；偏差 V-1..V-11 全部登记（V-1..V-7 Step 9，V-8..V-11 Step 10）；开关/未知 limits/observe/enforce/off 语义与设计一致 |
| Phase 3: 必要性（code → design） | 新增代码行为逐项回溯 | 无未受控派生行为：新增常量/helper/诊断字段均可回溯至 S-1..S-5 或偏差登记；无新增第三方依赖/门禁/退出码改动 |
| Phase 4: 语义（意图层） | 设计解决问题意图 | 满足：S-1 消除 p387 raw/canonical 摘要不一致并使重入 Phase 1 零模型调用；S-2 observe 不改变阶段结果、enforce 走 P-387 hard_contract；S-3 已知端点按角色起步且永不超 cap、unknown 维持 8192；S-4 失败不复用且不改 should_skip/退出码；S-5 happy path 也落盘且只含摘要 |

### 8.2 发现与处置（P1/P2/P3）

| # | 级别 | 发现 | 代码位置（工作区） | 设计条文 | 处置 / 复审 |
|---|---|---|---|---|---|
| F-1 | P2 | `role="repair"` 调用未进入 `ladder_history`（syntax repair 直接调 `_chat`，`ladder_start_for_role("repair")` 无调用点），与「仅记录历史」不符 | [code_agent.py](../../researchclaw/pipeline/code_agent.py#L2952-L2988) | DESIGN §3.3 | 已修复：syntax_repair 每组调用追加 `ladder_history` 条目（`role="repair"`、`start=budget`、`rungs`、`budget`、`truncated_count`、`calls`、`elapsed_sec`），不改预算/升级行为；新增 `test_repair_calls_record_ladder_history`；红 2 failed/24 passed → 绿 26 passed（复审通过） |
| F-2 | P2 | S-4 未单列每文件 `{attempts, last_failure_class, resumed}` 汇总键 | [code_agent.py](../../researchclaw/pipeline/code_agent.py#L2043-L2082) / Phase 2 | DESIGN §3.4 规则 3 | 登记偏差 V-8/R-D13：由 `module_failures[].failure_class` + `resume.files[].{hit,reason}` + `file_sizes` 等价表达；模块级 fail-fast（异常即抛）使 attempts 恒为 1，stage 级 attempt 记录在 `attempts/stage-NN/attempt-N.json`；不新增键以保持 C-21 断言与 schema 稳定 |
| F-3 | P3 | S-2 未复用 sandbox 工厂，使用 `stage_dir/agent_sandbox/smoke_*` 临时目录 + `sys.executable -c`（超时 15s；宿主边界登记 S-067） | [code_agent.py](../../researchclaw/pipeline/code_agent.py#L5559-L5599) | DESIGN §3.2 | 登记偏差 V-9/R-D14：需保证本地 Python 导入且生成文件可见，避免 Docker/远程工厂依赖；目录/超时沿用；边界双向登记 |
| F-4 | P3 | resume 解析走 `yaml.safe_load` 快速路径，仅失败时回落 `_parse_blueprint` | [code_agent.py](../../researchclaw/pipeline/code_agent.py#L1823-L1837) | DESIGN §3.1 步骤 4 | 登记偏差 V-10/R-D15：磁盘为 canonical `safe_dump` 产物，`safe_load` 与 `_parse_blueprint` 等价；`_is_valid_blueprint` 恒执行；C-3 覆盖无效 YAML 拒绝 |
| F-5 | P3 | `phase_timings` 未写 `phase25_sec`/`repair_sec` | `_phase1_blueprint` / `_phase2_sequential_generate` | DESIGN §3.5 | 登记偏差 V-11/R-D16：Phase 2.5/repair 无既有收口点位，未知省略而非伪造 0；已写 `phase1_sec`/`phase2_sec`/`per_file` |
| F-6 | P3 | smoke 失败 JSONL 行缺 `failure_class`（仅 `reason=file_smoke_failed`） | [code_agent.py](../../researchclaw/pipeline/code_agent.py#L5483-L5492) | S-4 失败分类一致性（C-21） | 已修复：JSONL 行补 `failure_class="file_smoke_failed"`；更新 `test_file_smoke_fail_on_generated_import_error` 断言；红→绿（复审通过） |

复审结论：P1 = 0；P2 未闭环 = 0（F-1 已修复，F-2 登记为接受偏差 V-8/R-D13）；P3 = 4（F-3/F-4/F-5 登记偏差，F-6 已修复）。Step 10 审计通过；C-31 现场验证列为未覆盖项（不以 E5 推测填充）。

### 8.3 取证矩阵（Step 10 审计报告标准节）

| 取证手段（等级） | 覆盖项 | 结果 |
|---|---|---|
| `python -m pytest tests/test_p388_generation_resume_gates.py -q`（E1） | C-1..C-24、F-1、F-6 | ✅ 26 passed（3.12 s；Step 9 红 collection ImportError → 绿 25 passed；Step 10 修复红 2 failed/24 passed（3.33 s）→ 绿 26 passed） |
| 13 文件回归（p386/p387/p388/blueprint_persistence/blueprint_size_budget/blueprint_yaml_repair/blueprint_canonical/output_ladder/step_journal/evidence_gate_hardening/boundary_coverage/p315/p384）（E1） | C-4、C-15..C-24、C-26 与 F-1/F-6 回归 | ✅ 176 passed（18.35 s） |
| 全量 `python -m pytest -q`（E1，Step 9 基线） | 全局无回归 | ✅ 5463 passed / 6 failed / 111 skipped（258.23 s）；6 项均为既有本机环境失败（hitl shell hook WinError 193、4×memory_system Keras 3、sentinel bash 路径转义）；Step 10 仅改 `code_agent.py` +20 行、测试 +42 行，已由上述 13 文件 176 passed 覆盖 |
| `git diff --stat` + `pyproject.toml` 未改（E1） | C-26/C-27 约束与回退 | ✅ 工作区新增差异仅 `code_agent.py`（+20 行）与 `test_p388_generation_resume_gates.py`（+42 行），基于已暂存 18 文件；无 `exit_codes.py`/`gate_registry`/pre-commit/CI 改动；开关默认值在位 |
| 运行时场景测试（E2，含边界轮：digest mismatch / invalid YAML / disabled / unknown limits / cap<floor / 超时 / 外部库缺失 / 缺符号 / enforce / off / failed 不复用） | C-1..C-24 与 S-1..S-5 不变式 | ✅ 26 例全过；场景选择理由：逐条覆盖 DESIGN §6 不变式的正例与反例边界 |
| 静态读码（E3 @基线 `07a955d` + 工作区改动） | S-1..S-5 落点、F-1..F-6 位置、`output_ladder`/`should_skip` 未改 | ✅ 位置见 §8.2 与 DESIGN §9.1；`limits.py` L161-177 `output_ladder` 与改动前一致 |
| 盲区扫描（E4，扫描范围：DESIGN §3.1-§3.5 全部条目 × 实现符号 × `codegen_diag`/`module_failures.jsonl` 字段） | 全部审计项 | **发现 6 项**（F-1..F-6；扫描范围如上，不作无遗漏主张；残余已登记偏差 V-8..V-11） |
| 门禁链（E1） | C-25/C-30 | ✅ 见 §8.4 终态读数 |
| C-31 C 站现场验证 | C-31 | ✅ 通过（2026-12-18，commit `73450bc` 部署 `~/arc-p389-src`；首轮 + 同目录直接重入复核读数见 §9） |

### 8.4 门禁终态读数（Step 10 收口）

- `python scripts/spec/grandfather_gate.py` → `grandfathered=0 expired=0 violations=0`（exit 0）。
- `python scripts/spec/step_enforce.py` → `mode=batch pid=P-388,P-389 sessions=specwf-p388-generation-resume-gates,specwf-p389-generation-resume-gates`；`digest_bound=2`（exit 0）。
- `python scripts/spec/step_enforce.py --base main docs/PROGRESS.md spec/arc-stage10-generation-resume-gates/DESIGN.md` → `mode=batch pid=P-384..P-389`；`digest_bound=6`（exit 0）。
- `python tools/spec_runner/spec_runner.py step-gate --session specwf-p388-generation-resume-gates --expect research design implement verify finalize` → `决策链一致 pass → exit 0`（seq6/8/10/12/14 受控回边受理）；P-389 同命令 → `决策链一致 pass → exit 0`（seq6/8 受控回边受理）。
- `python tools/spec_runner/spec_runner.py verify-anchor --session specwf-p388-generation-resume-gates` → `锚点 30 真实 / 0 硬性 / 0 软性`；P-389 → `锚点 18 真实 / 0 硬性 / 0 软性`（均 exit 0）。
- `python scripts/spec/console_gen.py --check` → `CONSOLE.md 与源一致`；`python scripts/spec/repo_stats.py --check` → `一致（代码文件=428, 代码行=136945, 测试文件=320, 测试行=82394, P 批次=384）`。
- `python scripts/private_config_check.py` → exit 0；`python scripts/spec/ci_coverage_check.py` → `覆盖闭合：L=315，R=0，C=315`；`python scripts/spec/blackbox_check.py` → `module=ok(0.3s) console=skip`；`python scripts/code_agent_wiring_check.py` → `PASS (providers=claude_code,codex,llm)`。

## 9. C-31 C 站现场验证记录（2026-12-18）

> 环境：C 站 `<C-STATION-HOST>`；部署树 `~/arc-p389-src`（commit `73450bc` 的 `git archive` 包）；run `~/arc-runs/p389-onsite-stage10`（复制自 p387 基线 run 并清空 `stage-10`、`attempts/stage-10`；stage-01..09 与 p387 同源）；`~/arc-venv/bin/python3`；`FILE_SMOKE_GATE="observe"`（默认）。日志 `p389-stage10.log`（首轮）与 `p389-direct-resume.log`（重入复核）。

### 9.1 首轮现场读数（`stage-10/codegen_diag.json` schema v2）

| 指标 | P-387 基线（`p387-onsite-stage10`） | P-389 现场（`p389-onsite-stage10`） | 变化 / 结论 |
|---|---|---|---|
| Stage 10 总耗时 | 11896.0 s（21:05:12→00:22:54） | 5462.2 s（10:55:20→12:25:47） | **-54.1%** |
| Phase 1（blueprint） | ~1856 s（21:05:12→21:36:08） | **1331.692 s**（`phase_timings.phase1_sec`） | -28.3% |
| Phase 2（逐文件生成） | ~4388 s（21:36:08→22:49:16） | **1233.817 s**（`phase_timings.phase2_sec`） | -71.9%（5 文件 vs 6 文件） |
| `phase_timings.per_file` | 无（无 diag） | config 29.258 / data 118.406 / models 462.368 / monitors 233.728 / main 390.051 s | 新增诊断 |
| blueprint ladder | 8192→32768→65536（日志 2 次重试；后 compact+segmented） | start=32768（floor），rungs [32768,65536]，truncated_count=1，calls=2，elapsed=1092.411 s；compact 采纳，5 文件 | 起步提升到 floor，重试 -1 |
| codegen ladder / sticky | 日志 7 次 codegen 截断重试（data 1/models 2/training 1/evaluate 1/main 2） | 6 条历史：config 8192、data 8192、models 8192→32768（truncated_count=1/calls=2）、monitors **32768**（sticky）、main **32768**（sticky） | 截断重试 2 vs 9（含 blueprint）；sticky 运行内生效 |
| blueprint final 摘要 | `retry` 行摘要 `d330a…` ≠ 磁盘 canonical `a9c99…`（失配） | `final` 行摘要 == 磁盘 `sha256:40ba91969bfaca15f55df7b83314afc9b06902bac791276f462dc2ebe1eec28d`（True；`architecture_spec.json` twin 存在） | **S-1 修复现场验证通过** |
| `codegen_diag.json` | 无 | 存在，`schema_version=2`；含 `phase_timings`/`ladder_history`/`resume`/`file_sizes`/`file_smoke`（本次无 `module_failures`/`syntax_*`） | **S-5 现场验证通过** |
| `file_sizes` / `blueprint_size.json` | 仅 planned 6 文件 | 5 文件均合并 `est_lines` + `actual_lines` + `est_tokens`（config 57/620、data 93/769、models 196/2194、monitors 378/3871、main 144/2554） | 实际规模可诊断 |
| `file_smoke`（observe） | 无 | 5/5 pass，elapsed 0.048 / 0.100 / 0.127 / 0.103 / 0.060 s；`module_failures.jsonl` 不存在 | **S-2 现场验证通过**（无顶层副作用异常） |
| Stage 10 结果 | `failed` / `exit_class=probe_contract`（monitor 契约） | `failed` / `exit_class=probe_contract`（monitors 未暴露 score/fit 契约） | 同因模型生成质量（blueprint 声明 5 个 monitor 类均缺 score/fit），**非 P-389 回归** |

### 9.2 重入复用现场复核（S-1 / S-4）

- 管道重跑 `--from-stage CODE_GENERATION` 会先把旧 `stage-10` 快照为 `stage-10_v1` 并重建空 `stage-10`，因此 runner 重跑不会触发 journal 复用（`resume.blueprint.reason=no_journal`，符合预期；原始首轮产物已备份 `stage-10.firstrun`）。
- 为验证断点复用，基于首轮 `stage-10.firstrun` 直接调用 `researchclaw.pipeline.stage_impls._code_generation._execute_code_generation`（绕过 runner 快照，同 config/run_dir）；结果落盘 `stage-10.direct-resume.codegen_diag.json`：
  - `resume.blueprint = {"hit": true, "reason": "digest_match"}`；`phase_timings.phase1_sec = 0.016` s（**零 LLM 调用**）。
  - `resume.files`：config.py / data.py / models.py / monitors.py 均 `hit=true, reason=digest_match`，`per_file` 各 0.001–0.003 s；`ladder_history=[]`（无新生成调用）。
  - main.py：journal 摘要 `sha256:fdf5d399877…` ≠ 磁盘 `sha256:be942eb2577…`（首轮 entrypoint 后置修复重写），未复用（摘要守卫生效，重新进入生成）；复核进程在 main.py 重新生成期间停止，未覆盖首轮 `stage-10` 产物（已恢复）。
- 首轮 `resume` 为 `blueprint: no_journal`、5 文件 `no_done`（全新 run），符合预期。

### 9.3 结论

- C-31 通过：S-1 最终入账/断点复用、S-2 observe smoke、S-3 能力感知起步 + sticky、S-4 失败隔离/摘要守卫、S-5 schema v2 诊断均在 C 站现场产出真实读数并与设计一致；Stage 10 总耗时较 p387 基线下降 54.1%，截断重试 9→2。
- 遗留观察：`FILE_SMOKE_GATE` 维持 `observe`（O-7）；`phase25_sec`/`repair_sec` 仍未写（V-11/R-D16）；C 站 Stage 10 最终仍因模型生成的 monitor 契约缺失在 probe 阶段失败（与 p387 同类问题，非本批范围）。

### 8.5 异构第二会话复核（2026-12-18，RULE-5）

> 由异构基座新会话独立复核 §8 审计记录与修复落位，不直接改写实现（单向权限）；发现以下观察项并如实登记。

| # | 级别 | 发现 | 处置 |
|---|---|---|---|
| F-H1 | P3 | repair 截断升级路径（首次 repair 截断 → 32768）的 `ladder_history` 条目（`rungs=[budget,32768]`）无专项测试断言；仅 E3 静态读码（`code_agent.py` L2959-2985）+ 既有 `test_repair_truncated_escalates_to_32768`（P-386）覆盖升级行为 | 观察项，不阻断；后续批可在该测试上补 `ladder_history` 断言 |
| F-H2 | P3 | compact/segmented/yaml_repair/size_split 等 blueprint 子调用沿用既有 `self._chat` 直调（P-314/P-315 原行为），不入 `ladder_history`；S-3 设计的历史记录面为 `_chat_with_ladder` 接口，子调用继承已记录父调用的 budget | 观察项，不阻断；如需完整 Phase 1 token 诊断可在后续批统一收口 |

异构复核取证（E1/E3）：F-1 修复在 `code_agent.py` L2959-2985 在位（`role="repair"` + rungs/预算/截断计数，升级行为未改）；F-6 修复在 L5488 在位；`test_repair_calls_record_ladder_history`（L1140）与 smoke `failure_class` 断言（L802）在位。复跑读数：新测试 **26 passed**（3.00 s）；13 文件回归 **176 passed**（14.66 s）；门禁链全绿（grandfather 0 violations / step_enforce digest_bound=2 与 --base main digest_bound=6 / step-gate×2 pass / verify-anchor 26+14 锚点全真实 / console、repo_stats（代码行=136945、测试行=82394）、ci_coverage L=315、private_config、wiring 均 exit 0）。复核结论：P1=0、P2 未闭环=0 维持；§8 审计记录与代码/测试实际一致，Step 10 验收维持通过。


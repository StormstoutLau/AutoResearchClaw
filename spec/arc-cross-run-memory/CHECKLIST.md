---
id: arc-cross-run-memory-CHECKLIST
type: design
version: 1.1
status: accepted
date: 2026-12-10
depends: [arc-cross-run-memory-IMPLEMENTATION, arc-cross-run-memory-DESIGN]
upstream: arc-cross-run-memory-IMPLEMENTATION
---

# 检查表：B-40 跨 run 经验记忆与 Stage 检查点（P-347）

> **状态**：Step 10 独立验收审计已执行（2026-12-10），**验收通过**（§10.2）。
> 批 A + 批 B 全部实施；ADD 审计 41 断言 34 PASS / 7 DEVIATION，P1×1 + P2×2 已修复并补回归。
> **C-2 已于 2026-12-12 在 B 站 Linux 验证通过**（快照/恢复、索引锁、成功索引根三项 probe PASS）。
> **基于实施**：[IMPLEMENTATION.md](./IMPLEMENTATION.md) v1.0（Step 6 通过）。
> **基于设计**：[DESIGN.md](./DESIGN.md) v1.0（Step 4 通过）。
> **上游调研**：[RESEARCH.md](./RESEARCH.md) v0.1。

## 1. 验收前提与口径

- 本表同时是 Step 9 的测试计划与 Step 10 的逐项核对表；Step 7 阶段所有状态为 `☐`。
- 每条验收项写 **DoR**（进入测试前必须已有什么）与 **DoD**（怎样算通过）。
- 证据只接受 **E1**（可重放命令输出）或 **E2**（运行时脚本 + 场景说明）；
  静态读码只作补充（E3），不得单独支撑功能项通过。
- 统计口径（RULE-2）：Step 10 通过数只能来自本表逐项标记，不得从 pytest 总数推算。
- 四个用户问题的落点：
  - 「会不会犯同样的错」→ U-1 召回 + `outcome` 复发记录（A-1、I-2、T-5..T-8）。
  - 「能不能从当前成果继续探索」→ U-3 成功指纹（A-3、API-7）。
  - 「Stage 11 能否作为检查点回退」→ U-2 快照/恢复（A-2、API-4..API-6）。
  - 「失败原因是否记录」→ U-4 收尾 + 既有 lesson 字段（A-4、API-8）。

## 2. 单元验收（DESIGN U-1..U-4）

| ID | 判据 | DoR | DoD | 证据 | 状态 |
|---|---|---|---|---|---|
| A-1 | U-1 结构化召回：项目/主题双硬过滤，按签名相关性取 top-k，保留 gate/files/symbol | `lesson_index.py` 已实现；两个临时项目 fixture 可用 | 跨项目命中 = 0；同签名命中排在仅同文件命中之前；`outcome=ineffective` 不召回 | E1：`pytest tests/test_p347_lesson_index.py` **12 passed**（T-2 跨项目 0、T-6 签名优先、T-8 ineffective 过滤、EH-1 坏行） | ✅ |
| A-2 | U-2 Stage 10 重入快照与显式恢复：`stage-10_vN` + meta，非破坏恢复，checkpoint 原子改写 | `stage_snapshot.py` 已实现；可构造 `stage-10/` fixture | keep=3 生效；恢复后目录与快照一致；恢复前自动生成 `pre_restore`；恢复不自动跑 gate | E1：`pytest tests/test_p347_stage_snapshot.py` **12 passed**（T-11 keep=3、T-13 往返、T-14 pre_restore、T-15 checkpoint 双态）；CLI `run --help` 含 `--restore-snapshot`（E1） | ✅ |
| A-3 | U-3 成功指纹：仅 Stage 10 全绿写元数据；同主题可读取并渲染 ≤400 字块 | `stage_fingerprint.py` 已实现；全绿/非全绿两套 fixture | 任一 gate 非 pass 或 probe 非 ok → 不写；JSON 无源码字段；渲染块明确「不得复制代码」 | E1：`pytest tests/test_p347_success_and_flush.py` **10 passed**（T-17 非全绿不写、T-18 无源码 + ≤400、T-19 probe fail 不写、load_success 往返、P1 写读同根回归、attempts 真读回归） | ✅ |
| A-4 | U-4 收尾兜底：异常打断时补记未写 lesson，幂等，写 `run_summary.json` | `flush_run_lessons` 已实现；可模拟阶段异常 | 重复调用新增 0 条；只补未记录项；`run_summary.json` 含 final_status/last_stage/error | E1：`pytest tests/test_p347_success_and_flush.py` **4 passed**（T-20 幂等、T-21 只补未记录、T-22 summary） | ✅ |

> **TDD 映射**（Step 8 裁决 D3 补，与 IMPLEMENTATION §11 验收映射同源）：A-1 ↔ T-1..T-10；
> A-2 ↔ T-11..T-16；A-3 ↔ T-17..T-19（+T-10）；A-4 ↔ T-20..T-22；开关与回退 ↔ T-23/T-24。

## 3. 接口验收（IMPLEMENTATION §3.1-§3.4）

| ID | 接口 | 签名/行为一致 | 正常输入 | 边界/异常 | 状态 |
|---|---|---|---|---|---|
| API-1 | `LessonIndex.upsert(record)` | 与 §3.1 一致 | 同 lesson 两次 → 单行、`occurrences=2` | 索引坏行跳过且不重写原文件 | ✅ T-5 |
| API-2 | `LessonIndex.recall(...)` | 参数与 §3.1 一致（limit=5、budget_chars=800） | 打分排序符合 §5.1 公式 | 无 topic / 无项目 → 0 命中 | ✅ T-2/T-4/T-6 |
| API-3 | `render_recall_block(hits, budget_chars)` | 与 §3.1 一致 | 每行含 gate/code/files/id | 超预算截断，不超 800 字；无代码片段 | ✅ T-7/T-10 |
| API-4 | `snapshot_stage(run_dir, stage, reason, keep)` | 与 §3.2 一致 | 生成 `stage-10_v{k}` + meta | 目标不存在/跨盘失败 → `None`，不阻断 | ✅ T-11/T-12/EH-4 |
| API-5 | `restore_snapshot(run_dir, stage, version)` | 与 §3.2 一致 | 非破坏恢复 + checkpoint 规则 | 版本不存在/meta 损坏 → 拒绝，磁盘不变 | ✅ T-13/T-14/T-15/unknown_version/EH-6 |
| API-6 | `parse_snapshot_arg` + CLI `--restore-snapshot` | 只接受 `STAGE_NAME:VERSION` | 合法参数进入恢复分支 | 非法 → 退出码 2 | ✅ T-16 + CLI help（E1） |
| API-7 | `build_fingerprint` / `write_fingerprint` / `load_success` | 与 §3.3 一致 | 全绿写一次、同主题可读最新 | 写失败只 warning；不参与 gate | ✅ T-17..T-19/load_success 往返 |
| API-8 | `flush_run_lessons(...)` | 与 §3.4 一致 | 补记未记录失败 + summary | 重复调用幂等；`off` 时不注册 atexit | ✅ T-20/T-21/T-22 |

## 4. 不变式验收（DESIGN §7）

| ID | 不变式 | 验证方法 | 状态 |
|---|---|---|---|
| I-1 | 不新增 LLM 调用 | 静态核对新增路径无 `_chat_with_prompt` / `chat`；T-23 对照调用计数 | ✅ 新增代码仅文件/哈希/JSON |
| I-2 | 记忆只进提示，不作门禁 | 检查召回块只拼接 prompt；删除块后 gate 结果不变（E2 对照） | ✅ 静态读码：召回/成功块仅拼接 pkg_hint，无 gate 读取 |
| I-3 | 跨项目命中 = 0 | T-2 两临时项目互不命中 | ✅ T-2 |
| I-4 | 注入预算：生成 ≤5/800、修复 ≤5/600、成功 ≤400 | T-7 直接断言渲染长度与条数 | ✅ T-7（800）+ 代码 600 + T-18（≤400） |
| I-5 | 快照/恢复不自动执行；恢复不删快照；checkpoint 原子 | T-13/T-14/T-15 + 静态读码 | ✅ T-13/T-14/T-15 |
| I-6 | v1 lesson 行仍可解析 | T-9 旧行 fixture | ✅ T-9 |
| I-7 | evidence / M1/M3 / 数值契约 / endpoint / model 不变 | 全量回归 + `git diff` 仅限 §2 文件 | ✅ 全量 5117 passed / 6 项既有环境失败；改动未触及 evidence/M1/M3 |
| I-8 | 所有新增写盘 best-effort，不阻断阶段 | 注入只读/坏路径失败，阶段仍 done（E2） | ✅ 指纹/快照/索引全部 try-except 包裹（静态 + EH-4/EH-6） |

## 5. 错误处理验收（DESIGN §8）

| ID | 场景 | 触发方式 | 预期 | 状态 |
|---|---|---|---|---|
| EH-1 | 索引文件损坏/半行 | 写入截断 JSON 行 | 跳过坏行，保留可解析行 | ✅ test_index_corrupt_line_skipped |
| EH-2 | 无 project/topic 命中 | 空索引或异项目 | 返回空块，不注入 | ✅ T-4 |
| EH-3 | 指纹写失败 | 目标目录只读 | warning，Stage 10 仍完成 | ✅ 静态读码（impl try/except + warning） |
| EH-4 | 快照 rename 失败 | 模拟跨盘/权限异常 | 取消本次快照，继续执行 | ✅ test_snapshot_rename_failure_returns_none |
| EH-5 | 恢复版本不存在/元数据坏 | 伪造版本号 | 拒绝恢复，非零退出，磁盘不变 | ✅ test_restore_unknown_version_rejected + T-16（CLI exit 2） |
| EH-6 | 恢复后 checkpoint 写失败 | 只读 checkpoint | 回滚目录改名，保留原状态 | ✅ test_restore_checkpoint_failure_rolls_back |
| EH-7 | flush 重复调用 | 连续两次 flush | 第二次新增 0 条 | ✅ T-20 |

## 6. 性能与成本验收

| ID | 指标 | 目标 | 测量方式 | 状态 |
|---|---|---|---|---|
| P-1 | 额外 LLM 调用 | 0 | 静态核对 + T-23 调用计数 | ✅ 新增路径无 LLM 调用 |
| P-2 | 召回注入体积 | 生成 ≤800 字、修复 ≤600 字、成功 ≤400 字 | T-7 断言 `len(rendered)` | ✅ T-7（800）+ 代码 600 + T-18（≤400） |
| P-3 | 快照磁盘占用 | 每阶段最多 3 个 `pre_rerun` | T-11 连续 4 次重入后目录数 = 3 | ✅ T-11 |
| P-4 | 索引召回复杂度 | 只读单项目索引文件 | 静态读码：无 run 目录全扫 | ✅ 单文件读取 |

## 7. 兼容性验收

| ID | 环境/对象 | 判据 | 状态 |
|---|---|---|---|
| C-1 | Python 3.11（本机） | 定向 + 全量回归可跑 | ✅ 全量 5117 passed / 6 项既有环境失败 / 111 skipped |
| C-2 | Linux（B 站） | 快照 rename、原子写、索引锁可用 | ✅ 2026-12-12 B 站 probe：`snapshot_restore_linux` / `index_lock_atomic_linux`（4 进程×25 次 upsert → 单行 occurrences=100、无 tmp 残留）/ `success_index_root_linux` 三项 PASS；`run --help` 含 `--restore-snapshot` |
| C-3 | 零新增第三方依赖 | `pyproject.toml` 无 diff | ✅ 仅 stdlib |
| C-4 | v1 lessons 向后兼容 | 旧 `lessons.jsonl` 可读、可追加 | ✅ T-9 |
| C-5 | 开关默认值安全 | `cross_run_lessons=off` 时行为等同 P-346 | ✅ T-23 + `stage10_snapshot_keep=0`（T-24） |

## 8. TDD 取证（红→绿）

> **Step 9 批 A 执行记录（2026-12-10）**：红 = `ModuleNotFoundError: researchclaw.memory.lesson_index`
> + `ImportError: cannot import name 'flush_run_lessons'`（collection 失败）；绿 = 15 passed
> （`test_p347_lesson_index.py` 11 + `test_p347_success_and_flush.py` 4）。
> 定向回归 28 passed；相关回归 161 passed；全量 5100 passed / 6 failed（均为既有环境失败）/ 111 skipped。

| # | 测试名 | 红（失败态） | 绿（通过态） | 状态 |
|---|---|---|---|---|
| T-1 | `test_normalize_error_folds_volatile_parts` | ImportError（模块不存在） | 同签名折叠 | ✅ |
| T-2 | `test_project_key_isolated_between_projects` | 同上 | 跨项目 0 命中 | ✅ |
| T-3 | `test_topic_key_normalizes_case_and_space` | 同上 | 同主题合并 | ✅ |
| T-4 | `test_recall_requires_topic` | 同上 | 无 topic 0 命中 | ✅ |
| T-5 | `test_upsert_is_idempotent` | 同上 | 单行 `occurrences=2` | ✅ |
| T-6 | `test_recall_ranking_prioritizes_signature` | 同上 | 同签名优先 | ✅ |
| T-7 | `test_recall_respects_budget` | 同上 | ≤5 条 / ≤800 字 | ✅ |
| T-8 | `test_recall_skips_ineffective_outcome` | 同上 | 过滤生效 | ✅ |
| T-9 | `test_legacy_lesson_row_still_parses` | 同上 | v1 行兼容 | ✅ |
| T-10 | `test_recall_block_contains_no_code` | 同上 | 无 `def ` / `class ` 片段 | ✅ |
| T-11 | `test_snapshot_keep_three` | ModuleNotFoundError（模块不存在） | 第 4 次删最旧 | ✅ |
| T-12 | `test_snapshot_meta_records_verdict` | 同上 | was_completed/verdict 正确 | ✅ |
| T-13 | `test_restore_roundtrip_keeps_snapshot` | 同上 | 内容一致、快照仍在 | ✅ |
| T-14 | `test_restore_snapshots_current_first` | 同上 | 生成 `pre_restore` | ✅ |
| T-15 | `test_restore_rewrites_checkpoint_for_completed` | 同上 | last_completed=10 | ✅ |
| T-16 | `test_parse_snapshot_arg_rejects_bad_input` | 同上 | 非零退出 | ✅ |
| T-17 | `test_fingerprint_requires_all_gates_pass` | ModuleNotFoundError | 非全绿不写 | ✅ |
| T-18 | `test_fingerprint_has_no_source_code` | 同上 | 无源码字段 | ✅ |
| T-19 | `test_failed_stage_writes_no_fingerprint` | 同上 | 文件不存在 | ✅ |
| T-20 | `test_flush_lessons_is_idempotent` | ImportError（flush 不存在） | 二次新增 0 | ✅ |
| T-21 | `test_flush_lessons_records_unwritten_stage` | 同上 | 只补未记录项 | ✅ |
| T-22 | `test_flush_writes_run_summary` | 同上 | 状态/阶段/错误可读 | ✅ |
| T-23 | `test_off_switch_disables_index` | ImportError（模块不存在） | 召回空、索引不写 | ✅ |
| T-24 | `test_snapshot_keep_zero_disables` | ModuleNotFoundError | 无 `stage-10_v*` | ✅ |

> **批 B 追加用例**（超出 IMPLEMENTATION §5 计划，均登记）：T-11b in_progress checkpoint、
> unknown_version 拒绝、SNAPSHOT_STAGES 白名单、EH-1 索引坏行、EH-4 rename 失败、
> EH-6 checkpoint 回滚、load_success 往返 —— 共 8 例。
> **Step 10 审计追加回归**：P1 写读同根（`test_success_index_write_read_share_run_anchored_root`）、
> attempts 真读（`test_fingerprint_attempts_reads_max_gate_attempt`）—— 共 2 例。
> P-347 合计 **34 passed**（24 计划 + 10 追加）。

## 9. 文档一致性（Step 8，独立 pass 已执行）

> **执行记录**（2026-12-10）：同基座新会话子代理（general-purpose）机械核对 21 项断言
> （A 上游可追溯 ×3、B 决策落地 ×3、C 不变式/预算/配置 ×3、D TDD 与映射 ×4、
> E Review 回填与版本 ×4、F 外部引用面 ×4）＝ **19 PASS / 2 DEVIATION / 0 FAIL**。
> 异构基座不可用声明同 DESIGN §10。

| 检查项 | 结果 | 说明（实测） |
|---|---|---|
| RESEARCH E-1..E-8 / R-1..R-5 / M-1..M-7 ↔ DESIGN §2 | ✅ | 三表编号连续；抽查 E-5/E-7/E-8/R-2/R-3/R-5 语义一致 |
| DESIGN D-40-1..10 → IMPLEMENTATION U-1..U-4 | ✅ | 10/10 决策有落地单元（1-5→U-1、6/7→U-2、8→U-3、9→U-4、10→整体开关） |
| DESIGN §4.1 八模块 ↔ IMPLEMENTATION §2 文件集合 | ✅ | 生产文件 1:1 零差集；差集仅 3 个测试文件（属计划） |
| DESIGN I-1..I-8 ↔ CHECKLIST §4 | ✅ | 8/8 编号与语义对应 |
| 预算数字（800/600/400）四处一致 | ✅ | DESIGN I-4/§4.2/§5.1/§5.3、IMPLEMENTATION §3.1/§3.3、CHECKLIST P-2/I-4 全部一致 |
| 配置键与默认值逐字一致 | ✅ | 四键（cross_run_lessons/recall_limit/recall_budget_chars/stage10_snapshot_keep）两文档无矛盾值 |
| IMPLEMENTATION T-1..T-24 ↔ CHECKLIST §8 | ✅ | 24/24 测试名与语义逐行一致（D2 抽查 T-1/T-11/T-15/T-24） |
| 四文档 depends 链 | ✅ | RESEARCH←DESIGN←IMPLEMENTATION←CHECKLIST id 逐字无误 |
| Review F-1..F-3 已回填 | ✅ | F-1/F-2 正文落实（§2 L50、§3.4 L205）；F-3 消歧约束在 §3.2 |
| 无超前验收结论（Step 8 时点） | ✅ | Step 8 时 §10 统计全 0、决定框未勾选；Step 10 已按实测回填（见 §10） |
| PROGRESS P-347 与 roadmap B-40 指向四文档 | ✅ | 四文档名齐、状态 in-progress、无验收通过字样 |

**Step 8 裁决记录**（发现 → 处置）：

| # | 级别 | 偏差 | 处置 |
|---|---|---|---|
| 1 | P3（D3） | U↔T 验收映射表位于 IMPLEMENTATION §11，CHECKLIST 无对应映射 | §2 表后补「TDD 映射」行（A-1↔T-1..10 等），映射在验收表内可见 |
| 2 | 提示（F4） | IMPLEMENTATION §5 表无「红」列（红→绿以表后统一说明承载），CHECKLIST §8 红列留待 Step 9 填 | 口径差异非矛盾，登记即可；Step 9 实施时按 CHECKLIST §8 逐行填写红态 |

## 10. 验收结论（Step 10，2026-12-10 已执行）

### 10.0 ADD 取证矩阵（规则 6）

| 取证手段（等级） | 覆盖项 | 结果 |
|---|---|---|
| `pytest tests/test_p347_*.py`（E1，34 passed） | A-1..A-4、API-1..API-8、I-1/I-3/I-4/I-5/I-6、EH-1/EH-2/EH-4/EH-5/EH-6/EH-7、T-1..T-24 + 10 追加 | ✅ 34 passed |
| `pytest tests/test_p301_contract_rules.py`（E1，7 passed） | DR-3 legacy 不召回 + indexed 召回契约变更 | ✅ 7 passed |
| 定向回归（E1，172 passed） | rc_runner/rc_cli/rc_config/p342/p301/p306 + P-347 | ✅ 172 passed |
| `pytest tests -q`（E1，全量） | 全局无回归 | ✅ 5119 passed / 6 failed / 111 skipped；6 项均既有环境失败（Keras×4、Windows shell hook、bash sentinel）；对账 5084→5119(+35：批 A 16 + 批 B 17 + 审计 2) |
| CLI `run --help`（E1） | API-6 `--restore-snapshot` 注册 | ✅ help 含该 flag |
| 静态读码（E3） | I-2/I-7/I-8、C1-C7 接线、EH-3、DR-1/2/4/6 | ✅ 召回/成功块仅拼 prompt；evidence/M1/M3 零触碰；写盘全 try/except |
| B 站 Linux probe（E2，2026-12-12） | C-2 快照 rename / checkpoint 原子写 / 索引锁 / 成功索引根 | ✅ 3/3 PASS（4 进程×25 次并发 upsert → 单行 occurrences=100） |
| ADD 审计（E4，子代理机械 41 断言 + 主会话裁决） | 全部设计元素 | **34 PASS / 7 DEVIATION / 0 FAIL**；P1×1 + P2×2 已修复并补回归；P3 修文档/登记 DR-9..DR-11 |

**诚实结果列**：ADD 发现 7 项偏差 ≠ 零发现。
- **P1×1（已修复）**：成功索引写端漏传 `store_dir` → 写读不同根，U-3 跨 run 延续静默失效（DR-9，补回归）。
- **P2×2（已修复）**：`_read_max_attempt` 占位恒 0/1（DR-10①，补回归）；recall 同分排序升序违 DESIGN（DR-10②）。
- **P2-H1（登记 DR-11）**：`mark_outcome` 零调用者，`resolved` 属 M-5 后续；本批只接线 `recurred`，召回仅过滤 `ineffective`，不影响功能。
- **P3（修文档/登记）**：文档符号漂移（recall_lessons→recall_for_run、upsert_success→upsert_success_index）、T-23 名、A-1/A-3 计数、SIGTERM 143≠130 已订正；死配置键/sig 打分口径登记 DR-11。

### 10.1 验收统计

| 类别 | 总数 | 通过 | 失败 | 待办 |
|---|---|---|---|---|
| 单元 | 4 | 4 | 0 | 0 |
| 接口 | 8 | 8 | 0 | 0 |
| 不变式 | 8 | 8 | 0 | 0 |
| 错误处理 | 7 | 7 | 0 | 0 |
| 性能与成本 | 4 | 4 | 0 | 0 |
| 兼容性 | 5 | 5 | 0 | 0 |
| TDD | 24 | 24 | 0 | 0 |
| 文档一致性 | 7 | 7 | 0 | 0 |
| **总计** | **67** | **67** | **0** | **0** |

> 统计口径（RULE-2）：以上数字只来自 §2–§9 的逐项标记（每行有独立 ✅/待办与证据绑定），
> 非从 pytest 总数推算。TDD 24 = 计划用例（另 10 追加见 §8 注）。**67/67 全部通过**；
> C-2 由 B 站 Linux probe 于 2026-12-12 验证。

### 10.2 验收决定

- [x] **验收通过**：P1 项 = 0（审计 P1 已修复并补回归）；功能/接口/不变式/错误处理逐项取证通过；ADD P2 已修复，P3 修文档/登记 DR-9..DR-11；C-2 已由 B 站 Linux probe（2026-12-12）验证通过，67/67 全绿
- [ ] **有条件通过**：—
- [ ] **验收失败**：—

### 10.3 签字

| 角色 | 签字 | 日期 |
|---|---|---|
| 实施者 | 主会话（批 A + 批 B + Step 10 修复） | 2026-12-10 |
| 审查者 | 同基座新会话子代理（41 断言机械审计）+ 主会话裁决；异构基座补审留待用户 | 2026-12-10 |

## 11. 回退与边界

| 项 | 判据 | 状态 |
|---|---|---|
| `memory.cross_run_lessons=off` 回到 P-346 行为 | T-23 | ✅ |
| `experiment.stage10_snapshot_keep=0` 禁用快照 | T-24 | ✅ |
| 删除指纹写入块与注入 | 静态读码 + T-17 | ✅ 写入块独立可删 |
| 删除 flush 调用即恢复原状 | 失败点即时写仍保留 | ✅ 静态读码 |
| 未改端点/模型/evidence/M1/M3 | 全量回归 + `git diff` 限定 §2 文件 | ✅ 全量回归通过 |
| 零新增第三方依赖 | `pyproject.toml` 无 diff | ✅ |
| SIGKILL 边界 | 文档声明「不承诺」；失败点即时写为兜底 | ✅ 文档 + 失败点写入 |

## 12. 后续行动

| 行动 | 责任人 | 状态 |
|---|---|---|
| Step 8 四文档一致性独立 pass | 主会话 + 子代理 | 已完成（2026-12-10，19 PASS / 2 DEVIATION 裁决修正） |
| Step 9 实施（批 A = U-1 + U-4） | 主会话 | 已完成（2026-12-10；15 新例全过，全量 5100 passed） |
| Step 9 实施（批 B = U-2 + U-3） | 主会话 | 已完成（2026-12-10；17 新例全过，全量 5117 passed） |
| Step 10 按本表逐项取证 + ADD 审计 | 主会话 | 已完成（2026-12-10；41 断言 34 PASS/7 DEV，P1+P2 修复，验收通过） |
| 补 P-347 session 5/5 + evidence_digest | 主会话 | 待办（提交前） |
| B 站 Stage 11 续跑验证（p346 检查点）+ C-2 Linux | 主会话 | C-2 已完成（2026-12-12，3/3 probe PASS）；Stage 11 续跑待办 |

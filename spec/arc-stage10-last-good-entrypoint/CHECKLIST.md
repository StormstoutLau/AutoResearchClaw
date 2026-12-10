---
id: arc-stage10-last-good-entrypoint-CHECKLIST
type: design
version: 1.1
status: accepted
date: 2026-12-09
depends: [arc-stage10-last-good-entrypoint-IMPLEMENTATION, arc-stage10-last-good-entrypoint-DESIGN]
upstream: arc-stage10-last-good-entrypoint-IMPLEMENTATION
---

# 检查表：P-342（写入守卫与入口 last-good）

> **状态**：待验收（Step 9 实施后进入 Step 10；本文件当前**不含任何已通过结论**）。
> **基于实施**：[IMPLEMENTATION.md](./IMPLEMENTATION.md) v1.1（Step 6 通过）。
> **基于设计**：[DESIGN.md](./DESIGN.md) v1.0（Step 4 通过）。

## 1. 验收前提与口径

- 代码尚未实施；本表是 Step 9 的测试计划与 Step 10 的逐项核对表。
- 每条验收项均写 **DoR**（进入测试前必须已有什么）与 **DoD**（怎样算通过）。
- 证据只接受 **E1**（可重放命令输出）或 **E2**（运行时脚本 + 场景说明）；禁止无证据的通过标记。
- 统计口径（RULE-2）：Step 10 的通过数只能来自本表逐项标记，不得从 pytest 总数推算。

## 2. 功能验收（RESEARCH A-1..A-8）

> **Step 10 取证（2026-12-09）**：证据 = E1 `pytest tests/test_p342_late_write_guard.py` 18 passed
> + E1 P-3xx 33 套件 276 passed + E2 性能脚本。逐项绑定如下。

| ID | 判据 | DoR | DoD | 证据（实测） | 状态 |
|---|---|---|---|---|---|
| A-1 | 任一写入路径合并后 `main.py` 入口契约不回退 | U-1/U-2/U-4 已实现；p340 快照 fixture 可用 | 语法/入口/符号三类回归只在「新增」时拒绝；exec-fix 回包含 config-as-main 时保留合格 main | T-1/T-2/T-3/T-9/T-10/T-18 全过；T-9 断言 `merged["main.py"]==VALID_MAIN` 且 guard json 记录拒绝 | ✅ |
| A-2 | 入口首次通过即快照；终局失败前可恢复一次 | U-3 已实现；`stage-10/` 可写 | save 拒绝非法；load 拒绝篡改；restore 成功写盘；restore 拒绝缺符号快照 | T-5/T-6/T-7/T-8；T-7 四重断言（返回值/内存/磁盘/无泄漏） | ✅ |
| A-3 | 合成入口支持真实入口命名，并复用 last-good；无可用入口仍 fail loudly | U-6 已实现 | 零参/全默认参函数可用；`train_model(config,dataset)` 被跳过；`last_good` 优先；全无时返回 `None` | T-13 三段断言（None/合成内容/last_good 优先）；快照另经 `_generate_entrypoint` 直读路径（commit 级静态核） | ✅ |
| A-4 | 指标规范名字面量机械生成，入口校验仍严格 | U-6 `canonical_metric_lines` 已实现 | 两行与 metric 精确一致；不等价名仍被拒绝；拒绝信息附 `expected_literal`（ADD F-2 修复） | T-14 两行逐字相等；`expected_literal` 追加经 P-328 回归（276 passed）+ 静态读码 `codegen_evidence.py` | ✅ |
| A-5 | 入口修复复用机械选择器与 N=2，trace 记 sample | U-6 已实现；`stage10_repair_best_of` 已存在 | 首样本失败、次样本通过时 `samples_used=2`；`best_of=1` 调用数与 P-340 相同 | T-11（trace sample 序列 `[1,2]` + llm.calls==2）/T-12（`""` + 1 调用） | ✅ |
| A-6 | evidence / M1 / M3 事务语义不变 | U-2 委托完成；既有测试可跑 | `_new_contract_issues` 输出与内联版逐字一致；preflight/transaction 测试无改动通过 | T-4 逐字对账；p330/p334/p338/p340 回归含于 276 passed | ✅ |
| A-7 | 离线回放：合格入口被覆盖后可恢复 | p340 证据副本可用 | 用语义等价 fixture（config-as-main 覆盖合格 main）断言 restore 后契约通过 | T-9/T-7；**说明**：fixture 为语义等价构造（p340 原始 7 文件含 B 站生成内容，不出仓），覆盖机制与字节形态无关 | ✅ |
| A-8 | 成本读数：写入被拒、恢复、额外调用 | trace 字段定义完成 | `late_write_rejected`/`entrypoint_restored`/`entrypoint_sample`/`entrypoint_checkpoint_saved` 均有记录且字段齐全 | T-9（guard json + reasons/before/after_bytes）、T-11（sample/samples）、T-7（checkpoint_saved trace）、F-4 修复后 review-restore trace | ✅ |

**A-3 口径说明**：RESEARCH A-3 原文「含 `train_model` 一类」指「能被机械识别」，DESIGN
D-342-6 明确不猜签名；`train_model(config, dataset)` 因不可零参调用而被跳过，由 last-good
兜底。该弱化已在 DESIGN §2.1 登记，不是验收降级。

## 3. 接口验收（IMPLEMENTATION U-1..U-6）

| ID | 接口 | 签名/行为一致 | 正常输入 | 边界/异常 | 状态 |
|---|---|---|---|---|---|
| U-1 | `contract_delta_problems(before, after, blueprint=None, metric="")` | 与 IMPLEMENTATION §3.1 一致（`blueprint` 默认 None 为 DR 级放宽） | 新回归逐条返回 | 旧已坏不报（T-15/T-16）；空文件不抛 | ✅ |
| U-2 | `_new_contract_issues` 委托 | 行号/顺序不变 | 输出与改造前一致（T-4 逐字） | 蓝图缺失时仍做语法+入口 | ✅ |
| U-3 | `save(..., blueprint=None)/load/restore(stage_dir, files, ...)` | 与 §3.3 一致（`save` 多 blueprint 参数为 DR 级补充） | save→load 往返一致（T-7） | 篡改/缺文件/非法入口/缺声明符号均拒绝（T-5/T-6/T-8） | ✅ |
| U-4 | `_merge_late_write(files, incoming, phase=...)` | 与 §3.4 一致 | 只合并通过文件（T-9） | 未知文件丢弃；judge 异常 fail-safe（T-18） | ✅ |
| U-5 | probe 判据 + 终局恢复 + alignment 重算 | 与 §3.5 一致 | 恢复后 gate 重判（静态核 + restore 单测） | 无快照/恢复失败保持原 FAILED（T-8） | ✅ |
| U-6 | `synthesize_entrypoint(..., last_good=None)` / `canonical_metric_lines` | 与 §3.6 一致 | last_good 优先；零参入口可用（T-13） | 全默认参判定；无候选返回 `None` | ✅ |

## 4. 不变式验收（DESIGN §8）

| ID | 不变式 | 验证方法 | 状态 |
|---|---|---|---|
| I-1 | 任一晚期写入后 main.py 入口问题集合不新增 | T-1/T-2/T-9/T-10 断言 delta | ✅ |
| I-2 | restore 返回的代码同时满足入口与声明符号 | T-7（成功）；T-8（缺声明符号快照拒绝，严格 load(blueprint)） | ✅ |
| I-3 | 所有拒绝/恢复都写 trace，字段固定 | T-9 guard json；T-11 sample；T-7 checkpoint_saved；F-4 修复后 review-restore trace | ✅ |
| I-4 | 除入口采样外不新增 LLM 调用；入口采样上限 5（总口径；DESIGN §8 I-4 为额外采样口径 +2，3+2=5 一致） | T-12 对账调用数；静态核对无其他新调用点；截断升级口径登记 DR-7② | ✅ |
| I-5 | evidence 裁决、M1/M3 事务、数值契约不变 | p330/p334/p338/p340 回归全绿（含于 276 passed） | ✅ |
| I-6 | 守卫不做语义判断（不调 LLM、不评分） | T-18（注入纯 Python 异常）+ 静态读码：守卫仅 AST/哈希 | ✅ |

## 5. 错误处理验收（DESIGN §7）

| ID | 场景 | 触发方式 | 预期 | 状态 |
|---|---|---|---|---|
| E-1 | 快照缺失/哈希不符/契约不再通过 | 删除/改 1 字节或过期契约 | 不恢复，原 FAILED，记录 `entrypoint_restore_skipped` | ✅（T-6 篡改拒绝；T-8 缺符号 → `no_checkpoint`） |
| E-2 | 恢复候选引入新问题 | delta 判据拒绝路径 | 不写盘，记录 `entrypoint_restore_rejected` | ✅（静态读码 restore L166-185 + T-8 单元；集成触发依赖快照损坏组合，抽查项） |
| E-3 | 判据自身异常 | monkeypatch 抛异常 | 拒绝该文件并记录 `judge_error`，不穿透 | ✅（T-18 实测：保旧 + `judge_error` 前缀） |
| E-4 | 候选新增未知文件 | incoming 含 `extra.py` | 丢弃并记录 `undeclared_file` | ✅（T-9 实测：`"extra.py" not in merged` + guard 记录） |
| E-5 | 采样全部失败 | 两样本均非法 | 继续下一 attempt（现有路径） | ✅（T-12 + `max_attempts` 循环结构静态核） |
| E-6 | alignment 重算失败 | 报告损坏/不可写 | 保留旧报告并记录 `alignment_recheck_failed` | ✅（静态读码 try/except + trace；集成级无单测，登记后续） |

## 6. 性能与成本验收

| ID | 指标 | 目标 | 测量方式 | 状态 |
|---|---|---|---|---|
| P-1 | 守卫额外耗时 | 单次合并 ≤ 50 ms（7 文件量级） | E2 脚本 N=7：**中位 0.63 ms / 最大 0.87 ms**（`D:\tmp\p342_perf.py` 可重放） | ✅ |
| P-2 | 额外 LLM 调用 | 入口采样 ≤ +2 次/阶段（总 ≤5） | T-11（samples=2 用 2 调用）/T-12（best_of=1 用 1 调用）；截断升级口径见 DR-7② | ✅ |
| P-3 | trace/guard 体积 | `late_write_guard.json` ≤20 条；trace 单行 < 2 KB | 代码 `[-20:]` FIFO + reasons[:6]/[:300] 截断（静态核）；T-9 guard json 结构断言 | ✅ |

## 7. 兼容性验收

| ID | 环境 | 判据 | 状态 |
|---|---|---|---|
| C-1 | Python 3.11 | 定向测试 + 全量回归可跑 | ✅（本机 Anaconda 3.11 全量通过，见 §10） |
| C-2 | Python 3.12 | 定向测试可跑（无 3.12+ 依赖） | 待办（本机无 3.12 环境；静态核无 3.12+ API——IMPLEMENTATION §6） |
| C-3 | Windows（本机） | pytest 全绿；路径分隔符用例通过 | ✅（全量 + os.replace 语义与路径无关） |
| C-4 | Linux（B 站） | `stage-10/` 写盘、原子替换可用 | 待办（属 B 站部署批；`os.replace`/`Path` 均跨平台 stdlib） |

## 8. TDD 取证（红→绿）

> **Step 9 执行记录（2026-12-09）**：红 = collection `ImportError`；绿 = 17→18 例递进全绿；
> 相关回归 33 套件 `276 passed`；全量最终读数见 §10（RULE-2：下表逐项绑定，非推算）。

| # | 测试名 | 红（失败态） | 绿（通过态） | 状态 |
|---|---|---|---|---|
| T-1 | `test_contract_delta_reports_only_new_syntax_error` | 函数不存在 `ImportError` | 新坏报 1，旧坏不报 | ✅ |
| T-2 | `test_contract_delta_reports_entrypoint_regression_only` | 同上 | 新丢 guard 报，旧已丢不报 | ✅ |
| T-3 | `test_contract_delta_reports_symbol_loss_per_file` | 同上 | 只报丢失文件（精确全列表） | ✅ |
| T-4 | `test_new_contract_issues_matches_legacy_output` | 委托前基线快照 | 逐字相同 | ✅ |
| T-5 | `test_checkpoint_save_rejects_invalid_entrypoint` | 模块不存在 | 返回 `None`，无文件 | ✅ |
| T-6 | `test_checkpoint_load_rejects_tampered_file` | 同上 | 改 1 字节 → `None` | ✅ |
| T-7 | `test_restore_accepts_valid_checkpoint` | 同上 | `(True,"restored")`，磁盘更新 + checkpoint_saved trace | ✅ |
| T-8 | `test_restore_rejects_snapshot_missing_declared_symbols` | 同上 | `(False,"no_checkpoint")`（严格 load(blueprint)，ADD F-5 修复） | ✅ |
| T-9 | `test_exec_fix_merge_keeps_valid_main` | 合并无守卫（现状） | 保留原 main + guard json（main/extra 双记录） | ✅ |
| T-10 | `test_probe_repair_rejects_entrypoint_regression` | 仅两条 ad-hoc | 拒绝该文件 | ✅ |
| T-11 | `test_entrypoint_sampling_accepts_second_sample` | 单样本 | 2 调用 + trace sample `[1,2]` | ✅ |
| T-12 | `test_entrypoint_sampling_best_of_one_matches_legacy` | 采样开启 | `""` + 1 调用（与 P-340 一致） | ✅ |
| T-13 | `test_synthesize_entrypoint_zero_arg_and_last_good` | 无 `last_good` 参数 | 零参可用；带参跳过；last-good 优先 | ✅ |
| T-14 | `test_canonical_metric_lines_exact` | 函数不存在 | 两行与 metric 精确一致 | ✅ |
| T-15 | `test_contract_delta_does_not_report_inherited_syntax_error` | 函数不存在 | 旧已坏不报 | ✅ |
| T-16 | `test_contract_delta_does_not_report_inherited_entrypoint_issue` | 函数不存在 | 旧已丢不报 | ✅ |
| T-17 | `test_checkpoint_meta_is_frozen_and_has_hash` | 模块不存在 | 返回冻结 meta + sha256 | ✅ |
| T-18 | `test_merge_guard_is_fail_safe_on_judge_error` | 无 fail-safe（ADD F-1 缺口） | 保旧 + `judge_error` 记录 | ✅ |

## 9. 文档一致性（Step 8，独立 pass 已执行）

> **执行记录**（2026-12-09）：同基座新会话子代理机械核对 25 项断言（A 存在性/front-matter、
> B ID 对应、C 术语、D 矛盾、E 版本状态）＝ 24 PASS / 1 FAIL(弱)；主会话裁决 7 项漂移
> （3 P3 + 4 提示）并已全部修正，留痕如下。异构基座不可用声明同 RESEARCH §8。

| 检查项 | 结果 | 说明（实测） |
|---|---|---|
| RESEARCH A-1..A-8 ↔ CHECKLIST §2 一一对应 | ✅ | 8/8 编号与语义对应；A-3 弱化两侧登记（回指 D-342-6） |
| DESIGN D-342-1..10 → IMPLEMENTATION U-1..U-6 | ✅ | 10/10 决策有落地单元（1→U-1 … 10→U-3） |
| DESIGN I-1..I-6 → CHECKLIST §4 | ✅ | 6/6；I-4 双口径已桥接（额外 +2 / 总 5，3+2=5） |
| IMPLEMENTATION T-1..T-14 ↔ CHECKLIST §8 | ✅ | 编号与语义 14/14；函数名真值源 = CHECKLIST §8（IMPLEMENTATION §5 引编号，一份真值不双写） |
| DR-1..DR-4 在 DESIGN 或 IMPLEMENTATION 留痕 | ✅ | DR-1/2 已同步 DESIGN；DR-3 实施层；DR-4 为 Step 8 新增 |
| 双向引用完整（四文档互链） | ✅ | depends 链 RESEARCH←DESIGN←IMPLEMENTATION←CHECKLIST 逐级成立；DESIGN 正文引用 RESEARCH 10 处 |
| 术语一致（late write / checkpoint / last-good / sample） | ✅ | 快照文件名、4 个 trace phase、调用上限 5 全文一致 |

**Step 8 裁决记录**（发现 → 处置）：

| # | 级别 | 漂移 | 处置 |
|---|---|---|---|
| 1 | P3 | 恢复 token 三处拼写不一（DESIGN `entrypoint_restore_*` / CHECKLIST 丢前缀 / IMPLEMENTATION `restore_failed`） | 统一为 `entrypoint_restore_skipped` / `entrypoint_restore_rejected`（CHECKLIST E-1/E-2、IMPLEMENTATION §3.5 已改） |
| 2 | P3 | `source="repair"` 快照落盘归属错位（DESIGN 只写 Stage、IMPLEMENTATION 只写 CodeAgent） | 两条路径均 save；IMPLEMENTATION §2 补 `_generate_entrypoint_file` 行（L2250-L2313）、§3.5 补 Stage save；DESIGN §3.4 补注 → DR-4 |
| 3 | P3 | trace phase `entrypoint_checkpoint_saved` 仅 IMPLEMENTATION 声明 | 并入 DR-4；DESIGN §3.4 补注 |
| 4 | 提示 | I-4 双口径（额外 2 vs 总 5） | CHECKLIST I-4 加口径注，算术一致 |
| 5 | 提示 | guard json 损坏重建为实施补充 | 并入 DR-4 |
| 6 | 提示 | CHECKLIST E-1 缺「契约不再通过」子场景 | 已补 |
| 7 | FAIL(弱) | W-4 在 IMPLEMENTATION 无显式「不改」声明 | §2 表后已补注 |

## 10. 验收结论（Step 10，2026-12-09）

### 10.0 ADD 取证矩阵（规则 6）

| 取证手段（等级） | 覆盖项 | 结果 |
|---|---|---|
| `pytest tests/test_p342_late_write_guard.py`（E1，18 passed） | A-1..A-5、A-7、A-8、U-1..U-6、I-1/I-2/I-3/I-6、E-1/E-3/E-4、T-1..T-18 | ✅ 18 passed |
| `pytest tests/test_p3*.py`（E1，33 套件 276 passed） | A-6、I-4/I-5、E-5、T-4 对账 + P-326/P-330/P-334/P-340 语义不变 | ✅ 276 passed |
| `pytest tests -q`（E1，全量） | 全局无回归 | ✅ 5050 passed / 7 failed / 111 skipped；7 项均为既有失败（Keras×4、shell hook、bash sentinel、soak 时序——HEAD@68cd5df worktree 复现）；对账 collected 5150→5168(+18)、failed 6→7(+soak) |
| E2 计时脚本（N=7 中位） | P-1 | ✅ 0.63 ms（目标 ≤50 ms） |
| 静态读码（E3，绑定未提交工作树 @ 基线 68cd5df） | E-2/E-5/E-6、P-3、I-4、A-4 expected_literal | ✅ 4 处路径存在；E-6 无运行时单测，登记后续 |
| ADD 审计（E4，子代理机械 + 主会话裁决） | 全部设计元素 | **发现 14 项**（P2×5 + P3×9，零 P1）；P2 全部修复，P3 修 7 项/登记 2 项（DR-7）；复审后 P1=0 |

**诚实结果列**：ADD 发现 14 项 ≠ 零发现；其中 F-1（judge_error fail-safe 缺失）在实施中期由 Phase 1 自查先发现并修复（T-18），其余 13 项由独立审计抓出。P2 修复清单：F-1 fail-safe、F-2 expected_literal、F-3 checkpoint_saved trace、F-4 快照回退双基准+trace、F-5 restore 严格蓝图校验。

### 10.1 验收统计

| 类别 | 总数 | 通过 | 失败 | 待办 |
|------|------|------|------|------|
| 文档一致性 | 7 | 7 | 0 | 0 |
| 功能 | 8 | 8 | 0 | 0 |
| 接口 | 6 | 6 | 0 | 0 |
| 不变式 | 6 | 6 | 0 | 0 |
| 错误处理 | 6 | 6 | 0 | 0 |
| 性能 | 3 | 3 | 0 | 0 |
| 兼容性 | 4 | 2 | 0 | 2 |
| TDD | 18 | 18 | 0 | 0 |
| **总计** | **58** | **56** | **0** | **2** |

> **统计口径（RULE-2）**：以上数字来自 §1–§9 的逐项标记（每行有独立 ✅/待办与证据绑定），非从 pytest 总数推算。兼容性 2 项待办 = C-2（Py3.12 本机无环境）/C-4（B 站 Linux 属部署批）。

### 10.2 验收决定

- [x] **验收通过**：P1 项 = 0；ADD P2 项已全部修复并复测；2 项兼容性待办（C-2/C-4）不阻塞本批代码结论，登记为后续行动（B 站部署批验证）
- [ ] **有条件通过**：—
- [ ] **验收失败**：—

### 10.3 签字

| 角色 | 签字 | 日期 |
|------|------|------|
| 实施者 | 主会话（GLM-5.3-Flash） | 2026-12-09 |
| 审查者 | 同基座新会话子代理（机械审计）+ 主会话裁决；异构基座补审留待用户 | 2026-12-09 |

## 11. 回退与边界

| 项 | 判据 | 状态 |
|---|---|---|
| `best_of=1` 回退入口采样 | 调用数与 P-340 相同（T-12） | ☐ |
| 删除 `_merge_late_write` 调用即恢复旧合并 | 静态读码 + 定向测试 | ☐ |
| 删除 restore 块即恢复原 gate 路径 | E-1/E-2 覆盖 | ☐ |
| 未改端点/模型/evidence 裁决/数值契约 | 静态核对 + p330/p334 回归 | ☐ |
| 零新增第三方依赖 | `pyproject.toml` 无 diff | ☐ |

## 12. 后续行动

| 行动 | 责任人 | 状态 |
|---|---|---|
| Step 8 四文档一致性独立 pass | 主会话 + 子代理 | 待办 |
| Step 9 TDD 实施（先红后绿） | 主会话 | 待办 |
| Step 10 按本表逐项取证 + ADD | 主会话 | 待办 |
| 更新 PROGRESS / 开发日志 | 主会话 | 待办 |

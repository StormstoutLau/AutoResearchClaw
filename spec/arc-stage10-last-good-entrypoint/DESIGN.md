---
id: arc-stage10-last-good-entrypoint-DESIGN
type: design
version: 1.0
status: verified
date: 2026-12-09
depends: [arc-stage10-last-good-entrypoint-RESEARCH]
upstream: arc-stage10-last-good-entrypoint-RESEARCH
---

# 设计：Stage 10 晚期写入守卫与入口 last-good（B-39 后续 / P-342）

## 1. 设计目标

在**不改端点、不换模型、不改变 evidence 最终裁决、不新增依赖**的前提下，保证：

1. **任何晚期写入都不能让 `main.py` 的入口契约变差**——exec-fix、Review、alignment regen、
   probe repair、入口重写共用同一机械判据。
2. **合格入口一旦出现即被保存**；终局 gate 失败前可按机械判据恢复一次，恢复失败仍 fail loudly。
3. 入口合成可复用 last-good，且只调用**可零参调用**的真实入口；指标名以**精确字面量**注入，
   不引入模糊匹配。

**非目标**：语义正确性、研究质量、语法约束解码（M0 未完成）、LLM-as-judge、全项目快照。

## 2. 设计依据

### 2.1 调研结论 → 决策

| 调研发现 | 设计决策 | 引用 |
|---|---|---|
| R-1：exec-fix 整文件兜底 `merged.update(fixed)` 无守卫，`main.py` 被 config 内容覆盖 | D-342-1/2：抽出 `contract_delta_problems`，CodeAgent 两个合并点改为逐文件守卫 | RESEARCH §3 R-1 |
| R-2：无 last-good，旧版本被覆盖后所有守卫失效 | D-342-3/4：磁盘快照 + 终局一次性恢复 | RESEARCH §3 R-2 |
| R-3：M3 白名单不匹配 `train_model`，且模板零参调用 | D-342-6：扩名单 + 签名可调用性过滤 + 复用 last-good；不猜签名 | RESEARCH §3 R-3 |
| R-4：`Change-point` 与蓝图全名不等价，6 次重写 ≥4 次被拒 | D-342-7：不改比较，改为精确字面量注入 + 拒绝信息携带期望值 | RESEARCH §3 R-4 |
| R-5：best-of 只覆盖 per-file 修复 | D-342-5：入口重写复用同一配置与判据，上限 2 次额外调用 | RESEARCH §3 R-5 |
| R-6：probe repair 只查导入/返回契约，未查入口/符号 | D-342-9：probe repair 改用 `_new_contract_issues` 超集 | RESEARCH §3 R-6 |
| U-4：alignment 报告早于 probe repair，产物陈旧 | D-342-8：probe repair 后 report-only 重算一次 | RESEARCH §6 U-4 |
| S-4/S-5：到达正确代码后被后续编辑破坏是主导失效；整文件编辑更差 | 快照 + 写入守卫优先，而非增加重写轮次 | RESEARCH §4 |

### 2.2 ADR-0010 三问

1. **放哪层？** Layer-1（生成/修复控制），不新增服务、不新增依赖、不改端点。
2. **激活条件？** 守卫：每次晚期写入自动触发；快照：入口首次通过时写一次；恢复：仅终局
   gate 失败时触发一次；入口采样：仅入口重写失败后触发。
3. **未激活副作用 = 0？** `stage10_repair_best_of=1` 时入口采样与 P-340 前一致；无蓝图/无 metric
   时判据退化为语法+符号；快照文件不参与 Stage 12 执行；删除调用即回退。

### 2.3 职责边界（ADR-0002）

- **职责内**：写入合并的机械回归判定、入口快照/恢复、入口候选机械选择、指标字面量注入、
  alignment 报告重算。
- **职责外（不回答）**：生成代码的研究语义是否正确；入口运行后的数值是否可信（Stage 12/evidence）；
  模型能力不足导致的持续低质量（换模型不在本批）。
- **能力边界（回答不了）**：只调用零参入口——需要 `(config, dataset)` 的入口不做自动构造；
  快照只覆盖 `main.py`，不覆盖其他模块的历史版本。

## 3. 架构设计

### 3.1 模块划分

| 模块 | 职责 | 变更 |
|---|---|---|
| `researchclaw/pipeline/codegen_evidence.py` | 新增 `contract_delta_problems`：语法回归 + 入口回归 + 声明符号丢失（纯函数） | 新增函数 |
| `researchclaw/pipeline/entrypoint_checkpoint.py` | 入口快照 save/load/restore；元数据含 sha256/source/metric | **新增文件** |
| `researchclaw/pipeline/code_agent.py` | 两个合并点改用 `_merge_late_write`；入口生成成功后存快照；`_protect_entrypoint` 增加快照回退 | 改 3 处 |
| `researchclaw/pipeline/stage_impls/_code_generation.py` | `_new_contract_issues` 委托新核心；probe repair 改用超集；入口采样；终局恢复；alignment 重算 | 改 5 处 |
| `researchclaw/pipeline/entrypoint_contract.py` | `_ENTRY_CALLABLES` 扩名单；`synthesize_entrypoint` 支持零参过滤与复用 last-good；新增 `canonical_metric_lines` | 改 2 函数 + 新增 1 |
| `tests/test_p342_late_write_guard.py`（新增） | 守卫/快照/恢复/采样/字面量的正反例 | — |

### 3.2 写入点清单（现状 → 目标）

| # | 写入点 | 现状 | 目标 |
|---|---|---|---|
| W-1 | CodeAgent `_targeted_file_repair` 合并（L3994-L4001） | `merged.update(fixed)` 无守卫 | `_merge_late_write` |
| W-2 | CodeAgent `_fix_runtime_error` 整文件兜底（L3868-L3882） | **无守卫（本次事故主因）** | `_merge_late_write` |
| W-3 | CodeAgent `_phase4_review` 合并（L4183-L4189） | `_guard_rewrites` + `_protect_entrypoint` | 统一走 `_merge_late_write`，保留快照回退 |
| W-4 | Stage alignment regen（L4266-L4308） | `_new_contract_issues` + 整包回滚 | 不改（已守护） |
| W-5 | Stage probe repair（L4876-L4894） | 仅导入/数据返回两条 ad-hoc | 改用 `_new_contract_issues` 超集 |
| W-6 | Stage 入口重写（L1422-L1427） | `_new_contract_issues` + 恢复候选 | 通过后存快照 |
| W-7 | Stage 终局 gate（L4988-L5006） | 直接 FAILED | 先尝试恢复一次，再判 |

### 3.3 数据流

```
生成/修复候选
   │
   ├─ W-1/W-2/W-3（CodeAgent）──► _merge_late_write ──► contract_delta_problems
   │                                   │ reject: 丢弃该文件 + trace
   │                                   └ accept: 合并
   ├─ W-5（probe）──────────────► _new_contract_issues（超集）
   └─ W-6（入口重写）───────────► _new_contract_issues
                                        │ pass
                                        ▼
                              entrypoint_checkpoint.save
                                        │
终局 gate ── fail ──► restore（校验 sha256 + 入口 + 符号）──► 重判一次
                                        │ 仍 fail
                                        ▼
                                    FAILED
```

### 3.4 控制流

1. CodeAgent 生成完成后若 `main.py` 契约通过 → `save(source="initial")`。
2. 每次晚期写入先 `contract_delta_problems(before, candidate)`；只拒绝"新增问题"的文件。
3. Stage 入口重写每个 attempt 采样 `best_of` 次，首个通过者提交；通过后 `save(source="repair")`。
   CodeAgent `_generate_entrypoint_file` 成功返回前同样 save；新增 trace phase
   `entrypoint_checkpoint_saved`（P-342 实施补充，见 IMPLEMENTATION DR-4）。
4. probe repair 每轮用 `_new_contract_issues` 判定，拒绝则不写盘。
5. probe 循环结束后重算 alignment 报告（report-only）。
6. 终局 gate 失败 → `restore` 一次 → 重新读取 `experiment/main.py` 复判。

## 4. 接口定义

### 4.1 机械判据核心

```python
# researchclaw/pipeline/codegen_evidence.py
def contract_delta_problems(
    before: Mapping[str, str],
    after: Mapping[str, str],
    blueprint: Mapping[str, Any] | None,
    metric: str = "",
) -> list[str]:
    """only regressions: syntax / entrypoint / declared symbols.

    Messages are byte-identical to the P-234 variants so existing callers and
    tests keep their contracts.
    """
```

`_code_generation._new_contract_issues` 保留为超集：先调用本函数，再追加 imports /
data_entry / call_site / preflight 四类（顺序与现状一致）。

### 4.2 快照

```python
# researchclaw/pipeline/entrypoint_checkpoint.py
@dataclass(frozen=True)
class CheckpointMeta:
    sha256: str      # "sha256:<hex>"
    bytes: int
    source: str      # "initial" | "repair" | "recovered"
    saved_at: str    # UTC ISO-8601
    metric: str      # normalize_metric(metric)

def save(stage_dir: Path, code: str, *, source: str, metric: str = "") -> CheckpointMeta | None
def load(stage_dir: Path, *, metric: str = "", blueprint=None) -> tuple[str, CheckpointMeta] | None
def restore(
    stage_dir: Path,
    files: dict[str, str],
    *,
    metric: str,
    blueprint=None,
) -> tuple[bool, str]:
    """(True, "restored") | (False, reason)；只写 main.py 与 experiment/。"""
```

规则：

- `save` 仅在 `entrypoint_issues(code)==[]` 且（有蓝图时）`missing_symbols(blueprint,"main.py",code)==[]` 时写；
  原子写（`.tmp` + `replace`）。
- `load` 重新计算 sha256 并复跑同一契约；文件被篡改/过期则返回 `None`，不信任元数据。
- `restore` 用 `contract_delta_problems(files, {**files,"main.py":snapshot})` 判定；有问题则不写。
- 快照文件：`stage-10/entrypoint_last_good.py` + `stage-10/entrypoint_last_good.json`；
  **不放入 `experiment/`**，避免进入交付目录与写授权扫描。

### 4.3 CodeAgent 合并守卫

```python
def _merge_late_write(
    self, files: dict[str, str], incoming: dict[str, str], *, phase: str,
) -> dict[str, str]:
    """per-file accept/reject; never drops files the reply did not touch."""
```

- 逐个候选文件调用 `contract_delta_problems`；拒绝项写
  `repair_trace(phase="late_write_rejected", extra={"rejected_phase": phase, "reasons": [...]})`
  与 `stage-10/late_write_guard.json`（覆盖写，保留最近 20 条）。
- `_protect_entrypoint` 改为：新 main 非法 → 若旧 main 合法用旧；否则若快照合法用快照；
  否则保持新值并让下游失败。「合法」的判定基准对旧 main 与快照一致：
  `entrypoint_issues(候选)==[]` 且
  `contract_delta_problems(当前 files, {**files, "main.py": 候选}, blueprint, metric)==[]`。

### 4.4 入口采样与合成

```python
# stage _code_generation.py
def _assess_entrypoint_sample(
    code: str,
    blueprint: dict[str, Any] | None,
    metric: str,
) -> list[str]:
    """entrypoint contract + declared symbols only（不含跨文件/增量契约——
    那部分留在 `_ensure_entrypoint` 写盘前，见 IMPLEMENTATION DR-5）。"""
```

- `_generate_entrypoint` 的每个 attempt 内采样 `samples = experiment.stage10_repair_best_of`
  （默认 2，clamp 1..3）；首个空问题候选返回；trace 写 `phase="entrypoint_sample"`，
  含 `sample/samples/sample_elapsed_ms`。
- 总 LLM 调用上限：首次调用 `attempts(2) × samples(2)` + P-326 带因重试 1 次 = **5**
  （现状 3，+2）；`best_of=1` 时仍为 3，与现状一致。（P-342 实施订正，见
  IMPLEMENTATION DR-1。）

```python
# entrypoint_contract.py
_ENTRY_CALLABLES = ("main", "run", "run_experiment", "train", "train_model",
                    "fit_model", "evaluate_model", "evaluate", "experiment", "execute")

def _zero_arg_callable(node: ast.FunctionDef) -> bool: ...
def synthesize_entrypoint(
    files: Mapping[str, str], metric: str, *, last_good: str | None = None,
) -> str | None: ...
```

- 优先返回 `last_good`（若通过入口契约）；否则只在**零参或全默认参**的 `_ENTRY_CALLABLES`
  中选；`train_model(config, dataset)` 因缺省参数不满足而被跳过，**不猜签名**。
- 新增 `canonical_metric_lines(metric) -> tuple[str, str]`，返回两行精确字面量：
  `print("METRIC_DEF: <metric> | direction=higher | desc=...")` 与 `print(f"<metric>: {value:.6f}")`；
  注入 `_entrypoint_skeleton` 与 `build_entrypoint_prompt`，拒绝信息追加
  `expected_literal=<metric>`。

### 4.5 终局恢复与 alignment 重算

- 终局 gate：`_entry_issues` 非空 → `restore(...)`；成功则重读 `experiment/main.py` 并重判；
  重判通过后**重记 `entrypoint` gate 为 pass**，另写 trace `phase="entrypoint_restored"`
  （不新造 gate 名）；仍失败则维持 FAILED 原记录。只尝试一次。
- probe 循环结束后：调用 `stage10_alignment.hard_checks(...)` 重算 A1 结构检查，
  合并进既有报告并覆盖 `stage-10/alignment_report.json`，`_record_gate("alignment", ...)`
  重记；trace `phase="alignment_recheck"`。**不调用** `build_report`（会触发 judge LLM），
  保留既有 judge 结论。**不改变** soft/hard 语义。（P-342 实施订正，见 IMPLEMENTATION DR-2。）

## 5. 决策与替代方案

| ID | 决策 | 被拒绝方案 | 拒绝理由 / 代价 |
|---|---|---|---|
| D-342-1 | 判据核心抽到 `codegen_evidence.contract_delta_problems`，stage 保留超集 | 新建独立 guard 模块 | 6 类判据双份维护，必然分叉；现有超集已被 14 个 preflight 码依赖 |
| D-342-2 | 逐文件判、坏文件丢弃、其余保留 | 整包回滚 / 全量接受 | 整包回滚会丢掉同轮正确修复（本次 exec-fix 只需 training.py）；全量接受即本次事故 |
| D-342-3 | 快照放 `stage-10/` 独立文件 + JSON 元数据 | 存 `experiment/main.py.bak` / 只存内存 | 前者进入交付目录、可能被 Stage 12 误执行；后者跨 CodeAgent/Stage 实例丢失 |
| D-342-4 | 仅终局 gate 失败时恢复一次 | 每次写入前自动恢复 / 启动时恢复 | 前者掩盖真实回归并与新修复冲突；后者会用陈旧快照覆盖新代码 |
| D-342-5 | 入口采样复用 `stage10_repair_best_of`，只作用于 stage 入口重写 | 新增配置键 / CodeAgent 也采样 | 配置面膨胀；CodeAgent 入口生成仅顺序生成跳过 main 时触发，重复计费 |
| D-342-6 | 扩名单但只调用零参/全默认参函数；`train_model(config,dataset)` 不自动调用 | 猜签名构造 config/dataset / 只扩名单不看签名 | 跨模块契约不可靠，违反 S-2「修复必须绑定可验证补丁」；会生成运行必崩模板 |
| D-342-7 | 精确字面量注入 + 拒绝附 `expected_literal` | 前缀/模糊匹配 / 维护别名表 | 模糊匹配必须同步放宽 evidence gate（改真值源）；别名无法从 `Change-point` 机械推导 |
| D-342-8 | probe 后 alignment 报告重算一次（report-only） | 改 hard gate / 删除报告 | 改语义超出本批；删除丢失诊断 |
| D-342-9 | 只改 W-1/W-2/W-5 三个未守护点，W-3/W-4/W-6 统一复用 | 重写全部合并路径 | 高风险、无收益；W-4 已有整包回滚 |
| D-342-10 | 快照只存 `main.py` | 全项目快照 | 体积、陈旧、与 write_grant 冲突；R-6 的 data.py 已由 probe repair 解决 |

## 6. 数据结构

```python
@dataclass(frozen=True)
class LateWriteRecord:
    ts: str
    phase: str          # "exec_fix" | "review" | "probe"
    file: str
    reasons: tuple[str, ...]
    before_bytes: int
    after_bytes: int
```

`stage-10/late_write_guard.json`：`{"rejected": [LateWriteRecord, ...]}`，最多 20 条（FIFO）。

## 7. 错误处理

| 场景 | 处理 | 用户可见信息 |
|---|---|---|
| 快照缺失/哈希不符/契约不再通过 | 不恢复，走原 FAILED | `entrypoint_restore_skipped: <reason>` |
| 恢复候选引入新问题 | 不写盘，记录 reasons | `entrypoint_restore_rejected: <problems>` |
| 守卫判据抛异常 | fail-safe：拒绝该文件并记录 | `late_write_rejected: judge_error` |
| 候选新增未知文件 | 丢弃该文件 | `late_write_rejected: undeclared_file` |
| 入口采样全部失败 | 继续下一 attempt（现有路径） | `entrypoint_sample: rejected_all` |
| alignment 重算失败 | 保留旧报告并记录 | `alignment_recheck_failed` |

## 8. 不变式

1. **I-1**：任一晚期写入后，`main.py` 的 `_entrypoint_contract_issues` 集合不新增。
2. **I-2**：`restore` 返回的代码必须同时满足 `entrypoint_issues==[]` 与 `missing_symbols==[]`。
3. **I-3**：所有拒绝/恢复都写 trace，字段固定（phase/file/reasons/before_bytes/after_bytes）。
4. **I-4**：除入口采样外不新增 LLM 调用；入口采样上限 `2 × (best_of-1) = 2` 次/阶段。
5. **I-5**：evidence 最终裁决、M1/M3 事务语义、数值契约不变。
6. **I-6**：守卫不做语义判断（不调 LLM、不评分、不比较运行结果）。

## 9. Review（Step 4，独立 pass）

> **独立性声明**（RULE-4 / RULE-5）：正文由主会话（GLM 基座）撰写；本节勾选于完稿后的
> 独立 pass——机械复核由**同基座新会话子代理**执行（17 项断言逐条比对），主会话另行
> 语义复核。异构基座本环境不可用，留待用户以异构模型补审（同 RESEARCH §8 声明）。

### 9.1 机械复核（独立 pass，2026-12-09，commit `68cd5df`）

| 组 | 覆盖项 | 结果 |
|---|---|---|
| A 写入点锚点 | W-1/W-2 无守卫（`merged.update(fixed)` 逐字匹配）、W-3 双守卫（L4188/L4189）、W-4 整包回滚（`files = _before`）、W-5 仅两条 ad-hoc、W-6 写盘、W-7 直接 FAILED | 7/7 PASS |
| B 既有函数 | `_entrypoint_skeleton`(L672)、`missing_symbols`(L754)、`normalize_metric`(L1019)、`patch_entrypoint_guard`(L233)、`annotate_silent_handlers`(L167)、`_new_contract_issues` 七段顺序 syntax→entrypoint→symbols→imports→data_entry→call_site→preflight | 4/4 PASS |
| C 可追溯性 | RESEARCH §3 R-1..R-6 / §4 S-1..S-8 / §6 U-1..U-4 存在；D-342-1..10 齐全且每条含被拒方案；§2.1 引用章节号一致 | 3/3 PASS |
| D 依赖与测试 | 全文零第三方依赖（仅 stdlib）；`tests/test_p342_late_write_guard.py` 符合仓内 `test_pNNN_<slug>.py` 模式且当前不存在（计划中） | 2/2 PASS |

**诚实结果列**：机械复核 17/17 PASS、零事实错误；语义复核**发现 4 项**（全部 P3，已就地修正）：

| ID | 发现 | 修正 |
|---|---|---|
| F-1 | §4.3「快照合法」未指明判定基准 | 明确为 `entrypoint_issues==[]` 且 `contract_delta_problems(当前 files, 候选)==[]`，与旧 main 同一基准 |
| F-2 | §4.2 `restore` docstring 返回值与类型注解 `tuple[bool, str]` 不一致 | 统一为 `(True, "restored") \| (False, reason)` |
| F-3 | §4.5 恢复成功后的 gate 记录语义含糊（疑似新造 gate 名） | 明确：重判通过后重记 `entrypoint` gate 为 pass，另写 `entrypoint_restored` trace |
| F-4 | RESEARCH A-7（B 站 7 文件 + 3 快照离线回放）未落入工程约束 | §10.1 增加 fixture 约束 |

### 9.2 检查项

- [x] 所有设计决策可追溯到 RESEARCH（§2.1 逐条 + 9.1 C 组编号一致）
- [x] 无未经验证的假设（快照/恢复/采样接口锚点 A1-A7、B1-B4 全核）
- [x] 替代方案 ≥2 且已否决（D-342-1..10，每条含被拒方案与代价）
- [x] 职责边界区分「职责外」与「能力边界」（§2.3）
- [x] 未引入语法约束解码 / LLM-as-judge / 新依赖（9.1 D 组 + 全部判据为机械函数）
- [x] 接入点行号在 commit `68cd5df` 可核（9.1 A 组）

## 10. 对实施的输入

### 10.1 工程约束

- Python 3.11 下限；只用 stdlib（`hashlib/json/pathlib/dataclasses/ast`）。
- 快照写入必须原子（临时文件 + `replace`），失败不得阻塞主流程。
- 所有新 trace 字段只追加，旧读取方保持兼容。
- `contract_delta_problems` 的消息文本与 P-234 逐字一致，避免既有测试语义漂移。
- 离线回放 fixture：以 B 站 p340 的 7 个交付文件 + 3 个 attempt 快照构造用例，断言
  「合格 main.py 被覆盖后可由快照恢复」（对应 RESEARCH A-7）。

### 10.2 风险与缓解

| 风险 | 缓解 |
|---|---|
| 快照陈旧（模块重命名/签名变化） | restore 前用 `contract_delta_problems` + 入口/符号复判，不通过不写 |
| 守卫误杀正确改写 | 只拒绝「新增」问题（delta 语义），继承问题不阻断 |
| 采样成本上升 | 默认 2，`best_of=1` 完全回退；只作用于入口 |
| probe repair 判据变严导致修复被拒 | 先用 `_new_contract_issues` 的超集判据，拒绝即不写盘（比写坏更安全） |
| 快照被误当交付物 | 固定在 `stage-10/`，`experiment/` 不出现该文件 |

## 11. 未决项

- **U-1 last-good 粒度**（关闭）：仅 `main.py`；其他模块继续用现有事务（D-342-10）。
- **U-2 合成入口调用签名**（关闭）：只调用零参/全默认参；不猜签名（D-342-6）。
- **U-3 指标别名**（关闭）：不做别名/模糊匹配，改为精确字面量注入（D-342-7）。
- **U-4 alignment 陈旧**（关闭）：probe 后重算一次（D-342-8）。

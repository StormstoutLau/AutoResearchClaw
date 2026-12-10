---
id: arc-cross-run-memory-DESIGN
type: design
version: 1.0
status: verified
date: 2026-12-10
depends: [arc-cross-run-memory-RESEARCH]
upstream: arc-cross-run-memory-RESEARCH
---

# 设计：跨 run 经验记忆与 Stage 检查点（B-40 / P-347）

> 上游：[RESEARCH.md](./RESEARCH.md) v0.1（问题、E-1..E-8、R-1..R-5、M-1..M-7）。
> 本批只交付设计，不含实现、不改运行时语义。

## 1. 设计目标

在**不改端点、不换模型、不新增第三方依赖、不改变 evidence / M1 / M3 事务语义**的前提下，
把 B-40 从「失败文本最近 5 条」推进到可测量、可回退、可续跑的四单元：

| 单元 | 目标 | 对应锚点 |
|---|---|---|
| U-1 结构化召回 | 记忆键 = 项目 + 主题 + 阶段 + 错误签名；按相关性取 top-k；保留 gate/files/symbol 结构字段 | M-1 / M-4 / M-7，R-1 / R-3 |
| U-2 阶段快照 | Stage 10 每次重入前自动版本化；显式恢复命令；元数据携带上次失败原因 | 本批补充 E-9..E-11 |
| U-3 成功指纹 | Stage 10 全绿时写机读指纹并入库；后续同主题生成可复用「契约摘要」，但不复用代码 | M-5，E-13 |
| U-4 收尾兜底 | 失败即写已存在；补齐「异常/kill 时的收尾汇总」，幂等且不重复 | M-3，E-7 |

**非目标**：模型微调；向量库/新依赖；跨项目共享原始失败文本；把记忆当门禁判据；
技能蒸馏（M-6，MetaClaw 仍默认关闭）；修复语义正确性判断。

## 2. 设计依据

### 2.1 调研结论 → 决策

| 调研发现 | 设计决策 | 引用 |
|---|---|---|
| E-1/E-3：失败即写与同 run 摘要已存在 | 保留现有写入点，U-1 只加索引与召回；不改 `record_stage_lesson` 调用面 | RESEARCH E-1/E-3 |
| E-2/E-4：只取最近 5 条、无 topic 隔离 | D-40-1/D-40-2：项目硬过滤 + 主题硬过滤 + 结构化打分 | RESEARCH E-2/E-4、R-1 |
| E-5：`memory/` 三类记忆零消费者 | D-40-3：新增 `lesson_index`，不改造 `MemoryStore` 的封闭类别 | RESEARCH E-5 |
| E-7：kill 丢收尾 | D-40-9：`flush_run_lessons` + CLI `atexit`，幂等去重 | RESEARCH E-7、R-4 |
| E-8：overlay 标题误导 | 本批只登记，不在四单元内修改 | RESEARCH E-8 |
| R-2：无「修复是否有效」 | D-40-4：`outcome`（resolved / recurred / ineffective）+ 复发计数 | RESEARCH R-2、M-5 |
| R-3：自由文本膨胀 | D-40-5：条数 + 字符双预算，按 `time_decay_weight` 衰减 | RESEARCH R-3、M-4 |
| R-5：全局库泄漏 | D-40-1：project_key 硬过滤，跨项目命中数必须为 0 | RESEARCH R-5、M-7 |

### 2.2 本批补充取证（Stage 检查点问题）

| # | 事实 | 证据 |
|---|---|---|
| E-9 | `checkpoint.json` 只在阶段完成时前进；`in_progress_stage` 保证 mid-stage 被杀后重进该阶段 | [runner.py L219-L279](../../researchclaw/pipeline/runner.py#L219-L279)、L447-L485 |
| E-10 | 阶段目录版本化 `stage-NN_vN` 只在 PIVOT/REFINE 路径调用；Stage 10 失败重入直接复用并覆盖 `stage-10/` | [runner.py L1416-L1419](../../researchclaw/pipeline/runner.py#L1416-L1419)、L1953-L1970 |
| E-11 | resume 受生成器身份约束：`code_version` 变化即拒绝混合 run | [repro_manifest.py L177-L197](../../researchclaw/pipeline/repro_manifest.py#L177-L197)、[step_journal.py L111-L139](../../researchclaw/pipeline/step_journal.py#L111-L139) |
| E-12 | Stage 11 只读 `exp_plan.yaml`；Stage 12 才回读 `stage-10/experiment/` 作为未精炼代码兜底 | [_execution.py L63-L136](../../researchclaw/pipeline/stage_impls/_execution.py#L63-L136)、L1430-L1440 |
| E-13 | 成功路径只写日志与 gate，不写 lesson，也不写可复用指纹；`extract_lessons` 只处理失败/阻塞/决策 | [runner.py L1112-L1128](../../researchclaw/pipeline/runner.py#L1112-L1128)、[evolution.py L184-L253](../../researchclaw/evolution.py#L184-L253) |
| E-14 | p346 虽全绿，但 attempts=26、repair rounds=13、最后一次 ablation repair 因截断保留旧文件 | B 站 `g7-baseline-p346/stage-10/stage_verdict.json` |

### 2.3 ADR-0010 三问

1. **放哪层？** Layer-1 编排与提示层：`memory/` 索引、runner 阶段钩子、CLI 显式恢复；
   不新增服务、不改端点、不改门禁裁决。
2. **激活条件？** U-1：Stage 10 生成/修复前召回（有命中才注入）；U-2：仅 Stage 10 重入前快照，
   恢复仅显式命令；U-3：仅 Stage 10 全绿后写一次；U-4：run 结束/异常时一次，幂等。
3. **未激活副作用 = 0？** `memory.cross_run_lessons=off` 时召回返回空、注入块为空；
   `stage10_snapshot_keep=0` 时快照不执行；指纹写失败只记 warning；删除 CLI 参数即无恢复面。

## 3. 职责边界（ADR-0002）

- **职责内**：记忆的写入/索引/召回/预算；阶段目录快照与显式恢复；成功指纹的机读记录；
  run 收尾汇总。
- **职责外**：生成代码语义是否正确；记忆命中是否真的改善模型输出（只提供可测量读数）；
  跨阶段自动回退决策（仍由 P-273 / RESEARCH_DECISION 负责）。
- **能力边界**：SIGKILL 无法捕获，只能依靠失败点即时写入；快照只覆盖白名单阶段（v0 仅 Stage 10）；
  不搬运代码，只搬运元数据。

## 4. 架构设计

### 4.1 模块划分

| 模块 | 职责 | 变更 |
|---|---|---|
| `researchclaw/memory/lesson_index.py` | 项目级 lesson 索引：签名、去重、打分、召回、预算、outcome | **新增** |
| `researchclaw/evolution.py` | `LessonEntry` 追加可选字段；`flush_run_lessons` 收尾汇总 | 改 + 新增 |
| `researchclaw/pipeline/stage_impls/_code_generation.py` | 召回接线（生成 + 修复）；成功后写指纹 | 改 3 处 |
| `researchclaw/pipeline/stage_fingerprint.py` | 成功指纹构建/写入/读取/渲染 | **新增** |
| `researchclaw/pipeline/stage_snapshot.py` | 阶段目录快照/列表/恢复/参数解析 | **新增** |
| `researchclaw/pipeline/runner.py` | Stage 10 重入前快照；正常返回前收尾 | 改 2 处 |
| `researchclaw/cli.py` | `--restore-snapshot`；`atexit` 收尾兜底；SIGTERM → 可捕获退出 | 改 3 处 |
| `researchclaw/config.py` | `MemoryConfig` 三个召回键 + `ExperimentConfig.stage10_snapshot_keep` | 改 2 处 |

### 4.2 数据流

```
Stage 10 生成前
  └─ recall_for_run(run_dir, stage_num=10, gate/files 可选)
        ├─ 失败经验块（结构化，≤5 条 / ≤800 字）
        └─ 成功指纹块（同主题，仅元数据）
              │
              ▼
        注入生成 prompt（保留 curated 规则）
              │
修复轮 ─────────┘ 命中同一 error_sig → outcome=recurred；修复通过 → resolved

Stage 10 全绿
  └─ stage-10/stage_fingerprint.json + 成功索引（best-effort）

Stage 10 重入前
  └─ snapshot_stage(run_dir, 10) → stage-10_vN/ + snapshot_meta.json
        └─ 显式 `--restore-snapshot CODE_GENERATION:N` → 覆盖 stage-10/ 并改写 checkpoint
```

### 4.3 写入/读取点清单

| # | 位置 | 现状 | 目标 |
|---|---|---|---|
| W-1 | `record_stage_lesson` | 写 v1 字段到 `run/evolution/lessons.jsonl` | 同时补 `project_key/topic_key/error_sig`，并 upsert 到项目索引 |
| W-2 | Stage 10 成功后 | 只写 gate | 写 `stage_fingerprint.json` + 成功索引 |
| W-3 | Stage 10 重入前 | 直接复用 `stage-10/` | 先快照再执行 |
| W-4 | run 正常/异常结束 | 只有正常结束的 `extract_lessons` | `flush_run_lessons` 幂等汇总 |
| R-1 | `_cross_run_contract_rules`（L588-L626） | 扫 sibling run 最近 5 条 | 改调 `recall_for_run`，保留 curated 规则 |
| R-2 | `_run_lessons_summary`（L629-L666） | 本 run 最近 20 条 | 本 run 在前，索引命中补充在后，统一预算 |
| R-3 | `stage_fingerprint.load_success` | 不存在 | 同 project+topic+metric 的最新成功指纹 |

## 5. 接口定义

### 5.1 U-1 结构化索引与召回

```python
# researchclaw/memory/lesson_index.py
SCHEMA = "lesson-index/v1"

@dataclass(frozen=True)
class LessonRecord:
    lesson_id: str          # sha256(project|topic|stage|gate|error_sig|symbol|files)[:16]
    project_key: str
    topic_key: str
    stage_num: int
    gate: str
    error_code: str         # 例：symbols_missing / probe_contract
    error_sig: str          # normalize_error 后 sha256
    files: tuple[str, ...]  # basename，去重保序
    symbol: str
    repair_action: str
    description: str        # ≤300 字
    outcome: str            # unknown | resolved | recurred | ineffective
    occurrences: int
    first_seen: str
    last_seen: str
    run_ids: tuple[str, ...]

def normalize_error(text: str) -> str:
    """小写、去路径/行号/十六进制/数字/空白，保留错误码与符号名。"""

def error_signature(text: str) -> str: ...
def project_key(root: Path | None = None) -> str:
    """显式 ARC_PROJECT_KEY 优先，否则仓库根 realpath 的 sha256。"""

def topic_key(topic: str) -> str:
    """strip + lower + 折叠空白后 sha256。"""

class LessonIndex:
    def __init__(self, store_dir: Path | None = None) -> None: ...
    def upsert(self, record: LessonRecord) -> LessonRecord: ...
    def recall(
        self, *,
        project_key: str,
        topic_key: str,
        stage_num: int,
        gate: str = "",
        error_code: str = "",
        files: tuple[str, ...] = (),
        limit: int = 5,
        budget_chars: int = 800,
    ) -> list[RecallHit]: ...
    def mark_outcome(self, lesson_id: str, outcome: str) -> None: ...

@dataclass(frozen=True)
class RecallHit:
    record: LessonRecord
    score: float
    reasons: tuple[str, ...]   # topic / gate / signature / files / decay

def render_recall_block(hits: list[RecallHit], *, budget_chars: int = 800) -> str: ...
```

打分（确定性，无 LLM）：

```
score = 3×topic_match + 3×error_sig_match + 2×gate_match
      + min(2, file_overlap) + time_decay_weight(last_seen)
```

硬过滤：`project_key` 相等（跨项目命中必须为 0）；`stage_num` 相等；`outcome != ineffective`。
同分按 `last_seen` 倒序；输出受 `limit` 与 `budget_chars` 双上限约束。

### 5.2 U-2 阶段快照与恢复

```python
# researchclaw/pipeline/stage_snapshot.py
SCHEMA = "stage-snapshot/v1"
SNAPSHOT_STAGES = (Stage.CODE_GENERATION,)   # v0 白名单

@dataclass(frozen=True)
class SnapshotInfo:
    stage_num: int
    version: int
    path: Path
    reason: str              # pre_rerun | pre_restore | manual
    created_at: str
    was_completed: bool
    verdict_status: str      # done | failed | ""（从 stage_verdict.json 抄录）
    files_sha256: dict[str, str]

def snapshot_stage(run_dir: Path, stage: Stage, *, reason: str,
                   keep: int = 3) -> SnapshotInfo | None: ...
def list_snapshots(run_dir: Path, stage: Stage) -> list[SnapshotInfo]: ...
def restore_snapshot(run_dir: Path, stage: Stage, version: int) -> SnapshotInfo: ...
def parse_snapshot_arg(text: str) -> tuple[Stage, int]: ...   # "CODE_GENERATION:2"
```

规则：

- `snapshot_stage` 只在目标目录存在且非空时执行；`stage-10` → `stage-10_v{k}`（k = 现存最大 + 1）。
- `snapshot_meta.json` 与目录同放，含 `was_completed`（来自 checkpoint 的 `last_completed_stage`）
  与 `verdict_status`（来自 `stage_verdict.json`）；**不复制** `deploy_manifest.json`。
- `keep=3` 只清理本模块生成的 `pre_rerun` 快照；`pre_restore`/`manual` 保留。
- `restore_snapshot` 非破坏：先把当前 `stage-10` 快照为 `pre_restore`，再 `copytree` 选中版本；
  快照本身不删除。
- checkpoint 改写：`was_completed=True` → `last_completed_stage=10` 且清除 `in_progress_*`；
  否则 → `in_progress_stage=10`。原子写（tmp + replace），不 import `runner`（避免循环）。
- 恢复只改磁盘与 checkpoint，**不跑门禁**；下一步仍需正常 gate 复判。

### 5.3 U-3 成功指纹

```python
# researchclaw/pipeline/stage_fingerprint.py
SCHEMA = "stage10-fingerprint/v1"

def build_fingerprint(
    stage_dir: Path, run_dir: Path, *,
    metric: str, gates: dict[str, str], probe_ok: bool,
    attempts: int, elapsed_sec: float,
) -> dict: ...

def write_fingerprint(stage_dir: Path, fingerprint: dict) -> Path: ...
def load_success(project_key: str, topic_key: str, metric: str) -> dict | None: ...
def render_success_block(fingerprint: dict) -> str: ...
```

写入条件：Stage 10 `status=done` 且 7 个 gate 全 `pass`、probe `ok=True`。
字段：`topic_sha256`、`metric`、`blueprint_sha256`、每文件 `sha256/lines`、`monitor_classes`
（`methods.py` 顶层 `ClassDef` 名）、`gates`、`probe_ok`、`attempts`、`elapsed_sec`、`code_version`。
注入只渲染**元数据**，明确标注「不得复制历史代码」。

### 5.4 U-4 收尾汇总

```python
# researchclaw/evolution.py
def flush_run_lessons(
    run_dir: Path | None,
    results: list[object],
    *,
    error: str = "",
    recorded: set[tuple[int, str]] | None = None,
) -> int:
    """幂等：按 (stage_num, error_sig) 去重；只补未记录项。"""
```

- 已由 runner / CodeAgent 在失败点写入的 lesson 不重复；只补「run 被异常打断、阶段未及写」的条目。
- 写 `evolution/run_summary.json`：`final_status/last_stage/error/lessons_total/flushed_at`。
- 调用点：`execute_pipeline` 的正常返回出口（实施时逐一核对）+ CLI `atexit` 兜底；
  SIGTERM 在 CLI 转为 `SystemExit`，使 `atexit` 可执行；SIGKILL 不承诺。

## 6. 决策与替代方案

| ID | 决策 | 被拒方案 | 拒绝理由 |
|---|---|---|---|
| D-40-1 | 项目 + 主题双硬过滤 | 只按 topic / 全机扫描 | 只按 topic 仍跨项目泄漏；全机扫描即现状 R-1 |
| D-40-2 | 索引落 `memory.store_dir/lessons/<project>.jsonl`；`store_dir` 为相对值时以 artifacts 根（`run_dir.parent`）为基准，保证同站 sibling run 共享 | 新增 SQLite / 向量库 / 相对 cwd | 违反零依赖；cwd 随 run 变化会让索引退化为 per-run，失去跨 run 语义 |
| D-40-3 | 新增 `lesson_index`，不改 `MemoryStore` 三类 | 把 lessons 塞进 `VALID_CATEGORIES` | 三类记忆语义是 ideation/experiment/writing，混入会污染检索 |
| D-40-4 | 命中即记 `recurred`，修复通过记 `resolved` | 只记录不看结果 | R-2：无效果验证会固化错误归因 |
| D-40-5 | top-k + 字符预算 + 时间衰减 | 最近 5 条 | R-3 膨胀与低相关；衰减可配置 |
| D-40-6 | 快照只做 Stage 10，keep=3 | 全阶段快照 | 体积与恢复语义风险；v0 只解当前痛点 |
| D-40-7 | 恢复必须显式 CLI；不自动回滚 | gate 失败自动恢复 | 自动回滚会掩盖真实回归（沿 P-342 D-342-4） |
| D-40-8 | 指纹只存元数据，不存/不复制代码 | 复用上次 `experiment/` | 跨 run 代码污染；主题近似不等于可复用 |
| D-40-9 | `atexit` + 正常出口双保险 | 仅 `extract_lessons` | E-7：kill 丢失；幂等去重避免重复 |
| D-40-10 | 新行为全部可关 | 默认强制 | 记忆是增强面；`off` 必须回到 P-346 行为 |

## 7. 不变式

1. **I-1**：不新增 LLM 调用；召回/指纹/快照均为纯本地确定性逻辑。
2. **I-2**：记忆只进提示，不作门禁；移除注入块不改变任何 gate 判据。
3. **I-3**：跨项目命中数 = 0（project_key 硬过滤，测试必须覆盖）。
4. **I-4**：注入预算：生成 ≤5 条 / ≤800 字；修复 ≤5 条 / ≤600 字；成功块 ≤400 字。
5. **I-5**：快照/恢复不自动执行；恢复不删快照；checkpoint 改写原子。
6. **I-6**：v1 lesson 行必须仍可解析；新增字段全部有默认值。
7. **I-7**：evidence、M1/M3 事务、数值契约、endpoint/model 均不变。
8. **I-8**：所有新增写盘 best-effort；失败只记 warning，不阻断阶段。

## 8. 错误处理

| 场景 | 处理 | 可见信息 |
|---|---|---|
| 索引文件损坏/半行 | 跳过坏行，保留可解析行 | `lesson_index: corrupt_line`（debug） |
| 无 project/topic 命中 | 返回空块，不注入 | `recall_hits=0`（trace） |
| 指纹写失败 | warning，不影响 Stage 10 | `fingerprint_write_failed` |
| 快照 rename 失败（跨盘/权限） | 取消本次快照，继续执行 | `snapshot_skipped:<reason>` |
| 恢复版本不存在/元数据坏 | 拒绝恢复，磁盘不变 | CLI 非零退出 + 原因 |
| 恢复后 checkpoint 写失败 | 回滚目录改名，保留原状态 | `restore_checkpoint_failed` |
| flush 重复调用 | 按 `(stage, error_sig)` 去重 | `lessons_flushed=0` |

## 9. 对实施的输入

### 9.1 工程约束

- Python ≥3.11；仅 stdlib（`hashlib/json/ast/pathlib/dataclasses/shutil/os`）。
- 原子写：临时文件 + `os.replace`；JSONL 只追加。
- 新配置键：`memory.cross_run_lessons`（off / project / project_topic，默认 `project_topic`）、
  `memory.recall_limit`（5）、`memory.recall_budget_chars`（800）、
  `experiment.stage10_snapshot_keep`（3）。
- 不新增子命令；恢复面只加 `run --restore-snapshot`。
- 所有新增 trace 字段只追加，旧读取方兼容。

### 9.2 风险与缓解

| 风险 | 缓解 |
|---|---|
| 负迁移（同主题旧版本经验） | `code_version` 变化降权；`outcome=ineffective` 硬过滤 |
| 主题哈希漂移导致零召回 | `topic_key` 规范化（小写/折叠空白）；trace 记录 hits 便于发现 |
| 快照占盘 | keep=3、只白名单、只保留目录本身 |
| 恢复掩盖真实问题 | 恢复后仍走原 gate；不自动恢复 |
| kill -9 无收尾 | 失败点即时写已存在；文档明确不承诺 |

## 10. Review（Step 4，独立 pass）

> **独立性声明**：正文由主会话撰写；本节勾选于完稿后的独立 pass——机械复核由
> **同基座新会话子代理**执行（31 项断言逐条比对，含全仓 grep 不存在性验证），
> 主会话另行补核 3 项（A12 grant pass 分支、C1 符号冲突、出口行号）。
> 异构基座本环境不可用，留待用户以异构模型补审（同 RESEARCH §8 声明）。

### 10.1 机械复核（独立 pass，2026-12-10）

| 组 | 覆盖项 | 结果 |
|---|---|---|
| A 锚点（A1-A12） | `_write_checkpoint`/`_write_stage_start`（runner L219-279）、`read_checkpoint`+事件重建（L447-504）、`_version_rollback_stages` 调用（L1416-1419）与定义（L1953-1995）、`ensure_manifest` code_version 拒绝（repro_manifest L177-205）、`code_version`（step_journal L111-139）、Stage 11 只读 exp_plan / Stage 12 才回读 stage-10（_execution L63-136、L1431-1467）、成功路径不写 lesson（runner L1112-1128）、`extract_lessons` 只处理失败/阻塞/决策（evolution L184-255）、`_cross_run_contract_rules`/`_run_lessons_summary` 与三注入点（L588-670、L3266/L3556/L4919）、快照钩子插入位（L910→L931）、CLI `--from-stage`（L2089-2091）与 `CodeVersionMismatch` 捕获（L473-477）、`LessonEntry` 现无新字段（evolution L89-104）、`MemoryConfig`/`stage10_repair_best_of`（config L852-862/L739-743）、`_record_gate(stage_dir,"grant","pass")`（L5263，`if _grant_report["ok"]` 分支） | 12/12 PASS |
| B 既有符号（B1-B7） | `time_decay_weight`（decay L9）、`VALID_CATEGORIES` 封闭三类（store L55）、`exclusive_lock`（filelock L59-90）、`_CURATED_CONTRACT_RULES`（L619/L622 引用）、新配置键 researchclaw/ 下 0 命中、三个新模块文件不存在、runner 无 snapshot 调用 | 7/7 PASS |
| C 可追溯性（C1-C5） | RESEARCH E-1..E-8/R-1..R-5/M-1..M-7 表齐；§2.1 映射语义一致（E-5/E-7/R-2/R-3/R-5/E-8 抽查）；D-40-1..10 连续；I-1..I-8 连续；`Stage.CODE_GENERATION = 10`（stages L41） | 5/5 PASS |
| D 依赖与下限 | 全文仅 stdlib；无 3.12+ API（无 type 语句/itertools.batched/PEP 695） | 2/2 PASS |
| E 内部一致性（E1-E5） | recall 参数 ↔ §4.2 数据流；恢复规则 ↔ D-40-7；flush 幂等 ↔ §8 错误表；配置键 ↔ §4.1/§5；预算数字全文一致（I-4 ↔ §4.2 ↔ §5.1） | 5/5 PASS |

**诚实结果列**：机械复核 31/31 PASS、零事实错误。复核过程两项说明：

| ID | 说明 | 处置 |
|---|---|---|
| N-1 | 子代理初判 A12 为 DEVIATION（只抓到 L5265 的 `"grant","warn"` 分支）；主会话补核确认 `"grant","pass"` 确在 L5263（`if _grant_report["ok"]:` 内），定稿 PASS | 无需修改 |
| N-2 | `runner.py` 正常出口 `return results` 实际在 L1587；DESIGN 未写具体行号，无锚点错误 | 无需修改 |

### 10.2 检查项

- [x] 所有设计决策可追溯到 RESEARCH（§2.1 逐条 + 10.1 C 组一致）
- [x] 无未经验证的假设（A 组 12 项锚点全部实读代码核verified）
- [x] 替代方案 ≥2 且已否决（D-40-1..10，每条含被拒方案与理由）
- [x] 职责边界区分「职责外」与「能力边界」（§3）
- [x] 未引入新依赖 / LLM 调用 / 门禁判据变更（D 组 + I-1/I-2）
- [x] 接入点行号在当前 HEAD 可核（10.1 A 组）

---
id: arc-cross-run-memory-IMPLEMENTATION
type: design
version: 1.0
status: verified
date: 2026-12-10
depends: [arc-cross-run-memory-DESIGN]
upstream: arc-cross-run-memory-DESIGN
---

# 实施：跨 run 经验记忆与 Stage 检查点（B-40 / P-347）

> 基于 [DESIGN.md](./DESIGN.md) v0.1（status=draft，Step 4 未执行）。
> 本文件只描述实施计划；**尚无代码、无测试、无门禁读数**。

## 1. 实施顺序与提交单元

| 单元 | 内容 | 依赖 | 可独立回退 |
|---|---|---|---|
| U-1 | `lesson_index` + `LessonEntry` 扩展 + 两种召回接线 | 无 | 是 |
| U-2 | `stage_snapshot` + runner 钩子 + CLI 恢复参数 | 无 | 是 |
| U-3 | `stage_fingerprint` + 成功索引 + 生成前注入 | U-1（复用索引目录） | 是 |
| U-4 | `flush_run_lessons` + 正常出口 + CLI `atexit` | U-1（共用签名） | 是 |

建议分两批提交：**批 A = U-1 + U-4**（记忆闭环），**批 B = U-2 + U-3**（检查点与成功延续）。
每个单元保留独立 revert 面。

## 2. 变更清单

| 文件 | 符号 | 类型 | 锚点 |
|---|---|---|---|
| `researchclaw/memory/lesson_index.py` | `LessonRecord` / `RecallHit` / `normalize_error` / `error_signature` / `project_key` / `topic_key` / `LessonIndex` / `render_recall_block` | 新增 | — |
| `researchclaw/evolution.py` | `LessonEntry` 追加 `project_key/topic_key/error_sig/outcome/occurrences`（均有默认值） | 改 | L89-L107 |
| 同上 | `record_stage_lesson` 补齐新字段并 `upsert` 索引 | 改 | L271-L330 |
| 同上 | `flush_run_lessons` | 新增 | 紧随 L271 |
| `researchclaw/pipeline/stage_impls/_code_generation.py` | `_cross_run_contract_rules` 改调 `recall` | 改 | L588-L626 |
| 同上 | `_run_lessons_summary` 增加索引命中 | 改 | L629-L666 |
| 同上 | 生成提示注入点 | 改 | L3266 |
| 同上 | 修复提示注入点 | 改 | L3556 / L4919 |
| 同上 | Stage 10 成功后写指纹 | 新增 | L5263-L5285 |
| `researchclaw/pipeline/stage_fingerprint.py` | `build_fingerprint` / `write_fingerprint` / `load_success` / `render_success_block` | 新增 | — |
| `researchclaw/pipeline/stage_snapshot.py` | `SnapshotInfo` / `snapshot_stage` / `list_snapshots` / `restore_snapshot` / `parse_snapshot_arg` | 新增 | — |
| `researchclaw/pipeline/runner.py` | Stage 10 重入前快照钩子 | 改 | L909-L933 |
| 同上 | 正常返回出口调用 `flush_run_lessons` | 改 | 返回出口（见 §3.4） |
| `researchclaw/cli.py` | `run --restore-snapshot` | 改 | L2090 附近 |
| 同上 | 恢复执行分支（进入 pipeline 前） | 改 | 紧随 L303-L310 |
| 同上 | `atexit` 收尾 + SIGTERM → `SystemExit` | 改 | L459-L478 |
| `researchclaw/config.py` | `MemoryConfig` 三个键 | 改 | L852-L862 |
| 同上 | `ExperimentConfig.stage10_snapshot_keep` | 改 | L739-L743 |
| 同上 | `_parse_experiment_config`（L1742）/ `_parse_memory_config`（L1997）解析新键 | 改 | memory / experiment 两段 |
| `tests/test_p347_lesson_index.py` | 12 例 | 新增 | — |
| `tests/test_p347_stage_snapshot.py` | 9 例 | 新增 | — |
| `tests/test_p347_success_and_flush.py` | 9 例 | 新增 | — |

## 3. 接口细则

### 3.1 U-1 索引与召回

**签名归一化**（纯函数）：

```python
_PATH_RE = re.compile(r"(?:[A-Za-z]:)?[\\/][^\s:]+")
_HEX_RE = re.compile(r"\b[0-9a-f]{8,}\b")
_NUM_RE = re.compile(r"\b\d+\b")
_WS_RE = re.compile(r"\s+")

def normalize_error(text: str) -> str:
    t = _PATH_RE.sub("<path>", text or "")
    t = _HEX_RE.sub("<hex>", t)
    t = _NUM_RE.sub("<n>", t)
    return _WS_RE.sub(" ", t).strip().lower()
```

**存储**：

- 目录：`Path(config.memory.store_dir) / "lessons" / f"{project_key}.jsonl"`
  （默认相对 run 的 `cwd`，沿用 `MemoryConfig.store_dir`，不新增根目录）。
- `upsert`：读文件 → 以 `lesson_id` 为键合并；已存在则 `occurrences += 1`、更新
  `last_seen/run_ids`（最多 20 个）并保留原 `first_seen`；不存在则追加一行。
- 文件损坏：逐行解析，坏行跳过并计数；**不重写**原文件（只追加）。
- 并发：复用 `researchclaw.runtime.filelock.exclusive_lock`（同 `step_journal` 先例）。

**召回**：

```python
def recall(...):
    records = [r for r in self._load(project_key)
               if r.stage_num == stage_num and r.outcome != "ineffective"]
    scored = [(r, _score(r, topic_key, gate, error_code, files)) for r in records]
    hits = sorted(scored, key=lambda x: (-x[1], x[0].last_seen), reverse=False)
    return _apply_budget(hits, limit=limit, budget_chars=budget_chars)
```

- `_score` 中的 `time_decay_weight` 直接复用
  [decay.py L9](../../researchclaw/memory/decay.py#L9)；不重复实现衰减。
- `render_recall_block` 每行：
  `- [gate/code] description[:160] (files[:3]) repair=... id=<lesson_id>`；
  超预算则截断最后一行，不超 800 字。
- trace：写 `stage-10/lesson_recall.json`
  `{"hits":[{"id":...,"score":...,"reasons":[...]}],"budget_chars":800,"rendered_chars":...}`。

**接线**：

- `_cross_run_contract_rules(run_dir)`：保留 `_CURATED_CONTRACT_RULES`，把「Recent Stage 10
  failures on this machine」段替换为 `render_recall_block(...)`；无命中时只返回 curated 块。
- `_run_lessons_summary(run_dir)`：本 run 摘要保持原格式（L629-L666），其后追加索引命中
  （去重，预算 600 字）。
- 两个函数都从 `MemoryConfig` 读取开关；`off` 时索引不读不写。

### 3.2 U-2 快照与恢复

**钩子位置**：`runner.execute_pipeline` 的阶段循环内，`started` 判定之后、
`_write_stage_start` 之前（L909-L933）：

```python
if stage in SNAPSHOT_STAGES and _snapshot_keep > 0:
    try:
        snapshot_stage(run_dir, stage, reason="pre_rerun", keep=_snapshot_keep)
    except Exception:  # noqa: BLE001 - snapshot must not break a run
        logger.warning("stage snapshot skipped", exc_info=True)
```

**快照实现**：

- 目录命名：`stage-{nn:02d}_v{k}`；`k` 取同阶段现有 `_v(\d+)` 最大值 + 1。
- 用 `os.replace`/`Path.rename`（同盘原子）；跨盘失败 → 返回 `None` 并记录。
- `snapshot_meta.json`：

```json
{"schema":"stage-snapshot/v1","stage":10,"version":2,"reason":"pre_rerun",
 "created_at":"2026-12-10T06:00:00+00:00","was_completed":true,
 "verdict_status":"failed","files_sha256":{"methods.py":"sha256:..."}}
```

- `keep` 清理：只删 `reason=="pre_rerun"` 且版本号最小的多余项，永不删 `manual/pre_restore`。

**恢复**：

- CLI：`researchclaw run ... --restore-snapshot CODE_GENERATION:2`；
  `parse_snapshot_arg` 只接受 `STAGE_NAME:VERSION`，非法即退出码 2。
- 命名消歧：`stage_snapshot.restore_snapshot` 与既有
  [isolation.restore_snapshot](../../researchclaw/experiment/isolation.py#L124)、
  [editor.restore_snapshot](../../researchclaw/hitl/editor.py#L80) 同名但语义无关；
  依赖模块路径天然消歧，实施时**不得**裸 `from ... import restore_snapshot` 进共享命名空间。
- `restore_snapshot`：
  1. 校验版本与 meta；
  2. 当前 `stage-10` 若存在 → 先 `snapshot_stage(reason="pre_restore")`；
  3. `shutil.copytree(snapshot, stage-10)`（`dirs_exist_ok=False`，目标已改名腾空）；
  4. 原子改写 `checkpoint.json`（规则见 DESIGN §5.2）；
  5. 追加 `run_dir/restore_events.jsonl`：`{ts,stage,version,was_completed,pre_restore_version}`。
- 恢复发生在 `run` 参数解析之后、`execute_pipeline` 之前；恢复后本轮从该阶段继续
  （默认 `from_stage` 仍按 CLI 传入值，不自动改）。
- 与 `code_version` 门禁的关系：恢复只改文件与 checkpoint，不改 `deploy_manifest.json`；
  resume 仍可能被 `CodeVersionMismatch` 拒绝——这是有意的可复现性约束，文档注明。

### 3.3 U-3 成功指纹

**写入点**：`_execute_code_generation_impl` 中 `_record_gate(stage_dir, "grant", "pass")`
之后、`return StageResult` 之前（L5263-L5285）。

```python
_fp = build_fingerprint(stage_dir, run_dir, metric=metric, gates=_gate_status,
                        probe_ok=_probe_ok, attempts=_attempts, elapsed_sec=elapsed)
try:
    write_fingerprint(stage_dir, _fp)
    upsert_success_index(run_dir, _fp, store_dir=memory_store_dir(run_dir))  # best-effort
except Exception:
    logger.warning("stage10 fingerprint write failed", exc_info=True)
```

- `_gate_status` 从 `gate_report.json` 读取；缺 gate 或非全 pass 时不写指纹。
- `blueprint_sha256` 对 `architecture_spec.yaml` 原始字节求 sha256（不存在则空串）。
- `monitor_classes`：`ast.parse(methods.py)` 顶层 `ClassDef` 名，最多 20 个。
- 成功索引：`memory.store_dir/success/<project_key>.jsonl`，一行一个指纹；
  `load_success` 取 `topic_key + metric` 匹配的最新一行。
- 注入：仅在生成 prompt 中追加 `render_success_block`（≤400 字），
  内容限文件顺序、monitor 类名、metric、gate 摘要；**不含任何代码**。

### 3.4 U-4 收尾兜底

**`flush_run_lessons`**：

```python
def flush_run_lessons(run_dir, results, *, error="", recorded=None):
    entries = []
    for r in results:
        stage_num = int(getattr(r, "stage", 0))
        err = getattr(r, "error", None)
        if err and str(getattr(r, "status", "")).lower().find("failed") >= 0:
            sig = error_signature(str(err))
            if (stage_num, sig) in (recorded or set()):
                continue
            entries.append((stage_num, sig, str(err)))
    for stage_num, sig, err in entries:
        record_stage_lesson(run_dir, stage_num=stage_num, status="failed",
                            error=err, repair_action="run_flush")
    _write_run_summary(run_dir, results, error=error, flushed=len(entries))
    return len(entries)
```

- `recorded` 由调用方传入已写入集合；默认空集时按 `run/evolution/lessons.jsonl`
  现有 `(stage_num, error_sig)` 去重（无 `error_sig` 的旧行按 `normalize_error` 现算）。
- 无论是否新增条目，都写/覆盖 `run/evolution/run_summary.json`（原子写）。
- 正常出口：`execute_pipeline` 每个 `return results` 之前调用一次（实施时逐一核对；
  现有唯一出口 `return results` 在 runner.py L1587）。
- 异常/kill 兜底：`cmd_run` 在 `execute_pipeline` 前注册
  `atexit.register(flush_run_lessons, run_dir, results, ...)`；`results` 用同一 list 对象
  （先置空 list，调用后 `extend`，避免闭包重绑定问题）。
- SIGTERM：`cmd_run` 安装 `signal.signal(SIGTERM, ...)` 抛 `SystemExit(128+signum)`
  （SIGTERM=143），使 `atexit`/except 兜底可执行；SIGKILL 不承诺。

## 4. 数据格式

`run/evolution/lessons.jsonl`（v2，向后兼容）：

```json
{"stage_name":"code_generation","stage_num":10,"category":"experiment",
 "severity":"error","description":"Stage code_generation failed: ...",
 "timestamp":"...","run_id":"g7-baseline-p346","files":["methods.py"],
 "symbol":"compute_tau_kl","gate":"symbol_contract","repair_action":"...",
 "project_key":"ab12...","topic_key":"cd34...","error_sig":"ef56...",
 "outcome":"unknown","occurrences":1}
```

`memory/lessons/<project>.jsonl`：与上行同构，但 `run_ids` 为数组、`occurrences` 累计。

`stage-10/stage_fingerprint.json`：

```json
{"schema":"stage10-fingerprint/v1","run_id":"g7-baseline-p346",
 "topic_sha256":"...","metric":"Change-point detection F1 score",
 "blueprint_sha256":"...","files":[{"name":"methods.py","sha256":"sha256:...","lines":479}],
 "monitor_classes":["HiddenStateTauKLMonitor","FrechetAdjointMonitor"],
 "gates":{"alignment":"pass","metric_scan":"pass","smoke":"pass","probe":"pass",
          "entrypoint":"pass","evidence":"pass","grant":"pass"},
 "probe_ok":true,"attempts":26,"elapsed_sec":2860.9,
 "code_version":"0.1.0+abcd1234","created_at":"..."}
```

## 5. TDD 计划（先红后绿）

| # | 用例 | 期望 |
|---|---|---|
| T-1 | `normalize_error` 去路径/行号/哈希/数字 | 两个不同行号同一签名 |
| T-2 | `project_key` 隔离 | 两个临时项目互不命中 |
| T-3 | `topic_key` 规范化 | 大小写/空白差异视为同主题 |
| T-4 | null 主题不命中 | 无 topic → 0 命中 |
| T-5 | `upsert` 幂等 | 同 lesson 两次 → `occurrences=2` 单行 |
| T-6 | 打分排序 | 同签名 > 同 gate > 仅同文件 |
| T-7 | 预算 | 10 条候选只渲染 ≤5 条 / ≤800 字 |
| T-8 | outcome 过滤 | `ineffective` 不召回 |
| T-9 | v1 lesson 兼容 | 旧行可解析且默认字段正确 |
| T-10 | 召回块无代码 | 不含 `def ` / `class ` 代码片段 |
| T-11 | `snapshot_stage` keep=3 | 第 4 次重入删最旧 `pre_rerun` |
| T-12 | 快照元数据 | `was_completed`/`verdict_status` 正确 |
| T-13 | 恢复成功 | 目录内容与快照一致，快照仍在 |
| T-14 | 恢复前自动快照 | 当前版本进入 `pre_restore` |
| T-15 | checkpoint 改写 | completed → `last_completed_stage=10` |
| T-16 | 非法 `STAGE:VERSION` | 解析失败，非零退出 |
| T-17 | 指纹仅全绿写 | 任一 gate 非 pass → 不写 |
| T-18 | 指纹无代码 | JSON 不含源码字段 |
| T-19 | 失败跑不写指纹 | `status=failed` → 文件不存在 |
| T-20 | flush 幂等 | 重复调用新增 0 条 |
| T-21 | flush 补未记录阶段 | 只有未记录项入账 |
| T-22 | run_summary | 最终状态/最后阶段/错误可读 |
| T-23 | `off` 开关 | 召回空、索引不写、行为同 P-346 |
| T-24 | `keep=0` | 不产生任何 `stage-10_v*` |

红→绿记录方式：每个用例先写失败断言并保存 pytest 输出，实现后记录 `passed` 数量；
再跑 Stage 10 相关回归（p330/p334/p340/p342/p344/p346 套件）。

## 6. 版本与兼容性核验

| 依赖 | 版本/下限 | 核验 |
|---|---|---|
| Python | ≥3.11 | 只用 3.11 已有语法 |
| `hashlib/json/ast/pathlib/dataclasses/shutil/os` | stdlib | 无新增依赖 |
| `runtime.filelock` | 仓内既有 | 复用 `exclusive_lock` |
| `memory.decay.time_decay_weight` | 仓内既有 | 直接调用，不复制公式 |
| lesson v1 读取方 | 只追加字段 | 旧行解析测试 T-9 |
| `checkpoint.json` 读取方 | 字段不变 | 只写既有键，不新增必填键 |

## 7. 低效排除

| 低效做法 | 替代 | 理由 |
|---|---|---|
| 每次召回全量解析所有 run 目录 | 只读项目索引单文件 | O(项目 lessons) 而非 O(全部 run) |
| 每条 lesson 都调 embedding | v0 不做向量；纯签名字符串匹配 | 无网络、无依赖、可复现 |
| 快照整 run | 只快照 `stage-10/` | 体积可控，恢复语义清晰 |
| 恢复时跑全套 gate | 只改盘，下一步正常 gate | 避免双跑与时间放大 |
| 每个出口各写一遍 summary | 单一 `flush_run_lessons` + 幂等 | 防重复账本 |
| 指纹存完整文件内容 | 只存 `sha256/lines` 与类名 | 防跨 run 代码污染 |

## 8. 回退点

| 变更 | 回退 |
|---|---|
| U-1 召回 | `memory.cross_run_lessons=off`（代码回退则删除索引模块与两处接线） |
| U-2 快照 | `experiment.stage10_snapshot_keep=0`；删除 runner 钩子 |
| U-3 指纹 | 删除写入块与 `render_success_block` 注入 |
| U-4 flush | 删除正常出口调用与 CLI `atexit`；失败点写入保留 |
| 配置键 | 保留默认值即可，删除解析分支 |

## 9. 风险与缓解

| 风险 | 缓解 |
|---|---|
| 索引写并发损坏 | `exclusive_lock` + 逐行容错解析，损坏不重写 |
| 负迁移 | `outcome=ineffective` 过滤 + `code_version` 变化降权（T-8） |
| 快照误删用户目录 | 只清理本模块 `pre_rerun` 命名且带合法 meta 的目录 |
| 恢复后 checkpoint 与磁盘不一致 | 先快照后覆盖；checkpoint 原子写；失败回滚改名 |
| `atexit` 在测试中触发真实写盘 | `run_dir` 为临时目录的用例显式注销；`off` 时不注册 |
| 指纹被当作质量门 | 指纹不参与任何 gate，只进提示 |

## 10. 派生需求登记（DR）

- **DR-1**（实施订正，批 A）：索引根解析改为「绝对 `store_dir` 直接用；相对值锚定
  `run_dir.parent`（artifacts 根）」，而非相对 cwd。原因：cwd 随 run 变化，会把索引退化为
  per-run，跨 run 召回失效。已同步 DESIGN D-40-2。
- **DR-2**（实施订正，批 A）：`upsert` 在 `exclusive_lock` 内**原子重写**项目 JSONL，
  不是纯追加。原因：`occurrences` 与 `outcome` 需单行合并；坏行读取时跳过、不重写原文件。
- **DR-3**（契约变更，批 A）：未被索引的 legacy lesson（P-347 前写入）不再被召回，
  `test_p301_contract_rules.py::test_sibling_lessons_are_summarised` 改为
  `test_legacy_sibling_lessons_are_not_recalled`，并新增
  `test_indexed_sibling_lesson_is_recalled`。原因：B-40 R-1 负迁移防护要求 topic 硬过滤，
  不能把无 topic 的旧行当作本主题经验。
- **DR-4**（实施增强，批 A）：`atexit` 注册放在 `execute_pipeline` 内（闭包直接看到 partial
  `results`），CLI 额外安装 SIGTERM→`SystemExit(128+signum)` 并在异常分支补 flush；
  比原计划「仅 CLI atexit」更强，且正常出口会 `atexit.unregister` + 显式 flush。
- **DR-5**（口径说明，批 A）：失败点没有独立的 `error_code` 字段，索引写入时以 `gate` 充当
  `error_code`；签名仍以 `error_sig` 为准，不影响召回打分。
- **DR-6**（实施补充，批 B）：EH-6「checkpoint 写失败回滚」需要显式撤销逻辑——restore 在
  checkpoint 写失败时删除已恢复目录并把 `pre_restore` 快照改名回原位（`RuntimeError` 上抛）；
  补 3 个计划外用例（EH-1 索引坏行 / EH-4 rename 失败 / EH-6 回滚），P-347 合计 32 例。
- **DR-7**（实施订正，批 B）：`build_fingerprint` 的 `gates/probe_ok/attempts` 允许缺省，
  缺省时从 `gate_report.json` / `integration_probe.json` 现读（gate attempt 取最大值）；
  签名与 DESIGN §5.3 一致，仅参数语义放宽为可选。
- **DR-8**（实施补充，批 B）：`upsert_success_index`/`load_success` 增加显式 `store_dir`
  参数（缺省 `memory_store_dir(None)`）；生成注入点传 `memory_store_dir(run_dir)`，
  与 U-1 索引同一根，避免 cwd 漂移。
- **DR-9**（Step 10 审计 P1 修复）：成功索引**写端**原漏传 `store_dir`（锚定 cwd），
  与读端（锚定 `run_dir.parent`）不同根 → `load_success` 恒 None，U-3 跨 run 延续静默失效。
  修复：写端传 `store_dir=memory_store_dir(run_dir)`；补回归
  `test_success_index_write_read_share_run_anchored_root`。
- **DR-10**（Step 10 审计 P2 修复）：① `_read_max_attempt` 原为占位（恒 0/1），改为真读
  `gate_report.json` 各 gate 的 `attempt` 最大值，补回归 `test_fingerprint_attempts_reads_max_gate_attempt`；
  ② recall 同分排序原为 `last_seen` 升序，改 `reverse=True`（score 与 last_seen 均降序），对齐 DESIGN §5.1。
- **DR-11**（Step 10 审计登记，不在本批修复）：① `mark_outcome` 零调用者——`resolved` 标记
  属 M-5 效果验证（RESEARCH C 级后续），本批只接线 `recurred`（with_occurrence）；召回仅过滤
  `ineffective`，故 resolved 未接线不影响本批功能。② recall 的 3 分「signature」项当前匹配
  `error_code`（DR-5 下 = gate），与 gate 项重复；完整 `error_sig` 打分与 `recall_limit/
  recall_budget_chars` 配置消费留待 M-5。③ 生成期召回不传 gate/files（尚无具体错误），
  排序退化为 topic+decay 属预期；修复期可按当前 gate/files 细化，留待后续。

## 11. 验收映射

| DESIGN | 实施/测试 |
|---|---|
| U-1 结构化召回 | T-1..T-10 |
| U-2 快照/恢复 | T-11..T-16 |
| U-3 成功指纹 | T-17..T-19 + T-10 |
| U-4 收尾兜底 | T-20..T-22 |
| 开关与回退 | T-23/T-24 + §8 |
| 隔离不变式 | T-2/T-4 |

## 12. Review（Step 6，独立 pass）

> **独立性声明**：正文由主会话撰写；本节勾选于完稿后的独立 pass——机械复核由
> **同基座新会话子代理**执行（A/B/C/D/E 六组逐项比对），主会话补核虚构扫描与
> 出口行号。异构基座本环境不可用，留待用户以异构模型补审（同 DESIGN §10 声明）。

### 12.1 机械复核（独立 pass，2026-12-10）

| 组 | 覆盖项 | 结果 |
|---|---|---|
| A 锚点 | `LessonEntry`+`to_dict/from_dict`（evolution L89-124）、`record_stage_lesson`（L271-332）、`_cross_run_contract_rules`/`_run_lessons_summary`（L588-670）与注入点（L3266/L3556/L4919）、grant pass + DONE 出口（L5263/L5285-5290）、阶段循环钩子位（runner L910→L931）、CLI `--from-stage`（L2089-2091）与 `run_dir.mkdir`（L303）、`_parse_experiment_config`（L1742）/`_parse_memory_config`（L1997）、memory/ 8 文件、6 个新文件均不存在 | 9/9 PASS（F-1/F-2 订正后） |
| B 既有符号 | `exclusive_lock`（filelock L59-90）、`time_decay_weight`（decay L9）、`_CURATED_CONTRACT_RULES`、`gate_report.json`（stage10_gates L19 / hook_runtime L232）、`stage_verdict.json`（stage_verdict L22）、`integration_probe.json`（integration_probe L1667）、`Stage.CODE_GENERATION=10`（stages L41）、`return results`（runner L1587）、`cmd_run`（cli L158） | 9/9 PASS |
| C 虚构扫描 | 18 个计划新增符号中 17 个全仓 0 命中；`restore_snapshot` 与既有 `isolation.restore_snapshot`（L124）/`editor.restore_snapshot`（L80）同名不同义——已按 F-3 在 §3.2 加消歧约束 | PASS（1 项登记） |
| D stdlib/惯例 | `shutil.copytree(dirs_exist_ok)` 3.8+、`os.replace` 等均 stdlib；测试命名符合 `test_pNNN_*.py` 惯例 | 2/2 PASS |
| E 一致性 | 配置键与默认值逐字一致（cross_run_lessons 默认 project_topic、recall_limit=5、recall_budget_chars=800、stage10_snapshot_keep=3）；预算 800/600/400 一致；TDD 24 例与 §11 验收映射 1:1；批 A/B 与 U-3 依赖 U-1 一致；快照恢复语义与 DESIGN §5.2 一致；DESIGN §4.1 八模块 = §2 文件集合 | 6/6 PASS |

**诚实结果列**：机械复核发现 3 项，已全部就地修正：

| ID | 发现 | 严重度 | 修正 |
|---|---|---|---|
| F-1 | §2 表配置解析行写「`_from_dict` 解析新键」，仓内无此函数名 | 中 | 改为 `_parse_experiment_config`（L1742）/ `_parse_memory_config`（L1997） |
| F-2 | §3.4 写「正常出口当前至少 L1510 附近」，实际唯一 `return results` 在 runner.py L1587 | 低 | 已订正并注明「唯一出口」 |
| F-3 | 计划新增 `stage_snapshot.restore_snapshot` 与既有 `isolation`/`editor` 同名符号冲突（非虚构，模块路径可消歧） | 提示 | §3.2 增加命名消歧约束（禁止裸导入） |

### 12.2 检查项

- [x] 所有接口签名可实现且与 DESIGN 一致（12.1 A/E 组）
- [x] 依赖版本真实存在（stdlib，Python ≥3.11；无 3.12+ API）
- [x] 无虚构库/函数（F-1 订正后：计划新增符号均在 §2 声明，声称已存在者 9/9 锚定）
- [x] 低效排除表覆盖主要路径（§7 六条，含并发锁与幂等去重）
- [x] 伪代码引用的内部 helper（`_score`/`_apply_budget`/`_load`/`_write_run_summary`）均已在 §3 声明为将被定义

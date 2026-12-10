---
id: arc-stage10-last-good-entrypoint-IMPLEMENTATION
type: design
version: 1.1
status: verified
date: 2026-12-09
depends: [arc-stage10-last-good-entrypoint-DESIGN]
upstream: arc-stage10-last-good-entrypoint-DESIGN
---

# 实施：Stage 10 晚期写入守卫与入口 last-good（P-342）

> 基于 [DESIGN.md](./DESIGN.md) v1.0（status=verified，Step 4 通过）。
> 代码锚点均为 commit `68cd5df`；本文件只描述实施，不含代码提交。

## 1. 实施顺序与提交单元

| 单元 | 内容 | 依赖 | 可独立回退 |
|---|---|---|---|
| U-1 | `codegen_evidence.contract_delta_problems` | 无 | 是 |
| U-2 | `_new_contract_issues` 委托 U-1 | U-1 | 是 |
| U-3 | `entrypoint_checkpoint.py`（save/load/restore） | U-1 | 是 |
| U-4 | CodeAgent 三个合并点 + 快照调用 | U-1/U-3 | 是 |
| U-5 | Stage probe 判据 + 终局恢复 + alignment 重算 | U-1/U-3 | 是 |
| U-6 | 入口采样、白名单、`canonical_metric_lines` | U-5 | 是 |

建议单批提交（六个单元共享不变式），但每个单元保留独立 revert 面。

## 2. 变更清单

| 文件 | 符号 | 类型 | 锚点 |
|---|---|---|---|
| `researchclaw/pipeline/codegen_evidence.py` | `contract_delta_problems` | 新增 | — |
| `researchclaw/pipeline/stage_impls/_code_generation.py` | `_new_contract_issues` | 改（委托） | L981-L1041 |
| 同上 | `_generate_entrypoint` | 改（采样） | L1131-L1254 |
| 同上 | `_ensure_entrypoint` | 改（`best_of` + 快照） | L1257-L1439 |
| 同上 | probe repair 判据 | 改 | L4876-L4894 |
| 同上 | 终局 gate 恢复 | 改 | L4988-L5006 |
| 同上 | alignment 重算 | 新增块 | probe 循环之后、gate 之前 |
| `researchclaw/pipeline/entrypoint_checkpoint.py` | 新模块 | 新增 | — |
| `researchclaw/pipeline/code_agent.py` | `_merge_late_write` / `_record_late_write` | 新增 | 紧随 L2716 |
| 同上 | `_targeted_file_repair` 合并 | 改 | L3994-L4001 |
| 同上 | `_fix_runtime_error` 兜底合并 | 改 | L3868-L3882 |
| 同上 | `_phase4_review` 合并 | 改 | L4183-L4189 |
| 同上 | `_protect_entrypoint` | 改（快照回退） | L2716-L2738 |
| 同上 | `generate()` 快照落盘 | 新增 | L643-L654 |
| 同上 | `_generate_entrypoint_file` 快照落盘 | 改 | L2250-L2313 |
| `researchclaw/pipeline/entrypoint_contract.py` | `_ENTRY_CALLABLES` / `_zero_arg_callable` | 改/新增 | L31-L39 |
| 同上 | `synthesize_entrypoint` | 改（last_good + 零参过滤） | L424-L461 |
| 同上 | `canonical_metric_lines` | 新增 | — |
| `tests/test_p342_late_write_guard.py` | 14 用例 | 新增 | — |

W-4（alignment regen，L4266-L4308）**不在本清单**：该路径已有 `_new_contract_issues`
+ 整包回滚守护（DESIGN §3.2 标「不改」），实施无变更。

## 3. 接口细则

### 3.1 U-1 `contract_delta_problems`

```python
def contract_delta_problems(
    before: Mapping[str, str],
    after: Mapping[str, str],
    blueprint: Mapping[str, Any] | None,
    metric: str = "",
) -> list[str]:
```

实现：从 `_new_contract_issues` 原样搬迁三个块，**消息文本逐字不变**：

1. 语法：仅当 `before[name]` 可解析、`after[name]` 不可解析时报告
   `"{name}: syntax error ({exc.msg}, line {exc.lineno})"`。
2. 入口：`after` 中 `_entrypoint_contract_issues` 相对 `before` 的新增项，前缀 `"main.py: "`。
3. 符号：按文件取 `missing_symbols(after) - missing_symbols(before)`，报告
   `"symbol contract: {name} loses {', '.join(lost[:6])}"`。

回退点：删除函数并让 `_new_contract_issues` 恢复内联（见 U-2）。

### 3.2 U-2 `_new_contract_issues` 委托

```python
def _new_contract_issues(before, after, blueprint, metric=""):
    problems = contract_delta_problems(before, after, blueprint, metric)
    # 原 imports / data_entry / call_site / preflight 四段保持原样追加
    return problems
```

约束：输出顺序必须保持「核心三类 → imports → data_entry → call_site → preflight」，
以 `tests/test_p330_contract_preflight.py` 等既有断言为准。

回退点：把三行委托还原为原内联块。

### 3.3 U-3 `entrypoint_checkpoint`

```python
CHECKPOINT_CODE = "entrypoint_last_good.py"
CHECKPOINT_META = "entrypoint_last_good.json"
SCHEMA = "entrypoint-checkpoint/v1"

@dataclass(frozen=True)
class CheckpointMeta:
    sha256: str
    bytes: int
    source: str      # initial | repair | recovered
    saved_at: str
    metric: str

def save(
    stage_dir: Path, code: str, *, source: str, metric: str = "",
    blueprint: Mapping[str, Any] | None = None,
) -> CheckpointMeta | None
def load(stage_dir: Path, *, metric: str = "", blueprint=None) -> tuple[str, CheckpointMeta] | None
def restore(stage_dir: Path, files: dict[str, str], *, metric: str, blueprint=None) -> tuple[bool, str]
```

实施要点：

- `save`：先判 `entrypoint_issues(code)==[]`；有蓝图时再判
  `missing_symbols(blueprint, "main.py", code)==[]`；不通过返回 `None`。
  原子写：先写 `entrypoint_last_good.py.tmp` → `os.replace`，再写 meta（同法）。
- `load`：读 meta → 校验 `schema` → 重算 `sha256` → 重跑入口契约与符号契约；
  任一不符返回 `None`（不信任 meta 声明）。
- `restore`：
  1. `snapshot = load(...)`，失败返回 `(False, "no_checkpoint")`；
  2. `candidate = {**files, "main.py": snapshot}`；
  3. `problems = contract_delta_problems(files, candidate, blueprint, metric)`；
     非空返回 `(False, reason)`；
  4. 写 `stage_dir/"experiment"/"main.py"`，返回 `(True, "restored")`。
- 依赖仅 `hashlib/json/os/pathlib/dataclasses` 与
  `codegen_evidence` / `entrypoint_contract`；**不 import** `code_agent` 或
  `stage_impls._code_generation`（避免循环）。

回退点：删除模块与两处调用（U-4/U-5），行为等同 P-340。

### 3.4 U-4 CodeAgent

**合并守卫**

```python
def _merge_late_write(
    self, files: dict[str, str], incoming: dict[str, str], *, phase: str,
) -> dict[str, str]:
```

- 合并前 `blueprint = load_blueprint(self._stage_dir)` 一次。
- 逐文件：非 `.py` 跳过；`candidate = {**merged, name: code}`；
  `problems = contract_delta_problems(merged, candidate, blueprint, self._metric)`；
  有问题则记录并跳过该文件，否则 `merged = candidate`。
- 记录：`repair_trace(phase="late_write_rejected", file=name, reason="contract_regression",
  extra={"rejected_phase": phase, "reasons": problems[:6], "before_bytes": ..., "after_bytes": ...})`
  并调用 `_record_late_write(...)` 写 `stage-10/late_write_guard.json`
  （读-改-写，FIFO 20 条；文件损坏时重建，不抛异常）。

**替换点**

| 位置 | 旧 | 新 |
|---|---|---|
| L3994-L4001 | `merged.update(fixed)` | `return self._merge_late_write(files, fixed, phase="targeted_repair")` |
| L3878-L3882 | `merged.update(fixed)` | `return self._merge_late_write(files, fixed, phase="exec_fix")` |
| L4183-L4189 | `files.update(fixed)` + 两守卫 | `_guard_rewrites` → `_merge_late_write(..., phase="review")` → `_protect_entrypoint` |

**`_protect_entrypoint` 快照回退**

```python
if entrypoint_issues(new_main) and not entrypoint_issues(old_main):
    keep old
elif entrypoint_issues(new_main):
    snapshot = load(self._stage_dir, metric=self._metric, blueprint=...)
    if snapshot: keep snapshot
```

判定基准与 DESIGN F-1 一致：旧 main 与快照都用
`entrypoint_issues==[]` 且 `contract_delta_problems(当前 files, 候选)==[]`。

**快照落盘**

- `generate()` 在 `best = SolutionNode(...)` 之后、Review 之前：
  `save(self._stage_dir, best.files.get("main.py",""), source="initial", metric=self._metric)`。
- `_generate_entrypoint_file` 成功返回前：`save(..., source="repair")`。
- 保存失败只记录 warning，不影响主流程。

回退点：删除 `_merge_late_write` 调用即恢复原合并；快照调用可单删。

### 3.5 U-5 Stage

**probe repair 判据**：把 L4883-L4887 两条 ad-hoc 换为

```python
_probe_regressions = _new_contract_issues(
    _probe_sources, _probe_candidate, _probe_blueprint, metric,
)
```

`_probe_blueprint` 在 probe 循环前 `load_blueprint(stage_dir)` 一次（复用 `_alignment_bp`）。

**终局恢复**：L4988 之后、`_record_gate("entrypoint","fail")` 之前：

```python
_restored, _reason = restore(
    stage_dir, files, metric=metric, blueprint=load_blueprint(stage_dir),
)
if _restored:
    _disk_main = (exp_dir / "main.py").read_text(encoding="utf-8")
    _entry_issues = _entrypoint_issues(_disk_main)
    if not _entry_issues:
        _record_gate(stage_dir, "entrypoint", "pass", extra={"restored": True})
        _record_repair_trace(stage_dir, phase="entrypoint_restored", file="main.py",
                             reason=_reason)
    else:
        _entry_issues = _entry_issues  # 维持原失败路径
```

只尝试一次；恢复被跳过或被拒绝时沿用原 FAILED 原因，并追加
`entrypoint_restore_skipped: <reason>` 或 `entrypoint_restore_rejected: <reason>`。

**alignment 重算**：probe 循环结束、gate 记录之前：

```python
from researchclaw.pipeline.stage10_alignment import hard_checks
_fresh = hard_checks(config.research.topic, files, _alignment_bp, exp_plan)
_old = _safe_json_loads(
    (stage_dir / "alignment_report.json").read_text(encoding="utf-8"),
) or {}
# verdict 规则与 build_report（stage10_alignment.py L478-480）逐字一致：
# A1 干净时取 judge verdict；judge 未跑/缺失为 "unknown"
# （warn 模式下 unknown 既不修复也不阻塞，P-246 E1-e）。
_new_report = {
    **_old,
    "hard_failures": list(_fresh),   # hard_checks 已返回 list[dict]，勿再转换
    "verdict": "misaligned" if _fresh else str(
        (_old.get("judge") or {}).get("verdict", "unknown")
    ),
}
(stage_dir / "alignment_report.json").write_text(
    json.dumps(_new_report, indent=2), encoding="utf-8",
)
_record_gate(stage_dir, "alignment", "warn" if _fresh else "pass",
             exit_class="alignment_quality" if _fresh else "",
             reason="; ".join(
                 f"{d.get('code')}: {d.get('detail')}" for d in _fresh[:4]
             ))
```

**不调用** `build_report`（会触发 judge LLM）；旧报告缺失则跳过重算。

**`_ensure_entrypoint` 增参**：

```python
def _ensure_entrypoint(..., best_of: int = 1) -> dict[str, str]:
```

三个调用点（L3367 / L4278 / L4609）传 `best_of=_entry_best_of`，其中
`_entry_best_of = max(1, min(3, int(getattr(config.experiment, "stage10_repair_best_of", 2) or 1)))`。

写盘成功（L1422-L1427）后调用 `save(stage_dir, code, source="repair", metric=metric)`；
save 失败只记 warning，不影响主流程；trace phase `entrypoint_checkpoint_saved`。
CodeAgent 路径的 save 见 §3.4（`_generate_entrypoint_file` 返回前）。

回退点：`best_of=1` 即恢复单样本；删除恢复块即恢复原 gate 路径；alignment 块可单删。

### 3.6 U-6 入口采样与合成

```python
def _assess_entrypoint_sample(
    code: str, files: dict[str, str], blueprint, metric: str,
) -> list[str]:
    """entrypoint_contract + declared symbols + introduced contract issues."""
```

`_generate_entrypoint(..., samples: int = 1)` 内部：

```python
for _sample in range(1, samples + 1):
    resp = _chat_with_prompt(...)
    code = _extract_named_block(...) or _extract_code_block(...)
    issues = _assess_entrypoint_sample(code, files, blueprint, metric)
    _record_repair_trace(..., phase="entrypoint_sample",
                         extra={"sample": _sample, "samples": samples,
                                "sample_elapsed_ms": ...})
    if code.strip() and not issues:
        return code
    ...
```

- 采样只作用于首次调用（`max_attempts=2`）；P-326 的带因重试保持 `samples=1`。
- **总调用上限 = 2×2 + 1 = 5**（现状 3，+2），见 DR-1。
- `best_of=1` 时与 P-340 完全一致。

`entrypoint_contract.py`：

```python
# 现状为 7 项（L31-L39：main/run/run_experiment/train/evaluate/experiment/execute）；
# 下列 10 项为改后目标态。
_ENTRY_CALLABLES = ("main","run","run_experiment","train","train_model",
                    "fit_model","evaluate_model","evaluate","experiment","execute")

def _zero_arg_callable(node: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
    """所有必填位置/关键字参数都有默认值（含 *args/**kwargs 视为可选）。"""

def synthesize_entrypoint(
    files: Mapping[str, str], metric: str, *, last_good: str | None = None,
) -> str | None:
```

- `last_good` 非空且通过 `entrypoint_issues` → 直接返回；
- 否则只接受零参/全默认参的顶层函数；`train_model(config, dataset)` 被跳过（不猜签名）；
- `canonical_metric_lines(metric)` 返回两行**精确字面量**：

```python
('print("METRIC_DEF: <metric> | direction=higher | desc=measured")',
 'print(f"<metric>: {value:.6f}")')
```

由 `_entrypoint_skeleton` 与 `build_entrypoint_prompt` 原样引用；拒绝信息追加
`expected_literal=<metric>`。

回退点：`samples=1` + `last_good=None` 即恢复旧行为。

## 4. 数据格式

`stage-10/entrypoint_last_good.json`：

```json
{"schema":"entrypoint-checkpoint/v1","sha256":"sha256:...","bytes":4924,
 "source":"initial","saved_at":"2026-12-09T06:10:00+00:00","metric":"change_point_detection_f1_score"}
```

`stage-10/late_write_guard.json`：

```json
{"rejected":[{"ts":"...","phase":"exec_fix","file":"main.py",
  "reasons":["main.py: main.py missing `if __name__ == \"__main__\":` block"],
  "before_bytes":4924,"after_bytes":2675}]}
```

`repair_trace` 新 phase：`late_write_rejected`、`entrypoint_checkpoint_saved`、
`entrypoint_restored`、`entrypoint_sample`、`alignment_recheck`。

## 5. TDD 计划（先红后绿）

测试文件：`tests/test_p342_late_write_guard.py`，18 例（14 计划 + 4 边界）。

| # | 用例 | 期望（红→绿） |
|---|---|---|
| T-1 | 语法回归 vs 继承 | 新坏报 1 条；旧已坏不报 |
| T-2 | 入口回归 vs 继承 | 新丢 guard 报；旧已丢不报 |
| T-3 | 符号丢失按文件 | 只报丢失文件 |
| T-4 | `_new_contract_issues` 输出对账 | 与内联版逐字相同 |
| T-5 | `save` 拒绝非法入口 | 返回 `None`，不落盘 |
| T-6 | `load` 拒绝篡改 | 改 1 字节 → `None` |
| T-7 | `restore` 成功 | 返回 `(True,"restored")`，磁盘更新 |
| T-8 | `restore` 拒绝回归 | 返回 `(False,...)`，磁盘不变 |
| T-9 | exec-fix 回包含 config-as-main | 保留原 main，写 trace/guard json |
| T-10 | probe 候选破坏入口 | 拒绝该文件 |
| T-11 | 入口采样首个失败第二个通过 | `samples_used=2` |
| T-12 | `best_of=1` 对账 | 调用数与 P-340 相同 |
| T-13 | 合成入口 | 零参 `train` 可用；`train_model(cfg,ds)` 跳过；`last_good` 优先 |
| T-14 | 指标字面量 | 两行与 `metric` 精确一致 |
| T-15 | 继承语法错误不报 | 旧已坏不报（delta 语义） |
| T-16 | 继承入口问题不报 | 旧已丢不报（delta 语义） |
| T-17 | `CheckpointMeta` 冻结与哈希 | 返回 meta，`sha256:` 前缀，metric 归一 |
| T-18 | 判据异常 fail-safe（ADD F-1 修复） | judge 抛异常 → 保旧文件 + `judge_error` 记录 |

### 5.1 Step 9 执行记录（2026-12-09）

| 阶段 | 读数 | 说明 |
|---|---|---|
| 红 | `ImportError: cannot import name 'contract_delta_problems'`（collection 失败） | 先写 17 个测试，未实现时全部不可收集 |
| 绿 | `17 passed in 0.38s` | 实现 U-1..U-6 后全过 |
| 相关回归 | `test_p3xx` 33 套件 **275 passed** | 含 p301/p303/p307/p317/p318/p321/p325/p326/p328/p330/p334/p338/p340 |
| 全量 | **5050 passed / 6 failed / 111 skipped**（421.7 s） | 6 项均为既有环境失败（Keras 3 ×4、Windows shell hook、bash 路径）；较 P-340 的 5033 恰增 17 |

实施期两项订正（见 §10）：DR-5（采样判据不提前做跨文件契约，保 P-326 时序）、
DR-6（`stage_dir` 显式传参，禁止 `exp_dir.parent` 推断导致快照跨测试泄漏）。

红→绿记录：每个用例先提交失败态（pytest 输出 `FAILED`），实现后记录
`passed` 数量；最终跑既有 Stage 10 相关回归（p330/p334/p338/p340 等）。

## 6. 版本与兼容性核验

| 依赖 | 版本/下限 | 核验 |
|---|---|---|
| Python | `>=3.11`（pyproject L5） | 新代码只用 3.11 已有语法 |
| `hashlib.sha256` / `os.replace` | stdlib | 3.11 可用 |
| `dataclasses` / `ast` / `json` / `pathlib` | stdlib | 3.11 可用 |
| 第三方依赖 | 0 新增 | pyproject 不改 |
| `repair_trace` 读取方 | 只追加字段 | 旧字段不变 |
| `stage10_repair_best_of` | 已存在（P-340） | 不新增配置键 |

## 7. 低效排除

| 低效做法 | 替代 | 理由 |
|---|---|---|
| 每次写入跑全量 14 码 preflight | 守卫只跑语法/入口/符号 delta；preflight 仍在既有事务边界 | O(files) AST，避免每轮全项目检查 |
| 每文件重复 `load_blueprint` | 每次合并加载一次并复用 | 磁盘 YAML 解析只一次 |
| 同一代码多次 `ast.parse` | `contract_delta_problems` 内 before/after 各解析一次 | 避免 O(n²) |
| 用 `build_report` 重算 alignment | 只跑 `hard_checks` + 保留 judge | 避免额外 LLM 调用 |
| CodeAgent 入口生成也加采样 | 只在 stage 入口重写采样 | 避免双路径计费 |
| 快照每次写都 fsync 目录 | 文件级 `os.replace` | 原子性足够，避免 I/O 放大 |
| guard json 无上限追加 | FIFO 20 条 | 防日志膨胀 |

## 8. 回退点

| 变更 | 回退 |
|---|---|
| U-1/U-2 | 删除 `contract_delta_problems`，恢复 `_new_contract_issues` 内联 |
| U-3 | 删除模块与调用 |
| U-4 | 恢复 `merged.update(fixed)` 与 `files.update(fixed)` |
| U-5 probe 判据 | 恢复两条 ad-hoc 检查 |
| U-5 终局恢复 | 删除 restore 块 |
| U-5 alignment 重算 | 删除重算块 |
| U-6 采样 | `stage10_repair_best_of=1` |
| U-6 合成 | `synthesize_entrypoint(last_good=None)` |

## 9. 风险与缓解

| 风险 | 缓解 |
|---|---|
| 守卫判据误杀 | 只拒绝新增问题；继承问题不阻断（T-1/T-2 覆盖） |
| 快照陈旧 | load 复跑契约；restore 前 delta 判定 |
| 采样成本 | 上限 5 次，`best_of=1` 回退 |
| probe 判据变严 | 拒绝即不写盘，比写坏安全；失败仍走原诊断 |
| 恢复掩盖真实回归 | 只恢复一次；恢复后仍失败保留原错误并追加 `entrypoint_restore_*` 原因 |

## 10. 派生需求登记（DR）

- **DR-1**（设计订正）：DESIGN §4.4 写「2×2=4」，实施发现 `_ensure_entrypoint`
  在 P-326 还有一次带因重试，实际上限为「2 attempts×2 samples + 1 重试 = 5」。
  已同步 DESIGN §4.4；`best_of=1` 时仍为 3。
- **DR-2**（设计订正）：DESIGN §4.5「重算 alignment 报告」若调用 `build_report`
  会产生额外 judge LLM 调用；实施改为 `hard_checks` + 保留既有 judge 结论。
  已同步 DESIGN §4.5。
- **DR-3**（实施订正）：§3.5 初稿误用虚构 helper `_failure_dict`（`hard_checks`
  已返回 `list[dict]`，无需转换），且 verdict 规则误写为保留旧 report verdict；
  已改为 `list(_fresh)` 并对齐 `build_report` L478-480 的规则（A1 干净时取
  judge verdict，缺失为 "unknown"）。DESIGN §4.5 无矛盾，不需改。
- **DR-4**（实施补充，Step 8 裁决）：① 快照 save 覆盖两条入口生成路径——Stage
  `_ensure_entrypoint`（写盘后）与 CodeAgent `_generate_entrypoint_file`（返回前），
  DESIGN §3.4 控制流已补注；② 新增 trace phase `entrypoint_checkpoint_saved`
  （DESIGN §3.4 未列）；③ `late_write_guard.json` 损坏时重建、不抛异常
  （DESIGN §7 错误表未列，实施补充）。
- **DR-5**（实施订正，Step 9）：采样判据只做「入口契约 + 声明符号」，**不含**
  `_new_contract_issues` 的跨文件/增量契约检查。原因：把后者提前到采样会抢占 P-326
  的「拒绝原因回传重试」时序（`test_failed_retry_falls_back_to_deterministic_recovery`
  由 2 次调用降为 1 次）。跨文件契约仍在 `_ensure_entrypoint` 写盘前判定，语义未丢失。
- **DR-6**（实施订正，Step 9）：`_ensure_entrypoint` 新增显式 `stage_dir` 参数，
  **不再用 `exp_dir.parent` 推断**。原因：测试中 `exp_dir=tmp_path` 时其父目录被多个
  用例共享，快照会跨测试泄漏（`test_falls_back_to_synthesized_driver` 读到上一个用例
  的 VALID_MAIN）。未传 `stage_dir` 时不读写快照，行为等同 P-340。
- **DR-7**（实施登记，Step 10 ADD 审计）：① `contract_delta_problems` 的语法解析
  捕获 `(SyntaxError, ValueError)` 超集（legacy 仅 SyntaxError）——ValueError 来自
  ast 的源码解码失败，属更稳健的 fail-safe；② P-240 截断升级重试位于采样循环内，
  最坏 2×2×2+1=9 次调用（DR-1 的 5 按每样本 1 次计）；两者均朝 fail-safe/既有行为
  方向，不构成语义变更。

## 11. 验收映射

| RESEARCH | 实施/测试 |
|---|---|
| A-1 写入不回退 | T-1/T-2/T-9/T-10 |
| A-2 快照 + 恢复 | T-5/T-6/T-7/T-8 |
| A-3 入口白名单/复用 | T-13 |
| A-4 规范名字面量 | T-14 |
| A-5 入口 N=2 + trace | T-11/T-12 |
| A-6 语义不变 | T-4 + 既有回归 |
| A-7 离线回放 | T-9（用 p340 7 文件 + 3 快照构造） |
| A-8 成本读数 | T-11/T-12 + trace 字段 |

## 12. Review（Step 6，独立 pass）

> **独立性声明**（RULE-4 / RULE-5）：正文由主会话（GLM 基座）撰写；本节勾选于完稿后的
> 独立 pass——机械复核由**同基座新会话子代理**执行（A/B/C/D/E 五组逐项比对），
> 主会话另行核对 `hard_checks`/`build_report`/`to_dict` 的真实签名与伪代码忠实度。
> 异构基座本环境不可用，留待用户以异构模型补审（同 RESEARCH §8 / DESIGN §9 声明）。

### 12.1 机械复核（独立 pass，2026-12-09，commit `68cd5df`）

| 组 | 覆盖项 | 结果 |
|---|---|---|
| A 锚点 | `_generate_entrypoint` L1131-L1254、`_ensure_entrypoint` L1257-L1439（初稿写 1430，F-3 已订正）、调用点 3 处（L3367/L4278/L4609）、快照落盘区间 L643-L654、`synthesize_entrypoint` L424-L461、三合并点 + `_protect_entrypoint`、probe 判据、终局 gate | 10/10 PASS（1 项偏差已订正） |
| B 既有符号 | `missing_symbols`(L754)、`normalize_metric`(L1019)、`load_blueprint`(L98)、`entrypoint_issues`(L132)、`patch_entrypoint_guard`(L233)、`annotate_silent_handlers`(L167)、`build_entrypoint_prompt`(L305)、`self._metric`(L524/L545)、`_entrypoint_skeleton`(L672)、`_assess_repair_candidate`(L304)、`repair_trace.record` 关键字、`hard_checks`→`list[dict]`(L185-190)、`AlignmentReport.to_dict`(L57)、`build_report` verdict 规则(L478-480) | 14/14 PASS |
| C 虚构扫描 | `_failure_dict` **虚构（F-1 已订正）**；其余 9 个计划新增符号均在 §2 声明；`_new_contract_issues` 现存于 L981 | 1 项 FAIL → 已订正 |
| D stdlib 下限 | hashlib/os.replace/dataclasses/ast/json/pathlib/内置泛型/union 语法均 ≤3.11；无 3.12+ API（无 itertools.batched、Path.walk 等） | PASS |
| E 一致性 | DR-1/DR-2 已同步 DESIGN（L199-201/L226-229）；§3.4 合法基准与 DESIGN §4.3 一致；A-1..A-8 映射 1:1（A-3 的 `train_model` 跳过属 DESIGN D-342-6 有意弱化，非错位） | PASS |

**诚实结果列**：机械 + 语义复核**发现 4 项**，已全部就地修正：

| ID | 发现 | 严重度 | 修正 |
|---|---|---|---|
| F-1 | §3.5 伪代码使用虚构 helper `_failure_dict`（仓内不存在、§2 未声明） | 高 | 改为 `list(_fresh)`（`hard_checks` 已返回 `list[dict]`） |
| F-2 | §3.5 verdict 规则误写为保留旧 report verdict；`build_report`（L478-480）实际为 A1 干净时取 judge verdict | 中 | 已对齐 build_report 规则并注明 unknown 的 warn 语义 |
| F-3 | §2 锚点 `_ensure_entrypoint` 结束行 L1430，实际 L1439 | 低 | 已订正 |
| F-4 | §3.6 白名单 10 项为目标态，现状 7 项，防实施误读 | 提示 | 已注明现状与目标态 |

### 12.2 检查项

- [x] 所有接口签名可实现且与 DESIGN 一致（12.1 A/B/E2）
- [x] 依赖版本真实存在（stdlib，Python ≥3.11，pyproject L5；无 3.12+ API）
- [x] 无虚构库/函数（F-1 订正后：计划新增符号均在 §2 声明，声称已存在者 14/14 锚定）
- [x] 低效排除表覆盖主要路径（§7 七条，含 O(n²) AST 与重复蓝图解析）
- [x] DR-1/DR-2/DR-3 已登记并留痕（DR-1/2 同步 DESIGN；DR-3 为实施层订正，DESIGN 无矛盾）

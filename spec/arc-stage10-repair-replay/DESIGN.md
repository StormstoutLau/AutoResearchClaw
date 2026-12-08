---
id: arc-stage10-repair-replay-DESIGN
type: design
version: 1.0
status: draft
date: 2026-12-08
depends: [arc-stage10-repair-replay-RESEARCH]
upstream: arc-stage10-repair-replay-RESEARCH
---

# 设计：Stage 10 修复回放与效能评估（B-38 M4 / P-337）

## 1. 目标

在 P-281 的 `researchclaw replay` 上补齐 M1/M3 的可观测读数，不改变 Stage 10 运行时语义：

```
corpus case / run dir
        │
        ├─► legacy gates (syntax/entrypoint/contract/scoping/metric_scan)  [既有]
        ├─► preflight gate (validate_stage10_candidate, 14 codes)          [新增]
        │
        ├─► G-1 拦截率（expected_preflight_codes vs actual）
        ├─► G-2 回滚率 / G-3 逃逸率（run dir 的 repair_trace）
        ├─► G-4 节省时长（replay 实测 + 反事实 avoided_seconds）
        └─► G-5 issue delta（expected vs actual / trace digests）
```

## 2. 设计依据

| 依据 | 决策 |
|---|---|
| P-336 §8.4 / Q-1 | corpus 复用 `tools/gate_replay/corpus/`；单 case ≤ 50 KB、总量 ≤ 1 MB |
| P-336 §8.4 / Q-2 | 三时钟分离：`replay_elapsed_ms` / `avoided_seconds` / `ci_billable_minutes` |
| P-336 §8.4 / Q-3 | 不新增 CLI；扩展 `researchclaw replay` |
| OR-1 | 现有 replay 只有 5 gate，必须包装 `validate_stage10_candidate` |
| OR-2 | 报告带 `schema_version` + `corpus_hash`，不跨版本比代码 |
| OR-3 | wall-clock 只报 median/p95 + 样本数，不做门禁 |
| OR-4 | corpus `timing` 只允许 `duration_source` + `avoided_seconds` |

## 3. 架构

### 3.1 新模块

`researchclaw/replay_metrics.py`（纯函数，无 I/O 副作用）：

| 接口 | 职责 |
|---|---|
| `preflight_gate(files, blueprint, metric, project)` | 调 `validate_stage10_candidate`，返回 gate + 结构化 codes/issues |
| `normalize_report(report)` | 剔除绝对路径（`path`/`project`/`case`）与 timing 字段 |
| `report_digest(report)` | 规范化 JSON 的 sha256 |
| `interception_metrics(case_reports)` | G-1：按 14 码统计 detected/expected/rate |
| `repair_metrics(trace_rows)` | G-2/G-3/G-5：从 `repair_trace` 行计算回滚/逃逸/新增 |
| `saved_duration_metrics(case_reports, trace_rows)` | G-4：replay median/p95 + avoided median/p95 + unmeasurable |
| `build_metrics(case_reports, trace_rows)` | 汇总 G-1..G-5 |
| `baseline_view(case_reports)` | 去掉 preflight gate 的 legacy 视图 |
| `compare_views(current, baseline)` | A-5：codes added/removed 与 gate 差异 |

### 3.2 接入点

| 文件 | 改动 |
|---|---|
| `researchclaw/replay.py` | `replay_path` / `replay_corpus` 增加 preflight gate、`metrics`、`timing`、`corpus_hash`、`baseline`；保留既有 5 gate 与 `expected.json` 语义 |
| `researchclaw/cli.py` | `replay` 子命令增加 `--metrics-output`、`--baseline`、`--repeat`、`--warmup`；不新增子命令 |
| `tools/gate_replay/corpus/` | `expected.json` 增加可选 `expected_preflight_codes`/`timing`；新增 1 个 preflight case |

### 3.3 数据流

1. `replay_path(root)`：读 `files/` + blueprint，跑 legacy gates；若 `with_preflight`，追加 preflight gate。
2. `replay_corpus(root)`：逐 case 回放，聚合 `precision` 与 `metrics`。
3. `replay_timed(root, repeats, warmup)`：丢弃 warmup，记录每次 `perf_counter` 耗时，计算 median/p95。
4. run dir：额外读 `stage-10/repair_trace.jsonl` 与 `attempts/stage-*/attempt-*.json`，供 G-2/G-3/G-4。
5. baseline：同一 corpus 去掉 preflight gate 重算，输出 `comparison`。

## 4. 指标定义

| ID | 公式 | 分母 | 缺失时 |
|---|---|---|---|
| G-1 | `detected / (detected + missed)`，按 `expected_preflight_codes` 逐码 | 有 expected 的 case 数 | `rate=null`，`applicable=0` |
| G-2 | `rolled_back / (rolled_back + accepted)` | trace 中的事务轮次 | `null` |
| G-3 | `stalled / (rolled_back + accepted + stalled)` | trace 中的事务轮次 | `null` |
| G-4 | `avoided_seconds` median/p95；`replay_elapsed_ms` 单独报 | 有 `timing`/attempt 的 case 数 | `unmeasured`，不填 0 |
| G-5 | `closed/new/unchanged`（expected vs actual；trace 只给 new/unchanged） | case 或 trace 轮次 | `null` |

## 5. 接口（关键签名）

```python
def replay_path(
    path: str | Path, *, registry: Mapping[str, GateRule] | None = None,
    preflight: bool = True,
) -> dict[str, Any]: ...

def replay_corpus(
    path: str | Path, *, registry: Mapping[str, GateRule] | None = None,
    preflight: bool = True, repeats: int = 1, warmup: int = 0,
) -> dict[str, Any]: ...

def build_metrics(
    case_reports: Sequence[Mapping[str, Any]],
    trace_rows: Sequence[Mapping[str, Any]] = (),
) -> dict[str, Any]: ...

def normalize_report(report: Mapping[str, Any]) -> dict[str, Any]: ...
```

## 6. 替代方案与拒绝理由

| 方案 | 内容 | 拒绝理由 / 代价 |
|---|---|---|
| A（采用） | 扩展 `replay.py` + 新 `replay_metrics.py` | 复用现有 CLI/corpus/测试；新增面仅一个纯函数模块 |
| B | 新建独立 `replay-eval` CLI + 新目录 | 形成双入口/双 corpus 真值源；违反 Q-3 |
| C | 引入 pytest-benchmark / MLflow 做指标 | 新依赖与服务；Q-2 已排除，测量纪律用 stdlib 内化 |
| D | 直接解析真实 p323/p327 run 目录 | run 不在仓内；只能做 optional run-dir 输入，不能作为主路径 |

## 7. 边界与非目标

- 不调 LLM、不执行生成代码、不重跑 B 站。
- 不改 Stage 10 运行时/evidence/数值契约。
- 不承诺提升修复质量；G-4 不做 CI 门禁。
- baseline 是“legacy gates 视图”，不是 P-330 前的真实代码。

## 8. 回退点

| 回退点 | 触发 | 回退动作 |
|---|---|---|
| `replay.py` gate 列表 | preflight 导致既有 case 误报 | `preflight=False` 恢复 P-281 行为 |
| CLI 新 flag | flag 影响既有调用 | 保留默认值，删除新 flag 即可 |
| corpus 新字段 | expected 解析失败 | 字段全部可选，缺省忽略 |
| 指标输出 | 数值争议 | 只保留 `replay_elapsed_ms` 与 `corpus_hash` |

## 9. Review（设计，独立 pass）

> `[自查·单视角]`（RULE-4）：DESIGN 完稿后重新对照 P-336 §8 裁决与现有 replay 代码复核。

- [x] D-1 preflight gate 复用 `validate_stage10_candidate`，未改 5 个 legacy gate
- [x] D-2 G-1..G-5 公式与 P-336 §8.6 一致，缺失值用 null/unmeasured
- [x] D-3 baseline 明确为“legacy gates 视图”，未冒充 P-330 前真实代码
- [x] D-4 替代方案 B/C/D 列出并拒绝，代价明确
- [x] D-5 边界：不调 LLM、不执行生成代码、不改 Stage 10 运行时
- [x] D-6 回退点覆盖 gate/CLI/corpus/指标四层
- [x] D-7 接口签名与 `replay_metrics.py` / `replay.py` 实际实现一致

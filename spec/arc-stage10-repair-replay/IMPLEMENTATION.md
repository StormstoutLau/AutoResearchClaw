---
id: arc-stage10-repair-replay-IMPLEMENTATION
type: design
version: 1.0
status: verified
date: 2026-12-08
depends: [arc-stage10-repair-replay-DESIGN]
upstream: arc-stage10-repair-replay-DESIGN
---

# 实施：P-337（B-38 M4 回放指标）

## 1. 文件清单

| 文件 | 类型 | 说明 |
|---|---|---|
| `researchclaw/replay_metrics.py` | 新增 | G-1..G-5、preflight gate、归一化、baseline 比较（纯函数） |
| `researchclaw/replay.py` | 修改 | 接入 preflight/metrics/timing/corpus_hash；保持 5 gate 兼容 |
| `researchclaw/cli.py` | 修改 | `replay` 增加 `--metrics-output` / `--baseline` / `--repeat` / `--warmup` |
| `tools/gate_replay/corpus/*/expected.json` | 修改 | 可选 `expected_preflight_codes` / `timing` |
| `tools/gate_replay/corpus/preflight-declared-file/` | 新增 | 覆盖 `declared_file_missing` |
| `tests/test_p337_replay_metrics.py` | 新增 | 定向 12 例 |
| `tests/test_gate_replay.py` / `test_gate_precision.py` | 回归 | 既有行为不变 |

## 2. 接口与回退点

| 接口 | 签名 | 回退点 |
|---|---|---|
| `preflight_gate` | `(files, blueprint, metric="", project=None) -> dict` | 内部 `try/except`，异常降级为 `preflight_unavailable` |
| `normalize_report` | `(report) -> dict` | 只删已知易变字段，未知字段保留 |
| `report_digest` | `(report) -> str` | 纯 sha256，无状态 |
| `interception_metrics` | `(case_reports) -> dict` | 无 expected → `applicable=0` |
| `repair_metrics` | `(trace_rows) -> dict` | 无 trace → 全 null |
| `saved_duration_metrics` | `(case_reports, trace_rows=()) -> dict` | 无 timing → `unmeasured` |
| `build_metrics` | `(case_reports, trace_rows=()) -> dict` | 单项失败不影响其他项（逐项 try） |
| `baseline_view` | `(case_reports) -> dict` | 只移除 preflight gate |
| `compare_views` | `(current, baseline) -> dict` | 只比较 code 集合与 gate ok |

## 3. 依赖与版本

| 依赖 | 版本 | 核验 |
|---|---|---|
| Python | ≥3.11（项目 requires-python） | `pyproject.toml` |
| `json` / `hashlib` / `statistics` / `time` | stdlib | 3.11 可用 |
| `dataclasses` / `typing` | stdlib | 3.11 可用 |
| 无新增三方依赖 | — | 不修改 `pyproject.toml` |

## 4. 低效排除

| 低效操作 | 排除方式 |
|---|---|
| 每指标重复读文件 | `replay_path` 一次读入，metrics 只消费报告 |
| 每 case 重复调 preflight | 每 case 一次 `validate_stage10_candidate` |
| timing 重复 corpus 聚合 | 只对单 case 计时；corpus 汇总不再重跑 |
| 全量 trace 反复扫描 | 一次读入 `repair_trace.jsonl`，按 phase 单遍计数 |
| 生成代码执行 | 永不执行；只做 AST/静态检查 |

## 5. TDD 红→绿记录

| 阶段 | 命令 | 读数 |
|---|---|---|
| 红 | `pytest tests/test_p337_replay_metrics.py -q` | 收集失败：`ModuleNotFoundError: researchclaw.replay_metrics` |
| 绿 | 同上 | **17 passed** |
| 相关回归 | `pytest tests/test_gate_replay.py tests/test_gate_precision.py -q` | **27 passed**（含 P-337 17 例） |
| 相关回归 | `pytest test_p330 + test_p332 + test_p334 + gate + p337 + rc_preflight` | **79 passed** |
| 全量 | `pytest tests -q` | **5020 passed / 111 skipped / 6 failed**（6 项均为本机既有环境失败：Keras 3 ×4、Windows bash 路径、shell hook；较 P-334 的 5003 恰增 17 条本批测试） |

## 6. Review（实施，独立 pass）

> `[自查·单视角]`（RULE-4）：实现完成后对照 DESIGN §5 与 IMPLEMENTATION §2 复核。

- [x] 依赖版本真实存在：仅 stdlib（`json/hashlib/math/statistics/time/copy/collections`），无新增三方依赖
- [x] stdlib API 在 Python ≥3.11 可用（未用 3.12+ API）
- [x] 所有签名可实现：`preflight_gate`/`build_metrics`/`normalize_report` 等与 DESIGN §5 一致
- [x] 无虚构库或函数
- [x] 低效操作已排除：corpus 只读一次、preflight 每 case 一次、trace 单遍计数
- [x] 未执行生成代码、未调用 LLM、未写 run 目录

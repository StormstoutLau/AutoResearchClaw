---
id: arc-stage10-repair-replay-CHECKLIST
type: design
version: 1.0
status: accepted
date: 2026-12-08
depends: [arc-stage10-repair-replay-IMPLEMENTATION]
upstream: arc-stage10-repair-replay-IMPLEMENTATION
---

# 检查表：P-337（B-38 M4 实施）

## 1. 功能验收（DoR / DoD）

| ID | 判据 | DoR | DoD | 证据 |
|---|---|---|---|---|
| A-1 | corpus schema 固定，含 provenance；单 case ≤ 50 KB、总量 ≤ 1 MB | P-336 Q-1 | 字段可解析；超限 case 不进入 corpus 测试 | `test_corpus_stays_within_size_bounds` |
| A-2 | 回放不调 LLM；两次运行归一化 digest 相同 | P-281 既有 | `normalize_report` 剔除 path/timing | `test_normalized_report_is_path_independent`、`test_report_digest_ignores_timing` |
| A-3 | G-1..G-5 含公式与分母 | P-336 Q-2 | 每项有 `rate`/`null` 与 `applicable`/`sample_count` | `test_interception_rate_uses_expected_codes`、`test_saved_duration_is_unmeasured_without_timing` |
| A-4 | 按 14 个 preflight code 分组 | OR-1 | `preflight` gate 输出 `codes`/`issues`；分组计数完整 | `test_preflight_gate_agrees_with_validator_vocabulary` |
| A-5 | baseline vs current 可对比 | P-335 §2.1 | 同一 corpus 输出 `baseline`/`comparison` | `test_baseline_comparison_excludes_preflight` |
| A-6 | runner 只读真实 run，输出独立目录 | P-335 §2.1 | 不写 `stage-10/`；只读 trace/attempt | `test_replay_does_not_write_the_run_dir` |
| A-7 | 不改运行时/evidence/数值契约 | B-38 非目标 | Stage 10 代码零改动；全量回归无新增失败 | §4 全量读数 |
| A-8 | JSON + 人类报告，含 corpus hash | P-335 A-8 | `corpus_hash`、`schema_version`、`unmeasurable_count` | `test_report_has_corpus_hash_and_schema` |

## 2. 文档一致性

| 检查项 | 结果 |
|---|---|
| RESEARCH §8 裁决与 DESIGN §2/§4 一致 | ✅ Q-1..Q-3 全部映射到 DESIGN §2/§4 |
| DESIGN 接口与 IMPLEMENTATION 文件清单一致 | ✅ 9 个接口对应 2 个模块 + CLI |
| IMPLEMENTATION 接口在 CHECKLIST 有验收项 | ✅ A-1..A-8 均绑定测试名 |
| 未承诺 LLM 回放 / 新 CLI / 运行时改动 | ✅ 非目标逐条保留 |

## 3. TDD

| 项 | 结果 |
|---|---|
| 先写失败测试 | ✅ `ModuleNotFoundError: researchclaw.replay_metrics` |
| 目标 + 反例（有/无 expected、有/无 timing、accepted/rolled_back） | ✅ 17 例覆盖正反形态 |
| 红→绿记录 | ✅ IMPLEMENTATION §5：红（收集失败）→ 绿 17 passed |

## 4. 全量与门禁

| 项 | 结果 |
|---|---|
| 定向 `test_p337` | ✅ **17 passed** |
| 相关回归 replay/精度 | ✅ **27 passed**（17 + gate 10） |
| 相关回归 preflight/metric/M3 | ✅ **79 passed**（7 套件） |
| 全量 `tests` | ✅ **5020 passed / 111 skipped / 6 failed**（6 项均为本机既有环境失败：Keras 3 ×4、Windows bash 路径、shell hook；较 P-334 的 5003 恰增 17 条本批测试） |
| dc_validator | ✅ 4 文件 0 违规 |
| step-gate / verify-anchor / backflow / step_enforce | ✅ step-gate 5/5、verify-anchor 11 真实、backflow 0、step_enforce digest_bound=1 |
| console_gen / repo_stats / roadmap-coverage / pre-commit | ✅ console 已刷新；repo_stats P=332 一致；roadmap missing=0；pre-commit 10/10 |

## 5. 取证矩阵（E1）

| 取证手段（等级） | 覆盖项 | 结果 |
|---|---|---|
| `pytest tests/test_p337_replay_metrics.py -q`（E1） | A-1..A-6/A-8 | ✅ 17 passed |
| `pytest tests/test_gate_replay.py tests/test_gate_precision.py -q`（E1） | A-2/A-7 | ✅ 10 passed |
| `python -m researchclaw replay tools/gate_replay/corpus --repeat 2 --warmup 1`（E1） | A-3/A-4/A-8 | ✅ 6 case MATCH；intercept 2/2；replay median 13.31 ms |
| 全量 `pytest`（E1） | 全局无回归 | ✅ 5020 passed / 111 skipped / 6 既有环境失败 |
| 静态读码（E3@commit） | A-6 只读边界 | ✅ `replay.py` 只读 `files/`/`expected.json`/trace |

## 6. 边界与回退

| 项 | 结果 |
|---|---|
| 未改 Stage 10 运行时 | ✅ `git diff` 仅 replay/metrics/CLI/tests/corpus/spec |
| 未新增依赖 | ✅ 仅 stdlib，`pyproject.toml` 未改 |
| `preflight=False` 可恢复 P-281 行为 | ✅ `test_preflight_can_be_disabled` |
| CLI 新 flag 均有默认值 | ✅ `--repeat=1` / `--warmup=0` / `--baseline=False` |

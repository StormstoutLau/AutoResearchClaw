---
id: arc-stage10-grant-metric-residual-IMPLEMENTATION
type: design
version: 1.0
status: verified
date: 2026-12-01
depends: [arc-stage10-grant-metric-residual-DESIGN]
upstream: arc-stage10-grant-metric-residual-DESIGN
---

# 实施：Grant 内容哈希与 W2 残项（P-256 / R-253c + R-253d）

## 1. 交付

| 文件 | 内容 |
|---|---|
| `researchclaw/runtime/grant.py` | `write_grant`/`write_granted`/`granted_write_files`/`verify_grant`/`record_denied`；`write_grant.json` + `grant_denied.jsonl` |
| `researchclaw/pipeline/stage_impls/_code_generation.py` | 交付与 5 处修复批次改为 `granted_write_files`；阶段末 `verify_grant` 记 gate `grant`；可选读取 `metrics.json` 供证据门 |
| `researchclaw/pipeline/metric_contract.py` | `validate_metrics` 增 canary/expected_conditions/per_condition；`parse/write/load_metric_expectation` |
| `researchclaw/pipeline/stage_impls/_execution.py` | Stage 11 写 `metric_expectation.json`；Stage 12 使用期望值与 stdout 第二解析复算 |
| `researchclaw/pipeline/codegen_evidence.py` | `evaluate_stage10_evidence` 可选接入 `validate_metrics` |
| `researchclaw/pipeline/entrypoint_contract.py` | main.py 提示增 `METRICS_JSON` 五字段与 `build_monitor_inputs` |
| `researchclaw/prompts/shared.py` | 单文件生成提示增 monitor 输入协商约定 |
| `tests/test_write_grant.py` | 6 例：记录、越界、哈希不符、篡改、缺失、修复刷新 |
| `tests/test_metric_contract.py` | 增 canary 三态、条件数、expectation roundtrip |
| `tests/test_entrypoint_contract.py` | 增 METRICS_JSON/builder 提示断言 |
| `tests/test_codegen_evidence.py` | 增 metrics 接入的两例 |

## 2. 实现要点

- **Grant**：`granted_write_files` 每批先写 manifest 再逐文件 `write_granted`；`write_granted` 用 `Path.resolve()` 校验 root 归属，哈希不符拒绝写。
- **阶段末**：最终 `files` 再刷新一次 grant，`verify_grant` 重哈希；漂移写 `grant_denied.jsonl` 并记 gate `grant` warn（`exit_class=hard_contract` 仅作为分类提示）。
- **canary**：`zero + higher` 时，baseline 缺失 → `metric_zero_unverified`；canary 缺失 → `metric_canary_missing`；canary=0/NaN → `metric_canary_zero`；非零 → warn `metric_zero`。
- **条件数**：`expected_conditions` 与 `per_condition` 数量不一致 → `metric_condition_count`。
- **Stage 11**：`parse_metric_expectation` 递归读取 `primary_metric/metric_key/metric`、`direction/higher_is_better`、`baseline`、`canary`、`conditions`；写 `stage-11/metric_expectation.json`。
- **Stage 12**：期望值只在 structured results 缺省时兜底；stdout 第二解析与主指标取最大值比较，相对误差 >1e-6 追加 `metric_recompute_mismatch` 并使 contract 失败。
- **证据门**：`metrics` 为 None 时行为不变；提供时把 `validate_metrics` 失败映射为 `metric_contract_<code>`。

## 3. 测试

- `python -m pytest tests/test_metric_contract.py tests/test_entrypoint_contract.py tests/test_codegen_evidence.py tests/test_write_grant.py -q` → **97 passed**。
- Stage 10 回归（simulated_guard/evidence_gate/generation_budget/fabrication_guards/probe_layers/alignment）→ **130 passed**。
- `python -m pytest tests/test_rc_executor.py -q` → **212 passed**。
- `test_metric_parser.py` + `test_metric_scan.py` → **30 passed**。

## 4. 边界

- Grant 仅覆盖 Stage 10 交付文件；不覆盖 CLI agent 沙箱写盘与任意工具写。
- `verify_grant` 漂移只记 warn，不把 DONE 改 FAILED（D-W6-5「失败记 grant_denied」）。
- B 站 R1/R3/R4/R9 演练（P-255）未执行，仍依赖部署环境。
- Stage 11/12「独立复算」实现为：Stage 11 从 plan 独立取期望，Stage 12 与 stdout 第二解析对照；不等价于重跑实验。

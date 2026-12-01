---
id: arc-stage10-grant-metric-residual-DESIGN
type: design
version: 1.0
status: verified
date: 2026-12-01
depends: [arc-stage10-grant-metric-residual-RESEARCH]
upstream: arc-stage10-grant-metric-residual-RESEARCH
---

# 设计：Grant 内容哈希与 W2 残项（P-256 / R-253c + R-253d）

## 1. 决策

| ID | 决策 | 被拒替代 | 理由 |
|---|---|---|---|
| D-G-1 | 新增 `runtime/grant.py`：`write_grant` 在写入批次前记录 `{rel_path: sha256}`；`write_granted` 校验路径在 root 内且哈希匹配 | 冻结一次全局 grant | 修复循环会合法改写，按批次记录才不误杀 |
| D-G-2 | 越界/哈希不符抛 `GrantDenied` 并追加 `grant_denied.jsonl`（code=`path_outside_root`/`path_not_granted`/`digest_mismatch`/`grant_file_missing`/`grant_digest_drift`） | 静默跳过 | 失败必须可审计 |
| D-G-3 | 阶段末 `verify_grant` 重哈希；漂移记 gate `grant`=warn（不阻断 DONE） | 直接 FAILED | 与 D-W6-5「记录失败」一致，避免把尾部审计变成新硬门 |
| D-M-1 | main.py 提示新增 `METRICS_JSON:` 行（metric/value/n_eval/per_condition/source），要求 measured，禁止 fallback 0 | 只保留 METRIC_DEF | 让运行时有结构化值可校验 |
| D-M-2 | 生成侧单文件提示新增 `build_monitor_inputs(dataset, config=None)` 约定 | 只改探针脚本 | 让 monitor 与探针共享输入协商 |
| D-M-3 | `validate_metrics` 增 `canary/expected_conditions/per_condition`：零指标+零 baseline 需非零 canary；条件数不符拒绝 | 仅保留 baseline | 落实 D-8 的 canary 与 n_eval/per-condition 一致性 |
| D-M-4 | Stage 11 独立解析 `exp_plan.yaml` 写 `metric_expectation.json`；Stage 12 读取 baseline/canary/conditions | Stage 12 自己重解析 | 两条独立路径可对照，且保留期望快照 |
| D-M-5 | Stage 12 用 `_parse_metrics_from_stdout` 做第二解析，与主指标相对误差 >1e-6 记 `metric_recompute_mismatch` | 只信任单一来源 | 复算一次，暴露解析漂移 |
| D-M-6 | `evaluate_stage10_evidence` 增可选 `metrics`；提供时调 `validate_metrics`，否则保持名称检查 | 强制生成 mock 指标 | Stage 10 通常无运行值，避免误杀 |

## 2. 接口

```python
# researchclaw/runtime/grant.py
GRANT_NAME = "write_grant.json"
DENIED_NAME = "grant_denied.jsonl"
def write_grant(stage_dir, root, files, *, attempt=None) -> dict: ...
def write_granted(path, text, *, root, grant, stage_dir, attempt=None) -> Path: ...
def granted_write_files(stage_dir, root, files, *, attempt=None) -> list[str]: ...
def verify_grant(stage_dir, root) -> dict: ...

# researchclaw/pipeline/metric_contract.py
def validate_metrics(..., baseline=None, canary=None,
                     expected_conditions=None, per_condition=None): ...
def parse_metric_expectation(exp_plan: str) -> dict: ...
def write_metric_expectation(stage_dir, exp_plan: str) -> dict: ...
def load_metric_expectation(run_dir) -> dict: ...

# researchclaw/pipeline/codegen_evidence.py
def evaluate_stage10_evidence(..., metrics=None, metric_direction="",
                              n_eval=None, baseline=None, canary=None): ...
```

## 3. 行为

```text
Stage 10 delivery
  → write_grant(files)
  → write_granted(each)  # path + sha256
  → repairs: write_grant(files) → write_granted
  → verify_grant → gate grant pass/warn + grant_denied.jsonl

Stage 11
  → parse exp_plan → metric_expectation.json

Stage 12
  → load expectation（baseline/canary/conditions）
  → validate_metrics（canary、条件数）
  → stdout 第二解析 → 相对误差 >1e-6 → metric_recompute_mismatch
```

## 4. 非目标

- 不做 B 站演练（P-255）；不改变 `stage10_metric_contract` 默认值与 P-247 的 gate 语义。
- Grant 只覆盖 Stage 10 交付文件，不覆盖任意工具/沙箱写盘。

## 5. 验收

见 [RESEARCH §4](./RESEARCH.md) A-1..A-7。

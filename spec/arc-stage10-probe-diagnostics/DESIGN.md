---
id: arc-stage10-probe-diagnostics-DESIGN
type: design
version: 1.0
status: verified
date: 2026-12-04
depends: [arc-stage10-probe-diagnostics-RESEARCH]
upstream: arc-stage10-probe-diagnostics-RESEARCH
---

# 设计：Stage 10 失败可诊断性（P-290）

## 1. 决策

| ID | 决策 | 被拒替代 | 理由 |
|---|---|---|---|
| D-290-1 | 把既有 `_execute_code_generation` 改名为 `_execute_code_generation_impl`，新增同名包装器，在 `finally` 调用 `_write_protocol_profile_best_effort(stage_dir)`；agent 模式跳过 | 在 9 个 FAILED return 前逐个插入写入 | 早退分支多，逐个改容易漏；`finally` 一次覆盖 DONE/FAILED 且不改变 impl 控制流 |
| D-290-2 | 在 `integration_probe` 新增 `build_probe_diagnostics` / `write_probe_diagnostics`，失败时原子写 `probe_report.json`；探针失败分支把该文件加入 `artifacts`，并在 gate 记录中加锚点与 extra | 只在日志里打印；把诊断塞进 `integration_probe.json` 的 `raw` | 独立文件便于机读与 CI 归档；不改既有 `integration_probe.json` 结构 |
| D-290-3 | 诊断写失败返回 `None`，不抛异常、不改变 FAILED 结果 | 让诊断异常冒泡 | 诊断不能掩盖真实失败 |
| D-290-4 | `expected` 由失败步骤映射（train/data/dataset_shape/monitor/entrypoint 等），`actual` 从 error 的 `train entry signature (...)` 提取 | 重新执行生成代码取签名 | 探针已算过签名；重跑可能产生副作用 |

## 2. 接口

```python
# researchclaw/pipeline/integration_probe.py
PROBE_REPORT_NAME = "probe_report.json"

def build_probe_diagnostics(result: ProbeResult, *, target: str = "") -> dict: ...
def write_probe_diagnostics(
    stage_dir: Path, result: ProbeResult, *, target: str = "",
) -> Path | None: ...

# researchclaw/pipeline/stage_impls/_code_generation.py
def _write_protocol_profile_best_effort(stage_dir: Path) -> None: ...
def _execute_code_generation(...) -> StageResult: ...       # wrapper
def _execute_code_generation_impl(...) -> StageResult: ...  # 原实现
```

## 3. `probe_report.json` 字段

| 字段 | 含义 |
|---|---|
| `ok/layer/code/failed_step` | 与 `ProbeResult` 一致 |
| `target` | 优先取调用方传入的修复目标，否则 `result.files[0]` |
| `expected` | 失败步骤对应的契约文本（如 `train_model(config, dataset) -> model with forward()`） |
| `actual` | `train` 步骤实测签名；无法解析时为空串 |
| `error` | 原始错误文本 |
| `traceback_tail` | 最后一个失败步骤 traceback 的后 20 行 |
| `anchors` | 固定 `["stage-10/integration_probe.json"]` |
| `steps` | `[{step, ok}]` 摘要 |
| `files/recorded_at` | 目标候选与写入时间 |

## 4. 行为

```text
_execute_code_generation
  try:    _execute_code_generation_impl(...)
  finally:
          agent 模式? 跳过
          否则 write_protocol_profile(stage_dir)   # 失败只 debug 日志

探针 hard_fail
  → write_probe_diagnostics(stage_dir, probe, target=probe_target)
      成功 → artifacts += probe_report.json；gate anchors 前置该文件
      失败 → 不追加 artifact，anchor 只保留 integration_probe.json
  → artifacts += protocol_profile.json（由 finally 实际写入）
  → record_gate("probe", "fail", extra={failed_step, target})
  → return FAILED (exit_class=probe_contract)
```

## 5. 非目标

- 不改探针判定、修复提示、白名单与重试策略。
- 不新增配置项，不改变 DONE 产物集合。

## 6. 验收

见 [RESEARCH §6](./RESEARCH.md) A-1..A-7；测试与门禁结果见 [IMPLEMENTATION](./IMPLEMENTATION.md) 与 [CHECKLIST](./CHECKLIST.md)。

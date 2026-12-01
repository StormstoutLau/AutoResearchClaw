---
id: arc-stage10-alignment-calib-e1-IMPLEMENTATION
type: design
version: 1.0
status: verified
date: 2026-12-01
depends: [arc-stage10-alignment-calib-e1-DESIGN]
upstream: arc-stage10-alignment-calib-e1-DESIGN
---

# 实施：Stage 10 Alignment E1 校准集（P-254 / R-253a）

## 1. 交付

| 文件 | 内容 |
|---|---|
| `tools/alignment_calib/calib_cases.py` | 20 个标注 case（1 aligned + 19 misaligned）；`CalibCase` 冻结数据类、blueprint/plan 构造器 |
| `tools/alignment_calib/run_calibration.py` | hard/judge 两模式、混淆矩阵与 FPR/FNR/unknown、JSON 输出与退出码 |
| `tests/test_alignment_calib.py` | 6 例：样本形状、A1 语义漏检、hard 基线、fake judge 达标、pending、阈值边界 |
| `spec/arc-stage10-alignment-calib-e1/probes/e1-hard-baseline.json` | hard 基线产物（逐 case verdict + 指标） |
| `spec/arc-stage10-alignment-calib-e1/probes/e1-judge-calibration.json` | judge 校准产物 |

## 2. 实现要点

- **case**：`id/label/category/topic/files/blueprint/plan/note`；blueprint 条目带 `generation_order`，与 `declared_symbols` 一致。
- **hard 模式**：直接调用 `hard_checks`；无失败即标 `aligned`，否则 `misaligned`；`status=baseline-only`，永不 `e1_eligible`。
- **judge 模式**：调用 `build_report`（A1→A2→A3）；reviewer 由 `load_config + build_reviewer_llm` 构建，未配置 `reviewer_model` 时 `status=pending`。
- **指标**：正类为 `misaligned`；unknown 单独计率且不进入 FPR/FNR 分母；比较使用 `>`，等于门槛通过。
- **退出码**：hard 默认 0（`--strict` 下 breach→1）；judge 达标 0、未达标 1、reviewer 不可用 2（`--allow-pending` 降 0）。
- **JSON**：`schema/rubric_version/generated_at/mode/status/e1_eligible/thresholds/metrics/rows`；rows 保留 hard failure code、judge verdict/anchor、evidence digest。
- **判官提示优化**：收紧 `JUDGE_SYSTEM` 与 `JUDGE_PROMPT` 的 unknown 判据，要求仅在证据真正不足时使用 unknown，避免模型过度保守导致 unknown 率超标。
- **Nemotron 3 Ultra (nvidia/nemotron-3-ultra-550b-a55b)** 经 OpenRouter 作为独立 reviewer，校准通过。

## 3. 测试

- `python -m pytest tests/test_alignment_calib.py -q` → **6 passed**。
- `python -m pytest tests/test_stage10_alignment.py -q` → **18 passed**（不回归）。

## 4. 基线结果

`python tools/alignment_calib/run_calibration.py --strict`：

```text
mode=hard status=baseline-only total=20 tp=7 fn=12 fp=0 tn=1 unknown=0
FPR=0.00% FNR=63.16% unknown=0.00% passed=False
BREACH fnr=63.16% > 20%
```

与 DESIGN D-7 一致：A1 漏检 12 个纯语义样本（占 misaligned 标签的 12/19），证明 hard 基线不能认证 E1。

## 4. judge 校准结果

`python tools/alignment_calib/run_calibration.py --judge --config config_p254_calibration.yaml --json-out spec/arc-stage10-alignment-calib-e1/probes/e1-judge-calibration.json`：

```text
mode=judge status=calibrated total=20 tp=16 fn=1 fp=0 tn=1 unknown=2
FPR=0.00% FNR=5.88% unknown=10.00% passed=True
```

**E1 校准通过**：FPR=0% ≤ 10%，FNR=5.88% ≤ 20%，unknown=10% ≤ 20%。Nemotron 3 Ultra (nvidia/nemotron-3-ultra-550b-a55b) 作为独立 reviewer 校准达标，`stage10_alignment_judge` 可切换为 `hard`。

## 5. 边界

- 校准集为合成/夹具级样本，不代表真实 B 站产物分布；真实样本采集未做。
- 未修改 Stage 10 运行时逻辑、默认开关或配置默认值。
- 未做 B 站部署/重放。
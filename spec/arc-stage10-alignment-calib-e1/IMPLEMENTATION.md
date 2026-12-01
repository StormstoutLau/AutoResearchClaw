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
| `tools/alignment_calib/calib_cases.py` | 20 个标注 case（10 aligned + 10 misaligned）；`CalibCase` 冻结数据类、blueprint/plan 构造器 |
| `tools/alignment_calib/run_calibration.py` | hard/judge 两模式、混淆矩阵与 FPR/FNR/unknown、JSON 输出与退出码 |
| `tests/test_alignment_calib.py` | 6 例：样本形状、A1 语义漏检、hard 基线、fake judge 达标、pending、阈值边界 |
| `spec/arc-stage10-alignment-calib-e1/probes/e1-hard-baseline.json` | hard 基线产物（逐 case verdict + 指标） |

## 2. 实现要点

- **case**：`id/label/category/topic/files/blueprint/plan/note`；blueprint 条目带 `generation_order`，与 `declared_symbols` 一致。
- **hard 模式**：直接调用 `hard_checks`；无失败即标 `aligned`，否则 `misaligned`；`status=baseline-only`，永不 `e1_eligible`。
- **judge 模式**：调用 `build_report`（A1→A2→A3）；reviewer 由 `load_config + build_reviewer_llm` 构建，未配置 `reviewer_model` 时 `status=pending`。
- **指标**：正类为 `misaligned`；unknown 单独计率且不进入 FPR/FNR 分母；比较使用 `>`，等于门槛通过。
- **退出码**：hard 默认 0（`--strict` 下 breach→1）；judge 达标 0、未达标 1、reviewer 不可用 2（`--allow-pending` 降 0）。
- **JSON**：`schema/rubric_version/generated_at/mode/status/e1_eligible/thresholds/metrics/rows`；rows 保留 hard failure code、judge verdict/anchor、evidence digest。

## 3. 测试

- `python -m pytest tests/test_alignment_calib.py -q` → **6 passed**。
- `python -m pytest tests/test_stage10_alignment.py -q` → **18 passed**（不回归）。
- 样本校验：20 个 id 唯一、10/10 标签；3 个语义样本在 A1 下 `hard_failure_codes=[]` 且 verdict=`aligned`。

## 4. 基线结果

`python tools/alignment_calib/run_calibration.py --strict`：

```text
mode=hard status=baseline-only total=20 tp=7 fn=3 fp=0 tn=10 unknown=0
FPR=0.00% FNR=30.00% unknown=0.00% passed=False
BREACH fnr=30.00% > 20%
```

与 DESIGN D-7 一致：A1 漏检 3 个纯语义样本（条件分支相同、指标恒常数、数据泄漏），证明 hard 基线不能认证 E1。

## 5. judge 校准状态

- 本机无已配置的 reviewer 模型；`--judge --config config.researchclaw.example.yaml --allow-pending` 实测：

```text
mode=judge status=pending total=20 tp=7 fn=0 fp=0 tn=0 unknown=13
FPR=0.00% FNR=0.00% unknown=65.00% passed=False
BREACH unknown=65.00% > 20%
judge unavailable: llm.reviewer_model is unset; E1 pending
```

- 因此 `stage10_alignment_judge` 保持 `warn`；待配置独立 reviewer 后重跑：
  `python tools/alignment_calib/run_calibration.py --judge --config <yaml> --json-out <path>`。

## 6. 边界

- 校准集为合成/夹具级样本，不代表真实 B 站产物分布；真实样本采集未做。
- 未修改 Stage 10 运行时逻辑、默认开关或配置默认值。
- 未做 B 站部署/重放。

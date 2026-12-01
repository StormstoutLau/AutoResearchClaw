---
id: arc-stage10-alignment-calib-e1-DESIGN
type: design
version: 1.0
status: verified
date: 2026-12-01
depends: [arc-stage10-alignment-calib-e1-RESEARCH]
upstream: arc-stage10-alignment-calib-e1-RESEARCH
---

# 设计：Stage 10 Alignment E1 校准集（P-254 / R-253a）

## 1. 决策

| ID | 决策 | 被拒替代 | 理由 |
|---|---|---|---|
| D-1 | case 用冻结 dataclass：`id/label/category/topic/files/blueprint/plan/note`；`label ∈ {aligned, misaligned}` | 外部 JSON 文件集 | 样本随仓版本化，评审可直接读码；无路径/编码漂移 |
| D-2 | 两种模式：`hard`（A1 only，基线与不可认证）与 `judge`（`build_report` A1+A3） | 只做 judge 模式 | 本地无 reviewer 端点时仍可复算结构基线，且能证明 A1 不足 |
| D-3 | 正类 = `misaligned`；FPR/FNR/unknown 按 §2 口径；门槛默认 10%/20%/20% | 以 aligned 为正类 | 与 REGISTRY R-253a 文案一致，误伤=FP |
| D-4 | hard 模式 `status=baseline-only`、`e1_eligible=false`；judge 模式 reviewer 缺失 `status=pending`，达标 `calibrated`，否则 `failed` | 用单一 `passed` 表达全部 | 防止 hard 基线被误读为 E1 通过 |
| D-5 | CLI 退出码：judge 达标 0、未达标 1、reviewer 不可用 2（`--allow-pending` 降 0）；hard 默认 0，`--strict` 下 breach→1 | 一律 0/1 | CI 需要区分「未校准」与「校准失败」 |
| D-6 | 结果 JSON 含 `schema/rubric_version/generated_at/mode/status/e1_eligible/thresholds/metrics/rows`；rows 带 hard failure code、judge verdict/anchor、evidence digest | 只输出汇总数字 | 失败需可定位到样本与检查项 |
| D-7 | 20 个样本中 7 个 A1 可检出、3 个仅语义可检出；A1-only 预期 FNR=30% | 全部做成 A1 可检出 | 否则无法暴露判官的必要性，基线会假达标 |

## 2. 接口

```python
# tools/alignment_calib/calib_cases.py
@dataclass(frozen=True)
class CalibCase: ...

CASES: tuple[CalibCase, ...]  # 20

# tools/alignment_calib/run_calibration.py
def evaluate_case(case, *, use_judge: bool, reviewer_llm=None) -> dict: ...
def compute_metrics(rows, thresholds=None) -> dict: ...
def run_calibration(cases=None, *, use_judge=False,
                    reviewer_llm=None, thresholds=None) -> dict: ...
def main(argv=None) -> int: ...
```

## 3. 数据流

```text
CASES
  → evaluate_case（hard: A1 / judge: build_report）
  → rows（label, verdict, codes, anchors, digest）
  → compute_metrics（TP/FN/FP/TN/unknown + FPR/FNR/unknown + breaches）
  → status（baseline-only / pending / calibrated / failed）
  → JSON（stdout 摘要 + 可选 --json-out）
```

## 4. 阈值语义

- 比较使用 `>`，等于门槛视为通过（≤）。
- `unknown` 不从 FPR/FNR 分母中剔除：unknown 单独计率，避免「大量 unknown 掩盖漏检」。
- `passed=true` 且 `e1_eligible=true` 才可作为切 `hard` 的依据。

## 5. 非目标

- 不改变 alignment 运行时逻辑与默认开关。
- 不把合成样本冒充真实 B 站产物；不自动提交 PR 之外的部署动作。

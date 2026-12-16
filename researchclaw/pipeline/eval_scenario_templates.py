"""E-2 按场景族评测模板（P-381；P-378 DESIGN §3.2 / §4）。

纯函数模块：只用 stdlib + numpy，不做 I/O、不联网、不读全局配置。
三个入口：

* :func:`derive_threshold` —— 按场景族与 ``threshold_policy`` 推导告警阈值；
* :func:`extract_events`   —— 把逐点分数转成事件时刻；
* :func:`match_events`     —— margin 匹配（每个真值至多匹配一次），
  同时返回计数（n_true/n_pred/tp/fp/fn）与 precision/recall/f1。

设计约束（DESIGN §3.2 / §6）：

* **禁止全序列 ``median+2σ``**：A 族只用校准段分数（分位或 max+margin），
  C 族用 ARL 控制限（EWMA 渐近限 ``L·σ·sqrt(λ/(2-λ))``；CUSUM 决策间隔
  ``h·σ``），D 族用验证集目标 FPR，F 族用文献/常数（须 ``justification_ref``），
  E 族没有告警阈值，B 族没有校准策略时抛 ``ValueError``（诚实出口，由上层转
  ``not_identifiable`` 而不是伪造告警）。
* **统一匹配口径**：``|pred - truth| <= tolerance``（与 ruptures margin M 同构，
  与 B-42 ``metric_definition.tolerance`` 对齐）。
* **计数与指标同时出现**：无预测时 ``precision=None``、``recall/f1=0.0``，
  不允许只看 F1=0 误判。
* **事件提取按分数语义选择**：``peak_prominence``（局部极大 + 平台折叠到首点
  + NMS/合并间隔）、``first_crossing``（首次越限）、``alarm_reset``（每次越限
  段一个告警，等价于报警后重置）、``window_boundary``（把涂抹窗口平台折叠到
  尾边界）、``none``（E 族无事件）。

ARL 锚点来源（离线查表，不引入第三方依赖）：

* EWMA 控制限 ``L·σ·sqrt(λ/(2-λ))`` 与 ``(λ, L, ARL0)`` 行取自 Lucas & Saccucci
  (1990) 经验表（shewhartr vignette“Memory-based charts”：λ=0.05/L=2.49、
  0.10/2.70、0.20/2.86、0.40/2.96 均对应 ARL0≈370）。
* CUSUM 双侧（k=0.5）ARL0 锚点取自 NIST/SEMATECH e-Handbook §6.3.2.3.1
  （h=4→单侧 336/双侧≈168；h=5→单侧 930/双侧≈465）与 Hawkins & Olwell
  Table 3.1（h=4.77→ARL0≈370）；单侧 ARL0 减去一半即双侧近似。
"""
from __future__ import annotations

import math
from typing import Any, Iterable, Mapping

import numpy as np

EVENT_MODES = frozenset({
    "peak_prominence", "first_crossing", "alarm_reset",
    "window_boundary", "none",
})

# Lucas & Saccucci (1990) / shewhartr: (lambda -> L) at ARL0 ≈ 370.
_EWMA_L_TABLE: dict[float, float] = {
    0.05: 2.49,
    0.10: 2.70,
    0.20: 2.86,
    0.40: 2.96,
}
# CUSUM two-sided (k=0.5) ARL0 -> h anchors (NIST §6.3.2.3.1; Hawkins & Olwell).
_CUSUM_ARL0_TABLE: tuple[tuple[float, float], ...] = (
    (168.0, 4.00),
    (370.0, 4.77),
    (465.0, 5.00),
)


def _is_number(value: Any) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(float(value))
    )


def _finite_values(scores: Any) -> np.ndarray:
    if scores is None:
        return np.array([], dtype=float)
    arr = np.asarray(scores, dtype=float).reshape(-1)
    return arr[np.isfinite(arr)]


def _require_f_justification(policy: Mapping[str, Any]) -> None:
    if not str(policy.get("justification_ref") or "").strip():
        raise ValueError(
            "family F threshold requires threshold_policy.justification_ref "
            "(literature/constant_justified source must be traceable)",
        )


def _lookup_cusum_h(arl0: float) -> float:
    rows = _CUSUM_ARL0_TABLE
    if arl0 <= rows[0][0]:
        return rows[0][1]
    if arl0 >= rows[-1][0]:
        return rows[-1][1]
    for (a0, h0), (a1, h1) in zip(rows, rows[1:]):
        if a0 <= arl0 <= a1:
            if a1 == a0:
                return h1
            ratio = (arl0 - a0) / (a1 - a0)
            return h0 + ratio * (h1 - h0)
    return rows[-1][1]


def _derive_c_family(cal_scores: Any, policy: Mapping[str, Any]) -> float:
    chart = str(
        policy.get("chart") or policy.get("statistic") or "cusum"
    ).strip().lower()
    if chart not in {"cusum", "ewma"}:
        raise ValueError(
            f"unknown family C chart {chart!r}; expected 'cusum' or 'ewma'",
        )
    sigma = policy.get("sigma")
    if _is_number(sigma):
        sigma_val = float(sigma)
    else:
        finite = _finite_values(cal_scores)
        sigma_val = float(np.std(finite)) if finite.size else 1.0
    if sigma_val <= 0:
        raise ValueError(
            "family C control limit requires positive sigma "
            "(pass policy['sigma'] or non-constant cal_scores)",
        )
    if chart == "cusum":
        h = policy.get("h")
        if _is_number(h):
            h_val = float(h)
        else:
            arl0 = policy.get("arl0", 370.0)
            if not _is_number(arl0) or float(arl0) <= 0:
                raise ValueError(
                    f"family C cusum requires positive policy.arl0 or policy.h; "
                    f"got {arl0!r}",
                )
            h_val = _lookup_cusum_h(float(arl0))
        if h_val <= 0:
            raise ValueError(f"family C cusum h must be positive; got {h_val}")
        return float(h_val * sigma_val)

    lam = policy.get("lambda", 0.10)
    if not _is_number(lam) or not 0.0 < float(lam) <= 1.0:
        raise ValueError(
            f"family C ewma lambda must be in (0, 1]; got {lam!r}",
        )
    lam_val = float(lam)
    l_value = policy.get("L")
    if not _is_number(l_value):
        arl0 = policy.get("arl0", 370.0)
        if not _is_number(arl0) or abs(float(arl0) - 370.0) > 1e-6:
            raise ValueError(
                "EWMA ARL0 lookup table only anchors ARL0≈370; pass "
                "threshold_policy.L explicitly for other targets",
            )
        l_value = _EWMA_L_TABLE.get(round(lam_val, 4))
        if l_value is None:
            raise ValueError(
                f"no EWMA L table entry for lambda={lam_val}; pass "
                "threshold_policy.L explicitly",
            )
    l_val = float(l_value)
    if l_val <= 0:
        raise ValueError(f"family C ewma L must be positive; got {l_val}")
    return float(l_val * sigma_val * math.sqrt(lam_val / (2.0 - lam_val)))


def derive_threshold(
    family: str,
    cal_scores: Any = None,
    *,
    policy: Mapping[str, Any] | None = None,
) -> float:
    """按场景族与 ``threshold_policy`` 推导告警阈值（纯函数）。

    * A：``calibration_quantile``（``alpha``，默认 0.05）/ ``calibration_max_margin``
      （``margin``，默认 0.1），只用校准段分数；
    * B：与 A 相同的公式但必须显式给（滚动/自适应）基线分数，否则抛 ValueError；
    * C：``arl`` —— EWMA 渐近控制限 ``L·σ·sqrt(λ/(2-λ))`` 或 CUSUM 决策间隔
      ``h·σ``（``h`` 缺省按 ``arl0`` 查表，默认 ARL0=370 ⇒ h=4.77）；
    * D：``validation_target_fpr`` —— 验证集分数的 ``1 - target_fpr`` 分位；
    * F：``literature`` —— 必须有数值 ``value`` 与 ``justification_ref``；
    * E：聚合指标没有告警阈值 ⇒ ValueError。

    ``policy['value']`` 为数值时视为已锁定（D/L 级已核准），除 F 外直接返回。
    """
    pol: Mapping[str, Any] = policy if isinstance(policy, Mapping) else {}
    fam = str(family or "").strip().upper()
    if fam == "E":
        raise ValueError(
            "family E (aggregate metrics) has no alarm threshold; use "
            "statistical tests / effect sizes instead",
        )
    if fam not in {"A", "B", "C", "D", "F"}:
        raise ValueError(f"unknown evaluation family {family!r}")
    value = pol.get("value")
    if fam == "F":
        if not _is_number(value):
            raise ValueError(
                "family F requires an explicit numeric threshold value "
                "(literature / constant_justified)",
            )
        _require_f_justification(pol)
        return float(value)
    if _is_number(value):
        return float(value)
    if fam == "C":
        return _derive_c_family(cal_scores, pol)
    method = str(pol.get("method") or "").strip()
    if fam == "D":
        if method and method not in {"validation_target_fpr", "statistical_test"}:
            raise ValueError(
                f"family D threshold method must be validation_target_fpr; "
                f"got {method!r}",
            )
        target = pol.get("target_fpr")
        if not _is_number(target) or not 0.0 < float(target) < 1.0:
            raise ValueError(
                "family D requires threshold_policy.target_fpr in (0, 1) "
                f"or an explicit numeric value; got {target!r}",
            )
        scores = _finite_values(cal_scores)
        if scores.size == 0:
            raise ValueError(
                "family D threshold requires non-empty validation scores",
            )
        return float(np.quantile(scores, 1.0 - float(target)))

    # family A / B: calibrated baseline distribution only.
    if method not in {"calibration_quantile", "calibration_max_margin"}:
        if fam == "B":
            raise ValueError(
                "family B without a calibration/rolling-baseline policy has "
                "no alarm threshold (honest exit -> not_identifiable)",
            )
        raise ValueError(
            f"family A threshold method must be calibration_quantile or "
            f"calibration_max_margin; got {method!r}",
        )
    scores = _finite_values(cal_scores)
    if scores.size == 0:
        raise ValueError(
            f"family {fam} threshold requires non-empty calibration scores",
        )
    if method == "calibration_quantile":
        alpha = pol.get("alpha", 0.05)
        if not _is_number(alpha) or not 0.0 < float(alpha) < 1.0:
            raise ValueError(
                f"calibration_quantile alpha must be in (0, 1); got {alpha!r}",
            )
        return float(np.quantile(scores, 1.0 - float(alpha)))
    margin = pol.get("margin", 0.1)
    if not _is_number(margin) or float(margin) < 0.0:
        raise ValueError(
            f"calibration_max_margin margin must be >= 0; got {margin!r}",
        )
    return float(np.max(scores) * (1.0 + float(margin)))


def _tidy_events(
    indices: Iterable[int],
    scores: np.ndarray,
    *,
    merge_gap: int = 0,
    min_separation: int = 0,
) -> list[int]:
    ordered = sorted(indices)
    if not ordered:
        return []
    merged: list[int] = [ordered[0]]
    for idx in ordered[1:]:
        last = merged[-1]
        if merge_gap > 0 and idx - last <= merge_gap:
            if float(scores[idx]) > float(scores[last]):
                merged[-1] = idx
        else:
            merged.append(idx)
    if min_separation > 0:
        filtered: list[int] = []
        for idx in merged:
            if not filtered or idx - filtered[-1] >= min_separation:
                filtered.append(idx)
        merged = filtered
    return merged


def extract_events(
    scores: Any,
    *,
    mode: str = "peak_prominence",
    threshold: float,
    warmup: int = 0,
    merge_gap: int = 0,
    min_separation: int = 0,
) -> list[int]:
    """把逐点分数转换为事件（变点）时刻列表。

    比较口径统一为严格大于（``score > threshold``，与 CUSUM ``S_t > h`` 一致）。
    ``warmup`` 之前的索引永不作为事件；``merge_gap`` 内的事件合并（保留高分，
    同分取较早）；``min_separation`` 内的峰值按高分非极大抑制（同分取较早）。
    """
    mode_name = str(mode or "").strip()
    if mode_name not in EVENT_MODES:
        raise ValueError(
            f"unknown event extraction mode {mode!r}; expected one of "
            f"{sorted(EVENT_MODES)}",
        )
    if mode_name == "none":
        return []
    arr = np.asarray(scores, dtype=float).reshape(-1)
    if arr.size == 0:
        return []
    thr = float(threshold)
    start = max(0, int(warmup or 0))
    sep = max(0, int(min_separation or 0))
    gap = max(0, int(merge_gap or 0))
    above = [
        i for i in range(start, arr.size)
        if np.isfinite(arr[i]) and arr[i] > thr
    ]
    if not above:
        return []
    if mode_name == "first_crossing":
        return [above[0]]
    if mode_name == "alarm_reset":
        events = [
            idx for pos, idx in enumerate(above)
            if pos == 0 or idx != above[pos - 1] + 1
        ]
        return _tidy_events(events, arr, merge_gap=gap, min_separation=sep)
    if mode_name == "window_boundary":
        events = [
            idx for pos, idx in enumerate(above)
            if pos == len(above) - 1 or above[pos + 1] != idx + 1
        ]
        return _tidy_events(events, arr, merge_gap=gap, min_separation=sep)

    # peak_prominence: flat plateaus collapse to their first index.
    candidates: list[int] = []
    i = start
    n = arr.size
    while i < n:
        if not np.isfinite(arr[i]) or arr[i] <= thr:
            i += 1
            continue
        j = i
        while j + 1 < n and arr[j + 1] == arr[i]:
            j += 1
        left = arr[i - 1] if i > 0 else -np.inf
        right = arr[j + 1] if j + 1 < n else -np.inf
        if left < arr[i] and right < arr[i]:
            candidates.append(i)
        i = j + 1
    if not candidates:
        return []
    ranked = sorted(candidates, key=lambda idx: (-float(arr[idx]), idx))
    kept: list[int] = []
    for idx in ranked:
        if sep > 0 and any(abs(idx - other) < sep for other in kept):
            continue
        kept.append(idx)
    return _tidy_events(sorted(kept), arr, merge_gap=gap, min_separation=0)


def match_events(
    predicted: Iterable[int],
    truth: Iterable[int],
    *,
    tolerance: int,
) -> dict[str, Any]:
    """margin 匹配：``|pred - truth| <= tolerance``，每个真值至多匹配一次。

    贪心：真值升序、每个真值匹配最近且未占用的预测（同距取较早预测）。
    ``delays`` 为有符号检测延迟 ``pred - truth``（正数=晚报）。
    """
    tol = int(tolerance)
    if tol < 0:
        raise ValueError(f"tolerance must be non-negative; got {tolerance!r}")
    preds = sorted(int(p) for p in predicted)
    truths = sorted(int(t) for t in truth)
    used = [False] * len(preds)
    delays: list[int] = []
    tp = 0
    for t in truths:
        best_idx = -1
        best_dist = None
        for idx, p in enumerate(preds):
            if used[idx]:
                continue
            dist = abs(p - t)
            if dist <= tol and (best_dist is None or dist < best_dist):
                best_idx, best_dist = idx, dist
        if best_idx >= 0:
            used[best_idx] = True
            tp += 1
            delays.append(preds[best_idx] - t)
    n_pred = len(preds)
    n_true = len(truths)
    fp = n_pred - tp
    fn = n_true - tp
    precision = (tp / n_pred) if n_pred else None
    recall = (tp / n_true) if n_true else None
    denom = 2 * tp + fp + fn
    f1 = (2.0 * tp / denom) if denom else None
    return {
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "n_pred": n_pred,
        "n_true": n_true,
        "delays": delays,
        "precision": precision,
        "recall": recall,
        "f1": f1,
    }

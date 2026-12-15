#!/usr/bin/env python
"""可识别性判据的两处标定（P-366 / B-42 §9 D-1 + D-2）。

只读、零副作用。回答两个在 DESIGN §9 挂起、且必须由实测而非拍脑袋决定的问题：

D-1 `tolerance_scale_mismatch` 的比值阈值
    `tolerance / min_observable_effect` 的判红阈值 T（规则：比值 **< T** 判红）。
    标定点直接取自 `tools/identifiability_corpus/corpus.json` 中同时声明
    `metric_definition.tolerance` 与 `min_observable_effect` 的用例（p346 实况：
    gradual ramp 宽 24、`cp_tolerance=3` ⇒ 比值 0.125 应判红；对齐例 8/24 =
    0.333 不应判红）。输出 T 的**可行区间**（由标定点夹出）与推荐值，并机械
    反射证「比值 > T」这一反向读法（不存在满足全部标定点的 T）。

D-2 `hyperparam_drift` 的 `code_value` 提取范围
    两种策略在带标签夹具上对打：
      * `main_py` —— 只读 `main.py` 的模块级赋值 / 类属性 / 字典字面量
      * `ast_all` —— 扫全部 `*.py` 的同种位置（仅取字面量，函数体与循环体不计）
    夹具形态取自 p346 实况（`main.py` 的 `HYPERPARAMETERS` 覆盖默认值、
    `hidden_dim` 两套真值并存），另加非声明性用法的误报陷阱（由数据推出的值、
    函数默认参数、循环变量、None 占位）。输出 precision / recall 与推荐策略。

退出码：0 推荐策略零误报零漏报 / 1 未达标 / 2 读取或解析失败。
"""
from __future__ import annotations

import argparse
import ast
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CORPUS = ROOT / "tools" / "identifiability_corpus" / "corpus.json"
FIXTURES = ROOT / "tools" / "identifiability_calibration" / "hyperparam_fixtures"
RATIO_CODE = "identifiability_tolerance_scale_mismatch"
_MISSING = object()


# ---------------------------------------------------------------- D-1 比值阈值
def ratio_points(corpus: dict) -> list[dict]:
    """语料里所有可作标定点的用例（同时声明 tolerance 与 min_observable_effect）。

    `should_flag` 由该例 `expected_codes` 是否含 `tolerance_scale_mismatch` 决定，
    因此语料扩容会自动把新标定点纳入，无需改本函数。
    """
    points: list[dict] = []
    for case in corpus.get("cases") or []:
        if not isinstance(case, dict):
            continue
        design = case.get("design")
        if not isinstance(design, dict):
            continue
        metric = design.get("metric_definition") or {}
        effect = design.get("min_observable_effect") or {}
        tolerance = metric.get("tolerance") if isinstance(metric, dict) else None
        scale = effect.get("value") if isinstance(effect, dict) else None
        if isinstance(tolerance, bool) or isinstance(scale, bool):
            continue
        if not isinstance(tolerance, (int, float)) or not isinstance(scale, (int, float)):
            continue
        if float(scale) <= 0:
            continue
        points.append({
            "id": str(case.get("id")),
            "tolerance": tolerance,
            "min_observable_effect": scale,
            "ratio": round(float(tolerance) / float(scale), 6),
            "should_flag": RATIO_CODE in (case.get("expected_codes") or []),
        })
    return points


def admissible_interval(points: list[dict]) -> dict:
    """规则「比值 < T 判红」下 T 的可行区间：T 必须大于每个判红点、不大于每个不判红点。"""
    flagged = sorted(p["ratio"] for p in points if p["should_flag"])
    clean = sorted(p["ratio"] for p in points if not p["should_flag"])
    if not flagged or not clean:
        return {
            "feasible": False,
            "reason": "标定点只覆盖单一 polarity，阈值区间无法夹出",
            "rule": "flag if ratio < T",
        }
    low, high = flagged[-1], clean[0]
    return {
        "feasible": low < high,
        "rule": "flag if ratio < T",
        "low_exclusive": low,
        "high_inclusive": high,
        "reason": "" if low < high else "判红点不小于不判红点，规则方向或标定数据自相矛盾",
    }


def reverse_direction_refuted(points: list[dict]) -> bool | None:
    """「比值 > T 判红」是否存在满足全部标定点的 T？

    需要 T < 每个判红点 且 T >= 每个不判红点 ⇒ 仅当 min(判红) > max(不判红) 可行。
    因此 min(判红) <= max(不判红) 时该读法被机械反射证。
    """
    flagged = [p["ratio"] for p in points if p["should_flag"]]
    clean = [p["ratio"] for p in points if not p["should_flag"]]
    if not flagged or not clean:
        return None
    return min(flagged) <= max(clean)


def recommend_threshold(interval: dict) -> float | None:
    """在可行区间内取几何中点并取整到两位小数（区间内取整后仍合法才采用）。"""
    if not interval.get("feasible"):
        return None
    low, high = interval["low_exclusive"], interval["high_inclusive"]
    geometric = (low * high) ** 0.5
    for candidate in (round(geometric, 2), 0.2, 0.25, 0.15, 0.3):
        if low < candidate <= high:
            return candidate
    return round(geometric, 4)


def margins(threshold: float | None, interval: dict) -> dict:
    """推荐值到两侧标定点的倍数距离（说明余量，而非只报一个数）。"""
    if threshold is None:
        return {}
    low, high = interval["low_exclusive"], interval["high_inclusive"]
    return {
        "above_low_x": round(threshold / low, 3),
        "below_high_x": round(high / threshold, 3),
        "ambiguous_band": [low, high],
    }


# ------------------------------------------------------- D-2 超参提取范围
def _literal(node: ast.AST):
    """字面量取值；非字面量（计算值 / 名称引用）返回哨兵。"""
    try:
        return ast.literal_eval(node)
    except (ValueError, SyntaxError, TypeError):
        return _MISSING


def _emit(name: str, value_node: ast.AST, filename: str, out: list[tuple]) -> None:
    """把一处赋值登记为声明；字典字面量按键展开，None 与计算值不计。"""
    literal = _literal(value_node)
    if literal is not _MISSING:
        if isinstance(literal, dict):
            for key, value in literal.items():
                if isinstance(key, str) and value is not None:
                    out.append((key, value, filename))
        elif literal is not None:
            out.append((str(name), literal, filename))
        return
    # 字典里混了非字面量值时逐项尝试，只收字面量且非 None 的项
    if isinstance(value_node, ast.Dict):
        for key_node, item_node in zip(value_node.keys, value_node.values):
            if key_node is None:
                continue
            key = _literal(key_node)
            if not isinstance(key, str):
                continue
            value = _literal(item_node)
            if value is _MISSING or value is None:
                continue
            out.append((key, value, filename))


def declarations(files: list[Path]) -> list[tuple]:
    """模块级赋值 / 类属性 / 模块级字典字面量 ⇒ [(name, value, filename)]。

    函数体、循环体与属性赋值（`self.x = ...`）一律不计：它们在语义上不是配置声明。
    """
    found: list[tuple] = []
    for path in files:
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        except (OSError, SyntaxError):
            continue
        for node in tree.body:
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name):
                        _emit(target.id, node.value, path.name, found)
            elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
                if node.value is not None:
                    _emit(node.target.id, node.value, path.name, found)
            elif isinstance(node, ast.ClassDef):
                for sub in node.body:
                    if isinstance(sub, ast.Assign):
                        for target in sub.targets:
                            if isinstance(target, ast.Name):
                                _emit(target.id, sub.value, path.name, found)
                    elif isinstance(sub, ast.AnnAssign) and isinstance(sub.target, ast.Name):
                        if sub.value is not None:
                            _emit(sub.target.id, sub.value, path.name, found)
    return found


def _files(root: Path, scope: str) -> list[Path]:
    if scope == "main_py":
        candidate = root / "main.py"
        return [candidate] if candidate.is_file() else []
    return sorted(p for p in root.rglob("*.py") if p.is_file())


def detect(root: Path, scope: str, design: dict) -> tuple[dict, dict]:
    """返回 (drift, occurrences)：drift = {name: 与设计不一致的值}。"""
    occurrences: dict[str, list[tuple]] = {}
    for name, value, filename in declarations(_files(root, scope)):
        key = str(name).strip().lower()
        if key not in design:
            continue
        occurrences.setdefault(key, []).append((value, filename))
    drift: dict[str, object] = {}
    for key, entries in occurrences.items():
        values = {value for value, _ in entries}
        if len(values) > 1:                       # 两套真值并存
            off = sorted((v for v in values if v != design[key]), key=str)
            drift[key] = off[0] if off else sorted(values, key=str)[0]
        else:
            (only,) = tuple(values)
            if only != design[key]:
                drift[key] = only
    return drift, occurrences


def score_scenario(root: Path, scope: str) -> dict:
    labels = json.loads((root / "labels.json").read_text(encoding="utf-8"))
    design = {str(k).strip().lower(): v for k, v in (labels.get("design") or {}).items()}
    expected = {str(k).strip().lower(): v for k, v in (labels.get("expected_drift") or {}).items()}
    drift, occurrences = detect(root, scope, design)
    tp = sorted(k for k in expected if drift.get(k) == expected[k])
    fp = sorted(k for k in drift if k not in expected or drift[k] != expected[k])
    fn = sorted(k for k in expected if drift.get(k) != expected[k])
    return {
        "scenario": root.name,
        "expected_drift": expected,
        "reported_drift": drift,
        "occurrences": {k: sorted(v, key=str) for k, v in occurrences.items()},
        "tp": tp,
        "fp": fp,
        "fn": fn,
    }


def _aggregate(rows: list[dict]) -> dict:
    tp = sum(len(r["tp"]) for r in rows)
    fp = sum(len(r["fp"]) for r in rows)
    fn = sum(len(r["fn"]) for r in rows)
    return {
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "precision": round(tp / (tp + fp), 3) if tp + fp else 1.0,
        "recall": round(tp / (tp + fn), 3) if tp + fn else 1.0,
    }


def calibrate_scopes(fixtures: Path) -> dict:
    scenarios = sorted(
        p for p in fixtures.iterdir()
        if p.is_dir() and (p / "labels.json").is_file()
    )
    report: dict[str, dict] = {}
    for scope in ("main_py", "ast_all"):
        rows = [score_scenario(path, scope) for path in scenarios]
        report[scope] = {"scenarios": rows, "aggregate": _aggregate(rows)}
    perfect = [
        scope for scope in ("main_py", "ast_all")
        if report[scope]["aggregate"]["fp"] == 0 and report[scope]["aggregate"]["fn"] == 0
    ]
    if perfect:
        recommendation = perfect[0]           # 同样达标时取更窄的作用域
    else:
        recommendation = max(
            ("main_py", "ast_all"),
            key=lambda s: (report[s]["aggregate"]["recall"], -report[s]["aggregate"]["fp"]),
        )
    return {
        "fixture_count": len(scenarios),
        "strategies": report,
        "perfect": perfect,
        "recommendation": recommendation,
    }


# ------------------------------------------------------------------ 入口
def build_report() -> dict:
    corpus = json.loads(CORPUS.read_text(encoding="utf-8"))
    points = ratio_points(corpus)
    interval = admissible_interval(points)
    threshold = recommend_threshold(interval)
    scope_report = calibrate_scopes(FIXTURES)
    return {
        "d1_tolerance_ratio": {
            "points": points,
            "point_count": len(points),
            "interval": interval,
            "recommended_threshold": threshold,
            "margins": margins(threshold, interval),
            "reverse_direction_refuted": reverse_direction_refuted(points),
            "provenance": "p346 实况：gradual ramp 宽 24、cp_tolerance=3（B-42 RESEARCH §2.2/§2.3 B 类）",
            "caveat": "标定点仅由语料夹出区间；新点若落在区间内则阈值无解，须重标定",
        },
        "d2_hyperparam_scope": scope_report,
    }


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="identifiability_calibration")
    parser.add_argument("--json", action="store_true", help="机读输出")
    args = parser.parse_args(argv)

    try:
        report = build_report()
    except (OSError, json.JSONDecodeError) as exc:
        print(f"identifiability-calibration: 读取失败: {exc}", file=sys.stderr)
        return 2

    d1 = report["d1_tolerance_ratio"]
    d2 = report["d2_hyperparam_scope"]
    interval = d1["interval"]
    recommended = d2["recommendation"]
    aggregate = d2["strategies"][recommended]["aggregate"]
    ok = bool(interval.get("feasible")) and aggregate["fp"] == 0 and aggregate["fn"] == 0

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(
            f"identifiability-calibration: D-1 points={d1['point_count']} "
            f"interval=({interval.get('low_exclusive')}, {interval.get('high_inclusive')}] "
            f"threshold={d1['recommended_threshold']} "
            f"reverse_refuted={d1['reverse_direction_refuted']}"
        )
        for scope in ("main_py", "ast_all"):
            agg = d2["strategies"][scope]["aggregate"]
            print(
                f"identifiability-calibration: D-2 {scope} "
                f"tp={agg['tp']} fp={agg['fp']} fn={agg['fn']} "
                f"precision={agg['precision']} recall={agg['recall']}"
            )
        print(
            f"identifiability-calibration: 夹具 {d2['fixture_count']} 组，"
            f"推荐 {recommended}（{'达标' if ok else '未达标'}）"
        )
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

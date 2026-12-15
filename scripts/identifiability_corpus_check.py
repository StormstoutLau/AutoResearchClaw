#!/usr/bin/env python
"""identifiability corpus 结构自检（P-360 / B-42 G-E 语料）。

用途：锁定 findings §12.2 的 **20 例**规格（P-364 / D-6 由 16 例扩容后），
使 B-42 实施有唯一可读的语料真值源。
**不实现业务校验规则**——`expected_codes` 是规格声明，由未来的 identifiability
校验器消费（B-42 实施批）。

检查项：
  C-1 顶层 schema_version / code_vocabulary / families / cases 齐备
  C-2 用例数 = families 声明之和（20）
  C-3 每族 polarity 分布 = 声明（positive / negative 计数）
  C-4 每例 expected_codes 均为 code_vocabulary 成员
  C-5 positive 例 expected_codes 非空；negative 例必须为空
  C-6 每例齐备 id / family / polarity / plan.conditions / design
  C-7 code_vocabulary 每条码至少被一个正例覆盖（D-4 评审 F-3：无正例的码
      无法用「全部命中」证明其实现正确）

退出码：0 通过 / 1 违规 / 2 文件或 JSON 错误（fail-closed）。
只读零副作用。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CORPUS = ROOT / "tools" / "identifiability_corpus" / "corpus.json"

REQUIRED_TOP = ("schema_version", "code_vocabulary", "families", "cases")
REQUIRED_CASE = ("id", "family", "polarity", "expected_codes", "plan", "design")
POLARITIES = ("positive", "negative")


def check(payload: dict) -> list[str]:
    """返回违规列表（空 = 通过）。纯函数，便于单测。"""
    bad: list[str] = []

    # C-1 顶层结构
    for key in REQUIRED_TOP:
        if key not in payload:
            bad.append(f"[C-1] 顶层缺字段 {key!r}")
    if bad:
        return bad
    vocab = payload["code_vocabulary"]
    families = payload["families"]
    cases = payload["cases"]
    if not isinstance(vocab, list) or not vocab:
        return ["[C-1] code_vocabulary 必须是非空数组"]
    if not isinstance(families, dict) or not families:
        return ["[C-1] families 必须是非空对象"]
    if not isinstance(cases, list) or not cases:
        return ["[C-1] cases 必须是非空数组"]

    # C-2 数量一致
    declared = sum(
        int(spec.get("positive", 0)) + int(spec.get("negative", 0))
        for spec in families.values()
        if isinstance(spec, dict)
    )
    if len(cases) != declared:
        bad.append(f"[C-2] 用例数 {len(cases)} ≠ families 声明合计 {declared}")

    # C-3 每族 polarity 分布
    for fam, spec in sorted(families.items()):
        if not isinstance(spec, dict):
            bad.append(f"[C-3] families[{fam}] 不是对象")
            continue
        got = {"positive": 0, "negative": 0}
        for case in cases:
            if isinstance(case, dict) and case.get("family") == fam:
                pol = case.get("polarity")
                if pol in got:
                    got[pol] += 1
        for pol in POLARITIES:
            want = int(spec.get(pol, 0))
            if got[pol] != want:
                bad.append(
                    f"[C-3] 族 {fam} 的 {pol} 例数 {got[pol]} ≠ 声明 {want}"
                )

    # C-4 / C-5 / C-6 逐例
    seen_ids: set[str] = set()
    for index, case in enumerate(cases):
        at = f"cases[{index}]"
        if not isinstance(case, dict):
            bad.append(f"[C-6] {at} 不是对象")
            continue
        missing = [k for k in REQUIRED_CASE if k not in case]
        if missing:
            bad.append(f"[C-6] {at} 缺字段 {missing}")
            continue
        cid = str(case.get("id") or "").strip()
        if not cid:
            bad.append(f"[C-6] {at} id 为空")
        elif cid in seen_ids:
            bad.append(f"[C-6] {at} id 重复: {cid}")
        seen_ids.add(cid)
        if case.get("family") not in families:
            bad.append(f"[C-6] {at} family {case.get('family')!r} 未在 families 声明")
        pol = case.get("polarity")
        if pol not in POLARITIES:
            bad.append(f"[C-6] {at} polarity 非法: {pol!r}")
        plan = case.get("plan")
        if not isinstance(plan, dict) or not isinstance(plan.get("conditions"), list) \
                or not plan.get("conditions"):
            bad.append(f"[C-6] {at} plan.conditions 必须是非空数组")
        if not isinstance(case.get("design"), dict) or not case.get("design"):
            bad.append(f"[C-6] {at} design 必须是非空对象")
        codes = case.get("expected_codes")
        if not isinstance(codes, list):
            bad.append(f"[C-4] {at} expected_codes 必须是数组")
            continue
        for code in codes:
            if code not in vocab:
                bad.append(f"[C-4] {at} expected_codes 含未登记码: {code!r}")
        if pol == "positive" and not codes:
            bad.append(f"[C-5] {at} positive 例的 expected_codes 不得为空")
        if pol == "negative" and codes:
            bad.append(f"[C-5] {at} negative 例的 expected_codes 必须为空: {codes}")

    # C-7 码覆盖率（P-364 / D-6）：每条码至少一个正例能触发它，否则「全部命中」只
    # 证明了已覆盖的那几条码（D-4 评审 F-3）。
    covered: set[str] = set()
    for case in cases:
        if not isinstance(case, dict) or case.get("polarity") != "positive":
            continue
        codes = case.get("expected_codes")
        if isinstance(codes, list):
            covered.update(str(code) for code in codes)
    for code in vocab:
        if code not in covered:
            bad.append(f"[C-7] 码 {code!r} 无正例覆盖")
    return bad


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="identifiability_corpus_check")
    ap.add_argument("--check", action="store_true", help="门禁模式（当前恒检查）")
    ap.add_argument("--json", action="store_true", help="机读输出")
    args = ap.parse_args(argv)

    try:
        payload = json.loads(CORPUS.read_text(encoding="utf-8"))
    except OSError as exc:
        print(f"identifiability-corpus: 读取失败: {exc}", file=sys.stderr)
        return 2
    except json.JSONDecodeError as exc:
        print(f"identifiability-corpus: JSON 解析失败: {exc}", file=sys.stderr)
        return 2

    bad = check(payload)
    cases = payload.get("cases") or []
    positives = sum(1 for c in cases if isinstance(c, dict) and c.get("polarity") == "positive")
    negatives = sum(1 for c in cases if isinstance(c, dict) and c.get("polarity") == "negative")
    vocab = payload.get("code_vocabulary") or []
    covered = {
        str(code)
        for c in cases
        if isinstance(c, dict)
        and c.get("polarity") == "positive"
        and isinstance(c.get("expected_codes"), list)
        for code in c["expected_codes"]
    }
    print(
        f"identifiability-corpus: cases={len(cases)} "
        f"positive={positives} negative={negatives} "
        f"families={len(payload.get('families') or {})} "
        f"codes={len(covered & set(vocab))}/{len(vocab)} violations={len(bad)}"
    )
    for item in bad:
        print(f"  [FAIL] {item}")
    if args.json:
        print(json.dumps({"ok": not bad, "violations": bad}, ensure_ascii=False))
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

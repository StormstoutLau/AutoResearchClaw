#!/usr/bin/env python3
"""P-239 context-budget probes (A1/A2/B1/C1/D1/E1).

This harness only *measures*; it never changes pipeline defaults.

Modes
-----
``build``   Render the real A1/A2 prompts from the deployed code and the
            artifacts of the g7-baseline run, then write ``prompts.json``.
``run``     Execute probes against an OpenAI-compatible endpoint and append
            one JSON line per call to ``calls.jsonl``.
``report``  Aggregate ``calls.jsonl`` into ``summary.json`` with gate verdicts.
``all``     build -> run -> report.

Usage (on the B station, inside the repo, with the project venv)::

    ~/arc-venv/bin/python tools/probes_p239/run_probes.py build
    ~/arc-venv/bin/python tools/probes_p239/run_probes.py run --probe A1 A2 B1 C1 D1
    ~/arc-venv/bin/python tools/probes_p239/run_probes.py run --probe E1 --timeout 2400
    ~/arc-venv/bin/python tools/probes_p239/run_probes.py report

Probe definitions follow spec/arc-stage10-context-budget-compaction/DESIGN.md §3.
"""

from __future__ import annotations

import argparse
import ast
import json
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

DEFAULT_BASE_URL = "http://127.0.0.1:8080/v1"
DEFAULT_MODEL = "halogen-qwen3.8-flash-next"
DEFAULT_RUN_DIR = Path.home() / "arc-runs" / "g7-baseline"
DEFAULT_OUT = Path.home() / "arc-runs" / "probes-p239"

# Token->char estimate used to size synthetic prompts.  Every call reports the
# real ``usage.prompt_tokens`` so the estimate can be corrected after the fact.
CHARS_PER_TOKEN = 3.5

NEEDLE_VALUE = "3.7e-04"
NEEDLE_SYMBOL = "TAU_KL_EPS"


# ---------------------------------------------------------------------------
# HTTP
# ---------------------------------------------------------------------------


def chat(
    *,
    base_url: str,
    model: str,
    system: str,
    user: str,
    max_tokens: int,
    timeout: float,
    temperature: float = 0.7,
) -> dict:
    """One non-streaming chat completion; never raises on HTTP/transport errors."""
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        "max_tokens": int(max_tokens),
        "temperature": float(temperature),
        "stream": False,
    }
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        f"{base_url.rstrip('/')}/chat/completions",
        data=body,
        headers={"Content-Type": "application/json", "Authorization": "Bearer local"},
        method="POST",
    )
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            detail = exc.read().decode("utf-8", "replace")[:800]
        except Exception:  # noqa: BLE001 - best effort
            pass
        return {
            "ok": False,
            "http_status": exc.code,
            "error": f"HTTP {exc.code}: {detail}",
            "elapsed_sec": round(time.time() - t0, 2),
        }
    except Exception as exc:  # noqa: BLE001 - timeout/socket/etc
        return {
            "ok": False,
            "http_status": 0,
            "error": f"{type(exc).__name__}: {exc}",
            "elapsed_sec": round(time.time() - t0, 2),
        }

    choice = (raw.get("choices") or [{}])[0]
    message = choice.get("message") or {}
    usage = raw.get("usage") or {}
    return {
        "ok": True,
        "http_status": 200,
        "content": message.get("content") or "",
        "finish_reason": choice.get("finish_reason") or "",
        "prompt_tokens": int(usage.get("prompt_tokens") or 0),
        "completion_tokens": int(usage.get("completion_tokens") or 0),
        "total_tokens": int(usage.get("total_tokens") or 0),
        "elapsed_sec": round(time.time() - t0, 2),
    }


# ---------------------------------------------------------------------------
# build: real A1/A2 prompts
# ---------------------------------------------------------------------------


def _yaml_load(text: str):
    import yaml

    return yaml.safe_load(text)


def _blueprint_file_specs(blueprint_text: str) -> list[dict]:
    try:
        data = _yaml_load(blueprint_text) or {}
    except Exception:  # noqa: BLE001 - fall back to the fenced block
        match = re.search(r"```ya?ml\s*\n(.*?)(?:```|\Z)", blueprint_text, re.DOTALL)
        data = _yaml_load(match.group(1)) if match else {}
    files = (data or {}).get("files") or []
    return [f for f in files if isinstance(f, dict)]


def build_prompts(run_dir: Path, cfg_path: Path) -> dict:
    """Render A1 (blueprint) and A2 (largest module) prompts from real artifacts."""
    import yaml

    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from researchclaw.prompts import PromptManager

    cfg = yaml.safe_load(cfg_path.read_text(encoding="utf-8")) or {}
    topic = str((cfg.get("research") or {}).get("topic") or "")
    metric = str((cfg.get("experiment") or {}).get("metric_key") or "primary metric")
    exp_plan = (run_dir / "stage-09" / "exp_plan.yaml").read_text(encoding="utf-8")
    blueprint_text = (run_dir / "stage-10" / "architecture_spec.yaml").read_text(
        encoding="utf-8"
    )

    pm = PromptManager()

    a1 = pm.sub_prompt(
        "architecture_planning", topic=topic, exp_plan=exp_plan, metric=metric
    )

    specs = _blueprint_file_specs(blueprint_text)
    modules = [s for s in specs if str(s.get("name")) != "main.py"] or specs
    specs.sort(key=lambda s: len(json.dumps(s, default=str)), reverse=True)
    modules.sort(key=lambda s: len(json.dumps(s, default=str)), reverse=True)
    target = modules[0] if modules else {"name": "methods.py"}
    file_name = str(target.get("name") or "methods.py")
    file_spec_str = json.dumps(target, indent=2, default=str)

    try:
        pkg_hint = pm.block("pkg_hint_sandbox")
    except Exception:  # noqa: BLE001 - block is optional
        pkg_hint = ""

    a2 = pm.sub_prompt(
        "generate_single_file",
        file_name=file_name,
        file_spec=file_spec_str,
        blueprint=blueprint_text,
        dependency_summaries="(no dependencies yet)",
        dependency_code="(no dependencies yet)",
        topic=topic,
        exp_plan=exp_plan[:4000],
        pkg_hint=pkg_hint,
    )
    try:
        line_budget = int(target.get("max_lines") or 300)
    except (TypeError, ValueError):
        line_budget = 300
    a2_user = (
        a2.user
        + f"\n\nBUDGET: keep this file at or under {max(line_budget, 40)} lines. "
        "If the design needs more, stop at a coherent, runnable subset rather "
        "than truncating mid-statement."
    )

    return {
        "meta": {
            "run_dir": str(run_dir),
            "topic": topic,
            "metric": metric,
            "a2_file": file_name,
            "a2_spec_chars": len(file_spec_str),
            "blueprint_chars": len(blueprint_text),
            "exp_plan_chars": len(exp_plan),
            "note": (
                "deps unavailable: the g7-baseline stage-10 run failed before "
                "writing modules, so A2 uses the blueprint only"
            ),
        },
        "A1": {"system": a1.system, "user": a1.user},
        "A2": {"system": a2.system, "user": a2_user},
    }


# ---------------------------------------------------------------------------
# Synthetic prompt material for B1 / C1 / D1 / E1
# ---------------------------------------------------------------------------

CONFIG_PY = '''"""Configuration for the drift-monitoring experiment."""

TAU_KL_EPS = 0.0          # BUG: constant never initialised correctly
WINDOW = 128
SEEDS = [0, 1, 2]
BATCH_SIZE = 64
HIDDEN = 64

def get_condition(name):
    return {"name": name, "window": WINDOW, "batch": BATCH_SIZE}
'''

CONTRACT_BLOCK = '''```text
config.py::TAU_KL_EPS (float)
config.py::WINDOW (int)
config.py::get_condition(name: str) -> dict
data.py::class FinancialSeriesDataset(window: int)  # methods: __len__, __getitem__, split
models.py::class LiquidTauNet(nn.Module)  # forward(x: Tensor[B,T,D]) -> Tensor[B,H]
models.py::class FrechetMonitor(nn.Module)  # forward(x: Tensor[B,H]) -> Tensor[B]
methods.py::class DriftMonitor  # methods: compute_score, update_state, threshold
methods.py::def tau_kl_divergence(p: Tensor, q: Tensor) -> Tensor
main.py::def main() -> None
```'''

ISSUES_B1 = '''- runtime error: NameError: name 'TAU_KL_EPS' is not defined (methods.py:41)
- config.py defines TAU_KL_EPS but initialises it to 0.0, so every score collapses to 0
- evidence gate: no `metric: value` line was printed by main.py
- contract: models.py::FrechetMonitor.forward must return shape [B]'''

FIX_RULES = '''## Rules
1. Fix every critical issue listed above
2. Ablation/variant classes MUST have different implementations from their parent
3. Never hardcode metric values — compute them from actual data
4. nn.Module layers must be created in __init__(), not forward()
5. All cross-file imports must reference names that actually exist
6. Output ONLY the affected files listed above, each complete, in
   ```filename:xxx.py``` format. Do not return unchanged files.
7. Preserve every declared class/function name and change nothing else.
'''


def repair_prompt(issues: str, contract: str, files_ctx: str, affected: list[str]) -> str:
    """The production repair prompt shape (code_agent._prompt_for)."""
    return (
        "Your generated code has CRITICAL issues that will cause runtime "
        "failures or produce invalid results. Fix ALL of them.\n\n"
        "## Critical Issues Found\n"
        f"{issues}\n\n"
        f"## Affected files (return ONLY these: {', '.join(affected)})\n\n"
        "## Architecture Blueprint — symbol contract\n"
        f"{contract}\n\n"
        "## Current Code\n"
        f"{files_ctx}\n\n"
        f"{FIX_RULES}"
    )


def _filler_module(idx: int, functions: int = 12, salt: str = "") -> str:
    """A plausible supporting module used only to reach a target prompt size.

    *salt* makes the module names unique so a run cannot hit the endpoint's
    prefix cache (latency readings would otherwise measure cache hits).
    """
    rows = []
    for j in range(functions):
        rows.append(
            f"def {salt}helper_{idx}_{j}(series, window=128, scale=1.0):\n"
            f'    """Rolling statistic {j} for module {idx}."""\n'
            f"    out = []\n"
            f"    acc = 0.0\n"
            f"    for t, value in enumerate(series):\n"
            f"        acc = 0.97 * acc + 0.03 * float(value) * scale\n"
            f"        if t % window == window - 1:\n"
            f"            out.append(acc / (window ** 0.5))\n"
            f"    return out\n"
        )
    body = "\n".join(rows)
    return f"### support/mod_{idx:03d}.py\n```python\n{body}```\n"


def pad_to_chars(text: str, target_chars: int, salt: str = "") -> str:
    """Append filler modules until *text* reaches *target_chars*."""
    idx = 0
    while len(text) < target_chars:
        text += "\n" + _filler_module(idx, salt=salt)
        idx += 1
    return text


def build_b1() -> list[dict]:
    contract = CONTRACT_BLOCK
    files_head = f"### config.py\n```python\n{CONFIG_PY}```\n"
    variants = []
    for target in (140_000, 250_000, 400_000):
        ctx = pad_to_chars(files_head + "\n### methods.py\n```python\n", target)
        ctx += "```\n"
        variants.append(
            {
                "id": "B1",
                "variant": f"{target // 1000}k",
                "system": "You are an expert ML engineer fixing experiment code.",
                "user": repair_prompt(ISSUES_B1, contract, ctx, ["config.py", "methods.py"]),
                "target_chars": target,
                "max_tokens": 8192,
            }
        )
    return variants


def _methods_dump(round_no: int, lines: int = 600) -> str:
    """A plausible full ``methods.py`` rewrite, as the repair loop would carry it."""
    head = (
        '"""Drift monitors: tau-KL pre-screen and Frechet adjoint state detector."""\n'
        "import math\n"
        "import numpy as np\n\n"
        f"TAU_KL_EPS = {NEEDLE_VALUE}  # frozen constant\n\n\n"
        "def tau_kl_divergence(p, q):\n"
        "    p = p / (p.sum(-1, keepdims=True) + 1e-12)\n"
        "    q = q / (q.sum(-1, keepdims=True) + 1e-12)\n"
        "    return (p * (np.log(p + 1e-12) - np.log(q + 1e-12))).sum(-1)\n\n\n"
        "class DriftMonitor:\n"
        f'    """Round {round_no} state of the monitor."""\n\n'
        "    def __init__(self, window=128):\n"
        "        self.window = window\n"
        "        self.history = []\n\n"
        "    def compute_score(self, x):\n"
        "        p = np.asarray(x, dtype=float).reshape(len(x), -1)\n"
        "        return float(np.mean(tau_kl_divergence(p, p + 1e-6)))\n\n"
        "    def update_state(self, x):\n"
        "        self.history.append(float(np.mean(x)))\n"
        "        return self.history[-1]\n\n"
        "    def threshold(self):\n"
        "        return 0.5 * math.sqrt(max(TAU_KL_EPS, 1e-12))\n\n\n"
    )
    body = []
    for k in range(max(1, (lines - 30) // 9)):
        body.append(
            f"def window_stat_{round_no}_{k}(x, q=0.9):\n"
            f'    """Quantile helper {k} used by the drift score."""\n'
            "    arr = np.asarray(x, dtype=float)\n"
            "    if arr.size == 0:\n"
            "        return 0.0\n"
            "    return float(np.quantile(arr, q))\n\n"
        )
    return head + "".join(body)


def _repair_round(i: int) -> str:
    return (
        f"### Round {i} (attempt {i}/5)\n"
        f"Issues detected:\n"
        f"- EvidenceGate: outputs/round_{i}.json missing\n"
        f"- ContractError: methods.py::DriftMonitor.compute_score returns None "
        f"(run {i})\n"
        f"- NameError: name 'tau_kl' is not defined (methods.py:{40 + i})\n"
        f"Patch applied in round {i}: methods.py renamed tau_kl -> tau_kl_eps, "
        f"models.py moved Linear(H, H) into __init__ ({i})\n"
        f"Full methods.py after round {i}:\n"
        "```python\n"
        f"{_methods_dump(i)}"
        "```\n"
        f"Outcome: failed — per-seed output still missing for seed 2\n"
    )


C1_SUMMARY = '''### Attempt summary (rounds 1-3, compacted)
Goal: make `main.py` print `kl_drift: <value>` for all 3 seeds and 4 conditions.
Changed files: config.py, data.py, models.py, methods.py, main.py.
Errors seen: missing per-seed output; tau_kl NameError; FrechetMonitor.forward
returned [B,1] instead of [B].
Tried & rejected: dropping seed 2 (violates seed contract); lowering epochs to 1
(evidence gate rejects degenerate runs).
Open: main.py still swallows exceptions inside the condition loop.
'''


def build_c1() -> list[dict]:
    """Full 5-round history vs summary + last 2 rounds (DESIGN D-5 / W-4)."""
    contract = CONTRACT_BLOCK
    full_history = "\n".join(_repair_round(i) for i in range(1, 6))
    compact_history = (
        C1_SUMMARY + "\n" + "\n".join(_repair_round(i) for i in (4, 5))
    )
    out = []
    for variant, history in (
        ("full_5_rounds_v2", full_history),
        ("summary_last2_v2", compact_history),
    ):
        user = (
            "You are in repair round 6 of an experiment codebase. "
            "Use the attempt history below, then return ONLY the corrected "
            "`methods.py` in ```filename:methods.py``` format.\n\n"
            "## Attempt history\n"
            f"{history}\n\n"
            "## Symbol contract (must be preserved verbatim)\n"
            f"{contract}\n\n"
            "## Current methods.py (round 5 output)\n"
            "```python\n"
            f"{_methods_dump(5, lines=120)}"
            "```\n\n"
            "Fix: DriftMonitor.compute_score must return the tau-KL score and "
            "must not reference `tau_kl`.\n"
        )
        out.append(
            {
                "id": "C1",
                "variant": variant,
                "system": "You fix Python experiment code and preserve the symbol contract.",
                "user": user,
                "max_tokens": 16384,
            }
        )
    return out


def _needle_block() -> str:
    return (
        "### dep_needle.py\n```python\n"
        '"""Frozen numeric constants for the tau-KL pre-screen."""\n\n'
        f"{NEEDLE_SYMBOL} = {NEEDLE_VALUE}  # unique sentinel for this probe\n"
        "TAU_KL_MAX = 0.05\n"
        "FRECHET_P = 2\n\n"
        "def tau_kl_divergence(p, q):\n"
        "    p = p / (p.sum(-1, keepdim=True) + 1e-12)\n"
        "    q = q / (q.sum(-1, keepdim=True) + 1e-12)\n"
        "    return (p * ((p + 1e-12).log() - (q + 1e-12).log())).sum(-1)\n"
        "```\n"
    )


def build_d1(token_target: int = 100_000) -> list[dict]:
    filler_target = int(token_target * CHARS_PER_TOKEN)
    needle = _needle_block()
    out = []
    for position in ("head", "middle", "tail"):
        if position == "head":
            body = needle + pad_to_chars("", filler_target)
        elif position == "tail":
            body = pad_to_chars("", filler_target) + "\n" + needle
        else:
            half = pad_to_chars("", filler_target // 2)
            body = half + "\n" + needle + "\n" + pad_to_chars("", filler_target // 2)
        user = (
            "## Project files\n"
            f"{body}\n\n"
            "## Question\n"
            f"In `dep_needle.py`, what is the exact numeric value assigned to "
            f"`{NEEDLE_SYMBOL}`? Reply with only the value.\n"
        )
        out.append(
            {
                "id": "D1",
                "variant": position,
                "system": "You answer questions about the provided codebase precisely.",
                "user": user,
                "target_tokens": token_target,
                "max_tokens": 64,
            }
        )
    return out


def build_e1() -> list[dict]:
    """Cold variants: a per-size salt defeats the endpoint's prefix cache."""
    out = []
    for tokens in (100_000, 300_000, 600_000):
        filler_target = int(tokens * CHARS_PER_TOKEN)
        salt = f"e1{tokens // 1000}k_"
        body = pad_to_chars("", filler_target, salt=salt) + "\n" + _needle_block()
        user = (
            "## Project files\n"
            f"{body}\n\n"
            "## Question\n"
            f"In `dep_needle.py`, what is the exact numeric value assigned to "
            f"`{NEEDLE_SYMBOL}`? Reply with only the value.\n"
        )
        out.append(
            {
                "id": "E1",
                "variant": f"{tokens // 1000}k_cold",
                "system": "You answer questions about the provided codebase precisely.",
                "user": user,
                "target_tokens": tokens,
                "max_tokens": 64,
            }
        )
    return out


# ---------------------------------------------------------------------------
# run
# ---------------------------------------------------------------------------


def extract_yaml(text: str) -> str:
    match = re.search(r"```ya?ml\s*\n(.*?)(?:```|\Z)", text, re.DOTALL)
    return (match.group(1) if match else text).strip()


def check_yaml(content: str) -> dict:
    text = extract_yaml(content)
    try:
        data = _yaml_load(text) or {}
    except Exception as exc:  # noqa: BLE001 - measurement, not control flow
        return {"parse_ok": False, "error": f"{type(exc).__name__}: {exc}"[:300]}
    files = [f for f in (data.get("files") or []) if isinstance(f, dict)]
    total_lines = 0
    for spec in files:
        try:
            total_lines += int(spec.get("max_lines") or 0)
        except (TypeError, ValueError):
            continue
    return {
        "parse_ok": isinstance(data, dict) and bool(files),
        "files": len(files),
        "total_max_lines": total_lines,
    }


def extract_code(content: str) -> str:
    # The repair/edit protocol fences replies as ```filename:methods.py, so any
    # fence tag must be accepted; the longest block is the payload.
    fenced = re.findall(r"```[^\n]*\n(.*?)```", content, re.DOTALL)
    if fenced:
        return max(fenced, key=len)
    return content


def check_module(content: str) -> dict:
    code = extract_code(content)
    try:
        tree = ast.parse(code)
        parsed = True
    except SyntaxError as exc:
        return {
            "parse_ok": False,
            "error": f"SyntaxError: {exc.msg} (line {exc.lineno})",
            "lines": len(code.splitlines()),
        }
    classes = [n.name for n in tree.body if isinstance(n, ast.ClassDef)]
    funcs = [n.name for n in tree.body if isinstance(n, ast.FunctionDef)]
    return {
        "parse_ok": parsed,
        "lines": len(code.splitlines()),
        "classes": classes,
        "functions": funcs,
        "defs": len(classes) + len(funcs),
        "has_needle_symbol": NEEDLE_SYMBOL in code,
    }


def check_fix_b1(content: str) -> dict:
    code = extract_code(content)
    return {
        "parse_ok": _safe_parse(code),
        "defines_tau_kl_eps": bool(re.search(r"TAU_KL_EPS\s*=\s*[0-9]", code)),
        "static_value": bool(re.search(r"TAU_KL_EPS\s*=\s*0\.0\s*$", code, re.M)),
        "chars": len(code),
    }


def check_fix_c1(content: str) -> dict:
    code = extract_code(content)
    return {
        "parse_ok": _safe_parse(code),
        "defines_drift_monitor": "class DriftMonitor" in code,
        "has_compute_score": "def compute_score" in code,
        "references_tau_kl_bad": bool(re.search(r"(?<!_eps)\btau_kl\b(?!_)", code)),
        "chars": len(code),
    }


def derive_check(probe: str, content: str) -> dict:
    if probe == "A1":
        return check_yaml(content)
    if probe == "A2":
        return check_module(content)
    if probe == "B1":
        return check_fix_b1(content)
    if probe == "C1":
        return check_fix_c1(content)
    return {
        "answer": content.strip()[:200],
        "needle_hit": (
            NEEDLE_VALUE in content
            or NEEDLE_VALUE.replace("e-04", "e-4") in content
        ),
    }


def _safe_parse(code: str) -> bool:
    try:
        ast.parse(code)
        return True
    except SyntaxError:
        return False


def run_probes(prompts: dict, probes: list[str], out_dir: Path, args) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    calls_path = out_dir / "calls.jsonl"

    jobs: list[dict] = []
    if "A1" in probes or "A2" in probes:
        if not prompts:
            raise SystemExit("prompts.json missing — run `build` first")
    for probe in probes:
        if probe in ("A1", "A2"):
            base = prompts[probe]
            for tokens in (32768, 65536):
                for rep in range(args.repeats):
                    jobs.append(
                        {
                            "id": probe,
                            "variant": f"max_{tokens}",
                            "repeat": rep,
                            "system": base["system"],
                            "user": base["user"],
                            "max_tokens": tokens,
                        }
                    )
        elif probe == "B1":
            jobs.extend(build_b1())
        elif probe == "C1":
            jobs.extend(build_c1() * args.repeats)
        elif probe == "D1":
            jobs.extend(build_d1() * args.repeats)
        elif probe == "E1":
            jobs.extend(build_e1())
        else:
            raise SystemExit(f"unknown probe: {probe}")

    for i, job in enumerate(jobs, 1):
        t0 = time.time()
        res = chat(
            base_url=args.base_url,
            model=args.model,
            system=job["system"],
            user=job["user"],
            max_tokens=job["max_tokens"],
            timeout=args.timeout,
        )
        record = {
            "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "probe": job["id"],
            "variant": job["variant"],
            "repeat": job.get("repeat", 0),
            "max_tokens": job["max_tokens"],
            "prompt_chars": len(job["user"]) + len(job["system"]),
            "target_chars": job.get("target_chars"),
            "target_tokens": job.get("target_tokens"),
            **res,
        }
        if res.get("ok"):
            content = res["content"]
            record["check"] = derive_check(job["id"], content)
            record["response_chars"] = len(content)
        record["wall_sec"] = round(time.time() - t0, 2)
        with calls_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")
        status = "ok" if res.get("ok") else res.get("error", "error")[:80]
        print(
            f"[{i}/{len(jobs)}] {job['id']}/{job['variant']}#{job.get('repeat', 0)} "
            f"max={job['max_tokens']} -> {status} "
            f"({record['wall_sec']}s, {res.get('completion_tokens', 0)} out tok)",
            flush=True,
        )


# ---------------------------------------------------------------------------
# report
# ---------------------------------------------------------------------------


def _group(records: list[dict]) -> dict:
    out: dict[str, list[dict]] = {}
    for rec in records:
        key = f"{rec['probe']}/{rec['variant']}"
        out.setdefault(key, []).append(rec)
    return out


def recheck(out_dir: Path) -> int:
    """Recompute derived checks from stored replies (no API calls)."""
    calls_path = out_dir / "calls.jsonl"
    records = [
        json.loads(line)
        for line in calls_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    updated = 0
    for rec in records:
        content = rec.get("content")
        if not rec.get("ok") or not content:
            continue
        new = derive_check(rec["probe"], content)
        if new != rec.get("check"):
            rec["check"] = new
            updated += 1
    calls_path.write_text(
        "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records),
        encoding="utf-8",
    )
    return updated


def report(out_dir: Path) -> dict:
    calls_path = out_dir / "calls.jsonl"
    records = [
        json.loads(line)
        for line in calls_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    summary: dict = {"calls": len(records), "groups": {}}
    for key, recs in sorted(_group(records).items()):
        ok = [r for r in recs if r.get("ok")]
        truncated = [r for r in ok if r.get("finish_reason") == "length"]
        checks = [r.get("check") or {} for r in ok]
        summary["groups"][key] = {
            "n": len(recs),
            "errors": sum(1 for r in recs if not r.get("ok")),
            "truncated": len(truncated),
            "truncation_rate": round(len(truncated) / len(ok), 3) if ok else None,
            "prompt_tokens": [r.get("prompt_tokens", 0) for r in ok],
            "completion_tokens": [r.get("completion_tokens", 0) for r in ok],
            "latency_sec": [r.get("elapsed_sec", 0) for r in ok],
            "parse_ok_rate": (
                round(sum(1 for c in checks if c.get("parse_ok")) / len(checks), 3)
                if checks and any("parse_ok" in c for c in checks)
                else None
            ),
            "checks": checks,
        }

    # Gate verdicts from DESIGN.md §3.
    def _rate(key: str, field: str):
        group = summary["groups"].get(key)
        return group.get(field) if group else None

    a1 = {k: _rate(f"A1/{k}", "truncation_rate") for k in ("max_32768", "max_65536")}
    a2 = {k: _rate(f"A2/{k}", "truncation_rate") for k in ("max_32768", "max_65536")}
    d1_hits = {}
    for pos in ("head", "middle", "tail"):
        group = summary["groups"].get(f"D1/{pos}")
        if group and group["checks"]:
            d1_hits[pos] = round(
                sum(1 for c in group["checks"] if c.get("needle_hit")) / len(group["checks"]), 3
            )
    def _e1_key(size: str) -> str:
        # Prefer cold (uncached) runs; fall back to the salted-0 first pass.
        return f"E1/{size}_cold" if f"E1/{size}_cold" in summary["groups"] else f"E1/{size}"

    e1 = {
        size: {
            "group": _e1_key(size),
            "latency_sec": _rate(_e1_key(size), "latency_sec"),
            "prompt_tokens": _rate(_e1_key(size), "prompt_tokens"),
            "errors": _rate(_e1_key(size), "errors"),
            "hits": [
                c.get("needle_hit")
                for c in (summary["groups"].get(_e1_key(size)) or {}).get("checks", [])
            ],
        }
        for size in ("100k", "300k", "600k")
    }
    summary["verdicts"] = {
        "A1_truncation": a1,
        "A1_65536_clean": a1.get("max_65536") == 0,
        "A2_truncation": a2,
        "A2_65536_clean": a2.get("max_65536") == 0,
        "D1_needle_hit": d1_hits,
        "D1_middle_drop": (
            None
            if len(d1_hits) < 3
            else round(
                (d1_hits["head"] + d1_hits["tail"]) / 2 - d1_hits["middle"], 3
            )
        ),
        "E1": e1,
    }
    (out_dir / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return summary


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="P-239 context-budget probes")
    parser.add_argument("mode", choices=["build", "run", "recheck", "report", "all"])
    parser.add_argument("--run-dir", type=Path, default=DEFAULT_RUN_DIR)
    parser.add_argument("--config", type=Path, default=Path.home() / "config.g7-field.yaml")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL)
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--probe", nargs="+", default=["A1", "A2", "B1", "C1", "D1"])
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--timeout", type=float, default=900.0)
    args = parser.parse_args(argv)

    args.out.mkdir(parents=True, exist_ok=True)
    prompts_path = args.out / "prompts.json"

    if args.mode in ("build", "all"):
        prompts = build_prompts(args.run_dir, args.config)
        prompts_path.write_text(
            json.dumps(prompts, ensure_ascii=False), encoding="utf-8"
        )
        meta = prompts["meta"]
        print(
            "built prompts: A1 {a1} chars, A2 {a2} chars ({file}), blueprint {bp}".format(
                a1=len(prompts["A1"]["user"]),
                a2=len(prompts["A2"]["user"]),
                file=meta["a2_file"],
                bp=meta["blueprint_chars"],
            ),
            flush=True,
        )

    if args.mode in ("run", "all"):
        prompts = (
            json.loads(prompts_path.read_text(encoding="utf-8"))
            if prompts_path.exists()
            else {}
        )
        run_probes(prompts, args.probe, args.out, args)

    if args.mode == "recheck":
        print(f"rechecked {recheck(args.out)} records")

    if args.mode in ("report", "all"):
        summary = report(args.out)
        print(json.dumps(summary.get("verdicts"), ensure_ascii=False, indent=2))

    return 0


if __name__ == "__main__":
    sys.exit(main())

---
id: arc-stage10-entrypoint-execution-probe-DESIGN
type: design
version: 1.0
status: verified
date: 2026-12-03
depends: [arc-stage10-entrypoint-execution-probe-RESEARCH]
upstream: arc-stage10-entrypoint-execution-probe-RESEARCH
---

# 设计：Stage 10 probe 未覆盖入口组合调用（P-271）

## 1. 决策

| ID | 决策 | 被拒替代 | 理由 |
|---|---|---|---|
| D-1 | 在 probe 脚本 `run()` 末尾新增 `_run_entrypoint`，用当前解释器以 `cwd=exp_dir` 执行 `main.py -B` 一次 | 在 `_code_generation.py` 另起 subprocess | 复用 probe 已有的进程与结果协议，失败自然落到 `failed_step=entrypoint` |
| D-2 | 回退标记集合固定为 `WARN: train_model:` / `WARN: fit_calibration:` / `WARN: score:`，出现任一即硬失败 | 只判非零退出 | b18 的入口退出码为 0，错误只体现在 stderr |
| D-3 | 非零退出硬失败，错误文本保留 stderr/stdout 末 400 字符 | 仅记录 note | 与 Stage 12 的真实执行语义一致 |
| D-4 | 超时（默认 120s）不判失败，只写 note | 超时即失败 | Stage 12 预算更大；长实验不应该被 Stage 10 的快速检查误杀 |
| D-5 | `main.py` 缺失时追加 `ok=true` 的 skip 步 | 直接失败 | 入口缺失由既有入口契约负责，避免重复判红 |
| D-6 | 不改逐项 probe 的顺序与既有步骤 | 重排 probe | 入口检查只在全部单点契约通过后才有意义 |

## 2. 接口

```python
# PROBE_SCRIPT 内
ENTRYPOINT_FALLBACK_MARKERS = ("WARN: train_model:", "WARN: fit_calibration:", "WARN: score:")
ENTRYPOINT_TIMEOUT_SEC = 120

_run_entrypoint(project, steps) -> (ok, error)
# run(): 逐项检查完成后调用，失败返回 failed_step="entrypoint"
```

## 3. 行为

```text
probe.run()
  ├─ import / data / shape / train / monitors（既有）
  └─ entrypoint:main.py
       ├─ 缺失 → skip（ok=true, note）
       ├─ 超时 → skip（ok=true, note）
       ├─ 退出码 ≠ 0 → FAILED(entrypoint)
       ├─ stderr 命中回退标记 → FAILED(entrypoint)
       └─ 否则 ok
```

## 4. 非目标

- 不改生成侧 `try_call` 回退与提示词。
- 不改 Stage 12 退化指标门。
- 不在本批重跑完整 Stage 10-12。

## 5. 验收

见 [RESEARCH §6](./RESEARCH.md) A-1..A-7。

---
id: arc-stage10-cross-run-contract-rules-DESIGN
type: design
version: 1.0
status: verified
date: 2026-12-06
depends: [arc-stage10-cross-run-contract-rules-RESEARCH]
upstream: arc-stage10-cross-run-contract-rules-RESEARCH
---

# 设计：Stage 10 跨轮契约规则与构造签名提示（P-301）

## 1. 决策

| ID | 决策 | 理由 |
|---|---|---|
| D-301-1 | `repair_issues` 增加 monitor 构造签名分支：探针按 `cls(config, model, dataset)` 位置传参，`window`/`detect_z` 之类必须在 `__init__` 内从 `config` 派生 | p298 的真实根因是签名而非实现 |
| D-301-2 | 新增 `_cross_run_contract_rules(run_dir)`：固定契约规则 + 兄弟 run 的 Stage 10 失败摘要，注入 CodeAgent 的 `pkg_hint` | 经验必须在生成前到达模型，而不是探针之后 |
| D-301-3 | 新增 `_entrypoint_skeleton(blueprint, metric)`，把声明符号桩、`__main__` 守卫与 METRIC_DEF 行写进入口提示 | 入口反复缺名与守卫，确定性骨架成本最低 |

## 2. 判定规则

- D-301-1：仅当 `failed_step` 以 `monitor:` 开头且失败步骤 traceback 同时含 `_construct_monitor` 与 `__init__` 时触发。
- D-301-2：只读 `run_dir.parent/*/evolution/lessons.jsonl` 的 `stage_num == 10` 条目，去重后取最近 5 条（每条截断 200 字符）；无 lessons 时只返回固定规则；`run_dir` 为空返回空串。
- D-301-3：骨架只列 `main.py` 的声明符号（标识符且非 `__main__`），无声明时回退 `main`。

## 3. 接入点

1. `integration_probe.repair_issues`（构造签名分支）。
2. `_code_generation` 的 CodeAgent `generate(pkg_hint=...)`。
3. `_generate_entrypoint` 的 `contract` 文本。

## 4. 非目标

- 不改探针判定与修复预算；不新增 LLM 轮次；不自动改写生成代码；不改 legacy 路径的 evolution overlay。

## 5. 验收

见 [CHECKLIST](./CHECKLIST.md)。

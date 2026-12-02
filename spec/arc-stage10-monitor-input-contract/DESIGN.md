---
id: arc-stage10-monitor-input-contract-DESIGN
type: design
version: 1.0
status: verified
date: 2026-12-02
depends: [arc-stage10-monitor-input-contract-RESEARCH]
upstream: arc-stage10-monitor-input-contract-RESEARCH
---

# 设计：Stage 10 monitor 输入契约（P-261）

## 1. 决策

| ID | 决策 | 被拒替代 | 理由 |
|---|---|---|---|
| D-1 | 探针按 builder 签名绑定参数：首参名含 `config` 时先试 `(config, ds[, model])`，否则先试 `(ds, config)`，再试 `(ds,)` / `()` | 固定 `(config, ds, model)` | 文档契约是 `(dataset, config=None)`；固定三参会吞掉 TypeError，builder 永不生效 |
| D-2 | 多模块 builder 合并时，monitor 所属模块最后合并；`_module_file` 的 `.py` 后缀归一化为 stem | 先命中先用 | config.py 的零填充 builder 会覆盖数据模块的派生值 |
| D-3 | 新增 `_call_hook`：hook 签名接受 builder 键的子集时用关键字调用，否则把 builder 键并入 dataset 走 `_call_method` | 一律 `score(**inputs)` | 生成 monitor 多为 `(model, dataset)`；一律 kwargs 会 TypeError |
| D-4 | builder 结果同时用于 `fit_calibration` 与 `score` | 只用于 score | fit 也读 `controls`；只用原始 dataset 会让 fit 的统计量失真 |
| D-5 | 提示第 12 条强化：builder 必须覆盖所有 hook 键；缺键从 `X` 派生（如滚动标准差），禁止零填充；`score()` 必须非空且非常数 | 只要求“返回 dict” | 原提示允许零填充，B 站因此生成常数 controls |
| D-6 | `repair_issues` 在 monitor 空数组时提示 builder/派生键与非零要求 | 只附 traceback | 探针只有一次修复轮，必须给方向 |
| D-7 | `_code_generation` 在探针修复被跳过时记录原因（无 LLM / 目标不在 files） | 静默跳过 | 18s 快速失败需要可诊断 |
| D-8 | 不改 monitor 白名单、层分类与 exit_class | 放宽/降级 | 契约失败必须保持硬失败 |

## 2. 接口

```python
# PROBE_SCRIPT 内
def _call_builder(builder, config, ds, model): ...
def _call_hook(fn, inputs, model, ds, history): ...
def _monitor_inputs(modules, config, ds, model, cls): ...

# 外层
def repair_issues(result, target) -> str:  # monitor 空数组分支

# researchclaw/prompts/shared.py rule 12
# 缺键从 X 派生；score 非空且非常数
```

## 3. 行为

```text
monitor loop
  → _monitor_inputs: 合并所有 builder（monitor 所属模块最后）
  → fit_calibration: hook 接受键 → kwargs；否则 merged dataset 位置参数
  → score: 同上
  → _check_scores: 空数组 / 常数 / 非有限 → 硬失败
  → repair_issues: 空数组 → builder/派生键提示
  → _code_generation: 修复跳过 → 诊断日志
```

## 4. 非目标

- 不修复 `ShapeDriftFrechetMonitor._to_numpy` 缺失、monitor 算法或数值正确性。
- 不改变探针白名单与失败语义。
- 不重跑完整 Stage 10-12。

## 5. 验收

见 [RESEARCH §4](./RESEARCH.md) A-1..A-7。

---
id: arc-stage10-integration-probe-RESEARCH
type: design
version: 1.0
status: verified
date: 2026-12-01
depends: [arc-stage10-semantic-integrity-DESIGN]
upstream: arc-stage10-semantic-integrity-DESIGN
---

# 调研：Stage 10 运行时集成门（R-1 实现，P-242）

> **上游**：P-241 已冻结 R-1 的判据与误伤边界（[DESIGN](../arc-stage10-semantic-integrity/DESIGN.md) §1-§3），并用 A-1..A-8 重放证明顺序正确。本批把探针落成生产门禁。
> **不替代**：R-2（入口反吞异常）与 R-3（指标有效性）。

## 1. 问题

Stage 10 曾把"语法正确、语义死亡"的项目判为 done：`data.get_dataset()` 无 return、模型 readout 维度错、监视器用错构造参数，而入口用 `_try` 吞掉全部异常，证据门只校验 `METRIC_DEF` 名称。P-241 的因果链 C-1..C-6 已逐条取证。

缺的不是分析，而是**一个直接调用生成模块的运行时门**。

## 2. 为什么不是其它方案

| 方案 | 问题 |
|---|---|
| 只跑 `main.py` | 入口可能吞异常；本次正是这样得到假绿（C-3/C-4） |
| 让 LLM 生成 selfcheck | 探针自身不可信，且多一次不确定输出 |
| 只做静态 AST/类型检查 | 抓不到 `get_dataset` 无 return、matmul 维度、monitor 构造错 |
| 直接上 jaxtyping/beartype | 需改生成代码与依赖，成本高（R-6 观察项） |

## 3. 重放证据（P-241 A-1..A-8）

| 用例 | 读数 |
|---|---|
| A-1 | 原样产物 → `dataset_none`，未进入 train |
| A-2 | 补 `get_dataset` return → `train` 报 matmul（models.py:139） |
| A-3 | 修 readout/GMM/history → probe ok，5 monitor 全过（std>0） |
| A-4 | 无 monitor → skipped，ok |
| A-5 | `(window)` 构造 → 显式契约错误 |
| A-6 | 无文件写入，0.034s ≤180s |
| A-7 | 抽象基类被跳过 |
| A-8 | Mapping 原样透传（custom_key/vol_proxy 仍在） |

原始记录：`spec/arc-stage10-semantic-integrity/probes/a1..a8.json`；重放工具：[run_probe.py](../../tools/probes_p241/run_probe.py)。

## 4. 本地事实

| # | 事实 | 锚点 |
|---|---|---|
| L-1 | Stage 10 在 `_smoke_modules` 后、`_entrypoint_issues` 与证据门之前有一段可挂载点 | [_code_generation.py](../../researchclaw/pipeline/stage_impls/_code_generation.py) |
| L-2 | 沙箱/子进程模式已有先例：`_smoke_modules` 用 `subprocess.run([sys.executable, "-c", ...], cwd=exp_dir)` | 同上 |
| L-3 | 修复侧已有 `code_repair` 子提示与 `_extract_named_block`/`_extract_code_block` | [shared.py](../../researchclaw/prompts/shared.py)、[_helpers.py](../../researchclaw/pipeline/_helpers.py) |
| L-4 | 遥测与限额已落地（P-240），探针只读项目、不调 LLM | [limits.py](../../researchclaw/llm/limits.py) |
| L-5 | 重放工具用 `TypeError` 回退判签名，会把函数内部 TypeError 误判 | `tools/probes_p241/run_probe.py` |

## 5. 结论

1. 生产探针必须**确定性**（脚本固定、无 LLM）、**直接调模块**（不经入口）、**只读项目**。
2. 签名判定必须用 `inspect.signature`，不能靠捕获 `TypeError`（L-5）。
3. 失败只修一轮，且修复目标限制在探针给出的候选文件；仍失败则 Stage 10 FAILED。
4. 指标质量不在本批，避免把"科学正确"与"能跑"混为一谈。

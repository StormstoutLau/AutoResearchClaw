---
id: arc-stage10-probe-layers-DESIGN
type: design
version: 1.1
status: verified
date: 2026-12-01
depends: [arc-stage10-probe-layers-RESEARCH]
upstream: arc-stage10-probe-layers-RESEARCH
---

# 设计：Stage 10 Probe 三层（P-250 / W4）

## 1. 决策

| ID | 决策 | 被拒替代 | 理由 |
|---|---|---|---|
| D-1 | `ProbeResult` 增 `layer`（hard_fail/soft_warn/unknown/ok）与 `code`；`ok` 保留原始语义 | 改 `ok` 为三态 | 既有测试与调用方按 `ok` 判断，改语义会破坏兼容 |
| D-2 | 分类映射：import 失败、data 入口/None/shape、train 入口/异常、monitor 非有限/其他异常 → hard；可选依赖、首次常数、无 monitor/小样本 → soft；monitor 语义不匹配 → unknown | 全部 hard | 单次 flake/语义未知不应判死 |
| D-3 | 可选依赖白名单 `OPTIONAL_DEPENDENCIES`：`ModuleNotFoundError.name` 命中 → soft `optional_dep_missing`；白名单外 → hard `import_failed` | 所有 ImportError 都 hard | 避免可选依赖误杀 |
| D-4 | v2 下 monitor 首次常数 → soft；**同一 probe run 内对同一 monitor 重采样一次**，第二次仍常数 → hard `monitor_constant_2`；第二次通过则继续（v1.0 的「整 probe 重跑二判」在复审中修正——跨 run 重跑会把不同 monitor 的问题错误归因） | 首次常数即 hard | P-246 D-6：连续两次才失败，且归因必须指向同一 monitor |
| D-5 | monitor 输入协商：项目模块提供 `build_monitor_inputs(config, ds, model)` 时用其返回 dict 调 `score(**inputs)`；否则回退 `_call_method` | 继续传原始 ds | v3 的常数是 harness 不匹配 |
| D-6 | 调用层只看 `layer == "hard_fail"`；soft/unknown 写 `integration_probe.json` + gate warn，继续 | 任何 `not ok` 都修复 | 避免语义未知误判为代码损坏 |
| D-7 | `stage10_probe_layers` 默认 `v1`；`v2` opt-in；非法值回落 v1 | 默认 v2 | 满足「默认保持旧行为」约束 |
| D-8 | 报告增 `layer/code` 字段；`raw` 记录 `retry_of`/`constant_retry_of` | 另起新文件 | 沿用现有 `integration_probe.json` |

## 2. 接口

```python
# researchclaw/pipeline/integration_probe.py
ProbeResult.layer: str   # hard_fail / soft_warn / unknown / ok
ProbeResult.code: str

def _classify_failure(failed_step, error, layers) -> tuple[str, str]: ...
def run_probe(exp_dir, *, timeout_sec=180, min_samples=64, layers="v1") -> ProbeResult: ...
```

## 3. 行为

```text
run_probe(layers="v2")
  → _run_probe_once
  → payload 无 layer 时按 failed_step/error 分类
  → soft + monitor_constant_first：再跑一次
       两次常数 → hard / monitor_constant_2
       第二次通过 → 通过
  → 调用层（_code_generation）
       hard → 修复一次 + FAILED
       soft/unknown → gate warn，继续
```

## 4. 非目标

- 不改变探针白名单、`min_samples`、修复轮数。
- 不实现 W3/W5/W6；不重放 B 站。

## 5. 验收

见 [RESEARCH §4](./RESEARCH.md) A-1..A-7；实现见 [IMPLEMENTATION](./IMPLEMENTATION.md)。

## 6. 异构复审修订（v1.1）

| 级 | 发现 | 修订 |
|---|---|---|
| Major | 常数二判窗口实现为「整 probe 重跑」——第二次 soft 可能来自另一个 monitor，归因错误 | 改为 PROBE_SCRIPT 内同一 monitor 重采样一次；外层删除跨 run 重试 |
| Minor | builder 路径 `score(**inputs)` TypeError 被归 hard（恰是 W4 要消灭的误杀类） | builder 失败 raise `builder monitor inputs mismatch` → 外层归 unknown |
| Minor | 内外层判据靠错误文本耦合；optional_dep soft 后其余 monitor 未探测 | 顺延：E2/E3 校准时把 layer/code 内嵌进探针 payload；排除失败模块续探 |

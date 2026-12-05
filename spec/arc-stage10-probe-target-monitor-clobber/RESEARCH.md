---
id: arc-stage10-probe-target-monitor-clobber-RESEARCH
type: design
version: 1.0
status: verified
date: 2026-12-05
depends: [arc-stage10-probe-target-scalar-broadcast-IMPLEMENTATION]
upstream: arc-stage10-probe-target-scalar-broadcast-IMPLEMENTATION
---

# 调研：探针目标陈旧与 monitor 常量分（P-292）

> **证据来源**：B 站 2026-12-05 重跑 `g7-baseline-p291`（EXIT=65，6238s）。

## 1. 问题与证据

| ID | 问题 | 证据 |
|---|---|---|
| D-292-1 | 探针修复后重跑，第二轮失败时 `probe_report.json` 与 gate 仍沿用上一轮的修复目标 | 第二轮失败在 `monitor:HiddenStateTauKLMonitor`，`files=["monitors.py"]`，但 `probe_report.target="models.py"` |
| D-292-2 | 生成代码把一个必填参数无条件覆盖为常量，导致 monitor 全零，探针只看到「score 常量」 | `monitors.py` 的 `_as_numpy` 第 4 行 `value = None`；实测 `H=(1,1)`、`tau=[1.]`、`score=(1,)` 全 0 |

## 2. 根因

- D-292-1：`_code_generation.py` 在 `_probe = run_probe(...)`（修复后重跑）之后没有重算 `_probe_target`，失败分支直接用旧值写诊断与 gate。
- D-292-2：`_as_numpy` 先读取 `value` 判断 `None`，随后又无条件 `value = None`，之后的张量判断与 `np.asarray` 都作用在 `None` 上；monitor 拿到的 `H` 只有 1 个时间步，`score()` 走 `T <= window_len` 分支返回全 0。这是生成代码的确定性缺陷，静态可检出。

## 3. 范围

1. 写探针诊断与 gate 前，按当前 `ProbeResult.files` 重新选择目标，禁止复用上一轮 `_probe_target`。
2. 新增静态检查：必填位置参数被函数体顶层的常量赋值覆盖、且之后仍被使用 → 报 `logic` 错误，进入既有修复回路。

## 4. 关键事实

1. `ProbeResult.files` 已由 P-291 前置 traceback 模块；当前失败模块一定在 `files` 中。
2. `validate_code` 的错误会触发 Stage 10 修复轮次；新增检查在 probe 之前拦截，修复目标就是被检出的文件。
3. 规则只看函数体顶层赋值（不含 `if/try/for` 内），且要求覆盖后仍有读取，避免误伤「条件重置」写法。
4. 参数带默认值时不检查，避免把 `x=None` 的常规归一化误判。

## 5. 非目标

- 不自动改写生成代码；不调整 probe 的常量分判定。
- 不覆盖其他 monitor 退化形态。

## 6. 验收

| ID | 判据 |
|---|---|
| A-1 | 第二轮 monitor 失败时，`probe_report.target=="monitors.py"`（按当前 probe 计算） |
| A-2 | `validate_code` 能检出 `value = None` 型参数覆盖，并给出 `logic` 错误 |
| A-3 | 条件重置 `if value is None: value = 0` 与 `value = value.astype(...)` 不误报 |
| A-4 | 既有 validator / probe / 诊断测试不回归 |

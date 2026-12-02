---
id: arc-stage10-probe-repair-completeness-RESEARCH
type: design
version: 1.0
status: verified
date: 2026-12-02
depends: [arc-stage10-monitor-input-contract-IMPLEMENTATION]
upstream: arc-stage10-monitor-input-contract-IMPLEMENTATION
---

# 调研：Stage 10 探针修复范围与数据入口完整性（P-262）

## 1. 现状

| 事实 | 证据 |
|---|---|
| B 站完整 Stage 10-12 复跑（b12）在 Stage 10 失败，耗时 9,622.82s | 站上 `stage-10/stage_health.json`：`status=failed`，`error=integration probe failed: dataset_none: dataset is None` |
| 探针步骤只有 `import_modules` ok 与 `dataset_none` 失败 | 站上 `stage-10/integration_probe.json` |
| 生成的 `data.py` 仅 381 行，`get_dataset` 停在 `train_fraction` / `cal_fraction` 计算后，没有构造 split，也没有 `return` | 站上 `stage-10/experiment/data.py` L317-L381 |
| 其余门禁通过：alignment=pass（aligned）、metric_scan=pass（0 findings）、smoke=pass；probe=fail（probe_contract） | 站上 `stage-10/gate_report.json` |
| 探针修复轮没有执行：P-261 诊断日志显示 `probe repair skipped — probe files ['data.py'] not in generated files ['main.py']` | 站上 `b12-stage10-12-p261.log` 15:08:17 |
| Stage 10 早期的 main.py 入口修复把内存 `files` 替换成仅含修复文件，probe 却从磁盘读取全部模块 | [\_code_generation.py](../../researchclaw/pipeline/stage_impls/_code_generation.py#L2955) 旧实现 `files = repaired_files` |
| 代码生成期间 `monitors.py` / `adjoint_monitors.py` 多次出现 UnboundLocalError 风险并被 auto-fix；不是本次失败原因 | 站上日志 12:55-14:52 段 |

## 2. 关键事实

1. 本次失败不是 monitor 契约问题，P-261 的 monitor 修复还未被执行到。
2. `data.py` 语法合法、可导入，但函数体在中途结束，Python 隐式返回 `None`；编译与 smoke 检查都无法发现。
3. 探针修复的目标解析只看内存 `files`，而 probe 在磁盘上运行；入口修复缩小 `files` 后，`data.py` 被误判为"不在生成文件内"。
4. 修复提示对 `dataset_none` 只有一句 `dataset is None`，不足以指向"文件截断/缺 return"。
5. 静态 AST 检查可以零成本发现"白名单数据入口没有 return"，并复用现有 deep-quality 修复环。

## 3. 非目标

- 不改探针白名单、失败层分类；不降低硬失败语义。
- 不修 monitor 算法、数值正确性与 `ShapeDriftFrechetMonitor._to_numpy`。
- 不在本批重跑完整 Stage 10-12（B 站复跑在合并后另行执行）。

## 4. 验收

| ID | 判据 |
|---|---|
| A-1 | 探针修复目标从磁盘模块 ∪ 内存文件解析；`data.py` 等间接文件可被修复 |
| A-2 | 修复上下文包含磁盘上的全部模块，而不是被入口修复缩小后的子集 |
| A-3 | 静态检查发现白名单数据入口无 `return`，指出文件与函数；嵌套函数内的 return 不计入 |
| A-4 | 该问题进入 deep-quality 关键问题并触发修复环；修复后仍存在则在探针前硬失败 |
| A-5 | `dataset_none` 修复提示包含"返回 None / 文件截断 / 必须返回 X 与 y_next" |
| A-6 | 用 B 站真实截断 `data.py` 复验，静态检查命中 `get_dataset` |
| A-7 | 定向与 Stage 10 契约回归全绿 |

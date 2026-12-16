---
id: arc-stage10-truncated-repair-guard-RESEARCH
type: design
version: 1.0
status: verified
date: 2026-12-16
depends: [arc-stage09-plan-recovery-DESIGN]
upstream: arc-stage09-plan-recovery-DESIGN
---

# 调研：Stage 10 deep repair 接受截断回复导致 methods.py 被截断

> **Spec 步骤**：T1。取证来自 C 站（`seaviv`，`<C_STATION_HOST>`）`~/arc-runs/p374-onsite-s09-10`
> 的 Stage 10 现场产物（2026-12-16）。

## 1. 现场读数

- Stage 09 通过（P-374 修复后 DONE，177.0 s）；Stage 10 在 **5748.6 s** 后 `FAILED`，`exit_class=probe_contract`（不重试）。
- `stage-10/gate_report.json` 已记录 gates：`alignment=pass → metric_scan=pass → smoke=pass → probe=fail`；无 `evidence` / `identifiability` / `grant` 记录，`identifiability_report.json` 不存在（U-3 未执行）。
- probe 失败：`entrypoint: main.py exited 1: ImportError: cannot import name 'CUSUMMonitor' from 'methods'`（`stage-10/probe_report.json`、`integration_probe.json`）。
- 现场 `methods.py` 共 569 行、21,823 字节，**末行（L569）是 `self.use_fre`**（`HierarchicalDriftMonitor.__init__` 中途截断）；类只剩 `ConditionModel`、`BaseMonitor`、`TauKLMonitor`、`FrechetAdjointMonitor`、`HierarchicalDriftMonitor`（其 `__init__` 不完整）。
- 现场 `main.py`（L10-31）从 `methods` 导入 `CUSUMMonitor`、`EWMAMonitor` 及若干 helper；这些定义在截断点之后，已丢失。

## 2. 成因链

`stage-10/repair_trace.jsonl`（2026-12-16T05:21:19Z = 13:21:19 CST）：

| 字段 | 值 |
|---|---|
| `phase` | `project_repair` |
| `accepted` | `["config.py", "data.py", "main.py", "methods.py"]` |
| `rejected` | `["training.py"]` |
| `reason` | `merged` |
| `truncated` | `true` |
| `response_chars` | `49396` |
| `completion_tokens` / `finish_reason` | `40960` / `length` |

随后日志：`Stage 10 repair: merged 4 file(s), preserved 1` → `Deep repair fixed 0 of 1 critical issues (1 remain)` → `import smoke warning: ImportError: cannot import name 'CUSUMMonitor' from 'methods'` → probe repair round 1/3 methods.py 未修好、round 2/3 main.py 被拒（`silent_except_pass`）→ probe `probe_contract` 失败。

缺陷点：

1. `_extract_valid_repair_files`（[_code_generation.py L403-439](../../researchclaw/pipeline/stage_impls/_code_generation.py#L403-L439)）只按 `ast.parse`/`compile` 判可解析；截断尾行 `self.use_fre` 恰好是合法表达式语句（EOF 可作 dedent），于是**不完整文件通过校验**并覆盖修复前的完整模块。
2. `_merge_repair_files` 只检查「引入性」import / data-entry 契约问题；`architecture_spec.json` 对 `methods.py` 未声明任何 classes/functions ⇒ `check_symbol_contract` 无可检查项；`import_resolution_issues` 只在「模块缺失」时告警，不检查已交付模块内的名字缺失 ⇒ 丢失 `CUSUMMonitor` 等定义全部门禁不可见。
3. 先例：`_accept_ablation_repair`（P-267）已对 `truncated` 回复整包拒绝（`if truncated: return {}`）；但本批的 deep repair（`project_repair`）与 review-fix 两处合并直接调 `_extract_valid_repair_files`，**没有套用同一规则**。

## 3. 判定

- 现场失败与 U-3 / 可识别性无关；是 Stage 10 修复路径对「仍被截断的回复」缺少整包拒绝。
- 修法方向：在合并入口按 `resp.truncated` / `finish_reason == "length"` 整包拒绝截断回复，保留修复前文件（P-267 同口径）。
- 边界：`_extract_valid_repair_files` 对非截断回复行为不变；截断防御不解决「修复合入后丢符号」的所有形态（无截断标记但模型自己删符号 = 另一问题）。

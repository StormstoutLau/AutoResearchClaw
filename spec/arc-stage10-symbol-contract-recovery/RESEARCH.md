---
id: arc-stage10-symbol-contract-recovery-RESEARCH
type: design
version: 1.0
status: verified
date: 2026-12-10
depends: [arc-stage10-probe-binding-and-adjoint-grad]
upstream: arc-master-roadmap
---

# 调研：符号契约恢复（P-346）

> **批次**：P-346（T1）。**现场**：B 站 `g7-baseline-p345`（03:39–04:13，
> 2045.7 s，Phase 2 `methods.py` `symbols_missing`）。
> **结论**：直接原因是符号门禁**不识别模块级赋值**，因此任何被声明为
> `required_symbols` 的常量都无法满足；叠加 symbol-only 修复的全有全无与
> 诊断缺失，最终 34 分钟后 fail-fast。

## 1. 证据

### E-1 门禁看不见模块级常量

`codegen_evidence._defined_names` 只收集 class/function：

```python
for node in ast.walk(tree):
    if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
        names.add(node.name)
```

`missing_symbols` 用它判断 `required_symbols`。因此即使模块写了
`EPS = 1e-12`，门禁仍报 `missing symbol EPS`。

Tier 0 复算（p345 真实 `architecture_spec.json`）：

```
EPS_MISSING_WITH_DEF False   # 修复后
```

修复前同一输入返回 True。

### E-2 蓝图本身给出了常量值

p345 `methods.py` 的 `required_symbols` 是带值的对象：

| name | type | value |
|---|---|---|
| EPS | float | 1e-12 |
| TAU_DEFAULT | float | 1.0 |
| KL_CLIP | float | 10.0 |
| HIST_LEN | int | 1024 |
| ADJ_SCALE | float | 1.0 |
| FRECHET_EPS | float | 1e-08 |

即使用户代码没有定义它们，值也完全可恢复，不需要模型猜测。

### E-3 修复链的全有全无

`_merge_symbol_definitions` 在任一请求名不在 snippet 时直接返回 `""`；
`_symbol_only_repair` 只调用一次模型。p345 的两次修复（整文件 + symbol-only）
都没有进展，且日志没有记录合并失败原因。

### E-4 p345 现场

- 04:11:18 报 6 条契约违规（日志只显示前 3 个常量名）
- 04:12:34 一次 symbol-only 调用后仍失败
- 04:13:15 `ModuleExtractionError: symbols_missing`
- 未写 `experiment/`，`handoff.json` 只到 `training.py`

## 2. 根因

| 类别 | 根因 | 位置 |
|---|---|---|
| 门禁 | `_defined_names` 忽略模块级 `Assign`/`AnnAssign` | `codegen_evidence.py` |
| 恢复 | symbol-only 合并 all-or-nothing，无二次请求 | `code_agent._merge_symbol_definitions` |
| 可诊断 | 失败明细只在内存 `_codegen_diag`，异常时丢失 | `_record_module_failure` |

## 3. 修复

| ID | 改动 |
|---|---|
| F-1 | `_defined_names` 纳入顶层 `Assign`/`AnnAssign`；函数内同名局部变量不算 |
| F-2 | `blueprint_constant_values`：从 `required_symbols` 的 `{name,type,value}` 取权威值 |
| F-3 | `synthesize_constant_defaults`：先按蓝图值补常量，缺失时再从生成签名的字面量默认值推导；常量在代码中被引用时跳过（避免 NameError 顺序问题） |
| F-4 | `_merge_symbol_definitions` 改部分合并，返回 `(merged, missing)`；`_symbol_only_repair` 最多两轮，只对剩余名称再次请求 |
| F-5 | 生成阶段三处接入 F-3（首次生成后、整文件修复后、symbol-only 合并后） |
| F-6 | `_record_module_failure` 写 `module_failures.jsonl`（缺失符号 + 契约违规），异常路径也保留证据 |

## 4. 验收

| ID | 判据 |
|---|---|
| R-1 | 模块级 `EPS = 1e-12` 使 `missing_symbols` 不再报 EPS；函数内局部变量不满足 |
| R-2 | 真实 p345 蓝图可补齐 6 个常量，值与蓝图一致，`missing_symbols` 无常量残留 |
| R-3 | 部分合并：snippet 只有 Y/Z 中的 Y 时保留 Y 并返回 missing=[Z] |
| R-4 | 两轮 symbol-only：第一轮 A、第二轮 B，最终模块同时含 A/B |
| R-5 | 冲突默认值不合成；被代码引用的常量不合成；既有符号/蓝图/证据门禁测试不回归 |

## 5. 实施与验证记录（2026-12-10）

**代码改动**：

- `codegen_evidence.py`：`_defined_names` 纳入顶层赋值；新增
  `blueprint_constant_values`、`signature_default_constants`、
  `_generated_default_literals`、`synthesize_constant_defaults`。
- `code_agent.py`：`_merge_symbol_definitions` 部分合并；`_symbol_only_repair`
  最多两轮；三处调用点接入常量合成；`_record_module_failure` 写
  `module_failures.jsonl`。
- 新增 `tests/test_p346_symbol_recovery.py` 10 例。

| 验证 | 读数 |
|---|---|
| 新增测试 | 10 passed |
| 定向回归（符号/蓝图/证据门禁 10 文件） | 115 passed |
| 前一轮定向（P-344/P-345/validator 等 13 文件） | 219 passed |
| Tier 0（p345 真实蓝图） | `SYNTH=[EPS,TAU_DEFAULT,KL_CLIP,HIST_LEN,ADJ_SCALE,FRECHET_EPS]`；值 `1e-12/1.0/10.0/1024/1.0/1e-08`；`CONST_STILL_MISSING=[]` |
| 全量回归 | 5084 passed / 6 failed / 111 skipped；6 = 既有环境失败（Keras×4、Windows shell hook、bash sentinel）；heartbeat 本轮通过 |
| Tier 1（B 站） | 备份 `AutoResearchClaw-main.bak-p346-20261210-044235`；`SYNTH` 6/6、值 `1e-12/1.0/10.0/1024/1.0/1e-08`、`BLUEPRINT_VALUES_OK`、`ASSIGNMENT_GATE_OK`、`PARTIAL_MERGE_OK`、`TIER1_OK` |
| Tier 2（`g7-baseline-p346`） | **Stage 10 成功**：05:30:21 `done`，2860.9 s，26 attempts；alignment/metric_scan/smoke/probe/entrypoint/evidence/grant 全 pass，probe `ok/ok`。该样本的 segmented 蓝图 `methods.py` 只有骨架条目（无 `required_symbols`），常量合成本轮未被触发；本批修复由 Tier 0/Tier 1 与单测验证 |

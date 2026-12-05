---
id: arc-stage10-probe-target-monitor-clobber-DESIGN
type: design
version: 1.0
status: verified
date: 2026-12-05
depends: [arc-stage10-probe-target-monitor-clobber-RESEARCH]
upstream: arc-stage10-probe-target-monitor-clobber-RESEARCH
---

# 设计：探针目标重算与参数覆盖检查（P-292）

## 1. 决策

| ID | 决策 | 被拒替代 | 理由 |
|---|---|---|---|
| D-292-1 | 新增 `_probe_report_target(probe, sources)`：优先返回当前 probe `files` 中存在于磁盘源码的模块，否则返回 `files[0]`；写诊断与 gate 前调用 | 在 re-probe 后直接改 `_probe_target` | 诊断只关心「当前失败模块」；复用修复目标变量会继续被修复逻辑使用，语义容易混淆 |
| D-292-2 | 新增 `validate_parameter_clobber`：必填位置参数在函数体顶层被常量赋值覆盖、且之后仍被读取 → `error/logic`；接入 `validate_code` 第 4 步 | 只在 probe 常量分时加提示；自动改写代码 | 静态检查在 probe 之前拦截，能指出确切行；自动改写风险高 |
| D-292-3 | 规则限缩：只看顶层语句、只查无默认值的参数、必须存在覆盖后的读取 | 全量赋值分析 | 条件重置与自赋值是合法写法，必须排除 |

## 2. 接口

```python
# researchclaw/pipeline/stage_impls/_code_generation.py
def _probe_report_target(probe: Any, sources: dict[str, str]) -> str: ...

# researchclaw/experiment/validator.py
def _function_scope_nodes(body: list[ast.stmt]) -> list[ast.AST]: ...
def validate_parameter_clobber(code: str) -> CodeValidation: ...
```

## 3. 行为

```text
probe 失败
  → _probe_report_target(_probe, _probe_sources)
       files 中第一个存在于磁盘的模块（第二轮即 monitors.py）
       否则 files[0]
  → write_probe_diagnostics(target=该值)
  → gate extra.target=该值

validate_code
  → validate_parameter_clobber
       对每个 FunctionDef：required = 无默认值的位置参数
       扫函数体顶层 Assign/AnnAssign（Name 目标、Constant 右值）
       若该参数存在 lineno > 赋值行的 Load → error/logic
```

## 4. 非目标

- 不做 AST 自动修复；不改 probe 评分与阈值。
- 不新增配置项。

## 5. 验收

见 [RESEARCH §6](./RESEARCH.md) A-1..A-4；结果见 [IMPLEMENTATION](./IMPLEMENTATION.md) 与 [CHECKLIST](./CHECKLIST.md)。

---
id: arc-stage10-param-reset-guard-RESEARCH
type: design
version: 1.0
status: verified
date: 2026-12-10
depends: [arc-stage10-last-good-entrypoint, arc-stage10-metric-def-parser]
upstream: arc-master-roadmap
---

# 调研：作用域 codemod 误伤函数形参（P-344）

> **批次**：P-344（T1：确定性修复器缺陷，P0）。
> **现场**：B 站 `g7-baseline-p343`（P-343 部署复测，2026-12-09 23:15 启动）。
> **结论**：`fit_calibration` 崩溃不是模型语义错误；是 `auto_fix_unbound_locals`
> 把函数形参当成未绑定局部变量，在函数入口插入了 `X = None`。

## 1. 触发

p343 于 2026-12-10 00:44:31 以 `probe_contract` 失败（5369.6 s、26 attempts、
46,417,345 tokens）。日志时序：

```
23:46:39 Hard validation passed (0 warning(s), attempt 1)
23:46:39 Exec-fix iter 0: crashed (rc=1) — ValueError: fit_calibration requires X.
23:54:17 Exec-fix iter 1: crashed (rc=1) — 同一 stderr（715 chars）
00:02:03 Exec-fix iter 2: crashed (rc=1) — 同一 stderr
00:44:31 probe failed: HiddenStateTauKLMonitor.score() 空数组；
         FrechetAdjointMonitor / HierarchicalDriftMonitor: fit_calibration requires X.
```

三次 exec-fix 崩溃的 stderr 完全相同，说明是同一处缺陷，而不是三次独立失败。

## 2. 证据

### E-1 生成原文与终态对比

`steps.jsonl` seq 6（15:44:32Z）记录生成时 `methods.py = sha256:289510a1...`。
`agent_runs/attempt_001/002/003` 与 3 个 `agent_sandbox/_project_*` 的 methods.py
全部为 `sha256:eecb3c9f...`，即首次沙箱运行前文件已被改写，且之后三次 attempt
完全相同（targeted repair 实际未改变文件）。

### E-2 静态检查误报

`attempt_summary.json` round 0 有 6 条同型：

```
[methods.py:165] Variable 'X' is assigned only inside an if-branch but used at
line 166 — will cause UnboundLocalError if the branch is not taken
```

对应的生成代码是合法写法：

```python
def fit_calibration(self, X=None, **kwargs):
    if X is None:
        X = kwargs.get("X")
    if X is None:
        raise ValueError("fit_calibration requires X.")
```

`X` 是函数形参，调用时必定绑定；`if X is None: X = kwargs.get(...)` 是冗余但正确的
回退。检测器未排除形参，把第二个 `if X is None` 的读取判为“分支外使用”。

### E-3 codemod 注入

[validator.py L1122](../../researchclaw/experiment/validator.py#L1122) 的
`auto_fix_unbound_locals` 对上述误报在 if 前插入 `X = None`，得到：

```python
def fit_calibration(self, X=None, **kwargs):
    X = None                 # ← 注入，覆盖形参
    if X is None:
        X = kwargs.get("X")  # X=cal_X 绑定在形参上，不在 kwargs 里
    if X is None:
        raise ValueError("fit_calibration requires X.")  # 必然命中
```

调用方 `main.py:95` 为 `monitor.fit_calibration(X=cal_X)`；关键字参数绑定到形参，
不会进入 `**kwargs`，因此重置后 `kwargs.get("X")` 永远为 `None`。

### E-4 本地可重放复现

```python
from researchclaw.experiment.validator import (
    auto_fix_unbound_locals, check_variable_scoping,
)
# 输入为 E-2 的合法代码
check_variable_scoping(code, "methods.py")
# -> ["[methods.py:3] ... used at line 6 ... UnboundLocalError ..."]
fixed, n = auto_fix_unbound_locals(code)   # -> n=1，入口出现 X = None
exec(fixed, ns); ns["fit_calibration"](Dummy(), X=[1, 2, 3])
# -> ValueError: fit_calibration requires X.
```

### E-5 修复循环未能自愈

- exec-fix 的 targeted repair 日志指向 `methods.py:169`（即注入后的 raise 行），
  但三次 attempt 的文件哈希一致，修复没有落地。
- probe repair 3 轮：两次 `block_syntax: NEW block does not parse`，两次全量
  重写被截断；最终只替换了 `HiddenStateTauKLMonitor` 一个类（其 `score()` 对空
  输入返回 `np.asarray([])`），另两个 monitor 仍保留 `X = None`。

## 3. 根因与影响面

**根因**：`_conditional_scoping_risks`（L1015）只按函数体语句统计绑定，
没有把签名中的形参视为“入口已绑定”；`auto_fix_unbound_locals` 复用它，
于是把误报变成真实缺陷。

| 路径 | 影响 |
|---|---|
| `check_variable_scoping` | 对 `def f(x=None): if x is None: x = ...` 产生假阳性 |
| `auto_fix_unbound_locals` | 插入 `Param = None`，把合法回退变为必抛异常 |
| `CodeAgent._apply_deterministic_fixes` | P-303 M1 在 LLM 修复前执行，直接写坏文件 |
| `_code_generation` 阶段级 auto-fix | 同一 codemod 的第二条执行路径 |
| `deep_validate_files` | 无 `parameter_reset_none` 检查，坏文件无法被静态拦截 |

## 4. 修复方案

| 级别 | 方案 | 代价 / 风险 |
|---|---|---|
| **P0-a** | `_function_parameters` 收集 `posonlyargs/args/kwonlyargs/vararg/kwarg`；`_conditional_scoping_risks` 跳过形参 | 小；消除误报与错误注入 |
| **P0-b** | 新增 `check_parameter_resets`：标记函数体直接语句 `Param = None`（`parameter_reset_none`） | 小；覆盖模型自身写出该模式的情况 |
| **P0-c** | 新增 `fix_parameter_resets`：删除独占一行的 `Param = None`，结果必须可解析，函数体不可为空 | 小；确定性修复，不调用 LLM |
| **P0-d** | 接线：`deep_validate_files`、`CodeAgent._hard_validate`（critical）、`_apply_deterministic_fixes`、阶段级 auto-fix | 4 处小改 |
| P1 | probe 修复按“同类模式”整族替换 monitor，而非只替换首个失败类 | 较大；本轮先不做，登记观察 |
| P1 | probe 对 `score()` 增加“非空 + 非常量”前置断言，避免空数组类替换通过 | 中；与 P-301/P-323 契约检查合并评估 |

**不建议**：只加提示词（codemod 仍会注入），或删除整个 `auto_fix_unbound_locals`
（会丢失真实 UnboundLocalError 修复能力）。

## 5. 重跑分析

- 本 run 只执行 Stage 10（`--from-stage/--to-stage CODE_GENERATION`），上游
  1–9 阶段产物复用 `g7-baseline` 副本。
- 修复后需完整重跑 Stage 10（`g7-baseline-p344`）。没有受支持的中途回退点可跳过
  Phase 1（蓝图重生成会使 journal 模块缓存全 miss），与 P-343 §5 结论一致。
- 两级验证：
  - **Tier 1（确定性，1–2 分钟）**：在 B 站对 p343 真实 `methods.py` 片段运行
    `check_parameter_resets` / `fix_parameter_resets`，并用 `X=cal_X` 调用修复后的
    `fit_calibration`，应正常返回。
  - **Tier 2（端到端）**：部署后启动 `g7-baseline-p344`，确认 Stage 10 不再以
    `fit_calibration requires X` 失败，并观察能否通过 probe。

## 6. 外部参考

| ID | 来源 | 与本缺陷关系 |
|---|---|---|
| S-1 | Python Language Reference, "Function definitions" — 形参在调用时绑定为局部名 | 形参不可能因条件赋值而 UnboundLocalError，检测器前提错误 |
| S-2 | Pyflakes 文档 / 行为：未定义名检查不把形参报告为 unbound | 同类静态分析器的正确边界 |
| S-3 | Ruff rule F821 (undefined-name) 语义 | 只报告真正未绑定的名字，形参排除 |
| S-4 | IFEval, arXiv:2311.07911 | 可验证指令要求验证器自身正确；修复器误判会放大为运行时故障 |

## 7. 未决项（四元块）

- **U-1 probe 整族修复**
  - **判据**：同一文件内同型 monitor 缺陷在 1 轮内全部消除
  - **触发条件**：p344 仍出现“只修一个类、其余保留”时
  - **当前倾向**：P1，按失败签名聚类后整族重写
  - **证据等级**：E1
- **U-2 codemod 通用安全边界**
  - **判据**：所有确定性改写均有“结果可解析 + 函数体非空 + 不改签名绑定”三守卫
  - **触发条件**：新增任何 codemod 时
  - **当前倾向**：在 `_parses` 之外补“形参绑定不变”断言
  - **证据等级**：E2

## 8. 立项验收

| ID | 判据 |
|---|---|
| R-1 | E-1..E-5 均有可重放读数（哈希、日志行、本地脚本） |
| R-2 | 合法回退样例 `check_variable_scoping` 为 0 警告，`auto_fix_unbound_locals` 为 0 修改 |
| R-3 | 坏样例被 `parameter_reset_none` 标记，修复后 `X=cal_X` 调用成功 |
| R-4 | 真实 UnboundLocalError 样例仍被检测与修复（既有测试不回归） |
| R-5 | 不新增依赖，不改端点/模型/evidence/M1/M3 事务语义 |

## 9. 实施与验证记录（2026-12-10）

**代码改动**：

- `validator.py`：新增 `_function_parameters`、`check_parameter_resets`、
  `fix_parameter_resets`；`_conditional_scoping_risks` 跳过形参；
  `deep_validate_files` 增加参数重置检查。
- `code_agent.py`：`_hard_validate` 将 `parameter_reset_none` 列为 critical；
  `_apply_deterministic_fixes` 在 scoping 修复后执行 `fix_parameter_resets`。
- `_code_generation.py`：阶段级 auto-fix 循环同步执行 `fix_parameter_resets`。
- 新增 `tests/test_p344_parameter_reset_guard.py` 8 例。

| 验证 | 读数 |
|---|---|
| 新增测试 | 8 passed |
| 定向回归（validator / repair guardrails / P-303 / P-326 / P-328 / P-340 / P-342 / P-343 / P-344） | 169 passed |
| **Tier 0（p343 真实 `methods.py`，`scp` 原文件）** | `RESET_WARNINGS=5`（`config` L121 + `X` L541/551/583/594）；`FIXED=5`、`PARSE_OK`、残留 `X = None` 为 0 |
| 全量回归 | **5065 passed / 6 failed / 111 skipped**（6 项均为既有环境失败：Keras×4、Windows shell hook、bash sentinel；soak 本轮通过） |
| Tier 1（B 站真实片段） | 部署备份 `AutoResearchClaw-main.bak-p344-20261210-011958`；`REAL_RESET_WARNINGS=5`、`REAL_FIXED=5`、`PARSE_OK`、`REMAIN_X_NONE=0`；合成片段 `SNIPPET_FIXED=1`、`CALL_X_OK=True`、`TIER1_OK` |
| Tier 2（`g7-baseline-p344`） | 2026-12-10 01:20:04 启动，02:16:31 结束：`probe_contract` 失败（3387.4 s / 26 attempts）。**目标缺陷已消失**：hard validation 0 warning，最终 methods.py 中 `Param = None` 为 0，全程无 `fit_calibration requires X`。新失败类（与本修复无关）：`HierarchicalTauKLFrechetMonitor` / `ControlAdjustedAdjointMonitor` / `ShapeDriftAdjointMonitor` 的 `models.py:93 torch.autograd.grad(loss, h)` 对已 `detach()` 的 `h` 求导；`OutputVolatilityMonitor.fit_calibration(self, dataset, model)` 被 probe 按 `(model, ds)` 误绑定。probe repair 3 轮再次耗尽（block parse 失败 + 截断） |

Tier 0 额外发现 `_build_monitor_inputs(dataset, config=None)` 也被同一 codemod 注入
`config = None`，调用方传入的 config 被静默丢弃并回退到全局配置；probe 尚未走到
该函数，说明缺陷面比 exec-fix 崩溃显示得更广。

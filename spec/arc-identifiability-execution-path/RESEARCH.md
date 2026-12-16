---
id: arc-identifiability-execution-path-RESEARCH
type: design
version: 1.0
status: verified
date: 2026-12-16
depends: [arc-identifiability-gates-and-forced-tooling-DESIGN]
upstream: arc-identifiability-gates-and-forced-tooling-DESIGN
---

# 调研：O-5 执行面（Stage 10 identifiability 门的真实调度）

> **Spec 步骤**：T1。取证方式是本地运行真实 `_execute_code_generation`，不改生产代码。

## 1. 前提：P-372 已验产物面，未验执行面

P-372（DESIGN §12）用 C 站真实产物核对了 U-3 门的**输入面**：

- 真实 `stage-10/architecture_spec.json` 顶层只有 `['files','metric']`，无 `identifiability` 块 ⇒
  `evaluate_blueprint` 返回 `undeclared`（只告警、不 strand）；
- 把真实默认值写成声明后，门判 `fail` 并命中 3 条 `identifiability_hyperparam_drift`。

**未验**的是**执行面**：真实 `_execute_code_generation` 的调度里，这个门是否真的被执行、报告
是否落盘、gate 记录的顺序与出口类是否正确。P-367 只留下一条源码级接线守卫
（`test_codegen_wires_the_gate_after_evidence_with_unidentifiable_exit`），它查的是文本，不执行。

## 2. 现场 run 的成本（为什么本批不用真实 LLM）

| 参考 | 读数 |
|---|---|
| C 站 `g7-baseline-p343` Stage 10 | `elapsed_sec=3746.2`、`tokens=47,878,352`、`attempts=29`、`repair.rounds=18` |
| C 站运行的前置条件 | 需把合并后的 main 部署到 `~/arc-p348-src`；且该树非 git 仓库，存在既有部署偏离（B-41） |

因此本批改用**本地真实函数 + 桩 LLM + 合成健康项目**驱动 Stage 10 全流程至门。

## 3. 合成项目为什么能走完前置门

`_execute_code_generation` 在 `code_agent.enabled=False` 时走 legacy 单发路径；门的前置条件都可以
用最小合成项目满足（逐项与测试读数对应）：

| 前置门 | 通过条件 | 合成项目对应 |
|---|---|---|
| smoke | 模块可编译、可导入 | 5 个纯 numpy 模块 |
| probe | `get_dataset(config)` 返回 `{'X','y_next',...}`；`train_model(config, dataset)` 返回 `(Model, history)`；`Monitor` 可构造并 `fit_calibration` / `score` | 取自既有健康探针夹具的形状（test_integration_probe） |
| entrypoint | `main.py` 有 `__main__` 守卫并打印 `METRIC_DEF: f1` | `MAIN_PY` |
| evidence | 蓝图可用；声明文件/符号齐备；entrypoint 指标一致；有计算单元 | 预置 `architecture_spec.json`（`files[].generation_order` + `symbols` + `metric: f1`） |

## 4. 读数（本批原型 3 次运行，库内代码零改动）

| 场景 | 返回 | gate 记录（按序） | `identifiability_report.json` |
|---|---|---|---|
| 声明一致（`hidden_dim` 设计 16 / 代码 16） | `DONE` | evidence `pass` → **identifiability `pass`** → grant `pass` | `status=pass`，`issue_count=0` |
| 声明被违反（设计 99 / 代码 16） | `FAILED`，`exit_class=unidentifiable` | evidence `pass` → **identifiability `fail`**（exit_class `unidentifiable`，reason `identifiability_hyperparam_drift`）→ **无 grant** | `status=fail`，`codes=["identifiability_hyperparam_drift"]`，detail `hidden_dim: code declares 16 but design declares 99` |
| 蓝图无声明块 | `DONE` | evidence `pass` → **identifiability `warn`**（exit_class `unidentifiable`，reason `identifiability_undeclared`）→ grant `pass` | `status=undeclared` |

单次运行约 3.5 s（含解释器启动与导入）；整套 4 例在 pytest 中 17 s。

## 5. 结论

1. 执行面成立：门在真实调度里被执行，报告落盘三态正确，gate 记录位于 evidence 与 grant 之间，
   违反时 `FAILED + unidentifiable` 且不进入 grant 门。
2. 可固化为回归测试（约 17 s，无网络、无外部依赖）。
3. **仍未覆盖**：C 站真实 LLM 的首次现场 run（成本见 §2），留作观察项。

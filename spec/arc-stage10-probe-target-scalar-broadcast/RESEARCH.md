---
id: arc-stage10-probe-target-scalar-broadcast-RESEARCH
type: design
version: 1.0
status: verified
date: 2026-12-05
depends: [arc-stage10-probe-diagnostics-IMPLEMENTATION]
upstream: arc-stage10-probe-diagnostics-IMPLEMENTATION
---

# 调研：探针修复目标与标量广播根因（P-291）

> **证据来源**：B 站 2026-12-04 失败 run（g7-baseline）的真实产物，2026-12-05 用 P-290
> 部署代码对 `stage-10/experiment` 做只读探针重放复现。

## 1. 问题与证据

| ID | 问题 | 证据 |
|---|---|---|
| D-291-1 | 探针在 `train` 步骤失败时只把「定义训练入口的模块」作为修复目标；真实异常发生在被调用的其他模块里，修复轮次改错文件，无法推进 | 重放结果 `files=["training.py"]`，但 traceback 内层帧是 `experiment/models.py:146`；`repair_trace.jsonl` 16 行仍无进展 |
| D-291-2 | 生成代码把标量 reshape 成向量（`np.log(np.expm1(2.0)).reshape(hidden_dim)`），探针只报 `cannot reshape array of size 1 into shape (16,)`，修复提示没有给出广播写法 | `models.py:146`：`self.log_tau = nn.Parameter(np.log(np.expm1(target_tau)).astype(np.float32).reshape(self.hidden_dim))` |

## 2. 根因

- D-291-1：`PROBE_SCRIPT` 在 `train` 异常分支使用 `files=[_module_file(train_fn)]`，只描述调用点，不描述抛出点。Stage 10 的 `_probe_target` 取 `_probe.files` 中第一个存在于实验源码的名字，因此永远选中 `training.py`。
- D-291-2：错误信息本身可判别（`size 1 into shape`），但 `repair_issues` 没有对应分支，模型只能从 traceback 猜测「该改成什么」。

## 3. 范围

1. 探针失败时把 traceback 中位于实验目录内的生成模块（最内层优先）加入 `ProbeResult.files`，使 Stage 10 修复目标落在真正抛错的模块上。
2. 为 `cannot reshape array of size 1 into shape` 增加明确的广播修复提示。

## 4. 关键事实

1. 探针父进程已持有每个失败步骤的完整 `traceback` 文本，可在不重跑生成代码的前提下解析帧路径。
2. 探针自身脚本位于临时目录，`relative_to(exp_dir)` 可排除；`main.py` 由入口门禁单独负责，排除在修复目标之外。
3. `ProbeResult.files` 同时被 `data_entry`/缺入口候选使用；无 traceback 的步骤不会命中新逻辑，行为不变。
4. `repair_issues` 的提示同时供探针修复与 `code_repair` 子提示使用，一处分支即可覆盖。

## 5. 非目标

- 不自动改写生成代码（不做语义替换），保持 P-236/P-290 的「只提示、不篡改」口径。
- 不覆盖其他生成缺陷；本批只收口「修复目标错误」与「标量 reshape 提示」。
- 不回改历史 run；不重跑完整管线。

## 6. 验收

| ID | 判据 |
|---|---|
| A-1 | 训练入口在 `training.py`、异常在 `models.py` 时，`ProbeResult.files[0] == "models.py"` |
| A-2 | 探针脚本自身路径与 `main.py` 不进入修复目标 |
| A-3 | `repair_issues` 对标量 reshape 错误输出广播写法提示（`np.full`） |
| A-4 | 既有探针/诊断/隔离测试不回归 |

---
id: arc-stage10-probe-binding-and-adjoint-grad-RESEARCH
type: design
version: 1.0
status: verified
date: 2026-12-10
depends: [arc-stage10-param-reset-guard]
upstream: arc-master-roadmap
---

# 调研：probe 形参绑定与 adjoint 梯度图（P-345）

> **批次**：P-345（T1）。**现场**：B 站 `g7-baseline-p344`（01:20–02:16，
> 3387.4 s，`probe_contract`）。
> **结论**：p344 的两类失败分别是 probe 调度缺陷与模型梯度图缺陷；P-344 的
> 参数重置缺陷未再出现。

## 1. 证据

### E-1 probe 形参顺序误绑定

`experiment/methods.py`：

```python
class OutputVolatilityMonitor(MonitorBase):
    def fit_calibration(self, dataset: Dict[str, Any], model: Any) -> None:
        inputs = build_monitor_inputs(dataset, self.config)
```

probe 调用栈：

```
probe.py:485 _call_method -> fn(model, ds)
methods.py:489 fit_calibration -> build_monitor_inputs(dataset, ...)
methods.py:89  dataset.get("X") -> AttributeError:
               'LatentDynamicsNet' object has no attribute 'get'
```

`_call_method` 只按位置参数个数分发（2 个位置参数固定传 `(model, ds)`），
未看形参名。`(dataset, model)` 的 hook 因此把模型当成了数据集。

### E-2 adjoint 对 stack 副本求导

`experiment/models.py`：

```python
def _run(self, x):                       # L46
    ...
    for t in range(T):
        h = h + alpha * (f - h)
        pred = self.out(h).squeeze(-1)
        preds.append(pred)
        hs.append(h)
    return torch.stack(preds, dim=1), torch.stack(hs, dim=1), tau   # L61

def adjoint_lambda(self, x, y):          # L86
    pred, h, tau = self._run(x)          # L91
    loss = ((pred - y) ** 2).mean()      # L92
    lambda_t = torch.autograd.grad(loss, h, create_graph=True, ...)[0]  # L93

def divergence(self, x, y):              # L98
    ...
    Jv = torch.autograd.grad(dot, h, retain_graph=True)[0]  # L102
```

`loss` 由逐时刻 `preds` 构成，`h` 是 `torch.stack(hs)` 的新节点，loss 从未消费
它，因此 autograd 报 `differentiated Tensor ... not used in the graph`。这不是
`.detach()`，`allow_unused=True` 只会让 `lambda_t` 变成 `None` 并在下一步崩溃。

### E-3 失败分布

final probe 的 `failures`：

| step | 错误 |
|---|---|
| `HierarchicalTauKLFrechetMonitor` | autograd 未使用 |
| `OutputVolatilityMonitor` | `LatentDynamicsNet` 无 `get` |
| `ControlAdjustedAdjointMonitor` | autograd 未使用 |
| `ShapeDriftAdjointMonitor` | autograd 未使用 |

3 个 autograd 失败共用 `models.py:93/102`，一处重构即可解三个。

### E-4 P-344 目标未回归

hard validation round 0 直接通过（0 warning），最终 `methods.py` 的
`Param = None` 为 0，全程无 `fit_calibration requires X`。

## 2. 根因

| 类别 | 根因 | 位置 |
|---|---|---|
| probe 绑定 | 按 arity 分发，忽略首参名 | `PROBE_SCRIPT._call_method` |
| adjoint | 对 `torch.stack` 副本求导，副本不在 loss 图上 | 生成代码的 `models.py` |

## 3. 修复

| ID | 改动 | 风险 |
|---|---|---|
| F-1 | `_call_method` 按首参名分发：`dataset/datasets/ds/data` → `(ds, model)`；其余保持 `(model, ds)` | 低；无法 inspect 时回退 arity |
| F-2 | 新增 `check_adjoint_grad_stacked_input`：helper 返回 tuple 中的 `torch.stack(...)` 位置若被调用方解包并作为 `autograd.grad` 输入 → critical（`adjoint_grad_stacked_input`） | 低；只读检查 |
| F-3 | `deep_validate_files` / `CodeAgent._hard_validate` 接入 F-2，使修复发生在生成阶段而非 probe 阶段 | 低 |
| F-4 | probe repair 提示：禁止只加 `allow_unused=True`，要求从 stacked hidden state 重算 pred 或对逐时刻状态求导 | 低；仅提示词 |
| 不做 | 自动改写 `_run` 的 stack 结构 | 语义风险高；交给带精确提示的模型修复 |

## 4. 验收

| ID | 判据 |
|---|---|
| R-1 | E-1..E-4 可重放（签名、traceback、真实文件读数） |
| R-2 | `(dataset, model)` / `(model, dataset)` / `(dataset)` / `(dataset, model, history)` 四种 hook 绑定正确 |
| R-3 | 真实 p344 `models.py` 报 2 条 `adjoint_grad_stacked_input`（L93/L102，stack L61） |
| R-4 | 连接正常的 helper 返回、grad 使用非 stack 位置时不误报 |
| R-5 | 既有 probe / validator / P-3xx 测试不回归；零新增依赖 |

## 5. 实施与验证记录（2026-12-10）

**代码改动**：

- `integration_probe.py`：`_call_method` 形参名分发；`repair_issues` 增加
  gradient-graph 提示（覆盖 detached / stacked copy）。
- `validator.py`：新增 `_stacked_return_positions`、`_adjoint_grad_risks`、
  `check_adjoint_grad_stacked_input`；`deep_validate_files` 接入。
- `code_agent.py`：`_hard_validate` 将 `adjoint_grad_stacked_input` 列为 critical。
- 新增 `tests/test_p345_probe_binding_and_adjoint_grad.py` 9 例。

| 验证 | 读数 |
|---|---|
| 新增测试 | 9 passed |
| 定向回归（P-345/P-344/validator/repair guardrails/P-303/P-342/P-343/probe 6 组） | 241 passed |
| Tier 0（p344 真实 `models.py`） | `REAL_WARNINGS=2`：L93、L102，stack 均来自 L61 |
| 全量回归 | 5073 passed / 7 failed / 111 skipped；7 = 6 项既有环境失败（Keras×4、Windows shell hook、bash sentinel）+ `test_progress_heartbeat` 的 Windows 临时文件 PermissionError（与本批无关，单跑同样失败） |
| Tier 1（B 站） | 备份 `AutoResearchClaw-main.bak-p345-20261210-033904`；`REAL_STACK_WARNINGS=2`（L93/L102，stack L61）、`BIND_DATASET_FIRST_OK`、`REPAIR_HINT_OK`、`TIER1_OK` |
| Tier 2（`g7-baseline-p345`） | 03:39:10 启动，04:13:15 失败：Phase 2 `methods.py` `ModuleExtractionError: symbols_missing`（2045.7 s / 45.9M tokens）。未进入 validation/probe，P-345 两项修复未被触发 |
| Tier 2 补充（`g7-baseline-p346`） | 05:30:21 Stage 10 成功（2860.9 s，7 gates 全 pass，probe `ok/ok`），未再出现形参误绑定或 autograd 失败；该样本 monitor 使用无参 `fit_calibration(self)`，形参分发未被实际触发 |

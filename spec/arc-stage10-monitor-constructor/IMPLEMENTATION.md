---
id: arc-stage10-monitor-constructor-IMPLEMENTATION
type: design
version: 1.0
status: verified
date: 2026-12-02
depends: [arc-stage10-monitor-constructor-DESIGN]
upstream: arc-stage10-monitor-constructor-DESIGN
---

# 实施：Stage 10 monitor 构造参数契约（P-264）

## 1. 交付

| 文件 | 内容 |
|---|---|
| `researchclaw/pipeline/integration_probe.py` | 新增 `_ConstructorMismatch` 与 `_construct_monitor`；monitor 循环改用签名绑定构造；删除 `_constructor_accepts_config` 与 "(window)" 文案 |
| `tests/test_integration_probe.py` | 新增 2 例：`(config, model, dataset)` 构造成功、构造内部异常保留自身文本；更新 `(window)` 用例断言 |

## 2. 实现要点

- **候选顺序**：`(config, model, ds)` → `(config, ds, model)` → `(config, ds)` → `(config, model)` → `(config,)`，全部经 `signature.bind` 预检。
- **区分错误类型**：全部候选无法 bind 抛 `_ConstructorMismatch`，消息含类名与真实签名；bind 成功后构造内部异常原样上抛，保留自身文本（P-244 H-8）。
- **无签名兜底**：`inspect.signature` 不可用时尝试 `(config, model, ds)` 再 `(config,)`。
- **hook 调度不变**：构造后仍走 P-261 的 `_monitor_inputs` / `_call_hook`。

## 3. 测试

- `python -m pytest tests/test_integration_probe.py tests/test_monitor_input_contract.py tests/test_entry_completeness.py -q` → **39 passed**。

### B 站真实产物复验

下载 b14 的 `stage-10/experiment/*.py`，用新探针在本地运行：

```text
import_modules ok
data:get_dataset ok
dataset_shape ok
train:train_model ok
monitor_inputs:FrechetAdjointStateMonitor ok
monitor:FrechetAdjointStateMonitor fail — AssertionError: score() returned non-finite values
```

即 `__init__(config, model, dataset)` 已能成功构造并进入 `fit_calibration` / `score`；下一失败为 `score()` 非有限值（`-inf` 哨兵），属新的 score 契约问题，不在本批范围。

## 4. 边界

- 未修改生成侧 monitor 基类、构造契约与生成提示。
- 未修改 `fit_calibration`/`score` 调度与 P-261 builder 逻辑。
- 未处理 `score()` 非有限值/`-inf` 哨兵的 test split 语义。
- 未重跑完整 Stage 10-12；合并部署后另行执行。

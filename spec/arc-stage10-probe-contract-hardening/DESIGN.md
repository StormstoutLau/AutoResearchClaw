---
id: arc-stage10-probe-contract-hardening-DESIGN
type: design
version: 1.0
status: verified
date: 2026-12-01
depends: [arc-stage10-probe-contract-hardening-RESEARCH]
upstream: arc-stage10-probe-contract-hardening-RESEARCH
---

# 设计：探针契约边界收口（P-244）

## 1. 决策

| ID | 决策 | 被拒替代 | 理由 |
|---|---|---|---|
| D-1 | 非有限失败（`non-finite`/`nan`/`inf`，且步骤不属于 `data_entry/import_modules/timeout/probe_error`）在 `run_probe` 外层**重试一次**，以第二次结果为准，并在 `raw.retry_of` 记录首次失败 | 改 `PROBE_SCRIPT` 内部重跑；对所有失败重试 | 外层重试不改判定语义；结构失败重试只会重复同一结论。重试使用同一项目代码与种子（探针不注入随机性） |
| D-2 | 新增 `ExperimentConfig.probe_min_samples: int = 64`，解析时 `max(1, _safe_int(...))`；Stage 10 两处 `run_probe` 传入该值 | 固定 64；按 domain 硬编码 | 配置入口最小且可审计；旧 YAML 零破坏 |
| D-3 | 新增 `history` 第三参测试：`train_model` 返回 `(model, history)`，monitor 钩子声明 `(model, dataset, history)` 并断言非空 | 只测 2 参 monitor | 覆盖 `_call_method` 的 `count>=3` 分支 |
| D-4 | 新增坏模块测试：语法错误模块 → `failed_step="import_modules"` 且候选含该文件 | 只测健康导入 | 覆盖 D-9 硬失败路径 |
| D-5 | 构造异常前用 `inspect.signature(cls)` 判定：存在必填 keyword-only 或 >1 个必填位置参 → 非 config 构造，给 `must accept (config), not (window)`；否则保留原始异常类型与消息 | 继续一刀切文案；按异常文本猜测 | 错误归因决定修复提示指向；签名是确定判据 |
| D-6 | `_ProbeConfig` 复制属性时 `vars()` 包 `TypeError` 守卫，失败则只用 REDUCED 属性 | 让子进程崩溃后报 `probe_error` | slotted config 合法；探针不应因复制失败而失去可诊断性 |

## 2. 接口

```python
# researchclaw/pipeline/integration_probe.py
def _is_nonfinite_failure(result: ProbeResult) -> bool: ...
def run_probe(exp_dir, *, timeout_sec=180, min_samples=64) -> ProbeResult: ...
def _run_probe_once(...) -> ProbeResult: ...

# researchclaw/config.py
@dataclass(frozen=True)
class ExperimentConfig:
    probe_min_samples: int = 64
```

## 3. 行为

```text
run_probe
  → _run_probe_once
  → ok? 返回
  → _is_nonfinite_failure?
       否（data_entry/import_modules/timeout/probe_error 或非 NaN 文案）→ 返回
       是 → _run_probe_once 一次
            → raw.retry_of = {failed_step, error}（首次）
            → 以第二次结果为准（仍失败则照常 FAILED）
```

```text
monitor 构造
  → cls(config) 抛 TypeError/AttributeError
  → _constructor_accepts_config(cls)?
       是（(config) 构造内部报错）→ 保留 TypeError/AttributeError 原文
       否（必填 window/第二参数）→ must accept (config), not (window)
```

## 4. 非目标

- 不改变 `ProbeResult` 字段与 `failed_step` 枚举。
- 不重跑 B 站；不实现 R-2/R-3。

## 5. 验收

见 [RESEARCH §6](./RESEARCH.md) A-1..A-7；实现与结果见 [IMPLEMENTATION](./IMPLEMENTATION.md) 与 [CHECKLIST](./CHECKLIST.md)。

---
id: arc-stage10-monitor-inheritance-and-declared-monitors-DESIGN
type: design
version: 1.0
status: verified
date: 2026-12-05
depends: [arc-stage10-monitor-inheritance-and-declared-monitors-RESEARCH]
upstream: arc-stage10-monitor-inheritance-and-declared-monitors-RESEARCH
---

# 设计：monitor 继承识别与声明必检（P-294）

## 1. 决策

| ID | 决策 | 被拒替代 | 理由 |
|---|---|---|---|
| D-294-1 | `_monitor_classes` 以运行时 `getattr` 判定 `fit_calibration`/`fit` 与 `score`，允许继承；本地方法仍排除 stub | 仅解析 AST 类体 | 生成器把 `fit` 放在抽象基类，AST 类体检查会漏掉全部子类 |
| D-294-2 | 新增 `_fit_hook`：优先 `fit_calibration`，回退 `fit` | 只支持 `fit_calibration` | 蓝图伪代码使用 `monitor.fit(...)`，两种命名都需支持 |
| D-294-3 | 新增 `expected_monitors` 参数：Stage 10 从蓝图提取 `*Monitor`（排除 `Base*`）；声明非空但探测为空 → `hard_fail("monitors")` | 维持 skip | monitor 是主题核心，跳过即虚假通过 |

## 2. 接口

```python
# integration_probe.py
def run_probe(..., expected_monitors: list[str] | None = None) -> ProbeResult
def _monitor_classes(project, modules) -> dict[str, type]
def _class_files(project, names) -> list[str]
def _fit_hook(monitor) -> Callable

# stage_impls/_code_generation.py
def _blueprint_monitor_names(blueprint: Any) -> list[str]
```

## 3. 行为

```text
Stage 10
  blueprint_for_symbols = load_blueprint(stage_dir)
  expected = [classes[].name.endswith("Monitor") and not startswith("Base")]
  run_probe(..., expected_monitors=expected)

探针
  modules 导入完成
  monitors = _monitor_classes(...)   # 继承 + fit/fit_calibration
  若为空:
      expected 非空 → 写 failed step "monitors"，files=定义这些类的文件，返回失败
      否则 → 保持 skip（蓝图未声明 monitor）
  否则逐个构造、fit、score 校验
```

## 4. 非目标

- 不基于语义猜测 monitor（只认 `*Monitor` 命名）。
- 不改变探针其它步骤与 v1/v2 判定。

## 5. 验收

见 [CHECKLIST](./CHECKLIST.md)。

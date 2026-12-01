---
id: arc-stage10-integration-probe-DESIGN
type: design
version: 1.0
status: verified
date: 2026-12-01
depends: [arc-stage10-integration-probe-RESEARCH]
upstream: arc-stage10-integration-probe-RESEARCH
---

# 设计：Stage 10 运行时集成门（P-242）

## 1. 决策

| ID | 决策 | 被拒替代 | 理由 |
|---|---|---|---|
| D-1 | 探针位于 `_smoke_modules` 成功之后、入口契约与证据门之前；失败即 Stage 10 FAILED | 只做 warning / 等 Stage 12 | 与 C-1..C-4 对应；越早失败越省时 |
| D-2 | 探针脚本由 ARC 固定生成，写入项目外的临时目录并以子进程执行；`sys.dont_write_bytecode=True` | 进程内 import / LLM 生成 selfcheck | 不污染 pipeline 进程；不写项目；探针可信 |
| D-3 | 数据入口：`get_/load_/make_/build_` + `*dataset`；用 `inspect.signature` 决定传 `config` 还是零参 | 捕获 `TypeError` 回退 | 函数内部 TypeError 会被误判（P-241 L-5） |
| D-4 | Mapping **原样透传**；tuple/list(≥2) 仅按位置映射 `X`/`y_next` | 重建已知键 | 重建键会重演 C-3 |
| D-5 | 监视器：AST 发现同时有 `fit_calibration`/`score` 的类；排除纯 `raise`/`pass` 的抽象类与其他类的基类；只接受 `cls(config)`；`history` 按签名决定是否传第三参 | 接受 `(window)` / 反射猜参 | `(window)` 是本次静默失败来源 |
| D-6 | 硬断言 A-1..A-5：数据集非 None、形状合法、训练可执行、每个 monitor 分数非空/有限/非常数、总耗时 ≤180s | 断言 AUROC 质量 | 质量归 R-3 |
| D-7 | 结果写 `integration_probe.json` 并加入 Stage 10 artifacts | 只写日志 | 失败可回查 |
| D-8 | 失败只做**一轮**修复：取 `result.files` 中第一个在 `files` 里的文件，走 `code_repair`，编译通过后写回并重探针一次 | 无限重试 / 多文件全改 | 与 P-226 stop-loss 一致；避免大范围重写 |
| D-9 | 模块导入失败按硬失败（`import_modules`） | 视为环境 warning | 不可导入的交付模块完全未被验证 |
| D-10 | 无 `llm` 或无候选文件时不做修复，直接失败 | 跳过探针 / 放行 | 宁可 fail loudly |
| D-11 | 训练入口缺失（P-241 D-5 边界）：无 `train_model`/`fit_model`/`train` 时，`train` 失败返回 `training`/`models` 等候选并做一轮修复（要求新增 `train_model(config, ds)`，可委托类式 `Trainer`/模型类）；仍缺失才失败 | 反射构造 `Trainer`/模型（猜参） | 类式训练 API 合法；猜参会重演 C-3，且 `Trainer.train(model, loader)` 无法从数据集直接推出 |

## 2. 接口

```python
# researchclaw/pipeline/integration_probe.py
@dataclass
class ProbeResult:
    ok: bool
    failed_step: str | None
    error: str
    steps: list[dict]
    elapsed_sec: float
    files: list[str]
    raw: dict

def run_probe(exp_dir: Path, *, timeout_sec: int = 180,
              min_samples: int = 64) -> ProbeResult: ...
def write_probe_report(stage_dir: Path, result: ProbeResult) -> Path: ...
```

探针脚本输出单行 JSON：`{ok, failed_step, error, steps, files, elapsed_sec}`；`files` 是修复候选（数据模块 / 训练模块 / 失败 monitor 的定义模块）。
## 3. 行为

```text
smoke ok
  → run_probe(exp_dir, 180s)
  → write integration_probe.json（artifacts 增项）
  → fail? 有 llm 且有候选 → code_repair(第一个候选) → 编译校验 → 写回 → 再 probe
  → 仍 fail → Stage 10 FAILED（error 含 failed_step）
  → ok → 继续入口契约与证据门
```

## 4. 非目标

- 不做 R-2（入口吞异常检测）与 R-3（指标值有效性）。
- 不评价科学正确性、不替代 Stage 11/12。
- 不引入 jaxtyping/beartype（R-6 观察项）。
- 不对一个失败做多轮修复。

## 5. 验收（本批）

| ID | 判据 |
|---|---|
| A-1 | 健康项目 probe `ok=true`，各 monitor 分数 `std>0` |
| A-2 | `get_dataset` 返回 None → `dataset_none` |
| A-3 | 训练抛异常 → `train` |
| A-4 | 监视器只接受 `(window)` → 显式 `must accept (config), not (window)` |
| A-5 | 抽象基类不被探测，只跑叶子类 |
| A-6 | Mapping 数据集原样透传（自定义键仍在） |
| A-7 | 无 monitor 项目 → skipped，`ok=true` |
| A-8 | 探针不写项目目录；总耗时 ≤180s |
| A-9 | 失败/成功都写 `integration_probe.json` |
| A-10 | 超时 → `failed_step=timeout`，不抛异常 |
| A-11 | 无白名单训练入口 → `train` 且 `files` 含 `models.py`/`training.py` 候选，进入一轮修复 |

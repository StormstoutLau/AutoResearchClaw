---
id: arc-stage10-semantic-integrity-DESIGN
type: design
version: 1.1
status: in-review
date: 2026-11-30
depends: [arc-stage10-semantic-integrity-RESEARCH]
upstream: arc-stage10-semantic-integrity-RESEARCH
---

# 设计：R-1 集成探针的判据与误伤边界（P-241）

> **范围**：只裁决 R-1，不实现、不涉及 R-2..R-6。
> **问题**：Stage 10 需要一道"运行时集成门"，证明数据→模型→监视器真的能连起来跑；同时不能把合法的实现风格判死。

## 1. 决策

| ID | 决策 | 被拒替代 | 理由 |
|---|---|---|---|
| D-1 | 探针位于 `_smoke_modules` 之后、`evaluate_stage10_evidence` 之前；失败即 Stage 10 FAILED | 作为 warning / 只在 Stage 12 暴露 | 与 C-1..C-4 对应；等到 Stage 12 已浪费数小时 |
| D-2 | 探针是**确定性脚本**，由 ARC 生成并放进沙箱执行；不调用 LLM | 让模型生成 selfcheck | 探针本身必须可信，且不能增加一次不确定输出 |
| D-3 | 探针直接调用模块，不经过 `main.py` | 只跑入口 | 本次入口 `_try` 吞错；跑入口等于没跑（C-3/C-4） |
| D-4 | 数据入口白名单：`get_dataset` / `load_dataset` / `make_dataset` / `build_dataset`（亦接受 `get_/load_/make_/build_` + `dataset` 前缀组合）；**先试 `fn(config)` 再试 `fn()`**；接受 Mapping 或 tuple(≥2)，Mapping 原样透传 | 只认 `get_dataset` + dict | 生成侧 API 有常见变体；`config=None` 回退可能 import 不存在模块，故 config 优先 |
| D-5 | 模型入口白名单：`train_model` / `fit_model` / `train`；接受 `(config, dataset)` 或 `(dataset,)`；返回 model 或 `(model, history)` | 只认一种签名 | 与 `summarize_modules` 现状对齐，减少误伤 |
| D-6 | 监视器按**能力发现**：任意模块中同时有 `fit_calibration` 与 `score` 的类；**排除方法体纯 `raise`/`pass`/`...` 的抽象基类，且只取叶子类**；只接受 `(config)` 构造 | 接受 `(window)` / 猜参数 | `(window)` 是本次静默失败来源；抽象基类会让健康项目误报 |
| D-7 | 探针用**降规模配置代理**（epochs≤2、samples≤256、seq_len≤16、window≤8），不修改项目文件 | 用原配置跑满 | 控制 180s 预算；代理只覆盖显式存在的属性 |
| D-8 | 硬断言 **5 项**（A-1..A-5，含时间预算）：数据集非 None 且形状合法、训练不抛且产出可调用模型、每个发现的 monitor 产出有限且非常数分数、总耗时 ≤180s | 断言 AUROC/指标质量 | 质量归 R-3；探针只证"能连起来" |
| D-9 | 失败后**只做一轮**探针驱动修复（traceback + 形状信息作为 issues），修复后再探针一次；修复目标以 **affected-files 白名单**强制（数据/模型/监视器文件，禁止 `main.py`） | 无限重试 / 不修复 | 与 P-226 stop-loss 一致；文字约束不足以防绕过 |
| D-10 | 探针结果写 `integration_probe.json` 并计入 artifacts | 只写日志 | 失败可回查；与 `codegen_evidence.json` 同级 |
| D-11 | 没有 monitor 类时跳过 monitor 断言（warning） | 判失败 | 简单实验可以只有 data+train；但 data/train 仍必须成立 |
| D-12 | 没有**任何**数据入口 → 先一轮 fail-with-repair（提示白名单/返回 Mapping）；仍缺失才结构失败 | 直接硬失败 / 降级 warning | 类式数据管线合法；直接判死会误伤 |

## 2. 探针契约

```text
加载：sys.path.insert(0, exp_dir)，按 AST 扫描 *.py 的顶层名字
数据：fn = 首个命中白名单的函数；先 fn(config)，失败再 fn()
      Mapping：原样透传（不合成、不重命名任何键）
      tuple(≥2)：按位置映射 X=t[0]、y_next=t[1]；不补 mask
训练：fn = 首个命中白名单的 (config, ds) / (ds,)
      model = fn(...)；若返回 tuple，取第一个
监控：classes = 同时有 fit_calibration/score、方法体非纯 raise/pass/... 的叶子类
      m = cls(probe_config)；m.fit_calibration(model, ds)；s = m.score(model, ds)
```

### 2.1 断言（全部硬性）

| ID | 断言 | 判据 |
|---|---|---|
| A-1 | 数据集存在 | `ds is not None`；Mapping 或 tuple(≥2) 可读取 |
| A-2 | 数据形状合法 | `X.ndim==2`、`T≥min_samples`（默认 64，域可配）、`D≥1`、全 finite；`len(y_next)==T`；cal/test mask 各 ≥1 True（tuple 数据集无 mask → 见 §3） |
| A-3 | 训练可执行 | 不抛异常；返回对象有 `forward`（或 tuple 首元素有） |
| A-4 | 监视器可打分 | 每个叶子类：构造/fit/score 不抛；`len(s)>0`、全 finite、`std(s)>0` |
| A-5 | 时间预算 | 单步 ≤60s，总计 ≤180s |

### 2.2 明确不判（交给 R-3 或人类）

- 指标数值是否 >0.5、是否显著、是否优于基线；
- 训练是否收敛、损失曲线；
- 消融类之间是否真有差异；
- 代码风格、复杂度、命名。

## 3. 误伤边界

| 情形 | 判定 | 理由 |
|---|---|---|
| `get_dataset` 返回 tuple | **接受**（位置映射，不补 mask） | 常见 API，不构成缺陷 |
| tuple 数据集 + 存在 monitor | **fail-with-repair**（要求返回 Mapping + masks） | monitor 契约需要 mask；探针不得合成键 |
| 类式数据管线（无白名单函数） | **先修复提示**（见 D-12） | 合法写法；不直接判死 |
| 抽象基类（`fit/score` 方法体仅 raise） | **跳过** | 不是可实例化的监视器 |
| `train_model` 返回 `(model, history)` | **接受** | P-235 起既有约定 |
| 模块名不是 `data.py`/`models.py` | **接受**（全目录 AST 扫描） | 拆分后文件名可变 |
| 没有 monitor 类 | **跳过** A-4（warning） | 简单实验合法 |
| monitor 构造需要 `(window)` | **拒绝** | 本次静默失败来源；应改生成侧 |
| 数据 `T<64` 或 mask 为空 | **拒绝** | 合成数据规模可控，属真实缺陷 |
| score 为常数（`std==0`） | **拒绝** | 数据含注入 shift，常数=无区分度 |
| 训练出现 NaN（一次） | **重试一次**（同 seed） | 随机性容忍 |
| 训练 NaN（两次） | **拒绝** | 真实数值缺陷 |
| 探针超时 | **拒绝**，标 `timeout` | 无法证明可运行；修复提示只允许缩小 probe 配置 |
| 指标为 0/nan | **不归 R-1** | R-3 的指标有效性门 |

**边界声明**：R-1 宁可漏判"指标质量"，也不误杀合法 API 变体；它只对"数据/模型/监视器是否能连起来"做硬判。

## 4. 失败处理

```text
probe fail
  → 写 integration_probe.json（step / exc_type / exc_msg / shapes / stats / elapsed）
  → 把 traceback 前 20 行 + 形状摘要作为 issues，走一次现有 targeted repair
  → 重新 probe
  → 仍 fail → Stage 10 FAILED（error 含首个失败 step）
```

- 修复轮不计入 `hard_validation_max_repairs`，单独 1 轮，避免与符号修复互相挤占。
- 修复目标以 **affected-files 白名单**强制：数据/模型/监视器文件；`main.py` 与评测入口不在白名单内（探针不经过 main，改它无效）。

## 5. 与 R-2/R-3 的分工

| 门 | 回答的问题 | 不能替代 |
|---|---|---|
| R-1 | 模块能连起来跑吗？ | 入口是否诚实（R-2）、指标是否有效（R-3） |
| R-2 | 入口有没有吞异常/反射回退？ | 模块本身是否可跑（R-1） |
| R-3 | 指标值是否 finite/非退化？ | 指标为何为 0（R-1 的 traceback） |

三者串联：R-1 通过 → R-2 检查入口 → R-3 校验输出。任一失败都不得 `done`。

## 6. 验收（实现批次）

| ID | 判据 |
|---|---|
| A-1 | 用本次 `stage-10` 产物重放，probe 必须失败并指向 `dataset is None`（C-1），而不是先报 matmul |
| A-2 | 给 `data.py` 补 return 后重放，probe 前进到 matmul 错误（C-2），说明断言顺序正确 |
| A-3 | 再修 matmul 后，probe 通过且 monitor 分数 `std>0` |
| A-4 | 无 monitor 项目：probe 通过（warning），不误杀 |
| A-5 | monitor 构造 `(window)`：probe 失败并给出契约提示，不静默 |
| A-6 | 探针总耗时 ≤180s，且不写项目目录 |
| A-7 | 带 `BaseMonitor`（方法体纯 raise）的项目：探针跳过基类，不报 `NotImplementedError` |
| A-8 | Mapping 数据集：探针透传同一对象，monitor 能读到 `vol_proxy` 等原键（不新建键） |

### 6.1 重放证据（2026-12-01，A-1/A-2）

| 用例 | 工程 | 结果 |
|---|---|---|
| A-1 | `stage-10` 原样 | `failed_step=dataset_none`，`AssertionError: dataset is None`，**未进入 train** |
| A-2 | 给 `get_dataset` 补最小 return（X / y_next / vol_proxy / 掩码 / cp） | `data:get_dataset` 与 `dataset_shape` 通过；`train` 报 `ValueError: matmul ... (size 1 is different from 16)`（`models.py:139`） |
| A-3 | 在 A-2 上修 readout（`W[:, None]`、`b[0]`）与 GMM `log_det` 轴 | probe `ok=true`；5 个 monitor 全过，`std` = 25.8 / 3.43 / 0.84 / 0.080 / 1.6e7；总耗时 0.097s |

结论：断言顺序与因果链一致（C-1 → C-2）；原始结果见 `probes/a1.json`、`probes/a2.json`、`probes/a3.json`，重放工具为 [run_probe.py](../../tools/probes_p241/run_probe.py)，A-3 补丁为 [patch_a3.py](../../tools/probes_p241/patch_a3.py)。

重放暴露的实现注意：

- `_train` / `_call_dataset` 用捕获 `TypeError` 做签名回退，会把函数**内部**的 TypeError 误判为参数不匹配；正式实现须先用 `inspect.signature` 判定参数个数。
- A-2 的补丁只是"最小可运行 return"，不代表正确算法，仅用于验证探针顺序。
- A-3 实际需要**三处**修复（readout `W` 维度、`b` 索引、GMM `log_det` 轴），"单点 matmul"是低估；修复后 `train_model` 才可跑。
- 训练返回的 `(model, history)` 必须把 `history` 透传给 monitor；否则 `ControlAdjustedFrechetMonitor` 在 `history.get(...)` 处失败。
- `HierarchicalTauFrechetMonitor` 分数 `max≈4.1e7`、`std≈1.6e7`：探针只判 finite/非常数，抓不到尺度异常。实现建议加**软告警**（`max/median > 1e6`），不作硬失败，避免误伤。

### 6.2 剩余验收（A-4..A-8，2026-12-01）

| 用例 | 工程 | 结果 |
|---|---|---|
| A-4 | `fixtures/no_monitors` | `ok=true`；`monitors` 步骤 `skipped=no monitor classes`；0.035s |
| A-5 | `fixtures/window_monitor` | `failed_step=monitor:WindowMonitor`，错误含 `must accept (config), not (window)` |
| A-6 | `fixtures/no_monitors` + [check_no_writes.py](../../tools/probes_p241/check_no_writes.py) | `added=[]`、`removed=[]`，0.034s ≤180s |
| A-7 | `fixtures/base_marker` | 仅执行 `monitor:MarkerMonitor`；`BaseMonitor` 未被探测、无 `NotImplementedError` |
| A-8 | `fixtures/base_marker` | Marker 断言 `custom_key == 42` 与 `vol_proxy` 存在均通过，证明 Mapping 原样透传 |

原始结果：`probes/a4.json`、`a5.json`、`a6.json`、`a78.json`；fixtures 见 [fixtures/](../../tools/probes_p241/fixtures/)。

A-5 还暴露一个探针自身的边界：`(window)` 构造失败必须是**显式契约错误**，不能只留下原始 `int() argument ...`；`run_probe.py` 已把 `TypeError`/`AttributeError` 包装为 `must accept (config), not (window)`。

## 7. 非目标

- 不做 R-2（入口反吞异常）与 R-3（指标有效性）的判据。
- 不评价科学正确性、不替代 Stage 11/12。
- 不默认引入 jaxtyping/beartype（R-6 观察项）。

## 8. 修订记录（v1.1，2026-12-01）

异构复审提出 3 项 Major 与 5 项 Minor，本版处置：

| 项 | 处置 |
|---|---|
| Mj-1 抽象基类误报 | D-6 / §2：排除纯 `raise`/`pass` 的抽象类，只取叶子类 |
| Mj-2 合成键重演 C-3 | §2 / §3：Mapping 原样透传；tuple 只做位置映射、不补 mask |
| Mj-3 类式管线误伤 | D-12 / §3：先一轮 fail-with-repair，仍缺失才结构失败 |
| Mn-3 `T≥64` 属时序假设 | A-2 改为可配置 `min_samples`（默认 64） |
| Mn-4 修复范围仅文字约束 | D-9 / §4：affected-files 白名单强制 |
| Mn-5 ledger 截断首轮问题 | 记入 R-1 实现待办（`issues_count` 字段） |
| O-3 断言计数不一致 | D-8 改为 5 项（A-1..A-5） |
| O-4 零参回退可能炸出假错误 | D-4 明确 `fn(config)` 先于 `fn()` |

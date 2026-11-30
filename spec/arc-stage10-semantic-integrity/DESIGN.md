---
id: arc-stage10-semantic-integrity-DESIGN
type: design
version: 1.0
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
| D-4 | 数据入口白名单：`get_dataset` / `load_dataset` / `make_dataset` / `build_dataset`；接受 Mapping 或 tuple(≥2) 并归一化 | 只认 `get_dataset` + dict | 生成侧 API 有常见变体；归一化成本低 |
| D-5 | 模型入口白名单：`train_model` / `fit_model` / `train`；接受 `(config, dataset)` 或 `(dataset,)`；返回 model 或 `(model, history)` | 只认一种签名 | 与 `summarize_modules` 现状对齐，减少误伤 |
| D-6 | 监视器按**能力发现**：任意模块中同时有 `fit_calibration` 与 `score` 的类；只接受 `(config)` 构造 | 接受 `(window)` / 猜参数 | `(window)` 正是本次静默失败来源；兼容 shim 会把缺陷藏起来 |
| D-7 | 探针用**降规模配置代理**（epochs≤2、samples≤256、seq_len≤16、window≤8），不修改项目文件 | 用原配置跑满 | 控制 180s 预算；代理只覆盖显式存在的属性 |
| D-8 | 硬断言只有 4 条：数据集非 None 且形状合法、训练不抛且产出可调用模型、每个发现的 monitor 产出有限且非常数分数、总耗时 ≤180s | 断言 AUROC/指标质量 | 质量归 R-3；探针只证"能连起来" |
| D-9 | 失败后**只做一轮**探针驱动修复（traceback + 形状信息作为 issues），修复后再探针一次 | 无限重试 / 不修复 | 与 P-226 stop-loss 一致；一轮足够区分"可修"与"结构性错误" |
| D-10 | 探针结果写 `integration_probe.json` 并计入 artifacts | 只写日志 | 失败可回查；与 `codegen_evidence.json` 同级 |
| D-11 | 没有 monitor 类时跳过 monitor 断言（warning） | 判失败 | 简单实验可以只有 data+train；但 data/train 仍必须成立 |
| D-12 | 没有**任何**数据入口 → 硬失败 | 降级为 warning | 无法证明数据路径；本次 C-1 正是这一类 |

## 2. 探针契约

```text
加载：sys.path.insert(0, exp_dir)，按 AST 扫描 *.py 的顶层名字
数据：fn = 首个命中白名单的零参/一参函数；ds = fn() 或 fn(config)
      ds 归一化为 {"X","y_next","cal_mask","test_mask",...}
训练：fn = 首个命中白名单的 (config, ds) / (ds,)
      model = fn(...)；若返回 tuple，取第一个
监控：classes = 同时有 fit_calibration/score 的类（非可选文件）
      m = cls(probe_config)；m.fit_calibration(model, ds)；s = m.score(model, ds)
```

### 2.1 断言（全部硬性）

| ID | 断言 | 判据 |
|---|---|---|
| A-1 | 数据集存在 | `ds is not None`；Mapping 或 tuple(≥2) 可归一化 |
| A-2 | 数据形状合法 | `X.ndim==2`、`T≥64`、`D≥1`、全 finite；`len(y_next)==T`；cal/test mask 各 ≥1 True |
| A-3 | 训练可执行 | 不抛异常；返回对象有 `forward`（或 tuple 首元素有） |
| A-4 | 监视器可打分 | 每个类：构造/fit/score 不抛；`len(s)>0`、全 finite、`std(s)>0` |
| A-5 | 时间预算 | 单步 ≤60s，总计 ≤180s |

### 2.2 明确不判（交给 R-3 或人类）

- 指标数值是否 >0.5、是否显著、是否优于基线；
- 训练是否收敛、损失曲线；
- 消融类之间是否真有差异；
- 代码风格、复杂度、命名。

## 3. 误伤边界

| 情形 | 判定 | 理由 |
|---|---|---|
| `get_dataset` 返回 tuple | **接受**（归一化） | 常见 API，不构成缺陷 |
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
- 修复只允许改数据/模型/监视器文件；不得改 `main.py` 来绕过（探针不经过 main）。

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

## 7. 非目标

- 不做 R-2（入口反吞异常）与 R-3（指标有效性）的判据。
- 不评价科学正确性、不替代 Stage 11/12。
- 不默认引入 jaxtyping/beartype（R-6 观察项）。

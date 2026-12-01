---
id: arc-stage10-semantic-integrity-RESEARCH
type: design
version: 1.1
status: in-review
date: 2026-11-30
depends: [arc-stage10-context-limits-compaction-IMPLEMENTATION]
upstream: arc-stage10-context-limits-compaction-DESIGN
---

# 调研：Stage 10 产物的语义完整性与集成契约（P-241）

> **本批只做 step1 调研**：落档实跑结果、拆因果链、检索社区证据、给出候选修复 R-1..R-6。不写代码、不改门禁。
> **上游**：P-240 让 Stage 10 在 B 站跑通（[IMPLEMENTATION](../arc-stage10-context-limits-compaction/IMPLEMENTATION.md) §5），但产物指标为 0；本批解释"为什么跑通却是死的"。

## 1. 结果落档（2026-11-30，B 站 `g7-baseline`）

### 1.1 运行事实

| 项 | 读数 |
|---|---|
| 命令 | `run --from-stage CODE_GENERATION --to-stage CODE_GENERATION` |
| 窗口 / 时长 | 21:38 → 23:11，**5,575.8s** |
| 阶段状态 | `status=done`、`decision=proceed`、4 项产物 |
| 证据门 | `codegen_evidence.json` = `{"ok": true, "failures": []}` |
| 校验报告 | `PASSED after 2 total repair(s)` |
| 实际指标 | `primary_metric: 0.000000` |
| 直接运行 | `python main.py` 退出码 0，stdout 只有上述两行 |

### 1.2 产物规模（蓝图 7 文件）

| 文件 | 实际行数（`wc -l`） | 蓝图估算 | 备注 |
|---|---|---|---|
| config.py | 73 | 80 | `Config` 仅属性容器 |
| data.py | 340 | 230 | **`get_dataset` 无 return** |
| models.py | 351 | 250 | readout 维度错误 |
| monitors.py | 340 | 360 | GMM + KL 实现 |
| monitors_adjoint.py | 332 | 380 | Fréchet + Hutchinson |
| evaluate.py | 185 | 180 | AUROC/F1/延迟/误报 |
| main.py | 114 | 280 | 被入口重生成缩成驱动器 |
| 合计 | **1,735** | 1,760 | 单文件均 ≤400 行 |

### 1.3 调用与成本（`llm_calls.jsonl`）

| 输出档 | 调用 | 截断 | 耗时 | 平均输出 |
|---|---|---|---|---|
| 4,096 | 3 | **3** | 3.3 min | 4,096 |
| 8,192 | 11 | 4 | 16.9 min | 5,960 |
| 16,384 | 5 | **4** | 18.4 min | 16,034 |
| 32,768 | 7 | 2 | 36.8 min | 25,717 |
| 65,536 | 3 | 0 | 17.0 min | 25,373 |

合计 31 次调用（另含 200×1、1,024×1 的 preflight/辅助调用）、**13 次截断**、LLM 时间 **92.6 分钟**（占总时长 99%）；蓝图 8k/32k 均截断，65k 成功（40,751 字符 / 7 文件）。

### 1.4 修复与台账

- `attempt_summary.json`：硬校验问题数 **46 → 12 → 2**，随后 `monitors.py` 触发 stop-loss。
- `repair_trace.jsonl`：`agent_repair attempt 1 merged data.py`；`repair_rejected data.py: truncated`；`repair_accepted data.py`；最终 `project_repair merged data.py`。
- `code_agent_log.json`：`Exec-fix iter 1: code runs OK`、`score=1.00`、`Review round 1: could not parse JSON`。

## 2. 因果链

```text
7 文件蓝图
  → 模块逐个生成（8k，全部成功，无截断）
  → 硬校验 46 条 critical（未绑定变量）
  → 修复轮：16k 截断 → 32k 合并；data.py 被重写为无 return 的版本
  → stop-loss（monitors.py 符号丢失 ×2）
  → exec-fix 跑 main.py：所有异常被 _try 吞掉 → "code runs OK"
  → 入口重生成：attempt 1 撞 filename 围栏 → attempt 2 成功（65k）
  → main 打印 primary_metric: 0.000000
  → 证据门只校验指标名 → ok=true → 阶段 done
```

### C-1 模块语义截断：`get_dataset` 没有 return

`experiment/data.py` 最后一行是：

```python
    X_shift, vol_shift, cp, drift_label = inject_regime_shifts(
        X, vol_proxy=vol_proxy, config=config, seed=..., cp=cp,
    )
```

函数体到此结束，**没有 return**。`py_compile`、`ast.parse`、符号门全部通过，调用返回 `None`。这是"语法正确、语义截断"的典型样本。

### C-2 模型前向维度错误：readout 乘法写错

`experiment/models.py:139`：

```python
z = hidden[:, 1:, :]                                   # [B, T-1, H]
pred = _matmul(z, readout_params["W"][None, :]) + ...  # [1, H] —— K=1，与 H 不符
```

实测报 `ValueError: matmul: Input operand 1 has a mismatch ... (size 1 is different from 16)`。该错误在 22:27 被 exec-fix "修复"过，但根本没有进入真实调用路径（见 C-3）。

### C-3 入口是反射式驱动器，吞掉全部契约错误

`experiment/main.py` 定义了 15 个函数，核心是 `_try(fn, argsets)`：按多个候选签名逐个调用，全部失败返回 `None`。由此：

- `_data()` 找 `X_train/train_X/X` 键，而模块约定的是 `{"X", "y_next", "cal_mask", ...}` 字典；
- `models.train_model(conf, Xtr, ytr)` 传的是数组，真实签名是 `(config, dataset)`；
- `monitors.HiddenStateTauKLMonitor(window)` 被传整数，真实签名是 `(config)`；
- `evaluate.aggregate_results([(res,)])` 只传 1 个参数，真实签名是 `(records, config)`。

每个错误都被吞掉，最终 `roc_auc` 全 `nan`，回退成"分数均值" 0.0。

### C-4 exec-fix 的"通过"是假绿

exec-fix 只执行 `main.py` 并看退出码/stdout。由于 C-3 的吞异常设计，`main.py` 永远退出 0 并打印指标行，所以 `Exec-fix iter 1: code runs OK` 无法证明任何模块可运行。

### C-5 证据门只校验指标名，不校验指标值

[codegen_evidence.py](../../researchclaw/pipeline/codegen_evidence.py) 的 `check_metric_consistency` 只比较 `METRIC_DEF` 名称与蓝图声明；`0.000000` 与 `nan` 同样合法。入口契约 [entrypoint_contract.py](../../researchclaw/pipeline/entrypoint_contract.py) 也只要求 `__main__` 守卫与 `METRIC_DEF` 文本存在。

### C-6 修复轮仍在"整文件重写"上撞输出墙

16,384 档 5 次里 4 次截断（平均输出 16,034）；32,768 档 2/7 截断。P-236 的块编辑只对 ≥400 行文件生效，本次被改坏的 `data.py`（341 行）仍走整文件重写，于是"截断 → 丢 return → 符号丢失被拒 → 保留坏文件"。

## 3. 社区调研

### 3.1 执行反馈与自调试

| # | 来源 | 结论 | 对 ARC 的含义 |
|---|---|---|---|
| S-1 | [Self-Debugging (2023)](https://arxiv.org/abs/2304.05128) | 让模型看执行结果并解释代码，可在无人工反馈下定位错误 | exec-fix 必须有"真实执行结果"，不能是吞异常后的 0 退出码 |
| S-2 | [Revisit Self-Debugging with Self-Generated Tests (2025)](https://arxiv.org/abs/2501.12793) | 自生成测试 + 执行反馈显著优于只跑示例 | 探针应生成/执行最小集成用例，而不是只跑入口 |
| S-3 | [AgentForge (2026)](https://arxiv.org/abs/2604.13120) | Tester 生成 pytest 用例，Debugger 消费失败信息 | 可把"契约探针"做成生成阶段的一部分 |
| S-4 | [ORACLE-SWE (2026)](https://arxiv.org/abs/2604.07789) | **高质量复现测试是最有影响力的信号**；无栈回溯时代码图收益有限 | 与其加更多静态分析，不如保证"能复现地跑一次真实路径" |
| S-5 | [SWE-agent (NeurIPS 2024)](https://arxiv.org/abs/2405.15793) | ACI 的核心能力之一是执行测试与程序 | ARC 已有沙箱，缺的是"跑对入口" |
| S-6 | [aider lint/test](https://aider.chat/docs/usage/lint-test.html) | 每次编辑后自动 lint/test，失败则修复，通常 1–2 轮 | 与 P-236 的修复循环同构；关键是测试命令必须覆盖真实调用 |

### 3.2 运行时契约与形状校验

| # | 来源 | 结论 | 对 ARC 的含义 |
|---|---|---|---|
| S-7 | [jaxtyping](https://github.com/google/jaxtyping) | 用注解在运行时校验 NumPy/PyTorch 数组的 shape/dtype | 可直接拦住 C-2 这类 `[B,T,H] × [1,H]` 错误 |
| S-8 | [beartype validators](https://beartype.readthedocs.io/en/latest/api_vale/) | `Annotated[np.ndarray, Is[...]]` 做运行期形状/性质校验 | 比 jaxtyping 更轻，可只给关键函数加 |
| S-9 | [PEP 589 TypedDict](https://peps.python.org/pep-0589/) + [Pydantic](https://docs.pydantic.dev/latest/why/) | 用类型化字典/模型声明 `dataset` 的键与类型，运行期可校验 | 可把 `{"X","y_next","cal_mask"}` 变成显式契约 |
| S-10 | [numguard-ci](https://pypi.org/project/numguard-ci/) | 专测退化形状/全零/单样本/NaN 等边界 | 与"非退化指标"检查同向 |

### 3.3 静默失败与退化指标

| # | 来源 | 结论 | 对 ARC 的含义 |
|---|---|---|---|
| S-11 | [Silent Killers（AST 分析 1,500 份响应，2026）](https://www.theorydelta.com/findings/agentic-error-suppression/) | 宽泛 catch 静默吞错率最高 **87%**，五种模式：裸 catch、哨兵返回、NaN 填充、零填充、记日志后吞掉 | C-3 的 `_try` 是同一族模式；应做 AST 级禁入 |
| S-12 | [Tools Fail (2024)](https://arxiv.org/abs/2406.19228) | 工具返回错误结果但不报错时，GPT-3.5 准确率从 98.7% 掉到 22.7% | 吞异常不是"稳健"，是切断反馈 |
| S-13 | [Judge Agent (2026)](https://arxiv.org/abs/2603.25780) | 加一组检查后，AI 生成科学仿真代码的静默失败从 **42% 降到 1.5%** | 检查清单式门禁对科学代码有效 |
| S-14 | [WARP: Creating Scientific Tests](https://broadinstitute.github.io/warp/docs/About_WARP/CreatingScientificTests) | 退化情形（单类、NaN、空输出）必须显式失败；形状/存在性回归要 fail loudly | 指标为 0/nan/常数时应直接判失败 |
| S-15 | [failroute](https://pypi.org/project/failroute/)、[eslint-plugin-ai-guard](https://github.com/YashJadhav21/eslint-plugin-ai-guard) | 已有静态规则检测 `except: pass` 与"失败转成功"反模式 | R-2 可复用其判据，无需自研分类器 |
| S-16 | [CodeRabbit 报告（470 PR）](https://www.coderabbit.ai/ja/blog/state-of-ai-vs-human-code-generation-report) | AI 代码问题数为人类 1.7×，逻辑/正确性 +75%，错误处理缺失约 2× | 与本次现象一致，属系统性问题而非偶发 |

## 4. 候选修复方案（供 step2 设计裁决，不在本批实现）

| ID | 针对 | 做法 | 成本 | 风险 | 验收 |
|---|---|---|---|---|---|
| R-1 | C-1/C-3 | **集成探针**：证据门前执行 `probe`，依次调用 `get_dataset()`（非 None）、`train_model(config, ds)`（不抛）、每个监视器 `fit/score`（有限分数） | 中 | 探针与真实 API 耦合；需约定入口 | 探针失败 → Stage 10 失败 |
| R-2 | C-3 | **入口反吞异常**：AST 禁止 `main.py` 出现裸 `except: pass`、空 catch、`_try` 式多签名回退；要求直接调用模块 | 低 | 误伤合理的兼容 shim | 规则命中即拒收 |
| R-3 | C-5 | **指标有效性**：从沙箱 stdout 解析指标，要求 finite、非零、非常数；AUROC 类需偏离 0.5 | 低 | 阈值选择（0.5 vs 0.0） | 0.000000 → fail |
| R-4 | C-3/C-4 | **签名感知入口**：`summarize_modules` 输出函数签名与返回键，prompt 要求逐签名调用 | 低 | 提示词变长 | 生成的 main 不再需要猜签名 |
| R-5 | C-1/C-6 | **修复语义不变量**：重写后 AST 检查 return 保留、定义数不降、函数体长度比 ≥ 阈值；违反拒收 | 中 | 合法重构可能被误拒 | 无 return 的 data.py 被拒 |
| R-6 | C-2 | **形状/类型契约**（可选）：关键函数加 jaxtyping/beartype 注解，或在探针里断言 shape | 高 | 依赖与生成复杂度 | matmul 维度错在生成期暴露 |

建议顺序：**R-1 + R-2 + R-3** 先堵住"假绿"，**R-4 + R-5** 降低重跑成本，**R-6** 观察后再定。

## 5. 与既有机制的关系

- 不替代 P-236 块编辑、P-238 拆分、P-240 限额/阶梯；R-5 只补"语义不变量"。
- 不替代真实实验评估（Stage 11/12）；R-1 只证明"模块能连起来跑"，不证明科学结论。
- R-2 的判据可复用 S-15 的静态规则，不新增语言/服务依赖。

## 6. 未决问题

| # | 问题 | 影响 |
|---|---|---|
| Q-1 | 探针如何知道模块 API（生成期没有统一接口） | 决定 R-1 是"模板化 selfcheck"还是"通用反射探针" |
| Q-2 | 非退化阈值如何按指标类型配置（AUROC 0.5、loss 下界、相关系数） | 决定 R-3 的判定参数 |
| Q-3 | 反射式兼容 shim 的合法边界（是否允许一层适配） | 决定 R-2 的误伤率 |
| Q-4 | 探针运行成本（训练 60 epoch 是否可接受） | 决定 R-1 是否用"小配置 + 短 epoch" |

## 7. 非目标

- 本批不写代码、不改门禁、不重跑 Stage 10。
- 不把"指标非零"当作科学正确性证明。
- 不引入新的运行时依赖（jaxtyping/beartype 仅在 R-6 评估）。

## 8. 异构复审记录（2026-12-01）

独立复审（换模型、重新取证）确认因果链与遥测可复现，同时发现 3 项 Major 与 5 项 Minor，已在本文件 v1.1 与 [DESIGN v1.1](./DESIGN.md) 修订：

| 级别 | 项 | 处置 |
|---|---|---|
| Major | Mj-1 监视器发现会命中抽象基类（`BaseMonitor.fit_calibration/score` 方法体仅 `raise NotImplementedError`） | D-6：排除方法体纯 `raise`/`pass`/`...` 的抽象类，只取叶子类 |
| Major | Mj-2 归一化若合成 dataset 键，会重演 C-3 | §2：Mapping 原样透传、不合成键；tuple 只做位置映射 |
| Major | Mj-3 无白名单数据入口直接硬失败会误杀类式管线 | D-12：先 fail-with-repair 一轮，仍缺失才结构失败 |
| Minor | 行数口径混用（`splitlines` vs `wc -l`） | §1.2 统一为 `wc -l` |
| Minor | §1.3 漏 4,096 档，表内合计与正文不符 | §1.3 补行并加脚注 |
| Minor | `T≥64` 是时序假设，表格类实验会误伤 | A-2 改为可配置 `min_samples` |
| Minor | "修复不得改 `main.py`"仅是文字约束 | D-9 改为 affected-files 白名单强制 |
| Minor | 台账 `MAX_ISSUES=12` 截断首轮 46 条问题 | 记入 R-1 实现待办（加 `issues_count`） |

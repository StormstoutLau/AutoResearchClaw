# P-237 A/B 基线：整文件+续写 / 整文件+提预算 / 骨架+逐函数填充

> 证据文档（非 DC 契约文档）。机器可读报告：[ab-baseline.json](./ab-baseline.json)；实验脚本：`tools/ab_p237/run_ab.py`。
> 结论进入 [DESIGN.md](./DESIGN.md) §1；调研背景见 [RESEARCH.md](./RESEARCH.md) §4。

## 1. 目的与判据

RESEARCH §4 要求先做 A/B，再决定是否采用「文件级骨架 + 逐函数填充」。本基线回答三个问题：

1. 三种生成路径在**同一契约**下能否产出可运行模块；
2. 在固定输出预算下，截断是否发生、由哪种手段修复；
3. 调用次数、输入/输出 token、耗时的量级差异。

判据（三臂完全相同）：`ast.parse` 通过 → 契约类/方法/函数齐全（允许模块内继承） → 签名漂移为 0 → 进程内冒烟（create/update/summary/reset/aggregate/parse_metrics/format_table/should_warn + 8 个监视器构造）通过。

## 2. 方法与契约

- **契约**：`monitors.py`，纯标准库、9 个类（`BaseMonitor` + 8 个信号子类）、5 个函数；每个子类需提供 `advise`/`summary_extra`；空历史 summary 返回零值；布尔值不参与聚合。整文件约 380–400 行。
- **三臂**：
  - `whole_cont`：首轮 4096 tokens，`finish_reason=length` 时用「已输出尾部 + 继续」续写，最多 3 次，按原文拼接（对应 P-235 C-4）。
  - `whole32`：首轮 4096 tokens，截断后**同一 prompt** 以 32768 重试一次（对应 B-34 M1-b 的提预算；首轮刻意低于生产 8192，以在当前契约规模上强制进入截断区间）。
  - `skeleton`：8192 tokens 出骨架（`BaseMonitor` 完整，其余 `raise NotImplementedError`）→ 每个 stub 单元 1536 tokens 填充 → AST 按行号倒序替换 → 校验。
- **模型**：`deepseek/deepseek-chat-v3.1`（OpenRouter），`temperature=0.2`，`reps=1`。`openai/gpt-4o-mini` 在该端点返回 403「not available in your region」，不可用。
- **离线机制校验**：`ScriptedClient` 以字符上限模拟 token 预算，whole 文件另加 500 行无副作用注释以超过首轮上限；用于验证截断/续写/拼装/校验链路，不代表模型能力。

## 3. 离线机制结果（42k 字符合成模块）

| arm | calls | truncations | completion tokens | chars | ast | 契约 | 冒烟 |
|---|---|---|---|---|---|---|---|
| whole_cont | 3 | 2 | 19,176 | 41,953 | ✓ | ✓ | ✓ |
| whole32 | 2 | 1 | 20,976 | 41,953 | ✓ | ✓ | ✓ |
| skeleton | 38 | 0 | 2,068 | 7,661 | ✓ | ✓ | ✓ |

读法：预算受限时整文件路径会截断，续写（3 calls）与提预算（2 calls）都能修复；骨架路径无截断，但把一次生成拆成 38 次调用。离线不产生输入 token 读数。

## 4. 真实模型结果

### 4.1 官方报告（`ab-baseline.json`，run 4）

| arm | calls | truncations | prompt tokens | completion tokens | wall_s | chars | 结果 |
|---|---|---|---|---|---|---|---|
| whole_cont | 1 | 0 | 600 | 1,747 | 38.7 | 7,405 | 通过 |
| whole32 | 1 | 0 | 600 | 2,089 | 60.4 | 8,874 | 冒烟失败：模型 `format_table` 对字符串做 `:.6f` |
| skeleton | 1 | 0 | 648 | 1,758 | 45.7 | 8,834 | 语法失败：骨架自身在第 209 行出现损坏字符（`极summary`），无法解析 |

### 4.2 三次独立运行汇总

| arm | 通过/运行 | 典型读数 | 失败原因 |
|---|---|---|---|
| whole_cont | 3/3 | 1 call，1.7–2.5k completion tokens，39–61 s | — |
| whole32 | 2/3 | 1 call，1.9–2.1k completion tokens，44–60 s | run 4：生成的 `format_table` 运行时 `ValueError`（模型缺陷） |
| skeleton | 0/2（协议有效运行） | 19 calls，24.8k prompt tokens，1.8k completion tokens，81 s | run 3：11/18 单元填充失败（返回签名、`pass`、错缩进）；run 4：骨架自身第 209 行损坏（`极summary`），语法失败 |

run 2 的骨架臂因 harness 缺陷（`extract_code` 首行缩进被 `strip()` 破坏）中止，已修复，不计入模型对照；同轮两个整文件臂均通过。

## 5. 失败模式（均为模型侧，非 harness 判定错误）

1. **格式串误用**：`max(width, len(f"{value:.6f}"))` 对 `str` 取值，冒烟报 `Unknown format code 'f'`。
2. **骨架自身损坏**：`skeleton` 首轮在第 209 行把 `def` 写成 `极summary`，整份骨架无法解析，后续填充无法开始。
3. **单元填充退化**：返回 `pass`、返回完整方法签名、body 首行与其余行缩进不一致。
4. **无截断**：三次运行的 4096 首轮均未触发 `finish_reason=length`——真实模型把该契约压缩到约 2k 输出 token，未进入 RESEARCH 关注的大文件区间。

## 6. 局限

- 单模型、`reps=1`（三次独立运行用于观察方差，不是统计等价）；结论不外推到其他模型。
- 契约约 400 行 / 2k 输出 token，**未覆盖** `>12k tokens` 的真实文件区间；该区间只有离线机制证据。
- 填充 prompt 携带整份骨架（约 1.2k tokens/次），是骨架臂输入成本偏高的直接原因；更省上下文的填充口径未测。
- 离线 whole 文件含 500 行为压测注入的注释，只用于触发截断，不参与真实读数。

## 7. 结论（对 DESIGN 的输入）

1. 在本批规模上，**整文件 + 续写**以 1 次调用、约 2k 输出 token 稳定通过，没有截断；骨架路径没有可测收益，反而引入调用放大（19–38 次）、输入成本（约 40 倍）与协议脆弱性（0/2）。
2. 截断一旦发生（离线 42k 字符），续写与 32768 提预算都能修复；两者已在生产代码中具备（P-235 C-4、B-34 M1-b）。
3. 因此 DESIGN 选择**不实现骨架**，把规模问题前移到蓝图层（单文件 >400 行或 >12k tokens 即拆分），并给出唯一重开判据：真实文件在「32768 + 续写」后仍截断 ≥2 次。

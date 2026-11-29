---
id: arc-stage10-skeleton-generation-RESEARCH
type: design
version: 1.0
status: verified
date: 2026-11-30
depends: [arc-stage10-edit-protocol-repair]
upstream: arc-master-roadmap
---

# 调研：首次生成大文件的骨架先行方案（P-237）

> **档位**：S2 探索型。本批只做调研与问题定义，不改代码；DESIGN 与实施另行立项。
>
> **来源定位**：P-235 的 C-2 顺延而来。P-236 只改修复侧（块编辑），首次生成仍是一次整文件产出。

## 1. 问题

P-236 把**修复**契约从「回整文件」改成「锚定块编辑」，但没有回答**首次生成**：`_generate_code` 仍用一次调用要求模型产出全部文件，只有在提取为空或截断时才把预算提到 32768 重试（[code_agent.py#L2524-L2574](../../researchclaw/pipeline/code_agent.py#L2524-L2574)）。单文件 30+ KB / 600 行时，输出仍可能先于模型收尾撞上上限；P-235 的续写只是截断后的兜底，不是生成协议。

P-237 要回答四个问题：

1. 主流工具是否有「文件级骨架 → 逐单元填充」的成熟做法，收益是否可复现？
2. 若采用，骨架放什么、填充单元多大、如何防止接口漂移？
3. 触发阈值是什么，是否应先 A/B 而不是直接替换现有路径？
4. 离线验收如何证明它不比整文件基线差？

## 2. 本地事实

| # | 事实 | 锚点 |
|---|---|---|
| L-1 | 首次生成是**一次调用产出全部文件**，没有按文件或按单元分段 | [code_agent.py#L2524-L2574](../../researchclaw/pipeline/code_agent.py#L2524-L2574) |
| L-2 | 预算升级只在「提取为空或截断」时发生，属于事后补救，不是骨架协议 | 同上 #L2561-L2572 |
| L-3 | 大文件判据已存在：`>12 000 B` 或声明符号 `≥3`，但只用于修复侧 | [\_code_generation.py#L70-L71](../../researchclaw/pipeline/stage_impls/_code_generation.py#L70-L71)、[#L561-L565](../../researchclaw/pipeline/stage_impls/_code_generation.py#L561-L565) |
| L-4 | 修复侧已具备块编辑引擎（四级匹配、块级校验、原子写），生成侧没有对应设施 | [patch_edit.py#L43](../../researchclaw/pipeline/patch_edit.py#L43)、[code_agent.py#L2012](../../researchclaw/pipeline/code_agent.py#L2012) |
| L-5 | 运行 S 的**生成侧**曾正常产出 433 行 / 5 个类，空壳由修复侧造成 | [PROGRESS.md#L240](../../docs/PROGRESS.md#L240) |
| L-6 | 蓝图已声明每个文件的类/函数与签名，可直接作为骨架来源，无需新增模型调用 | [codegen_evidence.py](../../researchclaw/pipeline/codegen_evidence.py) |

L-5 很关键：**没有任何现场证据表明生成侧必须先改**。P-237 的默认立场应是「先量化、再决定」，而不是把骨架先行当成既定修复。

## 3. 参考实现与论文

| 做法 | 来源层 | 要点 |
|---|---|---|
| aider architect mode | T1（官方） | Architect 用自然语言提案，Editor 落文件；最佳 85.0% vs 单模型 79.7%，但最佳配置要求 Editor 回**整文件**，官方称 "quite slow, so probably not practical" |
| aider 无限输出 / prefill 续写 | T1（官方） | 截断后把前缀作为 assistant 轮续写，refactoring 55.1% → 64.0%；这是生成侧目前唯一有公开读数的增量 |
| aider 编辑格式基准 | T1（官方） | 133 题上纯文本 `whole` 最可靠；functions/结构化编辑格式对所有模型都更差 |
| Cline Plan/Act、Roo Boomerang | T1（官方） | 两阶段是**任务级**：Plan 只读、Act 执行；没有单文件 outline→fill |
| Cursor Plan Mode / Composer | T1（官方） | 计划带文件路径与代码引用，审阅后 build；未提单文件骨架生成 |
| Cursor instant-apply | T1（官方） | 默认整文件重写 + 专用 apply 模型（~1000 tok/s、~13x）；评测集约 450 个 **<400 行**文件 |
| Codex apply_patch | T1（源码） | 多 hunk/多文件补丁；每文件先算完全部 chunk 再写（文件内全或无），**跨文件非原子**；要求前后各 3 行上下文 |
| Claude Code Edit / MultiEdit | T1（官方） | `old_string` 必须逐字、全文件唯一、先读后改；MultiEdit 已成 legacy，单次一组编辑 |
| OpenHands `str_replace_editor` | T1（官方） | `view/create/str_replace/insert/undo_edit`；多匹配列出候选行号并拒绝 |
| Morph Fast Apply / Relace Apply 3 | T1（官方） | 专用 apply 模型：Morph 7B 10,500 tok/s、96%/98%；Relace 10k tok/s，并给出 1000 行整文件 >100s、≥$0.18 |
| Skeleton-of-Thought（arXiv:2307.15337） | T1（论文） | 骨架→并行填充最高 2.39x 加速，但评估对象是开放问答，**无代码文件级实验** |
| ChainCoder（arXiv:2305.00909） | T1（论文） | AST 由粗到细生成；函数级/专用模型，无 600 行文件级读数 |
| CodePlan（arXiv:2309.12499） | T1（论文） | repo 级计划图，2–97 文件；5/6 repo 过 validity vs baseline 0/6 |
| Self-planning（arXiv:2303.06689） | T1（论文） | 先规划再实现，Pass@1 较 direct +25.4%、较 CoT +11.9% |
| RepoCoder（arXiv:2303.12570） | T1（论文） | 迭代检索，较 in-file baseline 全设置 +10% 以上 |
| SWE-Edit（arXiv:2604.26102） | T1（论文） | find-replace vs 整文件按 scope/complexity 自适应，编辑成功率 +12.5pp |
| Diffs vs Whole（arXiv:2609.05779） | T1（论文） | diff 只在「短、空间局部」编辑占优；判据是局部性而非行数 |
| NLT（arXiv:2607.03953） | T1（论文） | 14 模型 8,560 次：自然语言参数工具 62.3% vs 结构化 47.4%，关键错误少 93% |

## 3.1 社区案例

| # | 案例 | 关键事实 | 对 P-237 的含义 |
|---|---|---|---|
| S-1 | aider #3254（2025-02） | Architect 要求给闭包参数加 `data:`，Editor 只加了一个空格，等于没改 | 「提案→填充」会**接口漂移**，必须先冻结签名 |
| S-2 | aider #625（2024-05） | 标题引 Cursor 的「<400 行整文件更稳、>400 行编辑更稳」；Paul 仅当作待验证假设，未在 aider 基准复现 | 400 行不是实测分界，只能作粗门控 |
| S-3 | aider token-limits | 官方建议「减小改动」或「拆小源文件」；另称 >25k tokens 上下文后多数模型开始分心 | 生成侧还有一条更低成本路线：蓝图层限制单文件规模 |
| S-4 | aider 2023 benchmark | 纯文本 `whole` 最可靠；functions API 对所有模型都更差 | 不要为了结构化而牺牲遵从率 |
| S-5 | aider edit-errors | 工具会「尽力修复几乎正确的格式」，允许正文夹代码块 | 回复解析应宽容外观、严格锚点 |
| S-6 | Cline #13263（2026-08） | `read_files` 硬上限 50,000 chars、单次 read 2,000 行、`new_text` 6,000 chars | 工具上限会强迫分块；这是上限不是推荐阈值 |
| S-7 | Cline #1928（2025-02） | 小改动也整文件重写，用户抱怨 | 没有编辑协议时，模型倾向整文件 |
| S-8 | Cursor instant-apply 评测 | 约 450 个 <400 行文件；apply 模型 ~13x 加速 | 「整文件 + apply 模型」在中小文件成立，大文件成本另算 |
| S-9 | Cursor Plan Mode（2025-10） | 计划产物是 Markdown，不是可执行骨架 | 任务级计划不能替代文件级接口冻结 |
| S-10 | Codex `Invalid Context` / Warp 实测 | 3 行上下文锚定；状态过期即失配；单文件多 `change_context` 有解析 bug | 生成侧若走“骨架+多处填充”，同样需要按当前文件重锚 |
| S-11 | Claude Code 先读后改 + MultiEdit legacy | 单次一组编辑、逐字唯一；社区补读插件自动重试 | 填充单元也应「先读骨架再写 body」 |
| S-12 | aider 无限输出用户反馈 | “refactors files of any size like it is nothing” | 续写已有真实用户验证，应作为 A/B 的第一对照，而非被骨架直接替换 |

## 4. 结论

**先 A/B，后决策**。主流工具的两阶段基本都是任务级计划，没有可信的「文件级骨架→逐函数填充」量化结果；唯一有公开读数的大文件手段是**续写**（S-12、§3）。因此 P-237 不应把骨架先行设为默认路径，而应作为受控候选，与「整文件 + 续写」对照。

若 A/B 证明骨架更优，按以下口径设计：

- **触发**：单文件 `>400 行` 或 `>12k tokens` 才走骨架；低于阈值保持整文件，续写兜底保留（L-2）。
- **骨架粒度**：文件级，只放 imports、模块常量、类声明、方法签名 + 类型注解 + docstring，控制在 <2k tokens。**不做类级填充**——一个类仍可能几百行。
- **填充单元**：单个函数/方法体（约 80–200 行），小函数相邻合并，避免「一函数一调用」的调用放大。
- **冻结接口**：用 `ast` 生成 `interface.lock`（qualname、参数名/默认值/注解、返回注解、imports、类属性）；填充 prompt 只给该单元签名、相邻 stub 与允许的 imports，禁止改签名；确需改签名时走显式 patch。
- **拼装与校验**：填充只回 body，用 AST 替换 `pass` / `NotImplementedError`；每单元 `ast.parse`+`compile`，比对签名 hash，跑 `ruff F401/F821`；最后 import 冒烟 + pytest。失败只重试该单元，不重生成整文件。
- **依赖顺序**：按 call graph 拓扑排序，先叶后聚合；跨单元只引用 lock 中符号，循环依赖用 Protocol/stub。
- **备选路线**：在蓝图层限制单文件规模（S-3），成本低于任何生成协议改动；应与骨架方案同场比较。
- **失败模式清单**：签名漂移（S-1）、漏 import、跨单元依赖、模型只填一个单元、骨架本身超预算。

**离线验收**（不依赖 B 站）：

1. 600 行合成模块 + 受限 `max_tokens`：截断 0；
2. 注入签名漂移、漏 import、乱序依赖：签名漂移 0、import 冒烟通过；
3. 与整文件基线对比 pytest 通过率，不得下降；
4. 记录总 token、总耗时、调用次数，证明不是「用更多调用换同样结果」；
5. 小文件（<400 行）不得进入骨架路径，保持整文件。

**范围边界**：本批只产 RESEARCH；不改 `_generate_code`、不改蓝图 schema、不动修复侧；C-2 的 DESIGN 与实施需另开批次，并先完成 A/B 基线。

## 5. 来源

- [aider architect mode（2024-09-26）](https://aider.chat/2024/09/26/architect.html)（T1）
- [aider Chat modes](https://aider.chat/docs/usage/modes.html)（T1）
- [aider Token limits](https://aider.chat/docs/troubleshooting/token-limits.html)（T1）
- [aider Sonnet, not lazy（2024-07-01）](https://aider.chat/2024/07/01/sonnet-not-lazy.html)（T1）
- [aider Infinite output](https://aider.chat/docs/more/infinite-output.html)（T1）
- [aider #3254 — architect/editor drift](https://github.com/Aider-AI/aider/issues/3254)（T2）
- [aider Benchmarks](https://aider.chat/docs/benchmarks.html)（T1）
- [aider File editing problems](https://aider.chat/docs/troubleshooting/edit-errors.html)（T1）
- [aider Edit formats](https://aider.chat/docs/more/edit-formats.html)（T1）
- [aider #625 — whole file vs diff](https://github.com/Aider-AI/aider/issues/625)（T2）
- [Cline Plan and Act](https://docs.cline.bot/core-workflows/plan-and-act)（T1）
- [Roo Code Boomerang Tasks](https://roocodeinc.github.io/Roo-Code/features/boomerang-tasks/)（T1）
- [Cline #13263 — file/char limits](https://github.com/cline/cline/issues/13263)（T2）
- [Cline #1928 — whole-file rewrite on small edits](https://github.com/cline/cline/issues/1928)（T2）
- [Cursor Plan Mode（2025-10-07）](https://cursor.com/blog/plan-mode)（T1）
- [Cursor 2.0（2025-10-29）](https://cursor.com/blog/2-0)（T1）
- [Cursor instant apply（2024-05-14）](https://cursor.com/blog/instant-apply)（T1）
- [Codex seek_sequence.rs](https://github.com/openai/codex/blob/main/codex-rs/apply-patch/src/seek_sequence.rs)（T1）
- [Codex file_update.rs](https://github.com/openai/codex/blob/main/codex-rs/apply-patch/src/file_update.rs)（T1）
- [Codex apply-patch lib.rs](https://github.com/openai/codex/blob/main/codex-rs/apply-patch/src/lib.rs)（T1）
- [Warp — Codex models, apply_patch and prompting](https://www.warp.dev/blog/codex-models-in-warp-apply-patch-and-prompting-changes)（T2）
- [Claude Code tools reference](https://code.claude.com/docs/en/tools-reference)（T1）
- [Claude Code permissions](https://code.claude.com/docs/en/permissions)（T1）
- [Claude Code SDK types](https://docs.claude.com/en/docs/claude-code/sdk/sdk-typescript)（T1）
- [OpenHands workspace isolation / file editor](https://docs.openhands.dev/cookbook/workspace-isolation)（T1）
- [Anthropic text editor tool](https://platform.claude.com/docs/en/agents-and-tools/tool-use/text-editor-tool)（T1）
- [Morph Fast Apply](https://docs.morphllm.com/models/apply)（T1）
- [Relace Apply 3（2025-10-29）](https://www.relace.ai/blog/relace-apply-3)（T1）
- [Skeleton-of-Thought（arXiv:2307.15337）](https://arxiv.org/abs/2307.15337)（T1）
- [ChainCoder（arXiv:2305.00909）](https://arxiv.org/abs/2305.00909)（T1）
- [CodePlan（arXiv:2309.12499）](https://arxiv.org/abs/2309.12499)（T1）
- [Self-planning code generation（arXiv:2303.06689）](https://arxiv.org/abs/2303.06689)（T1）
- [RepoCoder（arXiv:2303.12570）](https://arxiv.org/abs/2303.12570)（T1）
- [SWE-Edit（arXiv:2604.26102）](https://arxiv.org/abs/2604.26102)（T1）
- [Diffs vs Whole（arXiv:2609.05779）](https://arxiv.org/abs/2609.05779)（T1）
- [NLT: natural-language tools vs structured output（arXiv:2607.03953）](https://arxiv.org/abs/2607.03953)（T1）
- 仓内：`researchclaw/pipeline/code_agent.py`、`researchclaw/pipeline/stage_impls/_code_generation.py`、`researchclaw/pipeline/patch_edit.py`（T4）
- 现场：运行 S `p234-stage10.log`、`docs/PROGRESS.md` P-235 行（T4）

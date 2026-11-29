---
id: arc-stage10-edit-protocol-repair-RESEARCH
type: design
version: 1.1
status: verified
date: 2026-11-29
depends: [arc-stage10-large-file-generation]
upstream: arc-master-roadmap
---

# 调研：修复协议改为编辑/补丁模式（P-236）

> **档位**：S2 探索型（§2.3）。本批只立项与方案，不改代码。
>
> **v1.1（社区复核）**：补 12 条社区/论文案例（§3.1），修正两处口径——按**行数**分层而非仅按字节；编辑单位必须是**语法完整块**。

## 1. 问题

运行 O 到 S 的共同失效不是某一处代码写错，而是**修复契约**选错：所有修复请求都要求模型「输出完整文件」，于是输出量与被修文件大小成正比。

```
运行 S：monitors.py 33.9 KB（蓝图 5 个类）
  → 7 次修复全部 truncated_after_escalation / still_missing
  → 落盘 2 818 B 空壳
  → 16:19:28 attempt 1/3 失败
```

P-235 把「截断」从重发改成续写、并加了定义覆盖率守卫，但**仍要求回整文件**：文件越大越容易二次截断，守卫只能拒收、不能产出。对比 Codex / Claude Code / OpenHands 的参考实现，它们的修复动作都不经过「重写整文件」：模型只给出**定位串 + 替换内容**（或带上下文的补丁），由宿主程序确定性地应用并校验。

## 2. 本地事实

| # | 事实 | 锚点 |
|---|---|---|
| L-1 | 符号修复 prompt 明确要求「Output ONLY `name` as one block」，即整文件 | [\_code_generation.py#L648-L663](../../researchclaw/pipeline/stage_impls/_code_generation.py#L648-L663) |
| L-2 | 三条修复路径（符号 / critical / 拆分）都以整文件为单位，P-235 只换了截断出口 | 同上 #L671；[code_agent.py#L1803](../../researchclaw/pipeline/code_agent.py#L1803)；[#L1965](../../researchclaw/pipeline/code_agent.py#L1965) |
| L-3 | `_accept_repair_files` 全是**事后**拒绝（语法/入口/符号/句式），无法产出正确文件 | [code_agent.py#L2012-L2068](../../researchclaw/pipeline/code_agent.py#L2012-L2068) |
| L-4 | 行数门槛是相对上一版的 50%，连续多轮小改写可合法地把 33.9 KB 压到 2.8 KB（缩水棘轮） | [code_agent.py#L2049-L2054](../../researchclaw/pipeline/code_agent.py#L2049-L2054) |
| L-5 | 定义覆盖守卫（P-235）只保顶层定义名，不保方法体；空心类仍可通过 | [code_agent.py#L2055-L2066](../../researchclaw/pipeline/code_agent.py#L2055-L2066) |
| L-6 | 现场每次 attempt 以小时计，无法靠试错定位，必须先用离线 fixture 固化协议 | 运行 O–S 日志 |

## 2.3 档位与最小来源

- **档位**：S2。需要跨引擎（Codex / Claude Code / OpenHands / aider）与论文（ACI、自修复、编辑格式）的对照。
- **外部来源**：22 条（T1 14 / T2 5 / T4 3），其中社区案例 12 条（§3.1）。
- **降级链**：本地参考实现（`D:\ds`）→ 官方仓库/论文 → WebSearch → 仓内代码。

## 3. 参考实现与外部做法

| 做法 | 来源层 | 要点 |
|---|---|---|
| `apply_patch`：`*** Update File` + 上下文行；找不到上下文整批拒绝 | T1（Codex，Apache-2.0） | 定位按「精确 → 忽略行尾空格 → 忽略首尾空格 → Unicode 标点归一」四级降级；空补丁/空 hunk 拒收；中途失败不留半套改动 |
| `Edit`：`old_string` → `new_string`，多匹配拒绝，无变化失败 | T4（本地 Claude Code 副本） | 必须先读文件、读取后文件被改则拒绝写入；未命中的字节保持完全不变 |
| `str_replace_editor` 工具 | T1（OpenHands） | 编辑作为一等工具，而不是让模型重写文件 |
| ACI 设计（工具接口影响 agent 上限） | T1（SWE-agent, arXiv:2405.15793） | 命令/格式与校验内置到接口里，比 prompt 约束更稳 |
| 小单元、小改动优先 | T1（aider） | 官方首选不是加预算，而是减小改动单元 |
| 自修复收益受反馈质量限制 | T1（arXiv:2306.09896） | 只加尝试次数与预算收益有限 |
| 看自己的失败代码会锚定，盲目重采样更优 | T1（arXiv:2607.26117） | 重复 33–68% 近似内容 → 重发整文件是结构性无效 |
| 迭代「改进」会引入新缺陷 | T1（arXiv:2506.11022） | 5 轮后严重缺陷 +37.6% |

## 3.1 社区案例（v1.1 复核）

| # | 案例 | 关键事实 | 对方案的修正 |
|---|---|---|---|
| S-1 | aider「整文件格式」 | `whole` 最简单，但只改几行也要回整文件，慢且贵 | 整文件是成本问题，不只是截断问题 |
| S-2 | aider 编辑错误文档 | 模型经常不遵守编辑格式，工具需反复纠正 | 必须识别「回了整文件」并判协议违规 |
| S-3 | Anish Gandhi 对 diff 与整文件的实测（引 aider #625） | unified diff 在演进代码上失败率 20–30%；**<400 行整文件更稳，>400 行编辑更稳** | D-1 改为按**行数**分层，字节仅作辅助 |
| S-4 | Codex V4A 与 `Invalid Context` | 3 行上下文锚定；失配是真实状态漂移，恢复=重读文件再生成补丁（另有 0.117–0.120 CLI 路径 bug） | 锚点失败必须基于当前磁盘内容重新生成 |
| S-5 | Cursor 论坛：补丁持续失败 | 文件状态过期后所有补丁都因上下文不匹配被拒 | 每次应用前取当前内容，不用会话内旧版本 |
| S-6 | Anthropic `str_replace` 错误约定 | 未逐字命中 → `did not appear verbatim`；多处命中 → 报行号并拒绝 | 多匹配拒绝、逐字匹配维持不变 |
| S-7 | Claude Code「File has not been read yet」+ read-first 插件 | 强制先读后改；社区插件自动补读并重试一次 | 编辑前必须读取当前文件 |
| S-8 | Claude 4.6+ 不支持 assistant prefill（400） | 部分端点直接拒绝预填；不支持时续写会退化成重写整段 | 续写降级为小文件兜底，大文件走块编辑 |
| S-9 | AdaEdit / BlockDiff / FuncDiff（ACL 2026 Findings） | 行级 diff 偏移脆弱；按函数/控制块重写可匹配整文件准确率，长代码延迟与成本降 30%+ | D-2 的编辑单位必须是**语法完整块** |
| S-10 | Feedback That Backfires（arXiv:2608.23651） | 6 个 135M–1.7B 模型上，展示失败调用反而提高重复概率 | 错误反馈必须与格式/范围约束同用 |
| S-11 | Markdown 围栏损坏案例 / LLM Output Guard | 未闭合或嵌套围栏会把后续内容吞进代码块 | 提取后强制 `ast.parse`，首行非代码即违规 |
| S-12 | Comfrey（ICSE 2026） | 在交给编译器/解析器前先做语法校验再修复 | 先校验后写盘的方向正确，应覆盖每次编辑 |

## 4. 结论

把修复契约从「一律回整文件」改为**按规模分层**，由仓内确定性编辑器应用、校验、原子落盘：

- **<400 行且改动限于单个顶层单元** → 允许整文件，但必须过 no-op 检测与 `ast.parse`；
- **≥400 行，或改动跨 ≥2 个顶层单元** → 只回**语法完整块**的编辑指令（整个函数/类），输出量等于改动量；
- 33.9 KB / 500+ 行文件修 1 处 → 输出 ~1 KB，**结构上不可能因预算截断**；
- 未编辑的字节不变，**空心化不成立**；
- 锚点失败 = 用当前磁盘内容重新锚定，两次才升级，禁止重发旧 prompt/旧全文；
- 错误反馈只与「换格式 + 限范围 + 拒 no-op」组合使用，不单独依赖（S-10）；
- 回复提取必须做协议校验（围栏/前言剥离 + 首行代码判定），否则 `invalid syntax (line 1)` 一类错误会重现（S-11）。

生成侧（首次产出大文件）不适用编辑协议，仍需骨架先行，单独留 P-237。

## 5. 来源

- [openai/codex（Apache-2.0，apply-patch crate）](https://github.com/openai/codex)（T1）
- [All-Hands-AI/OpenHands（str_replace_editor）](https://github.com/All-Hands-AI/OpenHands)（T1）
- [SWE-agent: Agent-Computer Interfaces Enable Automated Software Engineering（arXiv:2405.15793）](https://arxiv.org/abs/2405.15793)（T1）
- [Token limits | aider](https://aider.chat/docs/troubleshooting/token-limits.html)（T1）
- [Is Self-Repair a Silver Bullet for Code Generation?（arXiv:2306.09896）](https://arxiv.org/abs/2306.09896)（T1）
- [Try Again, Don't Look Back（arXiv:2607.26117）](https://arxiv.org/abs/2607.26117)（T1）
- [Security Degradation in Iterative AI Code Generation（arXiv:2506.11022）](https://arxiv.org/abs/2506.11022)（T1）
- [Edit formats | aider](https://aider.chat/docs/more/edit-formats.html)（T1）
- [File editing problems | aider](https://aider.chat/docs/troubleshooting/edit-errors.html)（T1）
- [Why AI tools rewrite full files instead of diffs | Anish Gandhi](https://anishgandhi.com/why-ai-tools-dont-use-diffs)（T2）
- [Codex Patch Conflicts With Existing Code | AI Tools Guidebook](https://aitoolsguidebook.com/en/articles/codex-patch-conflicts-existing-code/)（T2）
- [Getting stuck on patch functions | Cursor Forum](https://forum.cursor.com/t/getting-stuck-on-patch-functions/145845/1)（T2）
- [Memory tool（str_replace 错误约定）| Claude Platform Docs](https://platform.claude.com/docs/en/agents-and-tools/tool-use/memory-tool)（T1）
- [Claude Code changelog](https://code.claude.com/docs/en/changelog)（T1）
- [read-first — Claude Code mod](https://claudemods.dev/en/builds/read-first-c19b44)（T4）
- [Claude API assistant prefill not supported | Kunavo](https://kunavo.com/it/guides/claude-api-assistant-prefill-not-supported)（T2）
- [To Diff or Not to Diff?（arXiv:2604.27296，ACL 2026 Findings）](https://arxiv.org/abs/2604.27296)（T1）
- [Feedback That Backfires（arXiv:2608.23651）](https://arxiv.org/abs/2608.23651)（T1）
- [LLM Output Guard](https://lobehub.com/ru/mcp/burgerjoa-llm-output-guard)（T4）
- [Blog Pipeline Fence Corruption](https://guatulabs.dev/posts/blog-pipeline-fence-corruption-how-a-naive-sed-rule-swallowed-markdown-code-blocks/)（T2）
- [Comfrey: Mitigating Integration Failures in LLM-enabled Software（ICSE 2026）](https://dl.acm.org/doi/10.1145/3744916.3787847)（T1）
- 本地参考实现：`D:\ds\codex-main\codex-main\codex-rs\apply-patch\`、`D:\ds\claude-code-haha-main\src\tools\FileEditTool\`（T4，后者为泄露源码修复版，只读协议不复制代码）
- 现场：运行 O–T 日志、`stage-10/experiment/monitors.py`、`stage-10/repair_trace.jsonl`

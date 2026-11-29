---
id: arc-stage10-large-file-generation-RESEARCH
type: design
version: 1.0
status: verified
date: 2026-11-29
depends: [arc-stage10-scoped-contract-gate]
upstream: arc-master-roadmap
---

# 调研：单文件超出输出预算时的生成与修复（P-235）

> **档位**：S2 探索型（§2.3）。本批只立项与方案，不改代码。

## 1. 问题

运行 S（P-234 快照）attempt 1 在同一个文件上连续失败：

```
14:47:12 Repair rejected monitors.py: truncated_after_escalation
15:12:27 symbol contract partially repaired (config.py);
         still missing elsewhere: monitors.py: 5 个类
15:30:52 / 15:42:39 / 15:56:44 / 16:19:28 四轮符号修复全部失败
16:19:28 Stage CODE_GENERATION failed (attempt 1/3)
```

磁盘上 `monitors.py` 只有 **2 818 B**，而蓝图声明 5 个类（`BaseDriftMonitor`、`HiddenStateTauKLMonitor`、`FrechetAdjointMonitor`、`HierarchicalTauKLFrechetMonitor`、`AdjointResidualControlMonitor`）。运行 R 的同一文件约 33.9 KB。日志中 `symbol repair for monitors.py` 出现 7 次，全部以截断或缺失告终。

P-231 的 D-3 解决了「多文件总量」，没有解决「单个大文件」：一次请求必须回一个完整文件，输出量超过 32 768 就必然截断。

## 2. 本地事实

| # | 事实 | 锚点 |
|---|---|---|
| L-1 | 逐文件修复仍要求整文件返回，单文件无分段 | [\_code_generation.py#L500](../../researchclaw/pipeline/stage_impls/_code_generation.py#L500) |
| L-2 | 截断处理只有「16k→32k 一次升级」，无续写 | 同上 #L520 |
| L-3 | P-231 D-6 的拆分以「文件」为单位，文件内部无切分 | [code_agent.py#L1872](../../researchclaw/pipeline/code_agent.py#L1872) |
| L-4 | `catastrophic_rewrite` 只看行数比例，不结合声明符号数；33 KB 文件被替换为 2.8 KB 空壳时，只要符号检查被绕过就会写盘 | [code_agent.py#L1965](../../researchclaw/pipeline/code_agent.py#L1965) |
| L-5 | 声明 5 类的文件在运行 R 约 33.9 KB、运行 S 仅 2.8 KB，说明模型在预算压力下会产出「部分文件」 | 现场 `experiment/monitors.py` |

## 2.3 档位与最小来源

- **档位**：S2。需要跨引擎（aider / Anthropic / Kimi）与论文两方面的做法对照。
- **外部来源**：11 条，T1 八条（aider 官方文档 ×2、Anthropic 官方文档 ×2、Kimi 官方 API 文档、Claude stop-reason 文档、arXiv 论文 ×2），T2 一条（tickd 实践文），T4 两条（forge-full-output / posthog 拆分 skill）。
- **降级链**：MCP 学术检索 → WebSearch → 运行 R/S 现场 → 仓内代码。

## 3. 外部做法

| 做法 | 来源层 | 要点 |
|---|---|---|
| 拆小文件、每次只请求小改动 | T1（aider token limits） | 官方给出的首选不是加预算，而是减小单元 |
| 把长回复自动切成多段 4k 响应再拼接 | T1（aider「Sonnet is the opposite of lazy」） | 引擎可以替模型分摊输出 |
| 截断后**续写**：把已生成内容作为 assistant 前缀，要求从断点继续 | T1（Anthropic prefill / continuation、Kimi partial mode、Claude stop_reason 文档） | 比重发同 prompt 更省且更完整 |
| 骨架 → 填充两阶段：先生成 `pass` 骨架，再逐段补实现 | T1（ProjectGen, arXiv:2511.03404） | 骨架可解析、可校验，填充单元小 |
| 由粗到细多轮生成（AST 分层拼接） | T1（ChainCoder, arXiv:2305.00909） | 结构先定，细节后补 |
| 按 class/function 边界分段，每段带 imports 与 docstring，段后可独立解析 | T4（forge-full-output、IBM code-splitter、posthog 拆分 skill） | 边界必须落在顶层定义 |
| 单文件 >300–400 行复杂代码必撞输出上限 | T2（tickd 实践汇总） | 与运行 R 的 33.9 KB 一致 |

## 4. 结论

对「声明符号多、体量大」的文件，应改为**骨架 + 分段填充 + 截断续写**三条组合，并把「整文件重写」从该文件的修复路径里移除；单纯提高 `max_tokens` 在本项目已被两次运行证伪（32 768 仍截断）。

## 5. 来源

- [Token limits | aider](https://aider.chat/docs/troubleshooting/token-limits.html)（T1）
- [Sonnet is the opposite of lazy | aider](https://aider.chat/2024/07/01/sonnet-not-lazy.html)（T1）
- [Prefill Claude's response｜Anthropic](https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/prefill-claudes-response.md)（T1）
- [Handling stop reasons｜Claude Platform Docs](https://platform.claude.com/docs/pt-BR/build-with-claude/handling-stop-reasons)（T1）
- [Kimi API Partial Mode](https://platform.kimi.ai/docs/guide/use-partial-mode-feature-of-kimi-api)（T1）
- [Towards Realistic Project-Level Code Generation（ProjectGen, arXiv:2511.03404）](https://arxiv.org/html/2511.03404v1)（T1）
- [Outline, Then Details: Syntactically Guided Coarse-To-Fine Code Generation（ChainCoder, arXiv:2305.00909）](https://arxiv.org/pdf/2305.00909v4.pdf)（T1）
- [How to Stop Claude From Truncating Code Files](https://tickd.ai/platforms/anthropic/articles/how-to-stop-claude-from-truncating-code)（T2）
- [forge-full-output skill](https://skills.rest/skill/forge-full-output)（T4）
- [IBM Code Splitter Server](https://ibm.github.io/mcp-context-forge/0.9.0/using/servers/python/code-splitter-server/)（T4）
- 运行 R/S 现场：`p233-stage10.log`、`p234-stage10.log`、`stage-10/experiment/monitors.py`

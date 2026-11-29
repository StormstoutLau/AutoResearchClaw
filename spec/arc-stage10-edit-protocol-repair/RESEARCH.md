---
id: arc-stage10-edit-protocol-repair-RESEARCH
type: design
version: 1.0
status: verified
date: 2026-11-29
depends: [arc-stage10-large-file-generation]
upstream: arc-master-roadmap
---

# 调研：修复协议改为编辑/补丁模式（P-236）

> **档位**：S2 探索型（§2.3）。本批只立项与方案，不改代码。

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

- **档位**：S2。需要跨引擎（Codex / Claude Code / OpenHands / aider）与论文（ACI、自修复）的对照。
- **外部来源**：8 条 T1（Codex 仓库与 apply-patch 源码、OpenHands 仓库、aider 文档、SWE-agent 论文、自修复论文 ×2、迭代退化论文 ×1），1 条 T4（本地 Claude Code 副本，仅作协议参考）。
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

## 4. 结论

把修复契约从「回整文件」改为「回编辑/补丁」，由仓内确定性编辑器应用、校验、原子落盘。这样输出量等于改动量：

- 33.9 KB 文件修 1 处 → 输出 ~1 KB，**结构上不可能因预算截断**；
- 未编辑的字节不变，**空心化不成立**；
- 改错/锚点缺失变成可读错误（带最近上下文），可进入下一轮；
- 过度改写可用「最大改动行数」事前约束（P-231 D-7 从统计变成闸门）。

生成侧（首次产出大文件）不适用编辑协议，仍需骨架先行，单独留 P-237。

## 5. 来源

- [openai/codex（Apache-2.0，apply-patch crate）](https://github.com/openai/codex)（T1）
- [All-Hands-AI/OpenHands（str_replace_editor）](https://github.com/All-Hands-AI/OpenHands)（T1）
- [SWE-agent: Agent-Computer Interfaces Enable Automated Software Engineering（arXiv:2405.15793）](https://arxiv.org/abs/2405.15793)（T1）
- [Token limits | aider](https://aider.chat/docs/troubleshooting/token-limits.html)（T1）
- [Is Self-Repair a Silver Bullet for Code Generation?（arXiv:2306.09896）](https://arxiv.org/abs/2306.09896)（T1）
- [Try Again, Don't Look Back（arXiv:2607.26117）](https://arxiv.org/abs/2607.26117)（T1）
- [Security Degradation in Iterative AI Code Generation（arXiv:2506.11022）](https://arxiv.org/abs/2506.11022)（T1）
- 本地参考实现：`D:\ds\codex-main\codex-main\codex-rs\apply-patch\`、`D:\ds\claude-code-haha-main\src\tools\FileEditTool\`（T4，后者为泄露源码修复版，只读协议不复制代码）
- 现场：运行 O–S 日志、`stage-10/experiment/monitors.py`

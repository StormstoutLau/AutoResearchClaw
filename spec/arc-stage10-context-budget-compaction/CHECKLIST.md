---
id: arc-stage10-context-budget-compaction-CHECKLIST
type: design
version: 1.0
status: accepted
date: 2026-11-30
depends: [arc-stage10-context-budget-compaction-IMPLEMENTATION]
upstream: arc-stage10-context-budget-compaction-IMPLEMENTATION
---

# 检查表：长上下文预算与压缩（P-239）

## 1. 来源核验

| ID | 检查项 | 判据 | 结果 |
|---|---|---|---|
| C-1 | 官方协议来源 | vLLM（`max_model_len`/`max_tokens`）、OpenAI（输出上限）各可回源 | ✅ S-1..S-3 |
| C-2 | 官方 harness 来源 | Claude Code 三篇 + Anthropic 压缩/上下文编辑/工程博客 | ✅ S-4、S-9..S-14 |
| C-3 | 同类工具来源 | OpenHands、Cline、Aider、Codex | ✅ S-17..S-20 |
| C-4 | 长上下文退化来源 | Chroma 18 模型 / Lost-in-the-Middle / 两篇 2026 论文 | ✅ S-5..S-8 |
| C-5 | 压缩研究来源 | LLMLingua、编码代理冷凝评测 | ✅ S-21、S-22 |
| C-6 | 社区数字标注 | 1M 模型约 96.7 万触发标为社区观察，不写成官方断言 | ✅ S-16 |

## 2. 本地事实核验

| ID | 检查项 | 判据 | 结果 |
|---|---|---|---|
| C-7 | 模型元数据 | `/v1/models` 返回 1,048,576 / 65,536 / 8,192 | ✅ 2026-11-30 实测 |
| C-8 | 输出档位 | 蓝图/模块/修复的 8,192/32,768/16,384 与行号一致 | ✅ L-2..L-4 |
| C-9 | 65,536 先例 | 入口重试常量确为 65,536 且被调用 | ✅ L-5 |
| C-10 | 输入上限 | 140k 字符硬上限与摘要回退存在 | ✅ L-6 |
| C-11 | 缺失项 | 全仓无模型限额注册表 / token 估算 | ✅ L-7 |
| C-12 | 架构差异 | Stage 独立进程、产物重建、外部化状态已存在 | ✅ L-8..L-9 |

## 3. 范围与边界

| ID | 检查项 | 判据 | 结果 |
|---|---|---|---|
| C-13 | 输入/输出分离 | 明确 1M 不能消除 `length`，并给出算术 | ✅ RESEARCH §4.1 |
| C-14 | 不整仓灌入 | 明确 context rot 与优先级裁剪 | ✅ D-4 |
| C-15 | 不照搬聊天压缩 | 说明 Stage 重建已是压缩，收益在修复历史/依赖 | ✅ RESEARCH §4.3 |
| C-16 | 工作项可执行 | W-1..W-7 均有落点与优先级 | ✅ DESIGN §1、IMPLEMENTATION §3 |
| C-17 | 探针可执行 | A/B/C/D/E 有做法与门槛 | ✅ DESIGN §3 |
| C-18 | 零代码改动 | `git diff` 仅文档/会话/PROGRESS | ✅ |
| C-19 | 探针已跑 | A–E 全部执行，读数与局限记录在 IMPLEMENTATION §4 | ✅ 40 次调用 |
| C-20 | 不与既有机制冲突 | 明确 P-238/P-235/P-236 优先 | ✅ D-8 |

## 4. 门禁

| 门禁 | 结果 |
|---|---|
| dc_validator | 0 违规 |
| step-gate | 5/5 |
| verify-anchor | 全真实 |
| backflow-audit | 0 例 |
| step_enforce | 通过 |
| console_gen --check | 一致 |
| repo_stats --check | 一致 |
| pre-commit | 全绿 |

## 5. 探针核验（2026-11-30）

| ID | 检查项 | 判据 | 结果 |
|---|---|---|---|
| C-21 | A 类可复现 | 真实蓝图与模块 prompt 各 3 次，65,536 档 0 截断 | ✅ A1 0/3、A2 0/3；32,768 为 2/3、3/3 |
| C-22 | B 类可复现 | 同一修复轮 140k/250k/400k 字符 | ✅ 0 例 prompt-too-long；输出均在 8,192 截断 |
| C-23 | C 类可复现 | 5 轮全历史 vs 摘要+最近 2 轮 | ✅ 25,350→11,048 tokens（−56%），契约 2/2 |
| C-24 | D/E 类可复现 | 位置与规模读数 | ✅ D1 9/9 全命中；E1 78.3 万 tokens 539s |
| C-25 | 原始记录可回查 | 调用级 JSONL + 聚合 JSON 入库 | ✅ `probes/calls.jsonl`、`probes/summary.json` |
| C-26 | 零 pipeline 改动 | `git diff` 无 `researchclaw/` 变更 | ✅ 仅文档、探针工具与结果 |

## 6. 未完成（明确留待下一批）

- W-1..W-7 的任何代码实现。
- 生产侧 thinking 参数下的输出长度分布复测。
- 真实修复输入的 B1/C1 重放（当前输入未落盘，只能用合成上下文）。

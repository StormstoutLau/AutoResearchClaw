---
id: arc-capability-gap-register-DESIGN
type: design
version: 1.0
status: verified
date: 2026-12-07
depends: [arc-capability-gap-register-RESEARCH]
upstream: arc-capability-gap-register-RESEARCH
---

# 设计：缺口优先级与执行路线（P-305）

## 1. 排序原则

1. 先消除「有工具却没用」与「拦截后无法恢复」的确定性缺陷（C-3、B-1）。
2. 再做不依赖外部服务的能力（B-2/B-3、A-5、C-1）。
3. 最后才引入外部依赖（A-1/A-2/A-6、D-1）。
4. 已立项未执行的 P-295 保持独立批次，不并入本批。

## 2. 路线表

| 批次 | 范围 | 覆盖缺口 | 前置 | 验收 |
|---|---|---|---|---|
| P-306 | 失败即落 lessons + 结构化字段（file/symbol/gate/repair_action）+ CodeAgent 读本 run overlay | B-1、B-2、B-3 | 无 | 中止 run 也能查到新 lesson；CodeAgent 提示中出现本 run 摘要 |
| P-307 | 修复恢复路径：被拒候选回退到上一合法版本；大文件符号修复失败时按符号切片重试 | C-3 | P-306 可并行 | p304 场景复现时不再停在无效 `main.py` |
| P-308 | 编辑格式分级（M2）+ 修复元规则（M5：新诊断门槛、回滚） | C-1、C-2 | P-307 | `block_syntax` 连续拒绝下降；修复轮有回滚记录 |
| P-309 | 依赖源码检索与文档抓取（site-packages grep + PyPI/ReadTheDocs），不做通用 Web 搜索 | A-5、A-6 | 无网络依赖 | 第三方 API 用法有确定性证据来源 |
| P-310 | 工具调用层：`LLMClient` tools/文本协议、MCP 入站、有界工具循环 | A-1、A-2、A-3、A-4 | P-309 | 模型可选择检索工具并回灌结果 |
| P-311 | 调研证据门禁（`research_evidence.json` + 机械校验 + fail-closed） | A-7 | P-310 或 P-309 | 无证据时禁止进入蓝图/生成 |
| P-312 | 调研 subagent 并发 + 预算 + 汇总去重 | D-1 | P-310、P-311 | 并发受控，证据去重，成本可追踪 |
| P-295（既有） | ACP S-1..S-5 | D-2 | 独立 | 按原批次验收 |

## 3. 判定规则

- 每条缺口只允许出现在一个主批次中；跨批次依赖写在「前置」列。
- 批次编号与 PROGRESS 一一对应，未立项前不得写代码。
- C-4（调用点覆盖面）暂不单独立项，跟随 P-307 的边界用例扩展。

## 4. 非目标

- 本批零代码，不修改运行逻辑。
- 不重新评估 P-295 的七条架构差异与五个风险缺口，只登记其未执行状态。
- 不承诺 A-1 依赖的模型端点支持 `tools`；若不支持，按文本协议实现。

## 5. 验收

见 [CHECKLIST](./CHECKLIST.md)。

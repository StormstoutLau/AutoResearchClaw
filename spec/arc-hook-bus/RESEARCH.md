---
id: arc-hook-bus-RESEARCH
type: design
version: 1.0
status: in-review
date: 2026-12-04
depends: [arc-verification-hardening-roadmap-IMPLEMENTATION]
upstream: arc-verification-hardening-roadmap-IMPLEMENTATION
---

# 调研：生命周期 Hook 总线与框架选型观察

## 1. 背景

P-281..P-285 已把门禁回放、精度、修复预算、契约/门禁注册表与运行锚点补齐。
架构评审随后发现：框架宣称的 hook 能力与真实可用的扩展面不一致——`HookRegistry`
实现完整，但从未接入执行链；真正生效的是 HITL 策略与 Adapter 注入。

本批把“接线 hook、插件化、可观测”拆成 P-287..P-289 三个批次，只登记，不实施；
LangGraph/LangChain 只作为观察项，不进入实施队列。

## 2. 评审问题与证据

| # | 问题 | 证据 |
|---|---|---|
| 1 | `HookRegistry` 未接线 | [hooks.py](../../researchclaw/hitl/hooks.py#L44) 提供 pre/post/error/pause，但执行链无实例化/调用 |
| 2 | hook 配置不存在 | [CODE_REVIEW_2026-07-03.md](../../docs/CODE_REVIEW_2026-07-03.md#L131)：`hitl.hooks` 字段根本不解析；[config.py](../../researchclaw/config.py#L166) 只有通知开关 |
| 3 | 实际暂停逻辑硬编码 | [executor.py](../../researchclaw/pipeline/executor.py#L221) 与 [executor.py](../../researchclaw/pipeline/executor.py#L278) 走 HITL 策略，不经过 HookRegistry |
| 4 | 事件不可订阅 | [event_log.py](../../researchclaw/runtime/event_log.py#L126) 只追加；`read_after` 仅轮询读取 |
| 5 | 阶段执行器静态注册 | [executor.py](../../researchclaw/pipeline/executor.py#L588) 为固定 dict，无注册 API/entry_points |
| 6 | 通知面过窄 | [config.py](../../researchclaw/config.py#L166) 仅 `on_stage_start/on_stage_fail` |
| 7 | Adapter 扩展缝未标准化 | [adapters.py](../../researchclaw/adapters.py#L139) 可注入，但内置为 recording stub，缺少生命周期事件 |
| 8 | 框架迁移成本高 | 核心治理（契约/门禁/checkpoint/lease/verdict）为自建领域语义；`pyproject.toml` 无 LangChain 依赖 |

## 3. 批次划分与观察项

| ID | 主题 | 覆盖问题 | 优先级 |
|---|---|---|---|
| P-287 | Hook 总线接线：事件上下文 + `hooks.jsonl` + 单测；默认全关、零行为变化 | 1、2、3 | P0 |
| P-288 | 配置/插件注册、超时与失败策略、安全 allowlist、boundary registry | 1、2、5 | P1 |
| P-289 | hook 结果并入 `stage_verdict` 与 `explain`，补只读事件订阅 | 4、6、7 | P1 |
| O-1 | LangGraph/LangChain 局部适配 PoC 观察项（不实施） | 8 | 观察 |

## 4. 观察项 O-1：LangGraph/LangChain

**当前结论**：不做全量迁移。ARC 的确定性治理、离线部署、历史 run 兼容与
门禁资产是主要价值，LangGraph 提供的是图执行/节点级 checkpoint/interrupt，
不提供这些领域语义；迁移会重写治理层并破坏 resume/replay/explain 兼容。

**触发条件（满足任一才启动 PoC）**：

1. 单个阶段内需要 ≥3 类动态 Agent 节点循环，静态 `_STAGE_EXECUTORS` 无法表达；
2. 需要跨进程/分布式 worker 的节点级恢复，现有 run 级 checkpoint 不够；
3. 产品明确需要图可视化、节点级时间旅行或生态工具市场。

**PoC 验收指标**：

- 恢复一致性：中断后续跑结果与不中断一致率 100%；
- 治理不回退：现有 stage gate / contract / verdict 全部保留，且不得绕过；
- 成本可控：单阶段延迟增加 <5%，依赖体积与离线安装可接受；
- 范围受限：只包 Stage 10 code agent 或 revision loop，通过 `StageExecutor` 适配器接入。

## 5. 风险与边界

- Hook 可执行任意代码，必须默认关闭、目录 allowlist、无网络、记录摘要；
- Hook 不得修改阶段状态或跳过门禁，否则破坏可复现性；
- 迁移框架是高风险重写，不在本 spec 范围。

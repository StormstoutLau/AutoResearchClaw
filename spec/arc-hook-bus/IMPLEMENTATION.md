---
id: arc-hook-bus-IMPLEMENTATION
type: design
version: 1.0
status: in-review
date: 2026-12-04
depends: [arc-hook-bus-DESIGN]
upstream: arc-hook-bus-DESIGN
---

# 实施计划：Hook 总线、插件化与可观测（登记批，未实施）

## 1. P-287 Hook 总线接线

| 文件 | 计划内容 |
|---|---|
| `researchclaw/pipeline/hook_runtime.py`（新） | `HookContext`、事件分发、`hooks.jsonl`、gate 决策记录 |
| `researchclaw/hitl/hooks.py` | 保留现有 API；补 `HookContext`/`HookResult` 序列化与 `hooks.jsonl` 写入 |
| `researchclaw/pipeline/executor.py` | 在 HITL pre/post 之后挂 `stage.pre/post/error`；`gate.decision` 在门禁落盘后触发 |
| `researchclaw/pipeline/runner.py` | `run.start`（manifest 后）与 `run.end`（汇总后） |
| `researchclaw/config.py` | 新增 `hooks.enabled`（默认 false）与最小字段；未开启时不加载任何 hook |
| `tests/test_hook_bus.py`（新） | 默认关闭零行为、事件顺序、上下文完整、失败不阻断、`hooks.jsonl` 追加 |

**验收**：未配置 hook 时 stage 结果、verdict、checkpoint 与 P-285 完全一致；开启后
`hooks.jsonl` 可按 run/stage 回放。

## 2. P-288 配置与插件注册

| 文件 | 计划内容 |
|---|---|
| `researchclaw/hitl/hooks.py` | 插件发现：entry_points、目录、配置列表；priority/timeout/on_error |
| `researchclaw/config.py` | `hooks` 完整字段与校验（非法值 fail-fast） |
| `tests/boundary_registry.yaml` | 注册 shell hook 执行边界（owner 沿用既有边界 owner） |
| `tests/test_hook_plugins.py`（新） | 加载顺序、超时、fail-open/closed、allowlist、摘要记录 |

**验收**：插件加载失败给出可定位错误；默认配置零 hook；shell 默认禁用。

## 3. P-289 可观测整合

| 文件 | 计划内容 |
|---|---|
| `researchclaw/pipeline/stage_verdict.py` | verdict 增加 `hooks` 摘要，不改变 verdict 值 |
| `researchclaw/cli.py` | `explain` 展示 hook 执行/失败；`--json` 保留完整字段 |
| `researchclaw/runtime/event_log.py` | 只读增量订阅 API（游标 + 回调），不提供写入/阻断 |
| `tests/test_stage_verdict.py` | 补 hook 摘要与 explain 输出用例 |

**验收**：历史 run 仍为 `unknown`；无 hook 的 verdict 字段保持最小；订阅只读。

## 4. 门禁

- P-287/P-288/P-289 各自走四文档、5 步 session、digest 绑定与 pre-commit。
- 新 hook 默认关闭；任何改变阶段顺序/门禁判定的实现直接拒绝。
- 新增 subprocess/shell 边界必须登记 boundary registry。

## 5. 非目标与边界

- P-287 已实施；P-288/P-289 仍为 `planned`。
- 不替换 `HookRegistry` 之外的 HITL 策略；不改变暂停/审批语义。
- 不引入 LangGraph/LangChain；O-1 只在触发条件满足后单独立项。
- 不做跨进程事件总线；P-289 的订阅仅限同进程只读消费。

## 6. 回滚

- 关闭 `hooks.enabled` 即回到 P-285 行为；`hooks.jsonl` 与 verdict 的 hooks 字段
  可忽略；插件目录可整体移除。

## 7. 观察项 O-1 验收指标

见 RESEARCH §4：动态 Agent 数量、跨进程恢复需求、图 UI 需求三项触发；
PoC 需满足恢复一致性 100%、治理不回退、单阶段延迟 <5%、仅局部适配。

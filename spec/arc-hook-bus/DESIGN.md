---
id: arc-hook-bus-DESIGN
type: design
version: 1.0
status: in-review
date: 2026-12-04
depends: [arc-hook-bus-RESEARCH]
upstream: arc-hook-bus-RESEARCH
---

# 设计：Hook 总线、插件化与可观测（P-287..P-289）

## 1. 目标与非目标

**目标**：把已存在的 `HookRegistry` 接入 run/stage 生命周期；默认关闭；提供统一
事件上下文、执行记录、插件注册、安全边界与可观测视图。

**非目标**：不改变 23 阶段顺序与判定；不让 hook 修改 `StageResult`；不引入
LangGraph/LangChain（仅观察项 O-1）。

## 2. 事件模型

| 事件 | 触发点 | 可阻断 | 载荷 |
|---|---|---|---|
| `run.start` | manifest 写入后、首阶段前 | 否 | run_id、code_version、config_hash、from_stage |
| `stage.pre` | 阶段执行前、HITL pre 后 | 是（opt-in） | stage、attempt、input artifacts |
| `stage.post` | 阶段 verdict 写入后 | 否 | stage、status、exit_class、artifacts、elapsed |
| `stage.error` | 阶段异常/失败收口 | 否 | stage、error、exit_class、attempt |
| `gate.decision` | 门禁结果落盘后 | 否 | stage、gate_id、status、exit_class |
| `repair.stop` | 修复预算/止损触发 | 否 | stage、reason、attempts |
| `decision` | pivot/refine/rollback 后 | 否 | from_stage、to_stage、decision |
| `run.end` | 全部阶段结束 | 否 | run_id、summary、cost |

## 3. P-287 决策

- **D-287-1**：事件与挂点按 §2 固定；第一阶段只实现 `run.start/run.end`、
  `stage.pre/stage.post/stage.error`、`gate.decision`，其余事件保留枚举不接线。
- **D-287-2**：默认 `enabled=false`，无 hook 时行为与 P-285 完全一致；hook 调用
  只发生在边界处，不改变阶段顺序、门禁判定与 checkpoint。
- **D-287-3**：统一 `HookContext`（run_id/stage/status/artifacts/error/exit_class/
  code_version/config_hash）与 `HookResult`（allow/block/reason）；每次执行追加
  `run_dir/hooks.jsonl`，字段含 hook 名、事件、耗时、结果、错误。

## 4. P-288 决策

- **D-288-1**：配置新增 `hooks`（enabled/dirs/events/timeout/on_error/allow_shell），
  支持包 `entry_points("researchclaw.hooks")`、`run_dir/hooks/` 与 `~/.researchclaw/hooks/`。
- **D-288-2**：执行顺序 = priority 升序 + 名称字典序；单 hook 超时默认 30s；
  `stage.pre` 默认 fail-open，可配 fail-closed；`stage.post/error` 必须 fail-open。
- **D-288-3**：Shell hook 归入既有 boundary registry；目录 allowlist、env allowlist、
  默认无网络；脚本内容 sha256 写入 `hooks.jsonl` 便于追溯。

## 5. P-289 决策

- **D-289-1**：`stage_verdict.json` 增加 `hooks` 摘要（执行数、失败数、阻断原因），
  不改变既有 verdict 判定。
- **D-289-2**：`explain` 文本视图显示每阶段 hook 数与最后一次失败；`--json` 输出完整记录。
- **D-289-3**：`EventLog` 增加只读订阅 API（基于 `read_after` 的增量游标），
  订阅者不得写事件、不得阻断阶段。

## 6. 观察项 O-1

LangGraph/LangChain 仅登记为观察项；触发条件与验收指标见 RESEARCH §4。
任何 PoC 必须是局部适配，不得替换 23 阶段治理内核。

## 7. 安全与确定性

- Hook 不能修改 `StageResult.status`、产物或门禁结论；需要改产物走 HITL EDIT。
- 所有 hook 执行有界：超时、最大输出、异常隔离；失败写入 `hooks.jsonl`。
- 默认关闭；打开后仍保持 code_version/config_hash 可追溯。

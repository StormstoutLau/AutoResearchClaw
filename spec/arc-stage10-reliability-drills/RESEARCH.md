---
id: arc-stage10-reliability-drills-RESEARCH
type: design
version: 1.0
status: verified
date: 2026-12-01
depends: [arc-p253-leftover-registry-REGISTRY, arc-stage10-runtime-reliability-CHECKLIST]
upstream: arc-p253-leftover-registry-REGISTRY
---

# 调研：B 站可靠性演练 R1/R3/R4/R9（P-255 / R-253b）

> **上游**：P-253 [REGISTRY §1](../arc-p253-leftover-registry/REGISTRY.md) 的 R-253b；判据来自 P-251 [CHECKLIST C-12](../arc-stage10-runtime-reliability/CHECKLIST.md)。
> **环境**：B 站 `scott-lau-GTR-Pro`（LAN `<B_STATION_HOST>`），部署快照 `arc-p255.tgz`（提交 `692aa05`），`~/arc-venv` Python 3.12.3。

## 1. 现状

| 事实 | 证据 |
|---|---|
| P-251 已实现 lease 身份、ready proof、orphan reconciler、exit_class 与 fencing | [P-251 IMPLEMENTATION §2](../arc-stage10-runtime-reliability/IMPLEMENTATION.md) |
| 本地单测覆盖身份/过期/orphan/fencing，但未在部署站执行 `kill -9`、并发 acquire、pending effect 幂等 | [test_runtime_reliability.py](../../tests/test_runtime_reliability.py) |
| B 站存在历史部署目录、`arc-venv` 与 p242 部署脚本；无 systemd 服务，按快照部署 | 站上 `~/AutoResearchClaw-main` / `~/p242-deploy.sh` |
| `reconcile_orphans` 的返回值恒为该次派生记录，幂等性以 `orphans.json` 去重为准 | [orphan.py](../../researchclaw/runtime/orphan.py#L52) |

## 2. 演练设计

| ID | 场景 | 判据 |
|---|---|---|
| R1 | 子进程持有 lease 后 `SIGKILL` | `reconcile_orphans` 产生 1 条 orphan；重复 reconcile 不追加；lease 不再 live |
| R3 | 同一存活 PID 的 `pid_start_time` 被篡改（模拟 PID 复用） | `is_lease_live` 为 false；产生 orphan |
| R4 | 两个进程同时 `acquire`（go 屏障同步） | 恰好一个 acquired、一个 LeaseBusy；ready proof 属 winner；下一 owner fencing=2 |
| R9 | pending effect 执行两次；毒副作用抛异常后再执行 | 健康 effect 只执行 1 次；毒 effect 首次 failed、二次不重放；pending 清空 |

## 3. 非目标

- 不重放完整 Stage 10（需要 LLM 端点与长时预算）；本批只验证运行时可靠性原语在 B 站的实际行为。
- 不改生产代码；新增的 `tools/reliability_drill/run_drills.py` 只读运行、使用独立 scratch run dir。
- 不做跨机 fencing 或容器内演练。

## 4. 验收

| ID | 判据 |
|---|---|
| A-1 | B 站快照可由 `git archive` 复现，记录 commit 与 tarball sha256 |
| A-2 | R1/R3/R4/R9 四项在 B 站全部 PASS，报告落盘 `probes/b-station-drills.json` |
| A-3 | R1 的 `orphans.json` 仅 1 条；重复 reconcile 不新增 |
| A-4 | R4 的 ready proof PID 与 winner 一致，third fencing=2 |
| A-5 | R9 健康 effect 只执行一次，毒 effect 不重放 |

---
id: arc-verification-hardening-roadmap-IMPLEMENTATION
type: design
version: 1.0
status: in-review
date: 2026-12-04
depends: [arc-verification-hardening-roadmap-DESIGN]
upstream: arc-verification-hardening-roadmap-DESIGN
---

# 实施计划：验证体系与运行治理（登记批，未实施）

> 本文件只登记计划，**没有代码改动、没有测试结果**。实施时各自另开批次。

## 1. P-281 门禁离线回放

| 文件 | 计划内容 |
|---|---|
| `tools/gate_replay/`（新） | 语料库、case schema、期望结果 |
| `researchclaw/replay.py`（新） | `--gates-only` 执行器，复用现有 validator/probe 纯函数 |
| `researchclaw/cli.py` | `replay` 子命令与 JSON 输出 |
| `tests/test_gate_replay.py` | 语料加载、确定性、期望差异 |

## 2. P-282 门禁精度与影子模式

| 文件 | 计划内容 |
|---|---|
| `researchclaw/gates/registry.py`（新） | 规则元数据、severity、shadow、门槛 |
| `researchclaw/gates/precision.py`（新） | TP/FP/FN 统计与 `gate_precision.json` |
| `researchclaw/experiment/validator.py` | 接入影子记录，不改变默认 critical |
| `tests/test_gate_precision.py` | 影子不阻断、门槛转正/降级 |

## 3. P-283 预算、进展与函数级修复

| 文件 | 计划内容 |
|---|---|
| `researchclaw/pipeline/code_agent.py` | 阶段预算、critical 签名进展判据、函数级修复切片 |
| `researchclaw/pipeline/stage_impls/_code_generation.py` | 同步修复协议与预算 |
| `researchclaw/config.py` | 阶段 token/时间/成本上限配置 |
| `tests/test_repair_budget.py` | 无进展停止、未知成本 abort、切片上下文 |

## 4. P-284 契约与门禁注册表

| 文件 | 计划内容 |
|---|---|
| `researchclaw/pipeline/contract_registry.py`（新） | blueprint 派生的单一契约注册表：文件、符号、签名/arity、角色、返回形态 |
| `researchclaw/pipeline/codegen_evidence.py` | 从 blueprint 派生契约注册表 |
| `researchclaw/pipeline/gate_registry.py`（新） | 门禁顺序、severity、exit_class |
| `researchclaw/pipeline/integration_probe.py` | 消费契约注册表 |
| `tests/test_gate_registry.py` | 顺序断言、单一真值源、迁移零行为变化 |

## 5. P-285 可复现与阶段判定

| 文件 | 计划内容 |
|---|---|
| `researchclaw/pipeline/repro_manifest.py`（新） | `deploy_manifest.json`：commit/tree hash/archive/config hash/模型 id；resume 版本拒绝 |
| `researchclaw/pipeline/stage_verdict.py`（新） | `stage_verdict.json` 聚合门禁、尝试、修复、根因、耗时/成本；`explain` 数据源 |
| `researchclaw/pipeline/runner.py` | 启动时写 manifest，每阶段结束写 verdict |
| `researchclaw/pipeline/step_journal.py` | `code_version` 折入 commit，保持 `<version>+<8 hex>` 形状 |
| `researchclaw/cli.py` | `explain` 只读命令；resume 版本冲突返回 1 |
| `tests/test_stage_verdict.py` | manifest、resume 拒绝、verdict 聚合、历史 run 不判红 |

## 6. P-286 隔离与协议画像（已实施）

| 文件 | 内容 |
|---|---|
| `researchclaw/experiment/isolation.py` | 策略解析、工作区快照/回滚、`isolation.json`、`protocol_profile.json`、协议选择 |
| `researchclaw/pipeline/stage_impls/_execution.py` | Stage 12 每 attempt 快照、失败回滚、隔离报告 |
| `researchclaw/pipeline/stage_impls/_code_generation.py` | 提示词使用实际网络策略；修复协议画像与连续失败切换 |
| `researchclaw/config.py` | docker `allow_network_full=false`/`data_read_only=true`/`snapshot_per_attempt=true` |
| `tests/test_isolation_profile.py` | 14 用例：默认无 full、快照回滚、越界写拒绝、画像与选择 |

## 7. 边界

- P-281..P-286 已实施。
- P-284 迁移期只登记现有门禁，不改变执行顺序与判定结果。
- P-285 历史 run 只在 `explain` 中生成最小 verdict（`legacy: true`），不回写、不判红。

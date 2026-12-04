---
id: arc-verification-hardening-roadmap-DESIGN
type: design
version: 1.1
status: in-review
date: 2026-12-04
depends: [arc-verification-hardening-roadmap-RESEARCH]
upstream: arc-verification-hardening-roadmap-RESEARCH
---

# 设计：验证体系与运行治理路线（P-281..P-286）

## 1. 总原则

- 先让门禁可离线验证、可度量，再谈新增门禁。
- 新规则默认影子模式；只有达到精度门槛才允许 critical。
- 所有修复回路必须有预算、进展判据和可解释的停止原因。
- 每批独立实施、独立验收；本文件只登记接口与边界。

## 2. P-281 门禁离线回放

| ID | 决策 |
|---|---|
| D-281-1 | 失败语料库 `tools/gate_replay/corpus/<case>/`：blueprint、生成文件、期望门禁结果 |
| D-281-2 | CLI `researchclaw replay <run_dir|case> --gates-only --json`，不调用 LLM/沙箱 |
| D-281-3 | 最小语料覆盖：签名漂移、scoping 假阳性、入口缺失、退化指标、probe 契约失败 |
| D-281-4 | 单 case < 30s，确定性输出；禁止网络与 wall-clock 依赖 |
| D-281-5 | 新增/修改门禁必须附带语料 case，CI 跑全语料并报告差异 |

## 3. P-282 门禁精度与影子模式

| ID | 决策 |
|---|---|
| D-282-1 | 规则注册表：id、severity、shadow、语料覆盖、precision 门槛 |
| D-282-2 | 影子模式只记录 `gate_shadow.jsonl`，不进入 critical |
| D-282-3 | 每次回放输出 `gate_precision.json`：TP/FP/FN、precision、unknown |
| D-282-4 | 转正条件：FP 率 <5% 且语料覆盖达标；否则保持 warn/shadow |
| D-282-5 | 存量规则先度量一轮；不达标者降级为 warn |

## 4. P-283 预算、进展判据与函数级修复

| ID | 决策 |
|---|---|
| D-283-1 | 阶段级 token/时间/成本上限；成本未知按保守上界并强制 abort |
| D-283-2 | 进展判据：critical 数下降或 critical 签名集合变化才算进展；连续两轮无进展 → `stop_reason=no_progress`。签名先抹掉行号；`repair_stop_after_rejections=0` 时同族预算一并禁用 |
| D-283-3 | 修复请求改为函数级切片（违规函数 + 契约 + 依赖签名），仅语法/截断才整文件 |
| D-283-4 | attempt ledger 记录 token、成本、时长、接受/拒绝；supervisor 消费 |
| D-283-5 | 停止/超预算写 `repair_budget.json` 与阶段 verdict |

## 5. P-284 契约与门禁注册表

| ID | 决策 |
|---|---|
| D-284-1 | 从 blueprint 派生单一契约注册表：文件、符号、arity、角色、返回形态 |
| D-284-2 | prompt、静态校验、probe、harness 共用注册表，禁止各自维护列表 |
| D-284-3 | 门禁注册表：id、顺序、severity、exit_class、shadow、owner |
| D-284-4 | 顺序断言：compile → entrypoint → symbol/signature → probe；注册表测试 |
| D-284-5 | 迁移期只登记现有门禁，不改变行为；后续新增门禁必须注册 |

## 6. P-285 可复现与阶段判定

| ID | 决策 |
|---|---|
| D-285-1 | run 启动写 `deploy_manifest.json`：commit、tree hash、tgz sha256、config hash、模型 id |
| D-285-2 | `code_version` = commit + 生成器 tree hash；resume 不一致拒绝续跑 |
| D-285-3 | 每阶段写 `stage_verdict.json`：门禁、尝试、接受/拒绝文件、根因、耗时/成本 |
| D-285-4 | `researchclaw explain <run>` 只读汇总，不重跑 |
| D-285-5 | 历史 run 只生成最小 verdict，不回溯判红 |

## 7. P-286 隔离与协议画像

| ID | 决策 |
|---|---|
| D-286-1 | 生成代码默认无网络、数据目录只读、每 attempt 工作区快照 |
| D-286-2 | `network_policy=full` 必须显式配置并写入 verdict |
| D-286-3 | 按模型记录 edit-protocol / whole-file 的成功率与拒绝原因 |
| D-286-4 | 协议选择取近期成功率；同一协议连续失败一次即切换或中止 |
| D-286-5 | 所有写入受 grant/audit 约束，禁止工作区外隐式写 |

实施结果：新增 `researchclaw/experiment/isolation.py` 统一策略解析、快照/
回滚、`isolation.json` 与 `protocol_profile.json`；Stage 10/12 接入；
`network_policy=full` 需 `allow_network_full=true` 显式开启，否则降级并记录。

## 8. 流程约定（问题 10）

- 现场止血通道：允许先合并最小修复，24h 内补齐 spec 与 digest；测试与 pre-commit 不降级。
- P-272/P-273 仍是评审闭环的唯一登记项，本路线图不重复立项。

## 9. 实施顺序与依赖

1. P-281 → P-282：先有回放与度量，后续门禁才可验证。
2. P-283 可与 P-282 并行；依赖 P-281 的语料做进展判据回归。
3. P-284 在 P-281/P-282 之后，统一契约与门禁注册。
4. P-285 独立，但应在 P-283 之后消费预算/停止原因。
5. P-286 最后，依赖 P-284 的注册表与 P-285 的 verdict。

## 10. 非目标

- P-281..P-286 均已实施；不改变既有门禁成功/失败语义。
- 不新增分支探索或评审面板实现（见 P-272/P-273/P-274）。

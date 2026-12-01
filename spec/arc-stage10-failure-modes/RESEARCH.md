---
id: arc-stage10-failure-modes-RESEARCH
type: design
version: 1.2
status: verified
date: 2026-12-01
depends: [arc-claude-science-reuse-DESIGN]
upstream: arc-claude-science-reuse-DESIGN
---

# 调研：B 站运行问题与 Stage 10 失效分类（P-246）

> **范围**：两轮补充调研的结论落档——① 逆向报告第 10 章（Run Frame / Grant / Boot）能否解决 B 站运行问题；② Stage 10 的 alignment 失败、探针误报、指标 0 的成因与修法。
> **性质**：T3 调研批，零代码；外部证据见 §7，仓内实测见 [probes/b-station-observations.json](./probes/b-station-observations.json)。

## 1. 结论

1. **第 10 章能解决约 70% 的“运行可靠性”问题**（孤儿/未知状态、重复 attempt、失败分类、证据可复算、PID 复用），**不能解决“生成质量”问题**（alignment、探针语义误报、指标 0）。
2. **三个 Stage 10 问题不是同一类**：alignment 是 LLM 语义判官，探针是测试 oracle，指标 0 是评测有效性；当前把它们串成一条门链，且让最不可靠的 LLM 判官先否决硬证据。
3. **最紧急的结构缺陷是门的顺序**：v3 的 alignment 判官先失败，探针与指标门根本没机会执行，随后整阶段重试 3 次，成本被重复支付。
4. **修复方案**：按 [DESIGN §7](./DESIGN.md) 的 W1–W6 执行——W1 门顺序/失败分级、W2 指标契约、W3 alignment 校准、W4 probe 三层、W5 B 站 boot/lease/orphan、W6 Frame/证据链；每条含改动面、验收、回滚开关。

## 2. B 站运行问题取证

| ID | 现象 | 证据 |
|---|---|---|
| B1 | Stage 10 单次 15,865.8s / 99 次调用；alignment 判官连续 2 次拒绝后，executor 整阶段重试 | `p242-stage10-v3.log`；[executor.py](../../researchclaw/pipeline/executor.py) `_call_with_retries` |
| B2 | lease 只有 `owner/pid/acquired_at/expires_at/fencing/released`；判活用 `is_pid_alive(pid)` | [lease.py](../../researchclaw/runtime/lease.py)；[supervisor.py](../../researchclaw/runtime/supervisor.py) |
| B3 | 探针在真实产物上的序列：P-240 坏产物 `dataset_none` → A-3 修复 `ok=true` → v3 类式 `data_entry` → 补 data `train` → 补 train 后 monitor 分数常数 | [b-station-observations.json](./probes/b-station-observations.json) |
| B4 | 指标 0 仍可通过证据门；门只校验 `METRIC_DEF` 名称 | [codegen_evidence.py](../../researchclaw/pipeline/codegen_evidence.py) `check_metric_consistency` |
| B5 | 遥测有 step/usage，但无 `exit_class`、`frame_id`、`attempt`、`orphaned` | `attempt_summary.json`、`llm_calls.jsonl`、`steps.jsonl` |

## 3. 第 10 章拆解与开源对照

| 报告机制 | 开源对应 | 社区结论 | 对 B 站的作用 |
|---|---|---|---|
| Run Frame 事件折叠 + `exit_class` | Temporal Event History / OpenLineage Run Cycle | 完成过的 Activity 重放不重跑；历史有 51,200 events / 50MB 上限，超限需 Continue-As-New [1][2][3] | 可复算报告与失败分类；**必须按 stage attempt 分帧**，否则长跑事件膨胀 |
| 心跳/僵尸检测 | Airflow zombie task、Prefect Crashed | 心跳超时判失败并重排；Prefect 默认 9 分钟无心跳判 `Crashed` [4][5][6] | 解决 `kill -9` 后状态不明；区分 `Crashed`/`orphaned` 与 `Failed` |
| 崩溃 worker 检测 | Dagster Run Monitoring | 官方提供检测并重启崩溃 worker；run retries 覆盖进程崩溃 [7][8] | 可借鉴“监控者 + 重启策略”，不必引入完整编排器 |
| Lease 字段 | Kubernetes Lease | `holderIdentity`、`leaseDurationSeconds`、`renewTime`、`leaseTransitions` [9][10] | 现有 lease 已有 fencing，缺 `boot_id + pid_start_time` |
| lost vs failed | Nomad Allocation | `prevent_reschedule_on_lost` 可标记 unknown 等待重连 [11] | 与 `orphaned` 语义一致；不要立即抢占 |
| 用户停止 vs 失败 | Ray `STOPPED`、MLflow `KILLED` | 均独立于 `FAILED` [12][13][14] | 手工 `pkill` 应记 `cancelled` |
| 终止原因枚举 | Argo phases/events、Dagster run monitoring | Argo 有明确 phases（Pending/Running/Succeeded/Failed/Error）与 `WorkflowTimedOut` 事件 [15][16]；Dagster 提供崩溃 run 检测与取消超时 [7] | 映射 `exit_class` |
| ready 证明 | systemd `READY=1` / `WATCHDOG=1` | 启动完成才 READY；超时未 ping 即 failed [17][18] | 替代“端口通即活” |
| fencing token | Kleppmann | 锁服务发单调 token，资源侧拒绝低 token 写入 [19] | 现有 fencing 需确认所有写路径校验 |
| 幂等重试 | Stripe Idempotency-Key | 同 key 重试返回首次结果 [20] | `(root_frame_id, attempt)` 唯一 + 产物内容寻址 |
| 运行时验证 | Runtime Verification（RV-LTL） | monitor 语义只区分「已满足/已违反/未定」，RV-LTL 把未定细化为 probably-true/presumably-false [21]；hard/soft 分级是本仓借鉴，非原文主张 | 探针 hard/soft/unknown 分层 |

## 4. 第 10 章对 B 站问题的判定

| B 站问题 | 机制 | 判定 |
|---|---|---|
| 整阶段重试风暴、重复 attempt | Frame + attempt 唯一 + exit_class | 可解决“可见/可控”，不减少模型失败 |
| `kill` 后状态不明 | boot_id + pid_start_time + ready_proof + orphaned | 可解决 |
| PID 复用误判活 | boot 身份替代 PID | 可解决 |
| 部署只能等 lease 过期 | ready proof + reconciler + pending_ops | 可解决“等待不可知”，TTL 保留兜底 |
| 失败无分类 | exit_class | 可解决 |
| 证据不可独立复算 | 事件折叠 + hash chain | 可解决，但要求写路径收敛 |
| 重复产物/清理残留 | 幂等键 + pending_ops | 可解决 |
| 长跑事件膨胀 | 无 | 会引入新问题，需分帧/快照 |
| alignment / 探针误报 / 指标 0 | 无 | 不解决（见 §5） |

## 5. Stage 10 三类失效

### 5.1 Alignment 失败

**现状**：判官是生成用同一个 LLM；main.py 截断到 12k，其余文件只给签名；缺省 `aligned=true`；失败后 2 次整项目重生成 + 整阶段重试（[\_code_generation.py](../../researchclaw/pipeline/stage_impls/_code_generation.py)）。

**外部证据**：LLM-as-judge 存在位置/冗长/自我增强偏差 [22][23]；G-Eval 用评分表 + CoT 提升一致性但仍非契约 [24]；代码审查在要求解释+修复时需求符合性漏报可升到 73–88% [25]；工业静态缺陷 LLM 过滤前误报可达 76% [26]。

**判定**：v3 判官给出的批评（`_try` 回退、条件无差异、未真正跑 LNN）看起来是真阳性，但当前无校准数据；设计风险是**软判官硬阻断 + 输入截断 + 自我偏好**。

### 5.2 探针误报

**现状**：硬断言覆盖 import、dataset 形状、train、monitor 分数有限/非常数（[\_check_scores](../../researchclaw/pipeline/integration_probe.py)）。已修 D-11/D-12/H-3/H-5/H-8/H-9。

**剩余误报源**：monitor 期待 `controls/hidden/adjoint` 而探针传原始 ds；可选依赖 import；小样本；`Config()` 需参；训练超时。v3 的 `FrechetAdjointLocalizer std=0` 属 harness 不匹配，不等于 monitor 必坏。

**外部证据**：测试 oracle 问题 [27]；变形测试用关系替代绝对 oracle [28]；flaky test 研究显示单次失败不足以判契约破裂 [29]；CodeT/Self-Debugging 证明执行反馈有效，但依赖可信测试 [30][31]；运行时验证的 monitor 语义只区分「已满足/已违反/未定」（RV-LTL 细化为 probably-true/false）[21]——「hard/soft/unknown 分级」是本仓借鉴，非原文主张。

### 5.3 指标 0

**现状**：只校验 `METRIC_DEF` 名称；不校验值/范围/基线/样本数；P-240 的 `_try` 吞异常返回 0 仍过门（[\_codegen_evidence.py](../../researchclaw/pipeline/codegen_evidence.py)）。

**外部证据**：ML 系统 silent failure（服务正常但质量退化）[32]；Goodhart 定律 [33]；规格博弈 [34]。

**判定**：0 可能是合法值（无 changepoint 时 F1=0），也可能是评测失败；必须用 `n_eval/baseline/source/non_degenerate` 区分。

## 6. 门顺序缺陷

当前顺序：**alignment（LLM 软判官）→ probe（硬契约）→ metric 门**。后果：

- v3 的 alignment 先失败，探针/指标门未执行；
- 判官看不到 helper 实现，无法发现 `get_dataset` 无 return；
- 软判官失败触发整阶段重试，3 小时成本重复。

建议顺序：硬结构 → 探针 hard → 指标契约 → alignment 软判官（最多一次定向修复，不整阶段重试）。

## 7. 验证实验（后续批次）

| ID | 数据 | 判据 |
|---|---|---|
| E1 alignment 校准 | P-240 坏产物、A-3 修复、v3 类式、健康 fixture | 判官 FPR ≤10%、FNR ≤20% 才可做硬门 |
| E2 探针变异测试 | 10 个注入缺陷（dataset None/readout/GMM/monitor 常数等） | 10/10 捕获 |
| E3 探针误报测试 | 5 个合法变体（类式、单参 monitor、slotted config、小样本、可选依赖） | 0 误报 |
| E4 指标静默失败 | 3 个 `_try` 吞异常 + 合法 0 + 正常非 0 | 3/3 拒绝，合法 0 放行 |
| E5 顺序回归 | v3 产物重放 | 探针与指标门必须有机会执行 |

## 8. 边界

- 本批零代码；不重跑 B 站；不修改 alignment/探针/指标门。
- 第 10 章的引用不意味着引入 Temporal/Argo；建议按 stage attempt 做轻量帧。
- 外部结论来自公开论文/文档；未对 Claude Science 做动态运行（见 P-245）。

## 9. 异构复审记录（v1.1）与修复方案（v1.2）

> v1.2：基于复审结论生成 Stage 10 修复方案 W1–W6，详见 [DESIGN §7](./DESIGN.md)；本节 v1.1 复审结论不变。

复审方式：换模型 + 独立子代理交叉核验。**结论：0 Major / 3 Minor，无幻觉数字**。

| 项 | 核验内容 | 结果 |
|---|---|---|
| 仓内锚点 | alignment 块（`llm.chat`/`max_tokens=1024`/默认 `aligned=true`/12k 截断/2 次重生成/blueprint 锚定）、alignment 先于 probe、`_call_with_retries`、lease 字段与 `_clear_stale_lease`、`_check_scores`/非有限重试、`check_metric_consistency` 仅名称、B1–B3 数字自洽 | 19 项全部属实 |
| 外部数字 | Temporal 51,200 events/50MB（警告 10,240/10MB）、Prefect 9min/180s/`PREFECT_FLOWS_HEARTBEAT_FREQUENCY`、Airflow zombie threshold 300s、FNR 73.2%(HumanEval)/87.9%(MBPP)、静态缺陷误报 76%(328/105)、Nomad `prevent_reschedule_on_lost`、Ray `STOPPED`、MLflow `KILLED`、K8s Lease 字段、Argo phases+`WorkflowTimedOut`、Kleppmann fencing、Stripe 幂等、MT-Bench §3.3 self-enhancement bias、G-Eval CoT、flaky 201/51、oracle problem、metamorphic testing、CodeT、Self-Debugging、silent failure、Goodhart、spec gaming | 逐条回源确认 |
| Minor-1 | §5.2/[21] 原文把「hard/soft 分级」归于运行时验证文献——RV-LTL 实际是有限轨迹三值/四值语义（已满足/已违反/未定 → probably-true/false） | 已修正：分级为本仓借鉴，非原文主张 |
| Minor-2 | §3 OpenLineage「六态」只列了五态 | 已补 OTHER |
| Minor-3 | §3 终止原因枚举归因含混 | 已改为：枚举属 Argo phases/events；Dagster 归崩溃检测与取消超时 |

## 10. 参考

仓内：[P-242 CHECKLIST](../arc-stage10-integration-probe/CHECKLIST.md)、[P-245 RESEARCH](../arc-claude-science-reuse/RESEARCH.md)、[probes/b-station-observations.json](./probes/b-station-observations.json)。

外部：

1. Temporal Event History: https://docs.temporal.io/encyclopedia/event-history/event-history-java
2. Temporal Continue-As-New: https://docs.temporal.io/develop/ruby/continue-as-new
3. OpenLineage Run Cycle: https://openlineage.io/docs/next/spec/run-cycle/
4. Airflow zombie task: https://airflow.apache.org/docs/apache-airflow/2.10.5/core-concepts/tasks.html
5. Airflow heartbeat timeout: https://airflow.apache.org/docs/apache-airflow/stable/troubleshooting.html
6. Prefect zombie flows: https://www.prefect.io/docs/v3/advanced/detect-zombie-flows
7. Dagster run monitoring: https://docs.dagster.io/deployment/execution/run-monitoring
8. Dagster run retries: https://docs.dagster.io/deployment/execution/run-retries
9. Kubernetes Lease API: https://kubernetes.io/docs/reference/kubernetes-api/coordination/lease-v1/
10. Kubernetes Leases: https://kubernetes.io/docs/concepts/architecture/leases/
11. Nomad lost allocation: https://discuss.hashicorp.com/t/allocation-lost-after-client-restart/61619/1
12. Ray JobStatus: https://docs.ray.io/en/latest/_modules/ray/dashboard/modules/job/common.html
13. Ray Jobs View: https://docs.ray.io/en/master/ray-core/ray-dashboard.html
14. MLflow RunStatus: https://mlflow.org/docs/latest/api_reference/java_api/org/mlflow/api/proto/Service.RunStatus.html
15. Argo fields: https://argoproj.github.io/argo-workflows/fields/
16. Argo workflow events: https://argoproj.github.io/argo-workflows/workflow-events/
17. systemd sd_notify: https://www.freedesktop.org/software/systemd/man/254/sd_notify.html
18. systemd.service WatchdogSec: https://www.freedesktop.org/software/systemd/man/latest/systemd.service
19. Kleppmann fencing: https://martin.kleppmann.com/2016/02/08/how-to-do-distributed-locking.html
20. Stripe idempotency: https://docs.stripe.com/api/idempotent_requests
21. Runtime verification: https://research.uni-luebeck.de/de/publications/runtime-verification-revisited/
22. LLM-as-a-judge: https://arxiv.org/pdf/2306.05685v1
23. Bias in LLM evaluation: https://arxiv.org/pdf/2306.05685v2.pdf
24. G-Eval: https://arxiv.org/pdf/2303.16634
25. Code review overcorrection: https://arxiv.org/pdf/2603.00539
26. Static bug false positives: https://dl.acm.org/doi/full/10.1145/3786583.3786910
27. Oracle problem: https://dl.acm.org/doi/10.1109/TSE.2014.2372785
28. Metamorphic testing: https://dl.acm.org/doi/abs/10.1145/3143561
29. Flaky tests: https://mir.cs.illinois.edu/farah/publications/fse14_flaky.pdf
30. CodeT: https://openreview.net/pdf?id=ktrw68Cmu9c
31. Self-Debugging: https://arxiv.org/pdf/2304.05128
32. Silent failure in ML systems: https://harvard-edge.github.io/cs249r_book_dev/vol1/14_ml_ops/14_ml_ops.html
33. Goodhart: https://arxiv.org/pdf/2002.08512.pdf
34. Specification gaming: https://deepmind.com/discover/blog/specification-gaming-the-flip-side-of-ai-ingenuity/

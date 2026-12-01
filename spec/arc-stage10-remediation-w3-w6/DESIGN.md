---
id: arc-stage10-remediation-w3-w6-DESIGN
type: design
version: 1.1
status: verified
date: 2026-12-01
depends: [arc-stage10-remediation-w3-w6-RESEARCH]
upstream: arc-stage10-remediation-w3-w6-RESEARCH
---

# 设计：Stage 10 W3–W6 修复方案（P-248）

> 本批只产出方案，零代码。W1/W2 已由 P-247 实施；以下每条均给出目标、决策、接口、改动面、红用例、验收与回滚。

## 1. 总览与批次

| 工作流 | 目标 | 主要改动面 | 建议批次 | 依赖 | 回滚 |
|---|---|---|---|---|---|
| W3 Alignment 校准 | 把 LLM 判官从硬门降为可校准软信号 | 新增 `pipeline/stage10_alignment.py`；`_code_generation.py` alignment 块；配置 | P-249 | P-247 gate_report | `stage10_alignment_judge=warn` |
| W4 Probe 三层 | 只让 hard_fail 阻断；monitor 输入协商；可选依赖分类 | `pipeline/integration_probe.py`；`_code_generation.py` probe 块 | P-250 | P-247 probe gate | `stage10_probe_layers=v1` |
| W5 B 站可靠性 | boot 身份、ready proof、orphaned、exit_class 桥接、pending ops | `runtime/lease.py`、`supervisor.py`、`exit_codes.py`、`outbox` 接线 | P-251 | P-247 exit_class | `lease_identity=pid` |
| W6 Frame/证据链 | 按 `(stage, attempt)` 折叠可复算 frame | 新增 `runtime/frame.py`；事件/attempt/gate 投影；CLI | P-252 | P-247 gate_report（可与 W5 并行） | `run_frame=off` |

顺序：W3 与 W4 可并行；W5 可与 W3/W4 并行；W6 依赖 P-247 的 gate_report 与 `StageResult.exit_class`（后者已存在，含 [AttemptRecord.exit_class](../../researchclaw/runtime/attempt.py#L95)），因此 **W6 可与 W5 并行**；仅 orphaned/lease 事件的帧投影依赖 W5 先落地。

## 2. W3 Alignment 校准

### 2.1 目标

把「同模型 + 12k 截断 + 缺省 aligned=true」的单一布尔判官，拆成 A1 确定性检查、A2 结构证据、A3 校准后的评分表；在 E1 通过前保持软门。

### 2.2 决策

| ID | 决策 | 被拒替代 | 理由 |
|---|---|---|---|
| D-W3-1 | A1 硬检查为纯函数：topic 技术名、**blueprint 声明符号**（`declared_symbols`）、条件数、**探针契约名核心调用**（data：`get_dataset/load_dataset/make_dataset/build_dataset`；train：`train_model/fit_model/train`；monitor：`fit_calibration+score`）。任一缺失直接 `misaligned` 并带 code，不调用 LLM | 固定「get_dataset/train_model/evaluate_monitor/set_seed」四名清单 | `evaluate_monitor`/`set_seed` 非仓内契约名（探针白名单为 [TRAIN_NAMES](../../researchclaw/pipeline/integration_probe.py#L107)），固定清单会对未声明这些符号的项目误报 |
| D-W3-2 | A2 证据包含核心钩子的**函数体**（不只签名）、数据源、指标名、条件列表；按文件预算截断并打确定性标记 | 继续只给签名 | v3 的 `get_dataset` 无 return 正是因为判官看不到函数体 |
| D-W3-3 | A3 使用 `build_reviewer_llm(config)`；`reviewer_model` 为空时回退生成模型，但记 `judge_independent=false`，verdict 最高只能到 warn | 继续用生成模型硬判 | 降低自我增强偏差；回退时不能假装独立 |
| D-W3-4 | A3 输出严格 JSON：`verdict`（aligned/misaligned/unknown）、四维评分、anchors、reason；解析失败一律 `unknown` | 缺省 `aligned=true` | 缺省放行是 P-240 的直接原因 |
| D-W3-5 | `misaligned` 最多一次定向修复（带 A1/A2 锚点）；修复后重判一次，失败只记 gate，不整阶段重试 | 2 次整项目重生成 | P-247 已取消整阶段重试，W3 继续收窄修复范围 |
| D-W3-6 | E1 校准通过前 `stage10_alignment_judge=warn`；达标后才允许 `hard` | 直接上硬门 | P-246 E1：FPR≤10%、FNR≤20%、unknown≤20% |
| D-W3-7 | 报告写 `alignment_report.json`：hard_failures、judge、reviewer 模型、prompt/response sha、rubric 版本、校准集 id | 只写日志 | 判官决策需可复算、可审计 |

### 2.3 接口

```python
# researchclaw/pipeline/stage10_alignment.py
@dataclass(frozen=True)
class AlignmentReport:
    verdict: str            # aligned / misaligned / unknown
    hard_failures: list[dict]
    anchors: list[str]
    judge: dict
    independent: bool
    rubric_version: str

def hard_checks(topic, files, blueprint, exp_plan) -> list[dict]: ...
def collect_evidence(files, blueprint) -> str: ...
def judge(topic, evidence, reviewer_llm, *, rubric_version) -> dict: ...
def decide(report, *, mode: str) -> str: ...
```

### 2.4 改动面

- 新增 `researchclaw/pipeline/stage10_alignment.py` 与 `tests/test_stage10_alignment.py`。
- `_code_generation.py` 的 alignment 块改为调用 `hard_checks → collect_evidence → judge → decide`；gate `alignment` 记录 verdict/anchors/code。
- `config.ExperimentConfig.stage10_alignment_judge: str = "warn"`；复用人机配置 `llm.reviewer_model`，不新增模型字段。
- **开关组合**：`stage10_gate_order_v2=True`（P-247）时 alignment 持久失配已是软 gate；`stage10_alignment_judge` 在其上进一步细分 verdict。优先级矩阵：`gate_order_v2=False`（legacy）→ `alignment_judge` 强制退化为 `warn`（legacy 的 FAILED+整阶段重试语义优先，避免旧重试路径叠加新判官）；`gate_order_v2=True` → 按 `alignment_judge` 生效（`warn` 默认 / `hard` 需 E1 达标）。
- 校准集与工具：`tools/alignment_calib/`（20 个标注产物 + 指标计算），数据来源 P-240 坏产物、A-3 修复、v3 类式、健康 fixture。

### 2.5 红用例与验收

| 用例 | 输入 | 期望 |
|---|---|---|
| E1-a | 健康 fixture | aligned，hard_checks 0 失败 |
| E1-b | P-240 坏产物 | misaligned，锚点指向缺失的数据/训练入口 |
| E1-c | A-3 修复产物 | aligned（不因 helper 摘要误判） |
| E1-d | v3 类式（monitor 常数、条件无差异） | misaligned，条件数/核心调用有硬锚点 |
| E1-e | 判官返回非 JSON | unknown，不做硬门 |
| E1-f | 20 个标注集 | FPR≤10%、FNR≤20%、unknown≤20% 才可切 `hard` |

**回滚**：`stage10_alignment_judge=warn`（默认）；`judge` 不可用时只记 unknown，不阻断。

**风险**：20 个标注样本不足 → 保持 warn；reviewer 未配置 → `judge_independent=false` 且 verdict 不升级为 hard。

## 3. W4 Probe 三层

### 3.1 目标

把「任意 probe 失败都硬杀」改为三层：`hard_fail`（契约破裂）、`soft_warn`（可疑但可继续）、`unknown`（语义无法判定）；只有 hard 阻断 Stage 10。

### 3.2 决策

| ID | 决策 | 被拒替代 | 理由 |
|---|---|---|---|
| D-W4-1 | `ProbeResult` 增 `layer`（hard_fail/soft_warn/unknown）与 `code`；`ok = layer != "hard_fail"`，缺省 `hard_fail` 保证旧行为安全 | 用 `ok` 继续二值 | 调用方需要区分「可继续」与「需修复」 |
| D-W4-2 | 导入项目模块失败、dataset None、X 非二维、X 非有限、y_next 长度不符、train 入口缺失/抛异常 → hard_fail | 全部 soft | 这些是确定性契约破裂 |
| D-W4-3 | 无 monitor、样本低于 `probe_min_samples`、可选依赖缺失 → soft_warn；monitor 常数：**同一次 `run_probe` 内对同一 monitor 采样两次**（两次独立 `score` 调用），两次均常数 → hard_fail，仅首次常数 → soft_warn；计数器不跨进程持久化 | 首次常数即 hard | P-246 D-6：单次 flake 不应判死；「连续」窗口取单次 probe 内复测，可判定、无跨进程状态 |
| D-W4-4 | 可选依赖按 `ModuleNotFoundError.name` 白名单记 soft_warn；白名单外或项目模块导入失败仍 hard_fail | 所有 ImportError 都 hard | v3 的可选依赖曾误杀 |
| D-W4-5 | monitor 输入协商：生成侧可提供 `build_monitor_inputs(config, ds, model)`；有则用返回值。无协商函数时的 **unknown 判据为异常规则表**（类型+消息模式）：`KeyError/IndexError/ValueError` 且消息含 shape/length/window/missing key 类模式 → `unknown`；`TypeError/AttributeError/AssertionError` 及其余异常 → `hard_fail`；E2/E3 红用例绑定该表。unknown 时不再用原始 ds 硬调 | 继续传原始 ds；或把一切非签名错误都判 unknown | v3 的 `score() constant` 是 harness 不匹配；规则表防真缺陷（TypeError/断言）被吸入 unknown 漏杀 |
| D-W4-6 | 调用层：hard 才触发一次修复并 FAILED；soft/unknown 写探针报告 + gate warn，继续执行 | 任何失败都修复 | 避免把语义未知误判为代码损坏 |
| D-W4-7 | 报告 schema v2（仍写现有 [integration_probe.json](../../researchclaw/pipeline/integration_probe.py#L778)）：layer/code/detail/steps/stats/monitor_inputs/attempt | 另起新文件名 | 文件名沿用现状，schema 内增字段，消费方按字段探测版本 |

### 3.3 接口

```python
# researchclaw/pipeline/integration_probe.py
ProbeResult.layer: str      # hard_fail / soft_warn / unknown
ProbeResult.code: str       # dataset_none / train_raises / monitor_constant_2 / ...

def classify_exception(exc: BaseException) -> tuple[str, str]: ...   # 按规则表
def build_monitor_inputs(modules, config, ds, model) -> dict | None: ...
def run_probe(exp_dir, *, timeout_sec=180, min_samples=64, layers: str = "v1") -> ProbeResult: ...
```

> 签名照实现状：现有 [run_probe](../../researchclaw/pipeline/integration_probe.py#L750) 为 `(exp_dir, *, timeout_sec=180, min_samples=64)`，调用点传 `timeout_sec`（[_code_generation.py](../../researchclaw/pipeline/stage_impls/_code_generation.py#L3179)）；`layers` 为新增 kw-only 参数，默认 `v1` 保持旧行为。

### 3.4 红用例（E2/E3）

| 类型 | 用例 |
|---|---|
| E2 注入缺陷（10） | data 入口缺失、dataset None、X 非二维、X 非有限、y_next 长度错、train 入口缺失、train 抛异常、monitor 非有限、monitor 连续常数、模块 import 损坏 |
| E3 合法变体（5） | 类式 dataset、单参 monitor、slotted config、小样本（≥min 但异常小）、缺可选依赖 |

**验收**：E2 10/10 捕获；E3 0 个 hard 误报；soft/unknown 不阻断；`unknown` 在 fixture 中 ≤20%。

**回滚**：`stage10_probe_layers` 默认 `v1`（完全旧行为：二值硬判、常数一次即杀），`v2` 启用三态与 D-6 阈值变更——满足「默认旧行为」约束；`stage10_monitor_constant_threshold=1` 可在 v2 内单独恢复旧行为。

## 4. W5 B 站可靠性

### 4.1 目标

解决 kill 后状态不明、PID 复用误判、ready 不可证、orphaned 与 failed 混淆、pending ops 重放；复用现有 lease/supervisor/outbox/event log，不引入编排器。

### 4.2 决策

| ID | 决策 | 被拒替代 | 理由 |
|---|---|---|---|
| D-W5-1 | lease 增 `boot_id` 与 `pid_start_time`；判活 = PID 存活且 `pid_start_time` 匹配；不匹配视为已死，可回收 | 继续只看 PID | PID 复用会把新进程误判为旧 worker |
| D-W5-2 | `boot_identity()` 平台适配：Linux 读 `/proc/<pid>/stat` 第 22 字段（starttime；解析需处理 comm 字段含空格/括号的陷阱——按最后一个 `)` 切分）+ `/proc/sys/kernel/random/boot_id`（容器内为宿主内核级、同节点稳定；gVisor 等沙箱可能缺失）；Windows 用 `OpenProcess + GetProcessTimes` 创建时间（与现有 [is_pid_alive](../../researchclaw/runtime/lease.py#L251) 同法，ctypes 可行）；取不到时返回 `("", "")` 并**不回收** | 取不到就按死处理 | 身份不可证时应 fail-safe |
| D-W5-3 | ready proof：**worker 进程**在进入主循环（lease 获取成功、首个阶段开始前）写 `ready.json`（boot_id/pid/stage/attempt/ready_at）；supervisor 在 `proc.wait()` 期间不阻塞、于 worker 退出后读 `ready.json` 的 mtime 记录 ready 时长（spawn 后轮询为可选增强）；ready proof 是**部署侧健康信号与回收依据**，**不改变 `acquire()` 的过期接管语义**（fencing 单调接管保留，[lease.py#L181-L190](../../researchclaw/runtime/lease.py#L181-L190)） | 端口通即认为就绪；或为防重复启动修改 acquire | 端口通不代表阶段就绪；改 acquire 会破坏既有 fencing 语义 |
| D-W5-4 | orphaned 是**派生状态**，不改写 `StageStatus`：lease 过期/身份不匹配且无终态事件 → `orphaned`；启动时 reconciler 扫描并写 `orphans.json` | 把 orphaned 记成 failed | P-246 D-12：orphaned ≠ failed，避免污染失败率与重试 |
| D-W5-5 | 启动恢复顺序：`reconcile_orphans(run_dir)`（新增，含 boot 身份校验）→ supervisor 既有 `_clear_stale_lease`（保留为单 run 内快速路径，P-251 内补身份校验）→ `outbox.run_pending` 处理 effect.queued/done → 再决定 resume/cancel；pending effect 用现有幂等 key | 新建 pending_ops 队列 | `outbox.py` 已是 event-log 派生队列，重复建会分叉真值 |
| D-W5-6 | `exit_codes` 新增 `classify_result(result)`：**判别顺序** = ① `StageResult.exit_class` 精确匹配映射表 ② `AttemptRecord.exit_class` ③ 回退 `classify_error` 文本匹配。映射：`infra/server/capacity`→75（**预留**：P-247 尚无产出点）、`alignment_quality/probe_contract/metric_invalid/hard_contract/policy_denied`→65（**预留**：`policy_denied` 无产出点）、config→78、revoked→77、paused→85、`None`/unknown→75（兼容：`should_retry(None)=True` 且 75=retryable，自洽） | 继续按错误文本猜 | P-247 已给出可机读分类，文本匹配会误判；词表判别顺序防混用两套枚举 |
| D-W5-7 | fencing 校验落点收敛为 **`EventLog.append` 与 `stage_events` 写路径**：append 前用既有 [check_fencing](../../researchclaw/runtime/lease.py#L246)（当前全仓零调用）拒绝低于已见最高 token 的写入；gate_report/probe/metric_scan 等阶段内报告写盘**不在该范围**（单写者由 lease 保证） | 「所有事件写入」统一校验；或由各写路径自行校验 | 现状 EventLog.append 收 fencing 参数但不校验；阶段报告不走 EventLog，单写者模型下重复校验是伪需求 |

### 4.3 接口

```python
# researchclaw/runtime/lease.py
@dataclass(frozen=True)
class Lease:
    ...  # 既有字段
    boot_id: str = ""
    pid_start_time: str = ""

def boot_identity(pid: int) -> tuple[str, str]: ...   # (boot_id, start_time) or ("", "")
def is_lease_live(lease: Lease) -> bool: ...
# is_lease_live = not released and not expired and pid alive
#                  and (lease 身份 unknown 或与 boot_identity(pid) 匹配)

# researchclaw/runtime/orphan.py
def reconcile_orphans(run_dir, *, now=None) -> list[dict]: ...
# 职责划分：reconcile_orphans = 跨 run/启动时的全量扫描（含身份校验），
# 派生 orphans.json；supervisor._clear_stale_lease = spawn 前单 run 快速路径
# （P-251 内补「身份不匹配才回收」，与 reconcile 结论一致）。

# researchclaw/runtime/exit_codes.py
def classify_result(result) -> ExitClass: ...   # exit_class → AttemptRecord → 文本回退
```

### 4.4 红用例（B 站演练）

| ID | 场景 | 期望 |
|---|---|---|
| R1 | `kill -9` worker 后重启 | lease 身份不匹配 → orphaned；不重复计为 failed |
| R3 | PID 被新进程复用 | `pid_start_time` 不匹配 → 不误判活 |
| R4 | 并发部署/重复启动 | 第二次 `acquire` 被 `LeaseBusy` 拒或接管后 fencing 单调；ready proof 用于判断启动完成，不作为抢锁条件 |
| R9 | 阶段中崩溃后 pending effect | `run_pending` 幂等完成或显式失败，不重复副作用 |

**验收**：四项演练通过；orphaned 不计入 failed；ready proof 可验；EventLog/stage_events 写路径拒绝低 fencing token。

**回滚**（缺省值）：`lease_identity=pid`（缺省，旧行为）、`orphan_state=off`（缺省，只记录不派生）、`ready_proof=off`（缺省，不要求 ready）——三者均为 opt-in 灰度。

**风险**：Windows 无 `/proc` → 使用 `GetProcessTimes`；仍取不到时保持不回收（fail-safe），ops 需人工确认。

## 5. W6 Frame/证据链

### 5.1 目标

在现有 hash-chained event log 之上，按 `(stage, attempt)` 折叠出可复算的 `run_frame.json`，把 gate/exit_class/产物摘要/证据锚点收进同一帧；不复制真值源。

### 5.2 决策

| ID | 决策 | 被拒替代 | 理由 |
|---|---|---|---|
| D-W6-1 | frame 是 `events.jsonl` + `attempts/` + `stage_events.jsonl` + **stage 目录 `gate_report.json`** 的**纯投影**，按 `(stage, attempt)` 一帧 | 另写一套事件/状态 | event log 已是唯一真值源（G1a I-1） |
| D-W6-2 | 帧字段：stage/attempt/status/exit_class/started_at/ended_at/elapsed/gates/artifacts（path+sha256+bytes）/evidence_refs/parent_attempt/event_seq_range。**哈希限流**：仅对 `evidence_refs` 内文件与 ≤50MB 的产物计算 sha256，超限产物记 `{path, bytes, sha: "skipped"}` | 全量哈希所有产物 | stage-12 sandbox 产物可达 GB 级，全量哈希代价不可接受 |
| D-W6-3 | `frame_digest = sha256(canonical(frame without digest))`；`verify_frame` 重算并与落盘值比较 | 只写不验 | 防篡改/防手改 |
| D-W6-4 | 事件量沿用 event_log 的分段/配额/摘要；帧只在阶段边界落盘；重复构建幂等 | 每事件一帧 | 避免 Temporal 式历史膨胀 |
| D-W6-5 | Grant 内容哈希（P2，最后做）：写盘前记录允许路径与内容 sha256，写路径校验；失败记 `grant_denied` | 先做 Grant 再做 Frame | 依赖帧的产物摘要 |
| D-W6-6 | CLI：`researchclaw frame --verify <run_dir>`；可从归档段重建帧 | 只提供 Python API | 运维/审计需要可执行入口 |
| D-W6-7 | **gate 记录补 attempt 维度**：W6 批次内为 `record_gate` 增加可选 `attempt` 参数（向后兼容，缺省 None），W1 各调用点传入当前 attempt；历史无 attempt 的记录在折叠时归入该 stage 的 latest attempt | 假定 gate_report 已带 attempt | 现状 record_gate 追加到 stage 目录同一文件且不带 attempt（[stage10_gates.py](../../researchclaw/pipeline/stage10_gates.py#L67)），stage 目录跨 attempt 复用，按 (stage, attempt) 折叠必须先补维度 |

### 5.3 接口

```python
# researchclaw/runtime/frame.py
FRAME_NAME = "run_frame.json"

def fold(run_dir, stage: int, attempt: int) -> dict: ...
def build_frame(run_dir, stage: int, attempt: int) -> dict: ...
def verify_frame(run_dir, stage: int, attempt: int) -> bool: ...
```

### 5.4 红用例（F2/F4/F9/F10）

| ID | 场景 | 期望 |
|---|---|---|
| F2 | 从 events 重建报告 | frame_digest 与落盘一致 |
| F4 | 重复构建同一 attempt | 幂等，无重复帧/无 seq 漂移 |
| F9 | 阶段中 kill | 无完整帧或 `incomplete` 标记，绝不伪造 completed |
| F10 | 事件段被滚动/截断 | verify 报告 gap/不可复算，不返回假通过 |

**验收**：同一 run 连续重建 3 次 digest 一致；手改任一事件 → verify 失败；帧构建不改变 events；滚动段可重建。

**回滚**：`run_frame=off`（默认先 read-only）；`frame_verify=warn` 只报告不阻断。

## 6. 依赖与落地顺序

```text
P-247 W1/W2 (done)
  ├─ P-249 W3 alignment ──┐
  ├─ P-250 W4 probe ──────┤ 可并行
  ├─ P-251 W5 reliability ┘
  ├─ P-252 W6 frame（与 W5 并行；仅 orphaned/lease 帧投影依赖 W5 先落地）
  └─ P-253 W2 残项（METRICS_JSON/canary/独立复算/证据门调契约；无依赖，可提前）
```

- W3/W4 只改 Stage 10，可同批联调；建议先 W3（判官不再硬杀）再 W4（探针分层）。
- W5 可独立在 B 站演练；不依赖 W3/W4 的代码。
- W6 的基础字段（exit_class/gate_report）已由 P-247 提供，可与 W5 并行启动；orphaned/lease 相关帧字段在 W5 合入后补投影。
- P-253 为 W2 残项收口，与 W3–W6 无依赖。

## 7. 非目标与遗留归属

- 不引入 Temporal/Argo/完整工作流引擎。
- 不改变 P-247 的 W1/W2 语义与开关（`stage10_gate_order_v2`/`stage10_metric_contract` 保持不变）。
- 不把 W3 判官在 E1 未达标前升级为硬门。
- 不在本方案批实现代码或部署 B 站。
- **遗留归属（W2 残项，P-248 明确接走）**：P-246 D-8/D-9 中尚未落地的 METRICS_JSON 生成侧提示、canary 非 0 校验、Stage 11/12 独立复算、`evaluate_stage10_evidence` 接入 `validate_metrics`（现仍只验名称的 [check_metric_consistency](../../researchclaw/pipeline/codegen_evidence.py#L488)）——建议单独立项 **P-253（W2 残项收口）**，与 W3–W6 无依赖，可提前。

## 8. 验收（本方案）

见 [RESEARCH §5](./RESEARCH.md) A-1..A-6：每条 W 有决策/接口/改动面/红用例/验收/回滚；W5 复用 outbox/lease/event log；W6 为投影；批次依赖明确；零代码。

> **v1.1**：按 [RESEARCH §6](./RESEARCH.md) 异构复审修订——7 Major（probe 默认灰度、unknown 规则表、常数窗口定义、W2 遗留归属、ready proof 语义、fencing 校验落点、gate attempt 维度）与 10 Minor 全部落档；开关统一 `stage10_` 前缀（W3/W4）并列出 W5/W6 缺省值。

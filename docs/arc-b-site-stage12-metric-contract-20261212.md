# B 站 Stage 12 metric 契约取证记录（2026-12-12）

> **性质**：Layer-0 现场取证，零代码 / 零门禁变更。本文只记录事实、根因与待立项范围，不新增实施承诺。
> **范围**：B 站（`scott-lau-GTR-Pro.local`）run 目录 `~/arc-runs/g7-baseline-p346`，Stage 12（EXPERIMENT_RUN）在 2026-12-12 的首次执行与两次探路。
> **证据来源**：`stage-12/stage_verdict.json`、`stage-12/metric_contract.json`、`stage-12/runs/{results.json,sandbox/_project_1/results.json}`、三份现场备份 `stage-12.bak-metric-invalid-1/` 与 `stage-12.bak-probe2/` 内的 `runs/run-1.json`、`stage-09/exp_plan.yaml`、`stage-10/metric_source.json`、`stage-11/metric_expectation{,.orig}.json`、`p348-stage12*.stdout`、`p348-stage12*-probe*.log`、`p348-audit-2a-replay.stdout`，以及本地源码锚点复读。
> **边界**：① 单一 run、单一 topic；② 探路只改配置副本与 run 目录内文件，未改远端源码树；③ 不评价 topic 的科学价值，也不评价指标数值的合理性。

---

## 0. 结论摘要

1. **Stage 12 首次执行 7.886 s 失败，`exit_class=metric_invalid`**，根因不是实验代码：同一次运行里 `run-1.json` 为 `status=completed` / `returncode=0` / `7.758 s`，且从 stdout 解析出 **226 个指标键**。**代码跑通、指标也有，是门禁没找到它要找的那个名字。**
   - 引用路径提示：该 `7.758 s` 的首跑原件已随失败现场移入 `stage-12.bak-metric-invalid-1/runs/run-1.json`；现行 `stage-12/runs/run-1.json` 已被探路 2b 覆盖为 `7.732 s`。
   - 读数口径须分开看：`f1=0.0909` 取自**条件路径键**（`hidden_state_tau_kl_monitor|…/f1`）；**顶层 `f1` 在两次运行中均为 `0.0`**；`precision=0.0476` / `recall=1.0` / `detection_delay=1.0` / `false_alarm_rate=0.194` 取自 `runs/sandbox/_project_1/results.json` 的 seed 层（`seed_0`）。三者来源不同，不可混列为同一组读数。
2. **指标名来自配置，不来自计划**：`_execution.py` 把 `config.experiment.metric_key` 直接传给 `validate_metrics`，而 [config.py](../researchclaw/config.py) 的默认值是**字面量** `"primary_metric"`、`"minimize"`；B 站 `config.g7-field.yaml` 的 `experiment:` 段未设置这两项 ⇒ 永远拿 `primary_metric` 去真实指标里找，必然 `metric_missing`。
3. **`stage-11/metric_expectation.json` 全 null 是「下游症状」，不是原因**：`write_metric_expectation` 在 LLM 调用**之前**执行，输入是 `stage-09/exp_plan.yaml`；而该文件的 `metrics:` 是**复数键 + 字符串列表**，`parse_metric_expectation` 只认单数键 `primary_metric / metric_key / metric`，因此解析为 `None`。
4. **两次探路给出二值判定**：① 手写 `metric_expectation.json` 为 `{"metric": "f1"}` → **仍失败，错误逐字相同**，证明该字段不参与指标名解析；② 配置副本加 `metric_key: f1` + `metric_direction: maximize` → **PASS**（`metric_contract` gate pass，7.827 s）。阻塞点由此唯一确定。
5. **影响面是系统性的**：`config.g7-field.yaml` 是全场景共用的一份，**没有按 topic 设置 metric_key 的机制**；任何 run 只要走到 Stage 12 就会在此静默失败。历史 `stage-12.bak-*` 全是空壳、无 verdict，与本结论一致——Stage 12 在该 run 上从未成功过。
6. **建议立项 P-348（范围已收缩）**：只修契约解析链路（`exp_plan` 显式声明 > `expectation.metric` > `config.metric_key`，方向同理，Stage 09 出口 fail-fast），**不需要动 Stage 10 生成链**——探路已证明实验质量本身正常。

---

## 1. 现场与时间线

| 时刻（B 站本地，UTC+8） | 事件 |
|---|---|
| 16:20:56 | Stage 12 启动（`--from-stage EXPERIMENT_RUN --to-stage EXPERIMENT_RUN`，源码用 `~/arc-p346-src` + `PYTHONPATH`） |
| 16:21:04 | 失败：`metric 'primary_metric' not found in results`；`metric_n_eval: no numeric evaluations found`，7.886 s |
| 16:23:04 | 探路 1 启动（手写 `metric_expectation.json`） |
| 16:23:11 | 仍失败，错误与首次**逐字相同** |
| 16:25:17 | 探路 2 启动（配置副本 `metric_key=f1` / `metric_direction=maximize`） |
| 16:25:25 | **PASS**：`metric_contract` gate pass，7.827 s，`Pipeline complete: 1/1 stages done, 0 failed` |

- Stage 11 于 2026-12-12 01:37Z 通过（见 [arc-b-site-housekeeping-20261212.md](arc-b-site-housekeeping-20261212.md) §6.1），故本次 Stage 12 是**首次在「stage-10 已通过 + stage-11 已通过」状态下执行真实实验**。
- 运行方式沿用已验证的零侵入路径：`~/arc-p346-src`（自 `arc-p346.tgz` 解包）+ `PYTHONPATH`，绕过 `code_version` 的「混合生成器」拒绝；宿主 `~/AutoResearchClaw-main`（P-347 版本）未被修改。

---

## 2. 失败事实

### 2.1 verdict

```json
{ "stage": 12, "stage_name": "EXPERIMENT_RUN",
  "status": "failed", "verdict": "fail", "exit_class": "metric_invalid",
  "root_cause": "Metric contract failed: metric_missing: metric 'primary_metric' not found in results; metric_n_eval: no numeric evaluations found",
  "gates": [{ "gate": "metric_contract", "status": "fail", "exit_class": "metric_invalid" }],
  "elapsed_sec": 7.886, "tokens": 0 }
```

> **`attempts` 口径**：verdict 中 `attempts` 在本 run 三次执行依次为 **5 / 6 / 7**（首跑 / 探路 1 / 探路 2b），每执行一次 +1，是 **run 级全局计数器**，不等同于「本次重试了几次」——三次的 `repair.rounds` 均为 0、`repair.accepted/rejected` 均为空，即**没有任何一次重试发生过**。

### 2.2 metric_contract.json

```json
{ "ok": false, "values": [],
  "failures": [
    { "code": "metric_missing", "detail": "metric 'primary_metric' not found in results" },
    { "code": "metric_n_eval",  "detail": "no numeric evaluations found" } ] }
```

`values` 为空是**连带结果**：`metric_key` 在结果里不存在 ⇒ 收集不到数值 ⇒ 同时触发 `metric_n_eval`。

### 2.3 实验实际输出（反证）

| 文件 | 关键读数 |
|---|---|
| `stage-12.bak-metric-invalid-1/runs/run-1.json`（**首跑原件**） | `status=completed`、`returncode=0`、`elapsed_sec=7.758257…`、`timed_out=false`、`mode=sandbox` |
| `stage-12.bak-probe2/runs/run-1.json`（探路 1 原件） | 同上，`status=completed`、`returncode=0`（失败由契约侧产生，非执行侧） |
| `stage-12/runs/results.json`（现行 = 探路 2b） | `source=stdout_parsed`，**226** 个指标键；顶层 `f1=0.0`、`pilot_final_loss=0.599377`；条件路径键 `hidden_state_tau_kl_monitor\|…/f1=0.0909` |
| `stage-12/runs/sandbox/_project_1/results.json` | 结构化结果：**3** 个 monitor（`hidden_state_tau_kl_monitor` / `frechet_adjoint_monitor` / `hierarchical_tau_kl_frechet_monitor`）× 条件 × `seed_0..2`，每 seed 六键 `f1 / precision / recall / detection_delay / false_alarm_rate / n_predictions`；`seed_0.f1=0.0`（示例条件） |

结论：实验侧成功，契约侧误判。

**探路 2b（pass）的数值面**（`stage-12/metric_contract.json`）：`ok=true`、`failures=[]`、`values` 含 **145** 个 f1 值，其中大量为 `0.0`，非零值集中在 `0.0769–0.1176`。两点含义：

- pass 侧同样把**顶层退化的 `f1=0.0` 与条件路径的非零值混收**——名称归一（P-348 项 4）若不区分层级，退化零值会污染评估。
- `values` 非空即满足契约，故 pass 只证明「名字对上了」，不证明「指标质量达标」。

---

## 3. 两次探路（二值判定）

| # | 改动 | 期望 | 实际 | 判定 |
|---|---|---|---|---|
| 1 | 把 `stage-11/metric_expectation.json` 改写为 `{"metric": "f1", "direction": "higher", ...}` | key 变为 `f1` | 错误**逐字相同**，仍为 `metric 'primary_metric'` | `expectation.metric` **不参与**指标名解析 |
| 2a | 配置副本 `metric_direction: higher` | 通过 | 配置校验直接拒绝：`Invalid experiment.metric_direction: higher`（现场 stdout 已被 2b 同路径覆盖；独立审查阶段已重放再生，见 `p348-audit-2a-replay.stdout`） | 合法值只有 `minimize` / `maximize`（[config.py](../researchclaw/config.py) 校验分支） |
| 2b | 配置副本 `metric_key: f1` + `metric_direction: maximize` | 通过 | **PASS**，`metric_contract` gate pass | 阻塞点 = 配置缺 `metric_key` / `metric_direction` |

探路 2b 的产物：`stage-12/stage_verdict.json` → `status=done` / `verdict=pass` / `decision=proceed` / `elapsed_sec=7.827` / `gates[0].status=pass`。

**探路未触碰的东西**：远端源码树（全部通过 `PYTHONPATH` 指向解包副本）、`checkpoint.json`（由 pipeline 正常推进）、`~/config.g7-field.yaml`（只读，副本为 `~/config.p348-probe.yaml`）。

---

## 4. 根因（三层，均带代码锚点）

### 4.1 主因：指标名只从配置取

`researchclaw/pipeline/stage_impls/_execution.py`（Stage 12 出口）：

```python
_expectation = load_metric_expectation(run_dir)          # 只用到 baseline / canary / conditions
_contract = _validate_metrics(
    effective_metrics or {},
    metric_key=config.experiment.metric_key,             # ← 唯一来源
    direction=str(getattr(config.experiment, "metric_direction", "") or ""),
    ...
    baseline=_contract_baseline,
    canary=_contract_canary,
    expected_conditions=_expectation.get("expected_conditions"),
```

`researchclaw/config.py` 的默认值：

```python
metric_key: str = "primary_metric"
metric_direction: str = "minimize"
```

B 站 `config.g7-field.yaml` 的 `experiment:` 段只有 `mode / time_budget_sec / max_iterations / sandbox / opencode / cli_agent / code_agent`，**没有 `metric_key`、没有 `metric_direction`** ⇒ 取默认值 ⇒ 字面量 `primary_metric` 与 `minimize` 进入契约。

### 4.2 次因：默认方向与指标语义相反

`minimize` 是安全默认（损失类指标），对 F1 / AUROC 这类 higher-is-better 指标是**方向性错误**。即使 `metric_key` 蒙对，方向错也会让「优于 baseline」判定反转。

> **机制性陈述，本 run 未演示**：`metric_contract.py` 的方向分支（`higher`/`maximize`/`max` 与 `lower`/`minimize`/`min`）只在存在可比较对象时生效（baseline 判定与 zero-metric 的合法性裁决）。本 run 的 baseline/canary 均为 `null`，方向不参与任何裁决，故探路 2b 即使沿用 `minimize` 也会 pass——方向缺陷需在「有 baseline」的 run 上才能复现。这也意味着**当前 pass 不能反证方向配置正确**。

### 4.3 结构因：三条本该提供指标名的路径都是死的

- **路径 1（expectation）**：`parse_metric_expectation` 的键白名单是单数：`("primary_metric", "metric_key", "metric")`、`("baseline_metric", "baseline")`、`("canary_metric", "canary", "canary_score")`。
- **路径 2（exp_plan）**：上游 `stage-09/exp_plan.yaml` 的顶层键是 `baselines: / datasets: / metrics: / objectives: / proposed_methods: / topic:`，`metrics:` 为 6 项**纯字符串列表**（`Change-point detection F1 score`、`Detection delay`、`False alarm rate`、`Mean absolute drift error`、`ROC-AUC`、`Computational runtime`），**没有 primary 标记、没有 direction、没有 baseline 标量**。于是 `parse_metric_expectation` 返回全 null，写进 `stage-11/metric_expectation.json`；而 Stage 12 又只用它的 baseline/canary/conditions。
- **路径 3（metric_source.json）——独立审查新增**：Stage 10 **已经把正确的指标全名落盘**，但无人读取。实测 `stage-10/metric_source.json`：

  ```json
  { "metric": "Change-point detection F1 score",
    "source": "blueprint",
    "config_metric": "primary_metric",
    "plan_metric": "Change-point detection F1 score",
    "blueprint_metric": "Change-point detection F1 score" }
  ```

  写者在 `_code_generation.py`（写盘段约 L3417–3437），**全仓 grep 无任何读者**（`metric_source` 仅命中写盘与无关的同名局部变量）。这份文件同时证明两件事：① 正确名称（`Change-point detection F1 score`）在 Stage 10 已可得；② `config_metric` 字段**当时就记录着 `primary_metric`**——即「配置未指定 metric」这一根因在 2026-12-09 已被系统观察到并写进证据，只是没有任何消费方。

- **合取结论**：**整条链路里没有任何一处把「本实验的主指标是什么」传递到契约校验**。Stage 12 的 `metric_key` 唯一来源是 `config.experiment.metric_key`，而该值缺省为字面量。

### 4.4 附带确认：与 Stage 11 空 `tasks` 无关

Stage 11 日志有 `model response missing/empty 'tasks' list (received keys: []); falling back to template`，`schedule.json._meta.source="template"`。但 `write_metric_expectation(stage_dir, exp_plan)` 在该 LLM 调用**之前**执行，输入是 `stage-09/exp_plan.yaml`。故空 `tasks` 只影响资源计划编排，**不是** Stage 12 的阻塞原因；它仍是独立缺口，需另行取证。

---

## 5. 影响面

| 维度 | 判断 | 依据 |
|---|---|---|
| 是否 p346 私有 | **否** | `metric_key` / `metric_direction` 缺省是全项目默认行为 |
| 是否 topic 私有 | **否** | 任何 topic 的主指标名都不会等于字面量 `primary_metric` |
| 是否配置私有 | **是（当前唯一变量）** | 探路 2b 仅改配置即通过 |
| 历史证据 | 一致 | 该 run 的 `stage-12.bak-b18r2 / b18r3 / b19 / p190 / p192` 均无 `stage_verdict.json`（空壳），说明 Stage 12 从未产出成功结论 |
| 下游影响 | 阻断 13–23 | Stage 12 未 `done` 时，`checkpoint` 不推进，后续阶段不可达 |

**为什么长期未被发现**：失败信息是 `metric 'primary_metric' not found in results`，语义上像「实验结果没有指标」，而真实实验每次都产出了 226 个指标键。取证必须先读 `run-1.json` 才能看到 `returncode=0` 的反证。

**且答案其实曾被记录在案**：`stage-10/metric_source.json`（§4.3 路径 3）在 Stage 10 出口就写下了 `"config_metric": "primary_metric"`，即「配置没指定指标」这一事实已随证据落盘，只因该文件**无任何读者**而未进入任何告警或门禁。换言之这不是「没人观察过」，而是「观察结果没有消费方」。

---

## 6. 建议的 P-348 范围（未立项）

1. **解析优先级**：`exp_plan` 显式 `primary_metric` > `metric_expectation.metric` > `config.metric_key`；`parse_metric_expectation` 补复数键 `metrics:` / `baselines:` 支持（列表中按显式标记 → 含 F1/F1-score → 报错的顺序裁决，**禁止静默**）。
2. **方向推导**：`direction` 同优先级解析，禁止在无显式声明时静默回落 `minimize`（至少 WARN 并落 `stage_health.json`）。
3. **Fail-fast**：Stage 09 出口校验 `exp_plan` 必须给出 `primary_metric` + `direction`，缺失即失败——把「字面量 `primary_metric` 流到 Stage 12」堵在上游。
4. **名称归一 + 层级区分**（待 1 落地后定）：`exp_plan` 写的是全名 `Change-point detection F1 score`，而 results 里是短名 `f1` / `<condition>/f1`；同时**顶层 `f1` 是退化值 `0.0`**，与条件路径的非零值混收（§2.3 pass 侧实测 145 个值中大量为 0）。要点：① 映射数据源现成——`stage-10/metric_source.json` 的 `blueprint_metric` / `plan_metric` 已给出全名，只需补一个消费方；② 收集时必须区分「顶层退化键」与「条件路径键」，或按条件聚合后再裁决，避免零值污染；③ 该项与 §4.3 路径 3 是同一个修复面：**给 `metric_source.json` 加读者**即可同时解决映射与「配置缺失可见化」。

**明确不需要做的**：不改 Stage 10 生成链（P-341..P-347 的修复已验证有效），不改实验沙箱执行器。

---

## 7. 状态事实与遗留

### 7.1 当前 run 状态

| 项 | 值 |
|---|---|
| `checkpoint.json` | `last_completed_stage=12` / `EXPERIMENT_RUN`（由探路 2b 推进） |
| `stage-12` 产物来源 | **`~/config.p348-probe.yaml`（探路副本），非正式配置** |
| 证据备份 | `stage-12.bak-metric-invalid-1`（首跑失败现场，含 `runs/run-1.json` = 7.758 s）、`stage-12.bak-probe2`（探路 1 失败现场）、`stage-11/metric_expectation.json.orig`（全 null 原件） |
| 再生证据（审查阶段） | `p348-audit-2a-replay.stdout`（2a 配置校验拒绝的重放输出，因原 stdout 被 2b 覆盖） |

**重要**：当前 `stage-12` 的 pass 不可当作正式结论——它是在补了 `metric_key` 的配置副本下产生的。正式结论须等 P-348 修完、用正式配置重跑 Stage 12 后才能给出。

### 7.2 本次新增的待清理临时文件（纳入 housekeeping 步骤 3）

**验证阶段（7 项）**：`~/arc-p346-src/`（解包源码）、`~/p347-verify.sh`、`~/p347-stage11-run.sh`、`~/p348-stage12-run.sh`、`~/p348-probe.sh`、`~/p348-probe2.sh`、`~/config.p348-probe.yaml`。

**独立审查阶段（2 项）**：`~/p348-audit.sh`、`~/p348-audit2.sh`（只读核验脚本）。

> `p348-audit-2a-replay.stdout` 位于 run 目录内，属**证据**而非临时文件，不纳入清理。

### 7.3 未完成

- P-348 未立项、未实施。
- Stage 11 的 LLM 空 `tasks`（`received keys: []`）未取证——与本次阻塞无关，但会让每个 run 的资源计划退化为 2 任务模板。
- Stage 13–23 未验证。

### 7.4 独立审查记录（2026-12-12）

对本文件执行了一轮独立审查：20 组断言逐条复算（远端只读重读全部被引产物 + 本地逐行复核代码锚点 + 重放已覆盖现场），结果 **18 PASS / 0 FAIL / 8 处置项**。审查后的修订如下：

| # | 级别 | 原问题 | 本版处置 |
|---|---|---|---|
| F1 | P2 | 首跑 `run-1.json` 引用路径已被 2b 覆盖（7.758 → 7.732） | §0.1 / §2.3 改指 `stage-12.bak-metric-invalid-1/runs/`，并标注覆盖事实 |
| F2 | P2 | `f1=0.0909` / `precision…` / 顶层 `f1=0.0` 三处来源混列 | §0.1 增读数口径条目；§2.3 逐行标注来源与层级 |
| F3 | P2 | §4.3 只计两条死路径，漏 `stage-10/metric_source.json` 零读者 | §4.3 扩为三条并附实测内容；§5 补「答案曾被记录在案」；§6 项 4 指明映射数据源现成 |
| F4 | DEV | 2a 现场 stdout 被 2b 覆盖 | §3 表 2a 行标注覆盖 + 重放再生证据文件名 |
| F5 | DEV | `attempts=5/6/7` 未记录且语义易误读 | §2.1 增口径说明（run 级计数，`repair.rounds` 均为 0） |
| F6 | DEV | §4.2「方向反转」在本 run 未演示 | §4.2 标注为机制性陈述，并说明「当前 pass 不反证方向正确」 |
| F7 | DEV | 临时文件清单缺审查产物；housekeeping §6.1 过时 | §7.2 补 2 项并区分证据/临时；housekeeping §6.1 已同步为指向本文件 |
| F8 | DEV | pass 侧数值面未引用 | §2.3 增「探路 2b 数值面」（145 值、大量 0.0、`failures=[]`）及其对名称归一的含义 |

审查结论：核心因果链（配置缺省 → 字面量入契约 → 226 指标中必然落空）全部复算成立，文档可作后续 P-348 立项的权威底稿。

---

## 8. 关联

- 清理方案与保留基线：[arc-b-site-housekeeping-20261212.md](arc-b-site-housekeeping-20261212.md)
- Stage 10 现场全史：[arc-b-site-stage10-postmortem-20261126.md](arc-b-site-stage10-postmortem-20261126.md)
- 跨 run 记忆（P-347）：`spec/arc-cross-run-memory/`
- 相关代码：[metric_contract.py](../researchclaw/pipeline/metric_contract.py)、[_execution.py](../researchclaw/pipeline/stage_impls/_execution.py)、[config.py](../researchclaw/config.py)

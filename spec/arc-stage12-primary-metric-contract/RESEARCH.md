# 调研报告：Stage 12 主指标产出契约与结构化结果读取失效（P-402）

---
id: arc-stage12-primary-metric-contract-RESEARCH
type: design
version: 1.1
status: draft
date: 2026-12-21
depends: []
upstream: null
---

> **Feature**: arc-stage12-primary-metric-contract（P-402 缺陷型 S1；Stage 12 `metric_invalid` 根因分析与契约对齐；T1）
> **创建日期**: 2026-12-21
> **状态**: draft（调研阶段完成 + U-1..U-4 决策锚点 v1.1 补强；U-1..U-4 已由 DESIGN v1.0 最终裁决）
> **Spec 步骤**: Step 1-2（调研与问题链）
> **关联批次**: P-400（Stage 09/10/11/12 主指标契约）、P-401（Stage 09 截断恢复）、C 站 `p400-e2e-onsite` 验证

---

## 1. 调研目标与触发事实

### 1.1 触发事实

C 站全新端到端 run `~/arc-runs/p400-e2e-onsite`（P-401+P-400 代码）执行 Stage 10→12：

- **Stage 10 `CODE_GENERATION`**：`done/pass`（8 gates 全 pass，`elapsed_sec=6797.762`、`tokens=787624`）；`stage-10/metric_source.json`：
  ```json
  {
    "metric": "adjusted_detection_delay_at_fixed_fap",
    "source": "blueprint",
    "config_metric": "primary_metric",
    "plan_metric": "adjusted_detection_delay_at_fixed_fap",
    "blueprint_metric": "adjusted_detection_delay_at_fixed_fap"
  }
  ```
- **Stage 11 `RESOURCE_PLANNING`**：`done/pass`（`elapsed_sec=173.678`、`tokens=19974`）；`stage-11/metric_expectation.json`：
  ```json
  {
    "metric": "adjusted_detection_delay_at_fixed_fap",
    "direction": "lower",
    "baseline": 35.0,
    "canary": 15.0,
    "expected_conditions": 6
  }
  ```
- **Stage 12 `EXPERIMENT_RUN`**：`failed/fail`、`exit_class=metric_invalid`（`elapsed_sec=60.199`）；实验本身成功执行完（`runs/run-1.json`: `status=completed`、`returncode=0`、`elapsed_sec=59.32`），但 `metric_contract.json`：
  ```json
  {
    "ok": false,
    "values": [],
    "failures": [
      {"code": "metric_missing", "detail": "metric 'adjusted_detection_delay_at_fixed_fap' not found in results"},
      {"code": "metric_n_eval", "detail": "no numeric evaluations found"}
    ],
    "warnings": [],
    "resolved_key": "adjusted_detection_delay_at_fixed_fap",
    "resolved_source": "metric_source",
    "layer": "",
    "matched_candidate": "",
    "placeholder_seen": false
  }
  ```
  且 `stage-12/metric_declaration.json` 未产出（因门禁提前 fail）。

### 1.2 调研范围

- 根因定位：Stage 10 生成代码输出、Stage 10 entrypoint 校验、Stage 12 沙箱结果读取、Stage 12 metric contract 解析四层；
- 判定 P-400 主指标/方向传播是否失败，还是下游产出/解析契约缺口；
- 给出 P-402 设计阶段待裁决项与修复方向（本阶段不改生产代码）。

## 2. 代码审计（T3 审计）+ C 站现场证据（E1）

### 2.1 Stage 10 生成代码输出（现场 E1）

`~/arc-runs/p400-e2e-onsite/stage-10/experiment/main.py`（310 行）：

- L? 顶部：`print("METRIC_DEF: adjusted_detection_delay_at_fixed_fap")`（仅有 `METRIC_DEF`，无 value line）；
- L270：`harness.report_metric(f"{cond}_seed{seed}_delay", float(delay))`；
- L301-L304：`summary = {k: float(np.mean(v)) for k, v in flat.items()}`，仅打印 `SUMMARY {...}`；
- L303：`harness.report_metric(f"{k}_delay_mean", v)`，输出 key 为 `<condition>_delay_mean`；
- 全文件没有 `adjusted_detection_delay_at_fixed_fap: <float>` 行，也没有 `METRICS_JSON:` 行；主指标函数 `adjusted_detection_delay_at_fixed_fap` 在 `evaluate.py` 定义并被 `main.py` 按条件调用，但结果只以 `delay` 字段/条件均值输出。

Stage 12 `runs/run-1.json` stdout 证实：

```text
METRIC_DEF: adjusted_detection_delay_at_fixed_fap
condition=tau_kl_only_coarse_screen_ablation ... delay_mean=107.0000 ...
...
tau_kl_only_coarse_screen_ablation_delay_mean: 107.0
random_adjoint_direction_control_ablation_delay_mean: 107.0
e_divisive_means_output_baseline_delay_mean: 955.3333333333334
external_volatility_hmm_baseline_delay_mean: 201.5
adjoint_compressibility_pressure_monitor_delay_mean: 107.0
tau_kl_frechet_adjoint_hierarchical_monitor_delay_mean: 107.0
SUMMARY {"tau_kl_only_coarse_screen_ablation": 107.0, ...}
```

`runs/results.json` 被自动生成为 `source: "stdout_parsed"`，`metrics` 只有 `*_delay` 与 `*_delay_mean` 键，无主指标键。

### 2.2 Stage 10 entrypoint 契约校验缺口（T3）

- `researchclaw/pipeline/entrypoint_contract.py` L110-L150 `entrypoint_issue_details()` 只检查：
  - `_has_main_guard(tree)`；
  - `"METRIC_DEF" not in code`（L133-136）；
  - `_scan_metric_source(code)` 的 silent handler；
  - **不检查最终 value line（`<metric>: <float>`）或 `METRICS_JSON:` 行**。
- 同文件 L326-L416 `build_entrypoint_prompt()` 却明确要求：
  - L363-367「Metric lines (copy both verbatim — the gate compares exactly)」：`canonical_metric_lines(metric)` 返回 `print("METRIC_DEF: ...")` 与 `print(f"{metric}: {{value:.6f}}")`；
  - L375「Print the final value as `<metric>: <float>`」；
  - L393-397 第 9 条要求 `METRICS_JSON:` 行（含 `metric/value/n_eval/per_condition/source`）。
- 结论：**prompt 声明了强契约，但静态 entrypoint gate 只实现了 `METRIC_DEF` 存在性检查**，导致 C 站 `main.py` 通过 Stage 10 `entrypoint` gate，却在 Stage 12 因缺少主指标标量键而失败。旧 run `p398-onsite-stage12` 的 `main.py` 同样只打印 `METRIC_DEF: precision`，但因为它同时输出 `precision_mean` 等短键，碰巧被 Stage 12 candidate 匹配通过。

### 2.3 Stage 12 沙箱结构化结果读取路径错误（T3 + E1）

- `researchclaw/pipeline/stage_impls/_execution.py` L850：
  ```python
  sandbox_project = runs_dir / "sandbox" / "_project"
  results_json_path = sandbox_project / "results.json"
  ```
- `researchclaw/experiment/sandbox.py` L384 `run_project()`：
  ```python
  sandbox_project = self.workdir / f"_project_{self._run_counter}"
  ```
  （`_run_counter` 从 1 起；C 站实际目录为 `runs/sandbox/_project_1/`）。
- C 站实际文件：`stage-12/runs/sandbox/_project_1/results.json` **存在且包含完整嵌套 `conditions`（6 个条件 × 2 regimes × 3 seeds；含 delay/loc/auroc/far/ok）**；另有 `runs/attempts/attempt-1/results.json` 同样存在。
- 因路径硬编码 `_project`，`structured_results` 读取失败保持 `None`：
  - `_execution.py` L936-944 走 `if structured_results is None and effective_metrics:` 分支，自动写出 `runs/results.json`（`source=stdout_parsed`），覆盖/丢失结构化文件；
  - `_per_condition`（L1161-1166）为 `None`，`validate_metrics` 的 `metric_condition_count` 分支（`metric_contract.py` L312-L325）不触发（这解释了此前 P-398 C 站 Stage 12 「未触发条件计数比较」的观察项）；
  - `degenerate_metric_reason()` 也只能退回 stdout `METRICS_JSON`（当前生成 main.py 未打印，故无从检查）。

### 2.4 Stage 12 metric contract 解析与错误链（T3）

- `_execution.py` L1173 `resolve_contract_metric()` 正确解析出 `key="adjusted_detection_delay_at_fixed_fap"`、`source="metric_source"`；
- `metric_contract.py` L659-L683 `candidate_keys(name)`：对 `adjusted_detection_delay_at_fixed_fap` 只生成原串/规范化串（其分词只按空白与 `-` 切分，不拆 snake_case，也不提取 `delay` 语义尾词），因此 candidates 仍为长名；
- `_execution.py` L1200 `metric_values_tagged(_effective, candidates)`：`_effective` 只有 `*_delay` / `*_delay_mean`，无精确匹配、无 `<prefix>/<candidate>`、无 `<candidate>_mean`，`_tagged=[]`；
- L1227 `select_layer([])` 返回 `LayerSelection("", "", ())`；`_metric_key` 仍为 `adjusted_detection_delay_at_fixed_fap`；
- L1240 `_validate_metrics(_effective, metric_key=_metric_key, ...)`：
  - `metric_values`（`metric_contract.py` L237-L260）只接受 exact、`/<key>`、`<key>_mean`，找不到 → `metric_missing`；
  - `n_eval` 未从 run/results 提取到（`_payload_number` 仅读 structured_results，而其为 None）→ `metric_n_eval`；
  - 结果 `values=[]`、`layer=""`、`matched_candidate=""`；
- 因 `_contract.ok=False`，Stage 12 在写 `metric_declaration.json` 之前返回 `failed` / `exit_class=metric_invalid`。

### 2.5 与 P-400 的关系（是否 P-400 回归）

- **不是 P-400 主指标/方向传播失败**：Stage 10 `metric_source.metric`、Stage 11 `metric_expectation.metric`、Stage 12 `resolved_key/resolved_source` 全部等于 `adjusted_detection_delay_at_fixed_fap` / `metric_source`，方向 `lower` 也由 `minimize` 归一化继承。
- **P-400 暴露了既有契约缺口**：旧 plan 主指标 `precision` 是短词，生成的 main/run metrics 中有 `precision_mean` 恰好满足 `candidate + "_mean"`；P-400 让 Stage 09 `primary_metric` 可声明为描述性复合名 `adjusted_detection_delay_at_fixed_fap`，生成代码按函数名调用但只输出 `delay`/`condition_delay_mean`，Stage 12 无法把长主指标映射到 `delay_mean` 键。**属于预存 Stage 10/12 契约未闭合，被 P-400 的正确新契约触发**。

## 3. 问题链（闭合）

```text
Stage 09 声明 primary_metric="adjusted_detection_delay_at_fixed_fap", direction=minimize
→ Stage 10 blueprint/metric_source 正确继承（metric_source.metric=新主指标）
→ Stage 11 metric_expectation 正确继承（metric/direction/baseline/canary/expected_conditions=6）
→ Stage 10 生成 main.py 时：
   ① 仅打印 METRIC_DEF（无 `<primary_metric>: <float>` 行、无 METRICS_JSON: 行）
   ② 按条件/regime/seed 计算 adjusted_detection_delay_at_fixed_fap()，但只输出 `<condition>_seedN_delay`、`<condition>_delay_mean`
   ③ entrypoint_contract 静态 gate 只查 METRIC_DEF 存在 → Stage 10 pass（fail-open）
→ Stage 12 运行 main.py：returncode=0，sandbox/_project_1/results.json 有 6 条件嵌套结果
→ _execution.py 读取 `runs/sandbox/_project/results.json`（错误路径；实际 `_project_1`）→ structured_results=None
→ 自动生成 runs/results.json = stdout_parsed，仅含 *_delay / *_delay_mean 扁平键
→ per_condition=None，metric_condition_count 分支不触发；n_eval 缺失
→ resolve_contract_metric 得长主指标名；candidate_keys 不映射 delay；metric_values_tagged 空
→ validate_metrics：metric_missing + metric_n_eval；layer="" matched_candidate=""
→ Stage 12 failed / metric_invalid；metric_declaration 未产出
```

**根因结论**：Stage 12 `metric_invalid` 由三条相互独立的契约缺口共同造成，缺一不可地都需要修复：

1. **Stage 10 产出契约 fail-open**：entrypoint prompt 要求主指标标量与 `METRICS_JSON:`，但静态 gate 只验证 `METRIC_DEF`，生成代码未按声明主指标输出聚合标量；
2. **Stage 12 沙箱结果路径硬编码错误**：`_project` vs `_project_1`，导致结构化结果、条件计数、`n_eval` 和 `per_condition` 全部丢失；
3. **Stage 12 无聚合/别名映射**：主指标被声明为描述性复合名时，无法从 `<condition>_delay_mean` 映射到主指标；candidate 只做精确/`前缀/`/`_mean` 形状匹配，且旧 `precision` 场景掩盖了该缺口。

## 4. P-402 修复方向（候选，供 DESIGN 裁决）

| 方向 | 内容 | 评价 |
|---|---|---|
| **A（必做）** | 修复沙箱结构化结果读取：不再硬编码 `_project`；按实际 sandbox 运行目录读取 `results.json`（如 Sandbox 暴露最后项目目录/`_project_<n>` glob；兼容 docker/ssh 等命名），并将原始结构化 JSON 保留到 `runs/results.json`；读取 `conditions/per_condition` | 恢复 `per_condition`、`metric_condition_count`、`n_eval`、degenerate 检查；低风险 |
| **B（必做）** | 补齐 Stage 10 主指标产出契约：entrypoint prompt + 静态/运行 gate 强制要求主指标 `<metric>: <float>` 与 `METRICS_JSON:`（metric/value/n_eval/per_condition/source）；对缺失主指标标量的 generation 拒绝并重生成/补丁；确保主指标按条件/seed 聚合（遵循 plan 的聚合口径） | 从源头消除 `metric_missing`；需设计聚合语义与 gate 严格度 |
| **C（辅助/边界）** | Stage 12 兼容：支持从 `METRICS_JSON.metric` 精确匹配主指标；仅在显式声明 alias/聚合规则时允许 `delay` 类短键映射；不盲目启发式猜指标 | 降低未来复合主指标误报；避免静默错配 |
| **D（数据证据）** | Stage 12 若读取到结构化 `conditions`，保留嵌套结果用于 `metric_condition_count`（6 vs plan 6）和可追溯性；在 `runs/results.json` 同时保留原始 `conditions` 与扁平 `metrics` | 与 A 联动；需定义 downstream 兼容 schema |

## 5. 设计阶段待裁决项（U-1..U-4）

| ID | 待裁决 | 选项/建议 |
|---|---|---|
| **U-1** | 根因修复归属：Stage 10 产出 vs Stage 12 兼容/聚合 | 建议主修 Stage 10（B）+ Stage 12 结构读取（A）；Stage 12 仅保留 `METRICS_JSON.metric` 精确匹配与显式 alias，不做泛化启发式 |
| **U-2** | 沙箱项目目录读取契约 | 方案 a：Sandbox 接口暴露 `last_project_dir`/`run_result` 字段；方案 b：`_project_*` 目录精确匹配 + 唯一性检查；需覆盖 docker/ssh/沙箱重试多目录，避免读错上一次 |
| **U-3** | Stage 10 entrypoint gate 严格度与修复方式 | 静态检查 `METRIC_DEF`、canonical value line、`METRICS_JSON:` 结构；失败时补丁/重生成/合成（是否允许合成需按既有 B-30/P-231 规则）；同时给 Stage 10 增加运行态 smoke 断言主指标可解析 |
| **U-4** | 复合主指标聚合语义与 `n_eval`/`per_condition` 口径 | 明确 `adjusted_detection_delay_at_fixed_fap` 这类指标按 conditions/seeds 聚合方式（如 6 个 condition 均值？seed 均值？是否仅 proposed 条件？）；`per_condition` 键映射到 plan 6 条件；禁止把多个不同指标合并为单一未声明值 |

### 5.1 U-1..U-4 外部/社区决策锚点补强（2026-12-21，v1.1）

针对 §5 修复方向与设计阶段待裁决项，补充外部/官方/工程实践锚点（S-40..S-54，T1 官方/文档/同行评审 8 条 + T2 工程/社区 7 条），每项叠加内部 E1 事实。

#### U-1 修复归属：Stage 10 产出契约为主，Stage 12 仅精确兼容

- **S-40（T1，IAB draft-iab-protocol-maintenance《The Harmful Consequences of the Robustness Principle》）**：Postel「对接受宽容」在主动维护的系统上长期有害，应转为「对接受保守（be conservative in what you accept）」——支持 Stage 12 不做泛化启发式映射（delay→主指标），而是让生产方（Stage 10 生成代码）按声明契约输出。
- **S-41（T2，《A Patch for Postel's Robustness Principle》）**：「Be definite about what you accept」；在当前复杂度下宽容接受会把用户暴露于不可控计算——支持拒绝无声明的别名猜测。
- **S-42（T1，CACM《The Robustness Principle Reconsidered》，Crank/Matthews）**：健全的表述是「conservative in what you accept」——同上，权威同行评审口径。
- **S-43（T1，Pact 官方文档 consumer-driven contract testing）**：消费方（Stage 12 gate）的假设以契约形式约束生产方（Stage 10 生成 main.py），契约不匹配应在到达「生产」（数小时实验运行）之前被发现；提供方契约应单一且权威（singular and authoritative）——支持「Stage 10 产出契约为主 + 提前校验」与 metric_source 单一权威链。
- **内部 E1**：C 站 `p400-e2e-onsite` Stage 10 `metric_source` 单一权威且全链正确解析，失败点在生产方缺标量输出 + 读取路径错误；旧 `p398` run `precision_mean` 短键碰巧命中掩盖了缺口（宽容匹配的隐性代价实例）。

#### U-2 沙箱项目目录契约：接口暴露/唯一发现，拒绝硬编码

- **S-44（T1，Microsoft Learn MSTEST0077 分析器）**：禁止硬编码/共享文件系统路径——在并行/重试下多写者会碰撞；应使用唯一 per-run 位置（如 TestContext.TestTempDirectory）。直接对应 `_project` 硬编码 vs `_project_1` 实际目录。
- **S-45（T2，AlgoMaster Go Temporary Files & Dirs）**：`O_EXCL`/`CreateTemp` 唯一命名防 race/clobber、`t.TempDir` 每 fixture 唯一——支持沙箱目录唯一性契约与「生产方负责回报自己的实际路径」。
- **S-46（T2，latchkey.dev upload-artifact LCA 文章）**：消费方按推导路径取产物，与生产方实际布局不一致导致产物层级错位——与 `_execution.py` 推导 `_project` 而沙箱实际写 `_project_1` 的失败同构。
- **内部 E1**：`sandbox.py` L384 `self.workdir / f"_project_{self._run_counter}"`；现场 `runs/sandbox/_project_1/results.json` 存在且含 6 条件嵌套结果，但 `_execution.py` L850 硬编码 `_project` 读空；历史 run 目录中大量 `stage-12.bak-*`/`attempts/` 版本化目录，说明同 run 多目录是常态，必须唯一定位而非猜测。

#### U-3 entrypoint gate 严格度与修复方式：左移、确定性 AST 门、最小补丁优先

- **S-47（T1，Microsoft Learn Shift-Left 训练模块）**：左移把质量保障移到生命周期早期，配合 fail-fast，减少运行时间并最小化后期失败影响——支持在 Stage 10（便宜处）强制主指标产出契约，而不是在 Stage 12（昂贵处）失败。
- **S-48（T2，codeshield-runtime PyPI）**：对 LLM 生成代码在执行前跑确定性 AST 门（拒绝语法错误、bare except、危险调用）——与本仓 `entrypoint_issues` AST 扫描同型，佐证「静态确定性门 + 明确拒绝码」是业界做法；本仓缺的正是把主指标 value line / `METRICS_JSON` 纳入该门。
- **S-49（T2，arXiv 2603.00822 ContextCov）**：运行时强制校验并以确定性错误作为即时反馈驱动自我修正——支持 gate 失败接入既有 repair 循环（Stage 10 exec-fix）而非静默通过。
- **S-50（T2，EMNLP 2026 Findings《Debug or Regenerate? Test-Guided Selection for LLM Code Repair》）**：初始解已接近正确时 debug/补丁更优（保留结构），根本性缺陷时重生成更优——支持内部 P-231 D-1（结构化补丁优先于重生成）与 B-30 合成兜底的分级策略：缺 value line → 最小补丁注入；主指标计算逻辑缺失 → 重生成。
- **S-51（T2，arXiv 2609.04061《When Models Edit Too Much》）**：过度编辑普遍存在；一条「保留现状」指令即可显著降低多余编辑并提升 Pass@1——支持补丁提示词中显式「只添加缺失的输出行，不得改动其他逻辑」。
- **内部 E1**：`entrypoint_contract.py` L133 仅查 `METRIC_DEF` 存在（fail-open），而同文件 prompt L363-397 已要求 value line + `METRICS_JSON`；`canonical_metric_lines` L452-L466 已生成可直接复制的两行——静态门所需材料齐备，只差校验。

#### U-4 复合主指标聚合语义与 `per_condition`/`n_eval` 口径

- **S-52（T1，EleutherAI lm-evaluation-harness task_guide）**：每个任务 YAML 显式声明 `metric` + `aggregation`（如 mean）+ `higher_is_better`，聚合从不推断——支持把聚合口径写入 `metric_definition`（P-400 已有 direction/baseline/canary，可扩展聚合声明）。
- **S-53（T1，arXiv 2405.14782《Lessons from the Trenches on Reproducible Evaluation of Language Models》）**：聚合方式未披露（micro vs macro）导致结果不可比；必须披露确切评估设置——支持在 `runs/results.json` 同时保留原始 per-condition 值与显式聚合层标记（path>mean>top 已有 I-3 先例）。
- **S-54（T1，Microsoft Learn/Azure ML「使用 MLflow 记录指标」）**：`log_metric(name, value, step=...)` 以显式 step 记录多次取值、由消费方按声明聚合——支持「保留 6×conditions 原始值 + 声明聚合函数 + `n_eval` 显式记录」的数据形态。
- **内部 E1**：现场 `_project_1/results.json` 的 `conditions` 为 6 条件 × 2 regimes × 3 seeds 的原始值；plan `expected_conditions=6`；`metric_contract.py` 已有 `select_layer`（path>mean>top）与 `metric_values` 三形状匹配——聚合语义一旦显式化即可复用既有选择器。

### 5.2 锚点覆盖小结

| 决策 | 外部 T1 | 外部 T2 | 内部 E1 | 证据充分性 |
|---|---|---|---|---|
| U-1 修复归属 | S-40、S-42、S-43 | S-41 | Stage 10 metric_source 单一权威；旧 precision 短键掩盖实例 | 充分（生产方契约为主；拒绝泛化启发式） |
| U-2 目录契约 | S-44 | S-45、S-46 | `_project_1` 实证；`.bak-*`/attempts 多目录常态 | 充分（唯一发现/接口暴露；禁硬编码） |
| U-3 gate 严格度/修复 | S-47 | S-48、S-49、S-50、S-51 | prompt 契约齐备仅缺静态校验；P-231 补丁优先 | 充分（左移 + 确定性 AST 门 + 最小补丁分级） |
| U-4 聚合口径 | S-52、S-53、S-54 | — | `conditions` 原始值在沙箱结果中存在；select_layer/I-3 | 充分（聚合显式声明；保留原始值 + n_eval） |

**补强调研结论**：U-1..U-4 均已有充分锚点，无证据缺口。外部与内部证据共同支持的设计取向：**生产方（Stage 10）按声明契约产出主指标标量与 `METRICS_JSON` 并在便宜处确定性校验；Stage 12 以唯一/接口化方式发现沙箱结构化结果并仅做精确匹配/显式 alias；聚合口径由 `metric_definition` 显式声明且原始 per-condition 值全量保留**。

## 6. 影响面与约束

- **影响面**：Stage 10 `entrypoint_contract.py`/`code_agent.py` codegen gate；Stage 10 生成 `main.py`/`results.json` 产物契约；Stage 12 `_execution.py` 沙箱结果读取与 `metric_contract.py`（候选/校验/结构化结果保留）；
- **已有测试锚点**：`tests/test_p348_metric_contract.py`、`tests/test_p400_metric_definition_contract.py`、entrypoint contract 相关测试（需检索并补 P-402 回归）；
- **C 站现场基线**：`p400-e2e-onsite` Stage 10/11 已 pass、Stage 12 失败（可复用 Stage 01–11 产物做修复后 Stage 12 复验，无需重跑 Stage 10 的 113 分钟）；
- **不在本批范围**：P-401 Stage 09 截断恢复、U-3 9 阶段预算治理、旧 `p398` artifacts、以及不改变 Stage 12 既有 metric zero/fallback 规则。

## 7. 结论

Stage 12 `metric_invalid` 的根因链已闭合：**P-400 主指标/方向传播本身正确（Stage 10/11 与 Stage 12 resolution 均正确解析新主指标）**；失败来自 Stage 10 生成代码未输出声明主指标标量（entrypoint gate 只查 `METRIC_DEF`，fail-open）、Stage 12 沙箱 `results.json` 路径硬编码 `_project` 而实际为 `_project_1` 导致结构化结果/条件计数/`n_eval` 全部丢失、以及长复合主指标与条件级 `delay_mean` 键之间缺少聚合映射。P-402 设计需同时闭合这三处，避免只修任一处造成误通过或再次误报。

## 8. 外部锚点来源（S-40..S-54）

- **S-40**（T1）：[The Harmful Consequences of the Robustness Principle — IAB draft-iab-protocol-maintenance](https://datatracker.ietf.org/doc/draft-iab-protocol-maintenance/03/)（对维护中的系统应「对接受保守」）。
- **S-41**（T2）：[A Patch for Postel's Robustness Principle](http://www.gbppr.net/2600/pocorgtfo/06/postel.pdf)（Be definite about what you accept）。
- **S-42**（T1）：[The Robustness Principle Reconsidered — Communications of the ACM, 2011](https://cacm.acm.org/magazines/2011/8/114933-the-robustness-principle-reconsidered/fulltext)。
- **S-43**（T1）：[Pact Docs — Message Based API Testing（consumer-driven contract testing）](https://docs.pact.io/implementation_guides/javascript/docs/messages)。
- **S-44**（T1）：[MSTEST0077: Avoid hardcoded or shared filesystem paths — Microsoft Learn](https://learn.microsoft.com/en-us/dotNet/core/testing/mstest-analyzers/mstest0077)。
- **S-45**（T2）：[Temporary Files & Dirs — AlgoMaster（Go O_EXCL/CreateTemp/t.TempDir）](https://algomaster.io/learn/go/temporary-files-dirs)。
- **S-46**（T2）：[upload-artifact least common ancestor: artifact paths — latchkey.dev](https://latchkey.dev/learn/github-actions/gha-artifact-path-glob-empty)。
- **S-47**（T1）：[Shift-left testing — Microsoft Learn Training](https://learn.microsoft.com/es-mx/training/modules/configure-provision-environments/5-understand-shift-left)（fail-fast、早期验证减少后期失败影响）。
- **S-48**（T2）：[codeshield-runtime — PyPI](https://pypi.org/project/codeshield-runtime/0.1.1/)（LLM 生成代码执行前确定性 AST 门）。
- **S-49**（T2）：[ContextCov: Bridging the Gap Between Developer Intent and Autonomous Agent Execution — arXiv 2603.00822](https://arxiv.org/html/2603.00822)（确定性校验错误作为自我修正即时反馈）。
- **S-50**（T2）：[Debug or Regenerate? Test-Guided Selection for LLM Code Repair — EMNLP 2026 Findings](https://aclanthology.org/2026.findings-emnlp.2173.pdf)。
- **S-51**（T2）：[When Models Edit Too Much: On the Fidelity of Minimal Code Edits — arXiv 2609.04061](https://arxiv.org/pdf/2609.04061v2)。
- **S-52**（T1）：[lm-evaluation-harness task_guide — EleutherAI](https://raw.githubusercontent.com/EleutherAI/lm-evaluation-harness/main/docs/task_guide.md)（metric/aggregation/higher_is_better 显式声明）。
- **S-53**（T1）：[Lessons from the Trenches on Reproducible Evaluation of Language Models — arXiv 2405.14782](https://arxiv.org/html/2405.14782v1)。
- **S-54**（T1）：[使用 MLflow 记录指标、参数和文件 — Microsoft Learn/Azure ML](https://learn.microsoft.com/id-id/azure/machine-learning/how-to-log-view-metrics?view=azureml-api-2)（log_metric step 语义；多次取值显式聚合）。

# 机制设计草案：Stage 12 主指标产出契约与结构化结果读取修复（P-402）

---
id: arc-stage12-primary-metric-contract-DESIGN
type: design
version: 1.0
status: draft
date: 2026-12-21
depends: [arc-stage12-primary-metric-contract-RESEARCH]
upstream: arc-stage12-primary-metric-contract-RESEARCH
---

> **Feature**: arc-stage12-primary-metric-contract（P-402 缺陷型 S1；Stage 10 主指标产出契约 + Stage 12 结构化结果读取/精确契约匹配；T1）
> **创建日期**: 2026-12-21
> **状态**: draft（Step 3 机制设计完成；U-1..U-4 已最终裁决；IMPLEMENTATION/CHECKLIST 已编写，待实施与验收）
> **Spec 步骤**: Step 1-2 research（RESEARCH v1.1）→ Step 3 design
> **上游**: `RESEARCH.md`（C 站 `p400-e2e-onsite` E1 现场证据、三缺口根因链、S-40..S-54 决策锚点）

---

## 1. 设计目标与边界

### 1.1 问题陈述

C 站全新 run `~/arc-runs/p400-e2e-onsite` 中 Stage 10/11 均通过且 P-400 主指标/方向传播正确，但 Stage 12 以 `metric_invalid` 失败：

- Stage 10 生成 `main.py` 只打印 `METRIC_DEF` 与条件级 `*_delay_mean`，没有声明主指标标量行 `<primary_metric>: <float>`，也没有 `METRICS_JSON:` 行；`entrypoint_contract` 静态 gate 仅检查 `METRIC_DEF` 存在，导致 fail-open；
- Stage 12 硬编码读取 `runs/sandbox/_project/results.json`，而沙箱实际目录为 `runs/sandbox/_project_1/results.json`（`sandbox.py` L384 使用 `self._workdir / f"_project_{self._run_counter}"`），导致 `structured_results=None`、`per_condition/n_eval` 与 `metric_condition_count` 全部丢失，且 `runs/results.json` 被 `stdout_parsed` 自动覆盖；
- 主指标声明为描述性复合名 `adjusted_detection_delay_at_fixed_fap`，生成代码只输出 `<condition>_delay_mean`；Stage 12 `candidate_keys`/`metric_values_tagged` 只支持 exact、`/<key>`、`<key>_mean`，无主指标聚合映射（旧 `precision` 短键碰巧命中 `_precision_mean` 掩盖了该缺口）。

### 1.2 In Scope

- Stage 12 沙箱结构化 `results.json` 的可靠发现与保留；
- Stage 10 entrypoint 主指标产出契约的静态/运行校验与修复反馈；
- Stage 10 生成代码对声明主指标的聚合输出契约（`<metric>: <value>`、`METRICS_JSON:`、`per_condition`、`n_eval`、`source`、`aggregation`）；
- Stage 12 `metric_contract` 使用结构化结果 / `METRICS_JSON` 的精确主指标、`n_eval`、`per_condition`；
- 对应测试、现有测试兼容更新与 C 站验证方案。

### 1.3 Out of Scope

- P-401 Stage 09 截断恢复与 Stage 10 生成截断恢复；
- U-3 9 阶段 × 3 域提示词预算治理；
- 泛化启发式主指标别名映射（不拆 `adjusted_detection_delay_at_fixed_fap` 为 `delay` 猜测）；
- 改变 P-400 `metric_definition` 的 `primary_metric`/`direction`/`baseline`/`canary` 既有语义；
- 修改 Stage 11 的 `metric_expectation` 逻辑；
- 重跑完整 Stage 10 的 113 分钟 LLM 代码生成作为本批唯一验证手段（优先复用现有 `p400-e2e-onsite` Stage 10/11 产物做定向 Stage 12 复验）。

## 2. 设计依据

- **内部 E1**：`p400-e2e-onsite` Stage 10 pass / 6797.762s、Stage 11 pass / 173.678s、Stage 12 failed metric_invalid；`sandbox/_project_1/results.json` 含 6 条件嵌套结果；`p398-onsite-stage12` 旧 `precision_mean` 命中对照；`P-348/P-400/P-231/P-286` 既有契约与补丁先例。
- **外部 T1**：S-40 IAB《The Harmful Consequences of the Robustness Principle》/ S-42 CACM（应保守接受，避免宽容接受掩盖错误）；S-43 Pact consumer-driven contract testing（消费方契约约束生产方，应在生产前发现不匹配）；S-44 MSTEST0077（禁止硬编码/共享文件系统路径，唯一 per-run 目录）；S-47 Microsoft Shift-Left（fail-fast 左移）；S-52 lm-evaluation-harness（聚合显式声明）；S-53 arXiv 2405.14782（聚合方式必须披露）；S-54 MLflow log_metric step（多次取值显式聚合）。
- **外部 T2**：S-41、S-45、S-46（唯一临时目录与路径布局错位同构案例）；S-48/S-49（LLM 代码确定性 AST 门与即时反馈）；S-50/S-51（补丁 vs 重生成、最小编辑保真）。

## 3. 最终裁决 U-1..U-4

> 本节为 owner 最终裁决记录；实施不得偏离，后续修订须另立决策并重绑 digest。

### U-1 修复归属：**Stage 10 产出契约为主，Stage 12 仅精确兼容**

- **决定**：
  - Stage 10 必须在生成期产出符合声明主指标的标量与 `METRICS_JSON`（见 U-3/U-4）；
  - Stage 12 不做 `delay→adjusted_detection_delay_at_fixed_fap` 或任意短尾词启发式映射；只接受：
    1. 精确主指标键（exact）；
    2. 既有 `<prefix>/<key>`、`<key>_mean` 形状（保留 P-348/I-3 兼容）；
    3. `METRICS_JSON` 中 `metric` 与 resolved key **精确相等**时的 `value/n_eval/per_condition/source`；
    4. 若未来需要别名，只在显式声明（如 `metric_definition` 的明确字段）时启用，P-402 不引入隐式别名。
- **理由**：S-40/S-42/S-43 要求保守接受、生产方契约权威；旧 `precision` 短键碰巧命中 `_precision_mean` 正是宽松启发式掩盖缺陷的实例；根因修复应消除生成代码违约，不应在消费方加猜测规则。

### U-2 沙箱结构化结果发现：**接口暴露实际项目目录 + 唯一兜底**

- **决定**：
  - 沙箱实现（至少 `LocalSandbox`、`DockerSandbox`，以及 staging 到本地 `workdir` 的同类沙箱）在 `run_project()` 成功/失败路径都记录 `last_project_dir`（指向本次调用实际创建的 `_project_{counter}`/`_docker_project_{counter}` 目录）；
  - Stage 12 优先读取 `getattr(sandbox, "last_project_dir", None)`；
  - 若接口缺失，仅当 `runs/sandbox/_project_*` **恰好唯一匹配**时使用该目录，否则 WARNING 并视为 `structured_results=None`，不得任选一个历史目录；
  - 读取到结构化 `results.json` 后，原样复制到 `runs/results.json`（保留 `conditions`、`hyperparameters` 等结构），并在 `run-1.json` 的 `structured_results` 中保留；
  - 仅在 `structured_results is None` 时保留现有 `stdout_parsed` 自动生成兜底（同时记录 warning），不再静默覆盖存在结构化结果的场景。
- **理由**：S-44/S-45/S-46 明确禁止硬编码/推导共享路径并要求唯一 per-run 位置；现场 `_project_1` 与硬编码 `_project` 完全同构；历史 run 存在 `.bak-*`/`attempts` 多目录，唯一匹配避免读到旧结果。

### U-3 entrypoint 契约严格度与修复方式：**静态确定性门 + 修复循环反馈，不伪造指标**

- **决定**：
  - `entrypoint_contract.entrypoint_issue_details()` 新增稳定错误码：
    - `entrypoint_metric_value_missing`：未发现声明主指标的最终值输出（`<metric>: <float>` 结构）；
    - `entrypoint_metrics_json_missing`：未发现 `METRICS_JSON:` 行；
  - 静态校验必须同时检查：`__main__` guard、`METRIC_DEF`、声明主指标的 value 输出模式、`METRICS_JSON:` 存在；匹配时对 metric 名做 `normalize_metric` 归一化比较，接受 f-string/字面量等价写法，避免因引号/格式误杀；
  - 校验失败时返回精确 issue detail，供 Stage 10 既有生成/repair 循环重试；prompt 中附带缺失行与 `canonical_metric_lines()` 示例；**不得由框架自动伪造主指标数值**；
  - 若修复循环耗尽，Stage 10 显式失败（由现有 entrypoint gate 归类），不得放行到 Stage 12；
  - 保留既有 `patch_entrypoint_guard` 仅用于缺失 `__main__` guard 的最小补丁；对缺失主指标输出不以静态补丁硬塞数值。
- **理由**：S-47 左移 + S-48 确定性 AST 门 + S-49 即时错误反馈 + S-50/S-51 修复 vs 重生成与最小编辑保真；现场证明 prompt 已要求 value line/`METRICS_JSON`，只差 gate 校验与修复反馈闭环。

### U-4 主指标聚合与 `per_condition`/`n_eval` 口径：**默认 `mean`（条件级宏观均值），显式写入 `METRICS_JSON` 与结果文件**

- **决定**：
  - P-402 支持唯一聚合策略 `aggregation = "mean"`：先对每个条件内部（其全部 seed/regime 记录）计算该条件均值，再对声明的全部条件均值取算术平均得到主指标 `value`（当前现场 6 条件均衡时与微观均值数值一致，但口径明确为宏观条件均值）；
  - `per_condition` 以计划声明的条件名为键，值为该条件均值；键集合与数量必须与 Stage 09 条件一致（现场应为 6）；
  - `n_eval` 为参与聚合的底层评估记录总数（当前 6 conditions × 2 regimes × 3 seeds = 36），必须为正整数；
  - `METRICS_JSON:` 机械可读行固定包含：`{"metric": "<resolved primary metric>", "value": <float>, "n_eval": <int>, "per_condition": {<condition>: <float>}, "source": "measured", "aggregation": "mean"}`；
  - 生成代码同时打印规范 `<primary_metric>: <value>` 行（与 `METRIC_DEF` 一致的归一化 metric 名）；`results.json` 顶层保留同等 `metric`/`value`/`n_eval`/`per_condition`/`source`/`aggregation`，并继续保留既有 `conditions`/`hyperparameters` 原始明细；
  - 不在 P-402 新增 Stage 09 `metric_definition.aggregation` 字段（复合指标默认 mean 已写入 `METRICS_JSON`/结果；未来需要 median/micro 等再另立 schema 批）；禁止把不同指标或不同条件混为一个未声明值。
- **理由**：S-52 显式 `metric`+`aggregation`、S-53 聚合口径必须披露、S-54 MLflow 多次记录显式 step 聚合；现场 `_project_1/results.json` 已有 6 条件×2 regimes×3 seeds 原始值；`expected_conditions=6` 与 per_condition 键数可直接对账；不改变 Stage 09 schema 保持小批边界。

## 4. 机制设计

### 4.1 组件与切片（S-1..S-6）

| 切片 | 设计 | 文件/接口 |
|---|---|---|
| **S-1 沙箱目录暴露** | `LocalSandbox`/`DockerSandbox`（及同类本地 staging 沙箱）在 `run_project()` 创建目录后记录 `last_project_dir`；不改变 `SandboxResult` 公共契约，仅新增可选属性 | `researchclaw/experiment/sandbox.py`、`docker_sandbox.py`（及必要协议注释/类型） |
| **S-2 Stage 12 结构化读取** | `_execute_experiment_run()` 优先 `sandbox.last_project_dir/results.json`；缺失时仅唯一 `_project_*` 匹配；读取后原样复制 `runs/results.json`，保留 `structured_results`；仅在 None 时 stdout 兜底并记 WARNING；`per_condition` 从 `conditions`/`per_condition` 传入 contract；`n_eval` 优先 structured 顶层，否则从 `METRICS_JSON` 解析 | `_execution.py` L845-L945、L1150-L1260 |
| **S-3 entrypoint 契约加强** | `entrypoint_issue_details()` 增加 `entrypoint_metric_value_missing`/`entrypoint_metrics_json_missing`；`entrypoint_issues()` 消费；prompt 保持 canonical line + `METRICS_JSON` 要求，并要求聚合口径 mean/per_condition/n_eval/source | `researchclaw/pipeline/entrypoint_contract.py` L110-L160、L326-L466 |
| **S-4 Stage 10 生成/修复闭环** | 既有生成/repair 循环消费新 issue codes；修复 prompt 附缺失项与 canonical 示例；修复耗尽显式失败；保留 P-231 guard 补丁边界；不自动伪造主指标 | `_code_generation.py` 相关 entrypoint 修复调用处 |
| **S-5 Stage 12 精确契约匹配** | 保持 exact / `<prefix>/<key>` / `<key>_mean` 现有规则；新增 `METRICS_JSON` 精确 `metric==resolved_key` 时使用其 `value/n_eval/per_condition`；不增加 snake_case 尾词/别名启发式；`metric_contract.json` 记录 aggregation 信息（字段可选，保持既有 JSON 字段兼容） | `_execution.py` L1160-L1305、`pipeline/metric_contract.py` L237-L340 / L659-L780 |
| **S-6 测试** | 新增 `tests/test_p402_stage12_primary_metric_contract.py`；更新受 entrypoint 新错误码影响的已有测试；回归 P-348/P-400/entrypoint/P-231/P-286 | `tests/` |

### 4.2 Stage 12 结构化结果读取流程（S-1/S-2）

```text
sandbox = create_sandbox(config.experiment, runs_dir / "sandbox")
if exp_dir is dir:
    result = sandbox.run_project(exp_dir, ...)
    sandbox_project = getattr(sandbox, "last_project_dir", None)
    if sandbox_project is None:
        matches = sorted((runs_dir / "sandbox").glob("_project_*"))
        if len(matches) == 1:
            sandbox_project = matches[0]
        else:
            logger.warning("Stage 12: no unique sandbox project dir; structured results unavailable")
    results_json_path = sandbox_project / "results.json" if sandbox_project else None
    if results_json_path and results_json_path.exists():
        structured_results = json.loads(...)
        (runs_dir / "results.json").write_text(exact bytes/text)   # 保留 nested conditions
    effective_metrics = result.metrics or parse_stdout(result.stdout)
    # 仅当 structured_results is None 且无 canonical primary 时走 stdout_parsed 兜底并告警
```

### 4.3 Stage 10 主指标产出契约（S-3/S-4/U-4）

生成 `main.py` 必须满足（静态 gate + 修复循环）：

```text
METRIC_DEF: adjusted_detection_delay_at_fixed_fap | direction=lower | desc=measured
...
adjusted_detection_delay_at_fixed_fap: 107.000000
METRICS_JSON: {"metric":"adjusted_detection_delay_at_fixed_fap","value":107.0,"n_eval":36,"per_condition":{"cond1":107.0,...},"source":"measured","aggregation":"mean"}
```

- `per_condition` 覆盖 Stage 09 声明的 6 个条件；
- `value` = 条件均值再取 mean；`n_eval` = 底层评估记录数 36（当前现场）；
- `results.json` 顶层同步保留 `metric/value/n_eval/per_condition/source/aggregation` 与原始 `conditions`；
- 生成代码若缺任一规范行，`entrypoint_issue_details()` 产生稳定 issue，进入既有 repair；不通过则 Stage 10 失败。

### 4.4 兼容性与边界

- 旧 run/旧生成脚本（只有 `precision_mean` 等旧形状）仍可按 exact/`<prefix>/<key>`/`<key>_mean` 匹配；但新生成必须满足新 entrypoint 契约；
- `not add Stage 09 schema`：不要求 Stage 09 输出 aggregation 字段；若 `metrics` 中存在多个指标，只输出 resolved `primary_metric` 的标量，其他指标可作为附加字段但不参与主指标；
- 如果沙箱结果目录不唯一或缺少 `last_project_dir`：不得猜测目录，按 `structured_results=None` + WARNING 处理；这会让 Stage 12 在缺主指标时显式失败而不是误读旧目录；
- 不改变 Stage 12 既有的 `metric_missing`/`metric_n_eval`/`metric_condition_count` 错误语义，只修复触发条件和输入来源。

## 5. 变更清单（设计引导）

| 文件 | 变更 |
|---|---|
| `researchclaw/experiment/sandbox.py`、`docker_sandbox.py` | `last_project_dir` 记录；保持返回类型兼容 |
| `researchclaw/pipeline/stage_impls/_execution.py` | 结构化结果路径修正、保留原始 `results.json`、`per_condition`/`n_eval` 传入、`METRICS_JSON` 精确支持、异常时显式 warning |
| `researchclaw/pipeline/entrypoint_contract.py` | 新增两个 issue code 与判定；更新 prompt 的聚合/JSON 契约说明 |
| `researchclaw/pipeline/stage_impls/_code_generation.py` | 消费新 issue codes 的 repair 反馈；聚合输出要求接入 |
| `researchclaw/pipeline/metric_contract.py` | 必要的精确匹配/聚合字段支持（不加入启发式别名） |
| `tests/test_p402_stage12_primary_metric_contract.py`（新增）+ 受影响既有测试 | 覆盖 S-1..S-6 与回归 |

## 6. 测试与验收计划

### 6.1 单元测试（P-402 新增）

1. `LocalSandbox.run_project` 创建 `_project_N` 并设置 `last_project_dir`；多次调用（`_project_1`/`_project_2`）不串目录；`results.json` 在项目目录时被 Stage 12 正确读取；
2. 只有 `_project_1` 匹配时 fallback 可读；多个 `_project_*` 且无接口时拒绝猜测并 WARNING；
3. 结构化 `results.json` 原样复制到 `runs/results.json`，保留 6 个 conditions；`per_condition` 传入 `validate_metrics`，`metric_condition_count` 在 6 vs 6 通过、5 vs 6 失败；
4. entrypoint gate：缺 value line → `entrypoint_metric_value_missing`；缺 `METRICS_JSON` → `entrypoint_metrics_json_missing`；完整 canonical main → 无 issue；f-string/引号变体通过；
5. Stage 10 repair loop 对新 issue 生成重试反馈，耗尽后显式 fail（不落到 Stage 12）；
6. Stage 12 精确主指标：生成 main 输出 canonical value + `METRICS_JSON` → `metric_contract.ok=true`、`values` 有限、`n_eval=36`、主指标 `resolved_key` 正确；长复合主指标不依赖短键猜测；
7. 回归：P-348（短 `precision` 形状）、P-400（主指标/方向契约）、P-231（guard 补丁）、P-286（attempt 隔离）零回归；全量非重型 pytest 无新增失败。

### 6.2 C 站验收

- 复用 `~/arc-runs/p400-e2e-onsite` 的 Stage 01–11 产物（不重跑 Stage 10 的 113 分钟代码生成）：
  1. 用 P-402 代码对现有 `stage-10/experiment` 做 entrypoint 静态 gate/修复路径验证；由于旧 main.py 缺主指标输出，应被新 gate 识别为 `entrypoint_metric_value_missing`/`entrypoint_metrics_json_missing`，不能静默放行；
  2. Stage 12 结构化读取验证：`_project_1/results.json` 可被读取，`runs/results.json` 保留 6 conditions，`per_condition` 与 `expected_conditions=6` 对齐；
  3. 使用修复后的生成入口（或受控 fixture 补充 canonical value/`METRICS_JSON`）在现有 Stage 10/11 产物上重跑 Stage 12，验证 `metric_contract.ok=true`、`resolved_key=adjusted_detection_delay_at_fixed_fap`、`resolved_source=metric_source`、`n_eval=36`、`layer`/`matched_candidate` 正常；
  4. 如时间允许，下一次全新 run 复验 Stage 10→12 端到端。

## 7. 风险与边界

| 风险 | 缓解 |
|---|---|
| entrypoint gate 静态字符串过严误杀合法写法 | 接受 f-string/字面量/格式化等价模式 + normalize_metric；提供 canonical 示例；失败反馈进入 repair 循环；加多种代码风格单测 |
| 修复循环重生成破坏已有正确逻辑 | 使用最小 issue 反馈 + P-231 补丁边界；修复耗尽显式失败；可加现有 symbol contract 校验 |
| `last_project_dir` 未覆盖所有沙箱协议 | 可选属性 + 唯一 `_project_*` 兜底 + WARNING；不猜多目录；测试本地/docker 命名 |
| 聚合口径与旧指标定义冲突 | 默认宏观 mean 写入 `METRICS_JSON`/results；per_condition 与 expected_conditions 对账；未来非 mean 另立 schema 批 |
| 旧 `precision` 等短名场景回归 | 保留 exact/prefix/mean 形状匹配；P-348/P-400 回归测试 |

## 8. 未决项

- U-1..U-4 已在 §3 最终裁决，无设计未决项。
- 跟踪项（非阻塞）：若未来需要 `median`/`micro` 等非 mean 聚合，另立批次在 `metric_definition` 增加显式 `aggregation` 字段；`METRICS_JSON` 已预留 `aggregation` 键。

## 9. 变更记录

| 版本 | 日期 | 变更 |
|---|---|---|
| 1.0 | 2026-12-21 | P-402 DESIGN 初版；最终裁决 U-1..U-4（Stage 10 生产方契约为主；Sandbox `last_project_dir` + 唯一兜底；entrypoint 静态门 + 修复循环；默认宏观 mean 聚合与 `METRICS_JSON`/results 显式口径） |

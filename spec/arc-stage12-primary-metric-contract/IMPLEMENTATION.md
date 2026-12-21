# 实施方案：Stage 12 主指标产出契约与结构化结果读取修复（P-402）

---
id: arc-stage12-primary-metric-contract-IMPLEMENTATION
type: design
version: 1.1
status: verified
date: 2026-12-21
depends: [arc-stage12-primary-metric-contract-DESIGN, arc-stage12-primary-metric-contract-RESEARCH]
upstream: arc-stage12-primary-metric-contract-DESIGN
---

> **Feature**: arc-stage12-primary-metric-contract（P-402 缺陷型 S1；Stage 10 主指标产出契约 + Stage 12 结构化结果读取/精确匹配；T1）
> **创建日期**: 2026-12-21
> **状态**: verified（S-1..S-6 已实施；本地测试、C 站复验与偏差 D-1 见 §7）
> **Spec 步骤**: Step 1-2 research（RESEARCH v1.1）→ Step 3 design（DESIGN v1.0）→ Step 5-6 implementation
> **基线**: `main` @ `4c08f85`；C 站证据 `~/arc-runs/p400-e2e-onsite`（Stage 10 pass / Stage 11 pass / Stage 12 failed metric_invalid）

---

## 1. 实施目标与边界

### 1.1 目标

闭合 P-402 三条根因缺口（详见 `RESEARCH.md` §2/§3）：

1. Stage 12 不再硬编码读取 `runs/sandbox/_project/results.json`，能够读取本次沙箱实际项目目录 `_project_{n}`（至少 `_project_1`），保留嵌套 `conditions` 与结构化 `results.json`；
2. Stage 10 entrypoint 契约从 fail-open 改为确定性门：主指标 value line、`METRICS_JSON:` 缺失会产生稳定 issue 并进入修复循环；
3. Stage 10 生成代码按声明主指标输出聚合标量/指标 JSON；Stage 12 仅做精确主指标匹配与 `METRICS_JSON` 精确消费，不做 `delay→长主指标名` 启发式映射。

### 1.2 实施边界

- 仅新增/修改与 Stage 10 entrypoint 契约、Stage 12 结果读取与 metric contract 精确匹配直接相关的代码与测试；
- 不修改 Stage 09 提示词/`metric_definition` schema（U-4 默认 mean 写在 `METRICS_JSON`/results，不改 Stage 09 字段）；
- 不修改 Stage 11 `metric_expectation` 语义、P-401 截断恢复、U-3 预算治理；
- 不引入新依赖、不改变 Stage 12 既有 `metric_missing`/`metric_n_eval`/`metric_condition_count` 错误码语义（只修复输入来源/触发条件）；
- 不自动伪造主指标数值；不泛化猜测别名。

## 2. U-1..U-4 裁决到实施切片

| 决策 | 裁决 | 实施切片 |
|---|---|---|
| U-1 | Stage 10 产出契约为主；Stage 12 仅精确兼容 | S-3/S-4（Stage 10 门与生成契约）+ S-5（Stage 12 精确消费，禁止启发式） |
| U-2 | Sandbox 暴露 `last_project_dir` + 唯一 `_project_*` 兜底 | S-1（沙箱属性）+ S-2（Stage 12 结构发现/保留） |
| U-3 | entrypoint 静态确定性门 + 修复循环；不伪造指标 | S-3（issue codes）+ S-4（repair 反馈/耗尽显式失败） |
| U-4 | 默认宏观 `mean`；`METRICS_JSON`/results 显式 `aggregation`/`per_condition`/`n_eval` | S-3/S-4（prompt/生成契约）+ S-2/S-5（Stage 12 消费口径） |

## 3. 详细实施步骤

### 3.1 S-1：沙箱暴露实际项目目录

**目标**：让 Stage 12 能读取本次 `run_project` 实际创建的目录，消除 `_project` 硬编码。

**改动**：

1. `researchclaw/experiment/sandbox.py`：
   - `LocalSandbox.__init__`（或类定义）增加 `self.last_project_dir: Path | None = None`；
   - `run_project()` 在 `sandbox_project = self.workdir / f"_project_{self._run_counter}"`、`mkdir` 之后立即 `self.last_project_dir = sandbox_project`；
   - 早退路径（`validate_entry_point`/缺失 entry）之前也应已记录目录或至少记录已创建目录；保证即使运行失败目录也可定位（若目录尚未创建则保持 None）；
   - 不修改 `SandboxResult` 返回字段，保持兼容。
2. `researchclaw/experiment/docker_sandbox.py`：
   - 同样增加 `self.last_project_dir`，在 `run_project()` 创建 `_docker_project_{counter}` 后记录；若容器结果不回写宿主目录，允许 Stage 12 逻辑在 `results_json_path.exists()` 为 False 时继续现有 fallback（不引入错误读取）。
3. 其它 staging 沙箱（可选/按需）：若其 `workdir` 在宿主且产生 `results.json`，可同样暴露 `last_project_dir`；不在 P-402 强制改造 agent 模式沙箱（biology/stat/collider 已有自身路径逻辑）。
4. 兼容性：未实现该属性的自定义沙箱通过 S-2 唯一 `_project_*` 兜底；多目录时 WARNING 并放弃读取，不猜。

**单测**：
- `LocalSandbox.run_project()` 第一次产生 `_project_1`，`sandbox.last_project_dir == workdir / "_project_1"`；第二次调用更新为 `_project_2`；
- 失败/早退时 `last_project_dir` 行为断言（已创建则指向目录，未创建则 None）。

### 3.2 S-2：Stage 12 结构化结果发现与保留

**目标**：修复 `_execution.py` L850 硬编码；结构化 `results.json` 优先保留；仅无结构化结果时走 stdout 兜底。

**改动**（`researchclaw/pipeline/stage_impls/_execution.py`）：

1. 新增私有 helper（便于单测）：
   ```python
   def _resolve_sandbox_project_dir(sandbox: Any, runs_dir: Path) -> Path | None:
       project = getattr(sandbox, "last_project_dir", None)
       if project is not None:
           return Path(project)
       sandbox_root = runs_dir / "sandbox"
       matches = sorted(sandbox_root.glob("_project_*"))
       if len(matches) == 1:
           return matches[0]
       if len(matches) > 1:
           logger.warning(
               "Stage 12: multiple sandbox project dirs found (%d); "
               "refusing to guess structured results path",
               len(matches),
           )
       return None
   ```
   > 注意：不要使用 `glob("_project_*")` 匹配历史 `.bak`；只匹配本次 `runs/sandbox` 下目录；若未来 `_run_counter` 重置/多调用，`last_project_dir` 优先保证精确。
2. 替换 L850 附近逻辑：
   ```python
   sandbox_project = _resolve_sandbox_project_dir(sandbox, runs_dir)
   results_json_path = sandbox_project / "results.json" if sandbox_project else None
   if results_json_path is not None and results_json_path.exists():
       ...
       structured_results = json.loads(...)
       (runs_dir / "results.json").write_text(
           results_json_path.read_text(encoding="utf-8"), encoding="utf-8"
       )
   ```
   - 保持 `structured_results` 类型 `dict | None`；
   - 不修改原始 `sandbox/_project_1/results.json`；
   - 当 `structured_results is None and effective_metrics` 时保留现有 stdout 自动生成 `runs/results.json`，但加一条明确 WARNING（`structured results missing; falling back to stdout_parsed`）；已有结构化结果时不得覆盖。
3. 提取结构化结果中的契约字段（在原 metric contract 段落 L1149-L1260）：
   - `_contract_n_eval` 优先级：`structured_results` 顶层 `n_eval`（`_payload_number`）→ `METRICS_JSON` payload `n_eval`；
   - `_per_condition` 优先级：`structured_results.get("per_condition")` → `structured_results.get("conditions")` → `METRICS_JSON.per_condition`；保留字典/映射形态；`conditions` 的嵌套值仅用于条件计数，不强制扁平；
   - 保留 `runs/run-1.json` 中现有 `structured_results` 字段（L936-937）。
4. 结果路径回归点：C 站实际 `_project_1/results.json` 含 `hyperparameters` + `conditions`（6 keys）→ `per_condition` 长度 6，`metric_condition_count` 对比 `expected_conditions=6` 通过而不是被跳过。

**单测**：
- `_project_1/results.json` 存在时 `structured_results` 被加载并原样复制；`runs/results.json` 含 `conditions`；
- 无 `last_project_dir` 且仅一个 `_project_1` 时 fallback 成功；存在 `_project_1`/`_project_2` 时返回 None 并 WARNING；
- `structured_results=None` 时仍生成 `stdout_parsed`（回归）；
- `n_eval` / `per_condition` 从结构化顶层/嵌套/`METRICS_JSON` 的优先级断言。

### 3.3 S-3：entrypoint 契约加强（静态确定性门）

**目标**：Stage 10 不再只查 `METRIC_DEF` 字符串；缺失主指标值输出/`METRICS_JSON` 必须产生稳定 issue。

**改动**（`researchclaw/pipeline/entrypoint_contract.py`）：

1. 新增稳定 issue 常量/错误码（与 `EntrypointIssue` dataclass 对齐）：
   - `entrypoint_metric_value_missing`：未找到主指标标量输出行；
   - `entrypoint_metrics_json_missing`：未找到 `METRICS_JSON:` 打印。
2. 新增 helper（建议纯函数、正则/AST 轻量解析，避免执着于单一写法）：
   ```python
   def metric_output_issues(main_code: str, metric: str) -> list[EntrypointIssue]:
       # 1) value line: 允许 print(f"{metric}: {value...}") / 同名格式化/字面量 print("metric: ...")
       #    用 normalize_metric 对比 metric 名，要求输出行包含 `<metric>:` 语义
       # 2) METRICS_JSON: 要求代码中存在打印 METRICS_JSON: 的语句（JSON 具体结构由运行态/Stage 12 验证）
   ```
   - 检查规则建议：
     - `metric` 为空时跳过 metric 特定检查（保持旧调用 `entrypoint_issues(code)` 兼容）；
     - value line 接受 f-string/`.format`/`%`/字符串拼接形式，只要 AST/文本中存在包含 metric（normalize 后）与 `:` 的输出调用；避免误杀引号差异；
     - `METRICS_JSON` 支持 `print("METRICS_JSON: ...")` / `print(f"METRICS_JSON: {json.dumps(...)}")` 等任意含 `METRICS_JSON:` 的输出；
     - 不解析/执行生成代码。
3. 将新 helper 接入带 metric 的入口：
   - `entrypoint_issue_details(main_code, *, metric: str | None = None)` 增加可选 `metric` 参数；有 metric 时追加 `metric_output_issues`；
   - `entrypoint_issues(main_code, *, metric: str | None = None)` 透传；
   - `stage10_preflight._entrypoint_issues(files, metric)`（L145-L179）调用 `entrypoint_issue_details(code, metric=metric)`，把新 issue 转为 `PreflightIssue`（新增对应 preflight code 常量，或沿用稳定 code，保持一致）。
4. 更新 `build_entrypoint_prompt()`（L326-L416）：
   - 保留 canonical `metric_line, value_line`（L363-367）；
   - 第 9 条明确 `METRICS_JSON:` 完整字段：`metric/value/n_eval/per_condition/source/aggregation`，并写明 U-4 宏观 mean 口径（条件级均值再取 mean，`n_eval` 为底层评估记录数，`per_condition` 键为计划条件名）；
   - 明确“缺失 value line 或 METRICS_JSON 会被 entrypoint gate 拒绝并返回修复”。
5. `canonical_metric_lines(metric)` 保持不变（已有两行 canonical 输入）。

**单测**：
- 只含 `METRIC_DEF` 的旧 `main.py` → 同时报 `entrypoint_metric_value_missing`、`entrypoint_metrics_json_missing`；
- 含 `print(f"{metric}: {value:.6f}")` 与 `print(f"METRICS_JSON: {json.dumps(payload)}")` → 无新 issue；
- f-string 引号/字面量/不同格式化写法 → 无 issue；
- `metric=None` 的旧调用行为不变（已有测试零回归）；
- `stage10_preflight._entrypoint_issues` 带 blueprint metric 时 surface 新 code。

### 3.4 S-4：Stage 10 生成/修复闭环消费新 issue

**目标**：新 issue 进入既有 Stage 10 repair 循环，修复耗尽可能显式失败，不伪造值。

**改动**：

1. `researchclaw/pipeline/stage10_preflight.py`：
   - 在 `ENTRYPOINT_*` 常量区新增/复用 `ENTRYPOINT_METRIC_VALUE_MISSING`/`ENTRYPOINT_METRICS_JSON_MISSING`；
   - `_entrypoint_issues(files, metric)` 使用 S-3 的带 metric 校验（见 3.3）；
   - `validate_stage10_candidate()` 汇总这些 issue 后，由 Stage 10 既有 preflight/repair 循环消费（确认调用链后无需新增循环；若 `_code_generation.py` 已有 `_entrypoint_issues` 局部调用，则在有 metric 上下文的调用点传 metric）。
2. `researchclaw/pipeline/stage_impls/_code_generation.py`：
   - L584 `_entrypoint_issues(code)` 与 L2145/L2607/L5868 等调用点核查：能拿到当前 blueprint metric 的位置传入 `metric=...`，无法拿到 metric 的位置保持向后兼容（不新增误杀）；
   - 修复 prompt 已包含缺失项/previous issues 的结构时，把新 issue detail 原样回传（如 `entrypoint_metric_value_missing: ...`），确保模型下一轮补齐 canonical 行；
   - 修复耗尽由既有 Stage 10 gate/loop 显式失败；**禁止**自动补写一个数值或合成主指标；仅保留既有 `patch_entrypoint_guard` 对 `__main__` guard 的合法补丁。
3. 代码生成 prompt 的聚合指引：
   - 在 `build_entrypoint_prompt`/Stage 10 entrypoint repair prompt 中说明：主指标 `value` 按条件计算均值后再对全部条件取 mean；`per_condition` 必须使用计划条件名；`n_eval` 记录参与评估的底部记录数；结果写入 `results.json` 顶层同名字段。
   - 不改 Stage 09 prompt / `metric_definition` schema。

**单测**：
- `validate_stage10_candidate(..., metric="adjusted_detection_delay_at_fixed_fap")` 对缺失 value/METRICS_JSON 的 main.py 返回对应 issue；
- 带完整 canonical 输出及 `METRICS_JSON:` 的 main.py 返回空 issues；
- repair 候选过滤/重试逻辑（若存在）不会接受缺主指标输出的 main.py（用 fake LLM 或直接 helper 测试）；
- 修复耗尽不走 fallback 伪造，最终 Stage 10 结果含对应 entrypoint issue（视既有 Stage 10 失败语义）。

### 3.5 S-5：Stage 12 `METRICS_JSON` 精确消费与结构化字段口径

**目标**：Stage 12 能使用 canonical value line / `METRICS_JSON` / structured results，且保持精确、无启发式。

**改动**（`_execution.py` L1149-L1305、`pipeline/metric_contract.py`）：

1. 解析 stdout `METRICS_JSON:`：
   - 复用现有 `_metrics_json_payload(stdout)`（`_execution.py` L550-L560）；在 metric contract 段落统一解析一次；
   - 校验 payload：`isinstance(dict)`、`normalize_metric(payload["metric"]) == normalize_metric(resolved_key)`、`value` 为 finite number、`n_eval` 为正整数、`per_condition` 为 dict（缺失时仅不覆盖已有 `_per_condition`）；
   - 满足精确匹配时：
     - 若 `effective_metrics` 无 resolved key，注入 `effective_metrics[resolved_key] = float(value)`（或构造 `_contract_metrics={resolved_key: value}`），保证 `validate_metrics` 能取到标量；
     - `_contract_n_eval` 优先 structured 顶层 `n_eval`，其次 payload `n_eval`；
     - `_per_condition` 优先 structured `per_condition`/`conditions`，其次 payload `per_condition`；
     - 记录 aggregation（payload 的 `aggregation` 默认 `"mean"`）到可选诊断字段（不改变 `validate_metrics` 既有必填字段/错误码）；
   - payload 的 `metric` 不匹配 resolved key 时不得静默采用（记录 warning，仍走现有 `metric_missing` 失败路径），避免错误别名。
2. 保留 `candidate_keys`/`metric_values_tagged`/`select_layer` 现有规则（exact、`<prefix>/<key>`、`<key>_mean`）；**不新增** snake_case 尾词拆分或 `delay` 别名启发式；`adjusted_detection_delay_at_fixed_fap` 只能通过 exact key 或 `METRICS_JSON.metric` 精确匹配。
3. `validate_metrics(..., source=...)` 的 source 继续使用既有 `ALLOWED_SOURCES`：structured 读取优先传 `"structured"`（若保留现状则 `"stdout_parsed"`，但不得传 `"measured"` 造成 `metric_source_unknown` warning）；若需要保留 `METRICS_JSON.source="measured"`，只记录原始值/诊断，不直接写入 `validate_metrics` 的 source 参数（或在映射表中显式映射，不在本批扩展 ALLOWED_SOURCES）。
4. 结构化结果优先规则：读取到 `structured_results` 后，`metrics` 优先由 `run-1.json`/`effective_metrics` 的精确主指标 key 或 `METRICS_JSON.value` 提供；flake 时不得用 `per_condition` 数值猜测主指标（除非未来显式聚合声明，本批不做）。
5. `metric_declaration.json` 在 `metric_contract.ok=true` 后继续正常写出；`metric_contract.json` 可新增可选字段 `aggregation`/`n_eval` 以供诊断，保持原有字段兼容。

**单测**：
- 构造 `effective_metrics` 只有 `*_delay_mean` + stdout `METRICS_JSON`（metric 精确相等、value/n_eval/per_condition/aggregation）→ `metric_contract.ok=true`、`values=[value]`、`n_eval=36`、`resolved_key` 正确；
- `METRICS_JSON.metric` 不等于 resolved key → 不被采用，仍 `metric_missing`；
- structured `_project_1/results.json` 含 `conditions`（6 keys）+ 顶层/无顶层 `n_eval` 两种情形；
- `per_condition` 6 vs plan expected 6 通过；5 vs 6 报 `metric_condition_count`；
- 旧 P-348 短 `precision` 形状回归通过（不因禁止新启发式而破坏既有 exact/prefix/mean 支持）。

### 3.6 S-6：测试、文档与 C 站验收

**新增测试文件**：`tests/test_p402_stage12_primary_metric_contract.py`，覆盖：

1. `LocalSandbox.run_project` `last_project_dir`（`_project_1`/`_project_2`）；
2. `_resolve_sandbox_project_dir`：接口优先、唯一 `_project_1` fallback、多目录拒绝并 warning；
3. `_execute_experiment_run` / helper 读取结构化 `results.json` 并保留 `runs/results.json` 的 6 conditions；
4. entrypoint 新 issue codes（只 METRIC_DEF、缺 value、缺 METRICS_JSON、完整 canonical、f-string 变体）；
5. `stage10_preflight._entrypoint_issues` 带 metric 的新 issue；
6. Stage 12 `METRICS_JSON` 精确消费（value/n_eval/per_condition）与不匹配拒绝；
7. `metric_condition_count` 6 vs 6 / 5 vs 6；
8. P-348/P-400/P-231/P-286 回归。

**受影响的既有测试（实施时逐一更新而非弱化断言）**：
- 调用 `entrypoint_issues`/`entrypoint_issue_details` 且使用不完整 main 代码的测试（如 `test_p372_*`/entrypoint contract 相关）；若调用未传 metric 则保持旧行为，若经 `stage10_preflight` 传入 metric 则需要补 canonical value/METRICS_JSON 的 fixture；
- Stage 12 fixture 依赖 `sandbox/_project/results.json` 的测试需改为 `_project_1` 或提供 `last_project_dir`；
- `tests/test_p348_metric_contract.py`、`tests/test_p400_metric_definition_contract.py` 回归确保不变。

**C 站验收（复用 `~/arc-runs/p400-e2e-onsite` Stage 01–11，不重跑 Stage 10 113 分钟）**：

1. 静态验证：对旧 `stage-10/experiment/main.py` 运行 P-402 preflight（带 metric=`adjusted_detection_delay_at_fixed_fap`），应报告 `entrypoint_metric_value_missing` + `entrypoint_metrics_json_missing`，证明 fail-open 已关闭；
2. 结构读取验证：复制 run 到新目录 `p402-onsite-stage12`，保留 Stage 10/11 产物；运行 Stage 12（或调用 helper）确认 `runs/sandbox/_project_1/results.json` 被读取、`runs/results.json` 保留 `conditions`（6 keys）、`metric_condition_count` 生效；
3. 受控入口验证：在新 run 的 `stage-10/experiment/main.py` 副本尾部补入实测聚合输出（基于已算出的 `flat`：条件均值→宏观 mean、`n_eval=36`、`per_condition` 6 键、canonical value line、`METRICS_JSON`），运行 Stage 12，断言 `metric_contract.ok=true`、`resolved_key=adjusted_detection_delay_at_fixed_fap`、`resolved_source=metric_source`、`n_eval=36`、`layer`/`matched_candidate` 正常、`metric_declaration.json` 产出；该副本仅用于现场验证，不覆盖原始 run；
4. 可选：下一次全新 Stage 10→12 run 做端到端回归。

## 4. 实施顺序与 DoD

1. **S-1/S-2**：沙箱属性与 Stage 12 读取修复 + 单测 → 可先验证 `_project_1` 结构读取；
2. **S-3/S-4**：entrypoint 契约与 Stage 10 修复反馈 + 单测 → 静态门验证旧 main 被拒绝；
3. **S-5**：Stage 12 `METRICS_JSON` 精确消费 + 单测 → 受控入口跑 Stage 12；
4. **S-6/文档/门禁**：IMPLEMENTATION/CHECKLIST 更新、PROGRESS、session、dc_validator、step-gate/verify-anchor/step_enforce、派生视图、全量非重型 pytest；
5. **提交/PR**：按 T1 四文档门禁，四文档齐备后 commit/PR；不纳入未跟踪 `researchclaw/data/code_search_cache/`。

**DoD**：
- 新测试全通过；定向回归 + 全量非重型 pytest 无新增失败；
- 旧 `main.py` 被 entrypoint 门正确拒绝，完整 canonical main 通过；
- C 站受控入口 `metric_contract.ok=true` 且 `n_eval=36`/6 conditions 对账通过；
- 所有 spec/repo 门禁与 PR CI 通过；文档 digest/session 绑定完整。

## 5. 风险、兼容性与回退

| 风险 | 缓解 |
|---|---|
| 严格 entrypoint 门误杀已有/合法生成写法 | 可选 metric 参数默认保持旧调用兼容；只对带 metric 的 Stage 10 路径强制；f-string/字面量/format 多形态单测；失败反馈进入 repair |
| 沙箱 `last_project_dir` 在部分实现缺失 | 唯一 `_project_*` 兜底 + 多目录 warning + 不从历史 `.bak` 猜测；新增属性不改 `SandboxResult` |
| `METRICS_JSON` 与 structured 字段冲突 | 明确优先级（structured 顶层 > METRICS_JSON）；仅精确 metric 匹配采用；冲突记录 warning 并维持 fail-closed |
| 聚合口径/旧 P-348 兼容 | 保留 exact/prefix/mean；新增 `METRICS_JSON` 仅精确 key；不增 snake_case 尾词启发式；P-348/P-400 回归 |
| 不重跑 113 分钟 Stage 10 的验证局限 | 使用 Stage 10/11 产物 + 受控 canonical 入口副本验证 Stage 12；文档如实记录；下次全新 run 可选复核 |

## 6. 回退方案

- S-1/S-2 路径与属性为增量功能，可用既有 `structured_results=None` 分支回退；
- S-3/S-4 entrypoint 新 issue 作为独立 gate 逻辑，若现场误杀可在后续配置/补丁中降级为 warning（需另立决策，不在本批默认）；
- S-5 仅增加 `METRICS_JSON` 精确消费分支，旧 exact/prefix/mean 匹配保留，不改变旧通过路径。

## 7. 实施结果与实际读数（2026-12-21）

### 7.1 S-1..S-5 落盘摘要

| 切片 | 实际落盘 |
|---|---|
| S-1 | `sandbox.py`/`docker_sandbox.py` 新增 `last_project_dir`，`run_project` 创建本次 `_project_{n}`/`_docker_project_{n}` 后立即记录（含 entry_point 早退路径）；不改 `SandboxResult` |
| S-2 | `_execution.py` 新增 `_resolve_sandbox_project_dir`（接口属性优先，缺失时仅唯一 `_project_*`，多目录 WARNING 返回 None）；读取后原样复制到 `runs/results.json` 并保留 `structured_results`；仅 `structured_results is None and effective_metrics` 时 stdout 兜底并 WARNING；`n_eval`/`per_condition` 结构化顶层优先、其后仅精确匹配的 `METRICS_JSON` |
| S-3 | `entrypoint_contract.py` 新增稳定常量 `ENTRYPOINT_METRIC_VALUE_MISSING`/`ENTRYPOINT_METRICS_JSON_MISSING` 与 AST 输出检查 `metric_output_issues`（`normalize_metric` 归一化、接受 print/write、f-string/字面量/format/%/简单字符串变量；`metric=None` 保持旧行为）；`build_entrypoint_prompt` 与 `_entrypoint_skeleton`/`file_generation_contract_block` 补齐 value line + `METRICS_JSON` 字段与宏观 mean 口径 |
| S-4 | `stage10_preflight` 对齐新 code；`codegen_evidence.entrypoint_contract_issues`、`code_agent` 专用入口/编辑保护/修复接收、`entrypoint_checkpoint` save/load、`_code_generation` 修复提取/符号修复/最终 entrypoint gate 在 metric 上下文透传度量；`synthesize_entrypoint` 模板输出 canonical value line + `METRICS_JSON`（值来自实测返回/NaN，不伪造）；`patch_entrypoint_guard` 仍仅补 guard |
| S-5 | Stage 12 仅在 `normalize_metric(payload.metric)==normalize_metric(resolved_key)` 且 value 为有限数值时采用 `METRICS_JSON`（注入 resolved key 标量、补全 `n_eval`/`per_condition`、记录 `aggregation`，缺省 `"mean"`）；不匹配仅 WARNING 且不采用 payload 字段；`metric_contract.json` 新增 `n_eval`/`per_condition_count`/`aggregation`；`metric_contract.ok=true` 且方向来源非 `config_fallback` 时写 `stage-12/metric_declaration.json`；`candidate_keys`/`metric_values_tagged`/`select_layer` 未新增启发式别名 |

### 7.2 本地测试读数

- 新增 `tests/test_p402_stage12_primary_metric_contract.py` **28 例**（S-1..S-5、P-348/P-400/P-231/P-286 回归）。
- 定向回归（P-402 新增 + entrypoint/preflight/P-348/P-400/Stage10 相关，具体命令见 CHECKLIST §4.2）：**235 passed**。
- 全量非重型 pytest：**5629 passed / 6 failed（既有环境性失败：Windows shell hooks WinError 193、Keras 3/tf-keras ×4、bash sentinel 路径）/ 111 skipped**（271.60s；相对 P-401 基线 5601 passed 净增 28 passed，无新增失败）。

### 7.3 C 站复验读数（复用 `~/arc-runs/p400-e2e-onsite` Stage 01–11）

- 部署：只读复制 `~/arc-p401-src` 为 `~/arc-p402-src` 并覆盖 P-402 改动生产文件；原 `~/arc-runs/p400-e2e-onsite` 未修改；新 run 副本 `~/arc-runs/p402-onsite-stage12`，隔离契约 smoke 副本 `~/arc-runs/p402-contract-smoke-stage12`（仅用于隔离 P-247 基线门）。
- **静态 fail-closed**：对旧 `stage-10/experiment/main.py` 运行 `validate_stage10_candidate`/`metric_output_issues`，仅报 `entrypoint_metric_value_missing` + `entrypoint_metrics_json_missing`（`preflight_codes` 恰为这两项），证明 fail-open 关闭。
- **结构读取**：旧 main 副本重跑 Stage 12（59.3s 实验）：`runs/results.json` 原样保留 `conditions` 6 键（14731B，与 `_project_1/results.json` 一致），`run-1.json` 含 `structured_results`，`metric_contract.json` `per_condition_count=6`、`n_eval=null`，无 `falling back to stdout_parsed` WARNING；仍因旧 main 无主指标标量报 `metric_missing`+`metric_n_eval`（预期）。
- **受控入口真实基线**：仅在新 run 的 `stage-10/experiment/main.py` 副本尾部补入基于 `summary` 的实测宏观 mean（`per_condition` 6 键、`n_eval=36`、canonical value line、`METRICS_JSON`），重跑 Stage 12：`metric_contract.json` 已正确解析 `values=[264.1388888888889]`、`resolved_key=adjusted_detection_delay_at_fixed_fap`、`resolved_source=metric_source`、`layer=top`、`matched_candidate=adjusted_detection_delay_at_fixed_fap`、`n_eval=36`、`per_condition_count=6`、`aggregation=mean`，**无 `metric_missing`/`metric_n_eval`**；但真实 expectation `baseline=35.0` + `direction=lower` 触发既有 P-247 科学基线门 `metric_not_better_than_baseline: min=264.139 >= baseline=35`，故 `ok=false`/`stage_verdict=failed metric_invalid`，`metric_declaration.json` 按“仅 ok=true 写出”未产出。
- **隔离契约 smoke**：在 `p402-contract-smoke-stage12` 同产物副本中仅移除 expectation 的 `baseline` 键（保留其他 Stage 11 字段与真实受控 main），重跑 Stage 12：`stage_verdict=done/pass/exit_class=ok`，`metric_contract.ok=true`、上述字段全部通过、`metric_declaration.json` 产出（`stage=12, metric=adjusted_detection_delay_at_fixed_fap, direction=minimize, source=exp_plan, aggregation=mean`）；`runs/results.json` 仍保留 6 conditions。
- **偏差 D-1（不伪造、不改既有门）**：真实基线运行无法满足 CHECKLIST 所写 `ok=true`，原因是既有 P-247 `metric_not_better_than_baseline`（实验宏观 delay 264.139 劣于计划 baseline 35），不是 P-402 三项契约缺口；P-402 未修改该科学质量门，也未改真实数值。建议后续另立批次跟进生成实验质量/聚合方案与 Stage 11 baseline 口径；隔离副本仅用于证明 P-402 契约路径能产出 `ok=true`/declaration，不作为真实科学验收结论。

## 8. 变更记录

| 版本 | 日期 | 变更 |
|---|---|---|
| 1.0 | 2026-12-21 | P-402 IMPLEMENTATION 初版：S-1..S-6 详细方案、文件/函数级改动、测试矩阵、C 站复用 Stage 10/11 产物验证方案、DoD/风险/回退 |
| 1.1 | 2026-12-21 | 实施完成：补记 S-1..S-5 实际落盘、本地 28 新测试与全量回归读数、C 站静态/结构/受控入口实测与偏差 D-1（既有 P-247 基线门） |

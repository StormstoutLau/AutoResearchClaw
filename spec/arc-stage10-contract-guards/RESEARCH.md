---
id: arc-stage10-contract-guards-RESEARCH
type: design
version: 1.0
status: verified
date: 2026-12-18
depends: [arc-stage10-monitor-contract-DESIGN, arc-stage10-repair-surface-guards-DESIGN, arc-stage10-generation-resume-gates-DESIGN]
upstream: arc-stage10-monitor-contract-DESIGN
---

# 调研：Stage 10 分段蓝图完整性、数据入口单一真值源与探针修复续写防护——p391 现场失败链根因与机制缺口

> **Feature**: arc-stage10-contract-guards（P-392 立项批，T3 / Layer-0；S1 缺陷型；零生产代码 / 零门禁；后续 T1 小范围机制更新）
> **创建日期**: 2026-12-18
> **状态**: verified（Step 1-2 调研完成；机制设计草案见 [DESIGN.md](./DESIGN.md)）
> **Spec 步骤**: Step 1-2（实施留后续 T1 批）

---

## 1. 调研目标

**核心问题**：

1. P-391 现场复验（`p391-onsite-stage10`）中，S-1 提示词与 S-2 alignment 已生效，但 Stage 10 仍以 `exit_class=probe_contract` 失败于 `dataset_shape: dataset has no 'X' key`。**这条失败链的直接根因、放大器与责任层分别是什么？**
2. 为何既有机制（P-261/P-314/P-315/P-375/P-384/P-386/P-387/P-389/P-391）没有覆盖这三类问题：
   - 分段蓝图 detail 调用 YAML 解析失败被静默跳过，导致 `monitors.py` 无 `classes`、`expected_monitors=[]`、`ensure_monitor_entry_contract` 未触发；
   - 生成 `data.py` 同时有 `load_dataset`（返回 DataLoader 映射）与合法 `get_dataset`，探针 `_call_dataset` 按定义顺序首匹配选中前者；
   - probe 修复回复截断后续写损坏，编译失败后循环在第 1/3 轮 `break`，候选未进入 P-384 preflight，也无拒因 trace。
3. 面向后续 T1 小范围机制更新，是否需要三单元机制护栏（S-1..S-3），每个单元的最小落点、回退开关、与既有测试/语义的兼容边界是什么？哪些问题只能靠局部补丁、哪些必须机制更新？

## 2. 调研方法

### 2.1 使用的工具

| 工具 | 用途 | 查询 / 对象 |
|------|------|------------|
| 仓内 Read / Grep / Python | 本仓蓝图分段、契约注入、探针数据入口、静态返回校验、probe 修复循环与 P-384 预验代码及单测审计（E1） | [code_agent.py](../../researchclaw/pipeline/code_agent.py)、[codegen_evidence.py](../../researchclaw/pipeline/codegen_evidence.py)、[contract_registry.py](../../researchclaw/pipeline/contract_registry.py)、[integration_probe.py](../../researchclaw/pipeline/integration_probe.py)、[validator.py](../../researchclaw/experiment/validator.py)、[_code_generation.py](../../researchclaw/pipeline/stage_impls/_code_generation.py)、[test_p315_blueprint_segmentation.py](../../tests/test_p315_blueprint_segmentation.py)、[test_data_entry_contract.py](../../tests/test_data_entry_contract.py) |
| C 站只读取证（ssh + 只读脚本） | 读取 `p391-onsite-stage10` 的 `stage-10/` 产物、生成代码、蓝图与日志（E1）；对生成 `monitors.py` 另在 `/tmp` 隔离副本做只读探针复核，原 run 目录未改 | `stage_verdict.json`、`probe_report.json`、`alignment_report.json`、`repair_trace.jsonl`、`codegen_diag.json`、`architecture_spec.yaml`、`experiment/data.py`、`experiment/monitors.py`、`p391-stage10.log` |
| 外部检索 | 本批**未调用**（S1 缺陷型豁免，见 §2.3 与 §5.1） | 不适用 |

> 说明：C 站地址在文档中记作 `<C-STATION-HOST>`，不落私网 IP；本批只读取 C 站产物，未修改原 run 目录。

### 2.2 调研范围

- **时间范围**: 本仓 2026-12-18 的 P-391 现场产物与当前代码基线（`feat/p389-generation-resume-gates`，HEAD `0c110c5` 之上的 C-20 登记工作树）
- **领域**: Stage 10 蓝图 segmented 细节生成与合并、数据入口契约与探针候选选择、probe 修复续写/编译/轮次与 trace
- **排除**: 模型质量/监测算法正确性；Stage 11–15；不改门禁/退出码/配置结构与第三方依赖；不改 P-391 S-1..S-4 原验收结论

### 2.3 调研档位（S0 / S1 / S2）

- **档位**: **S1 缺陷型**（根因由现场 E1 产物与当前源码直接确定）
- **最小来源**: 内部 E1 ≥2 条；**实际**: p391 现场只读证据（蓝图/生成代码/日志/verdict/probe/alignment/repair_trace/diag）＋ 本仓源码锚点与既有单测（P-261/P-299/P-314/P-315/P-375/P-384/P-386/P-387/P-389/P-391）
- **豁免说明**: 本批为缺陷型机制修复，失败链与代码缺口均可由 C 站现场产物及仓内源码/单测闭合验证；外部检索不会改变根因判断或最小落点，故按 SPEC_PROCESS S1 缺陷型豁免外部来源（不声称外部检索）。

### 2.4 降级链

| 目标通道 | 实际走到 | 结果 |
|---------|---------|------|
| C 站现场（ssh 只读） | 读取 `p391-onsite-stage10/stage-10` 产物、蓝图 YAML、生成 `data.py`/`monitors.py` 与日志；`/tmp` 隔离副本探针复核 | 命中（见 §3.1）；原 run 未改 |
| 本仓（Read/Grep） | 核对 `_segmented_blueprint`/`_merge_blueprint_details`、`ensure_data_entry_contract`、`contract_registry`、`_call_dataset`/`_check_shapes`、`validate_data_entry_return`、probe 修复循环与 trace | 全部命中（见 §3.2） |
| 外部检索 | 本批不适用（S1 豁免） | 不适用 |

### 2.5 标准工具复用检查（立项前置）

| 问题域 | 候选标准工具 | 接入成本 | 许可 / 离线约束 | 判定 |
|--------|-------------|---------|----------------|------|
| 分段蓝图合并 | 现有 `_blueprint_contract_call` / `_merge_blueprint_details` / `_parse_blueprint`（[code_agent.py](../../researchclaw/pipeline/code_agent.py)） | 低 | 仓内已有、离线 | **复用并在批级 detail 失败时重试一次 + 完整性护栏**；不引入新 YAML 依赖 |
| 数据入口契约 | 现有 `ensure_data_entry_contract`、`is_data_entry_name`、`declared_symbols`（[codegen_evidence.py](../../researchclaw/pipeline/codegen_evidence.py)、[contract_registry.py](../../researchclaw/pipeline/contract_registry.py)） | 低 | 仓内已有、离线 | **复用并补语义判据（canonical `get_dataset` 优先 + 显式 loader 注解识别）** |
| 探针数据候选 | 现有 `_call_dataset` / `_check_shapes` / `_normalize_dataset`（[integration_probe.py](../../researchclaw/pipeline/integration_probe.py)） | 低 | 标准库 `inspect`/`ast`/`types` | **复用并改候选优先级/校验**；不引入第三方 schema 库 |
| 修复续写/编译校验 | 现有 `_request_repair_response`、`_continue_truncated`、`_probe_repair_code` 与 P-375 截断拒绝模式（[_code_generation.py](../../researchclaw/pipeline/stage_impls/_code_generation.py)） | 中 | 仓内已有 | **复用 P-375 模式到 probe 修复路径，保持 `PROBE_REPAIR_ROUNDS=3`** |
| 语法/返回结构校验 | Python `ast` + 运行时 `_check_shapes` | 零 | 标准库 | **采用**；不引入 pylint/pyright/jsonschema |

## 3. 调研发现

### 3.1 内部 E1：p391 现场失败链

#### 3.1.1 p391-onsite-stage10 关键读数（只读）

> 现场：`<C-STATION-HOST>`，部署树 `~/arc-p391-src`（commit `0c110c5` git-archive，无 `.git`），run `~/arc-runs/p391-onsite-stage10`（复制自 p387 基线 run 并清空 `stage-10`/`attempts/stage-10`），日志 `p391-stage10.log`（17:31:57–19:35:05 CST，7387.4 s / 50.77M tokens）。P-389 基线 `p389-onsite-stage10` 为 5462.2 s。

| 时间（CST）/ 产物 | 事件 / 读数 | 关键事实 |
|---|---|---|
| 17:31:57 → 18:09 | Phase 1 blueprint | 首轮截断→重试 65536 截断→compact 解析失败→segmented 采纳 5 文件；日志 2 次 YAML `ParserError`（未加引号类型注解），对应 detail 批次失败被静默跳过；`architecture_spec.yaml` 中 `models.py`/`monitors.py`/`main.py` 仅剩骨架字段（`name/generation_order/dependencies/purpose/max_lines`） |
| 18:09 → 18:50 | Phase 2 逐文件生成 | config 398.9 s / data 421.9 s / models 458.6 s / monitors **1103.9 s**（32768→65536 截断重试 1 次）/ main 465.1 s；总 Phase 2 2848.4 s；`file_smoke` observe 5/5 pass（只查 import/符号） |
| 生成 `monitors.py` | 573 行 / 9 类 | `BaseDriftMonitor` 含 `fit_calibration()`/`score()`，子类继承；模块级 `build_monitor_inputs(dataset=None, config=None)`；无 `Probe monitor contract injected` 日志（`expected_monitors=[]`，`ensure_monitor_entry_contract` 未触发） |
| 生成 `data.py` | 294 行 | 同时存在 `load_dataset(cfg) -> dict[str, DataLoader]`（定义较早）与 `get_dataset(config)`（返回含 `X`/`y_next`/`cal_mask`/`test_mask` 的 mapping）；蓝图 `data.py` 只声明 `load_dataset`（返回 DataLoader 映射），未声明 `get_dataset` |
| alignment / probe | 硬失败仅 `blueprint_symbol_missing`（config/data 常量），无 `core_monitor_missing`；`monitor_contract_status` 对 5 个生成 monitor 类全 `ok` | `probe_report.json`：`failed_step=dataset_shape`，`target=data.py`，`code=dataset_shape`；`steps` 中 `import_modules ✓`、`data:load_dataset ✓`、`dataset_shape ✗`；`error=AssertionError: dataset has no 'X' key` |
| 19:27 → 19:35 | probe repair round 1/3 for `data.py` | `_request_repair_response` 截断续写（3537 chars 后 continuing）后合并文本编译失败：`unindent does not match any outer indentation level (data.py, line 142)`；日志后直接 Stage FAILED；`repair_trace.jsonl` 仅有 `probe_repair_round` 行，无 `probe_candidate_preflight` 行 |
| 隔离诊断（`/tmp` 副本） | 以最小合法 `data.py`/`models.py` 驱动 `run_probe` | `ok=True`；`monitor_inputs:*`/`monitor:*` 对 7 个具体 monitor 类通过、`entrypoint` 通过；证明生成 monitor 实现本身可通过契约，失败点是 data 入口选择 |

#### 3.1.2 代码缺口审计（本仓当前基线 E1）

| 缺口 | 事实与锚点 | 对 p391 失败链的作用 |
|---|---|---|
| **G-1 segmented detail 失败静默采纳骨架** | `_segmented_blueprint`（[code_agent.py L1242-L1279](../../researchclaw/pipeline/code_agent.py#L1242-L1279)）对每个 detail 批次调用 `_blueprint_contract_call`（L1281-L1295）；失败返回 `None` 时 `_merge_blueprint_details`（L1307-L1333）只合并非空 `classes`/`functions`/`required_symbols`，不记录失败、不重试、不校验完整性 | p391 两次 detail YAML 解析失败 → `models/monitors/main` 无细节；`ensure_monitor_entry_contract` 与 `expected_monitors` 失明，仅靠单文件 Rule 12 提示词偶然补出 hook |
| **G-2 `ensure_data_entry_contract` 仅按名称短路** | `ensure_data_entry_contract`（[codegen_evidence.py L457-L532](../../researchclaw/pipeline/codegen_evidence.py#L457-L532)）判定“存在任意 `_is_data_entry_name` 函数即不注入”；`_is_data_entry_name`（[contract_registry.py L40-L44](../../researchclaw/pipeline/contract_registry.py#L40-L44)，前缀见 L19-L20）接受 `load_dataset`。既有测试 [test_data_entry_contract.py L79-L93](../../tests/test_data_entry_contract.py#L79-L93) 钉住了“仅有 `load_dataset` 名称时不注入” | 蓝图声明 `load_dataset(cfg) -> dict[str, torch.utils.data.DataLoader]` 却无 `get_dataset`；ensure 误判契约已满足，未注入 canonical `get_dataset` |
| **G-3 探针 `_call_dataset` 首匹配、不校验返回形状** | `_call_dataset`（[integration_probe.py L841-L859](../../researchclaw/pipeline/integration_probe.py#L841-L859)）按模块 `vars` 定义顺序取第一个名称匹配 `DATA_PREFIXES + 'dataset'` 的可调用对象；`_check_shapes`（L870-L895）在返回后才检查 `'X'`；`run()` 数据入口（L1518-L1554）不尝试其他候选 | `data.py` 中 `load_dataset` 定义早于 `get_dataset`，探针调用 `load_dataset` 得到 DataLoader dict 后在 `dataset_shape` 失败，合法 `get_dataset` 从未被尝试 |
| **G-4 静态返回/完整性检查看不到 DataLoader 映射歧义** | `validate_data_entry_return`（[validator.py L503-L580](../../researchclaw/experiment/validator.py#L503-L580)）只拦截返回本地非 Mapping 类的函数；`dict[str, DataLoader]` 是 `dict` 注解，且函数确有 `return`；`check_entry_completeness` 只查 return 存在 | 蓝图/生成代码静态检查均通过；`file_smoke` observe 仅 import/符号，不执行数据形状 |
| **G-5 probe 修复续写未校验且首轮失败即 `break`** | `_request_repair_response`（[_code_generation.py L807-L830](../../researchclaw/pipeline/stage_impls/_code_generation.py#L807-L830)）对截断回复调用 `_continue_truncated`（L1683-L1715）直接拼接；probe 修复循环（L5078-L5260）在 `compile()` 失败（L5194-L5201）时 `continue`，最终 `if not _probe_repaired: break`（L5251-L5252）结束 3 轮预算；trace 仅记录 preflight 前阶段（L5109-L5122），compile-invalid 候选无 trace 行 | p391 data.py 修复 round 1 续写合并后缩进损坏，编译失败即 `break`，剩余 2 轮未使用；P-384 preflight/P-391 S-4 无候选可评、无 trace 可查 |
| **G-6 `dataset_shape` 无符号级修复目标** | `_probe_symbols_for_target`（[_code_generation.py L893-L904](../../researchclaw/pipeline/stage_impls/_code_generation.py#L893-L904)）只为带 `:` 的细步（如 `monitor:Class`）返回符号，`dataset_shape` 返回 `[]`；只能走整文件修复 | 294 行 `data.py` 整文件重写更易截断/续写损坏，且无法定向修补数据入口函数 |
| **G-7 P-391 S-1/S-4 现场盲区** | `ensure_monitor_entry_contract` 只遍历蓝图 `classes` 中以 `Monitor` 结尾的类（[codegen_evidence.py L679-L767](../../researchclaw/pipeline/codegen_evidence.py#L679-L767)）；`expected_monitors` 来自同一蓝图声明；`probe_candidate_preflight` 只在编译通过的候选上运行 | segmented 骨架无 `classes` 时 S-1 确定性注入空跑、`expected_monitors=[]`；编译失败候选不进入 preflight，S-4 的 `progressed` 现场无机会生效 |

### 3.2 外部锚点与工程做法

本批 S1 缺陷型不检索外部来源；机制选择沿用仓内既有先例：fail-fast（P-384 preflight 拒绝无进展候选）、截断回复拒绝（P-375）、确定性契约注入（P-261/P-294/P-391）、代码修复预算与 smoke（P-268/P-387/P-389）。没有需要外部文献裁决的设计取舍。

### 3.3 空白点总结

1. **分段蓝图的鲁棒性只覆盖“骨架必须 ≥2 文件”，未覆盖“细节批次必须落地/可观测”**；detail 失败吞掉后，所有下游 `ensure_*` 与 `expected_monitors` 都可能在无声明对象上静默空跑。
2. **数据入口契约有名称无语义，且规划、注入、探针选择三处各说各话**：prompt 要求 `get_dataset`，ensure 接受任意 `*dataset` 名，probe 取定义顺序首个；`load_dataset -> dict[str, DataLoader]` 成为合法“假入口”。
3. **probe 修复失败路径没有区分“编译无效”与“预验无进展”**：前者本可在预算内重试，却被同一 `break` 提前终止；续写拼接无语法/边界守卫，且缺少 compile-invalid trace 与数据入口符号级修复目标。

## 4. 综合分析

### 4.1 从现象到根因

`p391-onsite-stage10` 失败链可分解为三段：

1. **上游放大器（蓝图细节丢失）**：Phase 1 截断后进入 segmented 路径；detail 批次因未加引号类型注解触发 YAML ParserError，`_blueprint_contract_call` 返回 `None`，`_merge_blueprint_details` 静默跳过，最终蓝图缺 `classes/functions`。S-1 提示词 Rule 12 仍让 `monitors.py` 生成了 hooks，但蓝图声明缺失使 `ensure_monitor_entry_contract` 与 `expected_monitors` 未参与，属于“机制被绕开后靠提示词兜底”的脆弱状态。
2. **直接故障（数据入口选择歧义）**：生成 `data.py` 中 `load_dataset`（蓝图声明返回 `dict[str, DataLoader]`）定义在合法 `get_dataset` 之前；`_call_dataset` 首匹配 `load_dataset`，返回 mapping 但其键是 DataLoader 而非 `X`；`_check_shapes` 报 `dataset has no 'X' key`，`get_dataset` 从未被调用。`ensure_data_entry_contract` 因 `load_dataset` 名称匹配短路，未注入 canonical `get_dataset`。
3. **修复放大器（续写损坏 + 早退）**：probe 修复 round 1/3 截断后 `_continue_truncated` 直接拼接，产生缩进错误；`compile()` 失败后未写候选、`_probe_repaired=0` 触发 `break`，round 2–3 未使用，P-384 preflight 与 P-391 S-4 完全未触发。结果 Stage 10 在 `monitors` 探针之前失败。

### 4.2 备选方案对比

| 方案 | 覆盖度 | 代价/风险 | 判定 |
|---|---|---|---|
| **仅打补丁**：`_call_dataset` 优先 `get_dataset` 或尝试下一候选 | 只修复直接故障（本次 `load_dataset` 歧义）；可让该 run 越过 dataset_shape | 分段蓝图 detail 丢失仍会使 ensure/expected 失明；修复续写损坏仍 1/3 轮早退；下个蓝图变体可能再生成其他 `*dataset` 假入口 | **不足**；可作为 S-2 内的最小行为，但不能替代机制护栏 |
| **仅加强提示词** | 低 | 模型仍可能不遵守；segmented 解析失败与探针候选顺序不受控 | **拒绝**（历史已证明提示词不能替代契约约束） |
| **三单元机制更新（本批建议）**：S-1 分段 detail 重试/完整性护栏/诊断；S-2 数据入口单一真值源（ensure 语义 + probe canonical 优先）；S-3 修复续写校验/编译失败重试/trace/数据入口符号目标 | 覆盖三段失败链；单元可独立回退；不改门禁/退出码/依赖 | 需更新 P-315 旧测试（unparseable detail keeps skeleton）与 data entry 测试新增用例；每单元有独立常量开关 | **采用**（后续 T1 小范围实施） |
| 放宽探针接受任意 dict / 自动包装 `load_dataset` | 可能让本次通过 | 破坏 data 契约与潜在评估语义；掩盖蓝图/生成缺陷 | **拒绝** |
| 增加 `PROBE_REPAIR_ROUNDS` 或自动 AST 重写生成代码 | 高风险 | 违反既有预算/不自动改写生成代码的边界；不能解决根因 | **拒绝** |

### 4.3 对设计的输入

- S-1 必须断言“detail 批次失败后不静默采纳缺细节骨架”，并把 `detail_failures`/`detail_retries` 写入 `codegen_diag`（或日志中可核对），同时保留旧行为回退常量。
- S-2 必须统一 `ensure_data_entry_contract` 与 `_call_dataset` 的语义，且以兼容旧测试的方式区分“仅名称的 legacy `load_dataset`”与“显式返回 DataLoader 映射的伪入口”。
- S-3 必须把续写拼接/编译失败与 P-384“预验无进展”区分：前者允许在 `PROBE_REPAIR_ROUNDS=3` 内继续，后者保持原 `break`；所有被拒候选写 trace，`dataset_shape` 支持数据入口符号级修复。

## 5. 幻觉抑制审查

### 5.1 外部来源核验表

不适用（S1 缺陷型豁免外部检索；本批结论仅基于 §3.1 的 E1 现场证据与 §3.2 源码/单测锚点）。

### 5.2 技术声明核验

| 声明 | 证据 |
|---|---|
| p391 `monitors.py` 生成含 hooks 但蓝图无 classes | 现场 `experiment/monitors.py` grep/AST、`architecture_spec.yaml`、`p391-stage10.log`、`codegen_diag.json`（§3.1.1） |
| 探针选中 `load_dataset` 而非 `get_dataset` | `probe_report.json` 的 `data:load_dataset`/`dataset_shape` 步骤与 `experiment/data.py` 函数顺序；源码 `_call_dataset`（L841-L859） |
| `ensure_data_entry_contract` 因 `load_dataset` 短路 | 源码 L486-L490 + `contract_registry.py` L19-L20/L40-L44；蓝图 data.py 无 `get_dataset`；无注入日志 |
| probe 修复 1/3 轮后 `break` 且无 preflight trace | `p391-stage10.log` 19:29-19:35 行、`repair_trace.jsonl` 行数、源码 L5194-L5252 |
| 隔离探针复核 monitor 类可通过 | `/tmp` 副本运行 `run_probe` 输出 `ok=True` 与 7 个 monitor 类步骤（未改原 run） |

### 5.3 局限与待修正项

- p391 现场只暴露 `dataset_shape` 这一种 data 失败形态；S-2 设计只覆盖“多候选/伪入口/显式 DataLoader 注解”的最小切口，不声称覆盖所有数据返回契约变体。
- S-1 完整性判据需在 T1 用 P-315 现有测试与新建 fixture 校准，避免对合法极简文件误伤。
- S-3 续写校验只在 `.py` 文件与 probe 修复路径加护栏，不改变其他 repair 路径（P-375 多文件合并逻辑保留）。

## 6. 对设计输入（四元块）

### 6.1 D-1 分段蓝图 detail 完整性护栏

- **决策**：`_segmented_blueprint` 对每个 detail 批次失败重试一次（YAML 安全提示）；重试仍失败或合并后任意文件缺 `classes`/`functions`/`required_symbols` 时，不采纳缺细节骨架，记录 `detail_failures`/`detail_retries` 诊断；回退常量 `BLUEPRINT_DETAIL_GUARD_ENABLED=False` 恢复 P-315 原行为。
- **判据**：detail 调用返回 None/解析异常 → 重试 1 次；合并后完整性谓词 `all(file_has_detail(f) for f in files)`；失败时返回 `(None, "")` 走既有 fallback，不产出半骨架 canonical。
- **触发**：T1 S-1；**证据**：E1（§3.1.1 18:00–18:03 日志、最终 YAML）；**反例**：legacy P-315 测试 `test_unparseable_detail_keeps_skeleton` 需更新并在回退常量下保留旧行为。

### 6.2 D-2 数据入口单一真值源与探针候选选择

- **决策**：`ensure_data_entry_contract` 以 `get_dataset` 为 canonical；仅当声明中已有 `get_dataset`，或仅存在名称兼容且未显式暴露 DataLoader/loader 语义的 legacy entry 时不注入；对 `load_dataset` 带有 `DataLoader` 注解/返回语义的声明视为未满足并注入 `get_dataset`。探针 `_call_dataset` 在存在 `get_dataset` 时优先调用它；无 canonical 时保持 legacy 名称候选行为（必要时校验/回退），不破坏既有单测。回退常量 `DATA_ENTRY_CANONICAL_GUARD_ENABLED=False`。
- **判据**：`get_dataset` 存在 → 不注入；仅有 `load_dataset` 且其 signature/pseudocode 含 `DataLoader`/`dataloader` → 注入 `get_dataset`；仅有名称的 legacy `load_dataset`（旧测试 fixture）→ 保持不注入；生成文件同时含两者时 probe 选 `get_dataset`。
- **触发**：T1 S-2；**证据**：E1（§3.1.1 data.py 与 probe_report；[test_data_entry_contract.py L79-L93](../../tests/test_data_entry_contract.py#L79-L93)）；**反例**：仅把 ensure 改成总是注入 `get_dataset` 会破坏既有 legacy fixture 预期（需保留兼容分支）。

### 6.3 D-3 probe 修复续写校验、编译失败重试与符号目标

- **决策**：对 probe 修复的截断续写合并结果做语法/编译校验（P-375 模式）；编译无效候选不写盘、记录 `probe_candidate_rejected` trace（含 `reason=compile_error/continuation_invalid`、`round`、`target`、`error`），在 `PROBE_REPAIR_ROUNDS=3` 内允许下一轮干净重试（同一诊断连续无效也受轮数约束）；预验 `no_progress`/回归拒绝仍保持原 `break`。`_probe_symbols_for_target` 为 `dataset_shape`/`dataset_none` 返回目标文件中的数据入口符号（优先 `get_dataset`，否则白名单候选），走符号级修复。回退常量 `PROBE_REPAIR_RESILIENCE_ENABLED=False`。
- **判据**：compile-invalid 候选 `accepted=False`、无文件覆盖、trace 有拒因、`rounds < 3` 时继续；P-384 preflight 拒绝路径的 `break` 与 `PROBE_REPAIR_ROUNDS` 不变；符号目标仅用于数据入口步骤。
- **触发**：T1 S-3；**证据**：E1（§3.1.1 19:29–19:35 日志与 `repair_trace.jsonl`；源码 L5194-L5252、L807-L830、L893-L904）；**反例**：若对所有 preflight 拒绝都重试，会回归 P-384 无进展保护。

### 6.4 非目标（明确不做）

- 不改变 `exit_codes.py`、`RETRYABLE_EXIT_CLASSES`、`gate_registry`、pre-commit/CI 门禁；
- 不改 P-268 compile 门、P-375 多文件 repair 截断合并逻辑、P-384 预验判定（除 trace 与 S-3 的编译前置分类外）、P-386/P-387/P-389/P-391 既有语义；
- 不自动 AST 改写生成后的用户代码；不放宽探针/alignment 判据；不增加第三方依赖；
- 不改变 `PROBE_REPAIR_ROUNDS=3` 与模型调用预算策略（重试仅在原轮次预算内）；
- 不把本批扩展为外部调研或全面重构代码生成器。

## 7. 结论

P-391 现场失败不是 monitor 契约回归，而是三段叠加：分段蓝图 detail 失败被静默跳过 → 数据入口 `load_dataset` 被 `ensure`/探针误选 → probe 修复续写损坏后编译失败提前退出。单点 `_call_dataset` 补丁只能止血，不能覆盖分段完整性与修复轮次机制缺口。建议按 S-1..S-3 做一次 T1 小范围机制更新，保持红→绿测试、独立回退开关与既有门禁/退出码不变；详细接口、不变式与实施顺序见 [DESIGN.md](./DESIGN.md)。

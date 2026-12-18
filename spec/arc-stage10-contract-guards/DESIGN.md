---
id: arc-stage10-contract-guards-DESIGN
type: design
version: 1.0
status: draft
date: 2026-12-18
depends: [arc-stage10-contract-guards-RESEARCH, arc-stage10-monitor-contract-DESIGN, arc-stage10-generation-resume-gates-DESIGN]
upstream: arc-stage10-contract-guards-RESEARCH
---

# 设计：Stage 10 分段蓝图完整性、数据入口单一真值源与探针修复续写护栏

> **Feature**: arc-stage10-contract-guards（P-392 立项批，T3 / Layer-0；S1 缺陷型；本批只出调研与设计草案，零生产代码 / 零门禁；后续 T1 小范围机制更新）
> **创建日期**: 2026-12-18
> **状态**: draft（Step 3-4 设计草案，待 T1 实施）
> **Spec 步骤**: Step 3-4（设计）
> **基于调研**: [RESEARCH.md](./RESEARCH.md)

---

## 1. 设计目标

把 P-391 现场暴露的「segmented 蓝图 detail 解析失败被静默跳过 → `ensure_*`/`expected_monitors` 失明 → 生成 `data.py` 的 `load_dataset`（DataLoader 映射）被 ensure 与探针首匹配选中 → probe 修复续写损坏且首轮编译失败即 break」链路，收敛为三个可独立回退的小范围机制单元：

| 单元 | 一句话 | 主要落点 |
|---|---|---|
| **S-1 分段蓝图细节完整性** | segmented detail 批次失败必须重试一次并留下诊断；合并不完整时不得静默采纳缺细节骨架 | `code_agent.py`（`_segmented_blueprint`/`_blueprint_contract_call`/`_merge_blueprint_details`/segmented 诊断）、`codegen_diag.json` |
| **S-2 数据入口单一真值源** | `ensure_data_entry_contract` 识别“显式 DataLoader 伪入口”并补 canonical `get_dataset`；探针存在 `get_dataset` 时优先调用它 | `codegen_evidence.py`、`contract_registry.py`（语义 helper）、`integration_probe.py`（`PROBE_SCRIPT` 的 `_call_dataset`） |
| **S-3 探针修复续写与轮次护栏** | probe 修复续写合并做编译校验；编译无效候选记 trace 并在原 3 轮预算内继续；`dataset_shape`/`dataset_none` 映射数据入口符号级修复 | `_code_generation.py`（probe repair 循环、`_request_repair_response` 调用侧、`_probe_symbols_for_target`、`repair_trace.jsonl`） |

**非目标**：不改 `exit_codes.py`/`RETRYABLE_EXIT_CLASSES`/`gate_registry`/pre-commit/CI；不改 P-268 compile 门、P-375 多文件 repair 截断合并、P-384 preflight 的 no_progress/回归判定（除新增编译前置分类 trace）、P-386/P-387/P-389/P-391 既有语义；不改 `PROBE_REPAIR_ROUNDS=3`；不自动 AST 改写生成后的用户代码；不放宽探针/alignment 判据；不增加第三方依赖；不把 alignment 改为硬门禁。

## 2. 设计依据

### 2.1 调研发现到设计决策

| 调研发现（RESEARCH） | 设计决策 | 依据 |
|---|---|---|
| G-1 p391 segmented 2 次 detail 调用 YAML ParserError 被 `_merge_blueprint_details` 静默跳过；`models/monitors/main` 仅剩骨架；`_is_valid_blueprint` 不检查每文件细节 | **S-1**：detail 批次失败重试一次（YAML 安全后缀）；合并结果做完整性谓词，不完整不采纳骨架（返回 `(None,"")`）；记录 `detail_failures`/`detail_retries`；常量回退 P-315 原行为 | RESEARCH §3.1.1/§3.1.2 G-1；P-315 现有测试 [test_p315_blueprint_segmentation.py L149-L164](../../tests/test_p315_blueprint_segmentation.py#L149-L164) |
| G-2 `ensure_data_entry_contract` 只看 `_is_data_entry_name`；`load_dataset -> dict[str, DataLoader]` 被误当满足，未注入 `get_dataset`；旧测试 `test_no_injection_when_whitelisted_entry_already_declared` 仅以名称 `load_dataset` 钉住 legacy 行为 | **S-2**：canonical `get_dataset` 优先；仅当已声明 `get_dataset`，或 legacy 白名单条目未显式暴露 loader 语义时不注入；显式 `DataLoader` 注解/返回语义 → 视为不满足并注入 `get_dataset` | RESEARCH §3.1.2 G-2；[test_data_entry_contract.py L79-L93](../../tests/test_data_entry_contract.py#L79-L93)；p391 蓝图 data.py 声明 `load_dataset(cfg) -> dict[str, torch.utils.data.DataLoader]` |
| G-3 探针 `_call_dataset` 按模块定义顺序首匹配 `*dataset` 名称；`load_dataset` 定义在 `get_dataset` 前，返回 DataLoader dict 后 `_check_shapes` 报缺 `'X'`，合法 `get_dataset` 未尝试 | **S-2**：模块内存在 `get_dataset` 时优先调用；无 canonical 时保留现有白名单/定义顺序候选行为（单候选测试文本/错误不变）；若 canonical 存在但形状失败，不静默降级到任意 legacy 入口，仍以 `dataset_shape` 失败交由修复 | RESEARCH §3.1.1/§3.1.2 G-3；[integration_probe.py L841-L859](../../researchclaw/pipeline/integration_probe.py#L841-L859)、L870-L895、L1518-L1554 |
| G-4 `validate_data_entry_return` 只拦本地非 Mapping 类；`check_entry_completeness` 只查 return 存在；`file_smoke` observe 仅 import/符号 | 本批不扩大静态推断（避免脆弱的注释/注解解析）；优先靠 S-2 ensure + 探针运行时候选选择 + S-3 符号级修复；静态校验保留原语义 | RESEARCH §3.1.2 G-4；[validator.py L503-L580](../../researchclaw/experiment/validator.py#L503-L580) |
| G-5 `_request_repair_response` 续写直接拼接，无语法校验；probe 修复 compile 失败 `continue` 后 `_probe_repaired=0` 触发 `break`，3 轮只用 1 轮；compile-invalid 候选无 trace；P-375 截断拒绝只覆盖多文件 repair 合并 | **S-3**：probe 修复续写合并结果做编译校验；编译无效候选不写盘，记 `probe_candidate_rejected` trace（`reason=compile_error/continuation_invalid`），在同一轮循环内允许继续到下一轮直到 `PROBE_REPAIR_ROUNDS`；预验 `no_progress`/回归拒绝仍保留原 `break`；常量回退 | RESEARCH §3.1.1/§3.1.2 G-5；[_code_generation.py L5194-L5252](../../researchclaw/pipeline/stage_impls/_code_generation.py#L5194-L5252)、L807-L830、L1683-L1715 |
| G-6 `_probe_symbols_for_target` 对 `dataset_shape`/`dataset_none` 返回 `[]`，只能整文件重写（294 行，易截断续写） | **S-3**：为数据入口步骤返回目标文件顶层数据入口函数名（优先 `get_dataset`，否则白名单候选）；symbol repair 复用现有流程；找不到符号则维持整文件修复 | RESEARCH §3.1.2 G-6；[_code_generation.py L893-L904](../../researchclaw/pipeline/stage_impls/_code_generation.py#L893-L904) |
| G-7 segmented 骨架无 `classes` 时 `ensure_monitor_entry_contract`/`expected_monitors` 空跑；P-391 S-4 依赖 preflight，compile-invalid 候选到不了 preflight | S-1 完整性护栏确保后续蓝图有 monitor 类声明；S-3 对编译无效候选提供可见 trace 与重试，让后续轮次有机会产出可进 preflight 的候选；S-1/S-2/S-3 均有独立常量开关 | RESEARCH §3.1.2 G-7；P-391 [CHECKLIST §9](../arc-stage10-monitor-contract/CHECKLIST.md) |

### 2.2 相关 ADR / 既有约束

| 约束 | 内容 | 对本设计的影响 |
|---|---|---|
| ADR-0010（吸收三问） | 放哪层 / 激活条件 / 未激活副作用=0 | 全部属 Layer-1 运行时行为（Stage 10 蓝图/生成探针/修复循环），由后续 T1 实施；本批零代码；每单元有独立回退常量，关闭后行为回到 P-315/P-261/P-375/P-384 原始语义 |
| P-315 蓝图分段 | 骨架 + 每 detail 批次合并、批次顺序/文件顺序不得重排 | S-1 保持批次/顺序/合并规则不变，只把 detail 失败从“静默跳过”改为“重试 + 完整性护栏 + 诊断”；回退常量保留旧行为 |
| P-261/P-299 数据入口契约 | ensure 在 canonical 写盘/resume 注入；`validate_data_entry_return` 拦本地非 Mapping 返回 | S-2 保留 canonical/resume 两处接线与注入文案（`X`/`y_next`/`config.data.input_dim`）；只在注入判定增加 loader 语义识别；不改 validator 既有判据 |
| P-375 截断回复防护 | 多文件 merge 路径拒绝/续写仍截断的回复 | S-3 将同类编译/续写校验用于 probe repair 路径，不修改 `_extract_mergeable_repair_files` 逻辑与阈值 |
| P-384 候选预验 | 只接受 preflight 判定 accepted 且写盘成功；no_progress/回归拒绝后循环 break | S-3 仅在“未进入 preflight 的编译/续写无效候选”上扩展重试，不改 preflight 判定条件与轮数上限 |
| P-391 monitor 契约 | S-1 ensure/单文件 Rule 12；S-2 alignment 同口径；S-4 预验进展 | S-1 完整性护栏让蓝图 `classes` 可保留，`ensure_monitor_entry_contract` 与 `expected_monitors` 恢复参与；不改 monitor 判据/进程 |
| 零新增依赖 / 不改门禁与退出码 | 既有红线 | S-1..S-3 只用 stdlib（`ast`、`compile`、`inspect` 等）与仓内模块；不改 `exit_codes.py`/退出码表/pre-commit/CI |

## 3. 机制设计

### 3.1 S-1 分段蓝图 detail 重试、完整性护栏与诊断

**位置**：`researchclaw/pipeline/code_agent.py` 的 `_segmented_blueprint`（L1242-L1279）、`_blueprint_contract_call`（L1281-L1295）、`_merge_blueprint_details`（L1307-L1333）；诊断写入 `codegen_diag`（沿用 P-389 的落盘路径）。

**行为**：
1. **detail 批次失败重试一次**：`_blueprint_contract_call` 返回 `None`（YAML 解析失败/空响应/异常）时，使用带 YAML 安全后缀的提示重试一次：明确要求“所有 signature/type/pseudocode 字符串使用单引号或安全双引号；不要在非引号标量中出现未转义双引号；不得省略文件条目”。重试次数常量 `BLUEPRINT_DETAIL_RETRIES = 1`。
2. **合并结果完整性谓词**：新增纯函数 `_segmented_blueprint_complete(blueprint) -> tuple[bool, list[str]]`：
   - 对每个 file entry，要求至少一个非空细节字段：`classes` 或 `functions` 或 `required_symbols`；
   - 返回 `(ok, missing_file_names)`；不检查具体字段合法性（沿用 `_is_valid_blueprint` 对文件数/顺序的既有校验）。
3. **失败处理（fail-closed）**：若有 detail 批次重试后仍失败或合并后 `not complete`：
   - 记录诊断 `detail_failures`（失败批次的文件名/原因）、`detail_retries`；
   - 日志 warning（含缺失文件列表，不含代码正文）；
   - **不采纳**缺细节骨架：`_segmented_blueprint` 返回 `(None, "")`，交由既有调用链走原有 fallback/报错路径（不产出 canonical 半骨架，避免下游 ensure/expected_monitors 在空声明上静默空跑）。
4. **成功诊断**：采纳 segmented 蓝图时在 diag 记 `blueprint_segmentation: {"adopted": true, "files": n, "detail_retries": k, "detail_failures": []}`；回退时 `adopted: false` 及失败列表。
5. **回退开关**：模块常量 `BLUEPRINT_DETAIL_GUARD_ENABLED = True`；置 `False` 时恢复 P-315 原行为（不重试、不校验完整性、静默保留骨架），旧测试 `test_unparseable_detail_keeps_skeleton` 在该开关下仍可通过。T1 需将默认启用情形下的旧测试改为新契约（unparseable detail 返回 `(None, "")`）并新增回退测试。

**理由**：P-391 现场证明 detail 解析失败会让 `ensure_monitor_entry_contract`/`expected_monitors` 失明；仅靠提示词或单文件规则 12 兜底不可靠。fail-closed 比“保留骨架继续生成”更诚实：若不完整蓝图无法被采纳，应在 Phase 1 暴露并进入既有 yaml/repair 通道，而不是直到 probe 才以不相关错误失败。

### 3.2 S-2 数据入口单一真值源：ensure 语义判定 + 探针 canonical 优先

**位置**：`researchclaw/pipeline/codegen_evidence.py` 的 `ensure_data_entry_contract`（L457-L532）与判定 helper；`researchclaw/pipeline/contract_registry.py`（L19-L44，可加语义 helper）；`researchclaw/pipeline/integration_probe.py` 的 `PROBE_SCRIPT` `_call_dataset`（L841-L859）。

**契约定义**：
- **canonical data entry**：模块级函数 `get_dataset(config=None)`，返回 mapping，至少包含 `'X'`，并带 `'y_next'`/`'cal_mask'`/`'test_mask'`（与既有探针 `_check_shapes` 一致）。
- **legacy 兼容入口**：白名单前缀 + `dataset` 后缀的 `load_dataset`/`make_dataset`/`build_dataset`/`get_dataset`；当蓝图/生成代码只有 legacy 名称且未显式声明 loader 语义时，保持 P-261 兼容不拒。

**ensure 判定（`ensure_data_entry_contract`）**：
1. 若 data 模块声明的 `functions` 已包含 `get_dataset` → 不注入，返回 `False`。
2. 否则收集白名单 data entry 声明；若存在至少一个条目，检查其声明是否显式暴露“加载器/DataLoader 映射”语义：
   - 检查 `signature`/`return_type`/`pseudocode`/`description` 文本（小写归一化）是否包含 `dataloader` 或 `torch.utils.data.dataloader`，或 `dict[str, ...loader]` 模式；
   - 若显式命中 loader 语义 → 视为不满足 data 返回契约，继续注入 `get_dataset(config)`（返回 mapping 的契约伪代码沿用 P-261 文案）；
   - 若未显式命中（例如旧 fixture 只有 `{"name":"load_dataset"}`）→ 保持 legacy 兼容，不注入，返回 `False`。
3. 若 data 模块无任何白名单入口 → 维持 P-261 原注入行为 `get_dataset`。
4. 幂等：已有 `get_dataset` 不重复注入；注入只追加函数，不删除/重排 `load_dataset` 等既有声明。
5. **回退开关**：`DATA_ENTRY_CANONICAL_GUARD_ENABLED = True`；置 `False` 时退回仅名称白名单判定（P-261 原行为）。

**探针候选选择（`_call_dataset`）**：
1. 模块扫描顺序与既有 `modules` 顺序保持一致；在单个模块内，优先查找 `get_dataset`（若存在且可调用）作为唯一 canonical 候选；若模块无 `get_dataset`，按原有白名单前缀/后缀与定义顺序收集 legacy 候选（保持现有单候选测试的错误文本/步骤不变）。
2. 若 canonical 存在：调用它并按其返回值走既有 `_normalize_dataset`/`_check_shapes`；若形状失败，仍以 `dataset_shape` 失败（不静默降级去调用 legacy `load_dataset`），由 S-3 修复/符号级修复处理 `get_dataset`。
3. 若 canonical 不存在：保持现有 `_call_dataset` 单候选行为（避免改变既有只定义 `load_dataset`/`make_dataset` 的测试语义）。
4. 模块中存在多个 legacy 候选时，保持与既有实现一致的顺序选择；不引入跨模块“试错直到成功”的隐蔽行为（避免掩盖错误入口）。

**测试兼容与新增**：
- 既有 `tests/test_data_entry_contract.py::test_no_injection_when_whitelisted_entry_already_declared` 继续通过（无显式 DataLoader 语义的 `load_dataset` 保持不注入）。
- 新增红→绿：蓝图 `data.py` 只有 `load_dataset` 且 `signature: "(cfg) -> dict[str, torch.utils.data.DataLoader]"` → ensure 注入 `get_dataset`；`get_dataset` 已存在时不注入；探针 `data.py` 同时定义 `load_dataset`（返回 DataLoader dict，定义在前）与 `get_dataset`（返回含 `X` mapping，定义在后）→ 探针调用 `get_dataset` 并 `dataset_shape` 通过；只有 `get_dataset` 返回无效形状时仍报 `dataset_shape`。

### 3.3 S-3 探针修复续写校验、编译失败重试与数据入口符号目标

**位置**：`researchclaw/pipeline/stage_impls/_code_generation.py` 的 probe 修复循环（L5078-L5260）、`_request_repair_response` 调用侧（L807-L830/CALLSITE）、`_probe_symbols_for_target`（L893-L904）、`_probe_repair_code`/compile 门（L5194-L5201）、trace 写入（L5109-L5122）。

**行为**：
1. **续写合并校验**：probe 修复回复若触发 truncation continuation，`_request_repair_response` 返回后先提取目标文件内容并做 `compile()` 校验；若编译失败：
   - 给候选打标 `continuation_invalid=True`（若合并过程发生续写）或 `compile_error`，不写盘、不算 `_probe_repaired`；
   - 在 trace 追加 `probe_candidate_rejected` 行：`{phase: "probe_candidate_rejected", round, target, reason: "continuation_invalid"|"compile_error", error, accepted: false, fixed: [], regressions: []}`；
   - 现有 `probe_repair_round` 行保持，新增 `candidate_rejected_reason` 可选字段避免破坏既有解析。
2. **预算内重试**：仅当候选因续写/编译无效被拒（尚未进入 P-384 preflight）时，不再因 `_probe_repaired==0` 立即 `break`；继续下一轮直至 `PROBE_REPAIR_ROUNDS=3` 用尽，并在下一轮修复提示 append 上轮编译错误摘要（"Previous repair produced invalid Python: <error>; return a complete syntactically valid file."）。若进入 preflight 后被判 `no_progress` 或存在 regressions，仍保持原 `break`（不改变 P-384 语义）。同一轮内其他 target 的修复尝试顺序/预算不变。
3. **数据入口符号目标**：`_probe_symbols_for_target` 对 `code in {"dataset_shape", "dataset_none"}`（及 probe report 中同类的 data 步骤）从目标 `data.py` 源码 AST 顶层函数中提取数据入口候选：
   - 优先 `get_dataset`；
   - 否则按白名单前缀/后缀收集（如 `load_dataset`/`make_dataset`/`build_dataset`）；
   - 返回这些函数名供现有 `_probe_symbol_repair` 使用；无匹配则返回 `[]` 维持整文件修复。
4. **回退开关**：`PROBE_REPAIR_RESILIENCE_ENABLED = True`；置 `False` 时恢复 P-375/P-384 原行为（不写 `probe_candidate_rejected` trace、compile-invalid 后按原 `if not _probe_repaired: break` 退出、`dataset_shape` 不做符号映射）。`PROBE_REPAIR_ROUNDS` 仍为 3 不增不改。

**不变式**：
- 只有写盘成功的 accepted 候选才递增 `_probe_repaired`；编译无效/续写损坏候选绝不覆盖 `exp_dir` 原文件。
- 预验通过后的写盘、下一轮探针重跑与 `CandidateVerdict`/`progressed`（P-391 S-4）语义完全不变。
- 不新增模型调用轮数；只是把原本被 `break` 丢弃的同一轮预算用于后续修复尝试。
- trace 行追加不破坏既有读取方（按 `phase` 过滤；旧行字段不变）。

## 4. 接口 / 回退点（T1 实施对齐用）

```python
# S-1 code_agent.py
BLUEPRINT_DETAIL_GUARD_ENABLED = True
BLUEPRINT_DETAIL_RETRIES = 1
# _blueprint_contract_call(...) -> dict | None
# _segmented_blueprint(...) -> tuple[dict | None, str]
#   detail batch -> retry once (YAML-safe suffix) -> merge -> _segmented_blueprint_complete
#   缺细节/失败 -> 记录 diag.detail_failures/detail_retries -> return (None, "")
def _segmented_blueprint_complete(blueprint: dict) -> tuple[bool, list[str]]: ...

# S-2 codegen_evidence.py / contract_registry.py
DATA_ENTRY_CANONICAL_GUARD_ENABLED = True
CANONICAL_DATA_ENTRY_NAME = "get_dataset"
def data_entry_declares_loader_mapping(func_decl: dict) -> bool: ...
# ensure_data_entry_contract: canonical exists -> False
#   legacy whitelist exists and loader semantics detected -> inject get_dataset (True)
#   legacy whitelist exists without loader semantics -> False (legacy compat)
#   none -> inject get_dataset (P-261)
# PROBE_SCRIPT _call_dataset: prefer module-level get_dataset when callable;
#   otherwise existing legacy whitelist/definition-order behavior unchanged
#   canonical get_dataset present but shape fails -> dataset_shape failure (no silent legacy fallback)

# S-3 _code_generation.py
PROBE_REPAIR_RESILIENCE_ENABLED = True
# probe repair loop:
#   candidate = _probe_repair_code(...)
#   compile_ok? else append trace phase=probe_candidate_rejected reason=compile_error|continuation_invalid
#   if not PROBE_REPAIR_RESILIENCE_ENABLED: legacy break behavior
#   elif candidate rejected before preflight: continue while rounds < PROBE_REPAIR_ROUNDS
#   elif preflight rejected (no_progress/regressions): break (P-384 unchanged)
# _probe_symbols_for_target: code in {"dataset_shape","dataset_none"} -> data entry symbols
```

**回退矩阵**：

| 常量 | 关闭后的行为 | 既有测试/语义 |
|---|---|---|
| `BLUEPRINT_DETAIL_GUARD_ENABLED=False` | P-315 原行为：detail 失败不重试不校验、保留骨架 | `test_unparseable_detail_keeps_skeleton` 原样通过 |
| `DATA_ENTRY_CANONICAL_GUARD_ENABLED=False` | P-261 仅名称白名单 ensure；探针原 `_call_dataset` 首匹配 | 既有 data entry 单测全通过 |
| `PROBE_REPAIR_RESILIENCE_ENABLED=False` | 原 probe repair 续写/compile 失败 break、无新 trace、`dataset_shape` 整文件修复 | 既有 P-375/P-384 修复循环测试全通过 |

## 5. 被拒绝的替代方案（含代价）

1. **只改 `_call_dataset` 优先 `get_dataset`**：一行级修复能绕过 p391 直接故障，但不解决 blueprint detail 丢细节（下轮 ensure/expected 仍失明）与修复续写/轮次问题；且若 `get_dataset` 不在生成代码中（蓝图只声明 `load_dataset` 时）仍失败。拒绝单独采用；其行为被纳入 S-2。
2. **让探针依次尝试所有 legacy 候选直到形状通过**：可能让错误入口被掩盖、改变既有 `dataset_shape` 错误定位/测试语义；拒绝；仅在无 canonical 时保留既有单候选行为，canonical 存在时失败即报 `get_dataset` 形状错误。
3. **只加强 prompt 要求 `get_dataset` / 不允许 `load_dataset`**：无法约束模型与 segmented YAML 解析失败；拒绝。
4. **`validate_data_entry_return` 全面按注解/注释推断数据语义**：对 dict 字面量/动态构造过于脆弱，易误伤合法研究代码；本批改为运行时探针 canonical 优先 + ensure 识别显式 DataLoader 语义，静态器保持既有判据。
5. **增加修复轮数/自动 AST 重写生成代码**：改变既有预算与不自动改用户代码边界；拒绝；S-3 仅在现 3 轮预算内重试编译无效候选。
6. **把 alignment 改为硬门禁 / 改 exit_codes**：超出本批范围且触碰既有红线；拒绝。

## 6. 不变式与验证口径

### 6.1 不变式

- S-1 只在 `_segmented_blueprint` 的 detail 合并不完整时拒绝采纳；不改变正常 detail 成功路径生成的文件顺序/字段/文本；回退常量关闭后与 P-315 原始测试一致。
- S-2 保留 P-261 注入文案与 canonical/resume 两处接线；不删除/重排现有 `load_dataset` 声明；对无 loader 语义的 legacy 声明保持不注入；探针既有单候选路径的步骤/错误文本不变。
- S-3 不覆盖未通过编译/续写校验的候选；不改变 preflight 判定、`PROBE_REPAIR_ROUNDS=3`、P-391 `progressed` 字段与 accepted 写盘逻辑；新 trace 为追加行。
- 三个开关均默认 True；关闭任意一个仅回退到对应旧机制，不影响另外两个。

### 6.2 T1 红→绿测试清单（建议）

| 测试 | 红（现状失败） | 绿（实现后通过） |
|---|---|---|
| `test_segmented_detail_retry_then_adopt` | fake chat 首次 detail 返回坏 YAML、重试返回合法 YAML，当前不重试导致该批 detail 缺失 | 重试后完整合并且 diag `detail_retries=1` |
| `test_segmented_detail_unparseable_fails_closed`（替代/补充旧 P-315 测试） | 当前保留无细节骨架；新契约要求返回 `(None,"")` 且 diag 记 `detail_failures` | 新契约通过；回退常量下旧行为仍通过 |
| `test_ensure_data_entry_injects_for_dataloader_load_dataset` | 当前因 `load_dataset` 名称短路返回 False、无 `get_dataset` | 注入 `get_dataset`，既有 `load_dataset` 保留且幂等 |
| `test_ensure_data_entry_legacy_whitelisted_name_kept` | 既有测试应继续通过 | 无 loader 语义的 `load_dataset` 不注入 |
| `test_probe_prefers_get_dataset_over_load_dataset` | 当前 `_call_dataset` 选定义在前的 `load_dataset`，`dataset_shape` 失败 | 选 `get_dataset`，`dataset_shape` 通过 |
| `test_probe_canonical_get_dataset_bad_shape_not_masked` | — | 只有 `get_dataset` 损坏时仍报 `dataset_shape`，不静默使用 legacy |
| `test_probe_repair_compile_error_traces_and_retries` | 当前 compile 失败后 `_probe_repaired=0` 立即 break，无 trace | 追加 `probe_candidate_rejected`，下一轮在 3 轮内被尝试并接受合法候选 |
| `test_probe_repair_preflight_no_progress_still_breaks` | 既有 P-384 行为 | 仍 break，不因 S-3 重试 |
| `test_probe_symbol_targets_data_entry_for_dataset_shape` | 当前返回 `[]` 走整文件 | 返回 `["get_dataset"]` 或白名单入口，符号修复被调用 |
| `test_guard_rollback_flags_restore_legacy_behavior` | — | 三个常量 False 时旧行为/旧 trace/旧 skeleton 保留 |

### 6.3 命令与门禁

后续 T1 实施时：目标测试 + P-315/P-261/P-299/P-375/P-384/P-389/P-391 既有回归；`pytest` 既有环境性失败基线不增；`step_enforce`/`step-gate`/`verify-anchor`/`console_gen --check`/`repo_stats --check` 等不变。本批（P-392）只跑文档/会话门禁与 `dc_validator`，不改代码/测试。

## 7. 与既有约束对账及建议实施顺序

| 约束 | 本设计对账 |
|---|---|
| 零新增第三方依赖 | S-1..S-3 仅 stdlib 与仓内模块 |
| 不改退出码/门禁/CI | 不触 `exit_codes.py`/`RETRYABLE_EXIT_CLASSES`/`gate_registry`/pre-commit/CI |
| P-315 | 保持批次/顺序/合并结构；仅 detail 失败路径改为重试+完整性 fail-closed+诊断，回退开关保旧行为 |
| P-261/P-299 | 保持 ensure 接入点/文案与 validator 判据；增加显式 DataLoader 语义识别与探针 canonical 优先 |
| P-375 | 不改多文件 repair 合并/截断拒绝；probe repair 复用同思路的编译/续写校验 |
| P-384 | 不改 preflight 判定/回归/无进展拒绝与轮数；只区分“编译前置拒绝”并追加 trace |
| P-391 | 不改 monitor 契约发现/alignment/预验进展；S-1 完整性护栏让候选蓝图保留 `classes`，使 S-1 ensure/S-2 alignment 正常参与 |

**建议 T1 实施顺序**（后续批）：
1. **T1-a S-1**（蓝图 detail 重试 + 完整性 fail-closed + diag）→ 先钉死 P-315 兼容测试；
2. **T1-b S-2**（ensure 语义 + probe canonical 优先）→ 既有 data entry 测试保持，新增双入口场景红→绿；
3. **T1-c S-3**（续写/编译校验 + trace 重试 + 符号目标）→ P-375/P-384/P-391 回归；
4. 全量目标回归与门禁自检后，再安排 C 站现场复验（验证 p391 同类 run 不再因 data 入口歧义失败，且 segmented 细节丢失可见/可恢复）。

## 8. 未决项与回退（四元块摘要）

| 四元块 | 决策 | 判据 | 触发/落点 | 倾向 | 回退 |
|---|---|---|---|---|---|
| D-1 分段 detail 完整性 | 失败重试一次；完整性 fail-closed；diag 记录 | detail 返回 None/解析错误；合并后每文件需有非空 `classes`/`functions`/`required_symbols` | T1-a；`code_agent.py`；E1 现场日志 | 重试 + 完整性校验；缺细节返回 `(None,"")` | `BLUEPRINT_DETAIL_GUARD_ENABLED=False` |
| D-2 数据入口单一真值源 | canonical `get_dataset` 优先；ensure 识别显式 DataLoader 语义并注入；探针优先 canonical | 有 `get_dataset` 不注入；显式 DataLoader 的 `load_dataset` 触发注入；无 canonical 保持 legacy 首匹配 | T1-b；`codegen_evidence.py`/`contract_registry.py`/`integration_probe.py`；E1 data.py/probe_report | 语义识别 + canonical 优先，兼容旧 fixture | `DATA_ENTRY_CANONICAL_GUARD_ENABLED=False` |
| D-3 probe 修复续写/轮次 | 续写合并编译校验；compile-invalid 记 trace 并在 3 轮内重试；dataset_shape 符号目标 | 编译失败候选不写盘；trace phase=`probe_candidate_rejected`；preflight no_progress 仍 break | T1-c；`_code_generation.py`；E1 日志/repair_trace | 仅对编译前置拒因重试，符号级修数据入口 | `PROBE_REPAIR_RESILIENCE_ENABLED=False` |

**待 T1 期间确认的微决策**（不影响本设计方向）：
- S-1 完整性谓词对 `io_helpers.py` 等纯工具文件是否允许仅 `required_symbols`：当前谓词接受三类任一非空；T1 需用既有 P-315/P-346 fixtures 验证。
- S-2 探针在模块内同时有多个 legacy 候选时是否保留定义顺序：设计默认保留，仅 canonical 优先，避免扩大行为变化。
- S-3 `probe_candidate_rejected` 的 `round` 字段采用 1-based 轮次（与现有日志 `round 1/3` 对齐）。

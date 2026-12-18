---
id: arc-stage10-contract-guards-CHECKLIST
type: design
version: 1.0
status: accepted
date: 2026-12-18
depends: [arc-stage10-contract-guards-IMPLEMENTATION]
upstream: arc-stage10-contract-guards-IMPLEMENTATION
---

# 验收清单：Stage 10 分段蓝图完整性、数据入口单一真值源与探针修复续写护栏

> **Feature**: arc-stage10-contract-guards（P-392 设计 → P-393 T1 小范围实施）
> **创建日期**: 2026-12-18
> **状态**: accepted（P-393 实施完成；Step 10 验收与门禁读数见 §7-§8）
> **Spec 步骤**: Step 7（验收清单）→ Step 8（一致性 Review）→ Step 9（TDD）→ Step 10（审查验收）
> **基于设计**: [DESIGN.md](./DESIGN.md) §3-§6
> **基于实施**: [IMPLEMENTATION.md](./IMPLEMENTATION.md) §4-§9

> **状态约定**：本版在编码前建立，不预填 ✅；P-393 完成 Step 9/10 后回填状态、证据与偏差。

---

## 1. 功能验收清单（S-1..S-3）

### 1.1 S-1 分段蓝图 detail 完整性

- [x] **C-1 segmented detail 失败重试一次**
  - DoR：`_segmented_blueprint` 对 `None` detail 不重试不记录。
  - DoD：`detail is None and BLUEPRINT_DETAIL_GUARD_ENABLED` 时用原 detail prompt + YAML 安全后缀重试最多 `BLUEPRINT_DETAIL_RETRIES=1` 次；`detail_retries` 累计；重试成功合并、仍失败记入 `detail_failures`（批次文件名）。
- [x] **C-2 合并完整性谓词与 fail-closed**
  - DoR：detail 失败被静默跳过，缺 `classes/functions` 骨架仍被采纳。
  - DoD：`_blueprint_missing_details` 要求每个 file entry 的 `classes/functions/required_symbols/symbols` 至少一个为非空 list；有失败或缺失且开关开启时 `_segmented_blueprint` 返回 `(None, "")`，日志 warning。
- [x] **C-3 诊断落盘与既有字符串兼容**
  - DoR：`blueprint_segmentation` 被 P-315 测试断言为字符串 `"applied"`。
  - DoD：新增 `codegen_diag["blueprint_segmentation_detail"] = {adopted, files, detail_retries, detail_failures, missing_files}` 并加入 `_write_codegen_diag_summary` 可选键；`blueprint_segmentation` 既有字符串语义不变。
- [x] **C-4 回退开关与 P-315 旧行为保留**
  - DoR：P-315 测试 `test_unparseable_detail_keeps_skeleton` 断言 detail 失败仍保留骨架。
  - DoD：`BLUEPRINT_DETAIL_GUARD_ENABLED=False` 时不重试不 fail-closed、保留骨架；旧测试以 monkeypatch 开关 False 通过；默认开关 True 的 fail-closed 由 P-393 新测试覆盖。

### 1.2 S-2 数据入口单一真值源

- [x] **C-5 显式 DataLoader 语义 helper**
  - DoR：`contract_registry` 仅有 `is_data_entry_name` 名称判据。
  - DoD：新增 `CANONICAL_DATA_ENTRY_NAME="get_dataset"`、`declaration_mentions_loader`；`{"name":"load_dataset","signature":"(cfg) -> dict[str, torch.utils.data.DataLoader]"}` 为 True，`{"name":"load_dataset"}` 为 False。
- [x] **C-6 `ensure_data_entry_contract` 注入语义**
  - DoR：蓝图有任意 `_is_data_entry_name` 符号即返回 False 不注入。
  - DoD：已有 `get_dataset` 声明返回 False 且幂等；仅有 legacy `load_dataset` 且无 loader 语义返回 False（旧测试兼容）；仅有显式 loader 语义的 `load_dataset` 时返回 True，追加 `get_dataset` 且保留 `load_dataset` 原顺序；无入口时维持 P-261 注入。
- [x] **C-7 ensure 回退开关**
  - DoR：无开关。
  - DoD：`DATA_ENTRY_CANONICAL_GUARD_ENABLED=False` 恢复名称白名单判定（显式 loader 蓝图不注入）。
- [x] **C-8 探针 `_call_dataset` canonical 优先且不掩盖**
  - DoR：`_call_dataset` 按模块定义顺序首匹配 `*dataset` 名称。
  - DoD：模块 `get_dataset` 可调用时优先调用并返回 `data:get_dataset` 步骤；`data.py` 同时有 `load_dataset`（DataLoader dict，定义前）与合法 `get_dataset` 时探针通过；canonical 存在但返回缺 `'X'` 时报 `dataset_shape`，不静默使用 `load_dataset`；无 canonical 时 legacy 行为/错误文本不变。

### 1.3 S-3 probe 修复续写与轮次护栏

- [x] **C-9 续写事实标记**
  - DoR：`_continue_truncated` 返回 `_ResponseView` 无续写标记。
  - DoD：合并响应设置 `continuation_used=True`；`_request_repair_response` 截断→续写后返回对象该属性为 True，内容/返回类型不变。
- [x] **C-10 compile-invalid 候选 trace**
  - DoR：compile 失败仅 warning，无 trace 行。
  - DoD：开关开启时追加 `repair_trace.jsonl` 行 `phase="probe_candidate_rejected"`，含 `file/target`、`attempt=round`、`max_attempts=3`、`reason ∈ {continuation_invalid, compile_error}`、`error_summary`、`rejected=[target]`、`continuation_used`；候选不写盘。
- [x] **C-11 原 3 轮预算内重试，preflight 拒绝仍 break**
  - DoR：compile 失败 `continue` 后 `_probe_repaired=0` 触发 `break`，3 轮只用 1 轮。
  - DoD：`_probe_should_retry_after_rejections` 对 `repaired=0, retryable_rejections>0, rounds_done<max_rounds` 为 True；循环在 compile/续写前置拒因后继续下一轮并追加 `_probe_invalid_hint`；达到 `PROBE_REPAIR_ROUNDS=3` 或 `retryable_rejections=0`（含 preflight no_progress/regression）仍 `break`。
- [x] **C-12 `dataset_shape` 数据入口符号目标**
  - DoR：`_probe_symbols_for_target` 对 `dataset_shape` 返回 `[]` 只能整文件修复。
  - DoD：`code ∈ {dataset_shape,dataset_none,data_entry}` 且开关开启时从 `sources[target]` AST 顶层提取 `is_data_entry_name` 函数，`get_dataset` 排首位（示例源返回 `["get_dataset","load_dataset"]`）；无 sources/无匹配返回 `[]` 维持整文件；调用点传入 `_probe_sources`；既有 `symbol:name`/文件匹配行为不变。
- [x] **C-13 S-3 回退开关**
  - DoR：无开关。
  - DoD：`PROBE_REPAIR_RESILIENCE_ENABLED=False` 时不写 `probe_candidate_rejected`、不增加 retryable、`_probe_should_retry_after_rejections(0,...)` 为 False、无数据入口符号映射。

### 1.4 回归与约束

- [x] **C-14 既有 P-315/data_entry/P-311/P-375/P-384/P-391 回归**
  - DoD：P-393 定向文件合计 108 passed；既有语义（P-315 回退行为、legacy data entry 不注入、P-384 preflight 判定、P-391 monitor 契约）通过。
- [x] **C-15 全量测试基线不增**
  - DoD：全量 `5499 passed, 6 failed, 111 skipped`；6 failed 与实施前环境性失败完全一致（Keras/tf-keras ×4、shell hooks、bash sentinel）。
- [x] **C-16 红线零触碰**
  - DoD：不改 `exit_codes.py`/`RETRYABLE_EXIT_CLASSES`/`gate_registry`/pre-commit/CI；零新增第三方依赖；`PROBE_REPAIR_ROUNDS == 3`；未触碰原有 EOL-dirty 文件（`patch_edit.py`、`arc-eval-scenario-guardrails/RESEARCH.md`、`test_p377_repair_surface_guards.py`）。

## 2. 偏差登记

| 偏差 | 说明 | 影响 / 处置 |
|---|---|---|
| D-1 | 诊断字段置于 `codegen_diag["blueprint_segmentation_detail"]` 而不是平铺字段，保留既有 `blueprint_segmentation="applied"` 字符串 | 与 P-315 测试兼容；IMPLEMENTATION §7 已登记 |
| D-2 | `_probe_symbols_for_target` 增加可选 `sources=None`；未提供 source 时返回 `[]` | 保持 P-311 函数签名兼容；probe 循环内传入 `_probe_sources` |
| D-3 | 续写事实用 `_ResponseView.continuation_used=True` 属性传递 | 不改返回类型/内容，区分 `continuation_invalid` 与 `compile_error` |
| D-4 | P-315 旧测试改为在 `BLUEPRINT_DETAIL_GUARD_ENABLED=False` 下断言旧行为 | 默认 fail-closed 由 P-393 新测试覆盖；开关保留旧语义 |

## 3. 代码盲区扫描

- S-1：`BLUEPRINT_DETAIL_GUARD_ENABLED=False` 路径恢复 P-315 原始调用次数与骨架保留；`detail_failures` 只在失败时非空；正常 detail 成功且完整时不新增警告/不重试。
- S-2：`_data_entry_declarations` 对非 dict/字符串条目安全跳过；`declaration_mentions_loader` 不含 name 字段，避免 `load_dataset` 名称本身误判；注入仍幂等；探针 canonical 异常路径返回 `data_entry` 错误不抛未捕获异常。
- S-3：仅对 compile/续写空修复类前置拒因重试；preflight 判定、`CandidateVerdict.progressed`、accepted 写盘条件未改；新 trace 为追加行不破坏旧读取方；`_probe_invalid_hint` 只进入下一轮 prompt。
- 无新增 network、随机性、全局可变状态；三个开关模块常量可独立 monkeypatch 回退。

## 4. 未覆盖与风险

- 本批未再跑 C 站现场 Stage 10（P-393 实施后建议安排现场复验，观察 segmented detail 失败可见/恢复、data 入口选择与 probe 修复续写路径）。
- S-3 的完整循环集成路径未单独构造端到端 fake-LLM 测试，当前由 `_probe_should_retry_after_rejections`、`_probe_repair_reject_trace`、`_probe_symbols_for_target`、`continuation_used` 单测 + 源码接线 + P-375/P-384 回归覆盖；若现场再暴露新形态需补集成夹具。
- S-1 完整性谓词已覆盖 `classes/functions/required_symbols/symbols`；若后续蓝图新增其他细节字段需同步白名单。
- 未修改 `research_raw` 等既有 dirty 文件或配置；未 commit/push（等待用户指示）。

## 5. 审查回路

| 阶段 | 检查 | 结论 |
|---|---|---|
| Step 2 Internal Review | RESEARCH 证据/源码锚点、S-1..S-3 与回退常量和 P-392 设计对齐 | pass（D-1..D-4 已登记） |
| Step 8 Consistency Review | IMPLEMENTATION §4 接口与 DESIGN §4 伪码/常量一致；测试覆盖 §6.2 清单 | pass |
| Step 10 ADD 审计 | 全量测试基线、定向回归、红线与门禁 | pass（0 P1） |

## 6. 测试读数

| 测试 | 读数 |
|---|---|
| `pytest tests/test_p393_contract_guards.py tests/test_p315_blueprint_segmentation.py tests/test_data_entry_contract.py tests/test_integration_probe.py tests/test_p311_probe_symbol_repair.py tests/test_p375_truncated_repair_guard.py tests/test_p384_repair_probe_transaction.py tests/test_p391_monitor_contract.py -q --disable-warnings --maxfail=3` | **108 passed** |
| `pytest -q --disable-warnings --maxfail=20` | **5499 passed, 6 failed, 111 skipped, 97 warnings in 285.06s** |
| 6 failed 归因 | 既有环境性失败：`test_hitl_advanced.py::TestHookRegistry::test_shell_hooks`；`test_memory_system.py::TestEmbeddings::{test_tfidf_fallback,test_tfidf_normalized,test_embed_batch,test_backend_detection}`（Keras 3/tf-keras）；`test_rc_sentinel.py::TestSentinelScript::test_sentinel_script_is_valid_bash` |

## 7. 门禁读数（P-393）

- `dc_validator`：新 feature 四文档 0 违规
- `step-gate --session specwf-p393-contract-guards --expect research design implement verify finalize`：pass（5/5）
- `verify-anchor --session specwf-p393-contract-guards`：锚点 10 真实 / 0 硬性 / 0 软性 → pass
- `step_enforce`：本地 `digest_bound=2`（P-392/P-393），`--base main` `digest_bound=10`（P-384..P-393）；新 feature 四文档 + 上游 monitor-contract 四文档 digest 一致
- `console_gen --check` / `repo_stats --check`：一致
- `grandfather_gate` / `ci_coverage_check` / `private_config_check` / `code_agent_wiring_check`：通过

## 8. 最终结论

**Step 10 结论**：C-1..C-16 全部通过；S-1/S-2/S-3 已按 P-392 设计落地并带独立回退常量；定向回归 108 passed、全量 5499 passed（6 项既有环境失败不增）；零新依赖/零门禁退出码改动。可收口 P-393 并安排后续 C 站现场复验。

---
id: arc-stage10-contract-guards-IMPLEMENTATION
type: design
version: 1.1
status: verified
date: 2026-12-18
depends: [arc-stage10-contract-guards-DESIGN, arc-stage10-contract-guards-RESEARCH]
upstream: arc-stage10-contract-guards-DESIGN
---

# 实施：Stage 10 分段蓝图完整性、数据入口单一真值源与探针修复续写护栏

> **Feature**: arc-stage10-contract-guards（P-392 立项设计 → P-393 T1 小范围实施）
> **创建日期**: 2026-12-18
> **状态**: verified（P-393 实施完成，见 §9；C 站现场复验登记见 §10）
> **Spec 步骤**: Step 5-6（实施文档与评审）；Step 9（TDD 实现）
> **基于设计**: [DESIGN.md](./DESIGN.md) §3-§4、§6
> **基于调研**: [RESEARCH.md](./RESEARCH.md) §3-§4、§6
> **修订**: v1.1（2026-12-18，新增 §10 C 站现场复验记录：后续批 C-17 首轮读数、S-1..S-3 现场核对与后续失败链登记）

---

## 1. 实施概述与边界

本实施计划把 P-392 设计的 S-1..S-3 在 T1 批 P-393 落地，顺序 **T1-a S-1 → T1-b S-2 → T1-c S-3**：

| 阶段 | 单元 | 文件 | 目标 |
|---|---|---|---|
| T1-a | S-1 分段蓝图完整性 | [code_agent.py](../../researchclaw/pipeline/code_agent.py) | segmented detail 批次失败重试一次（YAML 安全后缀）；合并后完整性谓词；不完整 fail-closed 不采纳骨架；`blueprint_segmentation_detail` 诊断；回退常量 |
| T1-b | S-2 数据入口单一真值源 | [contract_registry.py](../../researchclaw/pipeline/contract_registry.py)、[codegen_evidence.py](../../researchclaw/pipeline/codegen_evidence.py)、[integration_probe.py](../../researchclaw/pipeline/integration_probe.py) | canonical `get_dataset` 常量 + 显式 DataLoader 语义 helper；`ensure_data_entry_contract` 对 loader 伪入口注入 `get_dataset`（保留 legacy 无注解不注入）；`_call_dataset` canonical 优先且不静默降级 |
| T1-c | S-3 探针修复续写护栏 | [_code_generation.py](../../researchclaw/pipeline/stage_impls/_code_generation.py) | 续写标记；compile-invalid 候选 `probe_candidate_rejected` trace + 原 3 轮预算内重试；preflight no_progress/regression 仍 break；`dataset_shape`/`dataset_none`/`data_entry` 数据入口符号目标；回退常量 |

**边界**：零新增第三方依赖；不改 `exit_codes.py`/`RETRYABLE_EXIT_CLASSES`/`gate_registry`/pre-commit/CI；不改 P-261/P-299/P-315/P-375/P-384/P-386/P-387/P-389/P-391 既有语义（P-315 旧测试以回退常量保留，默认行为按 P-392 设计 fail-closed）；`PROBE_REPAIR_ROUNDS` 保持 3；只改运行时已批准单元与新增测试。

## 2. 任务拆解与实施顺序

1. **T1-a（S-1）**：新增 `tests/test_p393_contract_guards.py` S-1 用例（红）→ 改 `code_agent.py` 重试/完整性/diag/开关（绿）；P-315 旧测试改为在 `BLUEPRINT_DETAIL_GUARD_ENABLED=False` 下验证旧行为。
2. **T1-b（S-2）**：S-2 ensure/探针用例（红）→ 加 `CANONICAL_DATA_ENTRY_NAME`/`declaration_mentions_loader`、ensure 语义分支、`PROBE_SCRIPT._call_dataset` canonical 优先（绿）。
3. **T1-c（S-3）**：S-3 符号目标/trace/续写标记/重试判据用例（红）→ 加常量、helpers、symbol 映射、循环 trace/retry（绿）。
4. 回归：`test_p315_blueprint_segmentation.py`、`test_data_entry_contract.py`、`test_integration_probe.py`、`test_p311_probe_symbol_repair.py`、`test_p375_truncated_repair_guard.py`、`test_p384_repair_probe_transaction.py`、`test_p391_monitor_contract.py` 及全量 pytest（既有 6 项环境性失败基线不增）。
5. Step 10：ADD 审计、CHECKLIST 回填、session/PROGRESS/派生视图与全门禁。

## 3. 改动清单

| 文件 | 改动类型 | 说明 |
|---|---|---|
| `researchclaw/pipeline/code_agent.py` | 改 | 常量 `BLUEPRINT_DETAIL_GUARD_ENABLED=True`、`BLUEPRINT_DETAIL_RETRIES=1`、`_BLUEPRINT_DETAIL_KEYS`、`_BLUEPRINT_DETAIL_RETRY_SUFFIX`；`_segmented_blueprint` detail 失败重试+诊断+fail-closed；`_blueprint_missing_details`；`_write_codegen_diag_summary` 可选键加 `blueprint_segmentation_detail` |
| `researchclaw/pipeline/contract_registry.py` | 改 | 新增 `CANONICAL_DATA_ENTRY_NAME="get_dataset"`、`declaration_mentions_loader`（regex `dataloader|dict[str,...loader]`） |
| `researchclaw/pipeline/codegen_evidence.py` | 改 | 新增 `DATA_ENTRY_CANONICAL_GUARD_ENABLED=True`、`_data_entry_declarations`；`ensure_data_entry_contract` canonical 存在即不注入；仅 legacy 且无显式 loader 语义保持不注入；显式 loader 语义则继续注入 `get_dataset` |
| `researchclaw/pipeline/integration_probe.py` | 改 | `PROBE_SCRIPT._call_dataset` 优先模块 `get_dataset`（canonical 形状失败不静默降级）；无 canonical 保留 legacy 定义顺序；canonical 调用异常返回 data entry 错误 |
| `researchclaw/pipeline/stage_impls/_code_generation.py` | 改 | 新增 `PROBE_REPAIR_RESILIENCE_ENABLED=True`、`_probe_repair_reject_trace`、`_probe_should_retry_after_rejections`、`_probe_data_entry_symbols`；`_continue_truncated` 给合并响应标记 `continuation_used=True`；`_probe_symbols_for_target` 增加可选 `sources` 并映射数据入口；probe 修复循环接续 trace/重试/失败提示，preflight 拒绝仍 break |
| `tests/test_p393_contract_guards.py` | 新增 | S-1..S-3 12 个红→绿用例 + 回退/兼容断言 |
| `tests/test_p315_blueprint_segmentation.py` | 改 | `test_unparseable_detail_keeps_skeleton` 以 `monkeypatch BLUEPRINT_DETAIL_GUARD_ENABLED=False` 保留 P-315 旧行为断言；默认 fail-closed 由 P-393 新测试覆盖 |
| `spec/arc-stage10-contract-guards/{IMPLEMENTATION,CHECKLIST}.md` | 新增 | Step 5-7/10 文档与实测回填 |
| `docs/PROGRESS.md` / `docs/CONSOLE.md` / `docs/REPO_STATS.md` | 改 | P-393 登记与派生视图刷新 |

## 4. 接口与实现细节

### 4.1 S-1 分段蓝图完整性（code_agent.py）

- 常量：
  ```python
  BLUEPRINT_DETAIL_GUARD_ENABLED = True
  BLUEPRINT_DETAIL_RETRIES = 1
  _BLUEPRINT_DETAIL_KEYS = ("classes", "functions", "required_symbols", "symbols")
  _BLUEPRINT_DETAIL_RETRY_SUFFIX = "... previous detail answer could not be parsed as YAML ... Quote every signature/type/pseudocode string safely ... Do not omit any file ..."
  ```
- `_segmented_blueprint`：骨架成功后按 `BLUEPRINT_DETAIL_BATCH=2` 批次 detail；`detail is None and BLUEPRINT_DETAIL_GUARD_ENABLED` 时最多重试 `BLUEPRINT_DETAIL_RETRIES` 次（同 detail prompt + YAML 安全后缀），累计 `detail_retries`；仍失败则 `detail_failures.extend(batch file names)`；成功则 `_merge_blueprint_details`。
- `_blueprint_missing_details(skeleton)`：对每个 file entry 检查 `_BLUEPRINT_DETAIL_KEYS` 任一为非空 list；返回缺失文件名列表。
- `detail_problem = detail_failures or missing_details`；写 `self._codegen_diag["blueprint_segmentation_detail"] = {"adopted": not fail_closed, "files": len(files), "detail_retries": n, "detail_failures": sorted(set(...)), "missing_files": missing}`；fail_closed 时 `logger.warning` 并返回 `(None, "")`；不完整时旧 `blueprint_segmentation="applied"` 字符串仅在成功路径由调用方写入。
- 回退：`BLUEPRINT_DETAIL_GUARD_ENABLED=False` → 不重试不 fail-closed，保留 P-315 行为（`adopted` 按 `not fail_closed` 为 True）。

### 4.2 S-2 数据入口单一真值源（contract_registry.py / codegen_evidence.py / integration_probe.py）

- `contract_registry.py`：
  ```python
  CANONICAL_DATA_ENTRY_NAME = "get_dataset"
  _DATA_LOADER_RE = re.compile(r"dataloader|dict\s*\[\s*str\s*,\s*[^\]]*loader", re.I)
  def declaration_mentions_loader(declaration: Any) -> bool: ...
  ```
  只看 declaration dict 中除 `name` 外的标量字段（signature/pseudocode/description/return_type 等）或字符串；显式包含 `DataLoader` 或 `dict[str, ...Loader]` 才命中。
- `codegen_evidence.py`：
  - `DATA_ENTRY_CANONICAL_GUARD_ENABLED=True`；`_data_entry_declarations(blueprint)` 遍历 `_blueprint_file_entries` 的 `functions/symbols/required_symbols/classes`，返回 `_is_data_entry_name` 命中的原始声明项。
  - `ensure_data_entry_contract` 判定顺序：
    1. `_declared_symbols` 已含 `get_dataset` → `False`（已满足，幂等）；
    2. `data_declarations` 非空：
       - 开关关闭且原有名称命中 → `False`（P-261 回退）；
       - 开关开启且没有任何声明命中 `declaration_mentions_loader` → `False`（legacy 无 loader 语义 fixture 兼容）；
       - 命中 loader 语义或开关关闭但无名称命中 → 走后续既有 `get_dataset` 注入（设置目标/插入 `functions`/返回 True）；
    3. `data_declarations` 为空 → 维持 P-261 注入。
  - 不删除/重排既有 `load_dataset` 等函数声明；注入仍使用既有 `P261` 文案。
- `integration_probe.py` `_call_dataset`：
  - 遍历 `modules.values()`；若模块 `vars` 中 `get_dataset` 可调用 → 直接调用并返回 attr `"get_dataset"`；调用抛异常返回 `(None, None, canonical, "get_dataset: ...")`（不降级到 legacy）。
  - 否则按原有 `DATA_PREFIXES`/`DATA_SUFFIX`/定义顺序扫描 legacy 候选，行为与错误文本保持。
  - 形状校验仍由 `run()` 的 `_normalize_dataset`/`_check_shapes` 执行；canonical 存在但返回缺 `'X'` → `dataset_shape` 失败（不静默使用 `load_dataset`）。

### 4.3 S-3 探针修复续写护栏（_code_generation.py）

- 常量与 helper：
  ```python
  PROBE_REPAIR_RESILIENCE_ENABLED = True

  def _probe_repair_reject_trace(stage_dir, *, target, round_no, reason, error, continuation_used=False) -> None:
      _record_repair_trace(stage_dir, phase="probe_candidate_rejected", file=target,
          attempt=round_no, max_attempts=PROBE_REPAIR_ROUNDS, reason=reason,
          error_summary=str(error), rejected=[target],
          extra={"round": round_no, "target": target, "continuation_used": bool(continuation_used)})

  def _probe_should_retry_after_rejections(repaired, retryable_rejections, rounds_done, max_rounds=PROBE_REPAIR_ROUNDS) -> bool:
      if repaired: return True
      if not PROBE_REPAIR_RESILIENCE_ENABLED: return False
      return retryable_rejections > 0 and rounds_done < max_rounds

  def _probe_data_entry_symbols(source: str) -> list[str]:  # AST 顶层 is_data_entry_name 函数；get_dataset 排首位
  ```
- `_continue_truncated` 合并后设置 `merged.continuation_used = True`（`_ResponseView` 属性，不改返回类型/内容）。
- `_probe_symbols_for_target(probe, target, sources=None)`：保留原有 `symbol:name`/目标文件匹配逻辑；`code in {"dataset_shape","dataset_none","data_entry"}` 且开关开启 → `_probe_data_entry_symbols(sources.get(target,""))`；无 sources/无匹配返回 `[]` 维持整文件修复。调用点传 `_probe_sources`。
- probe 修复循环：
  - 每轮 `_probe_retryable_rejections=0`；目标循环 `_probe_cont=False`；在 `_probe_issues` 上追加 `_probe_invalid_hint`（上一轮编译失败摘要提示）。
  - 完整修复响应后读 `getattr(_probe_resp,"continuation_used",False)`；`_probe_fixed` 为空且续写标记 → 写 `probe_candidate_rejected`（`reason="continuation_invalid"`）、`_probe_retryable_rejections+=1`、更新 hint。
  - `compile()` `SyntaxError` 且开关开启 → 写 trace（续写标记时 `continuation_invalid`，否则 `compile_error`）、`_probe_retryable_rejections+=1`、更新 hint；不写盘、不计 `_probe_repaired`。
  - 目标循环后若 `not _probe_repaired`：若 `_probe_should_retry_after_rejections(0, _probe_retryable_rejections, _probe_rounds)` 为真 → log info 并 `continue` 进入下一轮（`PROBE_REPAIR_ROUNDS=3` 上限）；否则 `break`（preflight rejected/no_progress/无拒因维持 P-384 原语义）。
  - 若本 round 有修复成功 → 清空 hint 并照旧 `run_probe`/preflight。
- 回退：`PROBE_REPAIR_RESILIENCE_ENABLED=False` → 不写新 trace、compile/空续写不增加 retryable、`_probe_should_retry...` 返回 False（`repaired` 为 0 时）、`_probe_symbols_for_target` 不做数据入口映射、`_continue_truncated` 仍设属性但无副作用。

## 5. 回归与风险控制

- 目标测试：`tests/test_p393_contract_guards.py` 12 例；P-315/P-261/P-311/P-375/P-384/P-391 相关单测全部通过。
- 全量基线：`5499 passed, 6 failed, 111 skipped`；6 failed 为既有环境性失败（WinError 193 shell hooks、Keras 3/tf-keras ×4、bash 路径 sentinel），与本批无关。
- 回退三常量彼此独立；关闭单开关不影响另两个；`PROBE_REPAIR_ROUNDS` 仍为 3。
- 不修改 `exit_codes.py`/门禁/第三方依赖；不改 `test_p315` 旧测试语义（以 flag False 保留），新默认行为由 P-393 测试覆盖。

## 6. 与既有约束对账

| 约束 | 对账结果 |
|---|---|
| 零新增第三方依赖 | 仅使用 stdlib `re`/`ast`/`compile` 与仓内模块 |
| 不改退出码/门禁/CI | 未触 `exit_codes.py`/`RETRYABLE_EXIT_CLASSES`/`gate_registry`/pre-commit/CI |
| P-315 | 批次/顺序/合并结构不变；detail 失败默认重试+完整性 fail-closed+diag，旧骨架行为由回退常量保留 |
| P-261/P-299 | ensure 注入文案/接线与 validator 判据不变；增加显式 loader 语义识别；legacy 无注解不注入测试保持 |
| P-375/P-384 | 多文件 merge 截断逻辑与 preflight no_progress/regression break 不变；仅编译前置拒因新增 trace/预算内重试 |
| P-391 | monitor 契约/alignment/预验 progressed 不变；S-1 完整性护栏让蓝图类声明保留，使 ensure/expected_monitors 可参与 |
| 格式/路径 | 文档无 BOM；无 RFC1918 IP/凭据；锚点真实存在 |

## 7. 偏差与决策记录

| 偏差 | 内容 | 理由 / 影响 |
|---|---|---|
| D-1 | P-392 设计写 `detail_failures`/`detail_retries` 入 diag；实现置于 `codegen_diag["blueprint_segmentation_detail"]` 子对象，保留既有 `blueprint_segmentation="applied"` 字符串 | 避免破坏 P-315 既有断言 `blueprint_segmentation == "applied"`；新键加入 `_write_codegen_diag_summary` 可选键确保落盘 |
| D-2 | `_probe_symbols_for_target(probe, target, sources=None)` 增加可选 `sources` 参数；未传 source 时返回 `[]` | 保持 P-311 调用签名兼容；probe 循环内传 `_probe_sources` 实现数据入口符号映射 |
| D-3 | 续写事实通过 `_ResponseView.continuation_used=True` 属性传递，用于区分 `continuation_invalid` 与 `compile_error` | 不改 `_request_repair_response` 返回类型/内容，不影响其他调用方 |
| D-4 | `test_p315_blueprint_segmentation.py::test_unparseable_detail_keeps_skeleton` 改为 monkeypatch 开关 False 断言旧行为；默认 fail-closed 由 P-393 新测试覆盖 | 按 P-392 DESIGN §6.2 的红→绿测试清单约定；回退开关保留 P-315 语义 |

## 8. 防止再退化的不变式

1. segmented detail 失败/不完整时，`BLUEPRINT_DETAIL_GUARD_ENABLED=True` 绝不返回缺细节 blueprint；`adopted=False` 可诊断；`False` 时恢复到 P-315 旧测试。
2. 生成/蓝图只有 `load_dataset` 且显式 `DataLoader` 语义时，ensure 必注入 `get_dataset`；存在 canonical `get_dataset` 或 legacy 无 loader 语义时 ensure 幂等不注入。
3. 探针模块存在 `get_dataset` 时永远选它；其形状失败不静默退回 legacy。
4. probe 修复 compile-invalid/续写无效候选不写盘、写 `probe_candidate_rejected` trace、在 3 轮内重试；preflight no_progress/regression 仍按 P-384 break。
5. 三个回退常量分别 False 时，各自恢复到 P-315/P-261/P-384 语义，互不耦合。

## 9. P-393 实施与验证记录

- 测试文件新增 `tests/test_p393_contract_guards.py`（12 例）：S-1 retry/adopt、unparseable fail-closed、partial merge fail-closed、guard rollback；S-2 declaration loader helper、ensure 注入/幂等/rollback、探针 canonical 优先、canonical 形状坏不掩盖；S-3 dataset_shape 符号目标、重试判据、rejected trace、continuation 标记。
- 定向回归：`tests/test_p393_contract_guards.py` + P-315 + data_entry + integration_probe + P-311 + P-375 + P-384 + P-391 = **108 passed**。
- 全量：`5499 passed, 6 failed, 111 skipped`（285.06 s）；6 failed 全部是既有环境性失败（`test_hitl_advanced.py::TestHookRegistry::test_shell_hooks`、`test_memory_system.py` Keras/tf-keras ×4、`test_rc_sentinel.py::TestSentinelScript::test_sentinel_script_is_valid_bash`），与本批无关。
- 门禁与回填见 [CHECKLIST.md](./CHECKLIST.md) §6-§8。

## 10. C 站现场复验记录（2026-12-18，后续批 C-17）

> 详细读数、S-1..S-3 现场核对与后续失败链见 [CHECKLIST.md](./CHECKLIST.md) §9。环境：C 站 `<C-STATION-HOST>`；部署树 `~/arc-p393-src`（commit `738d7a0` 的 `git archive` 包，无 `.git`）；run `~/arc-runs/p393-onsite-stage10`；`~/arc-venv/bin/python3`；日志 `p393-stage10.log`（2026-12-18 21:37:08–23:16:58 CST，5989.8 s / 50.81M tokens）。本次只读核对 C 站产物，未改 C 站原 run 目录。

- **终局读数**：`stage_verdict.json` `status=failed, exit_class=hard_contract, elapsed_sec=5989.846`；根因 `generated entry incomplete: [data.py] data entry 'get_dataset' has no return statement — the file is likely truncated; get_dataset(...) must return a mapping with 'X' (2-D, T>=64 rows) and 'y_next' (length T)`；gates `alignment=pass / metric_scan=pass / smoke=pass / entry_contract=fail`；`alignment_report` `verdict=aligned, hard_codes=[]`；无 `probe_report.json`，探针未运行。
- **S-1 现场生效**：22:06:44 segmented detail 批次失败 5/5（YAML 未引号类型注解），`detail_retries=3`；S-1 fail-closed 日志 `Segmented blueprint details incomplete`；`blueprint_segmentation_detail={"adopted":false,"files":5,"detail_retries":3,"detail_failures":[5 文件],"missing_files":[5 文件]}`；未采纳缺细节骨架，回退到此前 65536 令牌解析成功的完整蓝图（50,476 chars，5 文件均有细节：`data.py` 声明 `get_dataset`，`monitors.py` 9 类/16 函数）。
- **S-2 现场未触发**：蓝图 `data.py` 已声明 canonical `get_dataset`，生成 `data.py` 也定义了 `get_dataset`，无 ensure 注入日志；探针未运行，canonical 候选选择未现场执行。
- **S-3 现场未触发**：`entry_contract` 硬门禁在探针前失败，`repair_trace.jsonl` 无 `probe_candidate_rejected`/`probe_candidate_preflight` 行；仍仅单测覆盖。
- **新失败链（后续批分析与立项输入）**：22:10:21 `data.py` 首次生成 9000 token 截断后升 32768 重试；22:17:24 第二次响应未被标记 `truncated`（`finish_reason` 非 `length`）但内容在 `get_dataset` 函数体注释处终止（最终落盘 3,818 chars / 133 行、无末尾换行；AST `get_dataset` L101-L131 无 `return`；日志/diag 记 203 行），语法合法、符号契约与 `file_smoke` 均通过；23:06:54 deep quality 才由 P-262 `check_entry_completeness` 检出（7 critical 含 models `_Dummy` 与 monitors 5 对 copy-paste）；项目级 repair 一次请求 5 文件（prompt 71,304 chars），首次响应截断后续写仍截断（29,646 chars），P-375 整回复拒绝（`repair_trace.jsonl` `project_repair` `reason=truncated, accepted=[], rejected=5 文件`），循环 `if not repaired: break` 放弃第 2 轮且无单文件定向兜底；23:16:58 `entry_contract` 硬失败。

**现场暴露的后续输入**：`data.py` 语义截断未被生成期 P-262 判据拦截（检查只在 CodeAgent 结束后的 deep quality/终局门）；deep repair 项目级多文件回复截断后缺少按致命优先级的单文件定向降级。根因与机制更新立项见 P-394 `spec/arc-stage10-entry-completion-repair/`；本记录不改动 P-393 代码与 S-1..S-3 原验收结论。

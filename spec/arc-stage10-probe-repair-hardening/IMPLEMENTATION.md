---
id: arc-stage10-probe-repair-hardening-IMPLEMENTATION
type: design
version: 1.0
status: verified
date: 2026-12-01
depends: [arc-stage10-probe-repair-hardening-DESIGN]
upstream: arc-stage10-probe-repair-hardening-DESIGN
---

# 实施：探针修复回路加固（P-243）

## 1. 交付

| 文件 | 内容 |
|---|---|
| `researchclaw/pipeline/integration_probe.py` | 新增 `MISSING_TRAIN_ENTRY` 与纯函数 `repair_issues(result, target)`（H-1） |
| `researchclaw/pipeline/stage_impls/_code_generation.py` | 接入 `repair_issues`；新增 `_probe_repair_code`；修复回复改用 `_request_repair_response`（H-2/H-4） |
| `tests/test_integration_probe.py` | 新增 4 例：train 运行期异常文案、缺入口文案、data_entry 文案、命名块提取 |
| `spec/arc-stage10-probe-repair-hardening/` | 本批四文档 |

## 2. 实现要点

- **H-1**：`repair_issues` 先渲染 `failed_step + error`；`data_entry` 分支保持原提示；`train` 分支仅在 `error.startswith(MISSING_TRAIN_ENTRY)` 时追加 `train_model(config, dataset)` 契约；末段统一附加失败步骤的 `traceback`。接入层不再内联拼接。
- **H-2**：探针修复回复由 `_chat_with_prompt` 改为 `_request_repair_response(llm, system, user, max_tokens=_code_max_tokens)`；截断时沿用 B-28 的 32768 升级与一次重试。
- **H-4**：新增 `_probe_repair_code(content, target)`，只接受 `_extract_named_block` 返回的非空命名块；空串时记 `warning` 并跳过写回/重探针，不再回退到 `_extract_code_block`。

## 3. 与复审发现的对应

| 发现 | 处置 | 证据 |
|---|---|---|
| H-1 | 语义分流 + 纯函数化 | `repair_issues`；`test_repair_issues_train_runtime_error_keeps_its_own_text` |
| H-2 | 复用 B-28 修复响应 | `_request_repair_response` 调用点 |
| H-4 | 删除裸围栏回退 | `_probe_repair_code`；`test_probe_repair_code_accepts_named_target_only` |

## 4. 测试

- `tests/test_integration_probe.py`：17 passed（原 13 + 新增 4）。
- 受影响回归：entrypoint / evidence / truncation / module-extraction / boundary 五套 **127 passed**。
- 新增用例：
  - `test_repair_issues_train_runtime_error_keeps_its_own_text`
  - `test_repair_issues_missing_train_entry_requests_contract`
  - `test_repair_issues_data_entry_requests_dataset_contract`
  - `test_probe_repair_code_accepts_named_target_only`

## 5. 边界

- 未实现 H-3、H-5..H-9；仍在 [P-242 CHECKLIST §5](../arc-stage10-integration-probe/CHECKLIST.md) 落档。
- 单块无名围栏仍按 P-231 约定视为目标文件；本批只移除多块歧义时的裸回退。
- 未重新部署 B 站；行为变更均为修复回路，探针判据不变。

---
id: arc-stage10-late-write-import-guard-IMPLEMENTATION
type: design
version: 1.0
status: verified
date: 2026-12-06
depends: [arc-stage10-late-write-import-guard-DESIGN]
upstream: arc-stage10-late-write-import-guard-DESIGN
---

# 实施：Stage 10 晚写路径导入守卫（P-297）

## 1. 改动

| 文件 | 变更 |
|---|---|
| `researchclaw/experiment/validator.py` | `check_filename_collisions`/`deep_validate_files` 接受 `declared_files`；蓝图声明文件跳过 shadow 改名告警 |
| `researchclaw/pipeline/stage_impls/_code_generation.py` | 新增 `_introduced_import_issues`；`_merge_repair_files` 逐文件拒绝引入陈旧导入的修复；`_new_contract_issues` 报 `[imports]` 回归；深度修复调用传蓝图文件名；合并后复查导入且 `fixed==0` 有新导入问题时仍进入下一轮；删除“改名 config.py”提示词规则 |
| `researchclaw/pipeline/integration_probe.py` | `repair_issues` 增加 `dataset_shape` + `must be a mapping` 的 dict 契约指令 |
| `tests/test_import_resolution.py` | 新增 3 例：合并拒绝坏导入、合并接受修复、候选回归报 `[imports]` |
| `tests/test_integration_probe.py` | 新增 2 例：mapping 提示命中、其它 shape 错误不附会 |
| `tests/test_rc_validator.py` | 新增 2 例：声明文件抑制告警、`deep_validate_files` 透传 |

## 2. 行为

- 蓝图声明 `config.py` → 不再产生“rename to experiment_config.py”告警，深度修复提示词明确禁止改名。
- 修复回报把 `data.py` 改成 `from experiment_config import Config` → `_merge_repair_files` 拒绝该文件并保留旧内容；日志点名 `introduced stale import`。
- 深度修复合并后出现未解析导入 → `[imports]` 进入下一轮问题集；即使本轮 `fixed==0` 也不提前退出。
- 入口修复/对齐重生成候选引入坏导入 → `_new_contract_issues` 返回 `[imports] ...`，候选被拒绝。
- `get_dataset` 返回 dataclass → 探针修复提示说明必须返回 `{"X": ..., "y_next": ...}`。

## 3. 验证

- 定向 154 passed（3 个测试文件）。
- 相关回归 408 passed（`-k "stage10 or codegen or probe or validator or entrypoint or import_resolution or rc_validator"`）。

## 4. 边界

- 不自动改写 import；不新增修复轮预算；第三方缺包仍为 warning；未改 `_smoke_modules`。

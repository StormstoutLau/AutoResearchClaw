---
id: arc-stage10-ablation-repair-guard-IMPLEMENTATION
type: design
version: 1.0
status: verified
date: 2026-12-03
depends: [arc-stage10-ablation-repair-guard-DESIGN]
upstream: arc-stage10-ablation-repair-guard-DESIGN
---

# 实施：Stage 10 ablation 修复的整包覆盖缺陷（P-267）

## 1. 交付

| 文件 | 内容 |
|---|---|
| `researchclaw/pipeline/_helpers.py` | `_extract_multi_file_blocks(..., promote_main=True)` 可选关闭“首个文件改名 main.py” |
| `researchclaw/pipeline/stage_impls/_code_generation.py` | 新增 `_accept_ablation_repair`；ablation 修复改为“截断拒收 + 校验 + 合并 + trace” |
| `tests/test_codegen_truncation.py` | 新增 `TestAblationRepairGuard` 4 例：截断、部分合并、语法无效、符号丢失 |

## 2. 实现要点

- **截断整拒**：`truncated` 或 `finish_reason=length` 直接返回空集，不写盘。
- **不提升入口**：修复侧显式 `promote_main=False`，避免 `methods.py` 被改名成
  `main.py` 后绕过缺失入口判定。
- **逐文件校验**：沿用 `_extract_valid_repair_files` 的 AST 与 `main.py` 入口契约；
  再按 blueprint 对该文件声明的符号做 `missing_symbols` 校验。
- **合并而非替换**：`_merge_repair_files(files, repaired_files)` 后统一
  `granted_write_files`，未返回文件保持原样。
- **可观测**：写 `repair_trace.jsonl`，`phase=ablation_repair`，
  `reason ∈ {applied, no_valid_file, truncated}`。
- **兼容**：`promote_main` 默认 `True`，其他调用点行为不变。

## 3. 测试

```text
python -m pytest tests/test_codegen_truncation.py -q          → 24 passed
python -m pytest tests/test_codegen_truncation.py tests/test_code_agent.py \
  tests/test_step_journal.py tests/test_resume_handoff.py \
  tests/test_codegen_evidence.py -q                            → 114 passed
```

## 4. 边界

- 未改 ablation 判定与修复提示词。
- 未改普通 repair / entrypoint / symbol contract 路径。
- 未部署 B 站、未重跑 Stage 10-12；合并后需部署并用 b17 复验 P-265。

---
id: arc-stage10-filename-echo-compile-gate-IMPLEMENTATION
type: design
version: 1.0
status: verified
date: 2026-12-03
depends: [arc-stage10-filename-echo-compile-gate-DESIGN]
upstream: arc-stage10-filename-echo-compile-gate-DESIGN
---

# 实施：Stage 10 文件名回显与 compile 校验缺口（P-268）

## 1. 交付

| 文件 | 内容 |
|---|---|
| `researchclaw/pipeline/_helpers.py` | 新增 `_strip_leading_filename_line`；`_extract_multi_file_blocks` 对每个文件应用 |
| `researchclaw/pipeline/code_agent.py` | `_extract_single_file_code` 应用剥离；顺序生成在 `generated_files` 写入前 `compile()`，失败抛 `ModuleExtractionError(syntax_error)` |
| `researchclaw/experiment/validator.py` | `validate_syntax` 追加 `compile()` |
| `researchclaw/pipeline/stage_impls/_code_generation.py` | `_is_parseable` / `_valid_single_file` 改用 `ast.parse + compile` |
| `tests/test_codegen_truncation.py` | 新增 `TestFilenameEcho` 5 例、`TestCompileGate` 3 例 |

## 2. 实现要点

- **只剥离指向当前文件的首行**：basename / stem、`# filename:`、`# file:`、
  `filename:`、`file:`；真实代码首行不动。
- **提取入口全覆盖**：单文件生成与多文件修复都经过 `_extract_multi_file_blocks`
  或 `_extract_single_file_code`，剥离一次即可。
- **compile 与真实导入同口径**：`compile()` 只做语法检查，不执行；能捕获
  `from __future__` 位置、null byte 等 `ast.parse` 漏掉的错误。
- **模块边界 fail-fast**：生成后 compile 失败立即抛
  `ModuleExtractionError(reason="syntax_error")`，并写 `module_failures`，
  不再等到阶段末 smoke。
- **修复守卫**：`_extract_valid_repair_files` / `_valid_single_file` 同步改用
  compile，含错位 `__future__` 的修复回复被拒收，保留旧文件。

## 3. 测试

```text
python -m pytest tests/test_codegen_truncation.py -q                         → 32 passed
python -m pytest tests/test_code_agent.py tests/test_codegen_evidence.py \
  tests/test_resume_handoff.py tests/test_step_journal.py -q                 → 90 passed
python -m pytest tests/test_rc_validator.py tests/test_entry_point_validation.py \
  tests/test_rc_executor.py -q                                               → 318 passed
```

## 4. 边界

- 未改提示词、模型预算、入口契约与符号契约。
- 未部署 B 站、未重跑 Stage 10-12；合并后需部署并用 b18 复验 P-265。

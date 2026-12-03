---
id: arc-stage10-filename-echo-compile-gate-DESIGN
type: design
version: 1.0
status: verified
date: 2026-12-03
depends: [arc-stage10-filename-echo-compile-gate-RESEARCH]
upstream: arc-stage10-filename-echo-compile-gate-RESEARCH
---

# 设计：Stage 10 文件名回显与 compile 校验缺口（P-268）

## 1. 决策

| ID | 决策 | 被拒替代 | 理由 |
|---|---|---|---|
| D-1 | 新增 `_strip_leading_filename_line(code, file_name)`：仅当首行等于该文件 basename/stem，或 `# filename:` / `# file:` / `filename:` / `file:` 指向该文件时删除这一行 | 正则删除任意首行 | 无差别删除会破坏真实代码；只认“指向当前文件”的形态 |
| D-2 | 在 `_extract_multi_file_blocks` 与 `_extract_single_file_code` 的每个返回路径应用 D-1 | 只在某个修复路径处理 | 回显可出现在生成、单文件修复、多文件修复任一入口 |
| D-3 | `validate_syntax` 在 `ast.parse` 之后追加 `compile(code, "<generated>", "exec")` | 只保留 `ast.parse` | `ast.parse` 接受错位 `__future__`，`compile` 才与真实导入一致；仍为纯语法检查，不执行代码 |
| D-4 | `_is_parseable` / `_valid_single_file` 同步改用 compile 校验 | 只改 `validate_syntax` | 修复路径不经过 `validate_syntax`，必须同口径 |
| D-5 | 顺序生成在写入 `generated_files` 前 compile；失败记录 `module_failures(reason=syntax_error)` 并抛 `ModuleExtractionError` | 留到阶段末 smoke | 与该模块已有的「在出错模块处失败」策略一致（B-34 M1-b） |
| D-6 | 不改提示词、输出预算、入口契约与符号契约 | 同时调整提示词 | 本轮只修“提取 + 校验”缺口，避免扩大变量 |

## 2. 接口

```python
# _helpers.py
_strip_leading_filename_line(code: str, file_name: str) -> str
_extract_multi_file_blocks(content, *, promote_main=True)  # 内部应用 D-1

# code_agent.py
CodeAgent._extract_single_file_code(content, expected_name)  # 内部应用 D-1
# _phase2_sequential_generate: compile(code, file_name, "exec")

# validator.py
validate_syntax(code)  # ast.parse + compile

# _code_generation.py
_is_parseable(code, name="<generated>")     # ast.parse + compile
_valid_single_file(name, code)              # 同上
```

## 3. 行为

```text
模型回复
  ├─ 代码块首行 == 文件名（或 filename: 标记）
  │     → 剥离该行后再校验/写入
  ├─ ast.parse 通过但 compile 失败（如错位 __future__）
  │     → 语法校验判红；修复回复拒收；生成阶段在该模块处失败
  └─ 正常代码 → 行为不变
```

## 4. 非目标

- 不改生成/修复提示词与模型预算。
- 不放宽入口契约、符号契约与 smoke 门。
- 不在本批重跑完整 Stage 10-12。

## 5. 验收

见 [RESEARCH §6](./RESEARCH.md) A-1..A-6。

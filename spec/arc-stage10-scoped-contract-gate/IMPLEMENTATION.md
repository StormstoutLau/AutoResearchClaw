---
id: arc-stage10-scoped-contract-gate-IMPLEMENTATION
type: design
version: 1.0
status: verified
date: 2026-11-29
depends: [arc-stage10-scoped-contract-gate-DESIGN]
upstream: arc-stage10-scoped-contract-gate-DESIGN
---

# 实施：晚写入校验的作用域（P-234）

## 1. 改动

| 文件 | 改动 |
|---|---|
| [\_code_generation.py#L269](../../researchclaw/pipeline/stage_impls/_code_generation.py#L269) | 新增 `_parses` 与 `_new_contract_issues`：语法/入口/符号三类均按「新增」判定 |
| 同上 #L454 | `_ensure_entrypoint` 写盘前改用 `_new_contract_issues(files, candidate, blueprint)` |
| 同上 #L701 | `_ensure_symbol_contract` 改为按文件接受：补齐自身符号且不改坏入口即写盘；余量记 `partially_repaired` |
| 同上 #L765 | 删除全局 `entry_problems` 阻断（按文件检查已覆盖） |
| 同上 #L2602 | 对齐重生成改用 `_new_contract_issues(_before, files, _bp)` |
| [test_entrypoint_contract.py](../../tests/test_entrypoint_contract.py) | 新增 `TestNewContractIssues` 4 例、`TestEntrypointWithBrokenSibling` 1 例 |
| [test_symbol_recheck.py](../../tests/test_symbol_recheck.py) | 新增 `test_partial_symbol_repair_is_kept` |

## 2. 测试

| 用例 | 判据 |
|---|---|
| `test_inherited_problems_are_ignored` | 继承的 data.py 语法错不计为新问题 |
| `test_new_syntax_error_is_reported` | 只报 main.py 新语法错，不报 data.py |
| `test_new_missing_symbol_is_reported` | 候选丢符号即报 |
| `test_partial_symbol_improvement_is_not_a_regression` | 补齐一个符号不算回归 |
| `test_preexisting_broken_module_does_not_block` | 坏 data.py 下 main.py 仍可补丁写盘、零 LLM |
| `test_partial_symbol_repair_is_kept` | 两个文件缺符号、只修好 main.py → 写盘 + `partially_repaired` |

## 3. 读数

```
pytest tests/test_entrypoint_contract.py tests/test_symbol_recheck.py \
       tests/test_generation_budget_contract.py tests/test_context_budget.py \
       tests/test_boundary_coverage.py tests/test_codegen_evidence.py -q
138 passed
```

红→绿记录：`test_preexisting_broken_module_does_not_block` 与 `test_partial_symbol_repair_is_kept` 在改动前红（前者返回原 main.py、后者整组丢弃），作用域化后转绿。

全量回归：

```
pytest tests -q
6 failed, 4268 passed, 108 skipped in 310.56s
```

6 项失败均为本机环境类（壳钩子 WinError 193、`test_memory_system` 4 项 Keras 3、`test_rc_sentinel` bash 路径）。

## 4. 现场预期

重跑后应出现：

```
Stage 10: symbol contract partially repaired (main.py); still missing elsewhere: data.py:...
Stage 10: entrypoint guard patched in place (...) — main.py was not regenerated
```

不再出现「data.py 坏 → main.py 修复被拒」的死锁。

## 5. 未做

不降低出口门强度；不改 P-226/P-233/P-231 的计数与策略；未在该批直接验证运行 R 之后的 A/B（部署后单独重跑）。

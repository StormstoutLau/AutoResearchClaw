---
id: arc-stage10-blueprint-size-budget-IMPLEMENTATION
type: design
version: 1.0
status: verified
date: 2026-11-30
depends: [arc-stage10-blueprint-size-budget-DESIGN]
upstream: arc-stage10-blueprint-size-budget-DESIGN
---

# 实施：蓝图层单文件规模预算（P-238）

## 1. 改动

| 文件 | 改动 |
|---|---|
| [code_agent.py#L147-L152](../../researchclaw/pipeline/code_agent.py#L147-L152) | 新增 `BLUEPRINT_MAX_FILE_LINES=400`、`BLUEPRINT_MAX_OUTPUT_TOKENS=12_000` 与估算标定常量 |
| [code_agent.py#L322](../../researchclaw/pipeline/code_agent.py#L322) | 新增 `_pseudocode_lines` / `_declared_units` / `_estimate_module_lines` |
| [code_agent.py#L111](../../researchclaw/pipeline/code_agent.py#L111) | 新增 `_BLUEPRINT_SIZE_SUFFIX`（拆分规则；保留其他文件、补 `max_lines`、维持依赖序） |
| [code_agent.py#L781](../../researchclaw/pipeline/code_agent.py#L781) | 新增 `_split_oversized_blueprint`：一次调用、解析 + 结构 + 无超限三重校验，失败返回空 |
| [code_agent.py#L674-L706](../../researchclaw/pipeline/code_agent.py#L674-L706) | `_phase1_blueprint` 在 canonical 落盘后计算信号并触发拆分；记录 `oversize_planned` / `blueprint_size_split` |
| [code_agent.py#L1257](../../researchclaw/pipeline/code_agent.py#L1257) | 新增 `_blueprint_size_signals`（>400 行）与 `_record_actual_module_size`（实际 >400 行或 >12k tokens） |
| [code_agent.py#L1051](../../researchclaw/pipeline/code_agent.py#L1051) | 新增 `_write_blueprint_size`：原子写 `blueprint_size.json` |
| [code_agent.py#L1514](../../researchclaw/pipeline/code_agent.py#L1514)、[#L1543](../../researchclaw/pipeline/code_agent.py#L1543) | 每个模块生成后记实际规模；阶段 2 结束重写遥测 |
| [shared.py#L928-L953](../../researchclaw/prompts/shared.py#L928-L953) | 蓝图 prompt：单文件 ≤400 行且 ≤12k tokens、超出拆模块、总文件上限 5→8、格式增加 `max_lines` |
| [test_blueprint_size_budget.py](../../tests/test_blueprint_size_budget.py) | 新增 16 例（估算 4、信号 3、拆分 4、实际 4、prompt 1） |

## 2. 行为细节

- **估算**：`max_lines` 合法即采用；否则 `20 + 12×单元数 + 伪代码行数`。单元含 `classes`、`functions`、类内 `methods`、顶层 `methods`、`symbols` 与 `required_symbols`。
- **拆分顺序**：`_phase1_blueprint` 先 `_persist_blueprint(variant="first")` 与 canonical 落盘，再评估；拆分成功时以 `variant="size_split"` 再落盘一次并重写 canonical JSON 孪生。
- **失败回退**：调用异常、YAML 不可解析、`_is_valid_blueprint` 不通过、拆后仍有超限文件，四条路径都返回原蓝图；`blueprint_size_split` 记 `failed`，生成照常进行。
- **遥测**：`blueprint_size.json` 含每文件估算、计划超限、拆分结果、拆后残余超限、生成后实际超限；写入失败仅告警。

## 3. 测试

定向：

```
pytest tests/test_blueprint_size_budget.py -q
16 passed
```

相关回归（十套）：

```
pytest tests/test_blueprint_size_budget.py tests/test_generation_budget_contract.py \
       tests/test_blueprint_yaml_repair.py tests/test_blueprint_canonical.py \
       tests/test_codegen_truncation.py tests/test_codegen_evidence.py \
       tests/test_context_budget.py tests/test_symbol_recheck.py \
       tests/test_entrypoint_contract.py tests/test_code_agent.py -q
202 passed
```

全量：

```
pytest tests -q
6 failed, 4303 passed, 108 skipped in 214.21s
```

6 项失败均为本机环境类（壳钩子 WinError 193、`test_memory_system` 4 项 Keras 3、`test_rc_sentinel` bash 路径）；与 P-233..P-237 记录一致，本批新增 16 例全部通过。

## 4. 现场预期

运行日志新增三类行（仅当日志级别可见）：

```
Blueprint over per-file budget: models.py ~612L
Blueprint split parsed successfully
Blueprint split still oversized — keeping original
```

`blueprint_size.json` 在阶段目录可读；`oversize_actual` 非空即为 P-237 D-5 重开判据的候选证据（需真实文件在 32768+续写后仍截断 ≥2 次，或稳定 >12k tokens）。

## 5. 未做

- 不实现骨架/逐单元填充；不改生成预算链与续写。
- 不改修复侧 400 行分流。
- 不新增配置项，不把预算变成硬门。

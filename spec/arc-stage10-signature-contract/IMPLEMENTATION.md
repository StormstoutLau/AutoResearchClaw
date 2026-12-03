---
id: arc-stage10-signature-contract-IMPLEMENTATION
type: design
version: 1.0
status: verified
date: 2026-12-04
depends: [arc-stage10-signature-contract-DESIGN]
upstream: arc-stage10-signature-contract-DESIGN
---

# 实施计划：Stage 10 入口签名契约（P-279）

## 1. 计划改动

| 文件 | 计划内容 |
|---|---|
| `researchclaw/pipeline/codegen_evidence.py` | 签名解析、`signature_mismatches`、`file_contract_violations`、`check_entrypoint_calls`；扩展 `check_symbol_contract`；归一化 train 声明 |
| `researchclaw/pipeline/code_agent.py` | 单文件生成后用 `file_contract_violations` 触发一次签名修复 |
| `researchclaw/pipeline/stage_impls/_code_generation.py` | `_ensure_symbol_contract` 消费签名/调用点失败并修复 `models.py`/`main.py` |
| `researchclaw/pipeline/integration_probe.py` | `_call_train` 按参数名绑定；错误信息附实际签名 |
| `tests/test_signature_contract.py`（新） | 签名解析、模块边界、调用点、蓝图归一化 |
| `tests/test_integration_probe.py` | 新增错误签名用例 |

## 2. 实施顺序

1. 签名解析与模块边界校验（纯函数 + 单测）。
2. main.py 调用点校验。
3. code_agent 与 `_ensure_symbol_contract` 接线。
4. `ensure_train_entry_contract` 归一化。
5. probe train 绑定与错误信息。
6. 定向回归与 Stage 10 相关回归。

## 3. 边界

- 不修改 Stage 10 的 probe 层分类、exit_class 与重试策略。
- 不改变 `train_model` 的正常调用形态；只增加校验与更清晰的错误。
- 不新增第三方依赖。

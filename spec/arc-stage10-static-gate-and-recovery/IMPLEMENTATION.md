---
id: arc-stage10-static-gate-and-recovery-IMPLEMENTATION
type: design
version: 1.0
status: verified
date: 2026-12-07
depends: [arc-stage10-static-gate-and-recovery-DESIGN]
upstream: arc-stage10-static-gate-and-recovery-DESIGN
---

# 实施：P-314 改动清单

## 1. 代码

| 文件 | 内容 |
|---|---|
| `researchclaw/pipeline/static_gate.py`（新增） | `STATIC_CHECKS`、`StaticIssue`、`StaticGateReport`、`run_static_gate`（临时目录 + pylint JSON，缺失/失败/超时/非 JSON 一律降级） |
| `researchclaw/pipeline/stage_impls/_code_generation.py` | `_with_static_issues`（`category="static"`）；逐文件修复循环前跑一次门禁并写 `stage-10/static_gate.json`；修复后按单文件重跑刷新 |
| `researchclaw/pipeline/code_agent.py` | `_symbol_only_repair`（只补缺失顶层定义，合并后必须可编译）；整文件修复失败后追加一次该调用；`_compact_blueprint_retry` + `_BLUEPRINT_COMPACT_SUFFIX`（ladder 升级后精简重发，文件数不减少才采用） |
| `pyproject.toml` | 新增可选依赖 `lint = ["pylint>=3.0"]` |
| `tests/boundary_registry.yaml` | 登记 `S-066`（`static_gate.run_static_gate#1`） |
| `spec/SPEC_PROCESS.md`、`spec/templates/RESEARCH_TEMPLATE.md` | v1.9.0：立项前置 Step 0「标准工具复用检查」+ 模板 §2.5 |

## 2. 测试

`tests/test_p314_static_gate_and_recovery.py`（13 例）：

- 门禁：无 py 文件、pylint 缺失、JSON 解析、`for_file`/`to_prompt_block`、非 JSON 输出、超时降级、`_with_static_issues` 分类；
- 符号补齐：合并成功、无缺失名不调用模型、语法错误片段、调用异常；
- 精简蓝图：可解析、截断拒绝、不可解析拒绝。

既有测试更新（行为按设计变化）：

- `tests/test_output_ladder.py`、`tests/test_codegen_truncation.py`、`tests/test_blueprint_persistence.py`：ladder 升级后多一次精简蓝图调用，并断言 `blueprint_compact_retry == "applied"`。

## 3. 验证

- 定向 13 passed；相关回归（blueprint/module/entrypoint/evidence/tools）204 passed。
- 全量 `pytest tests -q`：4860 passed / 111 skipped / 6 failed，6 项均为本机环境既有失败（Windows shell hook、Keras 3 与 transformers 不兼容、bash 路径），与本批无关。
- 门禁：dc / step-gate / verify-anchor / backflow / step_enforce / console / repo_stats / pre-commit。

## 4. 边界

- 不做完整蓝图分段生成（P-315）；不改探针修复链与证据门禁。
- B 站部署需 `pip install pylint`，否则门禁降级并在 `validation_log` 记录 `STATIC_GATE: unavailable`。

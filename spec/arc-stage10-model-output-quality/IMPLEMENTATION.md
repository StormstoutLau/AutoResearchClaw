---
id: arc-stage10-model-output-quality-IMPLEMENTATION
type: design
version: 1.0
status: verified
date: 2026-12-09
depends: [arc-stage10-model-output-quality-DESIGN, arc-stage10-model-output-quality-RESEARCH]
upstream: arc-stage10-model-output-quality-DESIGN
---

# 实施：P-340 生成侧契约与失败文件 best-of-2（B-39）

## 1. 改动清单

| 文件 | 内容 | 回退点 |
|---|---|---|
| `researchclaw/pipeline/codegen_evidence.py` | 新增 `file_generation_contract_block`：符号/签名/导入白名单/入口模板，长度有界 | 删除函数与调用 |
| `researchclaw/pipeline/code_agent.py` | `_phase2_sequential_generate` 在 `_build_single_file_prompt` 内追加契约块；`_generate_entrypoint_file` 首次失败后先试 `synthesize_entrypoint` | 删除追加与 template 分支 |
| `researchclaw/config.py` | `ExperimentConfig.stage10_repair_best_of: int = 2` + 解析（clamp 1..3） | 删除字段（默认行为回到 1 未采样路径） |
| `researchclaw/pipeline/stage_impls/_code_generation.py` | 新增 `_assess_repair_candidate`；per-file repair 在失败路径按 `stage10_repair_best_of` 再采样；`_generate_entrypoint` 首次失败后先试模板 | 移除采样循环 / template 分支 |
| `tests/test_p340_model_output_quality.py`（新增） | M1 契约块、M2 选择器、M3 模板优先、配置解析 | 新增测试 |

无新增依赖：只用 stdlib 与现有 `contract_registry` / `codegen_evidence` /
`stage10_preflight` / `entrypoint_contract`。

## 2. 接口与回退

```python
# codegen_evidence.py
file_generation_contract_block(
    blueprint, file_name, *, allowed_local=(), generated=None,
    metric="", max_chars=2500,
) -> str

# _code_generation.py
_assess_repair_candidate(
    fname, repaired, files, blueprint, metric, exp_dir, *, truncated=False,
) -> tuple[str, dict]   # ("", meta) accept; (reason, meta) reject
```

- 契约块只读蓝图与已生成代码，不写盘、不发请求。
- M2 采样在候选被拒后发生；`best_of=1` 时循环只执行一次，与 P-338 行为一致。
- M3 模板候选在返回前通过 `entrypoint_issues`（Stage 层再加 `missing_symbols`）检查。
- trace 新字段：`sample`、`samples`、`sample_elapsed_ms`、`samples_used`、
  `rejected_reason`、`before_digest`、`after_digest`。

## 3. 接入点

| 接入点 | 行为 | 锚点 |
|---|---|---|
| `_phase2_sequential_generate` / `_build_single_file_prompt` | 契约块随每次构建进入 prompt（含压缩重建） | `code_agent.py` 逐文件生成 |
| per-file repair `while not validation.ok` | 首个机械失败后最多再采样 `best_of-1` 次 | `_code_generation.py` repair loop |
| `_generate_entrypoint` | 第 1 次 LLM 拒绝 → `synthesize_entrypoint` → 仍失败才第 2 次 LLM | `_code_generation.py` |
| `CodeAgent._generate_entrypoint_file` | 同上，模板检查用 `entrypoint_issues` | `code_agent.py` |
| `ExperimentConfig` | `stage10_repair_best_of` 默认 2，范围 1..3 | `config.py` |

## 4. 低效操作排除

| 候选操作 | 排除理由 |
|---|---|
| 每次生成都采样 N 份 | 成本线性上升；只有失败路径需要补偿 |
| 用 LLM 比较候选 | 违反 A-4，且比机械判据慢/贵/不稳定 |
| 契约块注入蓝图全文 | 加剧截断，违反 RESEARCH R-1 |
| 模板无条件替代 LLM 入口 | 会丢 `main.py` 声明符号（P-231 已证明） |
| 生成测试筛候选 | 引入执行依赖与成本（RESEARCH §2.5） |
| 工具调用循环 | M4 依赖 B-35 与端点 tool calling，本批不做 |

## 5. TDD 红→绿记录

| 阶段 | 命令 | 读数 |
|---|---|---|
| 红（实现前） | `pytest tests/test_p340_model_output_quality.py -q` | `ImportError: cannot import name 'file_generation_contract_block'`（collection error，0 通过） |
| 绿（实现后） | 同上 | `12 passed` |
| 相关回归 | entrypoint / p321 / p325 / p330 / p334 / p337 / p338 / code_agent / train / data / monitor / p332 | `170 passed` |
| 全量 | `pytest tests -q` | `5033 passed / 111 skipped / 6 failed`（6 项为本机既有环境失败，较 P-338 的 5021 +12 条本批测试） |

## 6. Review（实施，独立 pass）

> `[自查·单视角]`（RULE-4）：文档与代码完稿后独立复核。

- [x] 零新增依赖
- [x] 接口签名与 DESIGN §4 一致
- [x] 所有接入点有回退方式（§1/§2）
- [x] 低效排除表非空（§3）
- [x] `best_of=1` 时 M2 行为与 P-338 一致
- [x] M3 模板候选仍经过入口契约与声明符号检查

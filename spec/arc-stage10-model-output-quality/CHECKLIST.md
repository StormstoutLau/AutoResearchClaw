---
id: arc-stage10-model-output-quality-CHECKLIST
type: design
version: 1.0
status: accepted
date: 2026-12-09
depends: [arc-stage10-model-output-quality-IMPLEMENTATION]
upstream: arc-stage10-model-output-quality-IMPLEMENTATION
---

# 检查表：P-340（B-39 M1/M2/M3）

## 1. 功能验收（DoR / DoD）

| ID | 判据 | DoR | DoD | 证据 |
|---|---|---|---|---|
| A-1 | 契约清单可机械生成（符号/签名/导入/入口） | P-339 A-1 | `file_generation_contract_block` 只读蓝图输出四类信息 | `test_contract_block_lists_symbols_signatures_and_imports`、`test_contract_block_has_entrypoint_requirements` |
| A-2 | 每文件提示含本文件契约与禁止跨模块新依赖 | P-339 A-2 | 契约块在 `_build_single_file_prompt` 内拼接，压缩重建仍保留 | `test_code_agent_prompt_carries_contract_block`；`_phase2_sequential_generate` 接入 |
| A-3 | best-of-N 仅失败文件生效，N 与预算可配置 | P-339 A-3 | `stage10_repair_best_of` 默认 2、clamp 1..3；只在机械拒绝后再采样 | `test_best_of_config_defaults_and_clamps`；repair loop 的 `for _sample` 只在失败时继续 |
| A-4 | 候选选择只用机械判据，不引入 LLM-as-judge | P-339 A-4 | `_assess_repair_candidate` 只做 parse / error 数 / preflight delta | `test_assess_candidate_accepts_clean_repair` 等 4 例 |
| A-5 | 入口失败走合成模板兜底 | P-339 A-5 | Stage/CodeAgent 首次 LLM 拒绝后先试 `synthesize_entrypoint`，模板需过入口契约 | `test_stage_entrypoint_uses_template_after_first_rejection`、`test_code_agent_entrypoint_uses_template_after_first_rejection` |
| A-6 | evidence/M1/M3 语义不变 | P-339 A-6 | 选择判据复用 `validate_stage10_candidate`；未改 evidence 裁决 | 相关回归 170 passed；evidence 测试未改 |
| A-7 | 离线 corpus 覆盖契约缺失/截断/语法错误 | P-339 A-7 | 契约缺失（symbol_missing）、空/不可解析、参数覆盖回归 | `test_assess_candidate_rejects_empty_and_unparseable`、`test_assess_candidate_rejects_new_preflight_issue` |
| A-8 | 成本读数：额外调用、wall-clock、通过率 | P-339 A-8 | trace 新增 `sample`/`samples`/`sample_elapsed_ms`/`samples_used` | repair loop 的 trace extra |
| A-9 | 开源方案判定表有接入面与许可证据；端点 probe 前不引入语法约束解码 | P-339 A-9 | RESEARCH §2.5/§6.1 判定表；本批未引入任何解码库 | 代码无新依赖 |
| A-10 | 工具增强补偿有界；不以工具循环替代 M1/M2 | P-339 A-10 | M4 未实现，依赖 B-35；本批无 tool loop | RESEARCH §8 / DESIGN D-340-6 |

## 2. 文档一致性

| 检查项 | 结果 |
|---|---|
| RESEARCH §4/§8 裁决与 DESIGN D-340-1..6 一致 | ✅ |
| DESIGN 接口与 IMPLEMENTATION 文件清单一致 | ✅ |
| CHECKLIST A-1..A-10 可回指测试或文档 | ✅ |
| 未承诺语法约束解码 / 换模型 / 语义质量 | ✅ |
| RESEARCH v1.0 与 front-matter 一致 | ✅ |

## 3. TDD

| 项 | 结果 |
|---|---|
| 先写失败测试 | ✅ `ImportError: file_generation_contract_block` |
| 目标 + 反例 | ✅ 契约块有/无蓝图、有界截断；候选接受/空/不可解析/回归/preflight 新问题；模板优先 |
| 红→绿记录 | ✅ IMPLEMENTATION §5 |

## 4. 全量与门禁

| 项 | 结果 |
|---|---|
| 定向 `test_p340_model_output_quality` | 12 passed |
| 相关回归（12 套件） | 170 passed |
| 全量 `tests` | 5033 passed / 111 skipped / 6 failed（6 项均为本机既有环境失败：Keras 3 ×4、Windows bash 路径 ×1、shell hook ×1；较 P-338 的 5021 恰好 +12 条本批测试） |
| dc_validator | ✅ 4 文件 0 违规 |
| step-gate | ✅ 5/5 步一致 |
| verify-anchor | ✅ 11 锚点真实 / 0 硬性 / 0 软性 |
| backflow-audit | ✅ 0 待回写/待重入 |
| step_enforce | ✅ mode=batch P-340，digest_bound=1 |
| console_gen | ✅ 与源一致 |
| repo_stats | ✅ 一致（P 批次=335） |
| pre-commit | ✅ 全部通过 |

## 5. 取证矩阵（E1）

| 取证手段（等级） | 覆盖项 | 结果 |
|---|---|---|
| `pytest tests/test_p340_model_output_quality.py -q`（E1） | A-1..A-5、A-7、A-8 | ✅ 12 passed |
| 12 套件相关回归（E1） | A-6、M1/M3 既有语义 | ✅ 170 passed |
| 全量 `pytest`（E1） | 全局无回归 | ✅ 5033 passed / 6 既有环境失败 / 111 skipped |
| 静态读码（E3） | A-3 仅失败路径采样、A-10 无工具循环 | ✅ DESIGN §3.3 / §6 |

## 6. 边界与回退

| 项 | 结果 |
|---|---|
| 未改端点 / 未换模型 | ✅ |
| 未引入语法约束解码或新依赖 | ✅ |
| `best_of=1` 与 P-338 行为一致 | ✅ 循环只执行一次 |
| 入口模板仍检查声明符号与入口契约 | ✅ Stage `missing_symbols`、CodeAgent `missing_symbols` |
| 回退点覆盖 M1/M2/M3 | ✅ DESIGN §7 |

## 7. Review（一致性 + 验收，独立 pass）

> `[自查·单视角]`（RULE-4）：四份文档与代码完稿后独立复核；证据矩阵见 §5。

- [x] 四份文档均在实现期间/之后完稿，review 为独立 pass
- [x] 派生需求已登记：Q-1 N=2、Q-2 文件级+符号清单、Q-3 语法约束解码不做、Q-4 M4 不做
- [x] RESEARCH §4 A-1..A-10 在 DESIGN §3 / IMPLEMENTATION §1 均有落地
- [x] IMPLEMENTATION 接入点与 CHECKLIST §1 一一对应
- [x] 无文档间矛盾；术语一致（contract block / sample / mechanical assess / template）
- [x] 双向引用完整：RESEARCH ↔ DESIGN ↔ IMPLEMENTATION ↔ CHECKLIST
- [x] 每条 ✅ 绑定测试名或 E1 读数（§1/§5）

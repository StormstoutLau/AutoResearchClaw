# P-348 Stage 12 指标契约解析贯通 — 代码/设计对齐审计报告（ADD）

**日期**: 2026-12-13
**审查范围**: `arc-metric-contract-resolution` Step 9 实施结果（工作树未提交改动）
**审查基线**: `771844f`（12 文件已提交）+ 工作树 6 文件改动
**审查对象**:
`researchclaw/pipeline/metric_contract.py`、`stage_impls/_code_generation.py`、`stage_impls/_execution.py`、`stage_impls/_experiment_design.py`、`tests/test_p332_metric_contract_upstream.py`、`tests/test_p348_metric_contract.py`
**设计依据**: DESIGN.md v1.3 / IMPLEMENTATION.md v1.0 / CHECKLIST.md v1.3（审计时版本；Tier 2/3 修复后为 v1.5 / v1.2 / v1.5，见 §9）

---

## 0. Phase 0 — 设计文档质量门

| 维度 | 得分 | 依据 |
|---|---|---|
| 可测试约束 | 1 | DESIGN §7 六个不变式、§8 八个 EH、§5 五个签名、`1e-12`/`1e-6` 阈值 |
| 模块映射 | 1 | DESIGN §4.1 五个模块与 §3 文件结构 1:1 |
| 接口契约 | 1 | DESIGN §5.1-§5.4 给出 5 个公开函数 + 2 个 dataclass |
| 修正项 | 1 | IMPLEMENTATION §11 F-1..F-4、§7.1 依赖裁决 |
| 跨模块契约 | 1 | DESIGN §7 I-1..I-6、IMPLEMENTATION §7.1 |

**结论**: 5/5 → **Tier A（Full audit）**，无评分上限。

> 方法说明：Phase 2 的 5 个并行 subagent 仅返回代码片段、未产出结构化 finding，因此本报告由主 agent 直接执行源码级核对（逐行读取 + `git diff HEAD -U0` + grep）。所有 finding 均带可复核行号，无 P0，故 Phase 3.5 的 P0 四级幻觉验证不适用；P1/P2 证据已逐条回验。

---

## 1. 审查维度

| # | 维度 | 代码 | 规格 |
|---|---|---|---|
| D1 | 解析/归一/层级/方向 API | `metric_contract.py` L69-L624 | DESIGN §5.1-§5.4、IMPLEMENTATION §3.1/§4 |
| D2 | Stage 12 出口接线 | `_execution.py` L1009-L1136 | DESIGN §4.2/§4.3/§8、IMPLEMENTATION §3.4 |
| D3 | Stage 09 降级 + `plan_metric` 迁移 | `_experiment_design.py` L436-L496、`_code_generation.py` L41/L2676 | DESIGN §4.1/§5.4、IMPLEMENTATION §3.2/§3.3/§3.5 |
| D4 | 测试覆盖 vs 验收项 | `tests/test_p348_metric_contract.py`、`test_p332` | CHECKLIST §2-§7 |
| D5 | 跨模块不变式 I-4/I-5 | 两模块 import 图 + `git diff` | DESIGN §7、IMPLEMENTATION §7.1 |

---

## 2. 审计结论总览

| 项 | 结果 |
|---|---|
| P0 Blocker | **0** |
| P1 Critical | **1** |
| P2 Major | **7** |
| P3 Minor | **4** |
| 数值评分 | `100 - (0×20 + 1×8 + 7×3 + 4×1)` = **67** → **B** |
| 核心判断 | 实施与设计主链对齐；缺口集中在「EH-6 出口分支无测试」与「文档未登记的实现偏离/规范内部矛盾」 |

**已独立复核通过的关键不变式**：

- **I-4**：`git diff HEAD -U0 -- metric_contract.py` 仅有 5 个 hunk（L12、L17、L21-22、L69 后新增 `plan_metric`、L362 后新增 P-348 段），`validate_metrics`（L134-L254）与 `metric_values`（L108-L131）**零改动**。
- **I-5**：`metric_contract.py` 全文 grep 无 `codegen_evidence`；`codegen_evidence.py` 无对 `metric_contract` 的函数体内 import；`_plan_metric` 仅剩 docstring 溯源提及；无重复定义。
- **I-6**：五审计字段在失败分支之前合并写盘（`_execution.py` L1126-L1136），pass/fail 两侧齐备。

---

## 3. 发现清单

### P1（Critical）

**P1-1 EH-6 出口分支与 CHECKLIST 场景 B 无测试（盲区）**

- 证据：`_execution.py` L1030-L1038 的 `metric_declaration_missing` 分支无任何用例覆盖；`tests/test_p348_metric_contract.py` 中不存在对应测试。
- 规格：CHECKLIST L55（EH-6）、L96（场景 B）、IMPLEMENTATION §6 L313 声称已有 `::test_all_sources_missing`（实际不存在）。
- 影响：该分支只能以「config 为空且四档皆无」触发，当前无法证明其行为正确；Step 10 无法据实回填 EH-6/I-1。
- 修复建议：新增出口级用例——`config.metric_key=""`、无 stage-10/09/11 文件、有真实 metrics → 断言 FAILED 且 `metric_contract.json.failures` 含 `metric_declaration_missing`（1 个测试，`<10-line`）。

### P2（Major）

**P2-1 EH-4 描述的行为在实现中不可达**

- 证据：`metric_values_tagged` L427-L455 跳过非数值（字符串），`validate_metrics` L170-L172 仅对 `int/float` 判 `math.isfinite`。path 层若全为字符串，tagged 为空 → 层选择退到 mean/top 或空，最终报 `metric_missing`，不会产生 `metric_non_finite`。
- 规格：DESIGN L187「`path` 层存在但全为非数值 → `metric_non_finite`（沿用既有码）」。
- 判断：属规格承诺与既有码不符（非本批引入），需在 DESIGN/IMPLEMENTATION 澄清，或新增显式判定。
- 修复：文档改述为「非有限浮点 → `metric_non_finite`；非数值类型按缺失处理」（P3 成本）或补实现（`<10-line`）。

**P2-2 `stage-12/metric_declaration.json` 写盘点未登记且与 §9.1 冲突**

- 证据：`metric_contract.py` L605-L621 在方向兜底时写该文件；DESIGN §4.3 写点表（L85-L95）只有 W1/W2；DESIGN §9.1 L197「除 W1/W2 外无写盘」。
- 规格：DESIGN §5.4 L154 强制要求写该文件。
- 判断：规格内部矛盾，代码选择服从 §5.4。
- 修复：§4.3 增 W3、§9.1 改为「除 W1/W2/W3 外无写盘」。

**P2-3 EH-6 与 EH-7 触发条件重叠**

- 证据：`_execution.py` L1021 在 `placeholder_seen` 时判 `metric_placeholder`；此时四档同样「全失败」，按 EH-6 文案（DESIGN L189）应判 `metric_declaration_missing`。
- 规格：DESIGN L189-190；CHECKLIST L98（场景 D 要求 `metric_placeholder`）。
- 判断：代码与 CHECKLIST/场景 D 一致，与 EH-6 字面冲突。
- 修复：DESIGN EH-6 改为「四档全失败**且链上无占位符**」。

**P2-4 蓝图方向解析未按 DESIGN 的 `metric_source.json` 存在性判定**

- 证据：`metric_contract.py` L530-L550 直接读 `stage-10/blueprint.yaml` / `architecture_spec.json`，不检查 `metric_source.json`。
- 规格：DESIGN §5.4 L154「蓝图 `higher_is_better`（经 `metric_source.json` 存在性判定）」。
- 影响：Stage 10 未消费蓝图（或 metric 来自其他档）时，方向仍可能取蓝图声明，来源标记为 `blueprint`。影响低（方向仅用于零值/基线比较）。
- 修复：读蓝图前增加 `(run_dir/'stage-10/metric_source.json').is_file()` 门（1-line），或修订 DESIGN 措辞。

**P2-5 出口实际 key 与 IMPLEMENTATION 的 `metric_key=resolution.key` 不一致且未登记**

- 证据：`_execution.py` L1070 `_metric_key = _selection.matched_key or _resolution.key`；L1073-L1080 把选中层值重映射为 `f"{i}/{matched_key}"` 后传给 `validate_metrics`；L1113-L1114 复算同样使用 `_metric_key`。
- 规格：IMPLEMENTATION §3.4 L179「`metric_key=resolution.key`」、L181「两处 `metric_values` 使用同一 `resolution.key`」；§11 F-1..F-4 未登记该偏离。
- 判断：该偏离是 U-2/U-3 生效的**必要**条件（全名无法命中短键，且必须剔除 top 层 0.0），但文档未说明，Step 10 审计会按字面判不符。
- 修复：IMPLEMENTATION §11 新增 F-5 登记「实际 key = 命中候选；`validate_metrics` 输入为选中层的过滤映射，函数本体与阈值不变」。

**P2-6 P-256 复算两侧层级不对称，存在新增假阳性风险**

- 证据：`_execution.py` L1113 `metric_values(_contract_metrics, _metric_key)`（仅选中层）vs L1114 `metric_values(stdout_metrics, _metric_key)`（stdout 全部层）。若 stdout 仅回显顶层 `f1: 0.0` 而 results 含 path 值，两侧 max 不同 → 新增 `metric_recompute_mismatch`。
- 规格：IMPLEMENTATION §3.4 L181 只要求「同一 key」，未要求同层。
- 影响：旧代码在占位符下两侧皆空、检查不触发；新代码可能让「本来可通过」的 run 失败（置信度 medium，取决于脚本 stdout 形态）。
- 修复：stdout 侧同样按 `_selection.layer` 过滤（无该层时退回全量），`<10-line`。

**P2-7 I-3 确定性用例与 I-4 静态哈希守卫缺失**

- 证据：`tests/test_p348_metric_contract.py` 无「同一 fixture 连续两次 `select_layer` 逐字相等」用例；全文无 `hash/sha` 断言。
- 规格：CHECKLIST L65（I-3）、IMPLEMENTATION §8.3 L373（`validate_metrics` 函数体基线哈希守卫）。
- 判断：I-4 行为已由 `tests/test_metric_contract.py` 44 例与本次 `git diff` 佐证，但承诺的静态守卫未落。
- 修复：加 1 个确定性用例 + 1 个源码哈希守卫（或用 `git diff --exit-code` 的 CI 检查替代）。

### P3（Minor）

| ID | 证据 | 规格 | 说明 |
|---|---|---|---|
| P3-1 | `_experiment_design.py` L434-L435、`_code_generation.py` L2673-L2675 | IMPLEMENTATION §3.3/§3.5 | 注释仍写「must pause here」「Stage 9 pauses」，与降级为 WARN 后的行为相反 |
| P3-2 | `metric_contract.py` L613/L624 返回并落盘 `source="config"` | IMPLEMENTATION F-2 L427、§4.5 L273 | 文档定义兜底 source 为 `config_fallback`；命名不一致（测试也断言 `config`） |
| P3-3 | `_code_generation.py` 仅 1 处调用 `plan_metric`（L2676） | IMPLEMENTATION §3.3 L160 | 「两处调用改名」不准确 |
| P3-4 | `_execution.py` L1054-L1057 `f"{key}={sorted(values)}"` | DESIGN §8 EH-2 L（detail 列出候选与各自值域） | 列出的是取值集合，非「值域」；另 IMPLEMENTATION §6 L306-L315 的 8 个测试名中 3 个与实际不符且 2 项无对应用例 |

---

## 4. 修复优先级矩阵

### Tier 1 — P0
无。

### Tier 2 — P1 + 低成本 P2
1. **P1-1** 补 EH-6 出口测试（`<10-line`）。
2. **P2-5** IMPLEMENTATION §11 登记 F-5（纯文档，1 段）。
3. **P2-2/P2-3** 修订 DESIGN §4.3/§9.1 与 EH-6 文案（纯文档）。
4. **P2-1** EH-4 文案澄清或补判定（1 行文档 / `<10-line` 代码）。
5. **P2-4** 蓝图方向增加 `metric_source.json` 存在性门（1-line）。

### Tier 3 — 剩余 P2 + P3
6. **P2-6** stdout 复算按层过滤（需判断是否接受新假阳性，建议改）。
7. **P2-7** 确定性用例 + I-4 静态守卫。
8. P3-1..P3-4 注释/文档/测试命名对齐。

---

## 5. 测试盲区汇总

| 盲区类型 | 具体项 | 结论 |
|---|---|---|
| 修正阻断性项无测试 | EH-6 / 场景 B Stage 12 半边 | **缺**（P1-1） |
| 设计约束无测试 | I-3 确定性、I-4 静态哈希守卫 | **缺**（P2-7） |
| 断言恒真式 | 抽查 24 例，均为具体状态码/字段断言 | 未发现 |
| 单文件检查盲区 | I-5 已用全文 grep + 两种导入顺序 subprocess 覆盖 | 已覆盖 |
| 出口级覆盖 | 场景 A（pass 全字段）、C（layer=path）、D（placeholder）已覆盖；B 半边缺失；EH-2/EH-5 失败码已覆盖 | 部分 |

---

## 6. CHECKLIST 回填建议（供 Step 10 逐项复核，RULE-2 不得直接预置）

| 验收项 | 建议 | 依据 |
|---|---|---|
| A-1 / API-1 | ✅ | T-1..T-4 + 场景 A |
| A-2 / API-2 / API-3 | ✅ | T-5、T-7、T-8、T-6（出口级歧义） |
| A-3 / API-4 | ✅ | T-9..T-12 + 场景 C |
| A-4 / API-5 | ✅（方向）/ ⚠️（EH-6 半边） | T-13、T-14、T-15×2 |
| API-6 | ✅ | 场景 A pass 侧 + T-6/T-12/T-15 fail 侧 |
| EH-1 / EH-3 / EH-5 / EH-7 / EH-8 | ✅ | 对应用例 |
| EH-2 | ✅ | T-6 |
| EH-4 | ❌ 未实现为规格所述 | P2-1 |
| EH-6 | ⚠️ 代码存在、无测试 | P1-1 |
| I-1 | ⚠️ EH-6 未测 | P1-1 |
| I-2 / I-4 / I-5 / I-6 | ✅ | T-6、44 例回归 + git diff、静态守卫、场景 A |
| I-3 | ⚠️ 无显式用例（实现确定） | P2-7 |
| 场景 A / C / D | ✅ | test_api6 / T-12 对照 / T-15 |
| 场景 B | ⚠️ Stage 09 半边 ✅，Stage 12 半边缺测试 | P1-1 |
| 机械门禁 4 项 | ✅ | blackbox / 定向 pytest / coverage R=0 / console-gen 无 diff |

---

## 7. 证据命令（E1 可重放）

```text
python -m pytest tests/test_p348_metric_contract.py -q            # 24 passed
python -m pytest <20 个定向回归文件> -q                            # 369 passed
python -m pytest tests/test_rc_executor.py -q                      # 260 passed（含 test_stage_claim_hooks/p332）
git diff HEAD -U0 -- researchclaw/pipeline/metric_contract.py      # 5 hunk，validate_metrics 零改动
Select-String metric_contract.py -Pattern "codegen_evidence"       # 0 命中
python -m researchclaw --help                                      # exit 0
python scripts/spec/ci_coverage_check.py --check                   # R=0
python scripts/spec/console_gen.py --stage                         # docs/CONSOLE.md 无变化
pre-commit run --files <6 改动文件 + REPO_STATS.md>                 # 10 钩子通过
```

---

## 8. 结论与下一步

- 主链（U-1..U-4）已按 DESIGN 落地，I-4/I-5 经源码级验证成立，无 P0。
- 阻断 Step 10 验收的只有 **P1-1**（EH-6 出口无测试）；其余为「文档未登记的必要偏离 / 规格内部矛盾 / 注释过时」。
- 评分：**67 / B**。修复 Tier 2 后预期 **82 / B+**（P1 清零、P2 降至 2），再清理 P3 可到 **85+ / A**。

---

## 9. 修复跟踪表（Repair，2026-12-13 Tier 2 + Tier 3 已执行）

| 编号 | 严重度 | 修复内容 | 状态 | 验证 |
|---|---|---|---|---|
| P1-1 | Critical | 新增 `test_eh6_stage12_reports_declaration_missing`（出口级 `metric_declaration_missing` + 审计字段） | ✅ fixed | `pytest tests/test_p348_metric_contract.py -q` 全绿 |
| P2-1 | Major | DESIGN EH-4 澄清：非有限浮点 → `metric_non_finite`；非数值类型视为该层未声明；IMPLEMENTATION §6 对应行同步 | ✅ fixed | 文档 |
| P2-2 | Major | DESIGN §4.3 增 W3 `stage-12/metric_declaration.json`；§9.1 改为「除 W1/W2/W3 外无写盘」 | ✅ fixed | 文档 |
| P2-3 | Major | DESIGN EH-6 增「且链上未出现占位符」，占位符归 EH-7；IMPLEMENTATION §3.4 接线顺序 2 同步 | ✅ fixed | 文档 |
| P2-4 | Major | `_blueprint_direction` 先查 `metric_source.json` 存在性；`test_t13` 增「无 metric_source 时蓝图档不生效」用例 | ✅ fixed | `pytest tests/test_p348_metric_contract.py -q` 全绿 |
| P2-5 | Major | IMPLEMENTATION §11 登记 F-5；§3.4 接线顺序与 P-256 条目改为实际口径 | ✅ fixed | 文档 |
| P2-6 | Major | stdout 侧复算**只取选中层**（该层无 stdout 值时不比对），消除跨层假阳性；新增 `test_p2_6_recompute_skips_absent_layer` / `test_p2_6_recompute_detects_same_layer_mismatch`；IMPLEMENTATION §3.4 与 DESIGN §10.6 登记 | ✅ fixed | 定向回归全绿 |
| P2-7 | Major | 新增 `test_i3_selection_is_deterministic`（确定性）与 `test_i4_validate_metrics_body_matches_baseline`（`validate_metrics`/`metric_values` 源码 sha256 基线） | ✅ fixed | `pytest tests/test_p348_metric_contract.py -q` 全绿 |
| P3-1 | Minor | `_experiment_design.py` / `_code_generation.py` 两处过时注释改为「降级为 WARN」口径 | ✅ fixed | 读码 |
| P3-2 | Minor | 方向兜底 source 由 `config` 改为 `config_fallback`（代码 + 落盘 + 测试），对齐 IMPLEMENTATION F-2 | ✅ fixed | `pytest tests/test_p348_metric_contract.py -q` 全绿 |
| P3-3 | Minor | IMPLEMENTATION §3.3「两处调用改名」更正为「调用点一处」 | ✅ fixed | 文档 |
| P3-4 | Minor | DESIGN EH-2 detail 措辞改为「取值集合」；IMPLEMENTATION §6 全部测试名对齐实际用例名 | ✅ fixed | 文档 |

**Tier 3 后评分**：`100 - (0×20 + 0×8 + 0×3 + 0×1)` = **100 / A+**（P0/P1/P2/P3 全部 closed）。

> 文档版本：DESIGN v1.3 → **v1.5**（§10.5 / §10.6 修订记录）、IMPLEMENTATION v1.0 → **v1.2**（§11 F-5、§3.3/§3.4/§6/§8.1/§8.3）、CHECKLIST v1.3 → **v1.5**（仅同步引用，验收状态未动，遵守 RULE-2）。

> 本报告为修复基线。按 ADD 规则，修复由人工确认后执行、逐项回归后把状态从 `open` 更新为 `fixed`；本次 Tier 2/Tier 3 由用户明确授权执行。

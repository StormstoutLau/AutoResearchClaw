---
id: arc-eval-scenario-guardrails-DESIGN
type: design
version: 1.5
status: draft
date: 2026-12-16
depends: [arc-eval-scenario-guardrails-RESEARCH]
upstream: arc-eval-scenario-guardrails-RESEARCH
---

# 设计：评测场景化护栏——场景声明契约、按族模板、标定不变量与退化指标

> **Feature**: arc-eval-scenario-guardrails（P-378 立项批，T3 / Layer-0；零代码 / 零门禁）
> **创建日期**: 2026-12-16
> **状态**: draft（机制设计草案；实施留后续 T1 批）
> **修订**: v1.1（2026-12-16，P-379：复审 R-2 区间端点语义明确化——闭区间、端点不共享、校准严于首个变点、示例改 `[0,127]`/`[128,511]`）；v1.2（2026-12-16，P-380：E-1+E-3 实施记录见 §9；§4 接口签名同步）；v1.3（2026-12-16，P-381：E-2+E-5 实施记录见 §10；§3.1 码表补 `evaluation_split_malformed`）；v1.4（2026-12-17，P-382：E-4 实施记录见 §11；D-1..D-4 裁决记录见 §11.3）；v1.5（2026-12-17，P-383：复核 R-1 修复——`evaluation_not_identifiable` 仅 B 族触发，见 §11.4）
> **Spec 步骤**: Step 3-4（本批只落设计；实施留后续 T1 批）
> **基于调研**: [RESEARCH.md](./RESEARCH.md)

---

## 1. 设计目标

把 P-377 现场暴露的 Stage 10「评测阈值一刀切、标定区间污染、打分/事件提取错位、退化指标被门禁放过」问题，收敛为五个可独立回退的护栏单元：**E-1 场景声明契约、E-2 按场景族评测模板、E-3 标定区间不变量与防泄漏、E-4 退化指标与评估质量护栏、E-5 评测模板接线与生成提示治理**；本批只落调研与设计，不改生产代码、不改门禁。

## 2. 设计依据

### 2.1 调研结论到设计决策

| 调研发现（RESEARCH） | 设计决策 | 依据 |
|---|---|---|
| §3.1.2：`evaluate_detection` 对 8 个 monitor 统一用全序列 `median+2σ`，导致 test 段零告警（`n_pred=0`）；有界窄分布阈值 > max，CUSUM 单调累计、EWMA 平滑滞后、窗口涂抹平台全部不适用 | **E-2**：按场景族给出评测模板（A 离线事件检测 / B 无纯校准 / C 序贯控制图 / D 监督分数 / E 聚合指标 / F 领域阈值），禁止统一公式 | RESEARCH §3.1.2、§3.2.2；S-1、S-2、S-5、S-6、S-9..S-13 |
| §3.1.3：`cal_mask=[0..152]` 含 cp128 之后的 regime1；B-42 现有校验只看 split 相交/`disjoint`，不查「校准是否含已声明变点」；现场 `identifiability` 块缺失（`undeclared`） | **E-1 + E-3**：场景声明契约挂在 `identifiability.evaluation_scenario`；标定区间不变量把「校准含变点」列为机械判据，split 实际区间与结论位由校验器计算（D 级） | RESEARCH §3.1.3、§3.2.3、§3.4；S-8 |
| §3.1.4–3.1.5：窗口涂抹（唯一值 16–42 个）、CUSUM 无重置、`monitor.detect()` 未被调用、config 阈值死代码、`build_monitor_inputs` 重复定义 | **E-2 + E-4**：族模板明确事件提取方式（peak / first_crossing / alarm_reset / window_boundary）与阈值读取；退化诊断码显形死配置、常量平台、重复 helper、无预测 | RESEARCH §3.1.4–3.1.5、§3.2.3；S-3、S-4 |
| §3.1.1/§3.1.7/§3.4：现场 gate 全 pass 但指标全零；`architecture_spec.json` 顶层仅 `['files','metric']`，无 `identifiability` 块（U-3 warn `identifiability_undeclared`）；`stage_verdict.tokens` 口径异常待核 | **E-4 + E-5**：退化指标成为一等报告产物；生成侧必须请求并落盘 `evaluation_scenario`；沿用 B-42 fail-closed 边界（缺失 warn、有声明且违反 fail），不立即新增硬门 | RESEARCH §3.1.1、§3.1.7、§3.4；[B-42 DESIGN §4.5](../arc-identifiability-gates-and-forced-tooling/DESIGN.md) |
| §2.5：`ruptures` / `alibi-detect` / `shewhartr` 不在依赖清单，生成实验需离线 numpy 运行 | **全部单元**只用 stdlib + 既有包 + numpy 公式/查表；外部库只作公式与口径参考 | RESEARCH §2.5、§6.2 |

### 2.2 相关 ADR

| ADR | 决策 | 对本设计的影响 |
|---|---|---|
| ADR-0010（吸收三问，规范内联于 [SPEC_PROCESS.md](../SPEC_PROCESS.md) §自包含口径） | 放哪层 / 激活条件 / 未激活副作用 = 0 | 本设计属 Layer-1 运行时行为增强（声明契约/校验/生成模板），由后续 T1 实施批激活；本批零代码，不 import/不启动/不扫描；既有 `identifiability` 与评估行为不变 |

### 2.3 职责边界

- **职责内**：Stage 10 实验评测侧的场景声明（`identifiability.evaluation_scenario`）、按场景族的阈值/事件提取/匹配模板、标定区间与防泄漏不变量、退化指标诊断与报告、生成侧提示与接线（`architecture_planning` / 评测文件生成规则）。
- **职责外**：B-42 的 U-1..U-5 既有十码判据与 `identifiability_undeclared` 的 warn 边界；P-373..P-377 执行面/计划恢复/截断防护/修复结构保全；Stage 09/11–15；模型与训练本身；pre-commit/CI 门禁（本批零改动）；已运行历史 run 的追溯判红。

## 3. 机制设计（单元切分）

### 3.1 E-1 场景声明契约（`evaluation_scenario`）

- **挂载点**：复用 `blueprint.identifiability` / `architecture_spec.json` 的 `identifiability` 块（B-42 D-5=A 的落点），不新建并行声明文件；现场当前无 `identifiability` 块（`undeclared`）——新增 `evaluation_scenario` 作为其子块，缺失时仍按 `undeclared` warn。
- **Schema 草案（YAML 形态；字段产出方按 D/L/X 分级）**：

```yaml
identifiability:
  evaluation_scenario:
    family: A                 # A|B|C|D|E|F，见 §3.2
    score_semantics:          # L 级声明 + D 级交叉核验（可从 evaluate.py / monitor 轨迹读出）
      kind: window_score      # event_score|window_score|cumulative|smoothed|probability|aggregate
      bounded: true
      monotone: false
      window: 32
      stride: 8
    calibration_condition: pure_prechange   # pure_prechange|contaminated|none|validation_labeled|literature_constant
    threshold_policy:         # L 级；与 B-42 implementation.thresholds[] 对齐
      method: calibration_quantile          # calibration_quantile|calibration_max_margin|arl|validation_target_fpr|statistical_test|literature
      value: null                           # method 需从标定/ARL/验证集推导时为 null，由代码计算
      scope: per_condition                  # per_condition|shared_across_conditions
      calibration_source: calibrated        # calibrated|literature|constant_justified
      justification_ref: null               # literature/constant_justified 时必填
    event_extraction:
      mode: peak_prominence                 # peak_prominence|first_crossing|alarm_reset|window_boundary|none
      merge_gap: 0
      min_separation: 0
    calibration_split:        # 复用 B-42 字段；实际区间与结论位为 D 级；闭区间 [start, end]
      calibration: [0, 127]   # 闭区间；上界须 < 第一个已声明变点（示例 cp=[128,256,384]）
      evaluation: [128, 511]  # 闭区间；与 calibration 端点不得共享（cal[1] < eval[0]）
      disjoint: true          # 由校验器计算，LLM 不得作为结论位填写
  metric_definition:
    detection_target: peak    # onset|peak|level（B-42 已有）
    tolerance: 5              # B-42 已有
  min_observable_effect: {value: 0.3, unit: "normalized_std"}
```

- **D/L/X 分级**（对齐 B-42 §4.5）：

| 级 | 字段 / 内容 | 说明 |
|---|---|---|
| **D 确定性（校验器计算，禁止 LLM 结论位）** | `calibration_split` 的实际区间、`disjoint`、`contains_declared_changepoint`；`n_true` / `n_pred`；score 唯一值数/极值；阈值是否被评测代码实际读取；重复 helper 检测；`evaluation_report.json` 全部读数 | 由校验器从 `ground_truth`/`changepoints`、代码静态/运行轨迹读取 |
| **L 模型填 + 交叉验证** | `family`、`score_semantics`、`calibration_condition`、`threshold_policy.method/scope/calibration_source/justification_ref`、`event_extraction.mode`、`tolerance` / `detection_target` | 生成侧 prompt 请求，写盘前由 U-3 类校验器交叉验证 |
| **X 禁止 LLM 写结论** | 「已标定」「无泄漏」「阈值有效」「无退化」「事件匹配正确」 | schema 不设此类字段，只允许校验器产出结论 |

- **新增校验码草案（后续 T1 实施批落到 `identifiability.py`/新校验器；本批不实现）**：

| 码 | 判据 | 初始级别倾向 |
|---|---|---|
| `evaluation_scenario_undeclared` | `identifiability.evaluation_scenario` 缺失 | warn（沿用 B-42 `undeclared` 边界） |
| `evaluation_scenario_family_invalid` | `family` 不在 A–F，或与 `calibration_condition`/`threshold_policy` 组合矛盾 | fail（有声明且违反） |
| `evaluation_threshold_source_missing` | `calibration_source` 非法或 `constant_justified`/`literature` 缺 `justification_ref` | fail（复用 B-42 语义） |
| `evaluation_calibration_contains_changepoint` | A 族（`pure_prechange`）下校准闭区间包含任一已声明变点（含端点）或其后的数据 | fail |
| `evaluation_split_overlap` | calibration 与 evaluation 相交（复用 B-42 `identifiability_split_overlap`） | fail |
| `evaluation_split_malformed` | 声明了 `calibration_split` 但 `calibration`/`evaluation` 不是合法闭区间 `[start,end]`（非数值/缺端点/`start>end`），使 E-3 检查静默跳过 | fail（P-381 增补，审查 R-1） |
| `evaluation_event_extraction_mismatch` | `event_extraction.mode` 与 `detection_target`/分数语义矛盾（如单调累计分数却用 `peak_prominence` 且无重置） | fail |
| `evaluation_aggregate_has_alarm` | E 族却配置告警阈值/事件检测指标 | fail |

- **回退点**：schema 与校验码均为新增可选键/新函数；删除新增键读取与校验调用即回到 B-42 现状（`undeclared` warn）。

### 3.2 E-2 按场景族评测模板

| 族 | 适用情形 | 阈值来源（模板） | 事件提取 | 报告指标 | 禁则 |
|---|---|---|---|---|---|
| **A 离线事件检测（纯校准）** | 有明确 pre-change 校准段与变点真值（现场 tau/frechet/hier/euclid） | 仅用校准段分数空分布：`threshold = quantile(cal_scores, 1-alpha)` 或 `max(cal_scores)*(1+margin)`；校准段不得含变点（E-3） | `peak_prominence`（最小间隔/合并间隔）或 `first_crossing`；窗口分数先按 stride 降采样/窗口边界归并，避免涂抹平台 | P / R / F1（margin 匹配 `|pred - truth| <= tolerance`）、delay、n_pred、n_true、负控 FPR | 全序列 `median+2σ`；在 test 上调阈值；把平台当连续事件重复计数 |
| **B 无纯校准 / 非平稳** | 校准段被污染、无标签真实流、变点未知（现场 `cal_mask` 含 cp128 的形态） | 先声明 `calibration_condition=contaminated|none`；改用滚动/自适应基线（如 trailing window 分位）或仅报告效应量/负控；**不得伪装为 A 族标定告警** | 与 A 相同，但需声明滚动窗口与暖机排除 | 负控误报率 / 效应量 / 检测延迟（可评时）；必要时输出诚实的 `not_identifiable` 诊断而非伪造 0 分指标 | 把污染校准段当纯校准；继续用 `median+2σ`；无声明产出 F1=0 冒充有效结论 |
| **C 序贯控制图** | CUSUM / EWMA 等累计/平滑统计量（现场 `CUSUM` / `EWMA`） | 由目标 `ARL0` 反推控制限：CUSUM `S_t=max(0, S_{t-1}+(z_t-k))`，`S_t > h` 报警，`h` 依 `ARL0` 查 NIST §6.3.2.3.1 表/公式；EWMA `z_t=λx_t+(1-λ)z_{t-1}`，极限 `L·σ·sqrt(λ/(2-λ))`，`λ/L` 依目标 `ARL0` 查表（如 shewhartr λ=0.10、L=2.70、ARL0≈370） | 报警即记事件并按声明**重置**（`alarm_reset`）或显式声明不重置；取 first-crossing | 按流误报率 / ARL0、检出延迟 / ARL1、first-crossing 时刻；多流时声明多重比较处理 | 全局固定阈值；不重置的累计轨迹当一次性事件；把累计/平滑分数当 i.i.d. 做全局分位 |
| **D 监督分数** | 有标签验证集的异常/风险分数 | 验证集上按目标 FPR（或 precision 目标）选阈值；阈值写入声明的 `value` 并锁定 | 按验证集选定阈值触发；或直接报告排序指标 | ROC-AUC / AP / TPR@FPR / precision@recall；每条件阈值来源 = `calibrated` + 验证集说明 | 在测试集上选阈值；用 `median+2σ` 代替 ROC/PR |
| **E 聚合指标** | 均值/误差/准确率等无逐点告警语义的指标 | 不做 alarm 阈值；需要通过线时须声明来源（复用 B-42 `thresholds[]`） | `none` | 统计检验 / 置信区间（bootstrap 或正态近似）/ 效应量；多条件比较声明配对或独立 | 硬套告警阈值与事件检测 F1；把聚合值当事件分数 |
| **F 物理/领域阈值** | 文献常数、物理极限、标准限值 | `calibration_source=literature` 或 `constant_justified` + `justification_ref`；阈值跨条件/seed 固定，不随 run 调参 | 按 `detection_target` 匹配 | 相对阈值的效应量/达标率；负控验证 | 无 `justification_ref` 的拍脑袋常数；把领域阈值标成 `calibrated` |

- **匹配口径**：A/B/C/D 的事件匹配统一为「预测事件时刻与真值时刻距离 ≤ `tolerance`」（与 ruptures margin M 定义同构，S-10；与 B-42 `metric_definition.tolerance` 对齐）；支持每个真值最多被匹配一次、预测多报记 FP；报告 `n_true` / `n_pred` / TP / FP / FN 原始计数，F1 必须与计数同时出现（避免无预测时单独看 F1=0 误判）。
- **窗口分数处理**：模板要求窗口类 monitor 在评估时先把 `score[start:end]=max(...)` 的涂抹平台转换为「窗口中心/窗口末端候选点 + 非极大抑制（NMS）」再匹配；或显式声明 `event_extraction.mode=window_boundary`。这一条直接针对现场 tau/frechet/hier/euclid 的无峰值平台问题。
- **为什么不能只换公式**：见 RESEARCH §3.2.4——统一分位在 B/C/平台/小样本仍失效；因此模板与声明/不变量绑定，按族选择。

### 3.3 E-3 标定区间不变量与防泄漏

- **作用位置**：场景声明校验器（E-1 码族）+ 评测模板生成约束（E-5）。
- **不变量清单（编号供后续测试引用）**：

| # | 不变量 | 判据（机械可核验） |
|---|---|---|
| I-1 | 标定与评估分离 | 闭区间 `[start, end]` 下 `calibration_split.calibration` 与 `.evaluation` 不相交且端点不共享（`calibration[1] < evaluation[0]`，复用 B-42 `_ranges_overlap` 的 `<=` 判定）；`disjoint=true` |
| I-2 | 校准不含已声明变点（及其后数据） | A 族（`pure_prechange`）下，`calibration` 闭区间上界 `<` 第一个已声明变点（即不含该变点自身；或与 `ground_truth` 的可用区间一致）；违反 ⇒ `evaluation_calibration_contains_changepoint` |
| I-3 | 防时间穿越 | 阈值/标定/事件提取参数不得依赖 evaluation 段或未来数据（静态检查模板调用参数 + 声明 `calibration_source`；对齐 Kaufman 2012 no-time-machine） |
| I-4 | 暖机与边界处理 | 声明暖机长度/窗口边界策略；评估排除暖机段或显式标记边界窗口 |
| I-5 | 阈值作用域声明 | `scope=per_condition|shared_across_conditions` 必须声明；禁止在 test seed 上逐条件选阈 |
| I-6 | 正负控 | 负控验 FPR（或 ARL0）、正控验 power/延迟；报告给出对照读数；缺失时诊断 `evaluation_no_negative_control` |
| I-7 | 目标-容差-提取一致 | `detection_target`（onset/peak/level）、`tolerance`、`event_extraction.mode` 三者语义一致；容差与 `min_observable_effect` 尺度相称（复用 B-42 `identifiability_tolerance_scale_mismatch`） |
| I-8 | 真值可计数 | `n_true` 可从 `ground_truth`/`changepoints` 在 evaluation 段独立复算；评测报告的 `n_true` 必须等于复算值 |

- **区间端点语义**：`calibration_split.calibration` / `.evaluation` 均为**闭区间** `[start, end]`（与 B-42 [identifiability.py](../../researchclaw/pipeline/identifiability.py#L242-L253) `_ranges_overlap` 的 `max(low, other_low) <= min(high, other_high)` 判定一致）；两段端点不得共享（`calibration[1] < evaluation[0]`），否则现有 `identifiability_split_overlap` 会判相交。后续实施批若改用半开区间 `[start, end)` 语义，须同步修订 B-42 校验器并保持示例/单测一致。
- **D 级计算**：`calibration_split` 实际区间、`contains_declared_changepoint`、`n_true` 复算、`disjoint` 结论由校验器从真值/数据派生（B-42 `test_mask`/`cal_mask` 与 `changepoints` 交叉核验），不接受 LLM 填写的结论位。
- **B 族出口**：若无法满足 I-2（校准被污染且无纯净 pre-change 区间）或 I-8（无真值），声明必须标为 `calibration_condition=contaminated|none` 并走 B 族模板，报告 `not_identifiable` 诊断；不得继续用 A 族指标。

### 3.4 E-4 退化指标与评估质量护栏

- **产物**：`evaluation_report.json`（与 `results.json` 同在 `stage-10/`；也可由 `metric_scan` 门读取的摘要字段引用），包含场景摘要、split 核验、逐条件计数与诊断码列表：

```json
{
  "scenario": {"family": "A", "calibration_condition": "pure_prechange", "threshold_method": "calibration_quantile"},
  "split": {"calibration": [0, 127], "evaluation": [128, 511], "disjoint": true, "contains_declared_changepoint": false},
  "conditions": {
    "tau_kl_coarse_screening": {
      "n_true": 3, "n_pred": 2, "tp": 2, "fp": 0, "fn": 1,
      "score_unique_values": 39, "score_min": 7.56, "score_max": 18.59,
      "threshold_used": 15.2, "threshold_source": "calibration_quantile",
      "config_threshold_read": true, "alarm_test_count": 2, "delay": 2.0
    }
  },
  "diagnostics": [
    {"code": "evaluation_no_predictions", "severity": "warn", "detail": "all 8 conditions: n_pred=0"},
    {"code": "evaluation_degenerate_scores", "severity": "warn", "detail": "frechet unique=16"},
    {"code": "evaluation_threshold_unused", "severity": "warn", "detail": "tau_kl_threshold=0.01 never read by evaluate"},
    {"code": "evaluation_duplicate_helper", "severity": "warn", "detail": "build_monitor_inputs defined in evaluate.py and methods.py"}
  ]
}
```

- **诊断码表（初始按观察/ warn 落地，fail 线留 D-2 裁决）**：

| 码 | 判据（机械） | 现场对应读数 |
|---|---|---|
| `evaluation_no_predictions` | 全部条件 `n_pred == 0` | 现场 8/8 条件 |
| `evaluation_zero_true_events` | evaluation 段 `n_true == 0` | 现场 n_true=2（未触发，但需防） |
| `evaluation_degenerate_scores` | 条件内 score 唯一值数低于阈值（如 <5）或 `ptp==0`；或窗口平台唯一值数过少 | 现场 16–42 个唯一值 |
| `evaluation_threshold_unused` | 声明/config 中存在的阈值键在评测代码中未被读取（静态 AST 引用检查或运行轨迹对比） | `tau_kl_threshold` 等 7 个键未读 |
| `evaluation_calibration_contains_changepoint` | 校准区间包含已声明变点后的数据 | `cal_mask=[0..152]` 含 cp128 |
| `evaluation_calibration_overlap` | calibration/evaluation 相交（复用 B-42） | 现场未相交，但需防 |
| `evaluation_all_conditions_identical` | 全部条件（除显式无关字段）指标向量完全相同 | 现场 precision/recall/f1 全 0 相同 |
| `evaluation_fallback_delay` | 无匹配导致 `delay == tolerance` fallback | 现场 `delay=5.0` |
| `evaluation_duplicate_helper` | 同一 helper 函数在生成文件多处定义且不同步（如 `build_monitor_inputs`） | evaluate.py L19-73 与 methods.py L130-180 |
| `evaluation_no_negative_control` / `evaluation_no_positive_control` | 声明/运行缺少负控或正控读数 | 现场未运行控对照 |
| `evaluation_alarm_on_aggregate` | E 族出现 alarm 阈值/事件指标 | 防误用 |
| `evaluation_not_identifiable` | B 族诚实出口：无纯校准/无标签，不产出告警指标 | B 族模板输出 |

- **行为**：
  1. 评测代码/校验侧必须始终产出 `evaluation_report.json`（即使无诊断，也含 `n_true`/`n_pred`/split 核验）；
  2. 初始阶段诊断只写 report + gate `warn`（不改现有 `metric_scan` 判据；不新增硬门）；失败/阻塞级别留给 D-2 观察后再裁决；
  3. 当声明存在且明确违反不变量（如 E-1 fail 码）时按 B-42 口径 fail（有声明才校验）；缺失声明保持 warn；
  4. 报告字段与 `results.json` 并存，不替代既有 `results.json` 结构；旧消费者忽略未知文件/字段。

### 3.5 E-5 评测模板接线与生成提示治理

- **生成侧（Stage 10 `architecture_planning` 与评测文件生成提示）**：
  1. 在 [shared.py](../../researchclaw/prompts/shared.py#L973-L993) 第 13 条 `identifiability` 要求下补充 `evaluation_scenario` 子块请求（family / score_semantics / calibration_condition / threshold_policy / event_extraction / calibration_split）；
  2. 评测文件生成提示加入按族模板要点：读取声明的阈值或按族推导（A 校准分位/最大+margin、C ARL 控制限+重置、D 验证集目标 FPR、E 无 alarm、F 文献/常数+ref）；禁止全序列 `median+2σ` 与全序列分位兜底；
  3. 明确 `build_monitor_inputs` 等公共 helper 只能单点定义（如放 `methods.py` 或 `utils.py` 并在 `evaluate.py` 导入），避免重复实现漂移；
  4. 要求评测入口输出 `evaluation_report.json`（计数 + 诊断码）并在 `main.py` 汇总时保留 `n_pred`/`n_true`。
- **校验侧（后续 T1）**：
  - 在 [identifiability.py](../../researchclaw/pipeline/identifiability.py) 增加 E-1 校验码（复用 `thresholds`/`calibration_split` 既有结构），由 U-3 在 Stage 10 证据门后调用；
  - `evaluation_report.json` 的退化诊断由 Stage 10 评测后检查读取（gates 记录 warn 或 report 字段），不新增门禁序号、不改 `metric_scan` 现有语义；
  - 保持 `identifiability_undeclared` 的 warn 边界（P-348/P-377 现场教训：生成侧未产出前不可 fail-close）。
- **接线原则**：所有新字段可选、旧 run 无字段按 `undeclared` 处理不追溯判红；不引入 LLM-as-judge；结论位只由校验器计算。

## 4. 接口草案

```python
# E-1：场景声明解析与校验（纯函数，stdlib；后续 T1 实施）
def parse_evaluation_scenario(design: Mapping[str, Any]) -> EvaluationScenario | None:
    """从 identifiability.evaluation_scenario 读取声明；缺失返回 None（undeclared）。"""

def evaluation_scenario_issues(
    scenario: EvaluationScenario | None,
    *,
    implementation: Mapping[str, Any],
    changepoints: Sequence[int],
    evaluation_range: tuple[int, int],
) -> list[EvaluationIssue]:
    """返回 E-1 码族（family/threshold_source/calibration_contains_changepoint/
    event_extraction_mismatch/aggregate_has_alarm）。缺失声明返回空（由上层 warn）。"""

def derive_calibration_purity(
    cal_range: tuple[int, int], changepoints: Sequence[int],
    evaluation_range: tuple[int, int] | None = None,
) -> dict[str, Any]:
    """D 级计算：{"disjoint": bool|None, "contains_declared_changepoint": bool, "first_cp": int|None}。
    evaluation_range 缺省时 disjoint=None（不可判，不冒充 True）。"""

# E-2：按族模板的阈值/事件提取/Metric 纯函数（后续 T1 实施；仅 numpy/stdlib）
def derive_threshold(
    family: str, cal_scores: np.ndarray, *, policy: Mapping[str, Any],
) -> float:
    """A: 校准分位/最大+margin；C: ARL 表/公式；D: 验证集目标 FPR；F: literature 常数。"""

def extract_events(
    scores: np.ndarray, *, mode: str, threshold: float,
    warmup: int = 0, merge_gap: int = 0, min_separation: int = 0,
) -> list[int]:
    """peak_prominence（含 NMS）/ first_crossing / alarm_reset / window_boundary。"""

def match_events(
    predicted: Sequence[int], truth: Sequence[int], *, tolerance: int,
) -> dict[str, int]:
    """margin 匹配（每真值至多一次）：返回 tp/fp/fn/n_pred/n_true 与 delay 列表。"""

# E-4：退化诊断（后续 T1 实施）
def evaluation_quality_diagnostics(
    results: Mapping[str, Any],
    report_inputs: Mapping[str, Any],
    *,
    declared_scenario: Mapping[str, Any] | None,
) -> list[EvaluationDiagnostic]:
    """返回 E-4 诊断码（no_predictions/degenerate_scores/threshold_unused/
    calibration_contains_changepoint/all_conditions_identical/...）。"""
```

- 所有接口都是**纯函数或局部副作用**（写 `evaluation_report.json`），不新增线程/进程常驻、不新增第三方依赖。
- 每个接口都有独立回退：删函数 + 调用点恢复旧路径（旧 `evaluate_detection` 行为原样保留）。

## 5. 替代方案与拒绝理由

| 方案 | 描述 | 拒绝理由 | 代价 |
|---|---|---|---|
| 保留统一阈值，只把 `median+2σ` 换成 95% 分位 | 一行公式替换 | 对 CUSUM 单调累计、EWMA 平滑、窗口平台、污染校准与非平稳（B 族）仍失效；无 ARL 语义（RESEARCH §3.2.4） | 改动很小但根因未除，现场 8 个 monitor 仍会退化 |
| 直接引入 `ruptures` / `alibi-detect` / `shewhartr` | 用成熟库评估/校准/查表 | 不在依赖清单，违反零新增第三方依赖；生成实验离线 probe 不能假定可安装；仍缺 ARC 侧声明-评测对账 | 新依赖 + 打包/离线成本，且不解决声明缺失 |
| 只做事后人工检查 `results.json` | 人工发现全零再重跑 | 不可机械核验/不可审计；现场已出现 gate 全 pass 但指标全零 | 0 改动，同类退化仍静默通过 |
| 新声明缺失立即 fail-close | 在 Stage 10 对缺失 `evaluation_scenario` 判 fail | 现场 `architecture_spec.json` 连 `identifiability` 块都未产出（`undeclared`）；立即 fail 会把每条 run 停在 Stage 10（重演 P-348 教训） | 生成侧遵循率不足时整批 run 阻塞 |
| 只在 prompt 加约束，不做校验/报告 | 要求模型「按场景选阈值」 | 不可机械核验；模型可能继续写死 `median+2σ` 与死配置；现场已证明无校验时会退化 | 0 代码，复发概率不变 |
| 按场景族各建独立声明文件/门禁 | 六族各一套平行 schema 与门 | 与 B-42「扩展既有蓝图/声明块、不建并行文件」原则冲突；维护面大 | 结构重复、迁移与旧 run 兼容成本高 |

## 6. 不变式（Invariants）

1. **声明先行**：任何告警阈值/事件指标必须能追溯到 `evaluation_scenario` 与 `threshold_policy`（含 `calibration_source`）；无声明不得声称为 `calibrated`。
2. **标定-评估不变量**：I-1..I-8（§3.3）在 A 族强制；B 族必须显式声明 `contaminated|none` 并走诚实出口；任何场景不得使用 evaluation 段/未来信息定阈值。
3. **结论位只由校验器计算**：`disjoint`、`contains_declared_changepoint`、`n_true`/`n_pred`、诊断码均为 D 级；LLM 不得写结论字段（对齐 B-42 X 级）。
4. **fail-closed 边界**：`evaluation_scenario_undeclared` ⇒ warn + 退化诊断；有声明且违反 E-1 码 ⇒ fail；不改既有 U-1..U-5 十码语义。
5. **退化必须显形**：`evaluation_report.json` 始终产出；全零/无预测/常量分数/死配置/标定污染/重复 helper 等必须有诊断码，不得静默以 `0.0` 指标通过。
6. **零新增依赖 & 不改门禁（本批）**：只用 stdlib + 既有包 + numpy 公式/查表；不新增/弱化 pre-commit/CI 门禁判据；不引入 LLM-as-judge。
7. **向后兼容**：旧 run/旧 `architecture_spec.json` 无 `evaluation_scenario` 时按 `undeclared` 处理，不追溯判红；新增字段可选。

## 7. 与既有约束对账及实施顺序

| 既有约束 | 对账结论 |
|---|---|
| 零新增第三方依赖（[pyproject.toml](../../pyproject.toml)） | 满足：只用 stdlib/numpy + 既有校验骨架；`ruptures`/`alibi-detect`/`shewhartr` 只作文档参考（RESEARCH §2.5） |
| 不改 U-1..U-5 / P-373..P-377 语义 | 满足：本设计新增 `evaluation_scenario` 可选子块与 E-1 码族，不修改 B-42 十码与 `undeclared` warn 边界，不改截断防护/G-1/G-2 |
| 不新增/弱化门禁 | 满足：本批零代码；后续实施先以 `evaluation_report.json` + warn 诊断落地，不新增门禁序号；fail 级别按 D-2 裁决另走 T1 |
| 可回退 | 满足：每个单元有独立回退点（§3），接口纯函数/追加字段/追加文件 |
| 机械可核验 | 满足：E-1 码族、E-2 计数、E-3 I-1..I-8、E-4 诊断码均可写回归测试（正例/反例 + 读数字段） |
| B-42 声明产出方三级 D/L/X | 满足：E-1 字段按 D/L/X 分级，D 级由真值/代码派生，X 级不设字段 |

**建议实施顺序（后续 T1 批）**：

1. **P-A（E-1 + E-3）**：`evaluation_scenario` schema 解析 + E-1 码族 + `derive_calibration_purity`（含「校准含变点」检测）+ 单测（现场 `cal_mask=[0..152]`/cp128 正例、纯净负例、缺声明 warn、E 族 alarm 反例）
2. **P-B（E-2 + E-5）**：A/C/E 三族模板纯函数（阈值推导/事件提取/margin 匹配）+ 生成提示增补（`evaluation_scenario` 与单点 helper 要求）+ 模板 fixture 测试；B/D/F 给声明与降级出口
3. **P-C（E-4）**：`evaluation_report.json` 产出 + 退化诊断码（先 observe/warn）+ Stage 10 评测后接线 + 回归测试（现场形态：全零/无预测/死配置/重复 helper/标定污染均应出码）

## 8. 未决项与回退

### 8.1 未决项（四元块）

- **D-1 E-1 声明缺失的强制级别与接线位置**
  - **判据**：实施批统计真实 run 中 `evaluation_scenario` 产出率；若 ≥2 个连续现场 run 仍 `undeclared`，先修生成侧（prompt/校验重写/蓝图落盘链路）再考虑 fail-close；产出稳定后对有声明且违反的已知项判 fail
  - **触发条件**：后续 T1 实施批部署后的前 2 次 Stage 10 现场 run 或 ≥3 次模拟 run
  - **当前倾向**：沿用 B-42 边界——缺失 ⇒ warn + 退化诊断报告；有声明且违反 ⇒ fail；本批不预设新硬门
  - **证据等级**：E1（现场 `identifiability_undeclared`）+ E2（设计推断）

- **D-2 E-4 退化 guard 的判据阈值与阶段化策略**
  - **判据**：观察期（warn）收集各场景族正常 run 的 `n_pred`/唯一分数数/效果量分布，确认不误伤稀疏事件场景后再固定 fail 线；若任一正常 run 被判 fail（误伤率 > 5%），阈值回退为 warn
  - **触发条件**：实施批回归测试 + 首次现场 run 的 `evaluation_report.json` 读数
  - **当前倾向**：先只报告 + warn 的诊断码表（§3.4）：`evaluation_no_predictions`、`evaluation_degenerate_scores`、`evaluation_threshold_unused`、`evaluation_calibration_contains_changepoint`、`evaluation_duplicate_helper` 等；fail 线留待观察后裁决
  - **证据等级**：E1（现场全零读数）+ E2（阈值推断）

- **D-3 E-2 六族模板的覆盖面与外部库复用边界**
  - **判据**：实施批中至少覆盖现场 8 个 monitor 的 3 族（A/C/E）模板可跑通并给出非退化指标；B/D/F 至少能正确声明与拒绝不适用模板；若生成侧遵循率 < 50%，缩小模板范围或改为分阶段提示
  - **触发条件**：实施批 prompt 生成 + 回归测试（≥3 个场景族 fixture）
  - **当前倾向**：A/C/E 先落地模板；D/F 给阈值来源声明（`literature`/`constant_justified`）与 ROC/CI 口径；B 给显式 `calibration_condition` 降级出口；不引入 `ruptures`/`shewhartr` 依赖，公式/表内联 numpy
  - **证据等级**：E2（设计推断）+ 外部摘要级

- **D-4 E-3 calibration_split 与真值变点的绑定方式**
  - **判据**：实施批对含真值变点的数据验证 validator 能从 `ground_truth`/`changepoints` 自动算出「calibration 是否含变点」（D 级计算，不由 LLM 填）；若真值缺失（真实数据/无标签），B 族声明路径能正确产出而非误判
  - **触发条件**：实施批契约校验单测（正例含污染、负例纯净）+ 真值缺失场景用例
  - **当前倾向**：`calibration_split` 实际区间与 `contains_declared_changepoint`、`disjoint` 结论位由校验器计算（D 级）；LLM 只填声明意图（L 级）与 `justification_ref`；真值缺失时要求 `calibration_condition=none`（B 族）并禁用纯校准告警指标
  - **证据等级**：E1（现场 `cal_mask` 污染复算）+ E2（设计推断）

### 8.2 回退确认

- 本批（P-378）零代码、零门禁改动：删除 `spec/arc-eval-scenario-guardrails/` 两个文档与 PROGRESS P-378 行即可完全回退。
- 后续实施批的每个单元回退点见 §3；E-1/E-2/E-3/E-4/E-5 均可独立关闭/回退。

## 9. P-380 实施记录（E-1 / E-3）

> **实施批**：P-380（T1，`feat/p380-eval-scenario-contract`）。本批只实施 §3.1 E-1 与 §3.3 E-3；E-2/E-4/E-5 未实施，D-1..D-4 仍开放。

### 9.1 落地内容

| # | 内容 | 位置 |
|---|---|---|
| 1 | 新增 7 条 E-1 码与 `EVALUATION_SCENARIO_CODES`（刻意独立于 B-42 十码 `CODES`，不改 20 例语料对账） | [identifiability.py](../../researchclaw/pipeline/identifiability.py) |
| 2 | `EvaluationScenario` / `EvaluationIssue` / `parse_evaluation_scenario` / `evaluation_scenario_warning` / `evaluate_evaluation_scenario` | 同上 |
| 3 | `evaluation_scenario_issues`：family/条件/方法组合矛盾、threshold source（`calibrated`/`literature`/`constant_justified` + `justification_ref`）、split 闭区间相交、A 族/`pure_prechange` 校准含变点、event extraction 矛盾（累计/单调 + `peak_prominence`、`onset` + `peak_prominence`、未知 mode）、E 族 alarm 机制 | 同上 |
| 4 | `derive_calibration_purity`：闭区间闭端点语义（`cal[1] >= first_cp` 判含变点；`cal`/`eval` 闭区间交叠判相近）；无真值时 `first_cp=None`、无 `evaluation_range` 时 `disjoint=None` 不冒充结论 | 同上 |
| 5 | 集成：`identifiability_issues` / `evaluate_blueprint` 接受可选 `changepoints` / `evaluation_range`；旧 identifiability 块缺 `evaluation_scenario` 仅在 `warnings` 记 `evaluation_scenario_undeclared`（不改 pass/fail）；有声明违反 ⇒ fail；`write_identifiability_report` 仅在存在 warnings 时追加 `warnings`/`warning_codes`（旧 7 键契约不变） | 同上 |
| 6 | 新增 `tests/test_p380_eval_scenario_contract.py` **21 例** | [test_p380_eval_scenario_contract.py](../../tests/test_p380_eval_scenario_contract.py) |

### 9.2 偏差与边界

- **偏差 V-1**：E-1 码族用独立常量 `EVALUATION_SCENARIO_CODES`，不并入既有 `CODES`；避免改动 B-42 十码/20 例语料 vocabulary 对账（`identifiability_corpus_check.py` 仍 `codes=10/10`）。
- **偏差 V-2**：`derive_calibration_purity` 增加可选 `evaluation_range` 参数；缺省时 `disjoint=None`（不可判）而非布尔假结论；§4 接口签名已同步。
- **偏差 V-3**：`evaluate_blueprint` 结果新增 `warnings`；`write_identifiability_report` 仅在 warnings 非空时追加 `warnings`/`warning_codes`，既有缺块路径的 7 键报告结构保持原样。
- **偏差 V-4**：family/方法/条件只做「明确矛盾」最小矩阵校验；E 族阈值来源可选（仅当 method=`literature` 或显式给 source 时校验），B 族 policy 可缺省（诚实出口）。
- **未实施**：E-2 按族模板、E-4 退化报告、E-5 生成提示/Stage 10 完整接线（当前 U-3 调用 `evaluate_blueprint` 未传 `changepoints`/`evaluation_range`，故"校准含变点"判据留给 P-B/E-5 从数据层传入后生效）。

## 10. P-381 实施记录（E-2 / E-5）

> **实施批**：P-381（T1，`feat/p381-eval-scenario-templates`）。本批实施 §3.2 E-2 按场景族模板与 §3.5 E-5 生成提示/数据层接线；E-4（`evaluation_report.json` 与退化诊断码）留 P-C；D-1..D-4 仍开放（P-381 为 D-1/D-3/D-4 提供接线与读数入口）。

### 10.1 落地内容

| # | 内容 | 位置 |
|---|---|---|
| 1 | 新增 `derive_threshold`：A 校准分位/最大+margin、B 需显式基线分数否则 ValueError（诚实出口）、C EWMA 渐近限 `L·σ·sqrt(λ/(2-λ))` / CUSUM `h·σ`（`h` 缺省按 ARL0 查表，EWMA λ-L 表与 CUSUM h-ARL0 表内联；锚点见模块头）、D 验证集 `1-target_fpr` 分位、F 必须数值 `value`+`justification_ref`、E 无告警阈值抛 ValueError；`policy['value']` 为数值时视为锁定值直接返回（F 除外） | [eval_scenario_templates.py](../../researchclaw/pipeline/eval_scenario_templates.py) |
| 2 | 新增 `extract_events`：`peak_prominence`（平台折叠到首点 + 按分数 NMS + `merge_gap` 合并）、`first_crossing`、`alarm_reset`（每次越限段段首）、`window_boundary`（涂抹平台折叠到尾边界）、`none`；比较口径统一严格 `score > threshold`，`warmup` 前不产事件 | 同上 |
| 3 | 新增 `match_events`：`abs(pred - truth) <= tolerance` 贪心一对一（同距取较早预测），返回 `tp/fp/fn/n_pred/n_true/delays/precision/recall/f1`（无预测时 `precision=None`、`recall/f1=0.0`） | 同上 |
| 4 | 审查 R-1：E-1 码族新增 `evaluation_split_malformed`（声明了 split 但区间非合法闭区间时 fail，不再静默跳过 E-3） | [identifiability.py](../../researchclaw/pipeline/identifiability.py) |
| 5 | E-5 数据层：probe 在 `dataset_shape` 步骤记录 `truth`（`changepoints` / `cal_mask` / `test_mask` 闭区间范围）；新增 `dataset_truth(result)` 提取；Stage 10 调用 `evaluate_blueprint` 时传 `changepoints` 与 `evaluation_range=test_mask` 闭区间，使「校准含变点/评估区间相交」运行期生效 | [integration_probe.py](../../researchclaw/pipeline/integration_probe.py)、[_code_generation.py](../../researchclaw/pipeline/stage_impls/_code_generation.py) |
| 6 | E-5 生成提示：`architecture_planning` 第 13 条补 `evaluation_scenario` 子块请求与 YAML 示例；`generate_single_file` 增第 17-19 条（按族模板阈值/禁止全序列 `median+2*std` 与评估段调参、共享 helper 单点定义、输出 `evaluation_report.json`） | [shared.py](../../researchclaw/prompts/shared.py) |
| 7 | 新增 `tests/test_p381_eval_scenario_templates.py` **23 例**（E-2 三函数正反例 + 模板管线 fixture + R-1 + E-5 提示 + probe 真值提取 + Stage 10 端到端接线） | [test_p381_eval_scenario_templates.py](../../tests/test_p381_eval_scenario_templates.py) |

### 10.2 偏差与边界

- **偏差 V-5**：E-1 码族由 7 码扩为 8 码（新增 `evaluation_split_malformed`），仍独立于 B-42 十码 `CODES`；`test_p380` 的码集合断言同步更新为 8 码。
- **偏差 V-6**：`derive_threshold` 的 `cal_scores` 为可选参数（C 族可只用 `policy['sigma']`、F 族无需分数）；D 族复用 `cal_scores` 传验证集分数；E/B 无策略时抛 `ValueError` 作为诚实出口（上层可据此发 `evaluation_not_identifiable`）。
- **偏差 V-7**：`extract_events` 的 `window_boundary` 定义为越限段尾边界（在线窗口检出在窗口结束时报告）；`peak_prominence` 对等值平台折叠到平台首点。
- **偏差 V-8**：`match_events` 返回键在 §4 草案计数与 `delays` 列表之外增加 `precision/recall/f1`（与计数同时出现，满足 §6.5）；`tolerance` 为闭区间含等号。
- **偏差 V-9**：probe 真值只读 `dataset_shape` 步骤的 `truth` 键（缺失按空映射），不改 probe 既有 JSON 契约；`evaluation_range` 由 `test_mask` 的 `[first,last]` 闭区间派生，`test_mask` 缺失时回退到声明值（validator 既有行为）。
- **偏差 V-10**：EWMA/CUSUM ARL 表只内联已核验锚点（Lucas & Saccucci 1990 / shewhartr：λ→L at ARL0≈370；NIST §6.3.2.3.1 + Hawkins & Olwell：k=0.5 双侧 h=4.0→168、4.77→370、5.0→465），其他目标 ARL0 需显式传 `L`/`h`。
- **未实施**：E-4（`evaluation_report.json` 产出、退化诊断码、Stage 10 评测后接线）留 P-C；生成侧真实 run 的 `evaluation_scenario` 产出率（D-1）待 C 站部署 P-381 后观察。

## 11. P-382 实施记录（E-4）与 D-1..D-4 裁决

> **实施批**：P-382（T1，`feat/p382-eval-quality-report`）。本批实施 §3.4 E-4（退化指标与评估质量护栏）并记录 D-1..D-4 的本轮裁决；E-1/E-2/E-3/E-5 已由 P-380/P-381 实施。

### 11.1 落地内容

| # | 内容 | 位置 |
|---|---|---|
| 1 | 新增 `evaluation_report.json` 构建器：`build_evaluation_report`（场景摘要 / split 核验 / 条件计数 / 诊断）、`summarize_results`（容忍 `conditions→cond→seed_N` 等 results.json 形态）、`evaluation_quality_diagnostics`、`write_evaluation_report`、`load_stage_evaluation_report` | [eval_quality.py](../../researchclaw/pipeline/eval_quality.py) |
| 2 | 诊断码 15 个（全部初始 `severity=warn`）：`evaluation_scenario_undeclared`、`evaluation_results_unavailable`、`evaluation_no_predictions`、`evaluation_zero_true_events`、`evaluation_degenerate_scores`、`evaluation_threshold_unused`、`evaluation_calibration_contains_changepoint`、`evaluation_calibration_overlap`、`evaluation_all_conditions_identical`、`evaluation_fallback_delay`、`evaluation_duplicate_helper`、`evaluation_no_negative_control`、`evaluation_no_positive_control`、`evaluation_not_identifiable`、`evaluation_alarm_on_aggregate` | 同上 |
| 3 | 初始判据读数：`evaluation_degenerate_scores` = 唯一值 `<5` 或 `ptp==0`，若提供 `n_timesteps` 则唯一值 `<=` 5% 也计入（现场 512 点 ⇒ frechet/euclid unique=16 触发，tau 39/hier 42 不触发）；`evaluation_no_predictions` = 全部条件 `n_pred==0`；`evaluation_fallback_delay` = `tp==0` 且 `delay==tolerance`；`evaluation_threshold_unused` = `config.py` 中名称含 threshold 的数值键在其余生成代码中从未以 Load 方式引用；`evaluation_duplicate_helper` = 同名顶层函数在 ≥2 个文件且 AST 体不一致 | 同上 |
| 4 | Stage 10 接线：identifiability 门之后、grant 之前调用 `load_stage_evaluation_report`（读 `experiment/results.json` → `results.json` 回退；读生成侧 `experiment/evaluation_report.json` 的 score/threshold 字段；场景来自蓝图 `identifiability.evaluation_scenario`；真值来自 probe `dataset truth`），写 `stage-10/evaluation_report.json` 并加入 artifacts；有诊断时 `logger.warning` 记录码列表 | [_code_generation.py](../../researchclaw/pipeline/stage_impls/_code_generation.py) |
| 5 | 新增 `tests/test_p382_eval_quality_report.py` **6 例**：现场形态 8 条件×3 seeds 触发 7 类诊断（含 `evaluation_threshold_unused` 列出 tau_kl_threshold、`evaluation_duplicate_helper` 指向 build_monitor_inputs、`evaluation_degenerate_scores` 指向 frechet）；干净 A 族零诊断 pass；results 不可用仍落报告；场景未声明/正负控缺失/B 族诚实出口/E 族 alarm 误用；零真值/split 相交/ptp==0；Stage 10 端到端写出 `evaluation_report.json` artifact | [test_p382_eval_quality_report.py](../../tests/test_p382_eval_quality_report.py) |

### 11.2 偏差与边界

- **偏差 V-11（不新增门禁序号）**：按 §3.5「gates 记录 warn 或 report 字段」的 report 字段分支落地——不新增 gate id/registry 条目/顺序号，不改退出类与 metric_scan 语义；诊断状态写 `evaluation_report.json` 的 `status`（有诊断=`warn`、无=`pass`）、`diagnostic_codes` 与 `diagnostics`，并 `logger.warning` 记录。
- **偏差 V-12（退化阈值初值）**：`evaluation_degenerate_scores` 采用 `DEGENERATE_UNIQUE_FLOOR=5` + `DEGENERATE_UNIQUE_RATIO=0.05`（需 `n_timesteps`）；此为 D-2 观察期初值，现场读数后再定 fail 线。
- **偏差 V-13（results 位置与缺口）**：优先读 `experiment/results.json`（probe 运行生成 main.py 的产物），回退 `stage-10/results.json`；两者皆缺仍产出报告并记 `evaluation_results_unavailable`（warn），不阻断阶段。
- **偏差 V-14（新增码）**：`evaluation_results_unavailable` 为原 §3.4 表未列的新码（为落实「始终产出报告、缺口显形」）。
- **偏差 V-15（静态码范围）**：`evaluation_threshold_unused` 只识别名称含 `threshold` 的配置数值键（`cusum_k/cusum_h` 等非 threshold 命名键本轮不扫，避免误伤）。
- **未实施**：C 站现场 run（`evaluation_report.json` 真实读数与 D-1/D-2/D-3 观察触发）；任何 fail 级别提升。

### 11.3 D-1..D-4 裁决记录（P-382）

| 决策项 | 本轮裁决 | 依据 / 证据 | 后续触发与责任 |
|---|---|---|---|
| **D-1** 声明缺失强制级别 | **维持 fail-closed 边界**：缺失 `evaluation_scenario` ⇒ warn（E-1 `evaluation_scenario_undeclared` + E-4 报告 `scenario.declared=false` 与 `evaluation_scenario_undeclared` 诊断）；有声明且违反 ⇒ fail；不新增硬门 | P-380 E-1 边界未变；P-381 已补生成提示（第 13 条）与 probe 真值接线；P-382 提供 `scenario.declared`/`diagnostic_codes` 产出率读数入口 | C 站部署 P-381/P-382 后前 2 次 Stage 10 现场 run 或 ≥3 次模拟 run 读取 `evaluation_report.json` 的 `scenario.declared`；若连续 2 次仍 `undeclared`，先修生成侧落盘链路再议 fail-close |
| **D-2** 退化 guard 阈值与阶段化 | **观察期（warn）落地**：15 个诊断码全部 `severity=warn`、`report.status=warn`；初值 `DEGENERATE_UNIQUE_FLOOR=5`、`DEGENERATE_UNIQUE_RATIO=0.05`、`n_pred==0` 全条件、`delay==tolerance` 且 `tp==0`、唯一值/ptp 判据；不把任何诊断升级为 fail | P-382 测试覆盖现场形态与干净形态（干净 A 族 0 诊断）；DESIGN §3.4 表初值 | 首次 C 站现场 run 的 `evaluation_report.json` 读数 + 回归误伤率 ≤5%；若正常 run 被误判 >5% 回退阈值；fail 线另开 T1 |
| **D-3** 六族覆盖面与外部库边界 | **确认 A/C/D/F 模板 + E 族拒绝 + B 族诚实出口已落地**（P-381）；事件提取 5 模式 + margin 匹配；零新增第三方依赖，ARL 表只内联 Lucas&Saccucci/shewhartr、NIST/Hawkins&Olwell 已核验锚点；D-3 判据中「A/C/E 三族可跑通」由 P-381 测试与 P-382 现场形态 fixture 承担 | P-381 23 例 + P-382 现场形态 8 条件报告；P-378 RESEARCH §2.5 零依赖约束 | C 站现场 run 观察生成侧 `evaluation_scenario` 遵循率；若 <50%，按 D-3 缩小模板范围或改分阶段提示 |
| **D-4** calibration_split 与真值变点绑定 | **确认 D 级派生已落地**：`derive_calibration_purity` 用 probe 真值 `changepoints` 与 `test_mask` 闭区间计算 `contains_declared_changepoint`/`disjoint`；LLM 只填 L 级意图；A 族含变点 ⇒ fail；真值缺失不误判（`first_cp=None`、contains=False、报告 `truth_available=false`）；B 族声明出口保留 | P-380 契约测试 21 例 + P-381 端到端（probe truth → Stage 10 fail）+ P-382 报告 `split` 字段（含 `truth_available`） | 真值缺失（无标签/真实数据）时以 B 族声明走 `evaluation_not_identifiable`；无需额外批次 |

### 11.4 P-383 微批（复核 R-1 修复）

> **实施批**：P-383（T1，`feat/p383-eval-not-identifiable-scope`，叠在 P-382 分支）。修复复核 R-1：`evaluation_not_identifiable` 的触发条件由 `family == "B" or condition in {"contaminated", "none"}` 收窄为 `family == "B"`——§3.4 定义该码为「B 族诚实出口」；E-1 最小矩阵允许的 E+`none` 与 C+`none` 不再误报（复核补充：仅排除 E 仍会误报 C）。

| # | 内容 | 位置 |
|---|---|---|
| 1 | `evaluation_quality_diagnostics` 的 `evaluation_not_identifiable` 触发收窄为 `family == "B"`（A/D/F 的 condition 组合由 E-1 拒绝；C/E 的 `none` 属合法声明） | [eval_quality.py](../../researchclaw/pipeline/eval_quality.py) |
| 2 | 新增 `tests/test_p383_eval_not_identifiable_scope.py` **4 例**：E+none 不报、C+none 不报、B+contaminated/none 仍报、A+pure_prechange 不报 | [test_p383_eval_not_identifiable_scope.py](../../tests/test_p383_eval_not_identifiable_scope.py) |

- **偏差 V-16**：`evaluation_not_identifiable` 不再由 `calibration_condition in {"contaminated", "none"}` 单独触发；诚实出口由 `family == "B"` 表达（与 §3.4 表格与 P-380 E-1 矩阵一致）。
- **TDD**：红 **2 failed, 2 passed**（0.97 s；E+none 出 `{evaluation_alarm_on_aggregate, evaluation_not_identifiable}`、C+none 出 `{evaluation_not_identifiable}`）→ 绿 **4 passed**（1.05 s）；回归 A 11 文件 **175 passed**（23.55 s）/ B 8 文件 **82 passed**（2.47 s）；语料 `codes=10/10`。
- **回退**：恢复 `if family == "B" or condition in {"contaminated", "none"}:` 条件并删除测试文件。

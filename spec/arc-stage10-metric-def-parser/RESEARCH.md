---
id: arc-stage10-metric-def-parser-RESEARCH
type: design
version: 1.1
status: verified
date: 2026-12-15
depends: [arc-stage10-last-good-entrypoint, arc-stage10-metric-contract-upstream]
upstream: arc-master-roadmap
---

# 调研：`METRIC_DEF` 解析器截断多词指标名（P-343）

> **批次**：P-343（T1：运行时缺陷修复；Step 1-2 先行落档）。
> **现场**：B 站 `g7-baseline-p342`（P-342 部署复测，2026-12-09 20:31 启动）。
> **结论**：不是模型不复制指标名，而是解析器只取第一个空格前的 token。

## 1. 触发

P-342 复测中，入口修复连续 8+ 次以同一原因被拒：

```
METRIC_DEF names 'Change-point' but the blueprint metric is
'Change-point detection F1 score' (expected_literal='Change-point detection F1 score')
```

`metric_source.json` 三个来源一致为全名：

```json
{"metric":"Change-point detection F1 score","source":"blueprint",
 "plan_metric":"Change-point detection F1 score",
 "blueprint_metric":"Change-point detection F1 score"}
```

## 2. 证据（E1）

### E-1 本地复算

```python
from researchclaw.pipeline.codegen_evidence import entrypoint_metric_name
code = 'print("METRIC_DEF: Change-point detection F1 score | direction=higher")'
entrypoint_metric_name(code)   # -> 'Change-point'
```

`normalize_metric('Change-point') = 'change_point'`
≠ `normalize_metric('Change-point detection F1 score') = 'change_point_detection_f1_score'`。

### E-2 缺陷位置

[codegen_evidence.py L48](../../researchclaw/pipeline/codegen_evidence.py#L48)：

```python
_METRIC_DEF_RE = re.compile(r"METRIC_DEF:\s*([^\s|;]+)")
```

`[^\s|;]+` 在第一个空格处停止，**任何多词指标名都会被截断**。
`entrypoint_metric_name`（L980）与 `_metric_from_text`（L975）均使用该正则。

### E-3 真实产物反证

B 站 `stage-10/entrypoint_last_good.py` 第 171 行：

```python
print("METRIC_DEF: Change-point detection F1 score")
```

即：模型/合成模板打印的是**全名**；被拒是解析器误判。

### E-4 合成 driver 也被拒

22:49 日志：

```
using auto-generated entrypoint driver over existing modules
entrypoint candidate rejected before write (main.py: METRIC_DEF names 'Change-point' ...)
```

合成模板由 `metric` 变量直接插值（全名），唯一能产生 `'Change-point'` 的环节就是解析器。

### E-5 历史同型

p340 的 6 次入口拒绝（21:33–13:12 区间）同一文案；P-341 R-4 当时归因为
「模型缩写 + 缺少规范名映射」，实为同一解析器缺陷。p340 与 p342 两轮入口修复
空转时间合计约 2 小时。

## 3. 影响面

| 路径 | 影响 |
|---|---|
| `_entrypoint_contract_issues`（写前校验） | 多词 metric 的正确入口被拒，修复循环空转 |
| `entrypoint_metric_name` / `_metric_from_text` | 同上；`canonical_metric_lines` 注入无法被验证 |
| evidence / 对齐路径（复用同一解析） | Stage 10 之后的 metric 名称比对可能同型误判 |
| `entrypoint_checkpoint.save/load` | 只查 guard/存在性，不查名称（P-342 ADD F-4 已登记，待补） |

## 4. 修复方案

| 级别 | 方案 | 代价 / 风险 |
|---|---|---|
| **P0** | 正则改为 `r"METRIC_DEF:\s*([^|\n;]+)"`，结果 `.strip().rstrip(".,;:'\"")` | 一行；需补 3 个单测（多词、`|` 截断、标点） |
| P1 | 身份校验优先读结构化 `METRICS_JSON.metric`，`METRIC_DEF` 只做存在性 | 与 OpenAI Structured Outputs 一致；需兼容旧产物缺失 JSON 的回退 |
| P1 | `checkpoint.save/load` 改用 `entrypoint_contract_issues(text, metric)` | 小改；避免恢复 metric 错误入口 |
| P2 | alignment regen 不重写 `main.py`，或优先复用 last-good | 降低晚期抖动（Coherence Collapse 同型） |

**不建议**：放宽为前缀/模糊匹配（会同时改 evidence 真值源），或只加提示词
（解析器仍会误判）。

## 5. 重跑分析（回答「从哪个阶段、能否从回退点」）

- **阶段**：本 run 只执行 `CODE_GENERATION`（`--from-stage/--to-stage` 均为此阶段），
  上游 1–9 阶段产物来自 `~/arc-runs/g7-baseline` 副本，无需重跑。修复后仍从 Stage 10 重跑。
- **可复用资产**：
  - `stage-10/architecture_spec.{json,yaml}`（20:55 蓝图）；
  - `stage-10/steps.jsonl`（7 条 `generate_file` + 1 条 blueprint）；
  - `stage-10/agent_runs/attempt_001`（生成后快照）；
  - `stage-10/entrypoint_last_good.py`（10723 B，第 171 行打印全名）。
- **能否跳过 Phase 1**：不能。`_phase1_blueprint`（code_agent.py L698）没有
  「复用已落盘蓝图」分支，必然重新调用 LLM（本机实测约 31 分钟）。
- **能否用 journal 跳过生成**：理论可以（`resume_from_journal` 默认 true），但
  Phase 1 重新生成蓝图会改变 `generate_file` 的 `inputs_digest`，模块缓存全部 miss；
  且当前 `experiment/` 有 4 个文件被 regen 写成 22 B，digest 也不匹配。
- **结论**：没有受支持的「中途回退点」可跳过 Phase 1；端到端验证必须完整重跑
  Stage 10（预计 1.5–2 h，入口不再空转）。

### 5.1 建议的两级验证

| 级别 | 内容 | 耗时 | 状态 |
|---|---|---|---|
| **Tier 1（先做）** | 热修部署后，在 B 站直接用 `entrypoint_last_good.py` 跑 `entrypoint_contract_issues(..., 全名)`（应 `[]`），再跑 `_ensure_entrypoint(llm=None)`（应原样返回）；这是确定性验证，不消耗 LLM | 1–2 分钟 | ✅ 已通过 |
| **Tier 2** | 完整 Stage 10 重跑 `g7-baseline-p343`，确认端到端通过入口与 evidence | 1.5–2 h | ✅ 已通过（2026-12-15，C 站；见 §8） |

## 6. 外部参考

| ID | 来源 | 与本缺陷关系 |
|---|---|---|
| S-1 | IFEval, arXiv:2311.07911 | 可验证指令要求「验证器本身正确」；验证器误判会把合规输出判错 |
| S-2 | *Verbatim Data Transcription Failures in LLM Code Generation*, arXiv:2601.03640 | 精确字符串复制是模型弱项；但本轮复制正确，错在解析 |
| S-3 | *The Account Number Your LLM Could Not Actually Copy*（社区，2026-05） | 标识符复制失败常见；应结构化校验而非自由文本正则 |
| S-4 | OpenAI Structured Outputs 文档（`strict:true` + JSON Schema） | 身份字段应用 schema 约束，减少自由文本解析 |
| S-5 | Lost in the Middle, arXiv:2307.03172 | 长上下文位置效应；指标块应靠近输出指令（辅助项，非主因） |
| S-6 | Coherence Collapse, arXiv:2603.24631 | 晚期 regen 覆盖正确 `main.py` 的同型风险（P-342 已部分缓解） |

## 7. 未决项（四元块）

- **U-1 结构化身份源**
  - **判据**：`METRICS_JSON.metric` 可解析率 ≥99%，且与 `METRIC_DEF` 一致率可测
  - **触发条件**：P1 实施前
  - **当前倾向**：优先 JSON，`METRIC_DEF` 保留存在性检查与回退
  - **证据等级**：E1
- **U-2 快照 metric 校验**
  - **判据**：save/load 对 metric 错误入口返回 `None`
  - **触发条件**：P1 实施时
  - **当前倾向**：改用 `entrypoint_contract_issues(text, metric)`
  - **证据等级**：E1

## 8. 立项验收

| ID | 判据 |
|---|---|
| R-1 | E-1..E-5 均有可重放读数（本地脚本 + B 站文件/日志行） |
| R-2 | 修复前后对同一真实产物可对比（Tier 1） |
| R-3 | P0 正则修复有 3 个边界单测 |
| R-4 | 不改变 evidence 真值源；`METRIC_DEF` 存在性语义保留 |
| R-5 | 重跑阶段与「无中途回退点」的结论有代码锚点（L698、L1715） |

## 9. 实施与验证记录（2026-12-09）

**P0 修复**（[codegen_evidence.py L48](../../researchclaw/pipeline/codegen_evidence.py#L48)）：

```python
_METRIC_DEF_RE = re.compile(r"METRIC_DEF:\s*([^|\n;]+)")
# 动态表达式（"METRIC_DEF:" + metric_name）→ 视为不可解析
```

新增 `tests/test_p343_metric_def_parser.py` 6 例：多词全名、`|` 截断、尾标点、
单 token、动态表达式不可解析、全名入口契约通过；同步修正
`test_p328_...::test_new_contract_issues_only_reports_introduced_mismatch`
对「截断后短名」的旧断言。

| 验证 | 读数 |
|---|---|
| 本地 P-3xx | **282 passed**（含 P-343 6 例与 P-328 修正） |
| B 站部署 | 备份 `AutoResearchClaw-main.bak-p343-20261209-231305`；`PARSER 'Change-point detection F1 score'` |
| **Tier 1**（真实快照 `entrypoint_last_good.py`） | `PARSED='Change-point detection F1 score'`、`ISSUES=[]`、`_ensure_entrypoint` 原样返回、`TIER1_OK` |
| Tier 2（端到端重跑） | ✅ **已通过**（2026-12-15，C 站，第三次尝试；见 §8） |

**停机记录**：`g7-baseline-p342` 于 2026-12-09 23:1x 停止（tmux `p342-stage10` 会话已关闭），
run 目录与 stage-10 现场完整保留。

## 8. Tier 2 验证记录（2026-12-15，C 站）

**现场**：C 站（`seaviv`）run `~/arc-runs/g7-baseline-p343`；模型 `halogen-qwen3.8-flash-next`（halogen 0.20.7，`127.0.0.1:8080`）；源码 `~/arc-p348-src`。

**实验性偏离**（仅部署机，未改仓库）：

| 项 | 值 | 原因 |
|---|---|---|
| `thinking_core_max_tokens` | 2048 → **4096** | 前两次尝试的 monitor 生成质量不足 |
| `PROBE_REPAIR_ROUNDS` | 3 → **5**（部署源码改动） | 前次 attempt 在 3 轮用尽后仍剩一个恒值 monitor |
| pylint | **4.1.5**（与 B 站同版） | 原 C 站缺 pylint，静态门禁被降级 |
| `code_version` | `0.5.0+ae30a689`（manifest 已对齐，`patched_for` 留痕） | `_code_generation.py` 字节变化 |

**三次尝试**：

| 尝试 | 耗时 | 结果 |
|---|---|---|
| 1 | 1769.1 s | `evaluate.py` 空抽取（模型输出无代码）——与目标缺陷无关 |
| 2 | 5678.9 s | 集成 probe 失败：两个 monitor `score()` 恒值（std=0）——与目标缺陷无关 |
| 3 | **3746.2 s** | **PASS** |

**第三次读数**：

| 项 | 值 |
|---|---|
| verdict | `status=done` / `verdict=pass` / `exit_class=ok` / `decision=proceed` |
| gates | **6/6 pass**：alignment、metric_scan、smoke、probe、entrypoint、evidence |
| 入口证据 | `entrypoint_last_good.py` L112 `METRIC_DEF: Change-point detection F1 score`（全名未被截断）；entrypoint gate pass |
| probe | 日志无 `monitor_constant` 记录 |
| 静态门禁 | `static gate found 28 issue(s) in 1 file(s)`（pylint 实际执行） |
| 资源 | tokens 47,878,352；attempts 29；repair rounds 18 |

**经验机制生效核对**：同 run overlay 1,360 字符（首条为上一次 monitor 恒值教训）；跨 run 召回 stage 10 命中 3 条（先播种 B 站 72 条历史 lesson 到 `~/arc-runs/.researchclaw/memory`）。

**结论**：`METRIC_DEF` 多词指标名解析缺陷在真实端到端重跑中**未复现**，入口契约按全名通过；Tier 2 闭环。证据保留：`p343-tier2-retry2.log/stdout`、`stage-10.bak-tier2-attempt1/2`、`deploy_manifest.bak-attempt3-pre.json`。

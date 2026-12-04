---
id: arc-gate-fail-closed-RESEARCH
type: design
version: 1.1
status: in-review
date: 2026-12-04
depends: [arc-paper-version-lineage-roadmap-IMPLEMENTATION]
upstream: arc-paper-version-lineage-roadmap-IMPLEMENTATION
---

# 调研：门禁 fail-open 缺口与 P-278 登记

## 1. 背景

P-272..P-277 登记后，对 Stage 9→20→22→23 的实际执行路径做了复核。结论：
门禁能力大多已实现，但存在 `fail-open` 路径——缺少输入、零声明或修复动作会把
“应拦截”变成“静默通过/清洗后放行”。P-278 登记后已按本文件与 DESIGN 实施。

## 2. 现状证据

| 事实 | 证据 |
|---|---|
| Stage 9 提取 claim 失败只 warning，阶段继续 | [_experiment_design.py](../../researchclaw/pipeline/stage_impls/_experiment_design.py#L653-L661) |
| `load_claims` 找不到 `claims.jsonl` 时返回空列表 | [stage_hooks.py](../../researchclaw/evidence/stage_hooks.py#L82-L104) |
| Stage 20 对 0 条 claim 判 `pass` | [stage_hooks.py](../../researchclaw/evidence/stage_hooks.py#L141-L195) |
| Stage 23 无决策时 trace `ok=True`、consistency `consistent=True` | [claim_spine.py](../../researchclaw/evidence/claim_spine.py#L440-L455) |
| Stage 23 幻觉引用只删除/标注，阶段仍 DONE | [_review_publish.py](../../researchclaw/pipeline/stage_impls/_review_publish.py#L3058-L3215) |
| Stage 22 REJECT 将未验证数字替换为 `---` 后继续导出 | [_review_publish.py](../../researchclaw/pipeline/stage_impls/_review_publish.py#L2304-L2400) |
| Stage 14 种子不足/零方差仅 warning | [_analysis.py](../../researchclaw/pipeline/stage_impls/_analysis.py#L435-L540) |

## 3. 缺口

1. **声明门禁空集通过**：Stage 9 失败或 `claims.jsonl` 缺失时，Stage 20/23 把
   “无声明”当作“无违规”，整条 claim 契约失效。
2. **引用门禁语义不一致**：Stage 22/23 的 K5 未解析会阻断，但幻觉引用只做删除，
   与本仓“幻觉引用必须阻断”的注释意图冲突。
3. **反造假门禁只清洗不阻断**：Stage 22 verifier 判 REJECT 后仍导出，读者看到的是
   被替换为 `---` 的结果表，而不是明确失败。
4. **统计有效性无门禁**：Stage 14 的 `SEED_INSUFFICIENCY`、`ZERO VARIANCE` 等信号
   不进入 Stage 15/20 的硬判定。

## 4. 登记范围

| 批次 | 主题 | 优先级 |
|---|---|---|
| P-278 | 门禁 fail-closed 加固 | P1 |

## 5. 非目标

- 登记阶段不改 Stage 9/14/20/22/23；实施批按 DESIGN/IMPLEMENTATION 落地。
- 不改变 P-275 的“正文级约束只警告”边界；不改变 P-277 的“审计只读”边界。
- 不引入新依赖，不改变历史 run 的已有产物。

## 6. 验收（登记批）

| ID | 判据 |
|---|---|
| A-1 | P-278 在 PROGRESS 登记为 `planned` |
| A-2 | 四份文档齐全，明确未实施 |
| A-3 | 5/5 session 与 digest 绑定 |
| A-4 | 登记批门禁全绿 |
| A-5 | 实施批验收见 CHECKLIST §2（9 tests passed） |

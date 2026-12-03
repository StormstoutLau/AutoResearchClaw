---
id: arc-stage10-signature-contract-CHECKLIST
type: design
version: 1.0
status: accepted
date: 2026-12-04
depends: [arc-stage10-signature-contract-IMPLEMENTATION]
upstream: arc-stage10-signature-contract-IMPLEMENTATION
---

# 检查表：Stage 10 入口签名契约（P-279）

## 1. 登记核验

| ID | 检查项 | 判据 | 结果 |
|---|---|---|---|
| C-1 | P-279 登记 | PROGRESS 行存在，链接本 spec | ✅ |
| C-2 | 四文档齐全 | RESEARCH/DESIGN/IMPLEMENTATION/CHECKLIST 均存在 | ✅ |
| C-3 | session | 5/5，finalize digest 绑定四文档 | ✅ |

## 2. 实施验收

| 决策 | 验收要点 | 结果 |
|---|---|---|
| D-279-1 | 签名字符串解析覆盖默认值、箭头、单参形态 | ✅ |
| D-279-2 | 4 参 `train_model` 被判漂移；`(cfg, ds)` 与默认值/varargs 通过 | ✅ |
| D-279-3 | `main.py` 3 参调用被判红；2 参/关键字调用通过 | ✅ |
| D-279-4 | 已声明但签名错误的 train 入口被归一化为 `(config, dataset)` | ✅ |
| D-279-5 | probe 错误包含实际签名与契约签名 | ✅ |
| D-279-6 | 定向 15 + probe 36 + 相关 88 + 宽回归 86 + code_agent 28 passed | ✅ |
| 真实产物复验 | b19 `architecture_spec.json` + `models.py` + `main.py` → 2 条命中（签名漂移 + 调用点 3 参） | ✅ |

## 3. 门禁（实施批）

| 门禁 | 结果 |
|---|---|
| 定向测试 | 15 + 36 + 88 + 86 + 28 passed |
| Stage 10 回归 | 86 passed（alignment/gates/truncation/universal/probe） |
| dc_validator | 通过（5 文件，0 违规） |
| step-gate | 5/5 通过 |
| verify-anchor | 6 真实 / 0 硬性 / 0 软性 |
| backflow-audit | 0 待回写 |
| step_enforce | 通过（batch P-272..P-279，digest_bound=8） |
| console_gen | 一致（`--check`） |
| repo_stats | 一致（`--check`） |
| pre-commit | 全绿 |

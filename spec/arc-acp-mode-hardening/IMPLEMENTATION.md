---
id: arc-acp-mode-hardening-IMPLEMENTATION
type: design
version: 1.0
status: verified
date: 2026-12-05
depends: [arc-acp-mode-hardening-DESIGN]
upstream: arc-acp-mode-hardening-DESIGN
---

# 实施：ACP 模式专项（P-295）

## 1. 本批性质

**登记批，零代码改动。** 本批只把 ACP 架构事实、风险缺口与实施拆解落档，后续按 D-295-1..5 分批实施。

## 2. 交付

| 文件 | 内容 |
|---|---|
| `spec/arc-acp-mode-hardening/RESEARCH.md` | 七条架构事实 + 五个风险缺口（含代码锚点） |
| `spec/arc-acp-mode-hardening/DESIGN.md` | D-295-1..5 决策与 S-1..S-5 实施拆解 |
| `spec/arc-acp-mode-hardening/CHECKLIST.md` | 登记验收与门禁记录 |
| `docs/PROGRESS.md` | 新增 P-295 登记行（pending，待实施） |
| `tools/spec_runner/sessions/specwf-p295-acp-mode-hardening.jsonl` | 五步决策流 |

## 3. 后续实施入口

- 建议拆为两个实施批：先 S-1/S-4（会话隔离与工具风险），再 S-2/S-3/S-5（计量、输出约束、独立性标注）。
- 实施时需补充 ACP 集成测试：会话名唯一性、trace 字段、约束提示注入、`independent=false` 标注。

## 4. 边界

- 不修改任何运行时代码；本批不产生行为变化。
- 既有 ACP 行为与 B 站 HTTP provider 主线均不受影响。

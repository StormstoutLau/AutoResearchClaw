---
id: arc-capability-gap-register-IMPLEMENTATION
type: design
version: 1.0
status: verified
date: 2026-12-07
depends: [arc-capability-gap-register-DESIGN]
upstream: arc-capability-gap-register-DESIGN
---

# 实施：缺口登记与路线落档（P-305）

## 1. 产物

| 产物 | 内容 |
|---|---|
| `spec/arc-capability-gap-register/RESEARCH.md` | 能力现状 + 14 条缺口（A-1..A-7、B-1..B-4、C-1..C-4、D-1..D-2）与证据 |
| `spec/arc-capability-gap-register/DESIGN.md` | 排序原则 + P-306..P-312 路线表（含 P-295 独立登记） |
| `docs/PROGRESS.md` | 新增 P-305 行，状态 done，标注零代码 |
| session | `specwf-p305-capability-gap-register` 五步决策流 |

## 2. 关键映射

- 本会话实测缺口 → C-3、B-1、B-3、A-3、A-4。
- P-301 分析未执行项 → A-1、A-2、A-3、A-7、D-1。
- P-302 分析未执行项 → A-5、A-6（P1–P3）。
- P-303 分析未执行项 → C-1、C-2。
- P-295 → D-2（保持 pending，不并入本批）。

## 3. 验证

- 文档契约：四文档齐全，锚点均可解析。
- 完整性：RESEARCH 的 14 条缺口在 DESIGN 路线表中均有归属。
- 门禁：dc / step-gate / verify-anchor / backflow / step_enforce / console / repo_stats / pre-commit 全绿。

## 4. 边界

- 零代码：不改运行时代码与测试。
- 不改变任何既有批次的状态（P-295 仍为 pending）。

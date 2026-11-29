---
id: arc-stage10-edit-protocol-repair-DESIGN
type: design
version: 1.1
status: verified
date: 2026-11-29
depends: [arc-stage10-edit-protocol-repair-RESEARCH]
upstream: arc-stage10-edit-protocol-repair-RESEARCH
---

# 设计：修复协议改为编辑/补丁模式（P-236）

> **范围**：本批落地**修复侧**编辑协议（D-1..D-9），其中 D-5 即 P-235 顺延的 C-5（大文件只补缺失定义）。
> **v1.1（社区复核）**：按社区实测把分层口径从「字节」改为「行数 + 顶层单元」，编辑单位限定为语法完整块，并新增协议校验与范围约束（D-8/D-9）。
> **C-2 骨架生成顺延 P-237**：首次生成没有旧文件可编辑，且需要与蓝图文件集合联动，单独一批更可控。

## 1. 决策

| ID | 决策 | 依据 |
|---|---|---|
| D-1 | **编辑契约（按规模分层）**：`<400` 行且改动限于单个顶层单元 → 允许整文件；`≥400` 行，或改动跨 ≥2 个顶层单元 → 只回编辑指令（`file / old_string / new_string / replace_all`）；字节阈值（8/12 KB）仅作辅助 | aider #625 实测（S-3）、AdaEdit（S-9）、aider whole 成本（S-1） |
| D-2 | **确定性应用 + 块级单位**：新增 `patch_edit.apply_edits`，匹配按「精确 → 忽略行尾空格 → 忽略首尾空格 → Unicode 标点归一」四级降级；编辑单位必须是语法完整块（整个函数/类，或最小可解析语句组），应用后对该块 `ast.parse`；未命中、多匹配（未开 replace_all）、空编辑、无变化一律失败，不猜 | Codex `seek_sequence`；Claude Code 多匹配拒绝（S-6）；AdaEdit（S-9） |
| D-3 | **原子写**：先内存应用全部编辑 → 语法 / 入口 / 符号 / 定义覆盖 / 最大改动行数五项校验 → `tmp + os.replace` 落盘；任一失败保留旧版，不落半套 | Codex fixture 015（半途失败不留盘）；Comfrey（S-12） |
| D-4 | **锚点失败 = 重读再锚定**：锚点未命中时，用**当前磁盘内容**重新生成锚点（附当前块原文与行号），不依赖会话内旧版本；两次失败才升级协议，禁止重发旧 prompt/旧全文 | Codex `Invalid Context` 处置（S-4）、Cursor 论坛（S-5）；arXiv:2607.26117 |
| D-5 | **定义级补丁**（承接 P-235 C-5）：缺顶层定义时，只回「定义体 + 插入锚点 `after: <顶层定义名>`」，由 AST 定位插入；仍受 D-2/D-3 约束 | Codex Update File；P-235 C-5 |
| D-6 | **回退阶梯**：大文件块编辑 → 小文件整文件 → 两次锚点失败 → 单文件整文件（一次） → 拒收；每升一级记 trace | P-231 D-6、P-235 C-4 的现场教训 |
| D-7 | **遥测**：`protocol ∈ block_edit/whole_file`、`edits_requested/applied`、`anchor_fallbacks`、`bytes_before/after`、`changed_lines`、`anchor_missing` | 需要区分「预算」「不遵从」「锚点失效」 |
| D-8 | **范围与无改动约束**：受影响集合外的文件候选记 `unaffected_file` 拒收，不计入 P-226；`edited_lines=0` 记 `no_change` 拒收；trace 增 `response_excerpt`（≤2 KB，脱敏） | Prompt-architects「未声明禁区 + 要求全文」；运行 T `Repair updated 3 file(s)` 但只改 data.py |
| D-9 | **回复协议校验**：提取前剥离围栏/前言，首行必须是代码或 `filename:`；不满足记 `protocol_violation` 并拒收，不进入候选 | 围栏损坏案例（S-11）；运行 T `main.py ... invalid syntax (line 1)` |

范围：D-1..D-9；C-2 骨架生成 → P-237；不改蓝图 schema、不改出口证据门、不改 sandbox。

## 2. 被拒绝的替代方案

| 方案 | 拒绝理由 | 代价 |
|---|---|---|
| 继续加 `max_tokens` | 32 768 已被运行 O/R/S 三次证伪，reasoning 吃掉预算 | 不可控、成本高 |
| 继续给续写/覆盖率加码 | 仍以整文件为输出单位，文件越大越不可靠；只能拒收不能产出 | 不收敛 |
| 只接受 unified diff | 需要精确 pre-image 与行号，模型出错面更大；Codex 的上下文补丁已够用 | 新增解析器 |
| 直接调用 Codex Rust 二进制 | 跨语言进程边界、版本绑定、错误信息难回收 | 部署与排障成本高 |
| 让模型输出「整文件 JSON 映射」 | 输出量仍与文件大小成正比，问题原样保留 | 无收益 |

## 3. 数据流

```
repair(name, issues, files, blueprint)
  ├─ protocol = block_edit  (lines >= 400 or edits span >= 2 top-level units)
  ├─ prompt: 只回语法完整块的 edits；定义缺失时回 after:<def> 锚点
  ├─ extract: 剥离围栏/前言（D-9）→ 首行必须是代码或 filename:，否则 protocol_violation
  ├─ parse → EditSpec[]
  ├─ scope: affected 外 → unaffected_file；edited_lines=0 → no_change（D-8）
  ├─ apply_edits(source, specs)  ── 失败 → 用当前文件重新锚定（D-4，最多 2 次）
  ├─ validate: ast.parse / entrypoint_issues / missing_symbols / top_level_names / changed_lines
  ├─ pass  → atomic_write (tmp + os.replace)；trace(D-7/D-8)
  └─ fail  → 保留旧版；按 D-6 升级或拒收

generate_large_module(name, spec)   ← P-237（本批不做）
```

## 4. 验收

1. fixture「33.9 KB / 500+ 行 / 5 类，修 1 处」→ 只回函数块，输出 ≤2 KB、`edits_applied=1`、定义数不变、`ast.parse` 通过、字节差 <2 KB；
2. fixture「220 行文件修 1 处」→ 允许整文件，但必须过 no-op 检测与 `ast.parse`；
3. fixture「锚点缺失」→ 用当前文件重锚后第二次成功；首轮不写盘、trace 记 `anchor_missing`；
4. fixture「多匹配且未开 replace_all」→ 拒收并要求更多上下文，不误改；
5. fixture「只新增顶层定义」→ 按 `after:<def>` 插入，其余字节不变；
6. fixture「第二个 edit 失败」→ 第一个也不落盘（原子性）；
7. fixture「模型回整文件」→ 大文件记 `protocol_violation` 拒收，小文件回退成功；
8. fixture「无关文件 / 无改动」→ `unaffected_file` / `no_change` 拒收，不计入 P-226；
9. fixture「回复带围栏或前言」→ `protocol_violation`，不进入候选（对应现场 `invalid syntax (line 1)`）；
10. 现有定向 138 项与全量回归不新增失败（环境类 6 项除外）。

## 5. 非目标

- 不改首次生成（C-2，P-237）；
- 不改蓝图、出口证据门、sandbox、P-226 止损语义；
- 不复制参考实现代码：Codex 为 Apache-2.0 可参考算法，Claude Code 副本只读协议；
- 不引入 tool-calling 循环（先验证单轮编辑协议的遵从率，<60% 再单独立项）。

---
id: arc-stage10-scoped-contract-gate-DESIGN
type: design
version: 1.0
status: verified
date: 2026-11-29
depends: [arc-stage10-scoped-contract-gate-RESEARCH]
upstream: arc-stage10-scoped-contract-gate-RESEARCH
---

# 设计：晚写入校验的作用域（P-234）

## 1. 决策

| ID | 决策 | 依据 |
|---|---|---|
| S-1 | 新增 `_new_contract_issues(before, after, blueprint)`：只报告**改动引入**的问题——新语法错、新入口契约问题、按文件新丢失的声明符号 | L-1/L-3 |
| S-2 | `_ensure_entrypoint` 写盘前改用 `_new_contract_issues(files, candidate, blueprint)` | 运行 R 06:27/06:46 两次误拒 |
| S-3 | 对齐重生成改用 `_new_contract_issues(_before, files, _bp)` | L-3 |
| S-4 | 符号修复按文件接受：只写「自身符号已补齐且不改坏入口契约」的文件；余量记 `partially_repaired` 并交出口门 | L-2 |
| S-5 | 删除全局 `entry_problems` 阻断（已由 S-4 的按文件检查覆盖） | 同源：全局判定会因未触碰的 main.py 阻断其它文件的修复 |

## 2. 被拒绝的替代方案

| 方案 | 拒绝理由 | 代价 |
|---|---|---|
| 保留全球校验，先把坏文件修好再修其它 | 坏文件本身可能无法一次修好（data.py 9 个符号），形成死锁 | 运行 R 已实证 5 h 21 min |
| 只要候选比之前好就放行（比较问题总数） | 可能用「修好 A、弄坏 B」换来总数下降 | 静默回归 |
| 不校验直接写，靠出口门兜底 | 出口门距离修复点数十分钟到数小时，且不保留回退点 | 与 P-231 D-4 的初衷冲突 |

## 3. 接口

```python
_new_contract_issues(before, after, blueprint) -> list[str]
  ├─ 语法：仅当 before 可解析、after 不可解析
  ├─ 入口：after 的 issue 不在 before 的集合里
  └─ 符号：对每个文件 missing(after) - missing(before) 非空
```

符号修复接受规则：

```python
accepted[name] = code  <=>  missing_symbols(bp, name, code) == []
                            and (name != "main.py" or not _entrypoint_issues(code))
```

## 4. 验收

- 坏 data.py + 好 main.py 候选 → 入口修复写盘成功、零 LLM 调用（走补丁）；
- 候选把 main.py 改出语法错 → 仍被拒；
- 候选丢 main.py 的声明符号 → 仍被拒；
- 两个文件缺符号、只修好一个 → 修好的写盘、另一个保留、trace `partially_repaired`；
- 对齐重生成若只是继承缺陷 → 不回滚；若引入新缺陷 → 回滚；
- 全量回归无新增失败。

## 5. 非目标

- 不降低出口证据门的强度（仍要求全部声明文件与符号）；
- 不改 P-226 止损、P-233 记账、P-231 拆分策略；
- 不部署（部署与重跑随本批执行）。

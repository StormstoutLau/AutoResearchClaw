---
id: arc-stage10-ablation-repair-guard-DESIGN
type: design
version: 1.0
status: verified
date: 2026-12-03
depends: [arc-stage10-ablation-repair-guard-RESEARCH]
upstream: arc-stage10-ablation-repair-guard-RESEARCH
---

# 设计：Stage 10 ablation 修复的整包覆盖缺陷（P-267）

## 1. 决策

| ID | 决策 | 被拒替代 | 理由 |
|---|---|---|---|
| D-1 | 回复 `truncated` 或 `finish_reason=length` 时整体拒收，保留现有 `files` | 按已抽出的块“尽力应用” | 截断块本身就是半条语句；保留完整旧版优于写入不可运行的新版 |
| D-2 | 使用 `_extract_valid_repair_files(..., promote_main=False)`：AST 校验、未知文件忽略、main.py 入口契约校验，且不把其他文件改名成 main.py | 继续用 `_extract_multi_file_blocks` 默认行为 | 改名会把“缺少入口”伪装成完整回复，是本次覆盖的放大器（B-29 同理） |
| D-3 | 用 `_merge_repair_files` 合并，而不是 `files = repaired_files` | 整包替换 | 部分回复只能更新它实际返回的文件 |
| D-4 | 对 blueprint 已声明的文件，合并前校验 `missing_symbols`；丢失声明符号的文件拒收 | 交给阶段末 evidence gate | 本轮正是 data.py 丢 4 个符号后才在 2 小时后失败 |
| D-5 | 每次 ablation 修复写 `repair_trace.jsonl`（phase=ablation_repair，accepted/reason/truncated） | 只写 logger | trace 是既有修复取证通道，便于复盘 |
| D-6 | 新增 `_extract_multi_file_blocks(..., promote_main=True)` 可选参数，默认行为不变 | 直接改默认值 | 其他调用点（单发生成、评审）依赖既有语义，本批只让修复侧显式关闭 |

## 2. 接口

```python
# _helpers.py
_extract_multi_file_blocks(content, *, promote_main=True)

# _code_generation.py
_extract_valid_repair_files(content, known_files, *, promote_main=True)
_accept_ablation_repair(content, *, files, blueprint, truncated) -> dict[str, str]
```

## 3. 行为

```text
ablation 回复
  ├─ truncated / finish_reason=length → {}（保留旧文件）
  └─ 否则
       ├─ 按 filename 解析（promote_main=False）
       ├─ AST + main.py 入口契约过滤
       ├─ blueprint 声明符号校验（丢失即拒收该文件）
       └─ 非空 → _merge_repair_files + granted_write_files
             空 → 保留旧文件并 warning
  → repair_trace(phase=ablation_repair, accepted, reason)
```

## 4. 非目标

- 不改 ablation 判定提示词、重复条件检测与修复提示词。
- 不改普通 repair、entrypoint 生成与 symbol contract 的既有流程。
- 不在本批重跑完整 Stage 10-12。

## 5. 验收

见 [RESEARCH §6](./RESEARCH.md) A-1..A-7。

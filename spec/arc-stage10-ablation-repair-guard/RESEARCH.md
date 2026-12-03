---
id: arc-stage10-ablation-repair-guard-RESEARCH
type: design
version: 1.0
status: verified
date: 2026-12-03
depends: [arc-stage10-resume-handoff-context-IMPLEMENTATION]
upstream: arc-stage10-resume-handoff-context-IMPLEMENTATION
---

# 调研：Stage 10 ablation 修复的整包覆盖缺陷（P-267）

## 1. 现场事实（B 站 b16）

| 事实 | 证据 |
|---|---|
| 第 20 次 attempt 于 2026-12-03 04:45:47（CST）失败，Stage 10 耗时 8,390.2s，`final_status=failed` | 站上 `stage-10/stage_health.json`、`attempts/stage-10/attempt-20.json` |
| 失败门为 smoke：`Code smoke check failed: data.py: invalid syntax (line 11)` | 站上 `stage-10/gate_report.json` |
| 磁盘 `experiment/data.py` 仅 160 B / 10 行，末尾停在 `pd =` | 站上 `experiment/data.py` |
| 04:19:27 生成完成并发现 11 个 critical 问题；04:21 修复截断后升档重试 | 站上 `b16-stage10-12-p265.log` |
| 04:29:36 一次修复回复的 data.py 语法无效（line 362 未闭合），已被正确拒收 | 同上 |
| **04:32:10 `Ablation repair applied — rewrote duplicate conditions`；data.py 的 mtime 正是 04:32** | 同上 + 站上 `ls -l experiment` |
| 04:43:44 符号契约发现 data.py 丢失 `_inject_regime_shifts`、`_make_synthetic_prices`、`_standardize_by_train`、`get_dataset` | 同上 |
| 04:45:47 大文件符号修复 `truncated_after_escalation`，随后 smoke 失败 | 同上 + `repair_trace.jsonl` |

## 2. 代码根因

| 事实 | 证据 |
|---|---|
| ablation 修复把 `_extract_multi_file_blocks` 的结果**整体赋值**给 `files`，只要回复里存在 `main.py` 就直接落盘 | [\_code_generation.py](../../researchclaw/pipeline/stage_impls/_code_generation.py#L2951) 修复前实现 |
| 该路径没有截断判断、AST 校验、按文件合并或符号契约检查 | 同上 |
| `_extract_multi_file_blocks` 在没有 `main.py` 时会把**第一个文件改名成 main.py**，使“缺少入口”的回复看起来完整 | [\_helpers.py](../../researchclaw/pipeline/_helpers.py#L724) |
| 因此一个截断回复即可用 160 B 的 data.py 覆盖已完整的同名文件，并同时污染入口判定 | 站上 04:32 文件事实 |
| P-190/B-28 已为普通 repair 增加 `_extract_valid_repair_files` + `_merge_repair_files`，但 ablation 路径未接入 | [\_code_generation.py](../../researchclaw/pipeline/stage_impls/_code_generation.py#L218) |

## 3. 影响

1. 本轮 P-265 的 monitor 构造修复**未被验证**：失败发生在 smoke 门，早于 integration probe。
2. 失败成本 8,390s，且把一个已通过符号契约的模块降级为语法错误文件。
3. 同类风险适用于任何“整包替换”的修复路径。

## 4. 结论

ablation 修复必须与普通 repair 使用同一套验收与合并语义，并且**禁止把其他文件提升为 main.py**；截断回复整体拒收，完整文件逐个校验后合并，未返回的文件保持不变。

## 5. 非目标

- 不改 ablation 判定提示词与重复条件检测逻辑。
- 不改普通 repair / entrypoint / symbol contract 路径。
- 不在本批重跑完整 Stage 10-12。

## 6. 验收

| ID | 判据 |
|---|---|
| A-1 | 截断的 ablation 回复被整体拒收，磁盘文件不被覆盖 |
| A-2 | 部分回复只更新返回的文件，未返回文件保持不变 |
| A-3 | 语法无效的文件被拒收 |
| A-4 | 丢失 blueprint 声明符号的文件被拒收 |
| A-5 | 回复中单独返回 `methods.py` 不再被改名为 `main.py` |
| A-6 | 修复动作写 `repair_trace.jsonl`（accepted/reason） |
| A-7 | 定向与相关回归全绿 |

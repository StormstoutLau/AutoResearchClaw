---
id: arc-stage10-repair-meta-rules-RESEARCH
type: design
version: 1.0
status: verified
date: 2026-12-07
depends: []
upstream: null
---

# 调研：修复元规则与编辑格式分级（P-308）

## 1. 问题（P-305 缺口 C-1/C-2）

1. 逐文件修复循环没有「新信息」门槛：同一诊断被重复送给模型，直到预算耗尽（p301 的 `block_syntax` 连续拒绝、p303 的 4 个 CRITICAL 反复出现）。
2. 修复结果只检查「是否可解析」，不检查「是否变差」：一个新增错误的修复会被接受，下一轮再修。
3. 编辑格式不看文件规模：`select_repair_protocol` 在整文件失败后把小文件切到 `@@EDIT` 块编辑，而 p300/p301 的 `block_syntax` 拒绝大多发生在小/中文件上。

## 2. B 站证据

- p301 19:53–19:54：`methods_core.py` 连续 2 次 `block_syntax: NEW block does not parse`，随后停止该文件；
- p303 21:10–21:47：同一批 `UnboundLocalError` 在多轮修复后仍出现，最终 `data.py`/`main.py`/`training.py` 全被拒；
- p304 00:50：`models.py` 修复请求后长时间无输出，说明单轮成本高，重复诊断代价大。

## 3. 外部证据

- Huang et al., ICLR 2024, arXiv:2310.01798：无新信息的重复自我纠错会退化。
- Laban et al., arXiv:2505.06120：多轮中错误假设被沿用；需要外部「停滞」判据。
- Aider 基准：同一模型下 whole file 46% vs diff 30%（GPT-3.5 档）；architect/udiff 在高能力模型上更好 → 格式应按文件规模与能力选择。
- SWE-agent（arXiv:2405.15793）：编辑失败要立即回退，不能接受更差的状态。

## 4. 约束

- 不改变 `validate_code` 的判定口径；只用它的 error 计数做回归比较。
- 停滞判定必须基于「诊断文本摘要」，不依赖模型自评。
- 小文件阈值固定，避免引入配置项。

## 5. 验收

| ID | 判据 |
|---|---|
| R-1 | 同一诊断第二次出现时不发起新的修复请求 |
| R-2 | 修复后 error 数增加时保留原文件并记录回滚 |
| R-3 | 小文件（≤120 行）不再切换到块编辑 |
| R-4 | 既有修复路径行为在无停滞/无回归时不变 |

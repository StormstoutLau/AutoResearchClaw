---
id: arc-entrypoint-rejection-feedback-RESEARCH
type: design
version: 1.0
status: verified
date: 2026-12-08
depends: []
upstream: null
---

# 调研：入口候选跨文件拒绝原因回灌（P-326）

## 1. 问题（p323 生产证据）

| ID | 问题 | 证据 |
|---|---|---|
| Q-1 | 入口生成阶段看不到跨文件调用错误 | `_generate_entrypoint` 只检查 `_entrypoint_issues` 与 `missing_symbols`，通过即返回（`_code_generation.py` L1055）；`_new_contract_issues` 的 `[call_site]` 检查在候选生成之后才运行（L1181） |
| Q-2 | 候选被拒后没有把原因回灌给模型 | p323 `p323-stage10.log` 02:25:26 第 181 行：`entrypoint candidate rejected before write ([call_site] [main.py] run_evaluation() passes unknown keyword(s) cfg; 'evaluate.py' accepts condition_names, config, dataset, results_path, seeds)`；下一行直接进入 `contract broken after late rewrite: data.py: get_dataset`，没有 main.py 重试 |
| Q-3 | 候选本身满足入口契约且体量完整 | 同日志上一行 `entrypoint generated on attempt 1 (6399 chars)`；拒绝原因只有调用签名，不是截断、语法错误或缺失符号 |
| Q-4 | 确定性恢复无法修正语义错误 | P-307 的 `_entrypoint_recovery_candidates` 只做 guard 补丁或 `synthesize_entrypoint` 薄驱动，不会改 `run_evaluation(cfg=...)` 这类调用参数 |

## 2. 调研方法

### 2.1 使用的工具

| 工具 | 用途 |
|------|------|
| B 站 `p323-stage10.log` | 定位候选生成、拒绝与后续回退的实际顺序 |
| 本仓 `_code_generation.py` | 对比 `_generate_entrypoint` 与 `_ensure_entrypoint` 的校验边界 |
| `codegen_evidence.call_site_issues` | 确认未知 kwarg 的检测语义（P-303） |
| 既有 `test_entrypoint_contract.py` / `test_p321_entrypoint_recovery.py` | 确认入口生成、拒收与确定性恢复的测试形态 |

### 2.2 调研范围

- **时间范围**: 2026-12-08（p323 Stage 10 运行期间）
- **领域**: Stage 10 入口生成、候选拒收、跨文件调用校验
- **排除**: 模型侧参数、B 站端点、蓝图生成、静态门禁与符号修复

### 2.5 标准工具复用检查（立项前置）

| 问题域 | 候选标准工具 | 接入成本 | 许可 / 离线约束 | 判定 |
|--------|-------------|---------|----------------|------|
| 拒绝原因进入提示 | 本仓 `_generate_entrypoint(previous_issues=...)`（P-321） | 零 | 已有单测 | 直接复用 |
| 跨文件调用检测 | 本仓 `_new_contract_issues` / `call_site_issues`（P-303） | 零 | 已有单测 | 直接复用 |
| 兜底恢复 | 本仓 `_entrypoint_recovery_candidates`（P-307） | 零 | 已有单测 | 保持不动 |
| 盲目重发同一提示 | 无 | — | 会重复同一调用错误 | 不采用 |
| 只加大生成预算 | 无 | — | 候选已完整（6399 字符） | 不采用 |

- **自研理由**：只需把已有的拒收原因接到已有的生成入口，不引入新机制。
- **未采用重发的证据**：p323 候选在首次生成时已完整，问题在语义而非长度；重发同一提示不会改变 `cfg`。

## 3. 调研发现

1. 入口生成的“通过”只代表入口契约与蓝图符号满足，不代表跨文件调用可执行。
2. 跨文件调用问题由 `_new_contract_issues` 在写盘前发现，但此时模型已经结束本轮对话，没有机会修正。
3. p323 拒绝了 `run_evaluation(cfg=...)` 后，主修复预算立即被后续 `data.py` 符号修复占用，入口问题没有再获得一次生成机会。
4. 确定性恢复（补 guard / 薄驱动）能保证入口可运行，但不能纠正新候选里的调用参数错误。
5. 一次带原因的定向重试成本低于整轮符号修复与后续失败链。

## 4. 综合分析

| 方案 | 评价 |
|---|---|
| 不做改动 | 入口候选被拒后只能等确定性恢复，语义错误无法被模型看到 |
| 把跨文件检查前移到 `_generate_entrypoint` | 需要把整个项目与蓝图传入，扩大生成函数的职责与耦合 |
| 拒收后带 `problems` 重试一次（本批） | 复用现有 `previous_issues` 通道，改动最小，且保持原有校验 |
| 无限重试 | 会与符号修复争抢预算，p323 已出现预算紧张 |

## 5. 验收（调研层）

| ID | 判据 |
|---|---|
| R-1 | p323 的拒绝日志与候选生成日志可定位 |
| R-2 | §2.5 覆盖既有提示通道、调用检测与确定性恢复 |
| R-3 | 明确重试只发生一次，失败后仍走 P-307 恢复 |
| R-4 | 不改变 `_new_contract_issues` 的判定规则与写盘校验 |

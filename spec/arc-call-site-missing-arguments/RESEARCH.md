---
id: arc-call-site-missing-arguments-RESEARCH
type: design
version: 1.0
status: verified
date: 2026-12-08
depends: []
upstream: null
---

# 调研：调用点缺少必填参数检测（P-327）

## 1. 问题（p323 生产证据）

| ID | 问题 | 证据 |
|---|---|---|
| Q-1 | `call_site_issues` 只检测“参数过多”和“未知 kwarg”，不检测“缺少必填参数” | `codegen_evidence.py` L1242 只比较 `len(call.args) > len(positional)`；L1249 起只校验未知关键字 |
| Q-2 | 入口候选带着缺参调用通过写盘门禁 | p323 `integration_probe.json`：`failed_step=entrypoint`，`RuntimeError: build_monitor_inputs failed: build_monitor_inputs() missing 3 required positional arguments: 'dataset', 'model', and 'config'` |
| Q-3 | 缺参问题直到 probe 才暴露，已消耗大量修复预算 | p323 `stage_verdict.json`：26 attempts / 24 repair rounds；probe 阶段又执行 3 轮 main.py 修复仍未收敛，最终 `EXIT=65` |
| Q-4 | 静态门禁未能提供有效拦截 | p323 `static_gate.json` 的 5 条问题中 4 条是 E0611 旧导入解析失败、1 条是 E1121 参数过多；E1120 在检查列表中但未命中，且静态问题按设计不阻断 stage |

## 2. 调研方法

### 2.1 使用的工具

| 工具 | 用途 |
|------|------|
| p323 `integration_probe.json` / `stage_verdict.json` | 确认缺参调用与 probe 失败、修复预算消耗 |
| p323 `static_gate.json` / `validation_report.md` | 确认静态门禁未拦截该问题 |
| 本仓 `codegen_evidence.call_site_issues` | 对比现有调用点检测的覆盖范围 |
| 既有 `test_p303_codegen_invariants.py` | 确认参数过多、未知 kwarg 与变参跳过的测试形态 |

### 2.2 调研范围

- **时间范围**: 2026-12-08（p323 Stage 10 运行结果）
- **领域**: Stage 10 跨文件调用校验、入口候选写盘门禁
- **排除**: 静态门禁阻断策略、蓝图签名、probe 修复提示词

### 2.5 标准工具复用检查（立项前置）

| 问题域 | 候选标准工具 | 接入成本 | 许可 / 离线约束 | 判定 |
|--------|-------------|---------|----------------|------|
| 缺少必填参数检测 | 本仓 `call_site_issues`（P-303） | 零 | 已有单测 | 直接扩展 |
| 拒绝原因回灌 | 本仓 `_new_contract_issues` + P-326 重试 | 零 | 已有单测 | 自动复用 |
| 依赖 probe 兜底 | 本仓 `run_probe` | 零 | 已证伪：p323 已消耗 24 轮修复 | 不作为首选 |
| 依赖静态 E1120 | pylint 静态门禁 | 零 | p323 因导入解析失败未命中 | 不作为首选 |
| 新写独立 AST 检查 | 无 | 中 | 与 `call_site_issues` 重复 | 不采用 |

- **自研理由**：只需在既有调用点检查中补齐对称的“参数过少”分支。
- **未采用 probe 兜底的证据**：p323 probe 前已用 24 轮修复，probe 后 3 轮仍未修复入口。

## 3. 调研发现

1. “参数过多”和“未知 kwarg”都会立即 `TypeError`，现有检查已经把这两类做成高精度拒绝。
2. “缺少必填位置参数”同样必然 `TypeError`，但当前完全没有覆盖。
3. p323 的 `build_monitor_inputs()` 是直接 `from methods import ...` 调用，AST 能确定目标定义，属于可高精度检测的场景。
4. 该问题若在写盘前被发现，会进入 P-326 的拒绝原因回灌，模型可在一次定向重试中修正。
5. 带 `*args` / `**kwargs` 的调用或定义无法静态确定实参集合，应继续跳过以避免误报。

## 4. 综合分析

| 方案 | 评价 |
|---|---|
| 不做改动 | 缺参调用持续通过写盘，直到 probe 才失败 |
| 只依赖 probe 修复 | p323 已证明代价高且 3 轮未修复 |
| 扩展 `call_site_issues`（本批） | 原子改动，复用既有调用点解析与 P-326 回灌 |
| 让静态 E1120 阻断 | 受导入解析影响，p323 未命中；且会扩大静态门禁权限 |

## 5. 验收（调研层）

| ID | 判据 |
|---|---|
| R-1 | p323 的缺参错误与 probe 失败证据可定位 |
| R-2 | §2.5 覆盖既有调用点检查、P-326 回灌、probe 与静态门禁 |
| R-3 | 明确带变参的调用/定义继续跳过 |
| R-4 | 不改变参数过多与未知 kwarg 的现有判定 |

---
id: arc-stage10-integration-probe-CHECKLIST
type: design
version: 1.0
status: accepted
date: 2026-12-01
depends: [arc-stage10-integration-probe-IMPLEMENTATION]
upstream: arc-stage10-integration-probe-IMPLEMENTATION
---

# 检查表：Stage 10 运行时集成门（P-242）

## 1. 行为核验

| ID | 检查项 | 判据 | 结果 |
|---|---|---|---|
| C-1 | 健康项目 | probe ok，monitor 分数 `std>0` | ✅ |
| C-2 | 数据集缺失 | `get_dataset` 返回 None → `dataset_none` | ✅ |
| C-3 | 训练失败 | 异常归到 `train` 步骤 | ✅ |
| C-4 | monitor 构造 | `(window)` → `must accept (config), not (window)` | ✅ |
| C-5 | 抽象基类 | 只发现叶子类，无 `NotImplementedError` | ✅ |
| C-6 | Mapping 透传 | 自定义键 `custom_key` 与 `vol_proxy` 仍在 | ✅ |
| C-7 | 无 monitor | `skipped`，不判失败 | ✅ |
| C-8 | 不写项目 | 项目目录文件快照前后一致 | ✅ |
| C-9 | 时间预算 | 总耗时 ≤180s | ✅ 0.034s（fixture） |
| C-10 | 报告 | `integration_probe.json` 原子写，成功/失败都有 | ✅ |
| C-11 | 超时 | `failed_step=timeout`，不抛异常 | ✅ |
| C-12 | 签名判定 | 使用 `inspect.signature`，不靠捕获 `TypeError` | ✅ |
| C-19 | 类式数据管线 | 无白名单入口 → `data_entry` 且 `files` 含 `data.py`，进入一轮修复 | ✅ |
| C-20 | B 站真实产物 | P-240 坏产物 → `dataset_none`；A-3 修复后 → `ok=true`（5 monitor）；v3 类式产物 → `data_entry` + `data.py` 候选 | ✅ |
| C-21 | 训练入口缺失 | 无 `train_model/fit_model/train` → `train` 且 `files` 含 `models.py` 候选，进入一轮修复；B 站 v3 补 wrapper 后复现 | ✅ |

## 2. 接入核验

| ID | 检查项 | 判据 | 结果 |
|---|---|---|---|
| C-13 | 位置 | smoke 之后、入口契约/证据门之前 | ✅ |
| C-14 | 失败即失败 | 探针失败返回 `StageStatus.FAILED` | ✅ |
| C-15 | 一轮修复 | 仅一个命中文件、一次 `code_repair`、一次重探针 | ✅ |
| C-16 | artifacts | 成功/失败均含 `integration_probe.json` | ✅ |
| C-17 | 入口未改 | 未改 `main.py` 绕过探针 | ✅ |
| C-18 | 边界登记 | S-064（`run_probe` subprocess） | ✅ |

## 3. 回归

| 项 | 结果 |
|---|---|
| 新增用例 | 13 passed |
| 受影响回归 | 110 passed |
| 边界守卫 | 17 passed |

## 4. 门禁

| 门禁 | 结果 |
|---|---|
| dc_validator | 0 违规（四文档） |
| step-gate | 5/5 |
| verify-anchor | 10 真实 / 0 硬性 / 0 软性 |
| backflow-audit | 0 待回写 |
| step_enforce | 通过（batch，digest_bound=1） |
| console_gen | 一致 |
| repo_stats | 一致（代码 386 文件 / 112003 行；测试 221 / 61785；P 批次 238） |
| pre-commit | 10/10 |

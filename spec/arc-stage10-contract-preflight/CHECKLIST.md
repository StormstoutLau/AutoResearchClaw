---
id: arc-stage10-contract-preflight-CHECKLIST
type: design
version: 1.0
status: accepted
date: 2026-12-08
depends: [arc-stage10-contract-preflight-IMPLEMENTATION]
upstream: arc-stage10-contract-preflight-IMPLEMENTATION
---

# 检查表：P-330（B-38 M1）

## 1. 功能

| ID | 检查项 | 判据 | 结果 |
|---|---|---|---|
| C-1 | 单一入口 | `validate_stage10_candidate(files, blueprint, metric, exp_dir?)` 存在且只读 | ✅ |
| C-2 | 好候选零误报 | 完整 main/model 候选返回 `[]`（含 `exp_dir` 合入） | ✅ |
| C-3 | 精确 `METRIC_DEF` | 名称错误报 `entrypoint_metric_mismatch`；不可解析报 `entrypoint_metric_unparseable` | ✅ |
| C-4 | 调用点 | p323 式缺参、未知 kwarg 均报 `call_site_mismatch` | ✅ |
| C-5 | 声明文件/符号/签名 | 缺失分别报 `declared_file_missing` / `symbol_missing` / `signature_mismatch` | ✅ |
| C-6 | compute 标记 | config-only 交付报 `no_compute_unit` | ✅ |
| C-7 | 增量拦截 | 改善不报回归；新名称错误/签名漂移经 `_new_contract_issues` 拒收 | ✅ |
| C-8 | 修复后复检 | 修复轮后写 `stage-10/preflight.json` 并记录 `repair_trace(preflight)` | ✅ |
| C-9 | 稳定码词表 | 报告 `counts` 的键均在 `CODES` 内 | ✅ |

## 2. 文档一致性

| 检查项 | 结果 |
|---|---|
| RESEARCH §4 M1 与 DESIGN 模块/码表一致 | ✅ |
| DESIGN 接口与 IMPLEMENTATION 文件清单一致 | ✅ |
| CHECKLIST 判据可回指测试用例 | ✅ |
| 未承诺 M2/M3 范围 | ✅ |

## 3. 测试

| 套件 | 结果 |
|---|---|
| `tests/test_p330_stage10_preflight.py` | 14 passed（新增 14） |
| Stage 10 相关回归（16 套件） | 268 passed |
| 全量 `tests` | 4973 passed / 111 skipped / 6 failed（6 项均为本机既有环境失败：Keras 3 ×4、Windows bash 路径、shell hook；较 P-329 的 4959 恰增 14 条本批测试） |

## 4. 门禁

| 门禁 | 结果 |
|---|---|
| dc_validator | ✅ 4 文件 0 违规 |
| step-gate | ✅ 5/5 步一致 |
| verify-anchor | ✅ 锚点真实 |
| backflow-audit | ✅ 0 待回写 |
| step_enforce | ✅ batch P-330 |
| console_gen | ✅ 已刷新 |
| repo_stats | ✅ 一致（P 批次=325） |
| pre-commit | ✅ 全部通过 |

## 5. 边界

| 检查项 | 结果 |
|---|---|
| 未改 probe / evidence 失败语义 | ✅ |
| 未改 metric 数值契约 | ✅ |
| 未合并修复预算/未做 M3 回滚 | ✅ |
| 未处理蓝图 metric 占位符（M2） | ✅ |
| 未部署 B 站 / 未重跑 | ✅ |

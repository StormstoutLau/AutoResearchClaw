---
id: arc-stage10-blueprint-segmentation-CHECKLIST
type: design
version: 1.0
status: accepted
date: 2026-12-07
depends: [arc-stage10-blueprint-segmentation-IMPLEMENTATION]
upstream: arc-stage10-blueprint-segmentation-IMPLEMENTATION
---

# 检查表：P-315

## 1. 功能

| ID | 检查项 | 判据 | 结果 |
|---|---|---|---|
| C-1 | 触发条件 | 仅 ladder 升级且 compact 被拒/原蓝图不可解析时分段；happy path 零新增调用 | ✅ |
| C-2 | 骨架调用 | 仅 `name/generation_order/dependencies/purpose/max_lines`，总长 < 4000 字符 | ✅ |
| C-3 | 细节调用 | 每批 2 个文件，仅 `classes/functions/required_symbols`，总长 < 6000 字符 | ✅ |
| C-4 | 合并规则 | basename 匹配；order/deps 由骨架唯一持有；未知文件忽略 | ✅ |
| C-5 | 降级 | 单批细节失败保留骨架；骨架失败记 `failed` 并走既有 YAML 修复 | ✅ |

## 2. 测试

| 套件 | 结果 |
|---|---|
| `tests/test_p315_blueprint_segmentation.py` | 8 passed |
| 蓝图相关回归（P-314/ladder/truncation/persistence/yaml/canonical/size） | 95 passed |
| 全量 `tests` | 4868 passed / 111 skipped / 6 failed（与本机环境既有失败同 P-314） |

## 3. 门禁

| 门禁 | 结果 |
|---|---|
| dc_validator | ✅ 0 违规 |
| step-gate | ✅ 5/5 步一致 |
| verify-anchor | ✅ 8 锚点真实 |
| backflow-audit | ✅ 0 待回写 |
| step_enforce | ✅ 会话定位成功 |
| console_gen | ✅ 已刷新 |
| repo_stats | ✅ 一致（P 批次=310） |
| pre-commit | ✅ 全部通过 |

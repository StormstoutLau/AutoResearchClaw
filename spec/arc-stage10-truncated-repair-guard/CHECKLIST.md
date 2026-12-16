---
id: arc-stage10-truncated-repair-guard-CHECKLIST
type: design
version: 1.0
status: accepted
date: 2026-12-16
depends: [arc-stage10-truncated-repair-guard-IMPLEMENTATION]
upstream: arc-stage10-truncated-repair-guard-IMPLEMENTATION
---

# 验收清单：Stage 10 截断修复合入防护

> **Spec 步骤**：T1。逐项绑定 E1 证据。

## 1. 功能验收

| # | 验收项 | 证据 | 结论 |
|---|---|---|---|
| C-1 | 可解析的截断尾（`self.use_fre`）在原始抽取器下确实会被放行（缺陷复现） | `test_parseable_fragment_passes_raw_extractor` | ✅ |
| C-2 | `truncated=True` 的修复合入整包拒绝 | `test_truncated_reply_is_rejected_whole` | ✅ |
| C-3 | `finish_reason="length"` 同判截断并拒绝 | `test_finish_reason_length_is_treated_as_truncated` | ✅ |
| C-4 | 非截断回复仍正常合并（无行为回退） | `test_complete_reply_still_merges` | ✅ |
| C-5 | `project_repair` 与 review-fix 两处合并均已接入新入口 | `test_repair_merge_sites_use_the_truncation_guard` | ✅ |

## 2. 测试与回归

| 项 | 读数 |
|---|---|
| 新文件 `test_p375_truncated_repair_guard.py` | **5 passed**（0.70 s） |
| 相关回归（见 IMPLEMENTATION §3） | **98 passed**（2.42 s） |
| 依赖 | 零新增第三方依赖 |

## 3. 与 DESIGN 的偏差（已回写）

| # | 偏差 | 处置 |
|---|---|---|
| — | 无 | — |

## 4. 未覆盖与风险

| # | 事项 | 处置 |
|---|---|---|
| O-1 | 部署后 C 站 Stage 10 重跑未做 | 本批之后执行重跑；修复效果以现场重跑读数复核 |
| O-2 | 防护只认「截断标记」：模型未截断但自己删掉符号仍可能漏过 | 属符号/名字级契约缺口，另开批次；本批不扩范围 |
| O-3 | 截断回复整包拒绝会让该修复轮空转（拿不到可用文件） | 与 P-267 一致：保留修复前文件，后续轮次/门禁仍有机会；不把截断文件写进交付集 |

## 5. 回退确认

回退 IMPLEMENTATION §1 的 2 个文件即完全回退。

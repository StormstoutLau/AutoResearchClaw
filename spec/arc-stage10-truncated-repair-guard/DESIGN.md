---
id: arc-stage10-truncated-repair-guard-DESIGN
type: design
version: 1.0
status: verified
date: 2026-12-16
depends: [arc-stage10-truncated-repair-guard-RESEARCH]
upstream: arc-stage10-truncated-repair-guard-RESEARCH
---

# 设计：Stage 10 修复合入的截断回复防护

> **Spec 步骤**：T1。一处生产文件（`_code_generation.py`）+ 一个新测试文件。

## 1. 范围

| 单元 | 内容 |
|---|---|
| T-1 判定 helper | `_repair_reply_is_truncated(resp)`：`truncated=True` 或 `finish_reason == "length"` ⇒ True |
| T-2 合并入口 | `_extract_mergeable_repair_files(content, known_files, resp)`：截断 ⇒ 整包 `{}` + WARN；否则委托 `_extract_valid_repair_files` |
| T-3 接线 | `project_repair`（deep repair）与 review-fix 两处整项目合并改走 T-2；`project_repair` trace 记 `reason="truncated"`（`accepted=[]`、`rejected=全部`） |
| T-4 回归测试 | 5 例：原始抽取器放行可解析截断尾；`truncated=True` / `finish_reason=length` 整包拒绝；完整回复仍合并；两处合并点接线守卫 |

## 2. 决策

### D-1 截断回复整包拒绝（与 P-267 同口径），不做逐文件剔除

截断可以落在任意一个文件块中间；`ast.parse` 对「尾行恰好合法」的片段无效，无法从解析结果反推哪一个是被切的文件。P-267 的 `_accept_ablation_repair` 已裁定「截断回复整包拒绝」，本批把这个规则下沉到通用合并入口，所有整项目合并统一遵守。

### D-2 在合并入口判定，不在 `_extract_valid_repair_files` 内部硬编码

`_extract_valid_repair_files` 只拿到 `content`，拿不到响应元数据（`truncated` / `finish_reason`）。保持其签名与行为不变（既有调用与测试不受影响），新增 `_extract_mergeable_repair_files(content, known_files, resp)` 承担截断判定；两处整项目合并（`project_repair`、review-fix）改用新入口。

### D-3 trace 可诊断：`project_repair` 独立记 `reason="truncated"`

原 trace 对未产出文件的情况统一写 `no_valid_file`。截断时写 `reason="truncated"`（`truncated` 字段照旧），运维可直接区分「模型没回可用文件」与「回复被截断」。

## 3. 不做

- 不改 `_extract_valid_repair_files` / `_merge_repair_files` 的既有语义（非截断回复行为不变）。
- 不改 ablation repair（P-267 已守卫）、per-file static repair（`_assess_repair_candidate(truncated=...)` 已守卫）、probe repair 路径。
- 不新增符号/import 名字级校验（属另一缺陷类别，避免扩大范围）。

## 4. 回退

回退 `_code_generation.py` 的新增 helper 与两处调用、删除测试文件即完全回退；无配置项、无落盘格式变化（trace 多一个 reason 取值）。

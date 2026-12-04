---
id: arc-verification-hardening-roadmap-CHECKLIST
type: design
version: 1.0
status: accepting
date: 2026-12-04
depends: [arc-verification-hardening-roadmap-IMPLEMENTATION]
upstream: arc-verification-hardening-roadmap-IMPLEMENTATION
---

# 检查表：验证体系与运行治理（登记批）

## 1. 登记核验

| ID | 检查项 | 判据 | 结果 |
|---|---|---|---|
| C-1 | P-281 登记 | PROGRESS 行存在，链接本 spec | ✅ |
| C-2 | P-282 登记 | 同上 | ✅ |
| C-3 | P-283 登记 | 同上 | ✅ |
| C-4 | P-284 登记 | 同上 | ✅ |
| C-5 | P-285 登记 | 同上 | ✅ |
| C-6 | P-286 登记 | 同上 | ✅ |
| C-7 | 实施状态 | P-281..P-286 全部已实施 | ✅ |
| C-8 | session | 每批 5/5，digest 绑定 | ✅ |

## 2. 实施后验收（各自批次另填）

| 批次 | 验收要点 | 结果 |
|---|---|---|
| P-281 | 语料可回放、<30s、CI 门禁；新增门禁必须带 case | ✅ 已实施（5 用例，5 tests passed） |
| P-282 | 影子不阻断；precision 报告；FP<5% 才转 critical | ✅ 已实施（precision 1.000，10 tests passed） |
| P-283 | 预算硬上限；无进展停止；函数级切片上下文 | ✅ 已实施（11 tests + 19 guardrail passed） |
| P-284 | 单一契约注册表；门禁顺序断言；迁移零行为变化 | ✅ 已实施（11 tests + 68 regression passed） |
| P-285 | deploy_manifest、code_version、stage_verdict、explain | ✅ 已实施（11 tests + 287 regression passed） |
| P-286 | 默认无网络/只读数据/快照；协议画像与切换 | ✅ 已实施（14 tests + 202 regression passed） |

## 3. 门禁（登记批）

| 门禁 | 结果 |
|---|---|
| P-281 定向测试 | 5 passed；CLI `replay signature-drift` matched |
| P-282 定向测试 | 10 passed；corpus precision=1.000；shadow 不阻断 |
| P-283 定向测试 | 11 passed；guardrail 19 passed；无进展/时间预算停止；签名变化不误停 |
| P-284 定向测试 | 11 passed；契约/门禁注册表；未注册门禁拒绝；166 stage10 regression passed |
| P-285 定向测试 | 11 passed；manifest/resume/verdict/explain；旧 run 标记 legacy 不判红 |
| P-286 定向测试 | 14 passed；默认无 full、快照回滚、越界写拒绝、画像/切换 |
| dc_validator | 通过（5 文件，0 违规） |
| step-gate | 本批 2 个 session（登记+实施）各 5/5 |
| verify-anchor | 每个 session 6 真实 / 0 硬性 / 0 软性 |
| backflow-audit | 0 待回写 |
| step_enforce | 通过（batch P-286，digest_bound=1） |
| console_gen | 一致（`--check`） |
| repo_stats | 一致（`--check`） |
| pre-commit | 全绿 |

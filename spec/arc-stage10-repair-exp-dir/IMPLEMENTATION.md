---
id: arc-stage10-repair-exp-dir-IMPLEMENTATION
type: design
version: 1.0
status: verified
date: 2026-12-08
depends: [arc-stage10-repair-exp-dir-DESIGN]
upstream: arc-stage10-repair-exp-dir-DESIGN
---

# 实施：P-338

## 1. 改动

| 文件 | 改动 |
|---|---|
| `researchclaw/pipeline/stage_impls/_code_generation.py` | `exp_dir` 赋值提前到 `_ensure_entrypoint` 前；删除 L3654 重复赋值 |
| `tests/test_p338_repair_exp_dir.py` | 新增静态守卫：赋值 index < 首个 `exp_dir=exp_dir` index |

## 2. 红→绿

| 阶段 | 证据 |
|---|---|
| 红 | B 站 Stage 10 3416.7 s `UnboundLocalError: exp_dir`（E1 现场） |
| 绿 | 定向 `p338 + p334 + p330 + codegen_truncation`：**55 passed** |
| 全量 | `pytest tests -q`：**5021 passed / 111 skipped / 6 failed**（6 项本机既有环境失败；较 P-337 的 5020 +1 条守卫测试） |
| B 站 | `g7-baseline-p338`：models.py / methods.py `repair_accepted`（`issue_digest` 落 trace），无 `UnboundLocalError`；Stage 10 后续因 data.py 语法问题重试（模型输出） |

## 3. 依赖与边界

- 无新增依赖。
- 不改 M1/M3 逻辑、不改写盘内容与 evidence 语义。

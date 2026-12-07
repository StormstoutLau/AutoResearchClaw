---
id: arc-repair-truncation-continuation-IMPLEMENTATION
type: design
version: 1.0
status: verified
date: 2026-12-08
depends: [arc-repair-truncation-continuation-DESIGN]
upstream: arc-repair-truncation-continuation-DESIGN
---

# 实施：P-325 改动清单

## 1. 代码

| 文件 | 内容 |
|---|---|
| `researchclaw/pipeline/stage_impls/_code_generation.py` | 新增 `_FILE_REPAIR_MAX_TOKENS = 16384` 与 `_request_file_repair()`；per-file 静态修复调用点改走该助手（复用 `_request_repair_response` 的截断续写） |
| `tests/test_p325_repair_truncation.py`（新增） | 4 例：预算下限、截断续写合并、续写仍截断保持拒绝、调用点使用助手 |
| `spec/arc-repair-truncation-continuation/` | 本批四文档 |

无新增依赖：复用既有 `_request_repair_response` / `_continue_truncated`。

## 2. 行为变化

1. per-file 静态修复请求显式使用 16384 初始预算，不再依赖模型默认值。
2. 首轮回复截断时自动续写（上限 32768），续写成功的完整代码可被接受。
3. 续写后仍截断则保持原有拒绝与 `invalid_returns` 计数，不会把半截文件写入工程。
4. 主修复循环、符号修复、regen、ablation 路径不变。

## 3. 验证

- 定向 `tests/test_p325_repair_truncation.py` + `tests/test_codegen_truncation.py` + `tests/test_p308_repair_meta_rules.py`：39 passed。
- Stage 10 相关回归（stage10 gates/alignment/probe、P-303/P-314/P-316/P-321）：108 passed。
- 全量与门禁：见 [CHECKLIST](./CHECKLIST.md)。

## 4. 边界

- 不修改模型配置、B 站端点与 `max_repair` 阈值。
- 不改变静态门禁、蓝图分段与入口修复逻辑。
- 本批不部署 B 站；p323 当前运行继续使用旧版，结果仅作为下一轮验证基线。

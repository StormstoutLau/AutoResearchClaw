---
id: arc-stage10-internal-consistency-repair-IMPLEMENTATION
type: design
version: 1.0
status: verified
date: 2026-12-06
depends: [arc-stage10-internal-consistency-repair-DESIGN]
upstream: arc-stage10-internal-consistency-repair-DESIGN
---

# 实施：确定性修复前置、入口不变量与调用点契约（P-303）

## 1. 改动

| 文件 | 变更 |
|---|---|
| `researchclaw/pipeline/codegen_evidence.py` | 新增 `call_site_issues(files)`：AST 解析本地导入与调用，只报确定性 `TypeError` |
| `researchclaw/pipeline/code_agent.py` | 硬校验新增第 6 项调用点检查（CRITICAL）；新增 `_apply_deterministic_fixes` 与 `_parses`，在 LLM 修复前先跑确定性修复；新增 `_protect_entrypoint` 并在 Review 合并处调用 |
| `researchclaw/pipeline/stage_impls/_code_generation.py` | `_new_contract_issues` 增加 `[call_site]` 回归门，只拒绝新引入的问题 |
| `tests/test_p303_codegen_invariants.py` | 新增 5 例：位置参数过多、合法/可变参数、未知关键字、确定性修复前置、Review 不得破坏入口契约 |

## 2. 行为

- 硬校验发现 `UnboundLocalError` 后，先插入默认赋值并复检；只有复检仍失败才请求 LLM。
- Review 修复若让 `main.py` 从合法变非法，保留旧文件并在日志记录 `entrypoint contract regression`。
- 本地模块调用位置参数多于定义、或传入定义不接受的关键字时，硬校验判为 CRITICAL；晚写门禁只拦截新引入的问题。

## 3. 验证

- 定向：`tests/test_p303_codegen_invariants.py` 5 passed。
- 相关回归：`-k "code_agent or codegen or stage10 or entrypoint or validator or repair"` 497 passed。

## 4. 边界

- `call_site_issues` 只处理 `from x import f` 与 `import x; x.f()` 两种形态；`self.f()`、动态 `getattr`、第三方库调用不检查。
- 不改变既有 P-297/P-299/P-301 门禁的判定顺序；新增检查排在数据入口之后。

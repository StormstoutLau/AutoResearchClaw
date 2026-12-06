---
id: arc-stage10-repair-recovery-paths-RESEARCH
type: design
version: 1.0
status: verified
date: 2026-12-07
depends: []
upstream: null
---

# 调研：被拒修复的恢复路径（P-307）

## 1. 问题（P-305 缺口 C-3）

拦截机制已经生效，但「拦截之后」没有恢复：

1. 入口候选被 `_new_contract_issues` 拒绝时，直接 `return files`，保留的旧 `main.py` 本身已经不满足契约（缺 `__main__` 守卫、缺 `METRIC_DEF`），于是入口停在无效状态；
2. 大文件符号修复的块编辑失败（截断/协议违规）后直接结束该文件，`data.py` 的缺失符号没有第二次机会。

## 2. B 站证据

- p304 00:44：`entrypoint candidate rejected before write ([call_site] ...) — keeping the previous main.py`，随后 `main.py` 继续报 `entrypoint_contract`；
- p304 收口阶段：`large symbol repair for data.py produced no usable edit (truncated_after_escalation)`，符号修复终止；
- p301 同形态：Review 后 `main.py` 丢守卫，阶段级重生成再被拒。

## 3. 外部证据

- Xia et al., arXiv:2407.01489（Agentless）：补丁必须经过验证，失败应回退而不是留在半成品状态。
- Aider 基准：弱模型整文件成功率显著低于「小步输出 + 机械拼接」；按符号输出可把回复压到不易截断的规模。
- SWE-agent（arXiv:2405.15793）：编辑失败后立即回退并使用更小的编辑单元重试。

## 4. 约束

- 恢复必须确定性：只能用 `patch_entrypoint_guard` / `synthesize_entrypoint` 与 AST 校验，不能让模型自由重写整个入口。
- 恢复结果必须再次通过同一套契约检查，不能绕过门禁。
- 符号切片只能追加新定义，不得改写既有字节。

## 5. 验收

| ID | 判据 |
|---|---|
| R-1 | 入口候选被拒后，若可确定性恢复，写入的 `main.py` 满足 `entrypoint_issues` |
| R-2 | 无法恢复时保持原行为（不写坏文件） |
| R-3 | 大文件块编辑失败后按符号重试，成功则返回可编译全文 |
| R-4 | 切片回复定义错名字时返回 None，不污染文件 |

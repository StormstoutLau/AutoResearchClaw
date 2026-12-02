---
id: arc-stage10-entrypoint-silent-handler-DESIGN
type: design
version: 1.0
status: verified
date: 2026-12-02
depends: [arc-stage10-entrypoint-silent-handler-RESEARCH]
upstream: arc-stage10-entrypoint-silent-handler-RESEARCH
---

# 设计：Stage 10 入口契约静默异常（P-263）

## 1. 决策

| ID | 决策 | 被拒替代 | 理由 |
|---|---|---|---|
| D-1 | `entrypoint_issues` 复用 `metric_scan.scan_source`，把 severity=fail 的发现转为契约 issue | 在入口契约里重写一套 AST 规则 | 两处规则会漂移；扫描门是最终裁决者，复用保证一致 |
| D-2 | issue 文本包含行号、code、修法与 `WARN:` 要求 | 只报"有静默异常" | 重生成提示需要可操作方向 |
| D-3 | 保持窄异常 `pass` 为 warn，不进入入口契约 | 所有 `except: pass` 一律拒绝 | 窄异常可能保护可选 import，误杀会破坏正常代码 |
| D-4 | 入口生成提示新增第 11 条：禁止 `except Exception: pass`、裸 `except: pass`、常量 fallback，要求显式 fallback + `WARN:` | 只靠静态拒绝 | 先降低首轮候选触发率，静态检查兜底 |
| D-5 | 复用既有 `_generate_entrypoint` / `_new_contract_issues` 拒绝与重试路径 | 新增独立修复轮 | 候选拒绝已有 2 次尝试与符号契约保护 |
| D-6 | 不改 `metric_scan` 规则、severity、开关与门顺序 | 放宽扫描门 | 静默失败必须继续硬拒绝 |

## 2. 接口

```python
# researchclaw/pipeline/entrypoint_contract.py
def entrypoint_issues(main_code: str) -> list[str]:  # 新增 silent_failure 项

# 复用
from researchclaw.pipeline.metric_scan import scan_source
```

## 3. 行为

```text
entrypoint_issues(main.py)
  → 语法 / __main__ guard / METRIC_DEF
  → metric_scan.scan_source(main.py) 的 hard findings
      → silent_except_pass / silent_fallback_return 转为 issue
      → 候选被 _generate_entrypoint 拒绝并重试
      → 仍失败则 synthesize_entrypoint 的干净模板兜底
  → 写入后 metric_scan 门保持一致（不再出现意外 fail）
```

## 4. 非目标

- 不修改 `metric_scan` 的判定、severity 与 `stage10_metric_contract` 开关。
- 不修改数据入口、探针、monitor 与 Stage 11/12。
- 不在本批重跑完整 Stage 10-12。

## 5. 验收

见 [RESEARCH §4](./RESEARCH.md) A-1..A-7。

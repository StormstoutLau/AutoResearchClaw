---
id: arc-entrypoint-recovery-IMPLEMENTATION
type: design
version: 1.0
status: verified
date: 2026-12-07
depends: [arc-entrypoint-recovery-DESIGN]
upstream: arc-entrypoint-recovery-DESIGN
---

# 实施：P-321 改动清单

## 1. 代码

| 文件 | 内容 |
|---|---|
| `researchclaw/pipeline/entrypoint_contract.py` | 新增 `strip_entrypoint_marker`（剥离 `main.py:`/`filename: main.py` 等前导标记）；新增 `annotate_silent_handlers`（向静默单语句处理器插入 WARN，支持内联拆分，改写后必须可解析） |
| `researchclaw/pipeline/stage_impls/_code_generation.py` | `_generate_entrypoint` 首轮携带当前契约问题、语法错误时剥离标记、拒收日志带首行；`_ensure_entrypoint` 增加磁盘对账与静默处理器确定性修复；退出门改为内存/磁盘择少、平票取磁盘 |
| `tests/test_p321_entrypoint_recovery.py`（新增） | 12 例：多行/内联静默处理器、干净与不可解析返回 None、标记剥离三例、磁盘采用、磁盘采用+静默修复、较差磁盘不采用、标记回复被接受、首轮问题注入 |
| `tests/test_entrypoint_contract.py` | 原「静默处理器触发重生成」改为「确定性标注、零 LLM 调用」 |
| `spec/arc-entrypoint-recovery/` | 本批四文档 |

无新增依赖：仅用既有 `ast` 与 `metric_scan`。

## 2. 行为变化

1. 内存 `main.py` 落后于磁盘时，入口修复先采用磁盘版（不新增问题、不丢蓝图符号）。
2. 静默异常处理器被确定性补上 `WARN:` 行，不再消耗 LLM 轮次；返回/控制流不变。
3. 入口生成首轮提示包含当前文件的契约问题，可针对性修复。
4. `main.py:` 等前导标记不再导致 `invalid syntax (line 1)`；被拒候选记录首行。
5. 退出门以“问题更少”为准，平票取 `experiment/main.py`，与 Stage 12 执行对象一致。

## 3. 验证

- 定向 `tests/test_p321_entrypoint_recovery.py` + `tests/test_entrypoint_contract.py`：58 passed。
- 相关回归（入口契约、截断、生成预算、蓝图 YAML、P-318、P-320）：161 passed。
- 全量 `pytest tests -q`：见 CHECKLIST。
- 门禁：见 CHECKLIST。

## 4. 边界

- 未改变写入时序与 Review 合并逻辑。
- 未处理窄异常处理器的 `warn` 级 finding（原本就不阻断）。
- 原始入口回复未持久化，Q-4 仅以变体修复与首行日志收敛；不声称已完全复现。

## 5. 后续

- 合并后部署 B 站并重跑 Stage 10：预期 `CONDITIONS` 误报消失（P-320），入口阶段改为磁盘对账 + 静默处理器标注，不再因内存陈旧而失败。

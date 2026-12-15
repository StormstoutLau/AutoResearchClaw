---
id: arc-stage10-skills-overlay-IMPLEMENTATION
type: design
version: 1.0
status: verified
date: 2026-12-16
depends: [arc-stage10-skills-overlay-DESIGN]
upstream: arc-stage10-skills-overlay-DESIGN
---

# 实施：Stage 10 技能 overlay

> **Spec 步骤**：T1。

## 1. 改动清单

| # | 文件 | 位置 | 改动 |
|---|---|---|---|
| 1 | `researchclaw/config.py` | L747-752 | 新增 `stage10_skills_overlay: bool = True`、`stage10_skills_max_chars: int = 1200` |
| 2 | 同上 | L1789-1792 | 解析：`bool(...)` + `max(0, min(8000, _safe_int(..., 1200)))` |
| 3 | `researchclaw/pipeline/code_agent.py` | L110-123 | 新增模块级纯函数 `_compose_module_prompt_parts(base_user, contract_block, overlay)` |
| 4 | 同上 | L505-508 / L533-537 | `__init__` 增 `skills_overlay: str = ""` 并存入 `self._skills_overlay` |
| 5 | 同上 | L2023-2032 | 单文件 prompt 改用拼接函数；两段皆空时返回**原对象** |
| 6 | `researchclaw/pipeline/stage_impls/_code_generation.py` | L2643-2677 | 新增 `_stage10_skills_overlay(run_dir, config)`：开关 → 调 builder → 截断 → 异常吞掉 |
| 7 | 同上 | L3264-3279 | `_CodeAgent(...)` 构造前计算 overlay 并记录字符数，传入 `skills_overlay=` |
| 8 | `tests/test_p358_stage10_skills_overlay.py` | 新增 | 8 例 |

未改动：`_helpers._get_evolution_overlay`、`skills/*`、`mcp/inbound`、任何门禁与 evidence 语义。

## 2. 关键实现

```python
def _stage10_skills_overlay(run_dir: Path, config: RCConfig) -> str:
    if not bool(getattr(config.experiment, "stage10_skills_overlay", True)):
        return ""
    try:
        from researchclaw.pipeline._helpers import _get_evolution_overlay
        text = _get_evolution_overlay(
            run_dir, "code_generation",
            config=config, topic=str(getattr(config.research, "topic", "") or ""),
        )
    except Exception:
        logger.debug("Stage 10: skills overlay unavailable", exc_info=True)
        return ""
    if not text:
        return ""
    limit = max(0, int(getattr(config.experiment, "stage10_skills_max_chars", 1200) or 0))
    if limit and len(text) > limit:
        text = text[:limit] + "\n… (skills overlay truncated)"
    return text
```

## 3. 测试读数

| 套件 | 结果 |
|---|---|
| `tests/test_p358_stage10_skills_overlay.py`（新增 8 例） | **8 passed**，0.40 s |
| Stage 10 全套（code_agent + p330/p332/p334/p337/p340/p342/p343/p344/p345/p346/p348 + p358） | **189 passed**，4.17 s |
| 配置与执行器（`test_rc_executor` + `test_packaging`） | **219 passed**，153.96 s |

## 4. 与 B-35 分级的对应

| B-35 级别 | 本批覆盖 |
|---|---|
| P1「skills overlay 接入 CodeAgent（蓝图 + 单文件 prompt）」 | **单文件 prompt 已接**；蓝图 prompt 未接（见 O-1） |
| P0「`GITHUB_TOKEN`」 | 未做（需部署站凭据） |
| P2「文献摘要注入蓝图」/ P3「tool-calling 循环」 | 未做；P3 的循环已由 P-313 接线，非本批 |

## 5. 回退

删除两个配置项、`_stage10_skills_overlay`、`skills_overlay` 参数与 8 个测试用例即可完全回退；拼接函数在两段皆空时返回原对象，故回退后 prompt 逐字节不变。无数据迁移、无新增依赖。

## 6. 追加批次 P-359（关闭 O-1：蓝图 prompt 注入）

> 触发：P-358 的 CHECKLIST O-1 登记「蓝图 prompt 未接」——B-35 P1 原文要求「蓝图 + 单文件」两处。

| # | 文件 | 位置 | 改动 |
|---|---|---|---|
| 1 | `researchclaw/pipeline/code_agent.py` | L745-756 | `_phase1_blueprint` 在 domain context 之后、`_chat_with_ladder` 之前，用同一个 `_compose_module_prompt_parts(sp.user, "", self._skills_overlay)` 追加；结果与原文相同则**不重建** prompt 对象 |
| 2 | `tests/test_p358_stage10_skills_overlay.py` | 新增 1 例 | 静态守卫：`_phase1_blueprint` 源码须引用 `self._skills_overlay` 与 `_compose_module_prompt_parts`，且调用顺序在 `_chat_with_ladder` **之前** |

**为何用静态守卫而非端到端**：跑完整 `_phase1_blueprint` 需要合法蓝图响应与齐全的 agent config（`_cfg.sequential_generation` 等），会把测试变成对 harness 的验证；拼接行为已由 8 例覆盖，守卫只防接线回退（同 P-338 `exp_dir` 守卫的先例）。

**为何不改蓝图缓存键**：`_blueprint_inputs_digest(topic, exp_plan, metric)` 不含 overlay。若纳入，技能库任何变动都会使历史 run 的蓝图失效并重跑 Phase 1。选择保守一致（同 O-2）：技能在**新 run** 生效，resume 沿用旧蓝图，但 Phase 2 逐文件 prompt 仍带 overlay。

**读数**：`test_p358` **9 passed**（8 + 1）；Stage 10 全套（code_agent + p330/p332/p334/p337/p340/p342/p344/p345/p346/p348 + p358）**184 passed**。

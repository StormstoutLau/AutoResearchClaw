---
id: arc-stage10-resume-handoff-context-IMPLEMENTATION
type: design
version: 1.0
status: verified
date: 2026-12-03
depends: [arc-stage10-resume-handoff-context-DESIGN]
upstream: arc-stage10-resume-handoff-context-DESIGN
---

# 实施：Stage 10 上下文压缩与结构化续跑（P-266）

## 1. 交付

| 文件 | 内容 |
|---|---|
| `researchclaw/pipeline/handoff.py` | 派生 `handoff.json`：`build_handoff` / `write_handoff` / `load_handoff` / `render_resume_brief`；列表有界、不含 issue 原文 |
| `researchclaw/pipeline/executor.py` | 写完 `stage_health.json` 后仅对 Stage 10 调 `write_handoff`（best-effort） |
| `researchclaw/pipeline/code_agent.py` | 续跑加载、`_try_resume_module`（复用 `should_skip`）、`_fit_module_prompt`（确定性压缩）、`context_budget.json` |
| `researchclaw/config.py` | `CodeAgentConfig.resume_from_journal=True`、`context_compress_ratio=0.7` 及 loader |
| `tests/test_resume_handoff.py` | handoff 派生/简报/续跑命中与 miss/压缩阈值 8 例 |

## 2. 实现要点

- **派生而非记录**：`build_handoff` 只读 `steps.jsonl`、`attempt_summary.json` 与
  `architecture_spec.yaml`；删除 `handoff.json` 后下一次写入可无损重建。
- **事实边界**：`failed_attempts` 仅保留 `round/phase/outcome/files/truncated`，
  测试断言序列化结果不含 issue 文本。
- **复用判定**：`_try_resume_module` 先 `last_done` 再 `should_skip`，
  `inputs_digest` 沿用 `hash(file_spec_str + "\n---\n" + dep_code)`，
  与写入端完全一致；任一摘要/版本变化即 miss。
- **压缩顺序**：依赖代码 → 签名摘要（复用 `_build_code_summary`），
  仍超 `budget` 才 middle-truncate blueprint；最后仍超则抛 `context_overflow`。
- **可观测**：压缩事件写 `context_budget.json`（file/before/after/action/budget）。
- **开关**：`resume_from_journal=False` 或 `context_compress_ratio=0` 回到旧行为。

## 3. 测试

```text
python -m pytest tests/test_resume_handoff.py tests/test_step_journal.py -q
python -m pytest tests/test_code_agent.py tests/test_rc_config.py tests/test_rc_executor.py -q
```

结果见 CHECKLIST §1。

## 4. 边界

- 未引入 LLM 摘要或跨阶段记忆。
- 未修改输出侧预算阶梯、monitor 构造契约与门禁顺序。
- 未重跑完整 Stage 10-12；合并部署后另行执行。

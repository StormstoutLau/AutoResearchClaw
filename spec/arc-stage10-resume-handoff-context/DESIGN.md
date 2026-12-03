---
id: arc-stage10-resume-handoff-context-DESIGN
type: design
version: 1.0
status: verified
date: 2026-12-03
depends: [arc-stage10-resume-handoff-context-RESEARCH]
upstream: arc-stage10-resume-handoff-context-RESEARCH
---

# 设计：Stage 10 上下文压缩与结构化续跑（P-266）

## 1. 决策

| ID | 决策 | 被拒替代 | 理由 |
|---|---|---|---|
| D-1 | 新增 `pipeline/handoff.py`，从 `steps.jsonl` + `attempt_summary.json` + `architecture_spec.yaml` **派生** `stage_dir/handoff.json` | 新增可写的 `handoff.md` | `steps.jsonl` 已是真值，第二份可写记录会漂移；`spec/arc-stage10-intra-stage-checkpoint` D-12 明确不引入 handoff.md |
| D-2 | executor 在写完 `stage_health.json` 后，仅对 Stage 10 调用 `write_handoff`，失败不影响阶段结果 | 每阶段都写 | 只有 Stage 10 在阶段内长时间运行并可能重入 |
| D-3 | handoff 只复制事实：step_id/variant/seq/files、failed round 的 phase/outcome/files/truncated、pending_files | 复制 issue 文本 | P-236「Feedback That Backfires」：回放旧报错会锚定错误修法 |
| D-4 | 顺序生成前加载 journal；`generate_file:<file>` 的 done 记录经 `should_skip` 校验命中则直接复用磁盘文件，跳过模型调用 | 每次重跑全部重生成 | `should_skip` 已校验 status/truncated/inputs/code_version/prompt_version/磁盘摘要 |
| D-5 | 单模块 prompt 超过 `context_compress_ratio × prompt_budget_chars`（默认 0.7）时：先依赖代码降级为签名摘要，再必要时 middle-truncate blueprint；仍超预算则显式失败 | 交给 provider 硬截断 / 默认 LLM 摘要 | 无摘要收益证据（arXiv 2605.18854），确定性压缩可复现且不增 token |
| D-6 | 续跑与压缩均可在 `CodeAgentConfig` 关闭（`resume_from_journal` / `context_compress_ratio=0`） | 无开关 | 兼容严格 provider 与排障 |

## 2. 接口

```python
# pipeline/handoff.py
build_handoff(stage_dir, *, stage_id, status, artifacts) -> dict
write_handoff(...) -> dict | None      # 原子写，best-effort
load_handoff(stage_dir) -> dict | None
render_resume_brief(handoff, *, limit_chars=1500) -> str   # 事实型简报

# code_agent.py
CodeAgent._load_resume_context()            # 每阶段一次
CodeAgent._try_resume_module(name, *, inputs_digest, prompt_version) -> str | None
CodeAgent._fit_module_prompt(sp, *, file_name, deps, code_memory, build, arch_spec)
```

## 3. 数据流

```text
Stage 10 结束
  └─ executor: _write_stage_meta → stage_health.json → write_handoff (仅 Stage 10)
        └─ handoff.json = f(steps.jsonl, attempt_summary.json, architecture_spec.yaml)

Stage 10 重跑（attempt k>1）
  ├─ _load_resume_context(): handoff → RESUME BRIEF（事实）
  ├─ 逐文件：inputs_digest = hash(file_spec + dep_code)
  │     ├─ should_skip 命中 → 读 experiment/<file> 复用，不调用模型
  │     └─ 未命中 → 构建 prompt
  │           ├─ > 0.7×budget → 依赖降级签名 → 必要时裁剪 blueprint
  │           ├─ 仍 > budget → RuntimeError(context_overflow)
  │           └─ 写 context_budget.json（before/after/action）
  └─ 生成结果与跳过文件一起返回，quarantine 以 keep=set(files) 保留复用文件
```

## 4. 非目标

- 不引入 LLM 摘要、跨阶段记忆或向量检索。
- 不改输出阶梯、构造契约与门禁顺序。
- 不改变 `steps.jsonl` 的 append-only 与 digest-only 不变式。

## 5. 验收

见 [RESEARCH §6](./RESEARCH.md) A-1..A-7。

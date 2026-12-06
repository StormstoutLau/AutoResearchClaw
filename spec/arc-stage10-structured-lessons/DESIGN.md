---
id: arc-stage10-structured-lessons-DESIGN
type: design
version: 1.0
status: verified
date: 2026-12-07
depends: [arc-stage10-structured-lessons-RESEARCH]
upstream: arc-stage10-structured-lessons-RESEARCH
---

# 设计：失败点写入与 run 内回灌（P-306）

## 1. 决策

| ID | 决策 | 理由 |
|---|---|---|
| D-306-1 | `LessonEntry` 增加 `files: list[str]`、`symbol`、`gate`、`repair_action`，均为可选默认空 | 向后兼容旧 JSONL；结构化证据可被机械读取 |
| D-306-2 | 新增 `record_stage_lesson(run_dir, stage_num, status, error, gate, repair_action, source_files)` | 失败点直接写盘，不依赖 run 结束 |
| D-306-3 | runner 在 FAILED 与 BLOCKED_APPROVAL 分支调用；异常仅记录 debug 日志 | 不影响流水线，覆盖单阶段 run |
| D-306-4 | CodeAgent 硬校验报 CRITICAL 时立即记录（gate 取 `[...]` 前缀） | 修复轮可读本 run 失败，而不是重复发现 |
| D-306-5 | 新增 `_run_lessons_summary(run_dir)`，取最近 5 条 Stage 10 记录，拼进 `code_repair` 提示（普通修复与探针修复） | 最小注入面，不污染块编辑协议 |
| D-306-6 | 状态判定用白名单（failed/blocked/error），done 不记录 | 避免噪声条目 |

## 2. 数据形态

```json
{
  "stage_name": "code_generation",
  "stage_num": 10,
  "category": "experiment",
  "severity": "error",
  "description": "Stage code_generation hard_validation_failed: ...",
  "timestamp": "2026-12-07T01:40:00+00:00",
  "files": ["models.py"],
  "symbol": "_history_dict",
  "gate": "hard_validation",
  "repair_action": "deterministic_then_llm"
}
```

## 3. 边界

- 进程被 SIGKILL 时无法记录（超出本批范围，属运行器信号处理）。
- 探针修复的块编辑路径不注入摘要，避免破坏 `@@EDIT` 协议。
- 不改变 `query_for_stage` 的排序逻辑。

## 4. 验收

见 [CHECKLIST](./CHECKLIST.md)。

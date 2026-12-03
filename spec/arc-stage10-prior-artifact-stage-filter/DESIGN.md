---
id: arc-stage10-prior-artifact-stage-filter-DESIGN
type: design
version: 1.0
status: verified
date: 2026-12-03
depends: [arc-stage10-prior-artifact-stage-filter-RESEARCH]
upstream: arc-stage10-prior-artifact-stage-filter-RESEARCH
---

# 设计：Stage 12 读取归档实验目录（P-269）

## 1. 决策

| ID | 决策 | 被拒替代 | 理由 |
|---|---|---|---|
| D-1 | 新增 `_STAGE_DIR_RE = ^stage-\d+(?:_v\d+)?$` 与 `_canonical_stage_dirs(run_dir)`；只返回目录且名称匹配的候选 | 在排序 key 里把 `.bak-` 降权 | 降权仍会把归档当兜底；正确语义是“归档不参与查询” |
| D-2 | `_read_prior_artifact` 与 `_find_prior_file` 均改用 `_canonical_stage_dirs` | 只修目录读取分支 | 两个入口共用同一选择逻辑，避免行为漂移 |
| D-3 | 保留 `stage-NN_vM` 版本快照支持 | 只接受 `stage-\d+` | collider 增量快照与 R14-2 依赖版本目录 |
| D-4 | 不改 `_stage_sort_key` 的排序语义 | 同时调整版本优先级 | 本轮只修“候选集合”，不改变同阶段内的既有选择顺序 |
| D-5 | 新增 8 个定向用例覆盖目录/文件/版本/缺失 | 只测 `_read_prior_artifact` | `_find_prior_file` 是独立入口，必须单独锁定 |

## 2. 接口

```python
# _helpers.py
_STAGE_DIR_RE = re.compile(r"^stage-\d+(?:_v\d+)?$")
_canonical_stage_dirs(run_dir: Path) -> list[Path]
_read_prior_artifact(run_dir, filename)   # 候选集改为 _canonical_stage_dirs
_find_prior_file(run_dir, filename)       # 同上
```

## 3. 行为

```text
run_dir/
  stage-10/experiment/...                 ← 选中
  stage-10.bak-p242/experiment/...        ← 排除
  stage-10.p242-data-entry-fail/...       ← 排除
  stage-12.bak-p192/...                   ← 排除
  stage-13_v1/...                         ← 保留（版本快照）
```

## 4. 非目标

- 不改版本快照之间的优先级语义。
- 不改 `_review_publish` / `hitl` 等其他 `glob("stage-*")` 调用点。
- 不在本批重跑完整 Stage 10-12。

## 5. 验收

见 [RESEARCH §6](./RESEARCH.md) A-1..A-6。

# B-11 验收登记：Stage 10-12 现场复跑与 B-28 终验（2026-12-15）

> **性质**：Layer-0 取证登记，零代码 / 零门禁变更。
> **范围**：C 站（`seaviv`，`<C_STATION_HOST>`）`~/arc-runs/g7-baseline-p346` 与 `~/arc-runs/g7-baseline-p343`；部署源码 `~/arc-p348-src`（venv 解析到该树，非 git 仓库）。
> **目的**：按总纲 §3.2 B-11 的触发条件逐段取证 Stage 10 / 11 / 12 的现场读数，显式登记代码身份偏差，并据此终验 B-28。

---

## 0. 结论摘要

1. **B-11 → done**：触发条件要求的 `code_agent_log.json`、`experiment/`、`stage-12/runs/run-1.json` 三项证据均已取到；Stage 10 / 11 / 12 三段各有现场读数。
2. **B-28 → done**：当前代码（p343）`truncated_true=0`，部分覆盖由 `late_write_rejected` 6 次 + `repair_rolled_back` 2 次拦截；历史产物（p346）虽出现 1 条截断，但覆盖被守卫拒绝（`main.py` 7978 B → 1954 B 未落盘）。
3. **四项偏差必须随验收一起登记**（§4 D-1..D-4）：p346 的 Stage 10 产物代码身份 `0.5.0+790cf6e8` 无法在当前 HEAD 复现；manifest 曾被人工改写；`code_version` 守卫只覆盖两个文件（存在盲区）；Stage 10 的当前代码通过依赖部署机偏离（`PROBE_REPAIR_ROUNDS=5`）。
4. **新增 B-41（open）**：登记部署偏离处置与守卫盲区，避免下一次 Stage 10 重跑或 A7-1 启动时重复踩坑。

## 1. 验收口径

B-11 原文触发条件为「运行结束后拉取 `code_agent_log.json`、`experiment/`、`stage-12/runs/run-1.json`」。本次按三段分别取证，并对每段标注**代码身份**，避免把「历史产物」误记为「当前代码的现场复跑」。

## 2. 三段证据

### 2.1 Stage 10 —— 当前代码（p343，C 站）

| 项 | 读数 |
|---|---|
| `stage_verdict.json` | `status=done` / `verdict=pass` / `exit_class=ok`；6 gates（alignment / metric_scan / smoke / probe / entrypoint / evidence）全 pass |
| 成本 | `elapsed_sec=3746.216`、`tokens=47878352`、`attempts=29`、`repair.rounds=18` |
| `repair_trace.jsonl` | 17 行：`late_write_rejected` 6、`entrypoint_checkpoint_saved` 1、`validation_failed` 2、`repair_request` 3、`repair_accepted` 1、`repair_rolled_back` 2、`repair_stalled` 1、`project_repair` 1、`alignment_recheck_failed` 1；`truncated_true=0` |
| 时间范围 | `2026-12-14T17:00:10+00:00` → `2026-12-14T17:30:42+00:00` |
| 代码身份 | `deploy_manifest.json` `code_version=0.5.0+ae30a689`，`patched_for="P-343 Tier2 attempt3: probe repair rounds=5, thinking=4096, pylint installed"` |

### 2.2 Stage 10 —— 历史产物（p346，来自 B 站）

| 项 | 读数 |
|---|---|
| `stage_verdict.json` | `status=done` / `verdict=pass` / `exit_class=ok`；7 gates（含 `grant`）全 pass；`elapsed_sec=2860.879`、`tokens=46058037`、`attempts=26` |
| 修复 | `accepted=[models.py, methods.py, main.py]`、`rejected=[]`、`rounds=13`、`last_reason=truncated` |
| `code_agent_log.json` | 2345.4 s、17 LLM calls、1 sandbox run、`review_rounds=2`、`best_score=1.0`；蓝图截断 3 次（32768 → 65536 → compact → segmented）；YAML parse error 3 次后 `Segmented blueprint adopted`；canonical 蓝图 2301 chars |
| 守卫 | `late_write_guard.json` 1 条：`main.py` `before_bytes=7978` → `after_bytes=1954`，`reason=contract_regression`，`ts=2026-12-09T21:21:07+00:00`；`late_rewrite_guard.json`：`data.py` `syntax_regression` + `symbol_regression`（6099 → 5949 B） |
| `repair_trace.jsonl` | 13 行：`late_write_rejected` 1、`entrypoint_checkpoint_saved` 1、`validation_failed` 3、`repair_request` 3、`repair_accepted` 3、`ablation_repair` 1（`truncated=true`）、`alignment_recheck_failed` 1 |
| 时间范围 | `2026-12-09T21:21:07+00:00` → `2026-12-09T21:30:21+00:00`（B 站现场） |
| 指标 | `metric_source.json` 三来源一致 `Change-point detection F1 score`；`entrypoint_last_good.py` L210 打印全名 |
| 代码身份 | `deploy_manifest.json` `code_version=0.5.0+790cf6e8`，`patched_for="P-348 acceptance: Stage 12 re-run on arc-p348-src"` |
| 复制痕迹 | `stage-10/` 全部文件 mtime 均为 `2026-12-14 20:14`（整目录复制，非 C 站现场生成） |

### 2.3 Stage 11（p346）

`status=done` / `verdict=pass` / `exit_class=ok`；`elapsed_sec=58.364`、`attempts=3`、`tokens=16343`、`gates=[]`、产物 `schedule.json`。

### 2.4 Stage 12（p346，C 站复验）

| 项 | 读数 |
|---|---|
| `stage_verdict.json` | `status=done` / `verdict=pass` / `exit_class=ok`；`metric_contract` gate 3 条全 pass；`elapsed_sec=8.111`、`tokens=0`、`attempts=9` |
| `runs/run-1.json` | `mode=sandbox`、`status=completed`、`returncode=0`、`elapsed_sec=8.004`、`timed_out=false`；144 个带 tag 指标值（顶层 `f1=0.0`，为负结果而非管线故障） |
| `checkpoint.json` | `last_completed_stage=12` / `EXPERIMENT_RUN`，`2026-12-14T12:14:44+00:00` |
| `lease.json` | `released=true`，`expires_at=2026-12-14T12:14:44+00:00`（不阻塞续跑） |
| `config.yaml` | `experiment.cli_agent.provider=llm`（Stage 13 无外部 CLI 依赖） |

## 3. 代码身份核查

| 项 | 实测 |
|---|---|
| 部署树 | `~/arc-p348-src` 非 git 仓库；venv 解析 `researchclaw` → `/home/scott-lau/arc-p348-src/researchclaw/__init__.py` |
| `ARC_DEPLOY_COMMIT` | 空 |
| 当前 `code_version()` | `0.5.0+ae30a689` |
| 将 `PROBE_REPAIR_ROUNDS` 5 → 3 后重算 | **`0.5.0+64cc3057`**（≠ manifest 记录的 `790cf6e8`） |
| `code_agent.py` | 与本地 HEAD sha256 相同（`52d21359…`） |
| `_code_generation.py` | 与本地 HEAD 仅差 L181 `PROBE_REPAIR_ROUNDS 3 → 5`（`diff -u --strip-trailing-cr` 单 hunk） |
| `codegen_evidence.py` | 与本地 HEAD 无差异（`diff` 空；sha256 差异仅来自 CRLF/LF） |
| 文件 mtime | `code_agent.py` 12-10 12:47、`codegen_evidence.py` 12-13 01:12、`metric_contract.py` 12-13 02:20、`_code_generation.py` 12-15 00:28 |
| 仓库提交 | `097bf60`（2026-12-10 12:44:07 +0800）`feat(P-341..P-346): harden Stage 10 entrypoint, probe and symbol recovery` |
| digest 覆盖面 | `_VERSION_FILES = ("code_agent.py", "stage_impls/_code_generation.py")` |

由此还原的时间线：12-09/12-10 部署 → digest `790cf6e8`；12-13 仅更新 `codegen_evidence.py` / `metric_contract.py`（**不在 digest 内**）→ digest 不变，故 12-14 的 Stage 12 复验能通过守卫；12-15 00:28 同步 `_code_generation.py` 并改 `PROBE_REPAIR_ROUNDS=5` → digest 变 `ae30a689`，同时 p343 的 manifest 由 `790cf6e8` 被改写为 `ae30a689`（备份 `deploy_manifest.bak-attempt3-pre.json` 为证）。

## 4. 偏差登记

| ID | 偏差 | 证据 | 影响 |
|---|---|---|---|
| **D-1** | p346 的 Stage 10 产物代码身份 `0.5.0+790cf6e8` **不可在当前 HEAD 复现** | 当前 `ae30a689`；即使回退 `PROBE_REPAIR_ROUNDS=3` 也为 `64cc3057` | B-11 的 Stage 10 证据只能引用 p343；p346 只能作为历史产物 |
| **D-2** | manifest 曾被人工改写 | `deploy_manifest.bak-attempt3-pre.json`（`790cf6e8`）→ 现 `ae30a689`；p346 manifest 带 `patched_for` 人工注释 | 守卫在该次 resume 中被绕过，须在验收中显式声明 |
| **D-3** | `code_version` 守卫存在盲区 | digest 只覆盖 `code_agent.py` + `_code_generation.py`；P-343 解析器（`codegen_evidence.py`）与 P-348 Stage 12 接线（`metric_contract.py` 等）均不参与 | **manifest 匹配 ≠ 产物由当前代码生成**，B-11 的「现场复验」含义被削弱 |
| **D-4** | Stage 10 的当前代码通过依赖部署机偏离 | `PROBE_REPAIR_ROUNDS=5`（仓库默认 3）、thinking 4096、pylint 4.1.5 | 仓库默认配置下的 Stage 10 端到端通过**未验证** |

## 5. B-28 终验

B-28 判据：Stage 10 repair/review-fix 的**截断**与**部分覆盖**（P-190 已修）。

| 现场 | 截断 | 部分覆盖拦截 |
|---|---|---|
| 当前代码（p343） | `truncated_true=0` | `late_write_rejected` 6 次 + `repair_rolled_back` 2 次 |
| 历史产物（p346） | `ablation_repair` `truncated=true` 1 条 | `late_write_guard` 拒绝 `main.py` 7978 → 1954 B（未落盘）；`records_with_rejected=0` |

**结论**：缺陷在当前代码下未复现，历史产物中的截断亦未导致部分覆盖 → **B-28 终验通过**。残留风险（默认 `rounds=3` 下是否复现）转 B-41。

## 6. 结论与未决项

- **B-11 → done**（三段证据齐备，偏差 D-1..D-4 随验收登记）。
- **B-28 → done**（终验通过）。
- **B-41（open）**：部署偏离 `PROBE_REPAIR_ROUNDS=5` 的处置（固化入库需 spec + 测试，或明确接受默认 3 下的失败风险）+ `code_version` 守卫盲区（是否把 `codegen_evidence.py` 等纳入 digest）+ manifest 改写的替代流程（建议移走 manifest 由 `ensure_manifest` 重建，而非手改）。

## 7. 可重放命令

```bash
# 三段证据
cat ~/arc-runs/g7-baseline-p346/stage-10/code_agent_log.json
cat ~/arc-runs/g7-baseline-p346/stage-10/stage_verdict.json
cat ~/arc-runs/g7-baseline-p346/stage-11/stage_verdict.json
cat ~/arc-runs/g7-baseline-p346/stage-12/stage_verdict.json
cat ~/arc-runs/g7-baseline-p346/stage-12/runs/run-1.json
cat ~/arc-runs/g7-baseline-p346/stage-10/late_write_guard.json
cat ~/arc-runs/g7-baseline-p346/stage-10/late_rewrite_guard.json

# 代码身份
cat ~/arc-runs/g7-baseline-p346/deploy_manifest.json
cat ~/arc-runs/g7-baseline-p343/deploy_manifest.json
cat ~/arc-runs/g7-baseline-p343/deploy_manifest.bak-attempt3-pre.json
cd ~/arc-p348-src && ~/arc-venv/bin/python -c "from researchclaw.pipeline.repro_manifest import code_version; print(code_version())"
grep -n PROBE_REPAIR_ROUNDS ~/arc-p348-src/researchclaw/pipeline/stage_impls/_code_generation.py
```

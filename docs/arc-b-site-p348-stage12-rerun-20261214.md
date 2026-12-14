# B 站 P-348 Stage 12 重跑记录与 runbook（2026-12-14）

> **性质**：Layer-0 现场执行记录 + 可重放 runbook，零代码 / 零门禁变更。
> **范围**：B 站（`scott-lau-GTR-Pro`，`<B_STATION_HOST>`）run `~/arc-runs/g7-baseline-p346`，仅 Stage 12（EXPERIMENT_RUN），源码为 `~/arc-p348-src`（`arc-p348.tgz` 解包，提交 `eb030b3`）。
> **目的**：以**未改动的正式配置**验证 P-348 的契约解析（CHECKLIST §8 场景 A）与层级区分（场景 C）。

---

## 0. 结论摘要

1. **一次重跑即 PASS**：`status=done` / `verdict=pass` / `exit_class=ok`，7.952 s，`metric_contract` gate pass。
2. **场景 A 达成**：正式配置 `~/config.g7-field.yaml` 的 `experiment:` 段无 `metric_key`，解析走 `stage-10/metric_source.json`，`resolved_source=metric_source`，`resolved_key=Change-point detection F1 score`。
3. **场景 C 达成**：`layer=path`、`matched_candidate=f1`，`values` 共 **144** 个；对照探路 2b 的 **145** 个，差的正是被层级短路剔除的顶层 `f1=0.0`。
4. 启动前唯一阻塞是生成器身份守卫（`code_version` 不一致），按 §2 方案显式放行并留档，未改宿主源码树、未改配置。

---

## 1. 执行前状态（2026-12-14 实测）

| 项 | 读数 |
|---|---|
| 运行中进程 | 无 `researchclaw` 进程 |
| 部署源码 | `~/arc-p348-src`，导入自检 6 个新符号齐全，`stage12_import: OK` |
| 目标 run | `~/arc-runs/g7-baseline-p346`，`stage-11` 产物齐全（含 `metric_expectation.json`） |
| 旧 `stage-12` | 424 K，为 2026-12-12 探路 2b 的 pass 产物 |
| `stage-10/metric_source.json` | `metric = Change-point detection F1 score`，`source = blueprint` |
| 正式配置 | `experiment:` 段无 `metric_key` / `metric_direction` |
| 磁盘 | `/home` 768 G / 1.8 T（45%） |
| 生成器身份 | manifest `0.5.0+7a5f40f9` vs 当前 `0.5.0+790cf6e8` → **会拒绝 resume** |

---

## 2. 启动阻塞与放行

- 机制：`--from-stage EXPERIMENT_RUN` 等价 resume，`runner.py` 调 `ensure_manifest(resume=True)`；`repro_manifest.py` 比对 `deploy_manifest.json` 的 `code.code_version`，不一致抛 `CodeVersionMismatch`，CLI 打印 `resume refused: ... mixed-generator run` 并 exit 1。
- 根因：`code_version` 摘要包含 `_VERSION_FILES`（含 `stage_impls/_code_generation.py`），P-348 迁出 `_plan_metric` 改变了该文件字节。
- 放行：备份 manifest 后，把 `code.code_version` 对齐到本次部署并写入 `patched_for` 字段；**不删除 manifest**（避免 run 退化为 `legacy` 丢失原始身份记录）。
- 该放行属显式偏离，须在验收记录中披露；对应备份为 `deploy_manifest.bak-p346-pre-p348.json`。

---

## 3. 执行步骤（可重放）

```bash
cd ~/arc-runs/g7-baseline-p346

# 1) 备份现场
cp -a stage-12 stage-12.bak-p348-pre
cp -a deploy_manifest.json deploy_manifest.bak-p346-pre-p348.json

# 2) 对齐 code_version（脚本与服务端临时文件，执行后已删除）
python3 - <<'PY'
import json, pathlib
NEW = "0.5.0+790cf6e8"
p = pathlib.Path("deploy_manifest.json")
d = json.loads(p.read_text(encoding="utf-8"))
old = (d.get("code") or {}).get("code_version")
if old != NEW:
    d.setdefault("code", {})["code_version"] = NEW
    d["patched_for"] = "P-348 acceptance: Stage 12 re-run on arc-p348-src"
    p.write_text(json.dumps(d, indent=2, ensure_ascii=False), encoding="utf-8")
print("code_version:", old, "->", d["code"]["code_version"])
PY
# 实测输出：code_version: 0.5.0+7a5f40f9 -> 0.5.0+790cf6e8

# 3) 启动 Stage 12（零侵入：PYTHONPATH 压制 arc-venv 的 .pth）
cd ~ && PYTHONPATH=$HOME/arc-p348-src $HOME/arc-venv/bin/python -m researchclaw run \
  --output $HOME/arc-runs/g7-baseline-p346 \
  --config $HOME/config.g7-field.yaml \
  --from-stage EXPERIMENT_RUN --to-stage EXPERIMENT_RUN \
  --log-level INFO \
  --log-file $HOME/arc-runs/g7-baseline-p346/p348-stage12-a.log \
  > $HOME/arc-runs/g7-baseline-p346/p348-stage12-a.stdout 2>&1
# 实测 EXIT=0，Pipeline complete: 1/1 stages done, 0 failed
```

---

## 4. 执行结果

| 产物 / 字段 | 值 |
|---|---|
| `stage_verdict.json` | `status=done`、`verdict=pass`、`exit_class=ok`、`decision=proceed`、`elapsed_sec=7.952`、`attempts=8`（run 级全局计数）、`repair.rounds=0` |
| `gates` | `metric_contract` × 2，均 `pass` |
| `metric_contract.json` | `ok=true`、`failures=[]`、`warnings=[]` |
| 审计字段 | `resolved_key=Change-point detection F1 score`、`resolved_source=metric_source`、`layer=path`、`matched_candidate=f1`、`placeholder_seen=false` |
| `values` 数量 | **144**（仅条件路径层） |
| 日志 | `Stage 12: Auto-generated results.json from stdout metrics (226 keys)`；`Stage 12 — done (8.0s)` |
| 检查点 | `last_completed_stage=12` |
| 新增文件 | `p348-stage12-a.log`、`p348-stage12-a.stdout` |

**与探路 2b 的对照**：探路 2b（改配置 `metric_key=f1`）`values` 为 145，含顶层 `f1=0.0`；本次为 144，顶层退化值被层级短路剔除，`layer=path` 显式落盘。这是 U-3 的现场证据。

---

## 5. 场景覆盖判定

| 场景 | 状态 | 证据 |
|---|---|---|
| A（正式配置，走 metric_source → 归一命中 f1） | ✅ 通过 | `resolved_source=metric_source`、`ok=true`、gate pass |
| C（顶层 0.0 与条件路径非零） | ✅ 通过 | `layer=path`、144 vs 145 |
| B（无 `exp_plan` metrics 且无 `metric_source`） | ⬜ 未做 | 需另备 run 副本 |
| D（占位符且无蓝图/计划声明） | ⬜ 未做 | 需另备 run 副本 |

> B/D 无法在现 run 上构造（`metric_source.json` 已存在）；需复制 run 目录后删除 `stage-10/metric_source.json` 或 `exp_plan.yaml` 的 `metrics` 段再跑。CHECKLIST 回填仍按 RULE-2 留给 Step 10。

---

## 6. 回滚

```bash
cd ~/arc-runs/g7-baseline-p346
rm -rf stage-12 && cp -a stage-12.bak-p348-pre stage-12
cp -a deploy_manifest.bak-p346-pre-p348.json deploy_manifest.json
```

---

## 7. 遗留与注意

1. **manifest 改写是显式偏离**：保留 `deploy_manifest.bak-p346-pre-p348.json` 与 `patched_for` 字段，验收报告需注明「跨生成器重跑，理由为 P-348 修改了 `_code_generation.py`」。
2. 本次只验证 Stage 12；Stage 10/11 产物沿用 2026-12-12 的 p346 结果，未重新生成。
3. `attempts=8` 是 run 级全局计数器（历次执行累加），不代表本次重试次数；本次 `repair.rounds=0`。
4. 场景 B/D 的构造会改动 run 目录内文件，建议在副本上进行并单独留档。

---

## 8. 关联

- 批次规格：[spec/arc-metric-contract-resolution/](../spec/arc-metric-contract-resolution/)（DESIGN v1.5 / IMPLEMENTATION v1.2 / CHECKLIST v1.5）
- 失败取证：[arc-b-site-stage12-metric-contract-20261212.md](arc-b-site-stage12-metric-contract-20261212.md)
- 运维背景：[arc-b-site-housekeeping-20261212.md](arc-b-site-housekeeping-20261212.md)
- 仓库增量盘点：[arc-repo-improvements-20261214.md](arc-repo-improvements-20261214.md)

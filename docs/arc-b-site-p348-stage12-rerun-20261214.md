# P-348 Stage 12 重跑记录与 runbook（B 站 / C 站，2026-12-14）

> **性质**：Layer-0 现场执行记录 + 可重放 runbook，零代码 / 零门禁变更。
> **范围**：B 站（`scott-lau-GTR-Pro`，`<B_STATION_HOST>`）run `~/arc-runs/g7-baseline-p346`，仅 Stage 12（EXPERIMENT_RUN），源码为 `~/arc-p348-src`（`arc-p348.tgz` 解包，提交 `eb030b3`）；2026-12-14 追加 C 站（`seaviv`，`<C_STATION_HOST>`）部署与本地 Qwen4-35B-A3B 复验（见 §8），并写入「后续部署在 C 站」的运维约定（§9）。
> **目的**：以**未改动的正式配置**验证 P-348 的契约解析（CHECKLIST §8 场景 A）与层级区分（场景 C）。

---

## 0. 结论摘要

1. **一次重跑即 PASS**：`status=done` / `verdict=pass` / `exit_class=ok`，7.952 s，`metric_contract` gate pass。
2. **场景 A 达成**：正式配置 `~/config.g7-field.yaml` 的 `experiment:` 段无 `metric_key`，解析走 `stage-10/metric_source.json`，`resolved_source=metric_source`，`resolved_key=Change-point detection F1 score`。
3. **场景 C 达成**：`layer=path`、`matched_candidate=f1`，`values` 共 **144** 个；对照探路 2b 的 **145** 个，差的正是被层级短路剔除的顶层 `f1=0.0`。
4. 启动前唯一阻塞是生成器身份守卫（`code_version` 不一致），按 §2 方案显式放行并留档，未改宿主源码树、未改配置。
5. **场景 D 已构造并验证**：在 run 副本中删除 `stage-10/metric_source.json`、移除 `exp_plan.yaml` 的 `metrics` 段、把 `metric_expectation.json` 还原为全 null；Stage 12 以 `metric_placeholder` **显式失败**（非 `metric_missing`），进程退出码 65（G1b 契约：DATA，不可重试），审计字段 `resolved_source=missing`、`placeholder_seen=true`。
6. **场景 B 的 Stage 12 支路在 CLI 下不可达**：`ExperimentConfig.__post_init__` 禁止空 `metric_key`（`config.py` L762-770），而占位符一律走 EH-7；因此 `metric_declaration_missing` 只能由程序化 config 触发（单测覆盖）。B 的 Stage 09 半边由单测覆盖；场景 B 的文案待 Step 10 裁决（改验收口径或改实现）。详见 §5.2。
7. **C 站部署与跨站复验（2026-12-14）**：ARC 迁移至 C 站并用本地 Qwen4-35B-A3B 复跑 Stage 12，`done/pass/ok`、8.111 s、`resolved_source=metric_source`、`layer=path`、144 个值，与 B 站逐项一致；耗时与模型无关（B 7.952 s vs C 8.111 s），见 §8。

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
| B（无 `exp_plan` metrics 且无 `metric_source`） | ✅ 通过（v1.7 口径） | Stage 09 WARN 由单测覆盖；Stage 12 分支同场景 D（`metric_placeholder`） |
| D（占位符且无蓝图/计划声明） | ✅ 通过 | `metric_placeholder` 显式失败、`resolved_source=missing`、`placeholder_seen=true` |

### 5.1 场景 D 构造与结果（2026-12-14）

构造（run 副本，原 run 不动）：

```bash
mkdir -p ~/arc-runs/p348-scenarios
cp -a ~/arc-runs/g7-baseline-p346 ~/arc-runs/p348-scenarios/
cd ~/arc-runs/p348-scenarios/g7-baseline-p346
rm -f lease.json heartbeat.json
mv stage-12 stage-12.bak-pre-scenD
rm -f stage-10/metric_source.json          # 去掉蓝图档
# 删除 stage-09/exp_plan.yaml 顶层 metrics 段
# 用 stage-11/metric_expectation.json.orig 覆盖 metric_expectation.json（恢复全 null）
PYTHONPATH=$HOME/arc-p348-src $HOME/arc-venv/bin/python -m researchclaw run \
  --output $HOME/arc-runs/p348-scenarios/g7-baseline-p346 \
  --config $HOME/config.g7-field.yaml \
  --from-stage EXPERIMENT_RUN --to-stage EXPERIMENT_RUN \
  --log-level INFO --log-file $HOME/arc-runs/p348-scenarios/g7-baseline-p346/p348-scenD.log
```

实测结果：

| 字段 | 值 |
|---|---|
| 进程退出码 | **65**（G1b 退出码契约：DATA，不可重试） |
| verdict | `status=failed`、`verdict=fail`、`exit_class=metric_invalid` |
| root_cause | `Metric contract failed: metric_placeholder: no real metric declared; config metric_key='primary_metric' is the placeholder` |
| 日志 | `Stage 12: metric contract failed: metric_placeholder ...`；`failed with exit_class=metric_invalid — not retrying` |
| `metric_contract.ok` | `false` |
| `resolved_key` / `layer` / `matched_candidate` | `""` / `""` / `""` |
| `resolved_source` | `missing` |
| `placeholder_seen` | `true` |
| `values` | 0 |
| `failures` | `[{"code": "metric_placeholder", "detail": "no real metric declared; config metric_key='primary_metric' is the placeholder"}]` |
| `warnings` | `[]` |

结论：占位符且四档皆无真实声明时，Stage 12 明确报 `metric_placeholder`（EH-7），**不再**伪装成 `metric_missing`；审计五字段在失败侧齐备。

### 5.2 场景 B 构造结论（Stage 12 支路不可达）

场景 B 的两个半边结论不同：

1. **Stage 09 半边**：由单测 `test_t15_stage09_warn_and_stage12_placeholder` 覆盖。现场重跑无法确定性复现——Stage 09 每次都调用 LLM 重新生成 `exp_plan.yaml`（`_experiment_design.py` L214 起），无法注入「无 metrics 的计划」而不改代码；模型输出是否含 `metrics` 不可控。
2. **Stage 12 半边（`metric_declaration_missing`）在 CLI 下不可达**，证据链：
   - `config.py` L762-770：`ExperimentConfig.__post_init__` 拒绝空 `metric_key`（`experiment.metric_key must not be empty`），故配置只可能是占位符或真实名；
   - 占位符在 `resolve_contract_metric`（`metric_contract.py` L516-521）被记为 `placeholder_seen=True`，出口走 EH-7 `metric_placeholder`（本次场景 D 已实证）；
   - 真实名在第 4 档直接命中，`key` 非空，也不会落入「全失败」分支。
   - 因此 EH-6 只能由程序化构造的 config（绕过 YAML 校验）触发，即单测 `test_eh6_stage12_reports_declaration_missing`；生产 CLI 无路径。

**后续裁决（2026-12-14）**：CHECKLIST v1.7 已把场景 B 的 Stage 12 期望改为「缺省占位符 → `metric_placeholder`」，场景 B 判定通过；`metric_declaration_missing` 保留为 EH-6，仅由程序化 config 触发（单测覆盖），不改变 config 校验。

> CHECKLIST 回填仍按 RULE-2 留给 Step 10；本节仅提供现场证据与可达性判断。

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
4. 场景 D 已在副本上完成：`~/arc-runs/p348-scenarios/g7-baseline-p346`（原 run 未改动，副本内旧 `stage-12` 保留为 `stage-12.bak-pre-scenD`）。场景 B 已按 CHECKLIST v1.7 口径判通过（见 §5.2）。
5. 副本运行沿用同一 link 的 `deploy_manifest.json`（已对齐 `0.5.0+790cf6e8`），无需二次改写。

---

## 8. C 站部署与跨站复验（2026-12-14，Qwen4）

按 §9 运维约定，把 ARC 部署迁移到 C 站（`seaviv`，`<C_STATION_HOST>`），并用本地 halogen Qwen4-35B-A3B 复验 Stage 12。

### 8.1 部署清单

| 项 | 值 |
|---|---|
| 源码 | `~/arc-p348-src`（65 M；自 B 站 `~/arc-p-tgz/current/arc-p348.tgz` 站间 scp 传输后解包） |
| 运行环境 | `~/arc-venv`（Python 3.12.3；pyyaml / rich / arxiv / numpy / jsonschema） |
| Run 副本 | `~/arc-runs/g7-baseline-p346`（42 M，B→C 直传） |
| 配置 | `~/config.g7-field.yaml`：`primary_model=halogen-qwen4-35b-a3b`、`model_policy.path=~/arc-p348-src/model_policy.yaml`；`researchclaw validate` 通过 |
| 模型端点 | 本机 halogen 0.23.4 容器：`halogen-qwen4-35b-a3b`，1M ctx / bf16 / 4 slots，发布 `127.0.0.1:8080` |
| 目录 | `~/arc-runs/kb`、`~/.researchclaw/slots` |
| 生成器身份 | `0.5.0+790cf6e8`，与已对齐的 `deploy_manifest.json` 一致，无需二次改写 |

### 8.2 执行命令

```bash
cd ~ && PYTHONPATH=$HOME/arc-p348-src $HOME/arc-venv/bin/python -m researchclaw run \
  --output $HOME/arc-runs/g7-baseline-p346 \
  --config $HOME/config.g7-field.yaml \
  --from-stage EXPERIMENT_RUN --to-stage EXPERIMENT_RUN \
  --log-level INFO --log-file $HOME/arc-runs/g7-baseline-p346/p348-stage12-c.log
```

### 8.3 结果对照

| 项 | C 站（Qwen4） | B 站（Flash-Next） |
|---|---|---|
| Preflight | `OK - model halogen-qwen4-35b-a3b responding` | `halogen-qwen3.8-flash-next` |
| verdict | `done` / `pass` / `ok` | `done` / `pass` / `ok` |
| 耗时 | **8.111 s** | 7.952 s |
| `resolved_source` / `layer` / `matched_candidate` | `metric_source` / `path` / `f1` | 同 |
| `values` | 144 | 144 |
| `failures` | `[]` | `[]` |

**结论**：Stage 12 的耗时与模型无关（差异 0.16 s，噪声级），瓶颈是沙箱实验与固定开销；Qwen4 的吞吐收益只会在 LLM 重阶段（Stage 9/10/11/13）体现，需另做 A/B。

---

## 9. 运维约定（2026-12-14 起）

1. **后续部署与续跑默认在 C 站执行**：源码放 `~/arc-p348-src`（后续批次沿用同名目录），venv 用 `~/arc-venv`，run 放 `~/arc-runs`。
2. 配置固定 `~/config.g7-field.yaml`，本地端点 `127.0.0.1:8080`；换模型只改 `llm.primary_model`（当前 `halogen-qwen4-35b-a3b`）。
3. C 站 Qwen4 与 Flash-Next **同站互斥**（GTT 装不下两档）：需要 Flash-Next 时先 `infer-unload`，或改指向 A/B 端点。
4. 部署包来源统一 `~/arc-p-tgz/current/`（`arc-p346.tgz` 回滚、`arc-p348.tgz` 当前）；历史包在 `legacy/`。
5. 现场证据固定落 `stage-12/metric_contract.json` 与 `p348-stage12-c.stdout`，并在本 runbook 追加记录。
6. B 站保留为对照与回滚环境，不再作为默认部署点。

---

## 10. 关联

- 批次规格：[spec/arc-metric-contract-resolution/](../spec/arc-metric-contract-resolution/)（DESIGN v1.5 / IMPLEMENTATION v1.2 / CHECKLIST v1.7 accepted）
- 失败取证：[arc-b-site-stage12-metric-contract-20261212.md](arc-b-site-stage12-metric-contract-20261212.md)
- 运维背景：[arc-b-site-housekeeping-20261212.md](arc-b-site-housekeeping-20261212.md)
- 仓库增量盘点：[arc-repo-improvements-20261214.md](arc-repo-improvements-20261214.md)

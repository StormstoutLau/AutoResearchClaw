# B 站运行态清理方案（housekeeping plan，2026-12-12）

> **性质**：Layer-0 运维归档。零代码 / 零门禁变更，只记录盘点事实与分级清理方案。
> **范围**：B 站（`scott-lau-GTR-Pro.local`）home 目录下与 ARC 相关的散落资产（部署包、快照目录、一次性脚本、演练残留）。
> **证据来源**：2026-12-12 只读盘点（`ls -lad` / `du -sh` / `du -sch` / `find` / `ps -eo` / `grep`）。**盘点全程未删除任何文件。**
> **边界**：① 只覆盖 B 站主站，不涉及本地工作区；② 数值为盘点时点快照，后续运行会变化；③ 不评价 run 数据中 topic 的科学价值。

---

## 0. 结论摘要

1. **可回收约 7.1 GB，集中在两类重复资产**：57 个 `arc-p*.tgz` 部署包（2.6 GB）与 62 个 `AutoResearchClaw-main.prev-*` / `.bak-*` 快照目录（4.5 GB）。二者合计 7.1 GB，占 home 338 GB 的 2%，但真正的问题是**命名语义混乱**——62 个「看起来都像主目录」的副本。
2. **两类重复资产均无独立审计价值**：① tgz 是仓库某时点的 tar 打包，仓库历史完整保存在本地 git 与远端 GitHub；② 62 个快照目录**全部不含 `.git`**（`ls -d */.git | wc -l` = 0），是解包产物而非 clone，无法据此回溯提交。
3. **四类资产必须保留**：`arc-venv`（2.3 GB，运行环境，editable 指向主目录）、`AutoResearchClaw-main`（140 MB，当前生效源码）、`arc-runs`（1.1 GB，实验证据链 + Stage 11 续跑检查点）、`config.g7-field.yaml`（端点配置）。
4. **续跑检查点确认可用**：`~/arc-runs/g7-baseline-p346/checkpoint.json` 为 `last_completed_stage=10` / `CODE_GENERATION` / `2026-12-09T21:30:21Z`，`stage-10/stage_verdict.json` 为 `status=done` / `verdict=pass` / `decision=proceed`；`stage-11` 目录**不存在**（仅有 `stage-11.bak-*` 历史备份），续跑不会覆盖现存产物。
5. **顺序约束**：清理与 Stage 11 续跑互不依赖，但**必须先完成续跑再做步骤 2**（删快照目录），以避免「跑挂后需要回滚源码」时无可回退点。当前保留的唯一回滚点是 `AutoResearchClaw-main.bak-p346-20261210-044235`。**Stage 11 续跑已于 2026-12-12 01:37Z 通过（§6.1），步骤 2 的阻塞已解除。**
6. **无活进程**：盘点时 `ps -eo pid,etime,cmd | grep -Ei 'researchclaw|arc-venv'` 为空，`/tmp/arc*`、`/tmp/p3*` 无残留。

---

## 1. 盘点数据

### 1.1 体积分布（home = 338 GB）

| 类别 | 条目数 | 体积 | 说明 |
|---|---|---|---|
| `AutoResearchClaw-main.prev-*` / `.bak-*` / `AutoResearchClaw-p255` | 62 | **4.5 GB** | 单目录 74–139 MB；解包快照，无 `.git` |
| `arc-p*.tgz` 部署包 | 57 | **2.6 GB** | 单包 43–69 MB；P-216 → P-346 |
| `p3xx-*.sh` / `p3xx-*.py` / `p347*` 一次性脚本 | 150 | **748 KB** | deploy / start / wait / monitor / check 五类 |
| 顶层 `*.log` | 7 | 36 KB | 构建 / ROCm 升级等杂项日志 |
| 演练与测试残留（`arc-data`、`arc-drills-p255`、`arc-p25{7,8,9}-*`、`arc-p261-monitor-test`） | 6 | 684 KB | P-255 / P-257 / P-258 / P-259 / P-261 演练遗留 |
| `arc-runs` | 38 | 1.1 GB | 31 个 `g7-baseline-p*` run + 日志 + `kb` |
| `arc-venv` | 1 | 2.3 GB | 运行环境（**保留**） |
| `AutoResearchClaw-main` | 1 | 140 MB | 当前生效源码（**保留**） |

### 1.2 部署包清单（57 个，按时间）

`arc-p216 / p219 / p222 / p228 / p229 / p230 / p231 / p232 / p233 / p234 / p238 / p242 / p254-main / p255 / p261 / p262 / p263 / p264 / p265 / p267 / p268 / p269 / p270 / p271 / p279 / p280 / p286 / p290 / p291 / p292 / p293 / p294 / p296 / p297 / p298 / p300 / p301 / p303 / p304 / p312 / p313 / p314 / p316 / p317 / p318 / p321 / p323 / p327 / p337 / p338 / p340 / p342 / p343 / p344 / p345 / p346`

最新 = `arc-p346.tgz`（2026-12-10 04:42，69 MB）。

### 1.3 快照目录命名规则

| 前缀 | 生成方式 | 含义 |
|---|---|---|
| `AutoResearchClaw-main.prev-<批>[-时间戳]` | 老部署脚本 `mv` 后解包 | 部署前整目录改名 |
| `AutoResearchClaw-main.bak-p<批>-<时间戳>` | P-342 之后改用 `cp -a` | 部署前整目录复制 |
| `AutoResearchClaw-main.prev-p207/210/213/216/219/222/228/229/230` | 早期批量 `mv` | 九个目录时间戳同为 `11-26 21:22`，说明是同一轮批量改名，**其中仅最后一个含真实现场** |
| `AutoResearchClaw-p255` | P-255 可靠性演练 | 演练专用副本 |

---

## 2. 价值判断

| 资产 | 是否含唯一信息 | 判断 |
|---|---|---|
| `arc-p*.tgz` | 否。tar 包内容 = 某提交的仓库树；仓库全历史在本地 git + GitHub | 保留最新 1 个作离线兜底 |
| `.prev-*` / `.bak-*` 快照目录 | 基本否。无 `.git`，无提交元数据；但可能含运行时写入的 `artifacts/`（抽查 bak-p346 有 84 个 artifact 文件） | 保留最新 1 个作回滚点；删除前抽查 artifacts |
| `p3xx-*.sh` / `.py` | 是（领取一次性调试脚本），但已完成使命；本地 `d:\AutoResearchClaw-main` 存有部分同名副本 | 打包归档后删除 |
| 演练残留目录 | 否。P-255/257/258/259/261 结论均已落档 | 直接删除 |
| `arc-runs` | **是**。P-340/342/343/347 报告的证据锚点指向 `actions.jsonl` / `artifacts/` / `stage-*/gate_report.json` | **保留，不动** |

---

## 3. 分级清理方案

三步独立可回滚，**按序号执行**。命令中的 `<B_STATION_HOST>` 为占位符。

### 步骤 0：前置校验（不改动任何文件）

```bash
# 0a 无活进程 + CLI 可用
ssh scott-lau@<B_STATION_HOST> 'ps -eo cmd | grep -c "[r]esearchclaw"; \
  ~/arc-venv/bin/python -m researchclaw --help >/dev/null && echo CLI_OK'

# 0b 抽查最新快照里的 artifacts 是否含唯一产物（打印文件数与前 20 个路径）
ssh scott-lau@<B_STATION_HOST> 'cd ~ && find AutoResearchClaw-main.bak-p346-* -path "*artifacts*" -type f | head -20'

# 0c 确认保留基线仍在
ssh scott-lau@<B_STATION_HOST> 'cd ~ && ls -lad arc-p346.tgz AutoResearchClaw-main.bak-p346-* arc-venv arc-runs AutoResearchClaw-main'
```

### 步骤 1：删旧部署包，保留 `arc-p346.tgz`

```bash
ssh scott-lau@<B_STATION_HOST> 'cd ~ && ls -1 arc-p*.tgz | grep -v "^arc-p346.tgz$" | xargs -r rm -f \
  && du -ch arc-p*.tgz | tail -1'
```

预期：回收 ≈ 2.55 GB，仅剩 `arc-p346.tgz`（69 MB）。

### 步骤 2：删旧快照目录，保留 `bak-p346-20261210-044235`

**须在 Stage 11 续跑验证完成之后执行。**

```bash
ssh scott-lau@<B_STATION_HOST> 'cd ~ && ls -d AutoResearchClaw-main.prev-* AutoResearchClaw-main.bak-* AutoResearchClaw-p255 \
  | grep -v "bak-p346-20261210-044235" | xargs -r rm -rf \
  && ls -d AutoResearchClaw-main* '
```

预期：回收 ≈ 4.36 GB，仅剩 `AutoResearchClaw-main` 与 `AutoResearchClaw-main.bak-p346-20261210-044235`。

### 步骤 3：一次性脚本 / 演练残留 / 顶层日志先归档再删

```bash
ssh scott-lau@<B_STATION_HOST> 'cd ~ \
  && tar -czf arc-archive-p216-p346.tgz p[0-9][0-9][0-9]*.sh p[0-9][0-9][0-9]*.py p347* *.log \
  && rm -f p[0-9][0-9][0-9]*.sh p[0-9][0-9][0-9]*.py p347* *.log \
  && rm -rf AutoResearchClaw-p255 arc-drills-p255 arc-data arc-p257-data-test arc-p258-train-test arc-p259-gru-fixed arc-p261-monitor-test \
  && ls -lh arc-archive-p216-p346.tgz'
```

预期：归档 ≈ 200 KB（gzip 后），回收 ≈ 784 KB。

### 步骤 4：收尾核验

```bash
ssh scott-lau@<B_STATION_HOST> 'cd ~ && du -sh ~ 2>/dev/null; \
  ls -d AutoResearchClaw* arc-p*.tgz; \
  ~/arc-venv/bin/python -m researchclaw --help >/dev/null && echo CLI_OK'
```

---

## 4. 不可动清单（任何步骤都不触碰）

| 路径 | 理由 |
|---|---|
| `~/arc-venv` | 运行环境；`site-packages/*.pth` 指向 `~/AutoResearchClaw-main` |
| `~/AutoResearchClaw-main` | 当前生效源码（editable 安装目标） |
| `~/arc-runs` | 实验证据链；`g7-baseline-p346` 为 Stage 11 续跑检查点 |
| `~/config.g7-field.yaml` | 端点配置（`base_url` 指向本机 8080，模型 `halogen-qwen3.8-flash-next`） |
| `~/arc-runs/g7-baseline-p346/stage-10` | Stage 11 的直接上游产物 |

---

## 5. 风险与控制

| 风险 | 控制 |
|---|---|
| 误删正在被 editable 引用的目录 | 删除对象只匹配 `.prev-*` / `.bak-*` / `-p255`，主目录名不匹配；步骤 0c 先确认 |
| 误删 `arc-runs` 导致证据断链 | `arc-runs` 不在任何删除表达式中 |
| 步骤 2 后无源码回滚点 | 保留 `bak-p346-20261210-044235`，并以 `arc-p346.tgz` 二次兜底 |
| `xargs` 收到空输入时误执行 | 全部使用 `xargs -r` |
| 快照目录内 artifacts 被引用 | 步骤 0b 抽查；若发现被引用路径，先 `scp` 拉回本地再加入保留集 |
| 端口/端点占位符泄漏 | 本文只写 `<B_STATION_HOST>`，不写内网地址，符合 `scripts/private_config_check.py` 约束 |

---

## 6. 执行状态

| 步骤 | 状态 | 备注 |
|---|---|---|
| 0 前置校验 | 部分完成 | 已确认无活进程、editable 指向主目录、checkpoint/stage-10 状态；0b artifacts 抽查待执行 |
| 1 删旧 tgz | **未执行** | 待确认 |
| 2 删旧快照目录 | **阻塞已解除** | Stage 11 续跑已于 2026-12-12 01:37Z 通过（§6.1），可执行 |
| 3 脚本归档 | **未执行** | 待确认；需一并纳入 §6.1 产生的三个临时文件 |
| 4 收尾核验 | **未执行** | — |

### 6.1 Stage 11 续跑验证（2026-12-12）

| 项 | 值 |
|---|---|
| 命令 | `--from-stage RESOURCE_PLANNING --to-stage RESOURCE_PLANNING --output ~/arc-runs/g7-baseline-p346` |
| 结果 | `status=done` / `verdict=pass` / `decision=proceed`，58.364 s，`attempts=3`，`tokens=16343` |
| 检查点 | `last_completed_stage=11` / `RESOURCE_PLANNING` / `2026-12-11T17:37:46Z` |
| 产物 | `stage-11/{schedule.json,decision.json,stage_verdict.json,manifest.json,metric_expectation.json,stage_health.json,llm_calls.jsonl}`；`evolution/{lessons.jsonl,run_summary.json}`（P-347 flush 生效） |
| 内容层观察 | `schedule.json._meta.source = "template"`；日志 `Stage 11: model response missing/empty 'tasks' list (received keys: []); falling back to template` |

**首次尝试被门禁拒绝（重要运维知识）**：

```
resume refused: code_version changed since this run started:
0.5.0+7a5f40f9 -> 0.5.0+f2cc221d; refusing to resume a mixed-generator run
```

- 机制：`researchclaw/pipeline/repro_manifest.py::ensure_manifest` 在 `resume=True` 时比对 `deploy_manifest.json` 中的 `code.code_version`，不一致即抛 `CodeVersionMismatch`（`cli.py:525` 映射 exit 1，且**不 flush**）。
- 根因：`code_version = <__version__> + sha256(git_commit + _VERSION_FILES 字节)[:8]`，而 `_VERSION_FILES = ("code_agent.py", "stage_impls/_code_generation.py")`。P-347 改写了 `stage_impls/_code_generation.py`（召回注入 + 指纹写入），故任何 **P-346 之前建立的 run 在 P-347 部署后都无法直接续跑**。远端无 `.git` 且未设 `ARC_DEPLOY_COMMIT`，`git_commit()` 为空，差异全部来自该文件字节。
- 解法（零侵入，不改 host 树、不改 manifest）：`tar -xzf arc-p346.tgz -C ~/arc-p346-src`，以 `PYTHONPATH=~/arc-p346-src` 运行 `-m researchclaw`。实测 `researchclaw.__file__` 与 `code_version` 均指向解包目录且等于 `0.5.0+7a5f40f9`——因为 `arc-venv` 用的是老式 `.pth` 路径注入，`PYTHONPATH` 优先级更高。

**结论**：① 检查点续跑链路（stage-10 → stage-11）端到端可用；② 跨部署续跑必须先拿到**同版本生成器源码**，这是产品当前的有意保护而非缺陷，但会让「升级后续跑」在无同版本包时不可行——建议单独立项评估「显式放行（`--allow-code-version-mismatch` + 落档理由）」；③ Stage 11 的 LLM 空 `tasks` 回退模板是**既有行为**，与本次续跑无关，未在本文展开。

**后续进展**：Stage 12（EXPERIMENT_RUN）已于同日 16:20–16:25 执行——首跑 `metric_invalid` 失败，两次探路定位到配置缺省根因，完整取证见 [arc-b-site-stage12-metric-contract-20261212.md](arc-b-site-stage12-metric-contract-20261212.md)。该批全程用 `PYTHONPATH` 指向解包副本，未改动宿主源码树，故本文「保留 `bak-p346` 作为唯一回滚点」的结论不变。

**本次产生、待纳入步骤 3 清理的临时文件**：清单已随 Stage 12 取证扩充，见 [arc-b-site-stage12-metric-contract-20261212.md](arc-b-site-stage12-metric-contract-20261212.md) §7.2（验证 7 项 + 审查 2 项）；其中 `~/arc-p346-src/` 为解包源码（≈140 MB），其余为一次性脚本与配置副本。

---

## 7. 关联

- Stage 10 现场与根因：[arc-b-site-stage10-postmortem-20261126.md](arc-b-site-stage10-postmortem-20261126.md)
- 跨 run 记忆与快照/恢复能力（P-347）：`spec/arc-cross-run-memory/`；本文的「续跑检查点」即该批 U-2 的消费场景。
- Stage 11 续跑命令（B 站，tmux 后台）：

```bash
cd ~/AutoResearchClaw-main && ~/arc-venv/bin/python -m researchclaw run \
  --output ~/arc-runs/g7-baseline-p346 \
  --config ~/config.g7-field.yaml \
  --from-stage RESOURCE_PLANNING --to-stage RESOURCE_PLANNING \
  --log-level INFO --log-file ~/arc-runs/g7-baseline-p346/p347-stage11.log
```

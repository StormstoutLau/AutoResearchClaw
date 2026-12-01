---
id: arc-stage10-reliability-drills-IMPLEMENTATION
type: design
version: 1.0
status: verified
date: 2026-12-01
depends: [arc-stage10-reliability-drills-DESIGN]
upstream: arc-stage10-reliability-drills-DESIGN
---

# 实施：B 站可靠性演练 R1/R3/R4/R9（P-255 / R-253b）

## 1. 交付

| 文件 | 内容 |
|---|---|
| `tools/reliability_drill/run_drills.py` | R1/R3/R4/R9 演练器；独立 scratch run dir；JSON 报告与退出码 |
| `spec/arc-stage10-reliability-drills/probes/b-station-drills.json` | B 站实跑报告（host/python/work_dir/四项结果） |

## 2. 部署与复现

- 快照：`git archive --format=tar.gz -o arc-p255.tgz HEAD`（提交 `692aa05`，48,980,665 bytes，sha256 `291daa3eb1945793144569883781e40b5de7cab639e286eebaa86aeba12805e8`）。
- 上传：`scp arc-p255.tgz <B_STATION_HOST>:~/arc-p255.tgz`；站上解压到 `~/AutoResearchClaw-p255`，并把演练脚本放入 `tools/reliability_drill/`。
- 执行：`~/arc-venv/bin/python tools/reliability_drill/run_drills.py --work-dir ~/arc-drills-p255 --json-out ~/arc-drills-p255/report.json`。
- 站上 `arc-venv` 未安装 pytest，故演练不依赖 pytest；运行时原语直接导入部署包。

## 3. B 站结果（2026-12-01T08:39:56+00:00）

| Drill | 结果 | 关键读数 |
|---|---|---|
| R1 `kill -9` → orphaned | PASS | child_pid=493570，exit=-9；`orphans.json` 1 条；重复 reconcile 不追加；lease live=false |
| R3 PID 复用 | PASS | 篡改前 live=true，篡改 `pid_start_time` 后 live=false；orphan 1 条 |
| R4 并发 acquire + ready proof | PASS | statuses=[acquired,busy]；winner/ready pid=493575；ready stage=12；third fencing=2 |
| R9 pending effect 幂等 | PASS | 健康 effect 首次 ok=1、二次 0；毒 effect 首次 failed=1、二次 0；side_effects=2；pending=[] |

报告：`probes/b-station-drills.json`，`ok=true`。

## 4. 本地复核

同一脚本在本机 Windows（Python 3.13.5）四项亦 PASS，说明判据不依赖站上环境；B 站读数作为 R-253b 的正式证据。

## 5. 边界

- 演练只验证运行时可靠性原语（lease/orphan/ready/outbox），未重放完整 Stage 10。
- 未修改生产代码；B 站快照目录 `~/AutoResearchClaw-p255` 与 `~/arc-drills-p255` 保留作证据，不覆盖现网 `~/AutoResearchClaw-main`。
- `reconcile_orphans` 返回值恒为该次记录，幂等性以 `orphans.json` 条数为准（已在演练中按此判定）。

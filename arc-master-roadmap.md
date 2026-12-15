---
id: arc-master-roadmap
type: design
version: 1.4w
status: draft
date: 2026-11-25
depends: [academic-reasoning-base-fusion, arb-v2-decisions, arc-knowledge-paper-textbook, clawsgo-cleanroom-arc]
upstream: arb-v2-decisions
---

# ARC 统一学术推理基座：调研总纲与实施路线（v1.4y）

> **用途**：把当前**已调研、未执行**的四份报告合并成一条可执行路线；每阶段给出目标、交付物、**可失败（能变红）的验收目标**、前置依赖与外部锚点。
>
> **不在本文范围**：已完成的代码缺口修复（`code_wiki/11–14`，PR-1..PR-6，2026-10-29 完成、CI 通过）属于**基线**，不重复排期。
>
> **口径**：本文只做"排期与验收"，不重复各报告的证据链。事实与代码行号以原报告为准。
>
> **修订**：v0.2（2026-11-06，P-003）按 [审查报告](docs/arc-roadmap-review-20261106.md) §6 订正六处——G3 的 H-4 前提（§4 G3）、§5 新增 C-9 与「生效起点」列、A2-3 的测试口径（§4 G2）、§7 标题、Q11 与 §10 的钩子数。审查报告本身仍绑定 v0.1 / `7d0e70a`，不改写。
>
> **修订**：v0.3（2026-11-07）§11 增运行时后端审计依据；§7 增 Q17（默认后端选型，决定审计粒度）。
>
> **修订**：v0.4（2026-11-08，P-005）裁决落地——D-1=A（H-5 移入 C-9、§5 删箭头）、D-2=C（A2-4/5/6 谓词化）；D-3 执行矩阵（§5.1）、D-4 最小集定义（§1/§6）、D-5 交付物补全（G1/G3/G5）、D-6 覆盖声明 + CI 覆盖率门禁、D-7 新增 Q18..Q20。106 计数不变。依据：[D-1/D-2 裁决分析](docs/arc-d1-d2-verdict-analysis-20261108.md)。
>
> **修订**：v0.5（2026-11-08，P-006）Q18/Q19/Q20 裁决 + H-1..H-8 落地：vendor/语料 L1 清单、API 回环默认 + 非回环强制 token、预算分层账本；H-1..H-8 代码与 8 个 pytest 文件已合入。依据：[G-1 开工前补充调研](docs/arc-g1-readiness-research-20261108.md)。
>
> **修订**：v0.6（2026-11-10，P-016）状态同步：G-1 标记完成、G0b 标记未就绪、Q17 裁决、P-011..P-015 依据挂载、G3 回退/传播候选增量；**106 计数不变**。依据：[P-016 实施记录](spec/arc-roadmap-v06/IMPLEMENTATION.md)。
>
> **修订**：v0.7（2026-11-10，P-018）纳入 G0b 调研结论：G0b 标“调研完成、实施未开始”；A0-1 明确六必需 + 两额外；Q3/Q11 写入 P-017 建议；§11 增 P-017 依据；**106 计数不变**。依据：[P-017 调研](spec/arc-g0b-governance-base/RESEARCH.md)。
>
> **修订**：v0.8（2026-11-10，Q3 裁决）Q3 正式裁决 = **B（基线 + 棘轮）**：新文档立即合规；`spec/grandfather.yaml` 空清单 + cutoff 2026-11-10；豁免 90 天过期（内部政策参数 E3）、最多续期一次；仅豁免 DC1-DC3，语义触碰必须迁移。G0b 实施批可开工，开工前须吸收 4 项实施前提。**106 计数不变**。依据：[P-019 调研](spec/arc-q3-grandfather-policy/RESEARCH.md) + [P-020 复核](docs/arc-q3-grandfather-review-20261110.md)。
>
> **修订**：v0.9（2026-11-10，P-021）**G0b 关闭**：治理脚本迁 `scripts/spec/` + 6 根兼容壳；`SPEC_PROCESS.md` 迁 `spec/` + 根指针；`spec/grandfather.yaml` 空清单（Q3 = B）；钩子扩为 6 必需 + 3 守卫；CI 增 `spec-gates`；A0-1..A0-6 全过（负向用例 11+3 例）。Q11 由实施确认。**106 计数不变**。依据：[P-021 实施](spec/arc-g0b-implementation/IMPLEMENTATION.md)。
>
> **修订**：v1.0（2026-11-10，P-026）**Q5/Q9 裁决 + G1 分期**：Q5 = **A（纯文件 + supervisor）**、Q9 = **A（热 30 天 / 归档 365 天 / 摘要永久）**，裁定依据改用 [P-025 五步非补偿程序](spec/arc-q5-decision-method/RESEARCH.md)（约束→支配→敏感点→可逆性→kill criteria），**不再引用 P-022 §3.4 加权总分**；G1 拆为 **G1a（事件内核 + 租约 + 保留，P-027）** 与 **G1b（supervisor / attempts / outbox / SSE）**，A1 项的归属见 §4 G1。**106 计数不变**。
>
> **修订**：v1.1（2026-11-10，P-027/P-029/P-031）**G1 收口**：A1 项 **11/12 完成**——G1a（A1-1/4/5/6 + Q9）与 G1b（A1-7/10/11/12 + A1-3 单测）已实施，A1-2 由 P-031 补齐；**A1-9 部分完成**（记录 `session_id`/`context_replayed`，backend 续接待 U-2）。遗留：U-1 真实 kill -9 集成、U-2 会话续接、U-3 SSE 前端联调。**106 计数不变**。依据：[P-027](spec/arc-g1a-event-core/IMPLEMENTATION.md)、[P-029](spec/arc-g1b-implementation/IMPLEMENTATION.md)、[P-031](spec/arc-g1c-event-protocol/IMPLEMENTATION.md)。
>
> **修订**：v1.2（2026-11-10，P-033）**G1 遗留收口**：真实子进程重启测试、Windows 安全探活（`os.kill(pid,0)` 会 TerminateProcess → 改 OpenProcess/GetExitCodeProcess）、会话续接白名单（当前无 backend → `context_replayed=true`）、SSE/WS 并发上限、atexit 释放租约。仅剩：**A1-9 的 backend 会话续接能力**与 **P-031 前端 EventSource 联调**（消费方）。**106 计数不变**。依据：[P-033 实施](spec/arc-g1-closeout/IMPLEMENTATION.md)。
>
> **修订**：v1.3（2026-11-10，P-038）**G1 正式收口（12/12）**：A1-9 由 P-037 接线——`SESSION_RESUME_BACKENDS` 登记 `claude_code`（主控站 / A 站 NEX / B 站 GTR-Pro 三端实测 `--session-id`+`--resume`），Stage 10/13 首跑固定会话、重试续接，会话不存在时**显式降级**（实测 exit 1 `No conversation found`，不会静默从零开始）；attempt 的 `session_id`/`context_replayed` 改读 stage 自写 CLI 日志真值。A1-2 消费方由 P-036 补齐（api.js SSE 客户端 + JSON 端点 `Last-Event-ID`）。残余观察项（均不阻塞 G2/G3）：浏览器 `EventSource` 自动重连人工验证（P-036 U-1）、「静默新建会话」的 provider 侧机械识别与 PIVOT 重跑语义（P-037 U-1/U-2）、C 站 seaviv 未测。**106 计数不变**。依据：[P-035 分析](spec/arc-g1-residual-analysis/RESEARCH.md)、[P-036 实施](spec/arc-g1c-frontend-closure/IMPLEMENTATION.md)、[P-037 实施](spec/arc-a1-9-session-resume/IMPLEMENTATION.md)。
>
> **修订**：v1.3a（2026-11-10，P-040）**复审缺陷修复**：P-039 异基座复审登记的三缺陷全部关闭——D-1 `verify_chain` 增 `payload_sha256` 校验并补 summary `chain_tail` 尾闭合（末行 payload/元数据篡改均可检，summary 落后时跳过）；D-2 `effect.started` 登记进事件白名单与前端常量（18 类，补机械对齐用例）；D-3 SSE/WS 预检缺失日志（404 / close 1008）且不再经 `EventLog` mkdir 创建垃圾目录。A1-1 末行负向场景由此闭合，12/12 **无保留成立**。残余：`verify_chain` 未进 resume 热路径（归档删段会误报，U-1）、归档后仅能部分校验（O-1）。**106 计数不变**。依据：[P-039 复审](docs/arc-g1-cross-review-20261110.md)、[P-040 实施](spec/arc-g1-review-fixes/IMPLEMENTATION.md)。
>
> **修订**：v1.3b（2026-11-10，P-042）**G2 前置闸门裁决**：**Q1 = B（双轨）**——ARC 维持 `>=3.11`，3.11 进程内只放纯判定内核（datatypes 裁剪 + verdict/policy + sandbox/evaluator），完整 AP（Lean/ATLAS/MCP）作为 3.12 sidecar 经 JSON 契约调用；**Q2 = B（最小 kernel vendor + 全量 sidecar + Lean 可选 Tier-3），附许可证闸门**——AP 当前无任何 LICENSE（本批穷举确认），按 pip vendoring 政策不得并入 MIT 项目，M2 前必须补许可证，否则自动转 clean-room 重写（D 路径）。一手证据：AP 内核 94 文件在 3.11 语法下 0 失败、0 处 3.12-only 构造；ARC CI 3.11 必过且 3.11 EOL 2027-10。**106 计数不变**。依据：[P-042 调研](spec/arc-g2-decisions/RESEARCH.md)。
>
> **修订**：v1.3c（2026-11-10，P-043）**Q2 许可证闸门解除**：AP 采用 **Apache-2.0**——`LICENSE` 官方全文（SHA-256 与 apache.org 一致）、`NOTICE`、PEP 639 元数据（实测 `License-Expression: Apache-2.0` 与 `License-File: LICENSE/NOTICE`）；G2 M2 可开工。Vendor 合规要求写入 [P-042 §8](spec/arc-g2-decisions/RESEARCH.md)：**ARC 整体仍 MIT，vendor 子目录按文件保持 Apache-2.0**，必须携带 LICENSE/NOTICE、修改声明与 `SOURCE.json`（commit+sha256）；`atlas_*.py` 与 `lean4_cases` 的第三方血统审计仍是 M2 闸门。**106 计数不变**。依据：[P-043 更新](spec/arc-g2-decisions/RESEARCH.md)。
> **修订**：v1.3d（2026-11-11，P-044）**Q2 第三方审计闸门关闭**：`atlas_*.py`（9 个）与 `lean4_cases`（23 条）经一手比对确认均为作者自有代码（来源 `D:\Textbook\scripts`；5 个逐字节、4 个有记录在案的偏离），无第三方归属要求，`NOTICE` 无需追加；结论落 AP `THIRD_PARTY_NOTICES.md`（commit `1ded9be`），四份上游文档的旧「唯一偏离」断言已订正。Q2 自此无保留，G2 仅剩 U-2（3.11 内核 65 用例复跑）。**106 计数不变**。依据：[P-042 §8.4](spec/arc-g2-decisions/RESEARCH.md)。
>
> **修订**：v1.3e（2026-11-11，P-046/P-047）**G2 开工前置清零 + M0 契约冻结**：U-2 由 P-046 关闭——AP 上游修复 venv redirector × Job Object（D173，commit `bd95f02`），65 项 node ID 冻结（`testset-3.11.txt`），3.11.15 与 3.13.5 均 65 passed；M0 由 P-047 交付——7 份 JSON Schema（C1–C7）、7 正 8 反 fixture、兼容矩阵与 `jsonschema` dev 依赖，A2-1 机械可验；「6 钩子可跑」由 G0b 交付并于 P-046 全绿。G2 可进入 M1（AR-01..08）。**106 计数不变**。依据：[P-045 调研](spec/arc-g2-py311-env/RESEARCH.md)、[P-047 实施](spec/arc-g2-m0-contracts/IMPLEMENTATION.md)。
>
> **修订**：v1.3f（2026-11-11，P-048）**M1 交付（AR-01..08）**：八条判据落为纯函数（`researchclaw/evidence/ar_checks.py`），严重度只用 `fail/warn/downgrade`，检查层不写回 `status`；16 fixture（每判据 1 正 1 反）+ 8 条变异自检证明判据承重；A2-2 机检 28 passed（3.13.5 与 3.11.15 双环境）。**源冲突裁定**：AR-05 的 `claim_type ∈ {model, method}` 与 C4 v1 的 `exploratory/confirmatory` 不兼容，v1 下按 A/B 类触发（原文为并集，覆盖面不缩小）。G2 可进入 M2（3.11 内核 vendor）。**106 计数不变**。依据：[P-048 实施](spec/arc-g2-m1-ar-checks/IMPLEMENTATION.md)。
>
> **修订**：v1.3g（2026-11-11，P-049）**M2 交付（内核 vendor）**：AP `bd95f02` 的 **65 项测试依赖闭包 27 文件**迁入 `researchclaw/vendor/auto_prover/`（datatypes 9 + verdict 3 + sandbox 4 + semantic_verdict 1 + model_gateway 1 + kg 3 + stages 5 + verdict_recheck 1）；只 vendor 三包会 61/65，故 M2 的真实边界是闭包而非 16 文件。A2-3 在 3.11.15 按冻结 node ID **65 passed**，3.13.5 vendor 全量 99 passed；D173 启动器修复随行；V-1..V-6 合规落地（`LICENSE`/`NOTICE`/修改声明/`SOURCE.json` 逐文件 sha256），wheel 实测含两许可文件。G2 可进入 M3（sidecar + Lean 可选）。**106 计数不变**。依据：[P-049 实施](spec/arc-g2-m2-vendor/IMPLEMENTATION.md)。
>
> **修订**：v1.3h（2026-11-11，P-060）**M3 交付（sidecar + Lean 可选）**：AP 新增 `scripts/arb_verify.py`（JSON 文件契约、`mode=lean_check`、退出码 0/65/75/78、77 保留）并为 `CompileReport` 补 `timed_out`（超时不再伪装普通失败）；ARC 新增 `researchclaw/evidence/sidecar.py`（文件型请求/进程每请求/`taskkill /T` 兜底/窄校验）。判定映射经 9 组矩阵探针校准：编译失败→`FAILED/stage2`、sorry→`tree_partial`、axiom dirty→`partially`、合法性失败→`partially`、全清→`formally_verified/stage3`，满足 A2-7。实测：ARC 单元 10 passed、live 8 passed（Lean 4.20）、AP 30 passed/2 skipped、vendor 99 passed；根因 `PYTHONUTF8` 缺失已修并入白名单。G2 可进入 M4（Stage 接线 + 双平面）。**106 计数不变**。依据：[P-060 实施](spec/arc-g2-m3-implementation/IMPLEMENTATION.md)。
>
> **修订**：v1.3i（2026-11-11，P-061）**M4 交付（Stage 9/20/23 接线 + 双平面）**：`claim_policy.py` 收敛 A2-4/A2-5/A2-6 谓词与 `evaluate_claim`，`stage_hooks.py` 负责 Stage 9 写 C 类 claim、Stage 20 门禁（`E20_CLAIM_CONTRACT`）、Stage 23 双平面重算（`E23_CLAIM_DRIFT`）；生产与审计共用同一纯函数，篡改 `stage-20/claims.jsonl` 即触发漂移。实测：M4 测试 46 passed（3.13.5 与 3.11.15 双环境）、相关回归 105 passed、`test_rc_executor` 207 passed。G2 可进入 M5（双平面审计与交付）。**106 计数不变**。依据：[P-061 实施](spec/arc-g2-m4-wiring/IMPLEMENTATION.md)。
>
> **修订**：v1.3j（2026-11-11，P-063）**M4 复审缺陷关闭**：P-062 独立复审 D-1..D-3 全部修复——`load_claims` 改为非版本目录优先（PIVOT 后不再读 `stage-09_v{N}` 旧 claim）；坏行/损坏 gate JSON 改 `ClaimStreamError`，claims/gate/consistency 统一 `tmp + os.replace`；`evaluate_claim` 入口增加 C4 最小结构校验（`invalid_claim_record` + `problems`），畸形 claim 双平面同时阻断。实测：M4 套件 59 passed（+13，3.13.5 与 3.11.15）、相关回归 105 passed、原 46 项无回归。**106 计数不变**。依据：[P-063 修复](spec/arc-g2-m4-wiring-fixes/IMPLEMENTATION.md)。
>
> **修订**：v1.3k（2026-11-11，P-064）**M5 交付 + G2 收口**：审查平面按 R-03 §5.1 落为离线批次模式——`compare_claims` 抽为 Stage 23 与离线审计的**唯一比对实现**（规则不可能分歧）；新增只读 `run_offline_audit` 与 `researchclaw audit --run-dir` CLI（退出码 0/1/2），版本锚点取 claims 自带 `policy_version` 逐条核验（`policy_version_mismatch`）。M5 DoD 机检：7 状态矩阵两平面同 status、只读快照断言、确定性、失败封闭；M5 套件 29 passed、M4+M5 88 passed（3.13.5 与 3.11.15）、相关回归 108 passed、M4 59 项零回归。**G2 全部里程碑（M0–M5）交付，G3 可开工**；O-1/O-2（annotation 供给与封顶渲染语义）移交 G3 输入。**106 计数不变**。依据：[P-064 实施](spec/arc-g2-m5-offline-audit/IMPLEMENTATION.md)。
>
> **修订**：v1.3l（2026-11-11，P-068）**M5 复审缺陷关闭**：P-065..P-067 的 D-1..D-5 全部修复——`compare_claims` 增双向集合检查（`orphan_production_decision`/`duplicate_claim_id`），gate 对重复 `claim_id` 直接 block（`duplicate_claim_ids`），`--policy-version <1` 与 `--output` 失败 → exit 2，诊断统一 stderr，`no_claims` 收紧为无 claims 且无 production。P-067 D-5 集成约束（集合检查无条件、逐条循环保留守卫）已落地。实测：M5 36 passed、M4+M5 95 passed（3.13.5 与 3.11.15）、相关回归 108 passed、既有 29 项零回归。**106 计数不变**。依据：[P-068 修复](spec/arc-g2-m5-offline-audit-fixes/IMPLEMENTATION.md)。
>
> **修订**：v1.3m（2026-11-11，P-070）**G3 M0 决策采纳**：G3 readiness 的 Q-1..Q-9 由「建议」升为「已采纳决策」——Stage 20 允许 `PARTIALLY_FORMALIZED` 但强制 `formalization_gap` 标注；ArtifactNode 大文件只存指针；annotation 跟随封顶后状态并由 Stage 14 生产；`pipeline_summary` 采用 JCS + SHA-256 侧车 + `stage_events` 哈希链；循环检测采用签名+零新增+网络豁免；RunMandate 启动即不可变；K5 未解析即阻断；敏感产物只存指针。G3 M0 顺延 **P-071**。**106 计数不变**。依据：[G3 readiness v1.2](spec/arc-g3-readiness/RESEARCH.md)。
>
> **修订**：v1.3n（2026-11-11，P-074）**G3 M0 设计冻结**：六组接口定稿——ArtifactNode v1（12 字段/哈希/指针边界）、pipeline_summary（JCS+侧车+M2 事件链）、stage_events/循环（3 次同签名+零新增+网络豁免）、claim 脊柱（vendor CitationLabel 复用、claim_annotations、`[c-xxxxxxxx]`、claim_export、cap_reasons）、治理（RunMandate/StageHandback/prompt_version）、K5/retrieval。20 个验收 ID 映射到 **M1=P-075、M2=P-076、M3=P-077、M4=P-078、M5=P-079**；本批零代码/零测试。**106 计数不变**。依据：[G3 M0 设计包](spec/arc-g3-m0-design/DESIGN.md)。
>
> **修订**：v1.3o（2026-11-11，P-075）**G3 M1 交付（ArtifactNode + summary 侧车）**：新增 `evidence/artifact_node.py`（12 字段、content_hash/inputs_digest、blob/指针、`register_stage_artifacts`、`verify_tree`、`project_to_evidence`）与 `evidence/summary_check.py`（canonical compact JSON + `.sha256` 侧车 + 可选事件锚定）；runner DONE 阶段注册节点、summary 改原子写 + 侧车。实测：M1 21 passed（3.13.5 与 3.11.15）、M1+runner 67 passed、runner/checkpoint/kb/report 92 passed；AN-1/2/3 与 A3-2 侧车达标。事件链三向留 M2，AN-4/5/6 导出侧全量留 M3。**106 计数不变**。依据：[P-075 实施](spec/arc-g3-m1-artifacts/IMPLEMENTATION.md)。
>
> **修订**：v1.3p（2026-11-12，P-078）**G3 M2 交付（循环护栏 + summary 事件链）**：新增 `runtime/stage_events.py`——`plan_sig` 取 stage-03 计划、`new_rows` 保留冻结行数语义、`row_ids_digest` 识别同计划同结果、`network_error` 取 `retrieval_status.json`；连续 3 轮同签名同结果 → `PAUSED`/`E_LOOP_DETECTED`，2 轮 → WARN，网络错误整轮豁免，坏行末行容忍/中间封闭（O-4 闭合）。**D-2 修复**：`pipeline.summary` 锚点只在顶层执行写一次，验证改为「`payload_sha256` 结构 + 同执行段至多一锚 + 末锚匹配」，追加伪锚即判红；`EVENT_TYPES` 与前端常量同步。实测：M2 套件 30 passed（3.13.5 与 3.11.15）、相关回归 99 passed、性能 200 事件 0.032ms。**编号顺延**：P-077 复核占用原 M3 槽位，M3/M4/M5 顺延为 **P-079/P-080/P-081**；M0 §5.2 的 Stage 5 签名偏移以 DR-2/U-2 登记。**106 计数不变**。依据：[P-078 实施](spec/arc-g3-m2-stage-events/IMPLEMENTATION.md)、[P-077 复核](docs/arc-g3-m1-review-20261112.md)。
>
> **修订**：v1.3q（2026-11-12，P-079）**G3 M2 复核通过（零缺陷）**：独立异构复核 V-1..V-12 全过——30 passed 双环境复跑、回归 99、接线顺序、边界诚实登记全部属实。11 组探针：伪锚两形态均判红、**同域一致重写绕过证实 DESIGN §4.2 边界声明准确**、8 线程并发零丢失、无 id 结果集同构确认实施批 P3-2、豁免轮穿插语义正确；初判 2 项 FAIL 复判均为探针构造偏差（撤回）。O-1..O-4 登记（torn tail 单行语义与 EventLog 不一致、window 无下界、并发零丢失非契约保证）。**编号再顺延**：本复核占用 P-079，M3/M4/M5 = **P-080/P-081/P-082**。**106 计数不变**。依据：[P-079 复核](docs/arc-g3-m2-review-20261112.md)。
>
> **修订**：v1.3r（2026-11-12，P-080）**G3 M1/M2 修复批**：新增 `runtime/filelock.py`（stdlib 跨平台 advisory 锁，`msvcrt.LK_NBLCK` / `fcntl.LOCK_NB` + 轮询 + 超时）——**D-1 并发注册丢节点**（barrier 探针 150/150 复现、40 轮 `PermissionError`）修复后 **150 轮 0 丢失 0 异常**；跨进程探针 PASS；`os.replace` 增 3×10 ms 瞬时冲突重试。P-079 O-1..O-3 全部关闭（账本尾部连续坏行容忍、`window<1` 显式拒绝、事件追加跨进程互斥）。**P-077 D-3 撤回**：locator 已含 stage 前缀，跨 stage 同内容节点本就 id 不同（Nix input-addressing 等价语义），探针复验 2 节点均保留，故不改 `node_id` 公式。实测：套件 52 passed（3.13.5 与 3.11.15）、回归 109 passed、200 次注册 169.8 ms。M1/M2 DESIGN 升 v1.1。**M3/M4/M5 = P-081/P-082/P-083**。**106 计数不变**。依据：[P-080 实施](spec/arc-g3-fix-batch/IMPLEMENTATION.md)、[P-077 复核](docs/arc-g3-m1-review-20261112.md)、[P-079 复核](docs/arc-g3-m2-review-20261112.md)。
>
> **修订**：v1.3s（2026-11-12，P-081）**Spec 门禁加固**：P-080 后的强制力审计发现两处缺口——① CI 只有 `pre-commit --all-files`，`step_enforce` 本地模式取 `_local_changed()`，CI checkout 干净时为空集 → **空转**（实测 exit 0）；② `FEATURE_RE` 只匹配已存在四文档，**四文档齐全无判据**。加固：`spec-gates` 增 range 兜底（`fetch-depth: 0`、`BASE=before 或 pull_request.base.sha`、全 0/不可达显式跳过、`--base` + 变更集、`rev-list --merges` 逐个 `--check-merge`）；`spec_map` 增 P 行 `basis` 与 `row_tier`；`step_enforce` 对 **P≥81** 的 T1 批次强制四文档齐全，T3 跳过，缺档位判红（阈值从本批起生效，不回溯）。实测：红 8 failed → 绿 16 passed；`--base HEAD~1`（29 路径 / 3 P / 3 session）exit 0。**M3/M4/M5 = P-082/P-083/P-084**。**106 计数不变**。依据：[P-081 实施](spec/arc-spec-gate-hardening/IMPLEMENTATION.md)。
>
> **修订**：v1.3t（2026-11-12，P-082）**Spec 门禁严格模式（用户裁决 G-3/G-4）**：`GATE_STRICT_MIN_P=82`，`BATCH_BINDING_MIN_P` 与 `EVIDENCE_MIN_P` 由 129/137 **下调至 82**——P-082 起 feature 绑定、四文档（T1）、digest 绑定同时生效；新增 `_require_tiers` 让档位词检查覆盖 batch / session / batch-registration 三模式（P≥82 的声明行必须含 T1 或 T3，T3 仍合法无四文档）。本批 session 绑定四文档 sha256 自证（定稿→stage→digest→session）。实测：红 4 failed → 绿 20 passed，P-081 既有 5 项零回归。**M3/M4/M5 = P-083/P-084/P-085**。**106 计数不变**。依据：[P-082 实施](spec/arc-spec-gate-strict/IMPLEMENTATION.md)。
>
> **修订**：v1.3u（2026-11-12，P-083）**G3 M3 交付（claim 脊柱）**：新增 `evidence/claim_spine.py`——Stage 14 显式绑定表 `claim_annotations.json`（metric/value/n/ci/condition/source/`evidence_locator`/`evidence_digest`）、`[c-xxxxxxxx]` 标记与 `§<heading>` 段落定位、Stage 22 `claim_export.json`（只导出 deliverable，`citation_label` 复用 vendor 词表）、Stage 23 `verify_claim_trace` + `verify_claim_digests` 三出口一致性与证据复算。`claim_policy` 显式 re-export vendor `CitationLabel`（差集仅 `speculation`），`ClaimDecision.cap_reasons` 落 gate/export；Stage 20 annotation 合并顺序 external > legacy root > stage14。实测：M3 套件 **114 passed 双环境**、相关回归 177 + `test_rc_executor` 207、性能 35.83ms；A3-1/A3-3 达标，3 项 P3（U-1..U-3）登记。**M4/M5 = P-084/P-085**。**106 计数不变**。依据：[P-083 实施](spec/arc-g3-m3-claim-spine/IMPLEMENTATION.md)。
>
> **修订**：v1.3v（2026-11-12，P-084）**G3 M3 复核（1 P2 + 5 P3）**：独立异构复核 V-1..V-12（双环境 114×2、回归 177 + rc_executor 组 270、登记链）全过；12 组探针确证 **D-1 P2 示例标记误阻断链**——Stage 17 prompt 文法说明自带示例 id `c-1a2b3c4d`，论文正文复述即触发 `unknown_claim_marker` → `claim_marker_not_exported` → Stage 23 误阻断 gate pass 的正常 run（fail-closed 假阳性，X-12b 干净复跑确证）；D-2..D-6 五项 P3（标记块级归属错位/n 缺省伪造 1/版本化 stage-14 annotation 落错目录/论文回退 17 先于 19/大写标记静默）；O-1..O-6（含 P-083 IMPLEMENTATION §5 测试计数 18≠19 读数偏差）。修复批与 M4/M5 排期**待用户裁决**（建议 P-085 修复 / P-086 M4 / P-087 M5，沿 P-077 修复批前置先例）。**106 计数不变**。依据：[P-084 复核](docs/arc-g3-m3-review-20261112.md)。
>
> **修订**：v1.3w（2026-11-12，P-085）**G3 M3 D-1 修复（用户裁决 ①+②）**：① Stage 17 文法示例由合法 hex `c-1a2b3c4d` 改为**非匹配占位符** `[c-xxxxxxxx]`（`x` 不属 `[0-9a-f]`，正则天然不提取），并加「勿复制/勿虚构」；② `extract_claim_markers` 由空行分块改**逐行扫描**——代码围栏（```/~~~）开关、行内代码剔除、标题即时生效（附带关闭 P-084 D-2 归属错位）。③（unknown marker 降 warning）未采纳，真实未知 hex id 仍 fail-closed。实测：双环境 **118 passed**、十文件回归 **181 passed**、E2 占位符/围栏放行且 `c-deadbeef` 仍判红；ADD 30/30、3 项 P3。**M4/M5 仍为 P-086/P-087，待后续裁决**。**106 计数不变**。依据：[P-085 实施](spec/arc-g3-m3-claim-fixes/IMPLEMENTATION.md)。
>
> **修订**：v1.3x（2026-11-12，P-086）**G3 M3 修复复审通过（零 D 级）**：独立异构复审 V-1..V-10（双环境 118×2、回归 181、测试计数 18=14+4 读数准确、`c-1a2b3c4d` 代码零残留、`CLAIM_MARKER_RE` 未改）全过；8 组新角度探针确证 ①+② 真实关闭误阻断链（E2 端到端：占位符 + 围栏示例 + 正常 claim → `trace_ok=True`），fail-closed 未退化；零 D 级缺陷，O-1..O-3 三项 P3 静默面（标题内标记丢弃/缩进代码块不跳过/未闭合行内码提取）登记为加固候选。**M4/M5 = P-087/P-088**。**106 计数不变**。依据：[P-086 复审](docs/arc-g3-m3-claim-fixes-review-20261112.md)。
>
> **修订**：v1.3y（2026-11-13，P-087）**G3 M4+M5 合并交付（用户裁决）**：M4 新增 `runtime/mandate.py`——`RunMandate` 在 `execute_pipeline` 前幂等写入且不可变（run_id 不一致拒绝）、`StageHandback` scope 子集校验（越界 `E_HANDBACK_SCOPE`，runner 将暂停结果改 FAILED）、`prompt_version` 在 `for_stage` 渲染点计算并随 `RenderedPrompt.version` 返回 + INFO 日志；M5 新增 `knowledge/k5_refs.py`——`tb:`/`paper:` 文法（键末字符收紧，句末句号不入键）、KB 文件名/BibTeX key 解析、Stage 22 预检 + Stage 23 终检双阻断 `E_K5_UNRESOLVED_REF`；`pipeline_summary.retrieval_degraded` 字段 + Stage 22 论文注记与报告。实测：新增 **17 passed 双环境**、相关回归 **401 passed**、红 4 failed → 绿 17 passed；ADD 42/42、3 项 P3。**106 计数不变**。依据：[P-087 实施](spec/arc-g3-m4-m5-governance-k5/IMPLEMENTATION.md)。
>
> **修订**：v1.3z（2026-11-13，P-088）**G3 收口复核（不可直接收口）**：独立异构复核 17 项验收（A3-1..8、AN-1..6、FC-1..3），G3 相关 11 文件 **185 passed**；15 项可判绿，**2 项 P2 阻断**——A3-7 仅在 `for_stage` 渲染点记录 `prompt_version`，直连 `_chat_with_prompt`/`llm.chat` 不记录且 claim 无版本字段；A3-8 的 `write_handback` 只有定义与单测、无生产阶段生产者/交回路由。另 O-1 AN-1 materialized 原始产物漂移不检测（blob 为 canonical）、O-2 A3-6 缺配置变更对照、D-3 P3 总纲与 P-087 文档的 A3-7/A3-8 编号互换。建议 **P-089 修复 + P-090 复评**后再决定 G4/G5/G8a。**106 计数不变**。依据：[P-088 复核](docs/arc-g3-closure-review-20261113.md)。
>
> **修订**：v1.4a（2026-11-13，P-089）**G3 收口修复**：① A3-7 请求级追踪——新增 `runtime/prompt_context.py`（ContextVar），`PromptManager.for_stage` 写入版本、`LLMClient.chat` 每次请求记录 `llm.request prompt_version=...`；Stage 17 写 `claim_prompt_versions.json`，Stage 22 `claim_export.json` 每条附加 `prompt_version`；② A3-8 handback 生产——Stage 17 两个阻断分支写 `handback.json`，runner 抽出 `_apply_handback_guard`，越界转 FAILED；③ A3-6 补配置变更对照；④ A3-7/A3-8 编号按总纲统一（P-087 文档受控回边）。实测：新增 4 项、修改 3 项，双环境 31/30 passed，相关回归 **357 passed**；ADD 34/34、3 项 P3。**106 计数不变**。依据：[P-089 实施](spec/arc-g3-closure-fixes/IMPLEMENTATION.md)。
>
> **修订**：v1.4b（2026-11-13，P-090）**G3 收口复评（A3-7/D-3 闭合，A3-8 未闭合）**：独立异构复评 8 组探针——A3-7 **闭合**（上下文版本/请求日志实际输出/侧车/export 携带版本/向后兼容 5/5）；D-3 **闭合**（总纲与 P-087 编号一致）；A3-8 生产与越界阻断成立，但**新发现 D-1 P2**——`validate_handback` 用离散集合匹配，而 mandate 范围记法 `stage:1-23` 与 Stage 17 生产的 `stage:12-14` 语义不一致，真实 run 中 Stage 17 暂停被升级为 FAILED（fail-closed 假阳性，探针实证）；CI 盲区确证（93 passed 全绿）。建议 **P-091 范围语义修复 + P-092 复评**。**106 计数不变**。依据：[P-090 复评](docs/arc-g3-recheck-20261113.md)。
>
> **修订**：v1.4c（2026-11-13，P-091）**Handback scope 范围语义修复**：`validate_handback` 由离散集合匹配改为范围包含判定——`stage:A-B` 覆盖 `stage:C-D` 当且仅当 `[C,D] ⊆ [A,B]`，`stage:N` 视为单点，`tool:*` 保持精确匹配，非法格式 fail-closed；`RunMandate`/`StageHandback` 数据形态与错误码不变。补 4 项单元测试 + 真实 Stage 17 `blocked_no_metrics` → runner guard 端到端回归（断言仍为 PAUSED，封堵 P-090 指出的 CI 盲区）。实测：相关回归 **361 passed**、双环境关键集 15/14 passed；ADD 30/30、2 项 P3（非严格先红后绿、无通配语法）。建议 **P-092 复评 D-1** 后收口 G3。**106 计数不变**。依据：[P-091 实施](spec/arc-g3-handback-scope/IMPLEMENTATION.md)。
>
> **修订**：v1.4d（2026-11-13，P-092）**D-1 复评通过——G3 正式收口**：独立异构复评 4 组探针——P-1 复跑 P-090 原始失败场景（`stage:12-14` × `stage:1-23`）已放行、P-2 包含矩阵 9/9（子范围/单点/超集/部分重叠/工具精确/非法格式均与预期一致）、P-3 真实 Stage 17 阻断 → handback 落盘 → runner guard **保持 PAUSED**、P-4 工具越界仍判红；**D-1 闭合 → A3-8 闭合 → G3 全部 17 项验收（A3-1..8、AN-1..6、FC-1..3）闭合，G3 收口**。CI 盲区已封堵（guard 断言进入 `test_rc_executor` 阻断用例）。遗留 3 组 P3（AN-1 blob 边界、Stage 17 标记静默面、handback 生产面/日志/索引/通配）不阻塞。**下一步：G4（先 MCP 版本对齐验证）/ G5 / G8a 可开工**。**106 计数不变**。依据：[P-092 复评](docs/arc-g3-recheck-d1-20261113.md)。
>
> **修订**：v1.4e（2026-11-13，P-093）**G4 开工前置 MCP 版本对齐验证通过**：PyPI 实查 `mcp` 2.x 实存（2.0.0..2.3.0，latest 2.3.0），pin `mcp>=2.1,<3` 有效；临时 venv 装 2.3.0 实测——代码所用 `MCPServer`/`Client`/`StdioServerParameters`/`CallToolResult(content,structured_content,is_error)`/`@mcp.tool` 全部存在，仓内 MCP 测试 **42 passed**；CI extras job 按 pin 安装并冒烟，**"按 v2 文档写、按旧 SDK 跑" 的仓内风险不成立**。协议术语订正：2026-07-28 官方称 Modern（无握手、每请求 `_meta` 携带版本、stateless），`2025-11-25` 及更早为 Legacy（`initialize` 握手），非官方 "v1/v2"。发现本机 Anaconda 全局装旧 SDK 1.27.2 不满足 pin（本机 MCP 测试收集 ERROR，属环境漂移，CI 不受影响；修复 = `pip install -U "mcp>=2.1,<3"` 留用户执行）。**G4 可开工**。**106 计数不变**。依据：[P-093 调研](spec/arc-g4-mcp-alignment/RESEARCH.md)。
>
> **修订**：v1.4f（2026-11-13，P-094）**G3 遗留 P3 一次性清理（用户裁决）**：claim spine 六项静默面修复——D-3 annotation `n` 缺省省略（不再伪造 1）、D-4 版本化 stage-14 场景 annotation 恒写 live 目录、D-5 论文回退顺序 22→19→17、D-6 大写标记 casefold 提取（键恒小写，未知大写 id 仍 `unknown_claim_marker` 判红）、P-086 O-2 缩进代码块跳过、O-3 未闭合行内码截断；全部单向 fail-closed。P-083 O-3 登记面订正（测试计数 18→19）+ DESIGN §8 设计缺口订正，P-083 session 受控回边（seq 8-9）。CI extras job 加 mcp 版本断言（`importlib.metadata` 元组比较 `>= (2,1)`——订正 P-093 §6.3 建议形式，`mcp` 无 `__version__` 属性）。实测：新增 6 项、claim spine 套件 19→25，双环境 **125×2 passed**、M1-M5 十文件 **199 passed** + 扩展组 **348 passed**。登记遗留：P-084 O-4（论文 live-or-latest）、P-086 O-1（标题行内标记）。**106 计数不变**。依据：[P-094 实施](spec/arc-g3-p3-cleanup/IMPLEMENTATION.md)。
>
> **修订**：v1.4g（2026-11-13，P-095）**P-094 独立异构复评（六项目标修复成立，新增 1 项 P3）**：异构基座 **DeepSeek-V4.1-Flash（复评）vs GLM-5.3-Flash（实施）**，V-1..V-12 一手复验全真（双环境 125×2、十文件 199、扩展组 348、collect 25、两 session digest 逐字节匹配 HEAD、ci.yml 断言形式）；44 组对抗探针 4 组异常同根——**D-1 P3**：缩进块启发式**无列表上下文**，4 空格嵌套列表/数字列表/悬挂缩进中的真实 `[c-…]` 被当示例丢弃（K1 实证：未发布 claim 仅在嵌套列表被引用时 `export_claim_labels` 不报 `unpublished_claim_cited`、trace 仍 `ok=True`，属 **fail-open 回归**），且 **tab 不等价 4 空格**（tab 缩进示例块内标记仍提取，D-1 误阻断路径残留面）；O-1..O-7 七项观察（派生视图未列边界、标题内标记、bool/float count、空修订稿遮蔽、HTML 注释、CI 版本解析边界）。**结论：P-094 六项目标修复（D-3/D-4/D-5/D-6/O-2/O-3）全部真实关闭，G3 验收不受影响；「全部单向 fail-closed」声明不完全成立**。建议 **P-096** 收敛 D-1（约 10 行 + 4 项测试，含 CommonMark「缩进块不得中断段落」对齐与列表项排除）→ **P-097** 复评闭环；若延后须显式登记为遗留 P3，不得按「零缺口」叙述。**106 计数不变**。依据：[P-095 复评](docs/arc-g3-p3-cleanup-review-20261113.md)。
>
> **修订**：v1.4h（2026-11-13，P-096）**D-1 收敛（用户裁决）**：缩进块判定改**上下文感知**——① `_NESTED_LIST_RE` 使 4 空格嵌套 bullet/数字列表属列表内容而非代码（F-1/F-2）；② 按 CommonMark「缩进代码块不得中断段落」，`prev_kind ∈ {para,list,code}` 时的 4 空格行为续行并恢复提取（F-3，修悬挂缩进）；③ `_INDENT_CODE_RE` 纳入 `^\t`（tab 等价 4 空格，F-4）；④ 下游 K1 恢复 `unpublished_claim_cited`（F-5）；⑤ 围栏优先/空行不断块/低缩进闭块/块内伪标题（P-085+P-094 语义）零回退（F-6）。实测：新增 6 项（claim spine 25→31），红 **5 failed/26 passed** → 绿 **31 passed**，双环境 **131×2**、十文件 **205** + 扩展组 **348 passed**，E2 八形态对照迁移表全通过。剩余为行级启发式固有边界（列表项内 6+ 空格续行等）已显式声明。建议 **P-097** 复评（由 GLM 基座执行以保持 RULE-5 交叉）。**106 计数不变**。依据：[P-096 实施](spec/arc-g3-indent-context/IMPLEMENTATION.md)。
>
> **修订**：v1.4i（2026-11-13，P-097）**P-096 独立异构复评通过（零 D 级，G3 提取器验收闭环）**：异构基座 **GLM-5.3-Flash（复评）vs DeepSeek-V4.1-Flash（实施）**，与 P-095 形成 RULE-5 双向交叉。V-1..V-10 一手复验全真（双环境 131×2、十文件 205、扩展组 348、collect 31、两 session digest 逐字节匹配 HEAD）；**33 组对抗探针**（26 迁移表证伪 + 7 tab 边界扫描）**零 D 级**——列表上下文四形态与单 tab 等价全部关闭、K1 下游 `unpublished_claim_cited` + trace 判红恢复、P-085/P-094 零回退；O-1 tab+空白边界（`\t\t`/`\t `/`\t \t` 前缀多提取，**误阻断假阳性方向非漏检**，非本批回归，修复约 3 行）、O-2 块内深缩进围栏翻转（`_FENCE_RE=^\s*` P-085 沿袭，少提取方向）；M2e 探针笔误如实修正（实现与 CommonMark 一致）。**P-085 D-1「示例误阻断」家族收敛：主路径全部闭合，残留仅 O-1（无漏检）**。**G3 claim spine 提取器验收闭环；G4 可开工（无阻断）**。O-1 修复待用户裁决（可与 G4 前置合并）。**106 计数不变**。依据：[P-097 复评](docs/arc-g3-indent-context-review-20261113.md)。
>
> **修订**：v1.4j（2026-11-14，P-098）**O-1 收敛（用户裁决先行小修）**：`_INDENT_CODE_RE` tab 分支 `\t` → `\t[ \t]*`——行首 tab 起始缩进必 ≥4 列（CommonMark tab stop），穷尽全部 tab 前缀形态；`\t\t`/`\t `/`\t \t` 三前缀不再多提取（T2/T3/T4 关闭），`\t\t- x` 修复后按 CommonMark 判代码（8 列无外层列表非列表项）；`_NESTED_LIST_RE` 有意不改（`\t- x` 列表内容 M1d 保持提取）；状态机/围栏/行内码零改动。实测：新增 2 项（claim spine 31→33），红 **1 failed/32 passed** → 绿 **33 passed**，双环境 **133×2**、十文件 **207** + 扩展组 **348 passed**，E2 **15 形态全过**（tab 扫描 T1-T7 + `\t\t-` + M1d + 迁移表 6 护栏）。**P-085 D-1「示例误阻断」家族全部闭合（含 O-1）**；剩余 O-2（块内深缩进围栏，少提取方向）与 P-095 O 表维持登记。建议 **P-099** 由 DeepSeek 基座复评（RULE-5 交叉）或直接裁决 G4 开工。**106 计数不变**。依据：[P-098 实施](spec/arc-g3-tab-normalize/IMPLEMENTATION.md)。
>
> **修订**：v1.4k（2026-11-14，P-099）**G4 正式开工：M0 设计冻结**（按 P-074 先例，T1 零生产代码）。逐项核对 A4-1..A4-10：**6 项完全缺失**（`tools/registry.yaml` 与加载器、启动期 schema 校验、审批门、`HostProfile`、`GET /api/tools`、MCP 动态注册）、**3 项半接线**（沙箱有 network 四档/`--rm`/`--gpus all` 但无 `--memory/--pids-limit/--cpus` 与 TTL、`build_subprocess_env` 3 文件、`safe_join` 2 文件）、**1 项地基就绪**（`EVENT_TYPES` 已含 `tool.call`/`tool.result`，**全仓无生产者**）。E2 探针：`mcp` 2.3.0 的 `MCPServer` 类无 list_changed，但 `server/session.py:461`、`connection.py:441` 提供 `send_tool_list_changed()`，`subscriptions.py` 负责协商 → A4-10 可行。冻结：注册表三段 schema + 7 校验规则/错误码、动态注册与 listChanged、tool 事件字段表（只落 digest+摘要）与 `orphan_call` 时点、沙箱 label/network/quota/TTL/137 五要素、AST 覆盖守卫、`HostProfile` 纯数据。拆 **G4-M1..M5**（P-100..P-104）并映射全部 10 项验收，每项唯一归属。Q-1..Q-6 决策建议冻结（Q-1 `jsonschema` 并入 server/mcp extras）。**106 计数不变**。依据：[P-099 设计](spec/arc-g4-m0-design/DESIGN.md)。
>
> **修订**：v1.4l（2026-11-14，P-100）**P-099 M0 设计独立异构复核（主线成立，2 项 P2 须 M1 开工前吸收）**：异构基座 **GLM-5.3-Flash（复核）vs DeepSeek-V4.1-Flash（实施）**，RULE-5 交替交叉延续。V-1..V-12 一手复验：现状断言 11 项中 **10 项成立、1 项证伪**——**D-7** RESEARCH A4-3「无 `--memory`」不成立（`docker_sandbox.py` L389 已有 `--memory=8192m` + `--shm-size`，G-7 缺口收窄为 **pids/cpus/label/TTL/137 五项**，A4-3 现状改 ⚠️ 半接线）；SDK 探针复现；session digest 零 mismatch；零代码变更。12 组设计对抗推演：**D-1 P2 审批门组合漏洞**——`approval=never`×`risk=high` 不落任何拒绝分支，高危工具可配置为永久免审批（fail-open，违反 A4-5）；修复 = 注册表校验新增 `risk=high ⇒ approval ≠ never`（V-8）+ 审批门保险分支双保险。**D-2 P2 核心路径依赖 optional extras**——registry 校验的 `jsonschema` 矛盾（建议升核心依赖）。**5 项 P3**：D-3 137 仅 memory/pids（`--cpus` 是 throttling）、D-4 TTL kill 时产物未必落盘（`reason=ttl_timeout`）、D-5 SDK schema 注入机制未定（M2 前置 spike）、D-6 AST 守卫精度（建议注册制白名单+兜底）、D-7 现状订正；O-1..O-8（hitl/escalation 复用、摘要脱敏、gpu 字段、启动范围、M2/M3 集成点、编号顺延）。**G4 仍可开工**：D-1/D-2 作为 M1（P-101）设计修正输入随实现落地，不阻塞；**M1..M5 顺延 P-101..P-105**。**106 计数不变**。依据：[P-100 复核](docs/arc-g4-m0-design-review-20261114.md)。
>
> **修订**：v1.4m（2026-11-14，P-101）**G4-M1 交付：工具注册表与启动校验（A4-1 达成）**：Q-1..Q-5 五项裁决落地——**Q-1 (P-100 D-2) `jsonschema>=4.20` 升核心依赖**（registry 属核心包 + fail-closed，optional extras 会绑架 CLI 启动）；**Q-2 (P-100 D-1) V-8 规则** `risk=high ⇒ approval ∈ {always,high_only}`（`E_REGISTRY_APPROVAL`，配置层关闭 fail-open；运行时保险分支留 M3）；**Q-3 分级启动**（load 必抛、进程退出由 server/invoker 决定、纯 CLI 不加载）；**Q-4** 顶层 version 严格 int；**Q-5 V-5a/V-5b 拆分**（格式必做 + importlib 延迟，消除核心路径对 mcp extra 隐性依赖）。交付 `tools/registry.yaml`（6 工具 schema **逐字搬迁**，T-2 deep equality 锁定 INV-4）+ `researchclaw/tools/registry.py`（9 条校验 fail-closed 首错即抛 + `reload()` 旧实例不变）+ 14 函数→19 用例。**编号顺延落定 M1..M5 = P-101..P-105**（M0 文档受控回边：D-7 现状订正、V-5a/b、V-8、Q-1 裁决 + P-099 session seq6-7 rebind）。实测：红 `ModuleNotFoundError` → 首轮 6 failed/13 passed（**测试 helper 两处 bug**，诚实记录）→ **19 passed**；3.13.5 七文件 **194 passed**（含 MCP 42 项）、3.11.15 18 passed/3 skipped（mcp 缺席 `importorskip` 诚实 skip）、宽回归 **278** + 扩展组 **348 passed** 零失败；CI 清单 + `test_tool_registry.py`。**106 计数不变**。依据：[P-101 实施](spec/arc-g4-m1-registry/IMPLEMENTATION.md)。
>
> **修订**：v1.4n（2026-11-14，P-102）**P-101 M1 独立异构复核（主线成立；1 项 P2 阻塞 M2 开工）**：异构基座 **DeepSeek-V4.1-Flash（复核）vs GLM-5.3-Flash（实施）**，与 P-100 形成 RULE-5 双向交叉。V-1..V-12 全真（19 collected、七文件 **194**、3.11 **18+3skip**、扩展组 **348**、digest 8 文件零 mismatch、边界 18 文件、A4-1 正负向真实、INV-4 等价搬迁、核心路径无 mcp 导入、M0 回边 legacy exit 0）。**21 组对抗探针**：V-8 五组绕过尝试全拒（大小写/缺失/前导空格/合法组合）、handler strict 与 profile 校验全过；**D-1 P2 wheel 安装缺注册表**——hatch `packages=["researchclaw"]` 不含仓库根 `tools/registry.yaml`，site-packages 下默认路径解析为 `site-packages/tools/registry.yaml`（不存在），**pip 安装用户 M2/M3 启动必然失败**；修复 = 包内资源 `researchclaw/tools/registry.yaml` + hatch force-include + packaging job 冒烟（M2 批内先修）。**D-2 P3** INV-6 不可变告破（frozen dataclass 不冻结嵌套 dict，两处实证可改）；**D-3 P3** 错误码错配（文件不存在/目录/空文件一律 `E_REGISTRY_VERSION`）。O-1..O-7（未知键静默、outputSchema 新增声明、YAML 重复键、env 覆盖、双源、编号顺延）。**编号顺延：M2..M5 = P-103..P-106**。**M1 验收不受 D-1 影响（未接线）；M2 开工前须先修 D-1**。**106 计数不变**。依据：[P-102 复核](docs/arc-g4-m1-registry-review-20261114.md)。
>
> **修订**：v1.4o（2026-11-14，P-103）**G4-M2 交付：动态注册 + listChanged 接缝 + `GET /api/tools`（A4-10 达成）**：批内先修 **P-102 D-1/D-2/D-3**（包内资源 + hatch force-include + `importlib.resources` + packaging 冒烟；`_freeze`/`unfreeze` 只读包装；错误码拆 `E_REGISTRY_UNREADABLE`/`E_REGISTRY_PARSE`）；**D-5 定案路径 B**（`tool.parameters` 直写注入，注册表 schema 原样保留含 `anyOf`，deep equality 守卫）。交付 `registry_adapter.py`（**零工具名硬编码** T-4、`refresh_from_registry` 失败旧注册不变、notifier 接缝）、`GET /api/tools` 字段白名单（不暴露 handler/profile）、`server.py` `_register_tools` 走 adapter + 裸 dict 返回。**三轮 SDK 兼容修正诚实记录**：①合成签名参数名 `_` 前缀被拒 → `kwargs`；②CallToolResult 双重包装崩 → 裸 dict + `structured_output=False`；③**mappingproxy 跨 JSON-RPC 序列化崩**（server 日志抓到 `PydanticSerializationError`）→ unfreeze。**listChanged 阻塞点显式登记**：stdio 单连接无运行期 session（`session_manager` 懒加载即抛），notifier 接缝 + fake 测试在位，真通知留 HTTP/多 session 批次。实测：四套件 **76 passed**（3.11 **74/2skip**）、宽回归 **295+5skip**、扩展组 **348 passed** 零失败；M0 第三次回边 seq8-9。**106 计数不变**。依据：[P-103 实施](spec/arc-g4-m2-dynamic-tools/IMPLEMENTATION.md)。
>
> **修订**：v1.4p（2026-11-14，P-103 复核收敛）**M2 独立异构复核（并入 P-103 不占号，用户裁决）+ 批内收敛**：异构基座 **DeepSeek-V4.1-Flash（复核）vs GLM-5.3-Flash（实施）**。V-1..V-11 一手复验 + **17 组对抗探针**：A4-10 前后半/REST 白名单/启动 fail-closed/P-102 D-2·D-3 关闭均为真，listChanged 阻塞证据独立证实（`connection` 属性不存在、`session_manager` 属性激活即抛 RuntimeError）。**发现 1 P1 + 2 P2 + 2 P3**：**D-1 P1 wheel 构建失败**——v1.4o 所写「force-include」把仓库根文件映射到已存在的包内副本同一路径（`ValueError: duplicate archive entry`），且违反既有 `test_packaging.py` no-force-include 契约测试（CI 全清单 1 failed/600 passed，**D-1 实未关闭**）；**D-2 P2 可选参数 None 注入**——pydantic 按合成签名默认值把缺省可选参数填成 `None` 下发，`run_pipeline.auto_approve` 由 legacy 默认 `True` 翻转为 `False`（MCP 42 项只锁 schema 未覆盖参数语义）；**D-3 P2 handler 指向类对象**（`resolve()` 返回 `ResearchClawMCPServer` 类，invoker 调用会构造而非分发）；D-4 DESIGN 三处漂移、D-5 读数失准（dynamic 12 实为 10、「宽回归 295/5」不可复现）。**批内收敛（受控回边，M3=P-104 不变）**：删 force-include（注册表以普通包数据分发，CI wheel required 加注册表）、`_call` 清洗 None 可选参数、handler → `researchclaw.mcp.server:dispatch_tool`（新增模块级调用点）+ `resolve()` 拒绝类/不可调用、删 `__registry_handler__` 死属性、DESIGN 回填。修复后：四套件 **79 passed**（3.11 含 extras 79 / 无 extras 24+1skip）、CI 全清单 **604 passed / 13 skipped 零失败**、wheel 实构建三连全过（428 文件零重复 + 注册表在包内 + 装 wheel 后 `load_registry()` 成功）。**106 计数不变**。依据：[P-103 复核](docs/arc-g4-m2-review-20261114.md)、[P-103 实施 v1.1](spec/arc-g4-m2-dynamic-tools/IMPLEMENTATION.md)。
>
> **修订**：v1.4q（2026-11-14，P-104）**G4-M3 交付：tool 事件 + orphan_call + 审批门（A4-4/A4-5 达成）**：新建 `tools/invoker.py`（schema 校验 → 审批门 → `tool.call` → handler → `tool.result`；拒绝/校验失败不写 call，保证「有 call 必有 result」）、`tools/approvals.py`（fail-closed 读 + filelock/原子 `grant`）、`mcp/handlers.py`（6 个 per-tool 函数，**删除 `dispatch_tool`/`_default_server` 单例绕行**，关闭 P-103 复核 O-11）；`EVENT_TYPES` 新增 **`tool.orphan_call`**（I-5 M3 裁决）并在 `pipeline.summary` 前幂等扫描；CLI `approvals grant` 最小写通道。**D-Q1 run-scoped 显式注入**：MCP 外部调用 `event_log=None`，不写 run 事件（覆盖边界 DESIGN §5 F-5 显式声明）；`approval.required` 条件化为「有 sink 才写、无论如何拒绝」（F-4，随 M0 §5 回边）。**运行时 schema 校验**（O-10）：必填 null/类型错误 → `E_INVALID_ARGUMENTS`，关闭 P-103 O-10。实测：新增 **19 用例**（先红 collection error → 18/1 failed（T-19 测试自身缺陷修正）→ **19 passed**）；五套件 **98 passed**（registry 25 + dynamic 12 + MCP 42 + tool_events 19），3.11 **98 passed**；CI 全清单 41 文件 **623 passed / 13 skipped 零失败**；wheel **431 entries 零重复** + 装 target strict load 6 工具成功。**106 计数不变**。依据：[P-104 实施](spec/arc-g4-m3-tool-events/IMPLEMENTATION.md)、[P-103 复核](docs/arc-g4-m2-review-20261114.md)。
>
> **修订**：v1.4r（2026-11-13，P-105）**G4-M4 交付：沙箱配额 / TTL / 137 归因 / 四类逃逸（A4-2/A4-3/A4-6 达成）**：`DockerSandboxConfig` +5 字段（**真值源分层：config 优先、默认不回退；registry `sandbox_profiles` 留工具化批次消费——U-1 登记**）；`docker run` 默认 `--cpus=2`/`--pids-limit=512` + `--label rc.run=<run_id>`（`rc.tool` 实验路径省略）并**去 `--rm`**；137 可证伪归因 = finally 前 `docker inspect` 回读 `OOMKilled/ExitCode`（不可解析不归因），映射唯一实现 `ttl_timeout > resource_limit > timeout > None`（cpus throttling≠137，P-100 D-3 保持）；per-sandbox TTL 守护线程（TERM → grace 10s → KILL，只管本容器保 §11）+ harness SIGTERM handler + atexit → finalize（A4-6 产物落盘必要条件；SIGKILL 分支不宣称产物，P-100 D-4 保持；僵尸容器全局回收登记 U-2）。实测：T-1..T-14 先红全红 → **17 passed**；五套件 **130 passed**；CI 全清单 43 文件 **687 passed / 13 skipped 零失败**；wheel 三连过；e2e 证据层 **22 passed / 0 failed**（本地 Docker，slim 证据镜像如实登记；容器零残留）；RULE-3 quarantine 四要素登记。M0 受控回边（§6 落地状态块 + §9 M4 行）。**106 计数不变**。依据：[P-105 实施](spec/arc-g4-m4-sandbox-limits/IMPLEMENTATION.md)、[P-100 复核修正输入](docs/arc-g4-m0-design-review-20261114.md)。
>
> **修订**：v1.4s（2026-11-24，P-144）**总纲回填：G4 收口 + 当前进度**：P-106 已交付 G4-M5（A4-7 七处 allowlist / A4-8 三十一处 safe_join + 一豁免 / A4-9 HostProfile + 零 shell=True），CHECKLIST **83/84**，唯一待办为 Linux 分支待 CI `ubuntu-latest` 首跑；**G4 记为 10/10**。至此 P0 阶段全部收口，P1 仅剩 G5/G8a：**完成 64 / 106，开放 42**（G5 14、G6 5、G7 15、G8a 4、G8b 4）。P-107..P-143 的 CI/CD 治理、heavy 退场与动作账本属总纲外工作，不改变 106 口径。**106 计数不变**。依据：[P-106 实施](spec/arc-g4-m5-host-boundary/IMPLEMENTATION.md)、[本回填](spec/arc-roadmap-backfill/RESEARCH.md)。
>
> **修订**：v1.4t（2026-11-24，P-153）**总纲回填：G8a 收口**：P-152 交付 `ResearchPlan v1`（`researchclaw/plan/`：schema + V1–V12 + 原子存储 + Stage 2/7/8/9/14 接入），A8a-1..4 全过，CHECKLIST **34/34**；**G8a 记为 4/4**。Q15 默认值（深度 3 / 扇出 8 / 节点 40 / `max_versions=3`）由 P-152 provisional 落地，待 ARC-Bench 校准。进度 **68 / 106，开放 38**（G5 14、G6 5、G7 15、G8b 4）。P-107..P-151 的 CI/CD 治理、heavy 退场、动作账本、pipeline 复用与等价性属总纲外工作，不改变 106 口径。**106 计数不变**。依据：[P-152 实施](spec/arc-research-plan/IMPLEMENTATION.md)。
>
> **修订**：v1.4u（2026-11-24，P-154）**G5 三问裁决**：Q4 = A（复用既有 embedding 回退链 API→SBERT→TF-IDF 256d，降级显式 `retrieval_degraded`）；Q6 = A（本地关系词表扩到 17 类，外部 KG 只留 `KnowledgeSource` 接口）；Q7 = A（Paper 首批 500 条高置信度，全量 2,487 登记后续）。G5 实施批可开工；K4 全文仍被 Paper Phase 2 阻断。**106 计数不变**。依据：[P-154 决策](spec/arc-g5-decisions/DESIGN.md)。
>
> **修订**：v1.4v（2026-11-25，P-157）**总纲回填：G5 + G8b 收口**：P-155 交付 G5（`researchclaw/knowledge/` 8 模块 + Stage 20 矛盾门 + 计数同源），A5-1..A5-9、GQ-1..GQ-5 共 14 项全过，CHECKLIST **41/41**；P-156 交付 G8b（`plan/ledger.py`/`replan.py`/`decompose.py`/`search.py` + 存储版本化 + Stage 15/9 钩子），A8b-1..4 全过，CHECKLIST **33/33**。**G5 记为 14/14，G8b 记为 4/4**；进度 **86 / 106，开放 20**（G6 5、G7 15）。A5-2 首批 500 条、K4 仍被 Phase 2 阻断；Q15/Q16 仍 provisional。**106 计数不变**。依据：[P-155 实施](spec/arc-g5-implementation/IMPLEMENTATION.md)、[P-156 实施](spec/arc-plan-evolution/IMPLEMENTATION.md)、[本回填](spec/arc-roadmap-g8b/RESEARCH.md)。
>
> **修订**：v1.4w（2026-11-25，P-159）**总纲回填：G6 收口**：P-158 交付 G6（`model_policy.yaml` + `llm/model_policy.py` + `ModelPolicyConfig` + `LLMClient` 前置预算/本地检查 + `CostRecord.policy_version` + `budget_exhausted`），Q12 裁决 = 接受 P2 + 默认单层，A6-1..A6-5 全过，CHECKLIST **34/34**，17 passed、回归 431 passed。**G6 记为 5/5**；进度 **91 / 106，开放 15**（仅 G7）。默认 `model_policy.enabled=false`，默认单层，模型链与旧版一致；学习式 router 与跨 provider 比价未做。**106 计数不变**。依据：[P-158 实施](spec/arc-model-policy/IMPLEMENTATION.md)、[本回填](spec/arc-roadmap-g6/RESEARCH.md)。

> **修订**：v1.4y（2026-11-26，P-179）**总纲进度回填 + 已调研未实现登记**：G7 由 8/15 更新为 **13/15**（P-172 交付 A7-2/3/6/7，P-173 交付 A7-4；A7-5 机制演练通过、独立盲测 U-172-1 待做），进度 **104 / 106，开放 2**（仅 G7 的 A7-1、A7-5）；新增 §3.2 backlog（B-1..B-12），登记上下文治理 U-1/U-2、统一 LLM 入口、plan rebuild 边界、exp_plan schema、Stage 10 输出上限/重试拆分/失败分类、A7-1/A7-5、Stage 10-12 现场验收与 O-165-3/O-165-6。明确 P-175/P-177/P-178 为现场阻塞修复、**不计入 106 项**。**106 计数不变**。依据：[stage9 调研](spec/arc-stage9-fanout/RESEARCH.md)、[stage10 调研](spec/arc-stage10-codegen-truncation/RESEARCH.md)、[上下文治理调研](docs/research/context-governance-u1u2-20261125.md)。

---

## 0. 报告盘点

> **读法（2026-11-26 修订）**：本表是**来源盘点**，不是待办队列。R-02..R-05 的主内容已并入下方 106 条验收；当前状态看 §3.1，未来工作看 §3.2。报告本身不再单独"执行"。

| 编号 | 报告 | 状态 | 在总纲中的去向 |
|---|---|---|---|
| **R-01** | `code_wiki/11-gap-remediation-research.md`、`12-remediation-acceptance-checklist.md`、`13-remediation-engineering-spec.md`、`14-decision-record.md` | **已执行**（PR-1..PR-6，2026-10-29，CI 通过） | **基线**，G1 起跑线；不重复排期 |
| **R-02** | [academic-reasoning-base-fusion.md](academic-reasoning-base-fusion.md) | 设计稿；§8 M0–M5、§11 已被 R-03 部分取代。**A/B/C、E1–E5、T1–T4 词表已并入 G2（7/7 已交付）**；无独立残余 | 背景与三仓证据 → **G2 输入（已吸收）** |
| **R-03** | [arb-v2-decisions-research-design.md](arb-v2-decisions-research-design.md) | 设计稿；D1–D5 为裁定。**主内容已并入 G0a/G0b/G2/G3/G6（均已交付）**，M0–M5 由 G2 交付 | **G0a/G0b / G2 / G3 / G6 主来源（已吸收）** |
| **R-04** | [arc-knowledge-paper-textbook-integration.md](arc-knowledge-paper-textbook-integration.md) | 设计稿；K0–K5 为设计。**K0–K4 并入 G5（14/14 已交付），K5 并入 G3（17/17 已交付）**；残余以 §3.2 为准 | **G5 主来源，K5 → G3（已吸收）** |
| **R-05** | [clawsgo-cleanroom-arc-reinforcement.md](clawsgo-cleanroom-arc-reinforcement.md) | 设计稿；R0–R4 已并入 G-1/G1/G3/G4/G5/G6（**R1/R2/R4 有接线级残余**）；**R5–R9 登记为 §3.2 B-13..B-17** | **G-1 / G1 / G4 / G6 / G7 主来源；残余 → §3.2** |

**结论（2026-11-26 修订）**：R-02..R-05 已作为**设计来源**并入 106 项，不再作为独立待办队列；当前进度 **104/106**，开放 2 项均在 G7（A7-1 72h、A7-5 独立盲测）。**未来工作统一从 §3.2（B-1..B-33）取**，按 [优先级与依赖分析](docs/arc-backlog-priority-dependency-20261126.md) 的 W0–W3 执行；不存在"G9"。

### 0.1 优先级定义

| 级别 | 含义 | 判定规则 |
|---|---|---|
| **P0-急救** | 已在代码中证实"配置幻觉/死代码/缺字段"，不修就会产出不可信结果 | 单批次可完成、改动面 < 5 个文件 |
| **P0** | 不做就会让后续全部返工，或让"可信"不成立 | 属于状态真值、证据真值、流程准入 |
| **P1** | 不做则能力不完整，但不影响 P0 的正确性 | 属于工具边界、知识接入、成本治理 |
| **P2** | 规模化与深水区，可在 P0/P1 稳定后做 | 属于长时程、多并发、全文/推理增强 |

### 0.2 状态口径

- "已执行"= 代码合入且 CI 通过；"未执行"= 只有文档或只有部分脚手架。
- 本文的验收项一律写成 **断言**，默认包含一个**负向用例**（去掉判据必须失败）。

### 0.3 2026-11-06 重评估结论

根据 §11 所列专项调研，对原 G0–G7 做如下调整：

| # | 调整 | 理由 |
|---|---|---|
| **R1** | 新增 **G-1 可信性与安全急救**（P0-急救），排在 **G0a 之后、G0b 之前** | 已证实 4 个"看起来有、实际没有"的缺口：Stage 12 缺 `returncode`、stage 级 `max_retries` 无消费点、`ClaimVerifier` 是死代码、`retrieval_degraded` 不存在 |
| **R2** | 把 G0 拆成 **G0a 最小引导** + **G0b 完整治理** | 原来 6 道钩子会阻塞急救；G0a 只需 4 道适用钩子 + 1 条决策流 |
| **R3** | **G3 升级为 P0**（原 P0→P1） | 伪造执行护栏属"可信"范畴，不能等到 P1 |
| **R4** | **G6 降级为 P2**（原 P1） | 固定模型更利于复现；成本先用预算上限控制，不需要分层路由 |
| **R5** | 把三道失败护栏拆到 **G-1（伪造执行）→ G3（循环）→ G7（漂移）** | 按"能否机械判定"排序：退出码/哈希最硬，漂移需要 embedding 校准 |
| **R6** | 新增 **G8 研究规划**，并拆成 **G8a 计划基础（P1）** + **G8b 计划演进（P2）** | 规划缺口此前只有景观、无契约；计划对象本身是 P1 能力，重规划/懒惰分解才是 P2。设计见 [research-plan-design.md](docs/research-plan-design.md) |

**净效果**：阶段数 8 → 12，但关键路径反而缩短——`G0a → G-1 → G3` 即可让"不产出假结果"成立。

---

## 1. 全景与依赖

```mermaid
flowchart LR
  G0a[G0a 最小治理<br/>P0-急救] --> GM1[G-1 可信/安全急救<br/>P0-急救]
  GM1 --> G0b[G0b 完整治理<br/>P0]
  GM1 --> G1[G1 运行时可恢复<br/>P0]
  GM1 --> G2[G2 学术证据内核<br/>P0]
  G0b --> G1
  G0b --> G2
  G1 --> G3[G3 生产脊柱 + 护栏<br/>P0]
  G2 --> G3
  G3 --> G4[G4 工具与沙箱<br/>P1]
  G3 --> G5[G5 知识接入<br/>P1]
  G3 --> G7[G7 长时程/编排评测<br/>P2]
  G3 --> G8a[G8a 计划基础<br/>P1]
  G8a --> G8b[G8b 计划演进<br/>P2]
  G4 --> G7
  G5 --> G7
  G6[G6 模型分层<br/>P2] -.-> G7
```

**关键路径**：`G0a → G-1 → G2 → G3 → G7`。G1 与 G2 可并行；G6/G8b 不在关键路径上。

**最短"不产出假结果"路径**：`G0a → G-1 → G3`——跳过 G1/G2 的**完整**实现，最小契约 = **A0a-1..A0a-4 + H-1..H-8 + A1-1/A1-2/A1-5 + A2-1/A2-2**；未列入的 A1/A2 项在该路径下记 `N/A`，进入完整路线时转绿。

---

## 2. 全局不变量（跨阶段门禁）

任何阶段都不得破坏以下五条；违反即**回滚**，不进入下一阶段。

| # | 不变量 | 判据 |
|---|---|---|
| **I-1** | **单一真值**：`checkpoint.json` + `stage-XX/` 是权威；事件日志是投影 | 冲突时以 checkpoint 为准，并落 `consistency_warning` |
| **I-2** | **事件可重放**：同一 run 的事件链可逐条校验，断线可补拉 | `seq` 连续、`prev_sha256` 闭合 |
| **I-3** | **副作用幂等**：同一 `stage_id + inputs_digest` 只产生一次产物 | 重复执行计数 = 1 |
| **I-4** | **证据可复算**：任何主张引用的证据必须有 `source_id + locator + digest` | 断链在 Stage 20 阻断 |
| **I-5** | **模拟数据不冒充真值**：mock/demo/degraded 必须显式标记 | 论文与 UI 不得出现"已验证" |

---

## 3. 阶段总表

| 阶段 | 名称 | 优先级 | 依赖 | 主来源 | 出口（一句话） |
|---|---|---|---|---|---|
| **G0a** | 最小治理引导 | **P0-急救** | 无 | R-03 §4 | 4 道激活钩子生效，急救改动可追溯 |
| **G-1** | 可信性与安全急救 | **P0-急救** | G0a | 本次调研 | 不产出假结果；密钥不进子进程；路径不可逃逸 |
| **G0b** | 完整治理基座 | P0 | G-1 | R-03 §4 | 6 必需钩子 + 3 守卫 + CI 全绿（已完成） |
| **G1** | 运行时可恢复（事件 + 续跑） | P0 | G-1,G0b | R-05 R0/R1 | kill -9 后自动续跑，事件无缺口（已完成 12/12） |
| **G2** | 学术证据内核（ClaimRecord + AR） | P0 | G-1,G0b | R-03 §1–§3 | 8 条规则可机械判红，判定内核 3.11 可跑 |
| **G3** | 生产脊柱 + 证据血缘 + 循环护栏 | **P0**（升级） | G1,G2 | R-03 M4 + 本次 AN/FC | 一条 claim 端到端可追溯；循环可停 |
| **G4** | 工具注册表与沙箱边界 | P1 | G3 | R-05 R2 | 四类逃逸全拒，工具调用可审计 |
| **G5** | 知识接入 + Grounded QA | P1 | G2,G3 | R-04 K0–K5 + 本次 GQ | 真实数据可查，引用四字段齐全 |
| **G6** | 模型分层与预算治理 | **P2**（降级） | G3 | R-05 R3 + R-03 M3 | 路由确定性、超预算前置拒绝 |
| **G7** | 长时程 + 编排评测 + 漂移护栏 | P2 | G1,G3,G4,G5 | R-05 R1/R4 + 本次 FA/OB | 72h 收敛；编排能力可测 |
| **G8a** | 研究计划基础（ResearchPlan v1） | **P1**（新增） | G3 | 本次 RP | 计划可校验、可存储、可追溯 |
| **G8b** | 计划演进（重规划/懒惰分解/局部搜索） | P2 | G8a | 本次 RP | 计划可版本化、可重放 |

> 验收总数：**G0a 4 + G-1 8 + G0b 6 + G1 12 + G2 7 + G3 17 + G4 10 + G5 14 + G6 5 + G7 15 + G8a 4 + G8b 4 = 106 条**。

---

### 3.1 当前进度（2026-11-26，v1.4y）

| 阶段 | 优先级 | 验收 | 已完成 | 状态 |
|---|---|---|---|---|
| G0a | P0-急救 | 4 | 4 | 已完成 |
| G-1 | P0-急救 | 8 | 8 | 已完成 |
| G0b | P0 | 6 | 6 | 已完成 |
| G1 | P0 | 12 | 12 | 已完成 |
| G2 | P0 | 7 | 7 | 已完成 |
| G3 | P0 | 17 | 17 | 已完成 |
| G4 | P1 | 10 | 10 | 已完成（P-106；1 项 Linux CI 待确认） |
| G5 | P1 | 14 | 14 | 已完成（P-155） |
| G6 | P2 | 5 | 5 | 已完成（P-158） |
| G7 | P2 | 15 | 13 | 进行中（P-160/162/167 八项 + P-172/173 交付 A7-2/3/4/6/7；A7-5 机制演练通过、独立盲测待做；A7-1 72h 待现场） |
| G8a | P1 | 4 | 4 | 已完成（P-152） |
| G8b | P2 | 4 | 4 | 已完成（P-156） |
| **合计** | | **106** | **104** | **开放 2** |

- 口径：只统计 G0a..G8b 的 106 项；P-107..P-151 的 CI/CD 治理、heavy 退场、动作账本、pipeline 复用与等价性不计入；P-152 计入 G8a，P-155 计入 G5，P-156 计入 G8b，P-158 计入 G6；P-160（soak 工具链）/P-162（编排评测 dry-run）/P-167（漂移护栏）计入 G7 的 FA-1..3 + OB-1..5 共 8 项；P-172（并发/双平面/准入/ops）计入 A7-2/3/6/7，P-173（registry 双副本 + A7-4 轮转回放）计入 A7-4。
- P0 阶段（G0a/G-1/G0b/G1/G2/G3）与 G4、G5、G6、G8a、G8b 已收口；剩余 2 项均在 G7（P2）：A7-1（72h field run，B 站基线已过 Stage 9）、A7-5（Runbook 机制演练已过，独立新人盲测未做，U-172-1）。
- **非 G7 的现场阻塞修复**：P-175（HITL 上下文压缩）、P-177（Stage 9 fanout/抽取/幂等）、P-178（Stage 10 截断容错与出口门）不计入 106 项，但为 A7-1 现场 run 的前置；Stage 10-12 复跑结果待验收（见 §3.2 B-11）。

### 3.2 已调研未实现事项（backlog，2026-11-26）

> 只登记「已有调研/设计结论、但尚未落地」的条目；承接时另开 P 批次并回填状态。G7 复审观察项仍以 [docs/observations-registry.md](docs/observations-registry.md) 为单一真值。
>
> **优先级与依赖分析（2026-11-26）**：全量清点与波次见 [arc-backlog-priority-dependency-20261126.md](docs/arc-backlog-priority-dependency-20261126.md)。R5–R9 登记为 **B-13..B-17**，P-014/P-015/P-140/P-171 的残余登记为 **B-18..B-27**（已回填行；触发与依赖设计见该文档，状态以本表为准）。

| ID | 事项 | 证据 | 状态 | 触发条件 / 下一步 |
|---|---|---|---|---|
| B-1 | token 级上下文预算（U-1）：字符预算改为「provider 计数 → 本地 tokenizer → 校准估算」降级链 | [context-governance-u1u2-20261125.md](docs/research/context-governance-u1u2-20261125.md) §2.1 | open | 出现 ≥1 次输入超窗 4xx，或需要精确成本预估 |
| B-2 | 管线 23 stage 的 prompt 压缩（U-2）：`_build_context_preamble` 仍按字段硬截断 | 同上 §2.2 | open | 出现截断导致的质量事故 |
| B-3 | 统一 LLM 入口：全仓约 30 处 `llm.chat()` 直连；HITL workshops（paper/baseline）不受 ContextManager 约束。P-175 的 P3-2「web dialog 绕过压缩」已证伪（该路径无 LLM 调用） | 同上 §1 F-9/F-10/F-11 | open | 需要跨入口一致预算时 |
| B-4 | `plan rebuild` 与人工编辑边界（U-177-3）：重建会丢弃非派生的人工节点 | [arc-stage9-fanout/RESEARCH.md §7](spec/arc-stage9-fanout/RESEARCH.md) | open | 首次出现人工改图后需重建 |
| B-5 | `exp_plan` 最小 schema（U-177-4）：当前为「缺键→一次重生成 + 回退」，未在生成侧强制非空 | 同上 | open | 出现第二次契约漂移 |
| B-6 | 服务端实际输出上限（U-178-1）：B 站模型 `max_output_tokens` 未取证；P-178 仅按 `finish_reason` 重试 | [arc-stage10-codegen-truncation/RESEARCH.md §6](spec/arc-stage10-codegen-truncation/RESEARCH.md) | open | 下次连 B 站时查询 `/v1/models` 或服务文档 |
| B-7 | 重试 vs 拆分（U-178-2）：未做「逐文件 vs single-shot」的 token 峰值 A/B；P-178 只恢复逐文件路径 | 同上 | open | 需要优化 Stage 10 时长/成本时 |
| B-8 | **Stage 10 出口门失败仍会被 supervisor 重试**：`generated entrypoint is not runnable` 不在 `CONFIG_HINTS`，会归为 75 而非 65 | [exit_codes.py](researchclaw/runtime/exit_codes.py)、[P-178 实施](spec/arc-stage10-codegen-truncation/IMPLEMENTATION.md) | open | 下一次 Stage 10 失败时观察是否 5 连重启 |
| B-9 | A7-1：72h field run（wall≥259200、restarts≥3、verify 收敛） | §4 G7 / [field decision](docs/arc-g7-field-run-decision-20261125.md) | open | B 站基线跑通 Stage 10-12 后启动 soak |
| B-10 | A7-5 独立新人盲测（U-172-1）与裸 `run` 准入（U-172-2） | [arc-g7-concurrency-dual-plane/CHECKLIST.md](spec/arc-g7-concurrency-dual-plane/CHECKLIST.md) | open | 有第二位操作者时 |
| B-11 | Stage 10-12 现场复跑验收：P-178 已部署，blueprint 8192→32768 重试成功，Stage 10 仍在生成/校验中 | [验收登记](docs/arc-b11-acceptance-20261215.md) | done | 2026-12-15 三段取证完成：Stage 10 当前代码读数取自 `g7-baseline-p343`（6 gates / 3746.2 s / 47.88M tokens / `truncated_true=0`）；Stage 11（58.4 s / 16343 tokens）与 Stage 12（8.111 s / 144 值）取自 `g7-baseline-p346`。偏差 D-1..D-4 随验收登记：p346 的 Stage 10 产物代码身份 `0.5.0+790cf6e8` 不可在当前 HEAD 复现（当前 `ae30a689`，回退 rounds=3 亦为 `64cc3057`）、manifest 曾被人工改写、`code_version` 守卫只覆盖两个文件、Stage 10 通过依赖部署机 `PROBE_REPAIR_ROUNDS=5` |
| B-12 | O-165-3（wall/depth 未固化回归）与 O-165-6（`validate_target` 边界） | [docs/observations-registry.md](docs/observations-registry.md) | open | 下次 G7 观测批 |
| B-13 | **Kernel 执行面（R5）**：Stage 12 单 Python kernel 试点；对象句柄、generation/seed/inputs_digest；kernel 状态不入 checkpoint | `clawsgo-cleanroom-arc-reinforcement.md`（本地草稿）§12.1；[分析](docs/arc-backlog-priority-dependency-20261126.md) §2 | open | W3/P2：A7-1 完成后；前置 R1-R（I-3/parts）与 R2-R（profile 绑定） |
| B-14 | **Skill 契约（R6）**：信任分层（bundled/user）、`ATTRIBUTION` 归属账本、按需加载验证；`formal` 契约方向先裁决 | 同上 §12.1；[skills/schema.py](researchclaw/skills/schema.py) | open | W1/P1：先裁决 `formal`（激活校验 or 删常量）；P-171 可先行落目录 |
| B-15 | **只读 transcript reviewer（R7）**：读事件流+claims+plan，输出 unsupported/fabrication/deviation；只读、默认关 | 同上 §12.1 | open | W1/P1：R0 已交付；`review.transcript.enabled=false`；单 run 成本上限显式 |
| B-16 | **`.arcrun` 外层研究包（R8）**：manifest+分支/文件版本+哈希+验证记录+只读打开/fork；引用三套既有 manifest，不复制字段 | 同上 §12.1 | open | W3/P2：A7-1 完成后；前置 R1-R 稳定 |
| B-17 | **unattended 审批 + fail-closed 可见（R9）**：默认拒绝、TTL、沙箱不可用显式失败；复用 85/PAUSED | 同上 §12.1 | open | W2–W3/P2：默认关；B-8 先修；A7-1 后开启 |
| B-18 | **P-014 R-1 回退留痕最小修复**：checkpoint 回滚、`to_stage` 透传、`revision_log.json`、触发→目标映射 | [P-014 IMPLEMENTATION](spec/arc-belief-revision-propagation/IMPLEMENTATION.md) §4 | open | P2：首次真实 PIVOT / Stage 20 拒绝；复用 G8b replan 版本语义 |
| B-19 | **P-014 R-2 标准回退**：评审响应表、Stage 20 拒绝回退、影响集声明 | 同上 §4 | open | P3：B-18 落地且有真实案例；不引入引擎 |
| B-20 | **P-015 R-3a 依赖闭包**：`dependencies.yaml` + `artifact_manifest.json` + `impact_plan.json`（保守过近似+人工确认） | [P-015 IMPLEMENTATION](spec/arc-r3-engine-impact/IMPLEMENTATION.md) §4 | open | P3：B-4 不足以覆盖真实重跑影响时；不引入引擎 |
| B-21 | **P-015 R-3b 补偿注册表**：`compensation_registry` + pivot 标记；仅本地，外部副作用人工补偿 | 同上 §4 | open | P3：出现外部副作用补偿需求；R-3c 不占号 |
| B-22 | **P-171 S1 形式化技能骨架**：`lean4-formal-verification/SKILL.md`；状态映射/预算/停止/失败分类；不装 Lean | [auto-prover 决策](docs/auto-prover-phased-integration-decision-20261125.md) §4 | open | P2：B-14 契约方向确定后；无运行时依赖 |
| B-23 | **P-171 S2 Lean LSP 桥（仅契约）**：`lean-lsp-mcp` 可选接入契约，不打包、不默认注册 | 同上 §4 | open | P3：Lean 环境 + Q10 MCP 版本裁决 |
| B-24 | **P-171 S3 自动证明回路**：预算/停止/失败分类；与 Stage 20/23 双平面联动；复用 `StageStatus` | 同上 §4 | open | P3：B-22+B-23 完成；超预算必须显式停止 |
| B-25 | **P-140 P1-5 科学连接器**：UniProt/PDB/ChEMBL/PubMed/arXiv；逐个补 schema/scope/risk/approval | [P-140 RESEARCH](spec/arc-science-workbench-reuse/RESEARCH.md) §4 | open | P2：按需逐个接；只扩展 `tools/registry.yaml` |
| B-26 | **P-140 P1-6 产物时间线**：dashboard 只读时间线，按 artifact 版本回链代码/数据/引用/审批 | 同上 §4 | open | P3：G3 artifact node 已交付；与 B-16 共享数据，不复制哈希 |
| B-27 | **P-140 P2-8 算力编排**：本机/集群/GPU 适配、预算与排队 | 同上 §4 | open | P3：出现多主机/GPU 排队需求；与 R5 解耦 |
| B-28 | **Stage 10 repair/review-fix 截断与部分覆盖**（P-190 已修）：合并而非替换、截断重试 32768、AST 过滤 | [spec/arc-stage10-repair-merge/](../spec/arc-stage10-repair-merge/) + [B-11 验收登记](docs/arc-b11-acceptance-20261215.md) | done | 2026-12-15 随 B-11 终验通过：当前代码（p343）`truncated_true=0`，部分覆盖由 `late_write_rejected` 6 次 + `repair_rolled_back` 2 次拦截；历史产物（p346）`ablation_repair` 截断 1 条，但 `main.py` 7978→1954 B 覆盖被 `late_write_guard` 拒绝（`records_with_rejected=0`）。残留：默认 `PROBE_REPAIR_ROUNDS=3` 下是否复现未验证，转 B-41 |
| B-29 | **Stage 10 入口契约与专用 main.py 生成**（P-191）：禁止把首个文件提升为 main.py；缺失/不合契约时专用生成（32768、2 次、截断重试）；repair 拒绝不合契约的 main.py | [spec/arc-stage10-entrypoint-contract/](../spec/arc-stage10-entrypoint-contract/) | in-progress | W0：本地 73 passed；B 站 Stage 10-12 复跑待验收 |
| B-30 | **Stage 10 入口生成预算与兜底**（P-192）：截断预算 32768→65536；提示 ≤150 行且禁止重写；模型失败时按 `main/run/train` 生成薄驱动（取不到值打印 `nan`）；repair 连续 2 次不可用即止损 | [spec/arc-stage10-entrypoint-budget/](../spec/arc-stage10-entrypoint-budget/) | in-progress | W0：本地 35/80/3 passed；B 站 Stage 10-12 复跑待验收 |
| B-31 | **长跑进度回传与停滞检测**：心跳 details + `STALLED` + 日志级别/缓冲（M1/P0）；phase 事件 + 合成视图（M2/P1）；phase 可恢复点 + stall 告警（M3/P2）。复审 D-1..D-4/O-1..O-4 已核实并修正，新增 N-1..N-3；拆 **B-31a（日志可见性）/ B-31b（心跳+STALLED）** | [调研](../docs/arc-longrun-progress-observability-20261126.md) §9 + [复审](../docs/arc-longrun-progress-review-20261126.md) §6 + [B-31a spec](../spec/arc-runtime-log-visibility/) | in-progress | W0/P0：**B-31a 由 P-195 落地**（`run --log-level/--log-file`、`basicConfig(force=True)`、行缓冲、阶段横幅入日志；本地 13 + 88 passed）；**B-31b 由 P-215 落地**（`ProgressKeeper` 30s 心跳、`last_step` 投影、`RunStatus.STALLED` + `silence_sec`、dashboard/projects 透传；本地 13 + 181 + 68 + 316 passed）；supervisor 的 stall 告警/自动重启仍属 M3（默认 `max_wall_seconds=1800` 须先改） |

| B-32 | **Stage 10 蓝图 YAML 失效与单发回退退化**（本调研）：预处理漏判「行尾冒号」→ 蓝图解析失败 → 顺序生成被跳过 → 单发只产出配置类 + 配置校验入口；无蓝图↔产物/指标/数据源结构门。**M1 由 P-194、M2 由 P-197 落地**：M1 折叠行尾冒号列表项 / 一次窄提示 YAML 重试 / 回退写 `codegen_decision.json`；M2 四项门（文件集合、指标一致、数据源 WARN、非 Config 计算）在 Stage 10 出口判失败并写 `codegen_evidence.json` | [调研](../docs/arc-stage10-blueprint-fallback-20261126.md) + [spec](../spec/arc-stage10-blueprint-yaml-robust/) | in-progress | **W0/P0**：B-11 的前置——不修则 A7-1 soak 跑的是退化产物；M1+M2 已落地（本地 17/12/121/302 passed），B 站重跑待验 |
| B-33 | **Stage 10 内部断点（intra-stage checkpoint）**：L0 修 `--resume` 语义（`in_progress_stage`，含事件重建回填）；L1 步骤账本 `stage-10/steps.jsonl`（复合键 `(step_id, variant)` + 摘要）；L2 内容寻址复用；L3 LLM 响应缓存（默认关）。**M1 含 N-1**：蓝图 Phase 1 后立即落盘。**范围裁决**：`steps.jsonl` 先在 Stage 10 试点，不推广 Stage 12/14 | [调研](../docs/arc-stage10-intra-stage-checkpoint-20261126.md) §10 + [复审](../docs/arc-stage10-checkpoint-review-20261126.md) §6 + [spec](../spec/arc-stage10-intra-stage-checkpoint/) | in-progress | **W0/P0**：M1（L0 + N-1 + L1）由 P-193 落地并经复审修复（D-1..D-5 全闭合），本地 55/63/72 passed；**L1 扩展由 P-215 落地**（成功模块 `generate_file(done)`、入口/硬校验/对齐/单发进度行；空 outputs 不可复用）；L2/L3 留 M2/M3；B 站部署待验证 |

| B-34 | **Stage 10 模块级截断提取兜底与证据门误报收口**：M1-a 把 `_close_unterminated_fence` 补进 `_extract_single_file_code`（P-178 只补了单发路径两个提取器）；M1-b 32768 后仍截断/提取为空 → 记 `steps.jsonl` 并**显式失败**，不再 `continue` 静默跳过；M2（可选）模块 prompt 只注入依赖子集的蓝图节点；**并入 P-204 复审的 F-1..F-6**（数据源注释假阴性、`*Config` 后缀一刀切、指标名括号截断、`bool` 叶子丢失、合成数据注释假阳性、`code_version` 静默回落）。**不做**提高生成预算 | [postmortem §F-7b](docs/arc-b-site-stage10-postmortem-20261126.md) + [P-204 复审](docs/arc-p203-postmortem-review-20261126.md) §4 + [spec](spec/arc-stage10-module-extraction-fallback/) | in-progress | **W0/P1**：M1-a/M1-b + F-1..F-6 由 P-207 落地；**M4（思考预算分档 + 文件预算 + 符号契约）由 P-210 落地**；**M5（符号契约前移到模块边界 + 一次定向修复）由 P-219 落地**——运行 I/J 均以出口门 61–68 min 后才报 13 个缺失符号，现改为模块边界分钟级判定；**M6（生成侧统一采用蓝图指标名）由 P-221 落地**（运行 J 的 `metric_mismatch`）；M2（prompt 瘦身）与 C++/A' 未做 |
| B-35 | **Stage 10 生成链的外部工具与技能接入**：蓝图规划、实验对齐、方法设计三步目前**无 skill / 无 MCP / 无 tool-calling 循环**，只有静态文本注入。三个已核缺口：① 唯一外部检索（GitHub code search）在 B 站无 token，运行 F 返回 `0 repos`（401×4）；② 内置 skills 标注 `applicable-stages: "10"`，但 overlay 只接在旧单发路径（`_code_generation.py` L1195），CodeAgent 构造与 `_phase1_blueprint` 均未接；③ `mcp/` 是 ARC 作为服务器对外暴露工具，`mcp/client.py` 未被管线调用，`LLMClient.chat` 无 `tools=`。**本批只登记**，分级处置：P0 配 `GITHUB_TOKEN`；P1 skills 接入 CodeAgent + 对齐门加 AST 符号表等确定性证据；P2 文献/知识摘要注入蓝图；P3 tool-calling 循环 | [postmortem §F-7b.11](docs/arc-b-site-stage10-postmortem-20261126.md) + [spec](spec/arc-stage10-tooling-and-skills/) | open | **W1/P2**：非当前硬阻塞（B-34 的生成/判定链已可失败得干净），但「仅靠模型自身推理」是质量上限；每级都须带可测量验收（检索命中数 / skill 命中率 / 判词纠正次数）。**2026-12-09 工具调用复核（P0 证据更新）**：p343 实测 code search 3 API calls / 0 repos / `code_search_skipped_no_token`，G-1 仍未满足；`mcp/inbound.connect_external_servers` 全仓无调用者、`research_tools.run_tool_loop` **当时**无管线入口（**R-2 订正：已由 P-313 接线**——`_code_generation.py` L3171-3202 调用 `collect_research_evidence`；另「无 token → 0 repos」亦须限定为 **code** 搜索，repo 搜索无 token 可用，见 [findings §8](../spec/arc-identifiability-preflight-findings/RESEARCH.md)）。**P1 部分落地（P-358）**：Stage 10 原为**唯一无 overlay 的阶段**，现已接通单文件 prompt——`stage10_skills_overlay`（默认开）+ 1200 字上限 + 空 overlay 逐字节零回归；新增 8 例、Stage 10 全套 189 passed、配置/执行器 219 passed；**蓝图 prompt 注入由 P-359 关闭**（`_phase1_blueprint` 经同一拼接函数注入，静态守卫防回退；刻意不改蓝图缓存键 ⇒ 技能在新 run 生效、resume 沿用旧蓝图但 Phase 2 仍带 overlay），**MCP 出站接线仍未做**（O-4），技能提升质量的效果验证待 B 站现场读数（O-3） |、`MCPIntegrationConfig` 默认 `server_enabled=False` 且配置无 `mcp:` 段，MCP/工具循环均为“已实现未接线”；B 站 venv 已装 `mcp 2.3.0` 但未使用。新增 7 个决策锚点 D-TOOL-1..7（端点 probe / token / 阶段放置 / 最小权限 / 有界循环 / 防 tool poisoning / 审计），映射到既有 P0-P3；**本批仍只登记，不在 Stage 10 用工具替代 M1/M2/M3**。详见 [spec §6](spec/arc-stage10-tooling-and-skills/RESEARCH.md#6-2026-12-09-工具调用复核b-35-追加登记)。**2026-12-15（B-42 / P-349）**：本项由「只登记」升级为「**强制调用**」——D-TOOL-1/2/4/5/6/7 升为强制前置，**D-TOOL-3 修订**为「工具不得替代确定性判据，但必须进入证据链」；实施与验收并入 [B-42](spec/arc-identifiability-gates-and-forced-tooling/RESEARCH.md) |
| B-36 | **Stage 10 repair 层的可用性与错误闭环**：运行 H 在五模块全部生成后，卡在 `data.py` 的「代码校验 1 error + repair 连续返回非法 Python」。已核事实：① repair 只发 2 次就 abort，却写「after 5 repair attempts」（计数口径矛盾）；② 2 次响应均不可解析（`_extract_valid_repair_files` 拒绝原因不回传）；③ 校验器只给 `1 error(s)`，错误码/行号/片段是否进入 repair prompt 待取证。分级：P0 落 `repair_trace`（错误+prompt+响应+拒绝原因），P1 结构化错误闭环与被拒原因回传，P2 计数/止损统一并至少换一次策略，P3 fixture 回归 | [postmortem §2.5/§2.6](docs/arc-b-site-stage10-postmortem-20261126.md) + [spec](spec/arc-stage10-repair-quality/) | in-progress | **W0/P1**：当前 Stage 10 的第一阻塞点（生成/提取已通）；**P0 取证由 P-213 落地**（`repair_trace.jsonl` 六类事件、摘要 only、行为不变；本地 8 + 195 passed）；**P0 现场验证由 P-214 完成**（运行 I：7 行 trace 回答三问——错误进 prompt 但拒绝原因未回传、per-file repair 无预算升级致 truncated、计数三口径不同源）；运行 I attempt 1 被符号契约门以 `blueprint_symbols_missing` 显式拦下（`data.py` 1 422 B 薄壳）；**计数/decision 一致性由 P-216 修复**（BLOCKED 报告写实际 repair 次数、失败态不写 `proceed`）；**P1 优化方案由 P-223 立项**（[spec](spec/arc-stage10-repair-guardrails/)）：D-1 重复拒收止损、D-2 修复前后 digest/行数与 kept、D-3 沙箱执行级验收、D-4 拒因回传、D-5 diff 兜底、D-6 测试级验收（禁改测试）、D-7 6 场景 fixture 基准；分级 P0（D-1/D-2/D-7）、P1（D-3/D-4）、P2（D-5/D-6），零代码 |
| B-37 | **多模型 / 多工作站 Agent 编排**：能否用多 LLM API（A/B/C 三站异构端点）或 ACP 调其他工作站 agent CLI（Claude Code / Codex / Gemini CLI）加速科研推理。已核事实：① 框架已有 `reviewer_model`（独立判审）、`debate`（深度）、`tournament`（广度）、`ACPClient`（acpx 持久会话）、`cli_agent`（claude_code/codex 子进程），但 **debate/tournament 是顺序循环**，全仓唯一业务级并行只在 PRM 多票 judge；② 运行 I 的失败形态是单次 repair 响应被截断（3 003/3 108 字符，`truncated=true` → 2 次 abort），**并发不解决该问题**；③ ARC 具备三层可验证判据（`validate_code` → 沙箱 exec → 符号契约/证据门），这是「扇出+筛选」优于纯 LLM-as-judge 的稀缺条件；④ 心跳/步骤账本/trace 均为单分支语义，并行前须先加 `branch_id`。分级：P0 Stage 10 模块级 best-of-2（默认关）、P1 跨站路由（机械→A/C、核心→B）、P2 CLI/ACP 子会话分支、P3 debate/tournament 并行化；**不做**全局 MoA 与无判据 N 倍采样 | [调研主文档](docs/arc-multi-agent-orchestration-20261127.md) + [spec](spec/arc-multi-agent-orchestration/) | open | **W1/P2**：非当前硬阻塞（P0 依赖分支可观测这一前置），但决定「单端点收益见顶后」的加速上限；外部依据 ACP v2 Preview（2026-11-20，subagents/background/replay）、AI Scientist-v2、AI co-scientist、AgentRxiv、debate 失败模式、RouteLLM/AgentRouter 成本路由；每级均须带可测量验收（通过率 / wall-clock / 成本上限） |
| B-38 | **Stage 10 写盘前契约预检与修复事务化**：M1 统一 `validate_stage10_candidate`（语法/导入/调用点/入口 guard/精确 `METRIC_DEF`/声明文件/符号契约/compute 标记），候选写盘前与每轮修复后各跑一次，问题一次性回灌；M2 metric 契约上游策略（真实 metric 或明确 `primary_metric` 为规范 key，入口名称必须可解析）；M3 修复事务化（重跑全套 preflight、记录 issue 集合与 digest、无进展提前逃逸）。**不做**单个巨型门禁、LLM-as-judge 硬门禁、改变 evidence 失败语义 | [调研](../docs/arc-stage10-contract-preflight-20261208.md) + [spec](../spec/arc-stage10-contract-preflight/) | done | **W0/P0**：**四个里程碑全部实施完成**——M1 = P-330（`validate_stage10_candidate` 14 码 + 写盘前增量拦截）、M2 = P-332（metric 契约上游 A：config 校验 / Stage 9 gap / derive 抛错 / Stage 10 plan metric 优先 / 蓝图盖章 / `metric_source.json`）、M3 = P-334（轮级快照 + 每轮全量 preflight + 整轮接受/回滚 + issue digest 含 detail + 连续 2 轮相同即逃逸 + probe 只记 digest）、M4 = P-337（`replay_metrics` + preflight gate + G-1..G-5 + timing/baseline）；P-338 为现场热修（`exp_dir` 提前绑定 + 静态守卫）。**2026-12-15 复验**：`test_p330 + test_p332 + test_p337` 53 passed、`test_p334` 8 passed；「不做」项（单个巨型门禁 / LLM-as-judge 硬门禁 / 改变 evidence 失败语义）保持不变p323→p327 的失败点迁移证明后验门禁仍在漏；P-328（#153）已合并、只封住 `METRIC_DEF` 名称一致性，不可解析/声明文件/符号/compute 仍可能漏到 evidence。**M1 由 P-330 落地**：新增 `validate_stage10_candidate`（14 个稳定码）+ 写盘前增量拦截 + 修复后复检 `preflight.json`/trace；14 新测试、Stage 10 相关 268 passed；evidence 失败语义不变。**M2 由 P-331 立项**：[调研](../docs/arc-stage10-metric-contract-upstream-20261208.md) + [spec](../spec/arc-stage10-metric-contract-upstream/)，确认占位符逐跳链条并完成逐方案外部支持审计；**Q-1 已裁决 A（严格）**，M2 按 A 实施（真实 metric、缺失 fail-fast/PAUSED，B/C 不纳入）；**M3 由 P-333 立项**：[调研](../docs/arc-stage10-repair-transaction-20261208.md) + [spec](../spec/arc-stage10-repair-transaction/)，确认修复循环分裂与已有局部止损，建议 B（轮级快照 + 每轮全量 preflight + 整轮回滚 + issue digest + 无进展逃逸）；**Q-1..Q-3 已裁决：整轮回滚 / probe 只记录 digest / digest 含 detail**，待实施；**M4 由 P-335 立项**：[调研](../docs/arc-stage10-repair-replay-20261208.md) + [spec](../spec/arc-stage10-repair-replay/)，聚焦修复回放与效能评估，建议 B（脱敏 corpus + 状态级回放 + 拦截/回滚/逃逸/节省时长指标）；**Q-1..Q-3 由 P-336 裁决**（[补充调研 §7](../docs/arc-stage10-repair-replay-20261208.md#L146)）：corpus 入仓（复用 `tools/gate_replay/corpus/`，纯文本/脱敏/小体量）/ 三时钟计量（replay 实测、avoided 反事实、CI 计费）/ 复用现有 `researchclaw replay` CLI；验收：p323/p327 坏候选可离线拦截、无新增误报、preflight 拦截率可统计。**M4 由 P-337 实施**：新增 `researchclaw/replay_metrics.py`，`replay` 增加 preflight gate / G-1..G-5 / timing / baseline，CLI 仅扩 flag；15 新测试；Stage 10 运行时/evidence 不变。**P-338 现场热修**：B 站 `g7-baseline-p337` 在 per-file 修复事务触发 `UnboundLocalError: exp_dir`；已将 `exp_dir` 提前绑定并加静态守卫 |
| B-39 | **Stage 10 模型输出质量阻塞**：B 站 `g7-baseline-p338` 在 P-338 后仍失败；现场 `truncated` 18、`Syntax error` 4、`Hard validation` 10、`Repair rejected` 7；失败分类 F-1 截断 / F-2 语法结构 / F-3 跨模块契约漂移 / F-4 入口契约。现有 M1/M3 只发现与止损。方案 A 契约优先生成（符号/签名/导入白名单/入口模板）/ B A+失败文件 best-of-N 机械筛选（推荐，N=2）/ C 语法约束解码（端点不支持，后续）/ D 换模型（非目标）。**不做**端点改造、LLM-as-judge 选择、语义质量承诺 | [调研](../docs/arc-stage10-model-output-quality-20261208.md) + [spec](../spec/arc-stage10-model-output-quality/) | in-progress | **W1/P1**：P-338 已消除事务崩溃，当前硬阻塞转为生成质量。**P-340 已实施 M1/M2/M3**：契约块注入逐文件 prompt；`stage10_repair_best_of`（默认 2）只对失败文件用机械判据再采样；入口首次拒绝后先试 `synthesize_entrypoint`；12 新测试、相关 170 passed、全量 5033 passed（6 既有环境失败）；evidence/M1/M3 语义不变。**P-341 取证复盘**：B 站 `g7-baseline-p340` 仍 `hard_contract`（6359.3 s / 26 attempts）；主因是 exec-fix 全文件兜底合并无守卫，把 12:03 合格的 `main.py`（`adcc…`）覆盖为与 `config.py` 逐字节相同的版本（`78e5…`），且无 last-good 可恢复；次要为 M3 白名单匹配不到 `train_model`、指标名缺机械规范名、M2 采样未覆盖入口路径；[调研](../spec/arc-stage10-last-good-entrypoint/RESEARCH.md)，建议 A 统一写入守卫 + 快照 / B（推荐）A+入口白名单与 last-good 复用+规范名+入口 N=2。**P-342 设计（方案 B）**：`contract_delta_problems` 统一三类回归判据，CodeAgent 两个无守卫合并点改为逐文件守卫；`entrypoint_checkpoint` 快照 + 终局恢复一次；入口采样复用 `stage10_repair_best_of`；指标名改精确字面量注入；probe repair 用超集判据并在 probe 后重算 alignment；[DESIGN](../spec/arc-stage10-last-good-entrypoint/DESIGN.md) 已通过 Step 4 独立 pass（17 项机械复核全 PASS + 4 项 P3 语义修正）；[IMPLEMENTATION](../spec/arc-stage10-last-good-entrypoint/IMPLEMENTATION.md) v1.1 已通过 Step 6（含 DR-1..DR-3 订正：调用上限 5、alignment 只跑 hard_checks、移除虚构 helper）；**P-342 已实施并验收（done）**：`contract_delta_problems` + `entrypoint_checkpoint` + CodeAgent 三合并点守卫 + 入口采样/终局恢复/alignment 重算；10 步 spec 全闭环（Step 4/6/8 独立 pass + TDD 红→绿 + ADD 审计 14 项 P2×5/P3×9 全闭环，DR-1..DR-7）；定向 18 passed、P-3xx 276 passed、全量 5050 passed/7 项既有失败（soak 经 HEAD 复现）；验收通过（56/58，待办 C-2 Py3.12/C-4 B 站部署）。M0 端点 probe 与 M4 工具增强仍待 B-35 |
| B-40 | **跨 run 经验记忆**：ARC 已有 Stage 10 失败经验写入与 prompt 注入，但没有 Hermes / OpenClaw 式持久记忆——无统一 durable store、无项目/主题隔离、无检索/衰减、无“修复是否有效”验证；`researchclaw/memory/`（store/decay/embeddings/retriever + 三类记忆）完整实现却零消费者，`export_to_memory` 无调用者；经验→技能（MetaClaw）默认关闭且 B 站无 `~/.metaclaw`。已核风险：p343 lessons 混入 2026-12-04 旧错误与 p342 记录（跨主题/跨版本负迁移）、kill 丢收尾总结、overlay 标题误写 “Prior Runs”。分级：A 最小（按 topic 过滤 + 条数上限 + 修标题）；B 推荐（A + 接通 `memory/` + 行动前召回 + 失败即写/收尾汇总）；C 后续（效果验证 + 技能蒸馏，需同类失败 ≥3）。**不做**模型微调、新向量库依赖、跨项目共享原始失败文本；记忆不作门禁判据 | [spec](spec/arc-cross-run-memory/)（RESEARCH v0.1 + DESIGN/IMPLEMENTATION v1.0 verified + CHECKLIST v1.1 accepted） | in-progress | **W2/P2**：非当前硬阻塞，但决定“同类失败是否重复交学费”；用户建议编号 B-36 已被「Stage 10 repair 可用性」占用，按登记顺序顺延为 B-40。决策锚点 M-1..M-7（记忆键 / durable store / 写入时机 / 行动前召回 / 效果验证 / 技能蒸馏 / 隔离脱敏），每项须带可测量验收。**P-347 立项（零代码）**：拆四单元——U-1 结构化召回（project + topic + stage + error_sig，双硬过滤，保留 gate/files/symbol）、U-2 Stage 10 重入快照与显式恢复（`stage-10_vN` + `--restore-snapshot`）、U-3 成功指纹（仅元数据、不含代码）、U-4 收尾兜底（`flush_run_lessons` + `atexit`，SIGKILL 不承诺）；CHECKLIST v1.1 accepted（U-1..U-4 四单元落地；Step 10 独立验收审计通过：41 断言 34 PASS/7 DEV，P1+P2 修复并补回归；P-347 34 例全过、全量 5119 passed；**C-2 于 2026-12-12 在 B 站 Linux 验证通过：快照/恢复、4 进程索引锁、成功索引根三项 probe PASS**，67/67 全绿）；待 B 站 Stage 11 续跑验证 |
| B-41 | **Stage 10 部署偏离与代码身份守卫盲区**：① C 站 `arc-p348-src` 的 `PROBE_REPAIR_ROUNDS=5`（仓库默认 3）+ thinking 4096 + pylint 4.1.5 为部署机偏离，未入库；② `code_version` digest 只覆盖 `code_agent.py` + `stage_impls/_code_generation.py`，P-343 解析器（`codegen_evidence.py`）与 P-348 Stage 12 接线（`metric_contract.py` 等）不参与，**manifest 匹配 ≠ 产物由当前代码生成**；③ manifest 曾被人工改写以绕过 resume 校验（`deploy_manifest.bak-attempt3-pre.json` 为证） | [B-11 验收登记 §3–§4](docs/arc-b11-acceptance-20261215.md) | open | 触发：下一次 Stage 10 重跑或 A7-1 启动前。处置分三项：rounds=5 固化入库（需 spec + 测试）或明确接受默认 3 的失败风险；digest 是否纳入 `codegen_evidence.py`；manifest 改写的替代流程（移走 manifest 由 `ensure_manifest` 重建，而非手改） |
| B-42 | **实验可识别性的早期分层核查与强制工具取证**：C 站 `g7-baseline-p346` 的 Stage 12 负结果（hidden_state_tau_kl F1 0.0627、frechet_adjoint 0.0000、hierarchical 0.0000；108 次评估中 27 次 `n_pred=0`）**不可记为 idea 被证伪**——A 事实类错误 4 项（校准自参考致 `cal_std` 触底 1e-3、`_first_crossings` 去重产生等间隔网格、`frechet_threshold=1.5` 未标定、伴随注释与实现不符）+ B 设定偏差（峰值 vs onset、三套阈值口径不可比、`cp_tolerance=3` 与 ramp 尺度不匹配）+ C 参数（`n_train_steps=300` 覆盖默认 2000、loss 200→300 上升、两套超参真值并存）+ D 数据偏差（合成、每条件 1 变点、test 103 行、SNR 异质、平滑削弱 abrupt）+ E 缺阳性/阴性对照与基线 ⇒ 不可识别。已核能力边界 6 项：Stage 10 八类 gate 不查实现忠实度、Stage 12 通过判据无对照/基线/效应量、Stage 14 统计有效性仅三信号且默认只记录、`exit_class` 无「不可识别」类、`_run_experiment_diagnosis` 在 Stage 14 之后、Stage 09 为 GATE 但不要求对照/基线/真值口径。机制：Stage 02/07/08/09/10 逐阶段落可识别性声明并可失败（Stage 09 缺对照/基线/真值口径即 gate fail）；归因词表 A→B→C→D→E 逐层排除，E 判「不可判定」而非「证伪」；强制工具取证 M-1..M-7（外部断言须绑 tool event、引用须可回源、无证据 fail-closed、LLM 判审不得单独作硬门禁）。**不做**端点改造、换模型、新增依赖、以工具循环替代 M1/M2/M3 | [spec](spec/arc-identifiability-gates-and-forced-tooling/RESEARCH.md) | open | 触发：下一次 Stage 09/10 重跑或 A7-1 启动前。**Q-1..Q-5 已裁决（2026-12-15）**：Q-1 按可补救性二分（不可补救项 fail-fast / 可补救项 PAUSED 85）；Q-2 新增字符串级 `exit_class=unidentifiable` 映射 `ExitClass.DATA`（不新增枚举成员，同批补白名单/前端常量/单测）；Q-3 回源率硬 100%、命中 0 禁止下结论、自评置信度 <0.8 仅触发不判红（标定 kill criteria = 编造漏检率 0）；Q-4 独立 `tool_events.jsonl`（append-only、跨阶段，不进 `steps.jsonl`）；Q-5 Stage 14 机械草稿 + Stage 15 独立判审复核（`E` 必须写不可判定）。P0：Stage 09 必填声明 + `unidentifiable` 出口类 + 独立工具事件账本；P1：Stage 10 实现忠实度门 + 强制工具取证；P2：Stage 12 对照门 + Stage 14 统计有效性扩展；P3：归因报告模板 + Stage 15 复核前置；U-1 §2 读数须重算、U-2 依赖 B-41 可复现基线、U-3 依赖 B-35 接线。**设计前置 = B-43（P-350 立项）**：G-A 工具可用性 / G-B 现有能力清点 / G-C 门禁与重入语义 / G-D 声明契约 / G-E 标定语料 / G-F 可复现基线 / G-H 条件名额 七项取证闭环前不开 DESIGN。**进展**：B-43 七项取证闭环（P-350..P-353，26 项）→ 裁决落档（P-354）→ **DESIGN 定稿 v1.2 verified**（P-362，D-4 独立评审 22 项 + F-1..F-7）→ **U-1 + U-2 已实施**（P-363：Stage 09 三档判据 + 三域生成侧 prompt + `unidentifiable`→`ExitClass.DATA`）→ **U-3 语料前置解除**（P-364 / D-6：语料 16→20，10/10 码有正例，自检器增 C-7 码覆盖门）→ **D-1/D-2 已标定**（P-366：`tolerance_scale_mismatch` 比值阈值 **T=0.2**，可行区间 (0.125, 0.3333] 由标定点夹出、反向读法被机械反射证；`hyperparam_drift` 的 `code_value` 取 **ast_all**，夹具 recall 1.0 / fp 0 而 `main_py` 仅 0.333）→ **U-3 已实施**（P-367：十码校验器 `researchclaw/pipeline/identifiability.py` 对 20 例语料逐例命中；gate 注册 order=35 / `exit_class=unidentifiable`；声明落点按 D-5=A 走 `blueprint.identifiability`，落盘函数零改动；`architecture_planning` prompt 增第 13 条；缺声明只告警、声明被违反才硬失败；端到端未测已登记 O-5）→ **U-4 + U-5 已实施**（P-368：Stage 14 增 `UNIDENTIFIABLE` deficiency 类与七字段机械草稿 `identifiability_draft`（读不到即 `None`，不用 `False` 冒充缺失）；Stage 15 复核前置三触发（unidentifiable / 有 deficiencies / 负结果模式）、全绿不暂停，复核载体按 D-3 定为独立文件 `identifiability_review.json`，须 `confirmed` + A..E 归因 + 证据锚点，未复核进不了 Stage 16；不提供绕过开关、不自动归因）。**B-42 五个单元 U-1..U-5 全部实施完毕** |
| B-43 | **B-42 设计前置取证**：把 B-42 的 3 项 P0 阻断（工具可用性与检索源、现有能力清点与冲突面、门禁与重入语义）与 4 项 P1 缺口（声明契约与机械校验器、标定语料与断言集、可复现基线、条件名额与预算交互）转成 26 项可执行取证项（E-A1..E-A5 / E-B1..E-B4 / E-C1..E-C5 / E-D1..E-D4 / E-E1..E-E3 / E-F1..E-F3 / E-H1..E-H2），每项含要回答的问题、方法、产出与判据、阻断对象；并给出 9 条「取证结果 → 需修订的裁决」分支矩阵，**允许推翻 B-42 已裁决项**。本轮已核前置事实：`LLMClient.chat` 无 `tools` / `tool_calls`；Stage 09 已有 exp_plan ↔ research plan 双向校验、条件数上限与 PAUSED 出口；PAUSED 只能 START 重入、APPROVE / REJECT / TIMEOUT 只作用于 BLOCKED_APPROVAL，且 `--auto-approve` 会使 BLOCKED_APPROVAL 不停（故不可用其做可识别性硬门）；`tools/gate_replay/corpus/` 6 例全为 Stage 10 域。**不做**实现、不改运行时、不重跑长跑、不直接改 B-42 裁决 | [spec](spec/arc-identifiability-preflight-evidence/RESEARCH.md) | open | 触发：DESIGN 开工前（建议顺序 G-C → G-B → G-A → G-D → G-H → G-F → G-E）。交付：补证结论文档（逐项证据 + 判据 + 结论 + 影响裁决）、裁决修订清单、DESIGN 输入包（Stage 09 挂载点 / 声明 schema / 校验器骨架 / 门禁语义选型 / 验收基线）。Q-1..Q-3 待裁决（结论落点、probe 站点、是否异基座复核）；U-1 自指限制（Q-4 账本未实现，本批用 session sources + 锚点留证）、U-2 端点可达性、U-3 依赖 B-41、U-4 取证项可能扩张。**首批结论已回填（P-351）**：G-C（E-C1..E-C5）与 G-B（E-B1..E-B4）九项完成，见 [findings](spec/arc-identifiability-preflight-findings/RESEARCH.md)；F-1..F-10 中 7 条 B-42 条目需修订（Q-1 / Q-2 / Q-4 / Q-5 / §4.2 产物 / §4.2 Stage 10 / M-1-M-3），修订清单见 findings §4；DESIGN 输入包 4 项已就绪（Stage 09 挂载点 / 门禁语义选型 / 校验器骨架 / Stage 14 草稿器）、5 项未就绪（声明 schema / 工具可用性 / 标定语料 / 验收基线 / 条件名额）。**第二批（P-352）**：G-A（E-A1..E-A5）与 G-D（E-D1..E-D4）已完成——E-A1 因 `tool_loop` 文本协议**不依赖 tool_calls** 而由 P0 阻断降为部署站确认项；4 源实测（arXiv 偶发超时、OpenAlex 3 次 1 次超时、Crossref `layer` 硬编码 T2、GitHub repo 搜索无 token 可用/code 搜索静默空，聚合 80% 成功）；`run_tool_loop` 已由 P-313 接入 Stage 10（**订正 B-35「无管线调用者」**）；`tool_trace` 零消费者 ⇒ Q-4 独立账本必要；声明 schema 草案（四类 + 10 条机械规则 + D/L/X 三分级）就绪。新增 Q-3′（区分「工具不可用」与「断言编造」）与 R-1（Crossref layer 缺陷）/R-2（B-35 订正）；找平后 DESIGN 输入包 **6 项就绪**（增声明 schema / 工具机制）、**3 项未就绪**（标定语料 / 验收基线 / 条件名额）。**第三批（P-353）**：G-E / G-F / G-H 已完成——G-E 语料规格 16 例（11 正 + 4 负 + 1 clean）、kill criteria = 编造漏检率 0；G-F 给出 p346 不可回放的机制级原因（`code_version` 仅由 commit + 两文件决定，非 git 部署时 commit 为空 ⇒ manifest 匹配 ≠ 当前代码生成），替代基线取部署归档 digest 或合成语料；G-H 量化冲突（`_max_conditions` 8/12/20、裁剪器不认识 controls、`hitl_guidance.md` 在裁剪后重写且不再校验），处置取方案 A（controls 不占名额但单独计预算 + 裁剪保护名单）；新增 6 条 T1 外部来源（Pineau 2003.12206 / ACM badging / ACM FSE20 3368089.3409767 / Krippendorff 2007 / BH 1995 / OCBA 2304.02377）。**DESIGN 输入包 9 项全部就绪**，U-11 登记两项实施前置（语料与 `tool_events.jsonl` 尚未建成）。**语料前置已解除（P-360）**：[`tools/identifiability_corpus/corpus.json`](tools/identifiability_corpus/corpus.json) 交付 **6 族 / 16 例（11 正 + 5 负含 clean）** + 10 条码封闭集 + 结构自检器（C-1..C-6，exit 0/1/2）；形态由 gate_replay 目录改为单表（当前无校验器消费 `files/`，偏离已在 `mapping_note` 登记）；剩余前置仅 `tool_events.jsonl`（Q-4）。**Q-4 账本已建（P-361）**：`researchclaw/pipeline/tool_events.py` 交付 `load_events` / `append_event` / `append_tool_calls`，字段按 Q-4（`seq/tool/query/status/hits/elapsed_ms/result_digest/ts`），`<run_dir>/tool_events.jsonl` 跨阶段、append-only、独立锁、只存 digest 不存正文、全部可回放；`ToolCallRecord` 增 `elapsed_ms`，`collect_research_evidence` 增可选 `run_dir`（默认 None 零回归），Stage 10 已接线；定向 9 passed、相关 89 passed。**B-42 实施前置已全部解除**，可开 DESIGN。**DESIGN 已落（P-362）**：拆为五个可独立回退单元——U-1 Stage 09 三档判据（整体残缺 PAUSED / 缺不可补救项 FAILED+unidentifiable / 缺可补救项 PAUSED，顺序 A→B→C）、U-2 `unidentifiable` 映射 DATA 且在 runner 侧禁 RETRY、U-3 Stage 10 忠实度门（复用 preflight 骨架 + 10 条 `identifiability_*` 码族，新 gate order=35，16 例语料作首个消费者）、U-4 Stage 14 机械草稿（挂 `experiment_diagnosis`，只填机械可判字段）、U-5 Stage 15 复核前置（未复核不得进 Stage 16，不做全自动归因）；实施顺序 U-1→U-2→U-3，U-4/U-5 可并行；见 [DESIGN](../spec/arc-identifiability-gates-and-forced-tooling/DESIGN.md)；**D-4 独立评审完成**：22 项机械复核全 PASS + F-1..F-7（2×P1：Stage 09 生成侧缺失、声明产出方未定义；3×P2 + 2×P3）全部并入修订，DESIGN v1.1 verified，实施前置新增 D-5（声明落点裁决）/D-6（语料扩至 20 例）。**U-1 + U-2 已实施（P-363）**：D-5 = A（扩展蓝图 schema）；Stage 09 三档落地（A 整体残缺不变 / B 缺不可补救项 → FAILED + `unidentifiable` / C 缺可补救项 → WARN），三域 prompt 同步请求 `controls`/`ground_truth`；`unidentifiable` 映射 `ExitClass.DATA`（65），实测无需改 runner（`is_retryable` 只认 75）；定向 16 passed、相关回归 248 passed；剩余 U-3（Stage 10 忠实度门，需先扩语料至 20 例）/ U-4 / U-5。**第二轮修订（P-354）**：Q-3′ 与 R-1 已裁决——Q-3′ 拆 `existence_verified` / `content_verified` 两维、工具层失败不判红不阻塞、断言层编造判红、回源率只作用于声称 verified 的断言、换源 ≤3；R-1 定位根因为「layer 按检索工具而非被索引对象赋值」（arXiv/OpenAlex → T1、Crossref 硬编码 T2、code_search → T3），修法为按 Crossref `message.type` 推导 + 三源统一口径 + 须先于 M-2 且独立成批；新登记 R-3（`verified` 名不副实，被当「已核验」使用）；实施顺序 R-1 → M-2 → Q-3′ S2。**R-1 已由 P-355 实施（done）**：新增 `_layer_from_object_type` 单点实现，Crossref 按 `message.type` allow-list（四型 T1）、OpenAlex 按 `work.type` deny-list（五型 T2），结果与 claim source 新增 `type` 字段；**零回归**——type 缺失保持历史 layer（Crossref T2 / OpenAlex T1），因 `_code_generation.py` L3213-3216 对 evidence 失败为硬 `raise`，误降会炸 Stage 10；定向 29 passed、相关回归 51 passed；未改 `verified` 语义（属 Q-3′ S1），见 [spec](../spec/arc-crossref-layer-derivation/)。**Q-3′ S1 已由 P-356 实施（done）**：`verified` 拆为 `existence_verified`（工具返回该 ref）+ `content_verified`（回原文核验，本批无写入方故恒 False），`verified` 保留为前者别名；`_validate_source` 经 `_source_flag` 接受两字段任一；**不设 content 硬门**——否则会 strand 每个 run（同 P-348 教训）；定向 41 passed，见 [spec](../spec/arc-evidence-verification-split/)；Q3S2 的「T1 方法学结论须 ≥1 content_verified」待回原文核验就绪后另批 |

> **Stage 10 现场全史**：[B 站 Stage 10 排查、修复与故障分析](docs/arc-b-site-stage10-postmortem-20261126.md)——5 次运行 / 5 次失败（25 min、3 h 37 m、4 h 3 m、2 h 36 m 被杀、4 h 22 m），F-1..F-9 与 F-7b 故障分层、P-178/P-190/P-191/P-192 修复回溯与 B-31/B-32/B-33/B-34 立项依据。
>
> 已关闭（不重复登记）：U-177-1（现场图形态取证）、U-177-5（幂等键口径，P-177 实现为 `(type, 归一化 statement)` 复用 + 外部依赖保护）、U-178-2 的「围栏解析」「截断感知」「评审守卫」「出口门」四项（P-178 已实现）。

### 3.3 波次与优先级依据（W0–W3）

> **依据文档**：[arc-backlog-priority-dependency-20261126.md](docs/arc-backlog-priority-dependency-20261126.md) §3（依赖 DAG）、§4（X-1..X-12 冲突裁决）、§5（非补偿五步）、§6（波次）。本节是**派生视图**：波次解释为什么这样排；状态与触发仍以 §3.2 为准。W0–W3 不是新 G 阶段，不占 106 计数。

| 波次 | 触发 | 项目 | 依据（分析文档） | 为什么不能提前 / 延后 |
|---|---|---|---|---|
| **W0** | 现在 | B-8；B-11 验收；**B-32（B-11 前置）**；B-28..B-31、B-33（Stage 10 链路 + 长跑观测 + 内部断点）；**B-38（Stage 10 契约预检）**；B-13..B-27 登记 | §5 第 1 步硬约束 + 最终优先级 P0；§6 W0 | B-8 不修，Stage 10 入口门失败会 5 连重启，污染 B-9 读数；B-32 不修，Stage 10 会退化为「配置校验」产物，B-11/B-9 拿到的都不是实验；B-11 是 B-9 的唯一前置；B-28..B-30 决定 Stage 10 能否产出可运行入口；B-31 解决「误判为死」、B-33 解决「每次都从头重跑」，二者不阻塞 Stage 10、可并行；B-38 把 evidence 层静态约束前移，否则每轮只修一个失败类、失败点持续向下游迁移 |
| **W1** | W0 完成、A7-1 未启动 | B-1+B-2；B-14（R6）；B-15（R7）；B-10 | §5 P1 + §6 W1；X-1（B-3 后置） | 低风险、可逆；A7-1 启动后窗口变窄，但仍可与 soak 并行（不触碰 Stage 10–12） |
| **W2** | B-11 通过 + B-8 修复 | B-9 启动；B-17（R9）默认关；B-6/B-7；B-4/B-18（若触发）；B-22 | §5 P1/P2 + §6 W2；X-3/X-5 | A7-1 是战略验证；R9 默认拒绝会误暂停；B-6/B-7 依赖现场读数 |
| **W3** | A7-1 完成 | B-16（R8）；B-13（R5）；B-25；B-26/B-27（触发） | §5 P2/P3 + §6 W3；X-4 | B-16/B-13 会改 run 格式与 Stage 12 执行路径，必须在 A7-1 之后 |

**原始依据链（波次 → 分析 → 原始报告）**

| B 组 | 原始报告 / 报告锚点 | 分析文档锚点 |
|---|---|---|
| B-1..B-12 | [上下文治理](docs/research/context-governance-u1u2-20261125.md)、[Stage 9 调研](spec/arc-stage9-fanout/RESEARCH.md) §7、[Stage 10 调研](spec/arc-stage10-codegen-truncation/RESEARCH.md) §6、[observations](docs/observations-registry.md)、[field decision](docs/arc-g7-field-run-decision-20261125.md) | 分析 §1（清点）、§4（X-1..X-12）、§5（优先级） |
| B-13..B-17 | `clawsgo-cleanroom-arc-reinforcement.md`（本地草稿）§12；R5–R9 | 分析 §2（登记）、§3（DAG）、§6（W2–W3） |
| B-18..B-19 | [P-014 IMPLEMENTATION](spec/arc-belief-revision-propagation/IMPLEMENTATION.md) §4（R-1/R-2 未执行） | 分析 §2、§5（P2/P3） |
| B-20..B-21 | [P-015 IMPLEMENTATION](spec/arc-r3-engine-impact/IMPLEMENTATION.md) §4（R-3a/b 未实现） | 分析 §2、§5（P3，触发式） |
| B-22..B-24 | [auto-prover 决策](docs/auto-prover-phased-integration-decision-20261125.md) §4（S1–S3） | 分析 §2、§5（P2/P3） |
| B-25..B-27 | [P-140 RESEARCH](spec/arc-science-workbench-reuse/RESEARCH.md) §4（P1-5/6、P2-8） | 分析 §2、§5（P2/P3） |

**四条硬约束（决定波次边界）**

1. **关键路径**：`B-11 → B-8 → B-9 → B-16/B-13`；B-11 未通过前不启动 B-9，B-9 未完成前不改 Stage 10–12 与 run 格式。
2. **A7-1 冻结**：B-9 运行期间只做只读取证；B-13/B-16 一律后置。
3. **默认关**：B-17（R9）实现即默认关，A7-1 结束后再开启，避免无人值守误暂停。
4. **契约先行**：B-14 先于 B-22；B-4 优先于 B-20；B-3 在 B-1+B-2 之后再评估。

## 4. 逐阶段详述

### G0a｜最小治理引导（P0-急救，前置：无）——**已安装（P-001，2026-11-06）**

**目标**：只做"让急救改动可追溯"的最小集，不阻塞 G-1。

**交付物**
- `SPEC_PROCESS.md` + `spec/templates/` 六模板
- `scripts/{dc_validator,spec_map,step_enforce,console_gen,rework_graph_check}.py`
- `tools/spec_runner/spec_runner.py` v1.11.0 + `sessions/specwf-p001-arc-bootstrap-20261106.jsonl`
- `.pre-commit-config.yaml`：4 道激活（dc / step / console / rework）+ 4 道 deferred（m7 / repo / blackbox / selftest）
- `docs/PROGRESS.md`、`docs/CONSOLE.md`、`docs/rework-graph.json`
- 安装四文档：`spec/arc-spec-workflow-install/`

**验收目标**

| ID | 断言 | 负向用例 |
|---|---|---|
| A0a-1 | 新建 Spec 文档缺 DC1 七字段 → 提交被拒 | 删除 `status:` 必须失败 |
| A0a-2 | 缺失 `verify` 事件 → `finalize` 被拒 | 伪造事件 id 必须失败 |
| A0a-3 | G-1 的 8 项改动全部记录在同一条决策流 | 有改动无事件即失败 |
| A0a-4 | bootstrap 提交后 `step-enforce` 全绿 | 提交后仍跳过 step-enforce 即失败 |

**安装记录**：见 [spec/arc-spec-workflow-install/](spec/arc-spec-workflow-install/)；`step-enforce` 在首个 bootstrap 提交后生效（首次允许一次 `SKIP=step-enforce`，之后禁止）。

---

### G-1｜可信性与安全急救（P0-急救，前置：G0a）——**已完成（P-006，2026-11-08）**

> **状态**：H-1..H-8 已落地；8 个 pytest 文件 **28 passed**；C-9 已生效；`roadmap_coverage_check --check` missing=0。

> **为什么必须在 G0b 之前**：这 8 项都是"代码里已证实存在缺口"，拖到完整治理之后会持续产出不可信结果。

**交付物与验收**

| ID | 改动 | 位置 | 断言 | 负向用例 |
|---|---|---|---|---|
| H-1 | Stage 12 写 `returncode`（区分 wrapper / experiment） | `_execution.py:575-585` | `run-1.json` 含 `returncode` | 缺字段即失败 |
| H-2 | stage 级 `max_retries` 接入 `execute_stage` | `contracts.py:25` + `executor.py:613` | 配置为 0 时不重试，为 2 时最多 3 次 | 配置仍无消费点即失败 |
| H-3 | `ClaimVerifier` 在 Stage 20/23 显式调用 | `_review_publish.py:394/2728` | 门禁报告含 claim 校验结果 | 仍为死代码即失败 |
| H-4 | `retrieval_degraded` 首次落地 | `_literature.py` + 配置 | 降级时字段为 true | 静默降级即失败 |
| H-5 | 伪造执行护栏（FB-1..FB-3） | `executor.py:613` + `_collect_experiment_results` | `completed + rc≠0` → FAILED | 放行即失败 |
| H-6 | 子进程 env **allowlist** | `sandbox.py:324`、`mcp/client.py:69` | 子进程看不到 API key/凭据 | 出现密钥即失败 |
| H-7 | `safe_join()` 路径围栏 | `_execution.py:1141-1144` | 四类逃逸全拒 | 任一逃逸成功即失败 |
| H-8 | CORS 默认收紧 | `config.py:748` | 非白名单 Origin 被拒 | 默认 `*` 即失败 |

**外锚**：MLR-Bench（arXiv 2505.19955）关于"合成/占位数据冒充真实执行"的失败模式；OWASP Path Traversal；ClawsGO 逆向报告 F2/F5（仅作为反模式，不作为实现）。

> H-6/H-7/H-8 三项来自 [clawsgo-value-extraction-spec.md](clawsgo-value-extraction-spec.md) 的 P0-1..P0-3；H-5 的详细设计见 [failure-guards-design.md](docs/failure-guards-design.md) 护栏 B。

---

### G0b｜完整治理基座（P0，前置：G-1）——**已完成（P-021，2026-11-10）**

> **状态（2026-11-10，P-021 实施完成）**：`pre-commit run --all-files` **9/9 全绿**（6 必需 + 3 守卫）；`scripts/spec/` 为真身、根壳仅转发；`spec/SPEC_PROCESS.md` v1.7.1 + 根指针；`spec/grandfather.yaml` 空清单（cutoff 2026-11-10、90 天 E3）；CI `spec-gates` 与 3.11–3.13 矩阵并行。A0-1..A0-6 全部通过，负向用例见 [P-021 IMPLEMENTATION](spec/arc-g0b-implementation/IMPLEMENTATION.md) §7.3。

**目标**：让"文档即契约"成立，后续所有改动都有准入与审计。

**交付物**
- `spec/SPEC_PROCESS.md`（v1.7.1 正文）+ 根指针 —— **已完成**
- `spec/templates/` 六模板 —— **已存在**
- `scripts/spec/{dc_validator,step_enforce,console_gen,rework_graph_check,roadmap_coverage_check,spec_map,grandfather_gate,m7_stats,repo_stats,blackbox_check}.py` + 6 根兼容壳 —— **已完成**
- `.pre-commit-config.yaml` 六必需钩子 + 三个额外守卫（private-config / code-agent-wiring / rework-graph）—— **已完成**
- `.github/workflows/ci.yml` 增 `spec-gates` job —— **已完成**
- `spec/grandfather.yaml`（空清单 + cutoff + 过期策略）—— **已完成**

**验收目标**

| ID | 断言 | 负向用例 |
|---|---|---|
| A0-1 | `pre-commit run --all-files` 必需六钩子全绿（dc/m7/repo/step/console/blackbox；private-config/code-agent-wiring/rework-graph 为额外守卫） | 任一必需钩子返回非 0 即失败 |
| A0-2 | 新建 `.md` 缺 DC1 七字段 → 提交被拒 | 删除 `status:` 后必须失败 |
| A0-3 | `step_enforce` 在缺失 `verify` 事件时拒绝 `finalize` | 伪造事件 id 必须失败 |
| A0-4 | 文档在 `verify` 之后再改正文 → digest 不匹配 → 拒绝 | 改 1 个字符即失败 |
| A0-5 | 手改 `docs/CONSOLE.md` → `console_gen --check` 非 0 | 不重生成必须失败 |
| A0-6 | `spec-gates` job 与既有 3.11–3.13 矩阵并行且全绿 | job 缺失即失败 |

> A0-2..A0-5 的机制已在 `dc_validator` / `step_enforce` / `console_gen` 中实现；实施批只固化负向用例，不新增规则。**P-021 已全部固化并通过**。

**决策闸门**：Q3「touch = migrate」——**已裁决并落地（B，2026-11-10）**。4 项实施前提的落点：F-1 → 独立策略层 `grandfather_gate.py`（`dc_validator` 零逻辑改动）；F-2 → 仅 `dc1/dc2/dc3` 可登记，`dc4/dc5/r7` exit 2；F-3 → `expires_days: 90` 标 E3 并绑 U-1；F-5 → `renewals` append-only、上限 `cutoff+180`。

**外锚**：pre-commit（staged 语义 / `--all-files`）；GitHub Spec Kit；OpenSpec；ISO/IEC/IEEE 29148 双向追溯；SonarQube Clean as You Code；Spec_Workflow v1.7.1 原仓。

---

### G1｜运行时可恢复（P0，前置：G-1、G0b）——**已完成（G1a=P-027 / G1b=P-029 / A1-2=P-031+P-036 / 遗留收口=P-033 / A1-9=P-037）（12/12）**

**目标**：把"仪表盘广播"升级为"可回放控制面"，把"手动续跑"升级为"无人值守自愈"。

**来源映射**：R-05 R0（协议）+ R1（架构）。

**分期（v1.0，P-026）**：G1 拆为两批实施，验收项总数不变。

| 分期 | 范围 | 验收项 | 批次 |
|---|---|---|---|
| **G1a 事件内核** | `EventEnvelope v1` + `events.jsonl`（fsync/链哈希/滚动/配额/摘要/保留归档）+ 租约 fencing + 原子 heartbeat + 从事件重建 checkpoint | A1-1、A1-4、A1-5、A1-6（+ Q9 全部参数） | P-027 |
| **G1b 自愈与协议面** | supervisor、worker 退出码分类、`StageAttempt` 会话续接、outbox、三层状态模型、`resume_note`、SSE/游标补拉、WS 首帧 subscribe | A1-2、A1-3、A1-7、A1-9、A1-10、A1-11、A1-12 | P-029 + P-037（A1-9 续接）+ P-036（A1-2 消费方） |

**交付物**
- **[G1a]** `EventEnvelope v1` + `<run>/events.jsonl`（append-only、fsync、链哈希）
- **[G1b]** `GET /api/runs/{id}/events`（游标分页）
- **[G1b]** `GET /api/runs/{id}/events/stream`（SSE，支持 `Last-Event-ID`）
- **[G1b]** WS 首帧 `subscribe {run_id, after}`
- **[G1b]** `arc supervisor` / `arc worker --run-id`
- **[G1a]** `<run>/lease.json`（owner/pid/expires/fencing）
- **[G0a/既有]** 原子 checkpoint（tmp + `os.replace` + `artifacts_digest`）——已存在，G1a 补 `artifacts_digest`
- **[G1b]** 幂等键 `stage_id + inputs_digest`
- **[G1a]** 事件日志滚动与单 run 体积上限（A1-6）
- **[G1a]** checkpoint 损坏时从事件日志重建（A1-5）
- **[G1b]** worker 退出码分类（A1-7）
- **[G1b]** `StageAttempt` 子进程 + `session_id` 续接（A1-9）
- **[G1b]** Transactional outbox/effect queue（A1-10）
- **[G1b]** Run / Stage / Attempt 三层状态模型（A1-11）
- **[G1b]** 恢复提示 `resume_note`（A1-12）

**验收目标**

| ID | 断言 | 负向用例 |
|---|---|---|
| A1-1 | 事件链 `prev_sha256` 首尾闭合，篡改任一条即校验失败 | 改 payload 1 字节必须失败 |
| A1-2 | 断线后带 `Last-Event-ID` 重连，事件**无缺口、无重复** | 关掉重连补拉必须出现 gap 检测失败 |
| A1-3 | Stage 5 执行中 `kill -9` worker → supervisor 拉起 → 续跑完成 | 不续跑或重复执行必须失败 |
| A1-4 | 同一 run 两个 worker 抢占 → 仅一个持租约，另一个退出 | 双写检测到即失败 |
| A1-5 | 损坏 `checkpoint.json` → 从事件日志重建到最后一致 seq，`recovered=true` | 直接崩溃必须失败 |
| A1-6 | 事件日志按大小/条数滚动并压缩，单 run 体积上限生效 | 无上限导致磁盘打满即失败 |
| A1-7 | worker 退出码分类：`VERSION/REVOKED/CONFIG` 不重启，`OOM/NET` 退避重启 | 不可重试错误进入退避循环即失败 |
| A1-8 | CORS 仅放行显式白名单 | 默认 `*` 或反射任意 Origin 即失败 |
| A1-9 | `StageAttempt` 子进程 + `session_id` 续接；重试不重放全部上下文 | 第二次 attempt 从零开始即失败 |
| A1-10 | Transactional outbox/effect queue：入队与 checkpoint 同事务，提交后执行；同一 `(kind,key)` 只一行 | 崩溃后重复执行或丢执行即失败 |
| A1-11 | Run / Stage / Attempt 三层分离：Attempt 退出码不直接写 Stage 状态 | Attempt 失败导致 Stage 被误判完成/失败即失败 |
| A1-12 | 恢复提示：重启后的新 Attempt 带 `resume_note`，先查产物/事件再重复外部动作 | 恢复后重复付费调用或重复副作用即失败 |

**实现约束**
- 第一版**不引入 Temporal/Restate**：保持 file-as-state；只在 `DurableBackend` 预留接口。
- SSE 仅只读；WS 双向；两通道共用同一序列化器。

**外锚**
- WHATWG HTML §9.2：`Last-Event-ID` 语义（重连补拉必须用它，而不是自定义 header）。
- OpenRigor README：fsync 事件日志、幂等键、`RUNTIME_RESTARTED` 收尾。
- OpenClaw 网关：`connect` 首帧 + `req/res + event` 信封。
- Temporal/Restate：仅作为"确定性重放"的对照，不作为实现。

---

### G2｜学术证据内核（P0，前置：G-1、G0b）

**目标**：把"学术八条"变成可机械判定的 `ClaimRecord`，并让判定内核在 ARC 的 3.11 进程内可跑。

**来源映射**：R-03 §1–§3；R-02 的 A/B/C、E1–E5、T1–T4 词表。

**交付物**
- `ClaimRecord v1`（含 `assumptions`、`evidence[]`、`reasoning_chain`、`stats_protocol`、`falsifier`、`verification_depth`）
- `AR-01..AR-08` 判据实现（纯函数 + 严重度 `downgrade/warn/fail`）
- 16 个 fixture（每条 1 正 1 反）
- vendor 到 ARC：`datatypes`（裁剪）、`verdict/policy`、`sandbox/evaluator`
- 3.12 子进程边界（完整 `proof_pipeline` / Lean 插件）
- 发布判定谓词（纯函数）：`can_enter_deliverables` / `requires_annotation` / `downgrade_missing_citation`，各带 1 正 1 反 fixture

**验收目标**

| ID | 断言 | 负向用例 |
|---|---|---|
| A2-1 | 契约 JSON Schema + fixture 全通过（7 个 schema） | 缺 `claim_class` 必须失败 |
| A2-2 | AR-01..08 共 16 fixture 全绿；**变异测试**：删掉任一判据 → 对应 fixture 变红 | 判据空实现必须失败 |
| A2-3 | 判定内核在 Python 3.11 跑通「判定内核测试集」：该集合须在 G2 开工时以 `pytest --collect-only` 冻结为用例清单（禁止用文件名/关键字模糊计数）；冻结前记 `N/A` | 依赖 3.12-only 语法即失败 |
| A2-4 | 谓词 `can_enter_deliverables(claim)`：`status ∈ {FALSIFIED, FAILED}` 一律返回 false（纯函数 + 1 正 1 反 fixture） | `FALSIFIED` 被谓词放行即失败 |
| A2-5 | 谓词 `requires_annotation(claim)`：`status = NUMERICALLY_VERIFIED` ⇒ 必须携带 `annotation` 字段；G3 渲染侧仅消费该谓词 | `NUMERICALLY_VERIFIED` 且无 `annotation` 仍通过即失败 |
| A2-6 | 谓词 `downgrade_missing_citation(claim)`：A/B 类缺引文 → 迁入 `assumptions`、状态降 `speculation`（**不阻断**），推导为纯函数 | 一律 fail 即违背原语义 |
| A2-7 | 无 Lean / 编译失败 / 有 sorry → 上限 `PARTIALLY_FORMALIZED`，深度 `stage2` | 冒充 `FORMALLY_VERIFIED` 即失败 |

**决策闸门**：**Q1 = B（双轨）**、**Q2 = B（最小 vendor + sidecar + Lean 可选 Tier-3）**——均已于 2026-11-10 由 P-042 裁决；Q2 的许可证闸门由 P-043 解除（AP = Apache-2.0），第三方审计闸门由 P-044 关闭（两项均自有），vendor 合规要求见 [P-042 调研](spec/arc-g2-decisions/RESEARCH.md) §4/§5/§8。**G2 已正式收口（M0–M5 全部交付）**：U-2 由 P-046 关闭（65 项冻结 + 双环境 65 passed）；M0 契约 v1 由 P-047 交付；M1 由 P-048 交付（AR-01..08 + 16 fixture + 8 变异）；M2 由 P-049 交付（27 文件内核闭包 + 许可四件套 + 3.11 65 passed）；M3 由 P-060 交付（`arb_verify` + sidecar 客户端 + 10 单元/8 live + A2-7 映射）；M4 由 P-061 交付（Stage 9/20/23 接线 + A2-4/5/6 门禁 + 双平面漂移检测），P-063 关闭复审 D-1..D-3；M5 由 P-064 交付（离线审查模式 + 一致性套件，7 状态矩阵机检），P-068 已关闭 P-065..P-067 复审 D-1..D-5。遗留 O-1/O-2（annotation 供给与封顶渲染语义）移交 G3 输入。

**外锚**
- W3C PROV-O：`Entity/Activity/Agent`、`used/generatedBy/wasDerivedFrom` → 映射到 `EvidenceRef`，保证跨系统可交换。
- JSON Schema 2020-12：契约版本化。
- 变异测试（mutation testing）：判据必须"能变红"。

---

### G3｜生产脊柱 + 证据血缘 + 循环护栏（P0，前置：G1、G2）

**目标**：让一条 claim 从生成到门禁到引用核验全程可追溯；让文献/综述循环能停下来。

**来源映射**：R-03 M4；R-04 K5；本次 AN（ArtifactNode）与 FC（循环护栏）。

**交付物**
- Stage 9 / 14 / 17 / 20 / 23 接入 `ClaimStatus`、`CitationLabel`
- `pipeline_summary.json` 由程序派生（不允许手写）
- Stage 20 门禁：`status != FALSIFIED/FAILED`
- Stage 23 引用核验：`ClaimRecord.evidence[].digest` 可复算
- `retrieval_degraded` 标记（**待 G-1 的 H-4 落地后**接入门禁；H-4 未落地前 A3-5 记 `N/A`，不得判绿）
- `ArtifactNode v1`（content_hash + parent_ids + type + producer + locator）
- `stage_events.jsonl` + 循环检测（连续同签名 + 0 新增 → PAUSE）
- Stage 22 接入 `ClaimStatus` / `CitationLabel`（导出侧与 A2-4/5/6 谓词一致）
- `RunMandate`（policy_version/scope/strength/requester）
- LLM 请求记录 `prompt_version`
- `StageHandback {reason, evidence}` 越界交回

> **候选增量（P-014/P-015，不改 106 计数）**：`revision_log.json` + `impact_set`（回退/传播留痕）；R-3a 依赖清单 + 内容哈希 + 保守闭包；R-3b 补偿注册表 + pivot 标记；R-3c 引擎化仅在 P-015 §8 五项触发满足时评估。**R-3 结论以 P-015 为准；P-014 §6.2 的“R-3 拒绝”已被 P-015 取代。** 当前不新增验收 ID。

**验收目标**

| ID | 断言 | 负向用例 |
|---|---|---|
| A3-1 | 一条 claim 端到端：ClaimRecord → 证据 → 段落 → Stage20 → Stage23 → **Stage22 导出侧**，三出口状态一致且与 A2-4/5/6 谓词判定一致 | 任一处与谓词判定不一致即失败 |
| A3-2 | 手改 `pipeline_summary.json` 未重算 → 一致性检查失败 | 手改后仍通过即失败 |
| A3-3 | 断网重算证据 digest，结果与运行期一致 | 依赖运行期内存即失败 |
| A3-4 | K5 门禁：无法解析的 `tb:` / `paper:` 引用 → 阻断并给定位 | 静默通过即失败 |
| A3-5 | 检索降级（TF-IDF 回退）→ `retrieval_degraded=true`，论文标注 | 缺失标记即失败 |
| AN-1 | 每个 DONE 阶段产物均有节点，`content_hash` 可复算 | 篡改字节 → `E_ARTIFACT_HASH` |
| AN-2 | 所有 `parent_ids` 可解析、无环 | 删除父节点 → `orphan_parent` |
| AN-3 | 子节点 `inputs_digest` = 父哈希集重算 | 篡改父产物 → 子节点校验失败 |
| AN-4 | `project(node)` 与旧 evidence 字段逐字段相等 | 旧 AR-01 fixture 变红即失败 |
| AN-5 | 跨仓 pointer 带 `uri + content_hash`；snapshot 带 `materialized=true` | `inline_copy > 500` 字符 → fail |
| AN-6 | `sensitive=true` 不进 `blobs/`、不导出、不写 preview | 节点含 base64 正文 → 阻断 |
| FC-1 | `plan_sig` 连续 3 次相同且 `new_rows=0` → `PAUSED` | 继续空转即失败 |
| FC-2 | 第二轮新增 5 行 → 放行 | 有新结果却被拦即失败 |
| FC-3 | 同签名但 `screen_meta.json` 有网络错误 → 不触发 | 网络故障误判为循环即失败 |
| A3-6 | `RunMandate` 记录 policy_version/scope/strength/requester；改配置不静默撤销在跑 run | 配置变更即时改变已接受 run 的权限即失败 |
| A3-7 | 每次 LLM 请求记录 `prompt_version`；claim 可追溯到生成它的版本 | 版本变更导致历史 claim 不可复现即失败 |
| A3-8 | 越界子任务走 `StageHandback {reason, evidence}` 交回路由，不静默扩 scope | 静默扩写或丢弃即失败 |

**决策闸门（P-070 已裁决，P-074 已冻结接口，M1 已交付）**：Stage 20 **允许** `PARTIALLY_FORMALIZED` 通过，但强制 `formalization_gap` 标注，仅阻断 `FALSIFIED/FAILED`；**ArtifactNode 对 Stage 12 大文件只存指针**（`content_hash + locator`）。其余 Q-3..Q-9 与六组接口见 [G3 M0 设计包](spec/arc-g3-m0-design/DESIGN.md) §2..§8。

---

### G4｜工具注册表与沙箱边界（P1，前置：G3）——**已完成（M0–M5，P-099..P-106）**

**目标**：任何工具"低成本接入、可审计执行、不可越界"。

**来源映射**：R-05 R2。

**交付物**
- `tools/registry.yaml`：`name/version/inputSchema/outputSchema/scope/risk/approval/sandbox_profile`
- `GET /api/tools`；MCP 动态列工具
- 每 run 一个容器（label、默认 `--network none`、cpu/mem/pids/disk 配额、TTL 回收）
- `tool.call` / `tool.result` 事件（只落 digest + 摘要）
- 高风险工具 `approval=always`
- `HostProfile`（CPU/内存/磁盘/GPU/工具链）：**纯数据，无脚本入口**
- env allowlist 覆盖**全部**沙箱后端；`safe_join` 覆盖**全部**写入点

**验收目标**

| ID | 断言 | 负向用例 |
|---|---|---|
| A4-1 | 100% 已注册工具有 schema；缺 schema 启动即失败 | 缺 `inputSchema` 仍启动即失败 |
| A4-2 | 路径逃逸 / 符号链接逃逸 / 网络外联 / fork bomb 四类测试全部被拒 | 任一成功即失败 |
| A4-3 | 资源超限 → 退出码 137 + 落 `tool.result` | 无配额导致宿主卡死即失败 |
| A4-4 | 每个 `tool.call` 有对应 `tool.result`；缺失标记 `orphan_call` | 孤立调用不标记即失败 |
| A4-5 | `risk=high` 未审批时拒绝执行 | 直接执行即失败 |
| A4-6 | 容器 TTL 到期被回收，产物已落盘 | 残留容器即失败 |
| A4-7 | 全部沙箱后端使用 env allowlist | 任一后端仍 `os.environ` 透传即失败 |
| A4-8 | 全部产物写入点使用 `safe_join` | 存在裸 `target_dir / fname` 即失败 |
| A4-9 | `HostProfile` 只返回数据；代码路径无 `shell=True` / 外发脚本 | 存在脚本执行入口即失败 |
| A4-10 | 工具注册表与 MCP `listChanged` 一致；新增工具无需改代码 | 新增工具需改 pipeline 即失败 |

**外锚**
- MCP 2026-07-28：`tools` capability、`listChanged`、`inputSchema/outputSchema` 升级为完整 JSON Schema 2020-12。
- E2B / Daytona / Firecracker：按 run 起沙箱、快照、强隔离三档参照。
- OpenHands：runtime 与 sandbox 解耦。

**风险**：ARC 依赖 `mcp>=2.1,<3`，而 MCP 2026-07-28 被称 "MCP v2"（stateless，移除 initialize/session）。**必须在 G4 开工前做版本对齐验证**，否则会出现"按 v2 文档写、按旧 SDK 跑"。

---

### G5｜知识接入 + Grounded QA（P1，前置：G2、G3）——**已完成（P-155，2026-11-25）**

> **实施记录**：`researchclaw/knowledge/` 交付 8 模块（models / paper_index / textbook_kg / store / stats / skillpack / grounded_qa / read_position）+ Stage 20 矛盾门（`E20_GQ_CONTRADICTION`，默认 warn）+ `m7_stats`/`repo_stats` 计数同源；A5-1..A5-9、GQ-1..GQ-5 共 14 项全过，CHECKLIST **41/41**，验收 28/28 GREEN，33 passed（含跨模型复审 5 项修复）。A5-2 首批 500 条，全量 2,487 未导入；K4 全文仍被 Paper Phase 2 阻断。

**目标**：Paper 的书目层与 Textbook 的图谱层真正可查、可引用、可复算；文献问答可降级。

**来源映射**：R-04 K0–K5；本次 GQ（Grounded QA）。

**交付物**
- **K0** `KnowledgeStore` 适配器（空库可查、不造假数据）
- **K1** Paper 元数据索引（2,487 条；置信度归一：分类 0–100 → 0–1）
- **K2** Textbook KG 接入（1,824 节点 / 20,235 边；补登 `prerequisite`/`example_of`/`formalized_in`）
- **K3** 技能/案例注入（5 份 skill pack；案例 ≤5/run）
- **K5** 计数与摘要同源（`m7_stats`/`repo_stats`）
- **GQ** 可选 `GroundedQA` + `NullGroundedQA` 降级（默认关闭）
- **G5-E（条件项）** K4 全文升级：**硬前置** Paper Phase 2（PDF→Markdown）完成
- SkillPack 校验：version + digest + signature，篡改拒绝加载（A5-8）
- 文献源 `read_position` 保存与恢复（A5-9）

**验收目标**

| ID | 断言 | 负向用例 |
|---|---|---|
| A5-1 | K0 空库查询返回空结果 + `empty=true`，无伪造条目 | 返回占位假数据即失败 |
| A5-2 | K1 导入 2,487 条，重复键 = 0；`classification_confidence` 归一到 0–1 | 量纲混用即失败 |
| A5-3 | K2 节点/边数与源一致；非法边（未登记 relation）= 0；3 条抽样查询各返回 ≥3 实体且带 page | 少一条边即失败 |
| A5-4 | K3 5 份 skill pack 可加载；单次 run 注入案例 ≤5 | 超限即失败 |
| A5-5 | K5 计数重算与文档不一致时 CI 失败 | 手改数字即失败 |
| A5-6 | 检索降级必须显式（`retrieval_degraded`），不得静默 | 静默降级即失败 |
| A5-7 | K4 未就绪时 `fulltext=false`，所有全文引用被拒 | 假装有全文即失败 |
| A5-8 | `SkillPack` 带 version + digest + signature；篡改拒绝加载 | 缺版本/签名仍加载即失败 |
| GQ-1 | 默认关闭时产物与基线逐字节一致，无 `grounded_qa/` | 关闭仍产生文件即失败 |
| GQ-2 | 每条 citation 四字段齐全，`digest` 可离线复算 | digest 对不上即失败 |
| GQ-3 | 无证据时 `status=insufficient`，不得输出"已证实" | AR-03 未 fail 即失败 |
| GQ-4 | 依赖缺失/超时 → `retrieval_degraded=true`，stage 仍 DONE | stage 因可选后端失败即失败 |
| GQ-5 | 矛盾默认仅 warn；`policy=block` 时 Stage 20 阻断 | 该阻断未阻断即失败 |
| A5-9 | 文献源按 Source kind/instance 保存 read_position；重启不重放 | 重启后重复抓取即失败 |

**决策闸门**：Q6 KG 扩词表 vs 外包外部 KG；Q7 Paper 首批范围；Q4 embedding 后端。

**外锚**
- LinkML：Textbook 现有 schema 的扩展方式。
- SQLite FTS5 / BM25：Textbook 已用的检索基线。
- W3C PROV-O：把 "论文→概念→定理" 的派生关系表达为 provenance。

---

### G6｜模型分层与预算治理（P2，前置：G3）——**已完成（P-158，2026-11-25）**

> **实施记录**：`model_policy.yaml` + `researchclaw/llm/model_policy.py` 交付策略加载/校验、`role→tier` 确定性路由、显式 trigger 升级、`resolve_model`、`policy_digest`、`pre_call_budget_check`、`check_local_only`；`ModelPolicyConfig`（默认关闭）+ `LLMClient` 调用前预算/本地检查（`budget_exhausted` 事件）+ `CostRecord.policy_version`。Q12 = 接受 P2 + 默认单层（四 role→balanced、tier model 空→primary）。A6-1..A6-5 全过，CHECKLIST **34/34**，17 passed、回归 431 passed。学习式 router 与跨 provider 比价未做。

**目标**：复刻"快/均衡/攻坚 + 子智能体"的策略，但不训练模型。

> **为什么从 P1 降到 P2**：固定模型更利于复现；成本先用"预算上限 + 前置拒绝"控制，不需要分层路由。分层路由的收益是省钱，不是可信，因此让位于 G3/G4。

**来源映射**：R-05 R3；R-03 M3（本地模型硬禁网）。

**交付物**
- `model_policy.yaml`：roles（planner/executor/reviewer/subagent）× tiers（fast/balanced/hard）× escalation triggers
- 纯函数路由器 `(stage, attempts, gate, budget_left) -> tier`
- `cost_ledger.jsonl`（`model_used` + `policy_version`）
- 预算前置拒绝
- 本地模型硬禁网（M3）

**验收目标**

| ID | 断言 | 负向用例 |
|---|---|---|
| A6-1 | 表驱动测试：同一输入 → 同一 tier（确定性） | 两次结果不同即失败 |
| A6-2 | 升级只在显式 trigger（门禁阶段 / 连续失败≥2 / 上下文>80%）发生 | 无 trigger 越级即失败 |
| A6-3 | 超 `max_cost_usd` → 前置拒绝 + `budget_exhausted` 事件 | 先调用后拒绝即失败 |
| A6-4 | 每次 LLM 响应落 `model_used` 与 `policy_version` | 缺失即失败 |
| A6-5 | `local_only=true` 时任何外部端点调用被拒 | 发生外联即失败 |

**明确不做**：权重微调、训练数据配比复现（洁净室红线）。

---

### G7｜长时程、多并发与双平面（P2，前置：G1、G3、G4、G5）——**进行中（13/15；A7-1 与 A7-5 待收口）**

> **实施记录（2026-11-26）**：三段交付——soak 工具链（P-160）、编排评测 dry-run（P-162，OB-1..OB-5）、漂移护栏（P-167，FA-1..FA-3）；异构复审四轮（P-161/163/165/168）与登记审计（P-169）。并发/双平面段：P-172 交付 A7-2/3/6/7（准入槽、预算前置拒绝、inflight 限流、ops 视图、Runbook 机制演练），P-173 交付 A7-4（registry 主备双副本 + 轮转回放验收），P-174 修复 `run_id` 稳定性并完成 B 站部署与两阶段启动。已过 **13/15**：FA-1..3、OB-1..5、A7-2/3/4/6/7；**开放 2**：A7-1（72h field run，基线已过 Stage 9，Stage 10-12 待验收）、A7-5（机制演练 0.34s 通过，独立新人盲测 U-172-1 未做）。现场阻塞修复（不计入 106 项）：P-177 Stage 9 fanout/抽取/幂等、P-178 Stage 10 截断容错与出口门。

**目标**：从"单机单任务"走到"可长时间无人值守、多任务隔离、双平面一致"；并让编排能力可测。

**来源映射**：R-05 R1 的 72h soak + R4；R-03 M5 双平面；本次 FA（漂移护栏）与 OB（编排评测）。

**交付物**
- 72h soak 脚本与报告模板
- 多 run 并发（独立目录、独立租约、独立沙箱）
- 双平面（科研/生产）同 `ClaimStatus` 校验
- 跨 run 事件归档策略（承接 G1 的单 run 滚动与体积上限）
- Runbook + 观测看板（重启次数、恢复耗时、失败阶段分布）
- 并发准入（`max_concurrent_attempts` + `max_inflight_llm_calls`）
- 漂移护栏（FA-1..FA-3）
- `experiments/arc_bench/orchestration/`（OB-1..OB-5，可选）

**验收目标**

| ID | 断言 | 负向用例 |
|---|---|---|
| A7-1 | 72h 内 ≥3 次进程重启，最终收敛到同一终态 | 任一次无法收敛即失败 |
| A7-2 | 并发 N 个 run：目录/租约/沙箱互不串扰 | 出现跨 run 写即失败 |
| A7-3 | 双平面同一 claim 的 `ClaimStatus` 一致 | 不一致即失败 |
| A7-4 | 事件日志轮转后仍可按 `run_id + seq` 完整回放 | 归档后缺口即失败 |
| A7-5 | Runbook 演练：新人按文档可在 30 分钟内完成一次恢复 | 需口头指导即失败 |
| A7-6 | 超过 `max_concurrent_attempts` 时排队而非 OOM；超预算前置拒绝 | 来多少起多少即失败 |
| A7-7 | worker slot 在启动前同步预留；HITL 唤醒可用 1 个优先槽位 | 人工消息被批量任务饿死即失败 |
| FA-1 | 无关主题的 analysis → `PAUSED` | 漂移却 DONE 即失败 |
| FA-2 | `rq_cos=0.8`、`unsupported=0.1` → 正常 DONE | 正常结果被误拦即失败 |
| FA-3 | 已批准 `scope_change` 的 PIVOT → 不触发 | 合法 PIVOT 被拦即失败 |
| OB-1 | 15 任务 × 3 框架 dry-run 可复现；gold ≥10/12，单发基线 ≤7/12 | 单发基线接近 gold 即失败 |
| OB-2 | dummy adapter 经 `run_baseline.py` 产出 submission/judge_result | 需改现有 runner 即失败 |
| OB-3 | 串行却声明并行 → 委派 0 分 + 总分 0 | 虚报并行得分即失败 |
| OB-4 | 超预算落 `budget_exceeded` | 静默截断即失败 |
| OB-5 | 删除全部散文后分数变化 <0.05 | 分数依赖写作即失败 |

---

### G8a｜研究计划基础（P1，前置：G3）——**已完成（P-152，2026-11-24）**

> **实施记录**：`researchclaw/plan/` 交付 `research-plan/1` schema、V1–V12 校验、`plan/` 三件套原子存储与 Stage 2/7/8/9/14 接入；A8a-1..4 全过，CHECKLIST **34/34**，21 条新用例。G8b 未做。

**目标**：把"研究计划"从散文变成可校验、可存储、可追溯的任务图；不做自由 planner。

**来源映射**：[research-plan-design.md](docs/research-plan-design.md)。

**交付物**
- `ResearchPlan v1` schema + `validate_plan()`（12 条规则）
- `plan/plan.v1.json`、`index.json`、`plan_events.jsonl`
- Stage 2 写入 + Stage 7/8/9/14 节点生成
- `experiment` 节点与 `exp_plan.yaml` 双向一致
- `plan_digest` 可复算

**验收目标**

| ID | 断言 | 负向用例 |
|---|---|---|
| A8a-1 | Stage 2 产出合法 `plan.v1.json`：schema、DAG 无环、`owner_stage ∈ 1..23` | 缺 acceptance、有环、`owner_stage=99` → 拒绝 |
| A8a-2 | `experiment` 节点有 metric/dataset/baseline，且与 `exp_plan.yaml` 一致 | plan 3 条件、exp_plan 2 条件 → Stage 9 拒绝 |
| A8a-3 | 预算求和 ≤ run 预算；深度 ≤3、扇出 ≤8、节点 ≤40；statement 不重复 | 41 节点或重复节点 → 拒绝 |
| A8a-4 | `plan_digest` 可复算；手改 plan 未重算 → 拒绝 | digest 不符仍通过 → 失败 |

**决策闸门**：节点上限 40、深度 3 是否合适（Q15）。

---

### G8b｜计划演进（P2，前置：G8a）——**已完成（P-156，2026-11-25）**

> **实施记录**：`researchclaw/plan/` 交付 `ledger.py`（五问账本 + 循环检测）、`replan.py`（版本化重规划 + done 保护 + `plan_goal_change` 审批 + 四类 diff）、`decompose.py`（ADaPT 懒惰分解 + 触发证据 + 形状上限）、`search.py`（预算内候选搜索）；`store.py` 版本化 `plan.v{n}.json`，Stage 15 写 ledger / 请求重规划，Stage 9 写 `plan/search.json`。A8b-1..4 全过，CHECKLIST **33/33**，27 passed，回归 228+113 passed。Q15/Q16 仍 provisional；LLM 自动重规划节点未做。

**目标**：让计划可重规划、可懒惰分解、可局部搜索，且不重跑已完成工作。

**交付物**
- Progress Ledger（Magentic-One 五问）
- 版本化重规划（`preserve_completed`、diff、人工批准）
- ADaPT 式懒惰分解（失败/歧义才拆）
- Stage 9 局部树搜索（仅实验方案空间）

**验收目标**

| ID | 断言 | 负向用例 |
|---|---|---|
| A8b-1 | 重规划保留 `done` 节点，不重跑 | 重跑已完成节点 → 失败 |
| A8b-2 | 目标变更必须人工批准 | 未批准就改 `goal` → 拒绝 |
| A8b-3 | 每次重规划 version+1，且有 added/removed/changed/preserved diff | 原地改 plan → 拒绝 |
| A8b-4 | Progress Ledger 能识别循环；懒惰分解只在失败/歧义触发；Stage 9 搜索受预算约束 | 空转仍报进展、或一上来全量拆分 → 失败 |

**决策闸门**：`max_versions=3` 与预算阈值（Q15/Q16）。

---

## 5. 跨阶段一致性套件（Conformance）

所有阶段共用一套"回归闸门"；每阶段结束时，**已生效成员**必须全绿：

| ID | 套件 | 覆盖 | 生效起点（成员全部落地后） |
|---|---|---|---|
| C-1 | 事件链与回放 | I-2、A1-1、A1-2、A1-6、A7-4 | G1 |
| C-2 | 幂等与续跑 | I-3、A1-3..A1-5、A1-7、A1-9..A1-12、A7-1 | G1 |
| C-3 | 证据复算与血缘 | I-4、A3-1..A3-4、A3-6..A3-8、A5-5、AN-1..AN-6 | G3 |
| C-4 | 边界、配额与密钥 | I-5、A1-8、H-6..H-8、A4-2、A4-3、A4-7..A4-9 | G4 |
| C-5 | 契约与文档 | A0a-1..A0a-4、A0-1..A0-6、A2-1 | G0b |
| C-6 | 路由确定性 | A6-1..A6-4 | G6 |
| **C-7** | **失败护栏（循环与漂移）** | **FC-1..FC-3、FA-1..FA-3** | **G7** |
| **C-8** | **计划契约** | **A8a-1..A8a-4、A8b-1..A8b-4** | **G8b** |
| **C-9** | **可信执行（G-1）** | **H-1..H-5** | **G-1** |

**生效与判红规则**：
- 成员所属阶段尚未完成 → 记 `N/A`，**不计红**；所属阶段完成后自动转为必绿。
- 成员生效点一律由**交付阶段**推导（v0.4 起不再使用行内箭头注记）；声明与差集的一致性由 `scripts/roadmap_coverage_check.py --check` 在 CI 强制。
- C-1/C-2/C-3/C-7/C-8/C-9 任一红 → **禁止发布**；
- C-4 红 → 禁止接入新工具与外部数据；
- C-5 红 → 禁止提交；
- C-6 红 → 回退到上一版 `model_policy`（G6 降为 P2 后该项默认不阻塞）。

**覆盖范围声明（P-005）**：C 套件只回归"已实现能力"，不追求对 106 条的穷举。未纳入任何套件的阶段出口共 **35 条**：`A2-2..A2-7`、`A4-1/A4-4/A4-5/A4-6/A4-10`、`A5-1..A5-4`、`A5-6`、`A5-7..A5-9`、`A6-5`、`A7-2/A7-3/A7-5/A7-6/A7-7`、`GQ-1..GQ-5`、`OB-1..OB-5`；这些在对应阶段 `RESEARCH.md` 登记后决定归属，本版不补齐。另 `A3-5` 为**有意 N/A**（H-4 前置，见 §4 G3），不计入未归属。不变量 **I-1（单一真值）** 暂无专属套件，其判据由 C-1/C-2 的一致性校验间接承载，归属待 G1 的 RESEARCH 登记。

### 5.1 验收执行矩阵（D-3，首批：G0a + G-1 共 12 条）

> 判定方式与测试路径为**计划目标**，在对应阶段开工时冻结（同 A2-3 口径）；G0a 各项以既有钩子/脚本的当前输出为准。

| ID | 判定方式 | 平台 | 证据落点 |
|---|---|---|---|
| A0a-1 | 既有钩子：dc_validator 对缺字段 fixture 退出码 1 | 本地 + CI | pre-commit 运行日志 |
| A0a-2 | spec_runner step-gate 缺 verify 事件退出码 1 | 本地 + CI | step-gate 输出 |
| A0a-3 | 会话审计：改动数 vs decision 事件数 | 本地 | session jsonl |
| A0a-4 | bootstrap 提交后 step-enforce 全绿 | CI | workflow 日志 |
| H-1 | pytest：`run-1.json` 含 `returncode`（wrapper/experiment 区分） | CI ubuntu-latest | tests/test_stage12_returncode.py |
| H-2 | pytest：`max_retries=0` 不重试 / `=2` 最多 3 次 | CI | tests/test_stage_retries.py |
| H-3 | pytest：Stage 20/23 门禁报告含 claim 校验结果 | CI | tests/test_claim_verifier_wiring.py |
| H-4 | pytest：检索降级 → `retrieval_degraded=true` | CI | tests/test_retrieval_degraded.py |
| H-5 | pytest：`completed + rc≠0` → FAILED（FB-1..3 变异） | CI | tests/test_forged_execution_guards.py |
| H-6 | pytest：子进程 env 断言无密钥 | CI | tests/test_env_allowlist.py |
| H-7 | pytest：`safe_join` 四类逃逸全拒 | CI | tests/test_safe_join.py |
| H-8 | pytest：非白名单 Origin 被拒；默认无 `*` | CI | tests/test_cors_default.py |

---

## 6. 顺序与并行建议

```
G0a → G-1 → G0b ─┬→ G1 ─┐
                 └→ G2 ─┴→ G3 ─┬→ G4 ─┐
                               ├→ G5 ─┼→ G7
                               ├→ G6 ─┤（可选，P2）
                               └→ G8a → G8b（P1→P2）
```

- **必须串行**：`G0a → G-1 → G0b → G2 → G3`。急救必须先于完整治理；契约与门禁必须先于脊柱。串行约束**完整路线**；§1 最小集路径不受此限（其 N/A 语义见 §1）。
- **可并行**：G1 与 G2（不同目录、不同测试集），都在 G0b 之后启动。
- **已收口**：G4 / G5 / G6（P1/P2）、G8a（P-152）、G8b（P-156）；G7（P2）进行中——soak 工具链 / 编排评测 / 漂移护栏三段已交付（P-160/P-162/P-167）。
- **G8b 依赖 G8a**：先有可校验的计划对象，再谈重规划与懒惰分解。
- **G7 最后**：需要 G1 的恢复、G4 的沙箱、G5 的知识；**不再依赖 G6**。
- **如果只能做三件事**：`G0a → G-1 → G3 最小集`（= §1 定义的最小契约：可信急救 + 事件链最小集 + ClaimRecord 契约），即可让"不产出假结果"成立。
- **G7 三段交付后的下一批**：并发/双平面段（A7-2/3/5/6/7 + 跨 run 归档 + Runbook/看板 + 并发准入）；随后 72h field run（A7-1/A7-4 正式验收）与校准批（U-162-7 / U-167-5）；承接登记表 high 项（O-165-3/O-165-6）随下一批 orchestration/任务语料触碰走；当前无 P1 批次。

**每阶段的硬出口**：本阶段验收项全绿 + C 套件中**已生效成员**全绿 + 下一阶段前置的 `spec/` 四文档已齐。

---

## 7. 尚未裁决的 20 项

| # | 问题 | 影响阶段 | 默认建议 | 状态 |
|---|---|---|---|---|
| Q1 | Python 双轨（3.11 内核 + 3.12 子进程）还是统一 3.12 | G2 | **双轨 B** | **已裁决（B 双轨，P-042；3.11 内核实跑 94 文件 0 语法失败）** |
| Q2 | Lean 是否作为安装前置 | G2 | **否，可选 Tier-3** | **已裁决（B 最小 vendor + sidecar + Lean 可选；许可证与第三方审计均已关闭：P-043/P-044）** |
| Q3 | Spec "touch = migrate" 是否立即生效 | G0b | 新文档立即，存量入 grandfather | **已裁决（B 基线+棘轮，P-019/P-020，2026-11-10）** |
| Q4 | Embedding 后端（OpenAI / sentence-transformers / TF-IDF） | G5 | 默认本地，缺失即降级并标记 | **已裁决（A 复用 API→SBERT→TF-IDF 回退链，P-154）** |
| Q5 | R1 后端：纯文件 + supervisor vs SQLite WAL | G1 | **先纯文件**，压测后再评估 | **已裁决（A 纯文件，P-026；依据 P-025 五步法）** |
| Q6 | KG 扩词表 vs 外包外部 KG 服务 | G5 | 先扩词表（6→14），外包留接口 | **已裁决（A 本地扩到 17 类 + 外部接口，P-154）** |
| Q7 | Paper 首批范围（全部 2,487 还是子集） | G5 | 先 500 条高置信度做闭环 | **已裁决（A 首批 500 条，P-154；全量后续）** |
| Q8 | 沙箱默认档（local / docker / 托管） | G4 | 开发 local，生产 docker | 待确认 |
| Q9 | 事件保留期（30 天 / 永久） | G1/G7 | 30 天 + 归档摘要永久 | **已裁决（热30/归档365/摘要永久，P-026）** |
| Q10 | MCP 协议版本对齐（SDK 2.x vs 2026-07-28 规范） | G4 | 开工前做兼容矩阵 | 待确认 |
| **Q11** | G0a/G0b 的切分边界（4 道激活钩子是否足够） | G0a/G0b | 4 道足够（dc/step/console/rework）；G0b 再补 m7/repo/blackbox | **已实施确认（P-021）**：G0a 4 道、G0b 6 必需 + 3 守卫 |
| **Q12** | G6 降为 P2 是否可接受（固定模型 vs 分层路由） | G6 | 可接受；先用预算上限 | **已裁决（P-158：接受 P2 + 默认单层，分层 opt-in）** |
| **Q13** | 漂移护栏阈值（`rq_cos=0.35/0.45`、`p_only=0.5`） | G7 | 经验值，需 ARC-Bench 校准 | **provisional（P-167 采用经验初值 + `ARC_DRIFT_*` 环境覆盖；校准=U-167-5）** |
| **Q14** | ArtifactNode 覆盖范围（全阶段 vs Stage 12-14/20/23） | G3 | 先覆盖实验与证据链相关阶段 | 待确认 |
| **Q15** | 研究计划 `max_versions`（默认 3）与节点上限（40） | G8a/G8b | 先用 3 / 40，按 ARC-Bench 校准 | **provisional（P-152 采用 3 / 40）** |
| **Q16** | 懒惰分解触发阈值（失败 2 次 / 预算 50% 且 done<30%） | G8b | 先用经验值，需校准 | 待确认 |
| **Q17** | 默认后端：API-first 还是 ACP 优先（决定审计粒度） | G-1/G1 | **已裁决（2026-11-10，P-012/P-013）：API-first；CLI 为显式 opt-in；ACP 仅 LLM 层；高审计 run 禁用非 API 后端** | **已裁决** |
| **Q18** | vendor 供应链与语料 pin（仓库 / commit / 许可证 / 校验和） | G2/G5 | SLSA L1 式 provenance + Croissant 四字段（name/version/hash/license） | **已裁决（2026-11-08，P-006）：L1 清单** |
| **Q19** | API 默认认证收紧（`auth_token=""` 且 `host=0.0.0.0`） | G-1 | 本地默认 127.0.0.1，绑定非回环地址时强制 token（OWASP API2） | **已裁决（2026-11-08，P-006）：回环默认 + 强制 token** |
| **Q20** | 预算字段统一（`hitl.cost_budget_usd` vs `cli_agent.max_budget_usd`，默认值不一致） | G6/G-1 | **分层账本**：`run_budget_usd` 为唯一 run 账本；`cli_agent.max_budget_usd` 降为单次 CLI 调用派生上限；`LLMClient.chat` 前置检查（不合并字段） | **已裁决（2026-11-08，P-006）：A′ 分层** |

> 规则：未裁决项**不得进入对应阶段**；可用默认建议先行，但必须在 `spec/` 的决策流中记录为 `provisional`。

---

## 8. 风险与红线

| 风险 | 触发信号 | 处置 |
|---|---|---|
| 双真值 | 事件日志与 checkpoint 不一致 | I-1；启动一致性校验 |
| 过度工程 | 一上来接 Temporal/Celery/Redis | G1 禁止；压测后再评估 |
| 幂等假实现 | 只比文件名不比内容 | 必须 `inputs_digest`，part 级也要 |
| 沙箱"看起来隔离" | 只有 `--rm`，无配额/网络策略 | A4-2/A4-3 进 CI |
| 权限粒度失控 | 全部 `approval=always` | 按 risk 分级 |
| 模型分层破坏复现 | 同 run 两次模型不同 | 落 `model_used` + `policy_version` |
| 洁净室污染 | 参考了泄露源码/私有接口 | 只读公开资料；规格与实现分离评审 |
| 知识"假装有全文" | K4 未完成却引用全文 | A5-7 硬拒 |

**红线**：不抓私有 API、不逆向二进制、不复制 UI 资产/文案、不复现权重与训练配比、不把未证实的"11 天"当验收指标。

---

## 9. 外部锚点清单

### 9.1 标准与规范

| 锚点 | 用途 | 对应阶段 |
|---|---|---|
| WHATWG HTML §9.2（SSE / `Last-Event-ID`） | 断线补拉的唯一正确语义 | G1 |
| W3C PROV-O（PROV-DM） | 证据链可交换表达（Entity/Activity/Agent） | G2、G5 |
| JSON Schema 2020-12 | `ClaimRecord` / tool schema 版本化 | G2、G4 |
| MCP 2026-07-28 规范（tools capability） | 工具注册与发现 | G4 |
| LinkML | Textbook KG schema 扩展 | G5 |

### 9.2 开源参照

| 项目 | 借鉴点 | 阶段 |
|---|---|---|
| OpenRigor | fsync 事件日志、幂等键、`RUNTIME_RESTARTED`、完整回放 | G1 |
| OpenClaw | `connect` 首帧、`req/res + event` 信封、协议版本协商 | G1 |
| ClawGo | Secure execution / Identity+Permissions / Replay / Scheduling+Recovery 四象限 | G1、G4 |
| Claw Code / claurst | 洁净室"规格先行、实现独立"方法 | G0a/G0b 评审、G4 |
| Temporal / Restate | 确定性重放、journaled invocation、virtual object（仅对照） | G1、G7 |
| OpenHands | runtime 与 sandbox 解耦 | G4 |
| E2B / Daytona / Firecracker | 按 run 起沙箱、快照、强隔离三档 | G4、G7 |
| SQLite FTS5 / BM25 | Textbook 检索基线 | G5 |

### 9.3 学术参照

| 锚点 | 用途 | 阶段 |
|---|---|---|
| arXiv 2609.00006《Harness Engineering: … Eleven Systems》 | harness 解剖框架，校准"四层"拆解 | G1、G4 |
| `arb-v2-decisions` §3（AR-01..08） | 学术八条的机械判据 | G2 |
| `academic-reasoning-base-fusion` 的 A/B/C、E1–E5、T1–T4 | 词表不改 | G2 |
| Kosmos（arXiv 2511.02824） | 逐句引用到代码/文献；长跑后复核 | G3、G7 |
| Robin（arXiv 2505.13400） | 独立模型 pairwise judge；实验闭环 | G3 |
| ScienceClaw + Infinite（arXiv 2603.14312） | 内容哈希 + 父 ID 的 artifact DAG | G3 |
| SwarmBench（arXiv 2608.30661） | 分解/委派/聚合三维度评测 | G7 |
| MLR-Bench（arXiv 2505.19955） | "合成/占位数据冒充真实执行"的失败模式 | G-1 |
| From Copilots to Colleagues（自主研究综述） | L1–L5 分级，用于 ARC 自我定位 | G0a |

---

## 10. 一页纸总结

1. **先最小治理**（G0a）：4 道钩子即可（dc/step/console/rework），不要用 6 道钩子阻塞急救。
2. **再做急救**（G-1）：4 个"配置幻觉/死代码/缺字段" + 3 个安全洞 + 伪造执行护栏。
3. **再立真值**（G1/G2）：事件可回放 + 证据可判定。
4. **后立闭环**（G3）：claim 端到端 + ArtifactNode 血缘 + 循环护栏。
5. **再扩能力**（G4/G5）：工具边界、知识接入；G6 模型分层可选。
6. **最后规模化**（G7）：72h、并发、双平面、编排评测、漂移护栏。
7. **规划对象已补**（G8a，P-152）：计划对象与校验已落地；G8b 的重规划与懒惰分解仍为 P2。
8. **任何阶段都不许破坏 I-1..I-5**。

> 一句话：**G0a 立规矩，G-1 止血，G1/G2 立真值，G3 立闭环，G4/G5 立能力，G8a 立计划，G7 立规模，G8b 补演进；G6 退居可选。**

---

## 11. 依据文档（2026-11-06 专项调研）

| 文档 | 内容 | 并入 |
|---|---|---|
| [clawsgo-research-orchestration-landscape.md](clawsgo-research-orchestration-landscape.md) | 编排能力画像、开源案例、ARC 落档核查 | 全局背景 |
| [orchestration-capability-matrix.md](docs/orchestration-capability-matrix.md) | 6 维 × 8 系统矩阵、证据缺口、采用/拒绝清单 | G3/G4 设计输入 |
| [artifact-node-evidence-ref-design.md](docs/artifact-node-evidence-ref-design.md) | `ArtifactNode v1` + PROV-O 映射 + AN-1..AN-6 | **G3** |
| [grounded-qa-backend-design.md](docs/grounded-qa-backend-design.md) | 可选 Grounded QA + GQ-1..GQ-5 | **G5** |
| [orchestration-benchmark-plan.md](docs/orchestration-benchmark-plan.md) | 15 任务编排评测 + OB-1..OB-5 | **G7** |
| [failure-guards-design.md](docs/failure-guards-design.md) | 三道护栏 + FA-1..FC-3 | **G-1/G3/G7** |
| [dsh-superagent-absorption-analysis.md](dsh-superagent-absorption-analysis.md) | DSH 原型的运行时机制与 A1-10..A7-7 增量 | **G1/G3/G5/G7** |
| [research-plan-design.md](docs/research-plan-design.md) | `ResearchPlan v1` + 12 条校验 + 版本化重规划 + A8a/A8b | **G8a/G8b** |
| [arc-runtime-backend-audit-20261107.md](docs/arc-runtime-backend-audit-20261107.md) | 后端三形态、工具/上下文/记忆盘点、审计分层与 GAP-1..3 | **G-1/G1** |
| [arc-roadmap-gaps-review-20261107.md](docs/arc-roadmap-gaps-review-20261107.md) | P-004 独立复核（主张全部成立 + F-1..F-8 修正） | **P-005 依据** |
| [arc-d1-d2-verdict-analysis-20261108.md](docs/arc-d1-d2-verdict-analysis-20261108.md) | D-1/D-2 三方案七维对比、外部锚点与建议（裁决 A/C） | **G-1/G2/G3** |
| [arc-g1-readiness-research-20261108.md](docs/arc-g1-readiness-research-20261108.md) | H-1..H-8 现状复核与测试方案、Q18/Q19/Q20 七维对比与裁决建议 | **G-1** |
| [spec/arc-cli-agent-wiring/](spec/arc-cli-agent-wiring/)（P-011..P-013） | CLI 代码代理接线断裂、R-3 统一接缝、U-3/U-5 收口 | **G-1/G1** |
| [spec/arc-belief-revision-propagation/RESEARCH.md](spec/arc-belief-revision-propagation/RESEARCH.md)（P-014） | 回退/回写、外部信息多步传播、Saga/backjump/HARKing 锚点 | **G3/G-1** |
| [spec/arc-r3-engine-impact/RESEARCH.md](spec/arc-r3-engine-impact/RESEARCH.md)（P-015） | R-3a/b/c 分层、Saga/Temporal/DAG/自动闭包影响面与触发条件 | **G1/G3/G7** |
| [spec/arc-g0b-governance-base/RESEARCH.md](spec/arc-g0b-governance-base/RESEARCH.md)（P-017） | G0b 六项验收缺口、路径迁移/钩子组成/Q3/统计/CI 方案 | **G0b** |

**四个已核实的急救事实**（对应 H-1..H-4）：

1. Stage 12 的 `run-1.json` 未写 `returncode`（`_execution.py:575-585`）。
2. stage 级 `max_retries` 在 `contracts.py` 有定义但无消费点。
3. `ClaimVerifier` 除测试外无调用点。
4. `retrieval_degraded` 代码中不存在。

**两处证据修正**：

- "8/10 伪造执行"出自 MLR-Bench（arXiv 2505.19955，NeurIPS 2025 D&B），非 RE-Bench；且为 LLM 评审判定。
- Kosmos 没有"运行越久漂移越强"的量化结论，只有"把统计显著误当科学价值"的自述；长跑更易漂移是推断，已在护栏设计中标注。

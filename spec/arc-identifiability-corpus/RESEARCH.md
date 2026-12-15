---
id: arc-identifiability-corpus-RESEARCH
type: design
version: 1.0
status: verified
date: 2026-12-16
depends: [arc-identifiability-preflight-findings-RESEARCH]
upstream: arc-identifiability-gates-and-forced-tooling-RESEARCH
---

# 调研：不可识别语料 16 例（B-42 G-E 落地）

> **Spec 步骤**：T1（新增 `tools/` 与 `scripts/` + 测试）。
> **来源**：[findings §12](../arc-identifiability-preflight-findings/RESEARCH.md#12-g-e-标定语料与断言集e-e1e-e3)（规格）、[B-42 §9.2](../arc-identifiability-gates-and-forced-tooling/RESEARCH.md#92-q-3--r-1--r-3-裁决2026-12-15-第二轮修订p-353-取证后)（Q-3′ 标定要求）。
> **任务**：P-360。

## 1. 问题

findings §12.2 定下语料规格（6 族 / 16 例 / 11 正 + 4 负 + 1 clean），但**语料本身不存在**，导致：

- B-42 实施缺少可离线跑的正负例（U-11 登记的实施前置之一）。
- Q-3′ 的 kill criteria（编造漏检率 = 0）无数据可标定。
- findings §12.3 的标定协议第 1 步「在 §12.2 语料上跑检查」无法执行。

## 2. 已核事实

| 事实 | 锚点 |
|---|---|
| 现有 `tools/gate_replay/corpus/` 6 例**全为 Stage 10 域**，无不可识别语料 | `tools/gate_replay/corpus/*/expected.json` |
| findings 规定复用该目录形态（`architecture_spec.json` + `expected.json` + `files/`） | [findings §12.2](../arc-identifiability-preflight-findings/RESEARCH.md#122-e-e2-语料规格) |
| 声明 schema 已定（problem / hypotheses / design / implementation 四类） | [findings §9.2](../arc-identifiability-preflight-findings/RESEARCH.md#92-e-d1-声明-schema-草案四类均不入运行时) |
| 校验码族已定（10 条） | [findings §9.3](../arc-identifiability-preflight-findings/RESEARCH.md#93-e-d2-交叉验证规则每条须机械可判) |

## 3. 关键判断：形态偏离与理由

findings §12.2 要求复用目录形态，但**当前没有 identifiability 校验器**消费 `files/`。若按目录形态建 16 个 case，会产生约 40 个暂时无人读取的文件。

本批改为**单表语料**：`tools/identifiability_corpus/corpus.json`（16 例，含 `declaration` 与 `expected_codes`）。理由：

| 理由 | 说明 |
|---|---|
| 无消费者 | 校验器属 B-42 实施；先锁定规格，避免建死文件 |
| 可机读 | 单表即可被未来的参数化测试逐例消费 |
| 可展开 | 需要真实 `files/` 时按 case 拆目录，`id` 已可作目录名 |
| 偏离可见 | 已在 `corpus.json` 的 `mapping_note` 中显式声明 |

## 4. 外部依据

| # | 来源 | Layer | 用途 |
|---|---|---|---|
| S-1 | [findings §12.2 / §12.3](../arc-identifiability-preflight-findings/RESEARCH.md#12-g-e-标定语料与断言集e-e1e-e3) | T1（仓内） | 族划分、正负例数量、标定协议 |
| S-2 | Morris 2019（DOI 10.1002/sim.8086） | T1 | 语料按 aims / DGM / estimands / 性能度量分层 |
| S-3 | van den Burg 2022（arXiv:2003.06222） | T1 | 多人标注 + 多真值；本批在 `ground_truth` 中带 `annotator` 与 `ambiguity_rule` |
| S-4 | Benjamini & Hochberg 1995（DOI 10.1111/j.2517-6161.1995.tb02031.x） | T1 | 正负例比例影响误报判定，故必须保留负例 |

## 5. 非目标

- 不实现 identifiability 校验器（B-42 实施批）。
- 不做阈值标定（需校验器先存在）。
- 不改 `tools/gate_replay/` 既有 6 例。
- 不接入 CI hook（由测试调用自检器即可）。

---
id: arc-identifiability-corpus-IMPLEMENTATION
type: design
version: 1.0
status: verified
date: 2026-12-16
depends: [arc-identifiability-corpus-DESIGN]
upstream: arc-identifiability-corpus-DESIGN
---

# 实施：不可识别语料 16 例

> **Spec 步骤**：T1。

## 1. 交付物

| # | 文件 | 内容 |
|---|---|---|
| 1 | `tools/identifiability_corpus/corpus.json` | 16 例语料（6 族 / 11 正 / 5 负含 clean）+ 10 条码封闭集 + `mapping_note` 登记形态偏离 |
| 2 | `scripts/identifiability_corpus_check.py` | 结构自检器（C-1..C-6，纯函数 `check()` + CLI，exit 0/1/2） |
| 3 | `tests/test_p360_identifiability_corpus.py` | 9 例：自检通过 / 规格计数 / 族码登记 / 缺字段 / 正例空码 / 负例有码 / 未登记码 / 计数漂移 / 族极性漂移 |

未改动：`tools/gate_replay/` 既有 6 例、`researchclaw/` 任何运行时、任何门禁与 evidence 语义。

## 3. 形态偏离登记

findings §12.2 要求复用 `gate_replay` 目录形态；本批改为单表 JSON。偏离理由与展开路径见 [RESEARCH §3](RESEARCH.md) 与 `corpus.json` 的 `mapping_note`。

## 4. 读数

| 项 | 结果 |
|---|---|
| 自检器 | `cases=16 positive=11 negative=5 families=6 violations=0`，exit 0 |
| 定向测试 | `tests/test_p360_identifiability_corpus.py` **9 passed**，0.14 s |
| 依赖 | 零新增第三方依赖 |

## 5. 与 findings §12.3 的关系

语料是标定协议的**第 1 步输入**（「在语料上跑检查，记录漏检与误报」）。第 2 步（混淆矩阵）与第 3 步（kill criteria）需等待 identifiability 校验器存在，即 B-42 实施批。本批只交付输入侧。

## 6. 回退

删除三个新增文件即可完全回退；无运行时引用、无配置项、无数据迁移。

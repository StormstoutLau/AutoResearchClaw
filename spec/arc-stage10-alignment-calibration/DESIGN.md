---
id: arc-stage10-alignment-calibration-DESIGN
type: design
version: 1.0
status: verified
date: 2026-12-01
depends: [arc-stage10-alignment-calibration-RESEARCH]
upstream: arc-stage10-alignment-calibration-RESEARCH
---

# 设计：Stage 10 Alignment 校准（P-249 / W3）

## 1. 决策

| ID | 决策 | 被拒替代 | 理由 |
|---|---|---|---|
| D-1 | A1 硬检查纯函数：topic 技术名、blueprint 声明符号、条件数、探针契约调用；任一失败直接 `misaligned`，不调用 LLM | 继续让 LLM 判断结构 | 结构事实可确定性判定 |
| D-2 | A2 证据包含 main.py 全文 + data/train/monitor 核心钩子函数体 + 其余文件签名，按 24k 字符预算截断 | 只给签名 | v3 的 `get_dataset` 无 return 只有看函数体才能发现 |
| D-3 | A3 使用 `build_reviewer_llm(config)`；`reviewer_model` 为空回退生成模型并记 `independent=false` | 同模型硬判 | 降低自我增强偏差 |
| D-4 | A3 严格 JSON：`verdict`（aligned/misaligned/unknown）+ 四维评分 + anchors + reason；解析失败/传输失败 → unknown | 缺省 aligned=true | 缺省放行是 P-240 直接原因 |
| D-5 | `stage10_alignment_judge` 默认 `warn`；`hard` 仅在 `stage10_gate_order_v2=True` 时生效并阻断；legacy 强制 warn | 直接上硬门 | E1 校准未通过前不能硬杀 |
| D-6 | v2 门顺序下最多 1 次定向修复，修复后重跑 A1/A2/A3；legacy 保留 2 次 | 保持 2 次重生成 | P-247 已取消整阶段重试，继续收窄修复成本 |
| D-7 | 写 `alignment_report.json` 并记 gate extra：verdict/independent/hard_failures | 只写日志 | 判官决策需可复算 |

## 2. 接口

```python
# researchclaw/pipeline/stage10_alignment.py
@dataclass(frozen=True)
class AlignmentReport:
    verdict: str
    hard_failures: list[dict]
    anchors: list[str]
    judge: dict
    independent: bool
    rubric_version: str
    evidence_digest: str

def hard_checks(topic, files, blueprint, exp_plan="") -> list[dict]: ...
def collect_evidence(files, blueprint=None) -> str: ...
def judge(topic, evidence, reviewer_llm, *, rubric_version=...) -> dict: ...
def decide(report, *, mode="warn") -> str: ...
def build_report(topic, files, blueprint, exp_plan, reviewer_llm, *, independent=False, mode="warn") -> AlignmentReport: ...
```

## 3. 行为

```text
Stage 10 alignment
  → A1 hard_checks
      失败 → misaligned（不调用 LLM）
  → A2 collect_evidence（main 全文 + 核心钩子函数体 + 签名）
  → A3 judge（独立 reviewer；unknown 优先）
  → build_report → alignment_report.json
  → warn：gate warn，继续
  → hard + gate_order_v2：FAILED + alignment_quality
  → misaligned：v2 下 1 次定向修复，重跑 A1/A2/A3
```

## 4. 非目标

- 不实现 W4–W6；不准备 E1 校准集与工具；不重放 B 站。
- 不改变 P-247 的 gate_report/exit_class 语义。

## 5. 验收

见 [RESEARCH §4](./RESEARCH.md) A-1..A-7；实现见 [IMPLEMENTATION](./IMPLEMENTATION.md)。

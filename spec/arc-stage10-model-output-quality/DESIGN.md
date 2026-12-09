---
id: arc-stage10-model-output-quality-DESIGN
type: design
version: 1.0
status: verified
date: 2026-12-09
depends: [arc-stage10-model-output-quality-RESEARCH]
upstream: arc-stage10-model-output-quality-RESEARCH
---

# 设计：Stage 10 生成侧契约与失败文件 best-of-2（B-39 / P-340）

## 1. 设计目标

在不改端点、不换模型、不改变 evidence 最终裁决的前提下，降低 Stage 10 候选本身的
不可用率：

1. **M1 契约优先生成**：每个文件生成时显式注入本文件必须定义的符号/签名、允许的本地
   导入白名单与入口模板要求，减少跨模块契约漂移（F-3）与入口契约失败（F-4）。
2. **M2 失败文件 best-of-2**：只对机械判据已判定失败的文件再采样一次，用现有
   `validate_code` + `validate_stage10_candidate` 选择第一个通过者，降低
   `Repair rejected` / `Repair produced no usable`（F-1/F-2）。
3. **M3 入口模板兜底**：入口第一次 LLM 重写被拒后，先用现有
   `synthesize_entrypoint` 模板，再决定是否发起第二次重写（F-4）。

**非目标**：不改端点能力（语法约束解码）、不换模型、不引入 LLM-as-judge、不承诺语义
正确；M4 有界工具增强依赖 B-35，本批不实现（只登记边界）。

## 2. 设计依据

| 依据 | 设计决策 |
|---|---|
| RESEARCH §4 推荐 B：契约优先 + 失败文件 best-of-N | P-340 实施 M1/M2/M3，M0/M4 留在后续 |
| B 站 p338：`truncated` 18、`Syntax error` 4、跨模块缺失、入口反复失败 | 生成侧注入与失败后小 N 采样，而非再加后验门禁 |
| 现有 `declared_symbols` / `signature_mismatches` / `symbol_contract_block` | M1 直接复用，不新建契约解析 |
| 现有 M1 preflight + M3 事务 | M2 的选择判据只复用它们，不改变语义 |
| 现有 `synthesize_entrypoint` 已能生成可执行 driver | M3 只调整调用时机，不新增模板 |
| RESEARCH §2.5 / §6.1：Aider repo map 可借用、语法约束解码推迟 | M1 用确定性符号表，不引入 tree-sitter |

## 3. 架构设计

### 3.1 模块划分

| 模块 | 职责 | 输入 | 输出 |
|---|---|---|---|
| `researchclaw/pipeline/codegen_evidence.py` | 新增 `file_generation_contract_block`：确定性生成单文件契约文本 | 蓝图、文件名、允许的本地模块、已生成代码、metric | 有界文本块 |
| `researchclaw/pipeline/code_agent.py` | 在逐文件生成 prompt 中注入契约块；入口首次失败后先试模板 | 蓝图/文件规格/依赖 | 更受约束的 prompt、入口代码 |
| `researchclaw/config.py` | 新增 `stage10_repair_best_of`（默认 2，范围 1..3） | config data | 采样上限 |
| `researchclaw/pipeline/stage_impls/_code_generation.py` | 新增机械候选评估；失败时同轮再采样；入口首次失败后先试模板 | 修复候选、preflight | 接受/拒绝 + trace |
| `tests/test_p340_model_output_quality.py`（新增） | 覆盖 M1/M2/M3 的正例与反例 | — | — |

### 3.2 M1 契约块内容

`file_generation_contract_block(blueprint, file_name, *, allowed_local, generated, metric)`
只输出四类信息，总长有界（默认 2500 字符）：

1. **Declared symbols / signatures**：本文件必须定义的名字；有签名时按蓝图签名逐条列出。
2. **Allowed local imports**：本文件声明的依赖 + 已生成模块；每个模块给出可用符号。
3. **禁止项**：不得从白名单外的本地模块导入，不得调用白名单外的新跨模块符号。
4. **入口契约**（仅 `main.py`）：`python main.py` 无参数运行、`if __name__ == "__main__"`
   guard、打印含权威 metric 的 `METRIC_DEF` 行。

契约块在 `_build_single_file_prompt` 内拼接，因此 P-266 的上下文压缩重建 prompt 时
仍保留契约；只注入符号/签名/白名单，不注入蓝图全文（RESEARCH R-1）。

### 3.3 M2 失败文件 best-of-2

```
per-file repair round
        │
        ▼
sample 1 ──► mechanical assess ──► pass? ──► commit (1 sample)
        │ fail                         
        ▼
sample 2 ──► mechanical assess ──► pass? ──► commit (2 samples)
        │ fail
        ▼
count as unusable round (existing invalid_returns / no-progress logic)
```

机械判据（顺序固定，全部为现有函数）：

1. 非空且可解析（`_is_parseable`）；
2. 错误数不回退（`validate_code` 的 error 数，复用 `_repair_regressed`）；
3. 不引入新 preflight issue（`validate_stage10_candidate` + `new_issue_keys`）。

选择器不调用 LLM，不做语义评分。`stage10_repair_best_of=1` 时行为与 P-338 完全一致。

### 3.4 M3 入口模板兜底

- Stage 层 `_generate_entrypoint`：第 1 次 LLM 候选被拒后，先调用
  `synthesize_entrypoint(files, metric)`；候选通过 `_entrypoint_contract_issues` 且不丢
  蓝图声明符号时直接返回，否则才进入第 2 次 LLM 重写。
- CodeAgent `_generate_entrypoint_file`：同一时机调用模板，通过 `entrypoint_issues`
  即返回；否则保留原有第 2 次重试。
- 模板仍不可用时，Stage 层保留原有错误路径（不伪造入口）。

### 3.5 数据流与成本读数

- 每次 repair 请求写 `repair_trace(phase="repair_request")`，新增 `sample`、`samples`、
  `sample_elapsed_ms`。
- 被拒候选写 `repair_rejected` / `repair_rolled_back`，新增 `rejected_reason` 与
  preflight digest；接受写 `repair_accepted`，新增 `samples_used`。
- 额外调用只发生在失败路径，最多 `best_of - 1` 次/文件/轮。

## 4. 接口定义

```python
def file_generation_contract_block(
    blueprint: Mapping[str, Any] | None,
    file_name: str,
    *,
    allowed_local: Iterable[str] = (),
    generated: Mapping[str, str] | None = None,
    metric: str = "",
    max_chars: int = 2500,
) -> str: ...

def _assess_repair_candidate(
    fname: str,
    repaired: str,
    files: dict[str, str],
    blueprint: dict[str, Any] | None,
    metric: str,
    exp_dir: Path,
    *,
    truncated: bool = False,
) -> tuple[str, dict[str, Any]]:
    """("", meta) = accept; (reason, meta) = reject."""
```

`reason ∈ {"", "empty", "truncated", "invalid_python", "regressed",
"preflight_regression"}`。

## 5. 决策（含被拒绝方案）

| ID | 决策 | 被拒绝方案 | 拒绝理由 / 代价 |
|---|---|---|---|
| D-340-1 | 契约块追加到每文件 prompt，不改全局模板 | 把契约塞进 `generate_single_file` 模板必填参数 | 所有既有调用点都要改；追加块对压缩路径透明 |
| D-340-2 | 只注入符号/签名/导入白名单/入口要求 | 注入蓝图全文或依赖全文 | 加剧截断（RESEARCH R-1）；现有依赖代码已单独注入 |
| D-340-3 | best-of-N 只对失败文件、默认 N=2、上限 3 | 全量采样 / 默认 N=3 | 成本不可控；失败路径外采样没有证据支撑 |
| D-340-4 | 选择器只用 `validate_code` + preflight | LLM-as-judge / 生成测试 | 违反 A-4；测试生成成本高（RESEARCH §2.5） |
| D-340-5 | 入口模板在首次 LLM 失败后、第二次重写前尝试 | 只在最后兜底 / 完全用模板替代 LLM | 最后兜底已证明太晚（B 站两次重写均被拒）；完全模板会丢 `main.py` 声明符号 |
| D-340-6 | 不实现 M4 工具循环 | 本批接入 tool calling | 端点未验证 + 依赖 B-35；有成本/死循环风险（A-10） |

### ADR-0010 三问

1. **放哪层？** Layer-1 生成/修复控制；不是工具层，也不是服务层。
2. **激活条件？** M1 每次逐文件生成自动启用；M2 仅在机械判据失败后启用；
   M3 仅在入口首次重写失败后启用。
3. **未激活副作用 = 0？** M2 在 `best_of=1` 时与 P-338 完全一致；M3 只在首次失败后
   改变顺序；M1 只增加有界文本，不新增调用/依赖/进程。

## 6. 边界

- **职责外**：不判断生成内容的研究语义；不改变 evidence 失败裁决；不合并修复循环。
- **能力边界**：机械判据通过不代表语义正确；入口模板只覆盖 `main/run/train` 等既有
  入口函数，未覆盖时仍走 LLM。
- **兼容边界**：`repair_trace` 只追加字段；`stage10_repair_best_of` 默认 2 但可设 1
  完全回退；契约块无蓝图时返回空串，旧路径不变。

## 7. 回退点

| 变更 | 回退 |
|---|---|
| M1 契约块 | 删除 `file_generation_contract_block` 调用（prompt 恢复原样） |
| M2 采样 | `experiment.stage10_repair_best_of=1` |
| M3 模板时机 | 恢复为 LLM 两次尝试后再 `synthesize_entrypoint` |
| M2 trace 字段 | 删除新增 extra 键（旧读取方透明） |

## 8. Review（设计，独立 pass）

> `[自查·单视角]`（RULE-4）：文档完稿后独立复核。

- [x] 设计基于 P-339 已核事实与 B-39 A-1..A-10
- [x] 接入点均有代码锚点（code_agent 逐文件生成、`_generate_entrypoint`、
      per-file repair loop）
- [x] 替代方案 ≥2 且已否决（D-340-1..6）
- [x] M2 选择判据全部复用现有函数，无新依赖
- [x] 职责外 / 能力边界 / 兼容边界已区分
- [x] ADR-0010 三问已答
- [x] M4 明确不实现并给出依赖（B-35）

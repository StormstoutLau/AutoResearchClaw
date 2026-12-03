---
id: arc-stage10-signature-contract-RESEARCH
type: design
version: 1.0
status: verified
date: 2026-12-04
depends: [arc-gate-fail-closed-IMPLEMENTATION]
upstream: arc-gate-fail-closed-IMPLEMENTATION
---

# 调研：Stage 10 入口签名漂移与 P-279 登记

## 1. 背景

B 站 b19（P-271 部署后）Stage 10 在 2026-12-04 00:21 CST 失败，
`integration_probe` 报：

```text
train: TypeError: train_model() missing 2 required positional arguments:
'y_train' and 'config'
```

运行未进入 Stage 12，P-271 的 main.py 实际执行检查也未被触达。

## 2. 现场证据

| 事实 | 证据 |
|---|---|
| 蓝图声明 `train_model(config, dataset) -> tuple` | 站上 `stage-10/architecture_spec.json` |
| 生成 `models.py` 实际为 `def train_model(model, X_train, y_train, config)` | 站上 `stage-10/experiment/models.py` |
| 生成 `main.py` 调用 `train_model(model, dataset, cfg)` | 站上 `stage-10/experiment/main.py` |
| probe 按蓝图调用 `train_fn(config, ds)`，只检查位置参数数量 ≥2 | [integration_probe.py](../../researchclaw/pipeline/integration_probe.py#L951-L955) |
| symbol contract 只检查“符号是否存在”，不检查签名 | [codegen_evidence.py](../../researchclaw/pipeline/codegen_evidence.py#L542-L569) |
| `ensure_train_entry_contract` 只在 `train_model` 缺失时注入，不修复错误签名 | [codegen_evidence.py](../../researchclaw/pipeline/codegen_evidence.py#L393-L449) |

## 3. 缺口

1. **模块边界**：生成文件只要定义了同名函数就通过 symbol contract，
   参数列表与蓝图漂移不会被发现。
2. **调用点**：`main.py` 调用本地模块函数时不校验 arity，
   `train_model(model, dataset, cfg)` 这种 3 参调用可以穿过所有静态检查。
3. **探针**：train 步骤只按位置参数数量决定调用形态，失败信息不含实际签名，
   现场只能靠读生成代码定位。
4. **蓝图注入**：若规划侧已声明 `train_model` 但签名错误，现有注入逻辑直接返回，
   不会把声明归一化为 `(config, dataset)`。

## 4. 登记范围

| 批次 | 主题 | 优先级 |
|---|---|---|
| P-279 | Stage 10 入口签名契约 | P1 |

## 5. 非目标

- 不修改训练算法、模型结构或数值正确性。
- 不做跨模块数据流分析；只校验蓝图声明的模块级函数签名与 `main.py` 调用点。
- 不新增依赖，不改变 probe 的层分类与失败语义。

## 6. 验收（实施批）

| ID | 判据 |
|---|---|
| A-1 | 蓝图声明 `(config, dataset)`、实际 4 参时被判签名漂移 |
| A-2 | `main.py` 3 参调用被静态判红并触发定向修复 |
| A-3 | 修复后签名/调用一致时 Stage 10 继续 |
| A-4 | probe 对错误签名给出“实际签名 vs 蓝图契约”的错误 |
| A-5 | 定向测试与 Stage 10 相关回归全绿 |

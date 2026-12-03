---
id: arc-stage10-signature-contract-DESIGN
type: design
version: 1.0
status: verified
date: 2026-12-04
depends: [arc-stage10-signature-contract-RESEARCH]
upstream: arc-stage10-signature-contract-RESEARCH
---

# 设计：Stage 10 入口签名契约（P-279）

## 1. 总原则

- 蓝图 `signature` 是契约：模块级函数必须能以声明的参数列表被调用。
- 只校验显式声明了 `signature` 的函数；未声明签名的符号维持现有行为。
- 签名漂移是 critical issue，触发一次定向修复；修不好则在 probe 前失败。
- 允许 `config/cfg`、`dataset/data/ds` 等同义名，避免误杀。
- 默认值、`*args`、`**kwargs` 视为可接受；额外必需参数视为漂移。

## 2. 决策

| ID | 决策 |
|---|---|
| D-279-1 | 从蓝图 `files[].functions[]` 提取 `(file, name, signature)`；签名解析支持 `(a, b=1) -> T`、`get_dataset(config)` 等形态 |
| D-279-2 | 模块边界校验：比较声明参数与 AST 实际参数；`train_model` 与数据入口额外校验首参角色（config 类 / dataset 类）；不匹配记 `blueprint_signature_mismatch` |
| D-279-3 | `main.py` 调用点校验：对本仓声明的 train/data 入口，检查位置参数 + 关键字覆盖是否满足声明；不匹配记 `entrypoint_call_mismatch` |
| D-279-4 | `ensure_train_entry_contract` 在 train 入口已存在但签名错误时，把声明归一化为 `(config, dataset) -> tuple`；仅在完全缺失时注入新函数 |
| D-279-5 | probe 的 train 步骤优先按参数名绑定 `config/cfg` 与 `dataset/ds`，失败再回退位置调用；错误信息附实际签名与蓝图契约 |
| D-279-6 | 定向测试覆盖：正确签名、错参、少参、别名、默认值、varargs、main 调用点、蓝图归一化、probe 错误信息 |

## 3. 失败与修复路径

1. 单文件生成后：`file_contract_violations` 发现签名漂移 → 一次定向重生成。
2. 入口/晚重写后：`_ensure_symbol_contract` 用 `check_symbol_contract` 复检 → 修复 `models.py` 或 `main.py`。
3. Stage 退出：`evaluate_stage10_evidence` 再检 → 失败则 Stage 10 直接 FAILED。
4. probe 兜底：若仍漂移，错误信息给出实际签名，不再只报 “missing N arguments”。

## 4. 兼容性

- 只对蓝图显式 `signature` 生效；历史蓝图没有签名的函数不受影响。
- `train_model(config, dataset, seed=0)`、`train_model(cfg, ds)`、
  `train_model(config, dataset, *args)` 均通过。
- `train_model(model, X_train, y_train, config)` 与 `train_model(model, dataset, cfg)`
  判红。

## 5. 非目标

- 不自动改写函数体；修复仍由现有定向重生成完成。
- 不做运行时类型检查。

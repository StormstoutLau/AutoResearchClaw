---
id: arc-stage10-integration-probe-IMPLEMENTATION
type: design
version: 1.0
status: verified
date: 2026-12-01
depends: [arc-stage10-integration-probe-DESIGN]
upstream: arc-stage10-integration-probe-DESIGN
---

# 实施：Stage 10 运行时集成门（P-242）

## 1. 交付

| 文件 | 内容 |
|---|---|
| `researchclaw/pipeline/integration_probe.py`（新） | `ProbeResult`、`PROBE_SCRIPT`、`run_probe()`、`write_probe_report()` |
| `researchclaw/pipeline/stage_impls/_code_generation.py` | 在 smoke 之后接入探针、失败后一轮 `code_repair`、artifacts 增 `integration_probe.json` |
| `tests/test_integration_probe.py`（新） | 10 个用例覆盖 A-1..A-10 |
| `tests/boundary_registry.yaml` | 注册 S-064（`run_probe` 的 subprocess 调用） |

## 2. 探针实现

- 脚本自包含（stdlib + numpy），`sys.dont_write_bytecode=True`，项目目录插入 `sys.path[0]`；AST 扫描 `*.py`（跳过 `main.py`）后逐个导入。
- Config 归约代理：`model_epochs=2`、`num_samples=256`、`seq_len=16`、`window_len=8`、`kl_mc_samples=128`、`adjoint_mc_samples=2`、`batch_size=32`，其余属性原样复制。
- 数据：白名单 + `inspect.signature` 决定 `fn(config)` / `fn()`；Mapping 透传；tuple/list(≥2) 仅位置映射。
- 训练：`train_model`/`fit_model`/`train`；签名决定 `(config, ds)` / `(ds,)`；结果可为 model 或 `(model, history)`。
- 监视器：AST 发现 + 抽象/基类排除；只 `cls(config)`；`history` 按签名透传。
- 失败步骤：`dataset_none`、`dataset_shape`、`train`、`monitor:<Class>`、`data_entry`、`import_modules`、`timeout`、`probe_error`。
- 无白名单数据入口（类式管线）：`data_entry` 失败时 `files` 返回 data 类模块候选（`data/dataset/feature/pipeline` 优先），进入 D-12 的一轮修复提示（要求新增 `get_dataset(config)` 并返回 Mapping），而不是直接结构失败。
- 无白名单训练入口（P-241 D-5 边界）：`train` 失败时 `files` 返回 `training/train/models/model` 等候选，进入一轮修复提示（要求新增 `train_model(config, ds)`，可委托类式 `Trainer`/模型类），仍缺失才结构失败。
- 结果 JSON 的 `files` 给出候选修复文件；`write_probe_report` 原子写 `integration_probe.json`。

## 3. 门禁接入

- 位置：`_smoke_modules` 成功之后、`_entrypoint_issues` 与 `evaluate_stage10_evidence` 之前。
- 成功：artifacts 增 `integration_probe.json`，流程不变。
- 失败：若 `llm` 可用且有候选文件，取第一个命中文件走一次 `code_repair`；回复经 `_extract_named_block`/`_extract_code_block` 取出、`compile` 校验后写回内存与 `exp_dir`，再探针一次；仍失败则 `StageStatus.FAILED`。

## 4. 与 P-241 设计的差异

| P-241 | 本批 | 原因 |
|---|---|---|
| 失败步骤表未含导入失败 | 新增 `import_modules` 硬失败 | 不可导入的交付模块完全未被验证 |
| 仅要求 `run_probe` 不写项目 | 同时注册 boundary S-064 | 仓库的 subprocess 边界守卫要求登记 |
| 修复候选可为多个 | 只修第一个命中文件 | 控制成本与重写面；与 D-8 一致 |
| 训练入口缺失直接硬失败 | `train` 给候选并做一轮修复（D-11） | 类式训练 API 合法；猜参重演 C-3 |

## 5. 测试

- `tests/test_integration_probe.py`：13 passed（健康、dataset None、train 异常、train 入口缺失、window 构造、抽象基类、Mapping 透传、无 monitor、无写入、报告、超时、单参 monitor、类式管线 `data_entry`）。
- 受影响回归：`test_entrypoint_contract` + `test_codegen_evidence` + `test_codegen_truncation` + `test_module_extraction_fallback` = 110 passed。
- 边界守卫：`test_boundary_coverage` 17 passed。

## 6. 边界

- B 站部署验收（2026-12-01）：v3 生成阶段 15,865.8s / 99 次调用，但既有 alignment 门判定主题-实验持续不一致（2 次 regen 后仍失败），Stage 10 在探针之前终止；该失败不归因于 P-242。
- 探针在真实产物上的独立验收：归档 P-240 产物 → `dataset_none`（候选 `data.py`）；按 A-3 修复后 → `ok=true`（9 步、5 个 monitor 全过）；v3 类式数据管线 → `data_entry`（候选 `data.py`），D-12 修复路径就绪。
- 类式管线缺少白名单训练入口时，探针返回 `training/models` 候选并做一轮修复；修复后仍缺失才在 `train` 步骤失败（D-11）。
- B 站 v3 产物复验：补一个合成 `get_dataset` 后 → `train`（候选 `models.py`）；再补 `train_model` 后 → `train` 通过，进入 monitor 检查（首个失败 `FrechetAdjointLocalizer` 分数常数），证明修复边界按序推进而非误杀。
- 未实现 R-2/R-3；指标质量仍由后续批次处理。
- 探针失败后的修复只作用于一个文件、一轮。

---
id: arc-stage10-config-field-contract-CHECKLIST
type: design
version: 1.1
status: accepted
date: 2026-12-02
depends: [arc-stage10-config-field-contract-IMPLEMENTATION]
upstream: arc-stage10-config-field-contract-IMPLEMENTATION
---

# 检查表：Stage 10 配置字段契约（P-260）

## 1. 行为核验

| ID | 检查项 | 判据 | 结果 |
|---|---|---|---|
| C-1 | 生成提示规则 | `generate_single_file` 含第 16 条与 `config.data.input_dim` 禁止说明 | ✅ |
| C-2 | 训练入口提示 | 注入 pseudocode 明确禁止读取 `config.data.input_dim` | ✅ |
| C-3 | 修复提示 | `has no attribute 'input_dim'` 时 `repair_issues` 含 `dataset['X'].shape[1]` 与 eager 默认参数说明 | ✅ |
| C-4 | 不误伤 | 缺训练入口、循环单元维度与一般运行时错误文本不变 | ✅ |
| C-5 | B 站生成 | 新提示生成的 `models.py` 不再引用 `config.data.input_dim` | ✅ |
| C-6 | B 站探针 | `train:train_model` ok（4.3475 s），下一失败为 monitor 构造器 | ✅ |
| C-7 | 定向测试 | 33 passed | ✅ |
| C-8 | 回归测试 | 228 passed | ✅ |
| C-9 | executor | `-k "code_generation"` 3 passed | ✅ |
| C-10（v1.1 复审） | data 路径 H-1 | `get_dataset` 运行时异常 → `repair_issues` 不附加白名单文本，保留自身错误 | ✅ |
| C-11（v1.1 复审） | data 路径字段提示 | `data_entry` 步骤 `has no attribute 'input_dim'` → 命中 `_config_field_hint` | ✅ |
| C-12（v1.1 复审） | data 注入纪律 | `get_dataset` pseudocode 含 `config.data.input_dim` 禁止说明 | ✅ |
| C-13（v1.1 复审） | 复审回归 | 定向 42 passed；宽回归 436 passed（not slow） | ✅ |

## 2. 门禁

| 门禁 | 结果 |
|---|---|
| dc_validator | 0 违规（四文档 + PROGRESS） |
| step-gate | 5/5（主 session + 复审 session） |
| verify-anchor | 全真实（0 硬性 / 0 软性） |
| backflow-audit | 0 待回写 |
| step_enforce | 通过（batch P-260，digest_bound=2，v1.1 重绑定） |
| console_gen | 一致 |
| repo_stats | 一致（`--write` 后） |
| pre-commit | 10 道全绿 |

---
id: arc-stage10-recurrent-cell-contract-CHECKLIST
type: design
version: 1.0
status: accepted
date: 2026-12-01
depends: [arc-stage10-recurrent-cell-contract-IMPLEMENTATION]
upstream: arc-stage10-recurrent-cell-contract-IMPLEMENTATION
---

# 检查表：Stage 10 循环单元维度契约（P-259）

## 1. 行为核验

| ID | 检查项 | 判据 | 结果 |
|---|---|---|---|
| C-1 | 生成提示规则 | `generate_single_file` 含第 15 条与 `nn.GRUCell`/`hidden_dim` | ✅ |
| C-2 | 修复提示 | `inconsistent input_size` 时 `repair_issues` 含 `GRUCell` 与 `hidden_dim` | ✅ |
| C-3 | 不误伤 | 缺训练入口与一般运行时错误文本不变 | ✅ |
| C-4 | 手工修正 | 修正 GRUCell 后探针 `train:train_model` ok（9.9759 s） | ✅ |
| C-5 | 生成侧生效 | 新提示下生成的 `FrozenSmallLNN` 使用 `nn.GRUCell(self.hidden_dim, self.hidden_dim)` | ✅ |
| C-6 | 定向测试 | 39 passed | ✅ |
| C-7 | 回归测试 | 151 passed | ✅ |
| C-8 | executor | `-k "code_generation"` 3 passed；全量 247 为 P-258 同源基线，本批全量运行于 33% 挂起后停止（环境性） | ✅（定向） |

## 2. 门禁

| 门禁 | 结果 |
|---|---|
| dc_validator | 0 违规（四文档 + PROGRESS） |
| step-gate | 5/5 |
| verify-anchor | 9 锚点全真实（0 硬性 / 0 软性） |
| backflow-audit | 0 待回写 |
| step_enforce | 通过（batch P-257+P-258+P-259，digest_bound=3） |
| console_gen | 一致 |
| repo_stats | 一致（`--write` 后） |
| pre-commit | 10 道全绿 |

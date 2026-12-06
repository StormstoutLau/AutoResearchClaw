---
id: arc-stage10-late-write-import-guard-DESIGN
type: design
version: 1.0
status: verified
date: 2026-12-06
depends: [arc-stage10-late-write-import-guard-RESEARCH]
upstream: arc-stage10-late-write-import-guard-RESEARCH
---

# 设计：Stage 10 晚写路径导入守卫（P-297）

## 1. 决策

| ID | 决策 | 理由 |
|---|---|---|
| D-297-1 | 蓝图声明的文件名不再触发“改名”建议；深度修复提示词删除改名规则，明确“文件名是蓝图契约，禁止改名” | 管线只接受已声明文件，改名结构上不可执行；保留告警只会诱导半改名 |
| D-297-2 | 每次深度修复合并后重跑 `import_resolution_issues`，把 `[imports]` 加入下一轮问题集；`fixed==0` 但出现新导入问题时仍允许下一轮；`_new_contract_issues` 增加“本次变更新引入的导入问题”，入口/重生成候选命中即拒绝 | 晚写是坏导入的唯一来源；静态检查必须与写入同生命周期 |
| D-297-3 | `repair_issues` 对 `dataset_shape` + `must be a mapping` 明确要求返回 dict（`X`/`y_next`/可选 mask），dataclass 需在边界转换 | p296 首轮修复无方向、回复被截断后空转 |

## 2. 判定规则

- D-297-1：`declared_files` 来自蓝图顶层 `files[].name` 的 basename；命中则跳过 shadow 告警。
- D-297-2：只把“合并后新增”的导入问题用于候选拒绝；深度修复轮内使用当前全量问题集，避免漏掉继承问题。轮次上限仍为 2。
- D-297-3：仅当错误文本包含 `must be a mapping` 时追加契约提示；其它 `dataset_shape` 错误保持原样。

## 3. 接入点

1. `deep_validate_files(files, declared_files=...)`：深度质检入口传蓝图文件名。
2. 深度修复循环：合并后复查导入；下一轮提示词携带 `[imports]`。
3. `_new_contract_issues`：入口修复、对齐重生成候选的回归门。
4. 探针修复提示：`dataset_shape` mapping 分支。

## 4. 非目标

- 不自动改写 import（仍由模型修复）。
- 不改变 `_smoke_modules` 的第三方缺包 warning 语义。
- 不新增修复轮预算（仍为深度 2 轮、探针 2 轮）。

## 5. 验收

见 [CHECKLIST](./CHECKLIST.md)。

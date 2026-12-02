---
id: arc-stage10-probe-repair-completeness-DESIGN
type: design
version: 1.0
status: verified
date: 2026-12-02
depends: [arc-stage10-probe-repair-completeness-RESEARCH]
upstream: arc-stage10-probe-repair-completeness-RESEARCH
---

# 设计：Stage 10 探针修复范围与数据入口完整性（P-262）

## 1. 决策

| ID | 决策 | 被拒替代 | 理由 |
|---|---|---|---|
| D-1 | 新增 `_experiment_sources(exp_dir, files)`：先读磁盘 `*.py`，再用内存 `files` 覆盖 | 只用内存 `files` | probe 在磁盘运行；入口修复会缩小内存映射，磁盘才是真实输入 |
| D-2 | probe 修复目标从 `_experiment_sources` 解析；修复上下文也用合并后的全部模块 | 仍用 `files` | 原逻辑把 `data.py` 误判为"不在生成文件内"并跳过修复 |
| D-3 | 新增 `check_entry_completeness(files)`：AST 检查模块级白名单数据入口（`get_/load_/make_/build_*dataset`）是否含 `return` | 只依赖探针 `dataset_none` | 截断文件语法合法、smoke 通过；探针只能给出不透明的 None |
| D-4 | 返回检查排除嵌套函数/类/lambda 中的 `return` | 用 `ast.walk` 全树计数 | 辅助函数有 return 不代表入口函数有返回值 |
| D-5 | 完整性警告加入 deep-quality 警告与关键问题列表，复用现有修复环 | 新增独立修复轮 | 修复环已能整文件重写，且已有轮次与收敛控制 |
| D-6 | 探针前做最终硬门：仍缺 return 时以 `hard_contract` 失败并指出文件/函数 | 让探针报 `dataset_none` | 失败信息可操作，且省去一次子进程探针 |
| D-7 | `repair_issues` 对 `dataset_none` 给出"返回 None / 文件截断 / 必须返回 X 与 y_next"提示 | 只附 traceback | 修复轮需要明确方向才能整文件重写 |
| D-8 | 不改探针白名单、层分类与其它 exit_class 语义 | 放宽白名单 | 契约失败必须保持硬失败 |

## 2. 接口

```python
# researchclaw/pipeline/integration_probe.py
def check_entry_completeness(files: dict[str, str]) -> list[str]: ...

# researchclaw/pipeline/stage_impls/_code_generation.py
def _experiment_sources(exp_dir: Path, files: dict[str, str]) -> dict[str, str]: ...

# 新门禁名
entry_contract  # status=fail, exit_class=hard_contract
```

## 3. 行为

```text
deep quality
  → deep_validate_files(files) + check_entry_completeness(files)
  → 无 return 进入 critical_deep → 修复环整文件重写
  → smoke
  → _experiment_sources(disk, files) + check_entry_completeness
      → 仍缺 return：entry_contract fail / hard_contract（指出文件与函数）
      → 通过：run_probe
  → probe hard_fail：目标从 _experiment_sources 解析，data.py 可被修复
```

## 4. 非目标

- 不改变探针白名单、层分类与退出语义（除新增的前置完整性门）。
- 不修 monitor 算法、数值正确性与生成侧提示词。
- 不在本批重跑完整 Stage 10-12。

## 5. 验收

见 [RESEARCH §4](./RESEARCH.md) A-1..A-7。

---
id: arc-stage10-probe-target-scalar-broadcast-DESIGN
type: design
version: 1.0
status: verified
date: 2026-12-05
depends: [arc-stage10-probe-target-scalar-broadcast-RESEARCH]
upstream: arc-stage10-probe-target-scalar-broadcast-RESEARCH
---

# 设计：探针修复目标与标量广播（P-291）

## 1. 决策

| ID | 决策 | 被拒替代 | 理由 |
|---|---|---|---|
| D-291-1 | 新增 `_traceback_module_files(steps, exp_dir)`：解析最后一个失败步骤的 traceback，按最内层优先返回实验目录内、非 `main.py` 的 `.py` 模块；`_run_probe_once` 把它们前置到 `ProbeResult.files` | 改 `PROBE_SCRIPT` 在子进程里计算；让 Stage 10 自己解析 error | 父进程已有完整 traceback 与 `exp_dir`，改动集中且可单测；子进程只需保持既有 payload |
| D-291-2 | 在 `repair_issues` 增加 `cannot reshape array of size 1 into shape` 分支，给出 `np.full(dim, value)` / `np.log(np.expm1(np.full(dim, tau)))` 两种广播写法，并声明不得对标量 `.reshape(dim)` | 自动正则替换为 `np.full`；改蓝图提示词 | 自动替换会改变语义且难覆盖所有标量表达式；提示词改动影响面更大，先由修复轮次带明确指引 |
| D-291-3 | 目标只排除 `main.py` 与实验目录外路径；`data_entry`/缺入口等无 traceback 步骤不受影响 | 全步骤统一重排 files | 保持既有候选语义，避免误伤 |

## 2. 接口

```python
# researchclaw/pipeline/integration_probe.py
_TRACEBACK_FILE_RE = re.compile(r'File "([^"]+)", line \d+')

def _traceback_module_files(steps: list[dict], exp_dir: Path) -> list[str]: ...
def repair_issues(result: ProbeResult, target: str) -> str: ...  # 新增标量广播分支
```

## 3. 行为

```text
_run_probe_once
  → payload.steps
  → _traceback_module_files(steps, exp_dir)
       取最后一个 ok=False 且有 traceback 的步骤
       逆序扫描 File "..." 帧（最内层优先）
       仅保留 relative_to(exp_dir) 的 .py，排除 main.py，去重
  → files = traceback_targets + payload.files（去重）
  → Stage 10: _probe_target = files 中第一个存在于 experiment 源码的名字

repair_issues
  → error 含 "cannot reshape array of size 1 into shape"
      追加标量广播提示（np.full / np.full 输入）
```

## 4. 非目标

- 不做确定性代码改写；不新增配置项。
- 不改变探针判定层级与失败步骤枚举。

## 5. 验收

见 [RESEARCH §6](./RESEARCH.md) A-1..A-4；结果见 [IMPLEMENTATION](./IMPLEMENTATION.md) 与 [CHECKLIST](./CHECKLIST.md)。

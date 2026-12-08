---
id: arc-stage10-contract-preflight-DESIGN
type: design
version: 1.0
status: verified
date: 2026-12-08
depends: [arc-stage10-contract-preflight-RESEARCH]
upstream: arc-stage10-contract-preflight-RESEARCH
---

# 设计：Stage 10 统一写盘前契约预检（B-38 M1 / P-330）

## 1. 设计目标

把只存在于 evidence / probe 层的静态契约前移到写盘点：一个只读函数回答“这组文件能否交付”，并给每条问题稳定错误码，供拒收、回灌、trace 与统计共用。不执行生成代码，不修复产物，不改变 evidence 的最终裁决地位。

## 2. 设计依据

| 调研发现 | 设计决策 | 引用 |
|---|---|---|
| 三层门禁覆盖面不一致，后层约束前层看不见 | 单一预检覆盖语法/导入/调用点/入口/声明文件/符号/compute | RESEARCH §2.1、§4 M1 |
| 修复器是多个局部循环，不共享累计契约 | 增量拦截复用 P-234 语义，预检按稳定 key 做 before/after 差集 | RESEARCH §2.2 |
| P-328 只封住可解析名称的一致性 | 新增 `entrypoint_metric_unparseable`；入口基础契约结构化 | RESEARCH §7 M1-3 |
| 社区支持 shift-left / contract-first / 结构化反馈 | 稳定错误码 + 一次性回灌 + trace 统计，不做巨型门禁 | RESEARCH §3 |

## 3. 架构设计

### 3.1 模块划分

| 模块 | 职责 | 输入 | 输出 |
|---|---|---|---|
| `researchclaw/pipeline/stage10_preflight.py`（新增） | 统一静态预检、增量差集、预检报告 | 候选文件、蓝图、metric、可选 `exp_dir` | `list[PreflightIssue]`、`preflight.json` |
| `researchclaw/pipeline/entrypoint_contract.py` | 入口基础契约的结构化来源 | `main.py` 源码 | `EntrypointIssue(code, detail)` |
| `researchclaw/pipeline/stage_impls/_code_generation.py` | 写盘前/修复后接入 | 现有修复流程 | 拒收、回灌、trace |

### 3.2 稳定错误码

| 码 | 含义 |
|---|---|
| `syntax_error` | 任一模块 `ast.parse`/`compile` 失败 |
| `import_unresolved` | 导入缺失本地模块且符号在别处定义 |
| `call_site_mismatch` | 调用点参数过多/未知 kwarg/缺必填 |
| `entrypoint_missing` | 候选没有 `main.py` |
| `entrypoint_guard_missing` | 缺少 `if __name__ == "__main__"` |
| `entrypoint_metric_missing` | 从未打印 `METRIC_DEF` |
| `entrypoint_metric_unparseable` | 有标记但名称不可解析（P-328 未覆盖） |
| `entrypoint_metric_mismatch` | 名称可解析但与蓝图 metric 不一致 |
| `entrypoint_silent_handler` | 静默异常处理（P-263 硬性） |
| `declared_file_missing` | 蓝图声明的有序文件未交付 |
| `symbol_missing` | 声明符号缺失（按文件/符号粒度） |
| `signature_mismatch` | 实现签名与蓝图声明不一致 |
| `entrypoint_call_mismatch` | `main.py` 调用与蓝图声明 arity 不一致 |
| `no_compute_unit` | 只剩配置/自检，无可计算单元 |

### 3.3 数据流

```
files (+ exp_dir 磁盘模块) ──► validate_stage10_candidate ──► [PreflightIssue]
                                        │
            ┌───────────────────────────┼───────────────────────────┐
            ▼                           ▼                           ▼
  _new_contract_issues 增量拦截     修复轮后复检             write_preflight_report
  （只新增覆盖码）                  （日志 + trace）          （stage-10/preflight.json）
```

### 3.4 控制流

| 接入点 | 行为 |
|---|---|
| `_new_contract_issues` | 在既有差分检查之后追加 `_PREFLIGHT_DIFF_CODES` 的新增问题；P-234 的“只拦回归”语义不变 |
| `_ensure_entrypoint` | 经 `_new_contract_issues` 拒收候选，P-326 回灌原因；确定性恢复候选同样受检 |
| 修复轮结束、evidence 之前 | 统一复检一次，写 `preflight.json`，记录 `repair_trace(phase="preflight")`；不硬失败 |

## 4. 接口定义

```python
@dataclass(frozen=True)
class PreflightIssue:
    code: str
    detail: str
    file: str = ""
    def as_dict(self) -> dict[str, str]: ...
    def as_text(self) -> str: ...
    @property
    def key(self) -> tuple[str, str, str]: ...

def validate_stage10_candidate(
    files: Mapping[str, str],
    blueprint: Mapping[str, Any] | None,
    metric: str = "",
    exp_dir: str | Path | None = None,
) -> list[PreflightIssue]: ...

def introduced_preflight_issues(
    before: Mapping[str, str],
    after: Mapping[str, str],
    blueprint: Mapping[str, Any] | None,
    metric: str = "",
) -> list[PreflightIssue]: ...

def write_preflight_report(
    stage_dir: str | Path,
    issues: list[PreflightIssue],
    *,
    metric: str = "",
    source: str = "preflight",
) -> Path: ...
```

- `exp_dir` 仅用于绝对校验：把已写盘的 `.py` 合入候选（内存同名优先），避免“部分候选”误判。
- `introduced_preflight_issues` 只比较内存视图，避免磁盘旧文件掩盖新回归。
- 去重键为 `(code, file, detail)`，保证同一根因只报一次。

## 5. 决策

| ID | 决策 | 理由 |
|---|---|---|
| D-330-1 | 新建独立模块而非继续扩展 `codegen_evidence.py` | evidence 保持只读出口门；预检成为可复用的写盘侧入口 |
| D-330-2 | 复用 evidence 的检查函数 | 避免两套实现与两套措辞 |
| D-330-3 | 增量拦截只追加新覆盖码 | 不改变 P-234/P-303/P-326/P-327/P-328 既有行为，降低误报 |
| D-330-4 | 修复轮后只报告不硬失败 | 非目标明确：不改变 evidence 失败语义 |
| D-330-5 | 入口基础契约结构化，字符串 API 不变 | 现有调用与测试零改动，同时提供稳定码 |
| D-330-6 | 合成入口模板改用字面量 `METRIC_DEF` | 确定性兜底也必须可被名称解析，否则预检会拒绝自己的兜底 |

## 6. 边界

- 不做运行时/数值检查；probe 与 metric 数值契约保持原位。
- 不合并各修复循环的预算，不做回滚粒度与无进展逃逸（M3）。
- 不处理蓝图 metric 占位符来源（M2）。
- `exp_dir` 合并不递归子目录，只取顶层 `*.py`，与 Stage 12 执行面一致。

## 7. 验收

见 [CHECKLIST](./CHECKLIST.md)。

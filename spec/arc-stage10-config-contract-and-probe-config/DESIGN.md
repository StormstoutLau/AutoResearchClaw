---
id: arc-stage10-config-contract-and-probe-config-DESIGN
type: design
version: 1.1
status: draft
date: 2026-12-19
depends: [arc-stage10-config-contract-and-probe-config-RESEARCH, arc-stage10-entry-completion-repair-IMPLEMENTATION, arc-stage10-entry-completion-repair-DESIGN, arc-stage10-contract-guards-DESIGN]
upstream: arc-stage10-config-contract-and-probe-config-RESEARCH
---

# 机制设计草案：Stage 10 配置字段跨文件契约、探针配置发现与 exec-fix 失败收敛

> **Feature**: arc-stage10-config-contract-and-probe-config（P-396 立项批，T3 / Layer-0；S1 缺陷型；零生产代码）
> **创建日期**: 2026-12-19
> **状态**: draft（Step 2 设计完成，待用户批准后进入 T1 小范围实施）
> **上游**: [RESEARCH.md](./RESEARCH.md)
> **下游**: 待后续 T1 批按本设计落地（本批不写代码/测试/门禁）

---

## 1. 设计目标与范围边界

### 1.1 问题陈述

C-18（`p395-onsite-stage10`）暴露出一条由三个机制缺口叠加的新失败链：

1. **Review 语义回归未被拦截**：Phase 4 Review 第 1 轮把初始可运行、与 `ExperimentConfig` 兼容的 `data.py`（`attempt_001`，7089B）改写为引用 `config.n_points`/`config.cal_fraction`/`config.changepoint_tolerance` 的版本（4985B）；现有 late-write 守卫只检查语法/入口/声明符号，未检查跨文件 config 字段契约。
2. **exec-fix 失败后未收敛**：Review 后 revalidation sandbox 已报 `AttributeError: 'ExperimentConfig' object has no attribute 'n_points'`；修复候选连续被拒、循环耗尽后仍保留错误 `data.py`，且 `SolutionNode` 仍以 `score=1.00`/`runs_ok=True` 继续流向 probe。
3. **探针配置发现失败掩盖真实错误**：`integration_probe.py` 的 `_find_config()` 只查 `Config`，而 blueprint/生成 `config.py` 定义 `ExperimentConfig`，导致 `_ProbeConfig(None)` 仅含 `REDUCED` 属性并在 `data.py:35` 的 `config.seed` 处先抛 `AttributeError: '_ProbeConfig' object has no attribute 'seed'`，掩盖真实的 `n_points` 字段缺失。

### 1.2 单元清单（S-1..S-3）

| 编号 | 名称 | 责任层 | 独立回退开关 | 目标 |
|---|---|---|---|---|
| **S-1** | 探针配置发现与 `_ProbeConfig` 完整性 | [integration_probe.py](../../researchclaw/pipeline/integration_probe.py) | `PROBE_CONFIG_DISCOVERY_ENABLED = True` | 让 probe 发现 `ExperimentConfig` 等合法配置类，保留真实 base 属性，不再用缺字段 `REDUCED` 掩盖配置错误 |
| **S-2** | 配置字段跨文件契约回归守卫 | [codegen_evidence.py](../../researchclaw/pipeline/codegen_evidence.py) + [code_agent.py](../../researchclaw/pipeline/code_agent.py)（及 probe 候选 `_new_contract_issues` 接线） | `CONFIG_CONTRACT_GUARD_ENABLED = True` | 迟到重写新引入 `config.<attr>` 未知字段读取时拒绝该文件并保留旧版本，记录可定位 trace |
| **S-3** | Review 后 exec-fix 失败回滚与 score 收敛 | [code_agent.py](../../researchclaw/pipeline/code_agent.py) | `REVIEW_ROLLBACK_ON_EXEC_FAIL_ENABLED = True` | 保留 Review 前 sandbox 成功快照；Review 后仍失败时回滚并写 `codegen_diag["review_rollback"]`；`runs_ok`/`score` 反映最新 sandbox 结果 |

### 1.3 明确排除（非目标）

- 不修改 P-262 入口完整性、P-375 截断回复拒绝、P-384 预验事务、P-386 语法恢复、P-387/P-388/P-389 生成恢复、P-391/P-393 契约守卫、P-394/P-395 S-1/S-2 既有语义与常量。
- 不修改 `exit_codes.py`、`RETRYABLE_EXIT_CLASSES`、`gate_registry`、pre-commit/CI 配置；不新增第三方依赖。
- 不自动把 `config.n_points` 等字段名改写为 `config.T`；不做跨文件泛化数据流/属性推断。
- 不在 `_ProbeConfig` 的 `base=None` 分支伪造 `seed`/`T`/`feature_dim` 默认值来“修好”探针；这属于掩盖配置发现失败。
- 不改变 P-384 probe repair 预验 `no_progress` 的判定与事务回滚语义；预验拒绝后的重试策略不在本批（列为后续观察）。
- 不改变 Stage 10 的输出契约、gate 名称或最终 pass/fail 分类；终局仍由 probe/gates 裁决。

---

## 2. 设计依据

### 2.1 调研发现 → 设计决策

| 调研发现（RESEARCH §3.1.3） | 设计决策 | 对应单元 |
|---|---|---|
| G-1/G-8：Review/迟到重写只做语法、入口、声明符号静态检查，放行 4985B 错误 `data.py` | 新增轻量 AST 配置字段契约回归守卫，在 `_guard_rewrites`/`_merge_late_write`（及 probe 候选 `_new_contract_issues`）接入，拒绝新引入的未知 `config.<attr>` 访问并保留旧文件 | S-2 |
| G-2：initial `attempt_001` 已运行 OK，Review 后 sandbox 崩但无回滚，`score=1.00` 带病进入 probe | 保存 Review 前 sandbox 成功快照；Review 后 revalidation 仍失败时恢复快照并写 `review_rollback` diag；sequential `SolutionNode` 的 `runs_ok`/`score` 反映 sandbox 结果 | S-3 |
| G-3：`_find_config()` 只查 `Config`，找不到 `ExperimentConfig` | 扩展配置类发现：`Config` 优先，其次 `*Config` 无参可实例化类；优先配置模块；失败返回 `None`，不伪造字段 | S-1 |
| G-4：`_ProbeConfig(None)` 仅 `REDUCED`，缺 `seed`，报错掩盖真实 `n_points` 缺失 | `_ProbeConfig` 继续复制真实 base 实例属性并叠加 `REDUCED`；不放宽 `REDUCED` 默认字段；S-1 让 `ExperimentConfig` 被正确发现 | S-1 |
| G-5：probe repair 在错误上下文下仅替换 `get_dataset`，候选 `dataset_shape` 失败后被 `no_progress` 回滚，只跑 1 轮 | 本批不修改 P-384 预验/重试；S-1 修正错误上下文（让 probe 报真实配置字段错误）与 S-2 减少上游错误改写，降低 probe repair 误修概率；保留候选摘要建议在 T1 测试夹具覆盖 | S-1（间接） |
| G-6/G-7：P-395 S-1 未触发属范围正确；S-2 在 C-18 生效 | 不修改 P-395 实现和回退常量；把 C-18 作为正向证据保留在 P-395 §8/§11 与本批上游依据 | 约束 |

### 2.2 相关 ADR 与既有约束

- **ADR-0010 三问**（Layer / 激活模式 / 关掉后副作用）：
  1. **Layer**：S-1 在 Stage 10 integration probe 的探针脚本（实测层/探针 harness）；S-2 在 codegen 迟到重写静态守卫层；S-3 在 CodeAgent Review 后 revalidation 收敛层。三者不新增 Layer。
  2. **激活模式**：S-1 每次 probe 执行 `config = _ProbeConfig(_find_config(modules))` 时激活；S-2 在每次 `_guard_rewrites`/`_merge_late_write`/`_new_contract_issues` 的迟到重写判断时激活；S-3 在 CodeAgent 完成 Review 变更后 revalidation 的 exec-fix 结束时激活。三者均在对应已知失败场景中默认开启。
  3. **关掉后副作用**：三个常量各自置 `False` 后必须恢复到 C-18 前的字面行为：S-1 只查 `Config`（`ExperimentConfig` 仍返回 `None`）；S-2 不新增拒绝/记录/诊断；S-3 不回滚、`runs_ok`/`score` 保持旧值。禁止用哨兵值/环境变量分支替代直接 if 常量门控（ADR-0010 归一化）。
- **既有约束**：
  - 无新增第三方依赖（AST 用 stdlib `ast`，配置发现用 stdlib `inspect`/`dataclasses`）。
  - 仅本地、无外部网络调用；不访问 C 站。
  - 不触碰 3 个既有 dirty 文件与历史未跟踪产物（若后续 T1 时仍存在）；不修改退出码/门禁/pre-commit/CI。
  - 写盘/事务仍经 P-384 `snapshot_round`/`validate_stage10_candidate`/`evaluate_round`/`granted_write_files`；本设计不绕过事务层。
  - 日志/trace 只记录文件名、属性名、配置类名、issue 摘要、digest 等可观测信息，不记录完整生成代码或私网地址/凭证。
  - 文档不出现 RFC1918 IP/凭证，C 站用 `<C-STATION-HOST>`。

### 2.3 外部锚点对照与边界

复用 [P-394 RESEARCH §3.2](../arc-stage10-entry-completion-repair/RESEARCH.md#32-外部案例锚点) 已核验的 5 条（不新增检索）：

| 锚点 | 已核验结论 | 本设计的采用/排除 |
|---|---|---|
| S-4 SWE-agent | linter 作为确定性工具反馈，无效编辑被丢弃并重试 | S-1/S-2 采用确定性检查拒绝候选并保留旧文件；不引入代理编辑循环 |
| S-7 Self-Debugging | 具体执行错误反馈提升修复质量 | S-1 让 probe 暴露真实配置字段错误，给修复正确信号 |
| S-8 CRITIC | 外部工具验证优于无反馈自我修正 | S-2 采用静态 AST 外部守卫，而不是只改提示词 |
| S-11 bug taxonomy | 语法通过≠运行时正确，运行时 bug 占显著比例 | 保留 sandbox/probe；S-2 拦截静态可判的 config 字段错误，S-3 用运行结果回滚 |
| S-12 LlmFix | 规则静态修复适合窄而确定的问题类 | S-2 只做确定性窄规则，不自动改写；同时拒绝给 `REDUCED` 补默认字段的掩盖方案 |

**边界**：以上为设计旁证，非 C-18 根因证据；C-18 根因完全由内部 E1（§3.1）闭合。

---

## 3. 机制设计

### 3.1 S-1 探针配置发现与 `_ProbeConfig` 完整性

**文件**：[integration_probe.py](../../researchclaw/pipeline/integration_probe.py)

**常量**：

```python
PROBE_CONFIG_DISCOVERY_ENABLED = True
```

**行为**：

1. 新增/重构 `_candidate_config_classes(modules)`：
   - 模块优先级：模块 stem 属于 `{"config", "configs", "settings", "configuration"}` 的模块优先，其余模块按名称排序；模块内按属性名排序以保证确定性。
   - 候选类：先找 `Config`（保持旧行为优先级），再找名称以 `Config` 结尾（如 `ExperimentConfig`、`SimulationConfig`）且 `isinstance(cls, type)` 的类；跳过 `Exception` 子类、抽象类。
   - 仅在 `PROBE_CONFIG_DISCOVERY_ENABLED=True` 时扩展；为 `False` 时 `_find_config` 只执行旧的 `getattr(module, "Config", None)` 路径。
2. `_find_config(modules)` 对候选类尝试无参实例化 `cls()`；成功即返回实例；实例化抛出 `TypeError`/`Exception` 时继续下一个候选；全部失败返回 `None`（不伪造配置实例）。
3. `_ProbeConfig(base)` 保持 [integration_probe.py L824-L838](../../researchclaw/pipeline/integration_probe.py#L824-L838) 语义：保留 `base` 实例属性，再叠加 `REDUCED` 7 个属性；`base=None` 时仍只含 `REDUCED`，**不允许**为了过探针而补充 `seed`/`T`/`feature_dim` 等默认字段。
4. 可选诊断（不改变 probe 判定与既有 JSON 必填字段）：设计阶段考虑在 `import_modules`/raw 结果附加 `config_class`；**T1 实施未新增 probe raw 字段**，以保持既有 probe JSON schema 与快照断言不变，发现效果由探针行为/错误体现（记入 IMPLEMENTATION 偏差 D-1）。
5. 失败语义：`ExperimentConfig` 无 `n_points` 时，探针应暴露真实缺失字段 `n_points`（`AttributeError: '_ProbeConfig' object has no attribute 'n_points'`，错误类型仍是包装类 `_ProbeConfig`，因为 `config` 是包装实例），不再先报 `_ProbeConfig` 缺 `seed`；如 `ExperimentConfig` 兼容，则 probe 正常继续，不改变既有失败分类逻辑。

**明确不改**：`_ProbeConfig` 的 `REDUCED` 属性集合、`probe` 的 gate 名称/`ok` 判据、`_find_config` 返回类型（实例/`None`）、`config` 变量注入方式、后续步骤（`data_entry`/`dataset_shape`/`train_one_step` 等）。

**回退**：`PROBE_CONFIG_DISCOVERY_ENABLED=False` 时，`_find_config` 仅执行原 `Config` 查找；不得删除 `_ProbeConfig` 或改变 `REDUCED`；无任何新日志/diag 输出。

### 3.2 S-2 配置字段跨文件契约回归守卫

**文件**：[codegen_evidence.py](../../researchclaw/pipeline/codegen_evidence.py)（纯函数与常量）、[code_agent.py](../../researchclaw/pipeline/code_agent.py)（Review/exec-fix/targeted repair 合并接线）、[_code_generation.py](../../researchclaw/pipeline/stage_impls/_code_generation.py)（probe repair 的 `_new_contract_issues` 入口）

**常量**：

```python
CONFIG_CONTRACT_GUARD_ENABLED = True
```

**纯函数接口（codegen_evidence.py）**：

```python
def config_contract_delta_problems(
    before: dict[str, str],
    after: dict[str, str],
    changed: set[str] | None = None,
) -> dict[str, list[str]]:
    """返回 {被拒/责任文件名: ["config contract: data.py reads config.n_points not declared by ExperimentConfig", ...]}。"""
```

内部拆分：

- `_extract_config_schema(files) -> tuple[str | None, set[str], bool]`：解析 `config.py`/`configs.py`/`settings.py` 中候选配置类（`Config` 优先，其次 `*Config`）；抽取：
  - 类体 `AnnAssign` 的 Name 目标（如 `seed: int = 0`）；
  - 类体 `Assign` 的 Name 目标（如 `T = 512`）；
  - 方法名与类级属性（方法/常量视为允许访问）；
  - `__init__`/`__post_init__` 中 `self.<attr> = ...` 属性名；
  - 若配置类存在 `__getattr__`/`__getattribute__` 或字段不可静态枚举（无类体/依赖 `**kwargs` 动态生成），返回 `dynamic=True` 并跳过该项目的 S-2 守卫（保守无误报）。
  - 抽取失败/无 config 模块 → 返回空字段集合并跳过。
- `_config_attr_references(files) -> dict[str, set[str]]`：对每个 `.py`（config 模块本身除外）解析 AST；收集 `Attribute(value=Name(id=alias), ctx=Load)`，其中 `alias` 属于 `{"config", "cfg", "settings", "conf", "configuration"}` 且属性名不以 `_` 开头；返回 `{file: {attr,...}}`；忽略 `getattr(config, "x")` 动态读取及 `Store/Del` 写入。
- `config_contract_delta_problems(before, after, changed=None)`：
  1. 解析 `before`/`after` 的 schema 与引用；
  2. 对每个文件计算 `unknown_before[file] = refs_before - allowed_before`、`unknown_after[file] = refs_after - allowed_after`；
  3. 新违规 `new = unknown_after[file] - unknown_before[file]`；
  4. 责任文件：若 `file` 本身在变更集内且其自身引用/字段变化造成新违规 → 归属该变更文件；若仅 `config.py` 变更删除了字段导致其他文件出现新违规 → 归属变更的 `config.py`；错误信息带消费者文件名、属性名与配置类名；
  5. 仅返回新引入回归，不返回历史已存在的违规（避免阻断与本次重写无关的旧项目）；若 `after` 中该文件未被改动且 `config.py` 未改，则不会产生新违规。

**接线**：

1. **`_guard_rewrites(before, after, ...)`**（[code_agent.py L3821-L3889](../../researchclaw/pipeline/code_agent.py#L3821-L3889)）：在既有语法/入口/声明符号守卫之后调用 `config_contract_delta_problems(before, after)`；若某被改写文件命中责任映射，则将其从 `chosen` 中剔除（等同于保留 `before` 版本）并记录 `Late rewrite rejected: <file> (config_contract_regression: ...)`；合并进 `late_rewrite_guard.json`/日志（不新增退出类别）。
2. **`_merge_late_write(files, incoming, phase=...)`**（[code_agent.py L3949-L4018](../../researchclaw/pipeline/code_agent.py#L3949-L4018)）：在候选合并体 `candidate` 上调用 `config_contract_delta_problems(files, candidate)`；若命中 incoming 文件（或 config incoming 导致其他文件违规），拒绝该 incoming 文件、保留 `files` 旧版本，更新 `late_write_guard.json`（`reason="config_contract_regression"`）并记录 `_record_late_write(..., rejected=True)`；既有 `late_write_guard` 行为与消息结构保持兼容，仅新增 reason/问题文本。
3. **probe repair `_new_contract_issues`**（[_code_generation.py](../../researchclaw/pipeline/stage_impls/_code_generation.py)）：将 `config_contract_delta_problems` 并入 probe 候选的既有契约检查集合，使 probe repair 也不能引入新的 config 未知字段回归；命中时走既有 `contract_regression`/`no_progress` 拒绝与 P-384 回滚，不新增事务分支。
4. **不改**：`file_contract_violations`/`check_symbol_contract` 的既有返回与消息集合；不改 P-317/P-342 已有测试断言；不自动修复字段名。

**排除误报规则（必须）**：

- 仅当 `CONFIG_CONTRACT_GUARD_ENABLED=True` 且 `_extract_config_schema` 得到非空可枚举字段且 `dynamic=False` 时启用。
- 忽略 `config.<attr>` 作为赋值目标（Store）、`del`、函数调用参数名、字符串、`getattr/setattr/hasattr`、`config.__dict__`/`config.__class__`；忽略属性名以下划线开头；忽略 `config` 作为普通字典/非配置对象且字段不可枚举的情况（直接 no-op）。
- 只看**新引入**违规（相对 `before`/`files`），不把初始即存在的配置字段缺失在 Review 阶段重复拦截（该类真实缺失留给 Phase 2.5/exec-fix/probe 处理）；但 `config.py` 改写删除仍在使用的字段导致其他文件出现新违规时，必须拒绝 config 改动。

**回退**：`CONFIG_CONTRACT_GUARD_ENABLED=False` 时，上述所有 helper 在入口即返回空结构；`_guard_rewrites`/`_merge_late_write`/`_new_contract_issues` 不新增拒绝、不新增日志/trace、不改变 `late_rewrite_guard.json` 与 `late_write_guard.json` 内容，恢复 C-18 前行为。

### 3.3 S-3 Review 后 exec-fix 失败回滚与 score 收敛

**文件**：[code_agent.py](../../researchclaw/pipeline/code_agent.py)

**常量**：

```python
REVIEW_ROLLBACK_ON_EXEC_FAIL_ENABLED = True
```

**行为**：

1. **记录 exec-fix 结果**：在 `CodeAgent` 初始化 `self._last_exec_fix: dict = {"ran": False, "ok": True, "returncode": None, "iterations": 0, "phase": "initial"}`。扩展 `_exec_fix_loop`（[code_agent.py L5133-L5150](../../researchclaw/pipeline/code_agent.py#L5133-L5150)）为 `_exec_fix_loop(files, *, phase=None)`（保持 `files` 位置参数与返回 `dict[str,str]` 兼容；`generate()` 通过实例属性 `self._exec_fix_phase = "post_review"` + 位置参数调用，兼容既有 `lambda files: files` 的测试/调用方 monkeypatch）：
   - 每次 sandbox 运行后记录 `ran=True`、`returncode`、`ok = (returncode == 0)`、`iterations`、`phase`；
   - 当某次运行 `returncode == 0` 时保存 `self._last_exec_fix["snapshot"] = dict(files)` 与摘要 digest（sha256 归一化 LF，复用仓内既有 hash helper 或 Python hashlib），作为最近一次已知可运行快照；
   - 若从未运行 sandbox（sandbox 不可用/预算 0），保持 `ran=False, ok=True`（legacy 视为成功）。
2. **Review 前快照捕获**：在 `_phase4_review` 调用前（[code_agent.py L1015-L1020](../../researchclaw/pipeline/code_agent.py#L1015-L1020) 附近），保存：
   - `pre_review_files = dict(best.files)`；
   - `pre_review_ok = self._last_exec_fix.get("ran") and self._last_exec_fix.get("ok")`。
3. **Review 后 revalidation 收敛**（[code_agent.py L1020-L1028](../../researchclaw/pipeline/code_agent.py#L1020-L1028)）：
   - 设置 `self._exec_fix_phase = "post_review"` 后调用 `best.files = self._exec_fix_loop(best.files)`（finally 恢复 `"initial"`）；
   - 若 `REVIEW_ROLLBACK_ON_EXEC_FAIL_ENABLED and best.files != pre_review_files and pre_review_ok and self._last_exec_fix.ran and not self._last_exec_fix.ok`：
     - 恢复 `best.files = dict(pre_review_files)`；
     - `best.runs_ok = True`；`best.score = 1.0`（恢复的快照是之前 sandbox 证明可运行的）；
     - 记录 `self._codegen_diag["review_rollback"] = {"restored": True, "reason": "exec_fix_failed_after_review", "restored_digest": digest(pre_review_files), "failed_digest": digest(reviewed_files), "exec_fix_iterations": ..., "sandbox_returncode": ...}`（不落代码正文）；
     - 输出 warning 日志 `Review rollback: exec-fix failed after review — restored pre-review snapshot (<n> files)`；
   - 否则按最新 sandbox 结果更新 `best.runs_ok`/`best.score`：
     - `exec_ok = self._exec_fix_ok_or_legacy()`：`ran=False` → `True`；否则 `ok`；
     - `best.runs_ok = exec_ok`；`best.score = 1.0 if best.files and exec_ok else 0.0`；
     - 记录 `self._codegen_diag["exec_fix"] = {"ran": ..., "ok": ..., "returncode": ..., "iterations": ..., "phase": ...}`。
4. **sequential 初始节点**（[code_agent.py L936-L938](../../researchclaw/pipeline/code_agent.py#L936-L938)）：初始化 `SolutionNode` 时改为：
   - `runs_ok = self._exec_fix_ok_or_legacy()`（无 sandbox 仍为 `True`）；
   - `score = 1.0 if files and runs_ok else 0.0`；
   - 后续原 `best.score = 1.0 if best.files else 0.0` 仅在未经历 sandbox 或 revalidation 分支时保持 legacy 路径；所有重算以新字段为准。
5. **诊断白名单**：在 `CodeAgent._write_codegen_diag_summary`（约 L2141）及相关 `CODEGEN_DIAG_KEYS`（约 L158）中补充 `exec_fix`、`review_rollback` 可选键；无事件时 summary 不输出这两个键（与既有可选键风格一致）。
6. **不新增异常/退出类**：回滚/降级只写日志与 `codegen_diag`；若没有可用快照且 sandbox 失败，`runs_ok=False`/`score=0.0` 记录如实结果，但 Stage 是否继续/失败仍由既有 Stage wrapper、entrypoint、probe/gates 决定，不提前抛新异常。

**回退**：`REVIEW_ROLLBACK_ON_EXEC_FAIL_ENABLED=False` 时：
- 不恢复 `pre_review_files`，不写 `review_rollback` diag；
- `SolutionNode` 的 `runs_ok`/`score` 恢复 C-18 前的字面值（sequential 初始 `runs_ok=True, score=1.0`；Review 后 `1.0 if best.files else 0.0`）；
- 不改变 `repair_trace.jsonl`/日志结构（允许保留为调试而记录的 `_last_exec_fix` 内存字段，但不得输出到 diag/日志）。

### 3.4 数据流 / 接线总览与回退矩阵

```text
Phase 2 初始生成 (config.py ExperimentConfig + data.py 兼容版)
  ├─ Initial exec-fix (phase="initial") → sandbox OK
  │    └─ S-3 记录 _last_exec_fix.{ran,ok,snapshot,digest}
  ├─ Phase 4 Review 重写候选
  │    ├─ S-2 _guard_rewrites / _merge_late_write
  │    │     ├─ 语法/入口/声明符号 (既有)
  │    │     └─ config_contract_delta_problems (新) → 未知字段访问被拒保留旧文件
  │    └─ Review 合并 → best.files
  ├─ Review 后 revalidation exec-fix (phase="post_review")
  │    ├─ S-3 若仍失败且 pre_review_ok → 恢复 pre_review_files，score=1.0，diag review_rollback
  │    ├─ S-3 若失败无快照 → runs_ok=false / score=0.0
  │    └─ 若成功 → 保留 Review 文件，score=1.0
  ├─ Deep repair (P-395 S-2 既有) / probe repair 候选
  │    └─ S-2 _new_contract_issues 同样拦截新 config 字段回归
  └─ Integration probe
       └─ S-1 _find_config 发现 ExperimentConfig(真实 base) → _ProbeConfig(base) + REDUCED
            ├─ probe 得到真实配置字段/真实错误（不再是 _ProbeConfig 假缺 seed）
            └─ P-384 预验事务 / 既有 probe 判定不变
```

| 单元 | 常量 | 置 False 后行为 | 预期测试（T1 红→绿） |
|---|---|---|---|
| S-1 | `PROBE_CONFIG_DISCOVERY_ENABLED` | `_find_config` 只查 `Config`；`ExperimentConfig` 仍返回 `None`，`_ProbeConfig(None)` 只 `REDUCED` | 旧行为测试；发现 `ExperimentConfig`；`Config` 优先；多 `*Config` 确定性；无法实例化跳过；真实错误透传 |
| S-2 | `CONFIG_CONTRACT_GUARD_ENABLED` | 不新增拒绝、不写 `late_write_guard` 新 reason、无新日志 | Review 改写未知字段拒绝保留旧版；合法字段放行；config 删字段拒绝；`getattr`/动态配置无误报；probe 候选拦截；关开关恢复接受 |
| S-3 | `REVIEW_ROLLBACK_ON_EXEC_FAIL_ENABLED` | 不回滚、不写 `review_rollback`、旧 score 逻辑 | Review 后失败回滚；Review 后成功保留；无初始快照失败 score 0；无 sandbox legacy；关开关恢复旧行为 |

---

## 4. 接口定义与伪代码

### 4.1 S-1（integration_probe.py）

```python
PROBE_CONFIG_DISCOVERY_ENABLED = True
_CONFIG_MODULE_STEMS = ("config", "configs", "settings", "configuration")

def _iter_config_classes(modules):
    # 优先 config 模块，再其余模块按 stem 排序；模块内按属性名排序
    names = [n for n in modules if Path(n).stem in _CONFIG_MODULE_STEMS]
    names += sorted(n for n in modules if n not in names)
    for mod_name in names:
        mod = modules[mod_name]
        for attr_name in sorted(vars(mod)):
            cls = getattr(mod, attr_name)
            if isinstance(cls, type) and (attr_name == "Config" or attr_name.endswith("Config")):
                yield attr_name, cls

def _find_config(modules):
    if not PROBE_CONFIG_DISCOVERY_ENABLED:
        for module in modules.values():
            cls = getattr(module, "Config", None)
            if cls is not None:
                return cls()
        return None
    # Config 优先，再 *Config；跳过不可无参实例化的类
    candidates = sorted(_iter_config_classes(modules),
                        key=lambda item: (item[0] != "Config", item[0]))
    for _, cls in candidates:
        if issubclass(cls, BaseException) or inspect.isabstract(cls):
            continue
        try:
            return cls()
        except Exception:
            continue
    return None
```

> 实现注意：原 `_find_config` 对 `Config` 的行为是返回实例（`cls()`）；若 `Config()` 抛异常是否继续 `*Config`（T1 需与既有测试对齐：默认仅保留原行为，异常时允许继续尝试 `*Config` 或捕获返回 None，以现有测试为准，设计默认“继续尝试，最后失败返回 None”）。日志/诊断可选记录 `config_class`。

### 4.2 S-2（codegen_evidence.py / code_agent.py）

```python
CONFIG_CONTRACT_GUARD_ENABLED = True
_CONFIG_ALIASES = {"config", "cfg", "settings", "conf", "configuration"}

def config_contract_delta_problems(before, after, changed=None):
    if not CONFIG_CONTRACT_GUARD_ENABLED:
        return {}
    schema_before = _extract_config_schema(before)
    schema_after = _extract_config_schema(after)
    if schema_before.dynamic or schema_after.dynamic:
        return {}
    allowed_before, class_before = schema_before.fields, schema_before.class_name
    allowed_after, class_after = schema_after.fields, schema_after.class_name
    if not allowed_after and not allowed_before:
        return {}
    refs_before = _config_attr_references(before)
    refs_after = _config_attr_references(after)
    problems = {}
    for fname in sorted(set(refs_before) | set(refs_after)):
        new_unknown = (refs_after.get(fname, set()) - allowed_after) - \
                      (refs_before.get(fname, set()) - allowed_before)
        if not new_unknown:
            continue
        responsible = fname if changed is None or fname in changed else (
            _config_module_name(after) if _config_module_changed(changed, before, after) else None
        )
        if responsible:
            for attr in sorted(new_unknown):
                problems.setdefault(responsible, []).append(
                    f"config contract: {fname} reads {class_after or class_before or 'config'}.{attr} "
                    f"not declared by {class_after or class_before or 'config class'}"
                )
    return problems
```

接入 `_merge_late_write` 失败记录示例（兼容既有结构，新增 reason 字段）：

```text
late_write_rejected.jsonl:
  {"ts": ..., "phase": "review", "file": "data.py", "reason": "config_contract_regression",
   "error_summary": "config contract: data.py reads config.n_points not declared by ExperimentConfig", ...}
```

> T1 实施时以现有 `_record_late_write` / `late_write_guard.json` 实际 schema 为准；只新增 reason/问题文本，不破坏既有字段和断言。

### 4.3 S-3（code_agent.py）

```python
REVIEW_ROLLBACK_ON_EXEC_FAIL_ENABLED = True

# _exec_fix_loop 末尾
self._last_exec_fix = {
    "ran": ran, "ok": ok, "returncode": rc, "iterations": used,
    "phase": phase, "snapshot": dict(files) if ok else self._last_exec_fix.get("snapshot"),
    "digest": digest(files) if ok else self._last_exec_fix.get("digest"),
}

# _phase4_review 前
pre_review_files = dict(best.files)
pre_review_ok = bool(self._last_exec_fix.get("ran") and self._last_exec_fix.get("ok"))

# Review 后 revalidation
reviewed_files = dict(best.files)
best.files = self._exec_fix_loop(best.files, phase="post_review")
post = self._last_exec_fix
if (REVIEW_ROLLBACK_ON_EXEC_FAIL_ENABLED and best.files != pre_review_files
        and pre_review_ok and post.get("ran") and not post.get("ok")):
    diag["review_rollback"] = {"restored": True, "reason": "exec_fix_failed_after_review",
                               "restored_digest": digest(pre_review_files),
                               "failed_digest": digest(reviewed_files),
                               "exec_fix_iterations": post.get("iterations"),
                               "sandbox_returncode": post.get("returncode")}
    best.files = dict(pre_review_files)
    best.runs_ok = True
    best.score = 1.0
else:
    exec_ok = self._exec_fix_ok_or_legacy()
    best.runs_ok = exec_ok
    best.score = 1.0 if best.files and exec_ok else 0.0
diag["exec_fix"] = {k: post.get(k) for k in ("ran", "ok", "returncode", "iterations", "phase")}
```

> 伪代码中的 `best.files` 在被覆盖前应保存 `reviewed_files = dict(best.files)` 用于 `failed_digest`；T1 实现需确保不对 `best.files` 做原地修改后计算错误 digest。

---

## 5. 被拒绝的替代方案（含代价）

| 方案 | 拒绝理由与代价 |
|---|---|
| 只改 `_find_config` 支持 `ExperimentConfig` | 只修正错误信息，不阻止 Review 错误写入与 exec-fix 失败带病继续；下次仍可能复发。S-1 纳入但非唯一方案 |
| 给 `_ProbeConfig` 的 `REDUCED` 增加 `seed`/`T`/`feature_dim` 默认 | 继续掩盖配置类发现/字段契约错误；错误后移且更难定位；可能让本应失败的配置契约静默通过部分步骤 |
| 仅强化 Review 提示词/要求模型不要引入未知字段 | 无确定性约束；外部锚点 S-8/S-11 表明缺少验证的自我修正不可靠；无法在 unit test 中确定性复现 |
| 自动 AST 改写 `config.n_points`→`config.T` | 字段语义/形状/比例关系无法保证，属于伪造语义；与本仓“不改写生成代码语义”的边界冲突 |
| 对所有 Review 改动无条件整项目回滚 | 会丢弃 Review 修复的真实质量改进；仅在 Review 前已运行通过且 Review 后仍 sandbox 失败时才回滚（S-3） |
| 将 probe repair 预验 `no_progress` 也纳入自动重试至 3 轮 | 与本次根因无直接因果关系；可能增加无效调用与改变 P-384 既有语义；列为后续观察，不进入本批 |
| 引入 pylint/pyright 等新静态分析工具 | 违反零新增第三方依赖与离线约束；S-2 窄规则用 stdlib `ast` 足够，且需可控误报 |

---

## 6. 不变式与验证口径

### 6.1 不变式（I-1..I-8）

- **I-1**：P-262 `check_entry_completeness`、P-375 截断回复整拒、P-384 预验事务/P-386/P-387/P-388/P-389/P-391/P-393/P-395 语义与常量不变；不新增退出码。
- **I-2**：不新增第三方依赖；S-1 只使用 stdlib `inspect`/`dataclasses` 等；S-2 只使用 stdlib `ast`；不访问网络。
- **I-3**：三个开关各自独立；任一置 `False` 后对应单元完全 no-op（无新拒绝/无新 diag/无日志），并保持 C-18 前字面行为。
- **I-4**：S-1 不伪造配置字段；`base=None` 时 `_ProbeConfig` 仍只含 `REDUCED`；`_find_config` 只发现可无参实例化且非抽象的 `Config`/`*Config` 类。
- **I-5**：S-2 只做静态读取分析，不自动改写代码；只在配置类字段可静态枚举且非动态类时生效；对 `getattr(config, ...)` 与动态 `__getattr__` 无误报；只拦截迟到重写相对前态新引入的未知属性访问。
- **I-6**：S-3 只在 Review 前有 sandbox 成功快照且 Review 后 sandbox 仍失败时回滚；恢复后 `runs_ok=True/score=1.0`；无快照且 sandbox 失败时不报成功；无 sandbox 时保持 legacy `score=1.0`。
- **I-7**：所有写盘仍经既有 P-384 事务与 `granted_write_files`；任何新诊断/日志不包含完整生成代码、隐私凭证或 RFC1918 地址。
- **I-8**：终局仍由 Stage wrapper/entrypoint/probe/gates 判定；本三单元不改变 stage exit code（除由正确回滚/拦截带来的正常结果变化），不引入提前抛异常。

### 6.2 T1 红→绿测试清单（建议）

| ID | 单元 | 场景（红） | 通过条件（绿） |
|---|---|---|---|
| T-S1-1 | S-1 | `config.py` 定义 `ExperimentConfig`（含 `seed`/`T`），`_find_config({"config": mod})` 返回 `None` | 返回 `ExperimentConfig` 实例；`_ProbeConfig` 含真实 `seed`/`T` + `REDUCED` |
| T-S1-2 | S-1 | 同时存在 `Config` 与 `ExperimentConfig` | 仍优先 `Config`（兼容旧行为） |
| T-S1-3 | S-1 | 多个 `*Config` 中首个不可无参实例化 | 跳过异常类，选择下一个可实例化类；顺序确定 |
| T-S1-4 | S-1 | `PROBE_CONFIG_DISCOVERY_ENABLED=False` + `ExperimentConfig` | `_find_config` 返回 `None`，`_ProbeConfig(None)` 仍只含 `REDUCED`（旧行为） |
| T-S1-5 | S-1 | 真实 `data.py` 访问 `config.n_points` 而 `ExperimentConfig` 无该字段 | probe 错误明确缺失 `n_points`、不再先报缺 `seed`（错误类型仍可为 `_ProbeConfig` 包装实例）；诊断/日志不伪报 `seed` |
| T-S2-1 | S-2 | `before`: `data.py` 使用 `config.T`（声明字段）；`after`: 改为 `config.n_points` | `config_contract_delta_problems` 命中 `data.py`；`_guard_rewrites`/`_merge_late_write` 拒绝改写并保留 `before` 文件，记录 `config_contract_regression` |
| T-S2-2 | S-2 | `after`: `data.py` 仍使用 `config.T`（已声明字段） | 不产生新问题，改写可被接受（零误报） |
| T-S2-3 | S-2 | `config.py` 删除仍被 `data.py` 使用的 `seed` 字段 | 拒绝 `config.py` 改写并指出受影响文件/属性 |
| T-S2-4 | S-2 | `data.py` 使用 `getattr(config, "n_points", ...)` 或配置类含 `__getattr__` | 不误报（no-op） |
| T-S2-5 | S-2 | `CONFIG_CONTRACT_GUARD_ENABLED=False` + 同上错误改写 | 放行（旧行为），无新日志/trace |
| T-S2-6 | S-2 | probe repair 候选新引入未知 config 字段 | 候选在既有契约检查被拒，P-384 事务回滚，`exp_dir` 不被污染 |
| T-S3-1 | S-3 | 初始 sandbox OK；Review 把 `data.py` 改成未知字段；post-review sandbox 崩溃且 exec-fix 修复失败 | 恢复 Review 前快照；`runs_ok=True/score=1.0`；`codegen_diag["review_rollback"]` 记录 reason/digest；日志有 rollback |
| T-S3-2 | S-3 | 初始 sandbox OK；Review 改写后 post-review sandbox OK | 保留 Review 文件，不触发 rollback；`score=1.0` |
| T-S3-3 | S-3 | 初始 sandbox 即失败（无 pre-review 成功快照）；Review 后仍失败 | 不回滚；`runs_ok=False, score=0.0`（有 sandbox 情况下） |
| T-S3-4 | S-3 | sandbox 不可用/未运行（`ran=False`） | 保持 legacy：`runs_ok=True, score=1.0`（非空 files） |
| T-S3-5 | S-3 | `REVIEW_ROLLBACK_ON_EXEC_FAIL_ENABLED=False` + T-S3-1 场景 | 不回滚、不写 `review_rollback`，保持旧错误文件与旧 score 行为 |

### 6.3 命令与门禁（T1 实施批执行）

- 定向：`python -m pytest tests/test_p396_config_contract_probe_config.py -q`（T1 新建；名称可随实施调整）
- 回归：`python -m pytest tests/test_p262*.py tests/test_p375*.py tests/test_p384*.py tests/test_p386*.py tests/test_p387*.py tests/test_p388*.py tests/test_p389*.py tests/test_p391*.py tests/test_p393*.py tests/test_p395*.py -q`
- 全量：`python -m pytest -q`（基线：当前 main 全量需确认；历史基线 5512 passed / 6 既有环境性失败 / 111 skipped，T1 实施不得新增失败）
- 本批（P-396 立项）门禁：`dc_validator`、`step_enforce`（本地 + `--base main`）、`spec_runner step-gate --session ... --expect research design implement verify finalize`、`verify-anchor`、`console_gen --check`、`repo_stats --check`、`private_config_check`、`grandfather_gate`、`ci_coverage_check`、`rework_graph_check`、`blackbox_check`、`code_agent_wiring_check`。

---

## 7. 与既有约束对账及建议实施顺序

### 7.1 与既有约束对账

| 约束 | 对账 |
|---|---|
| 零新增第三方依赖 | S-1 stdlib `inspect`/`dataclasses`；S-2 stdlib `ast`；无新包 |
| 不改退出码/门禁/pre-commit/CI | 三个单元不新增 exit class/gate；S-3 不提前抛异常；终局仍由既有 gates/probe 决定 |
| 保留 P-262/P-375/P-384/P-386/P-387/P-388/P-389/P-391/P-393/P-395 语义 | S-1 只改 `_find_config` 发现；S-2 新增独立 helper/reason，不动既有问题集合；S-3 只在 Review 后新增快照/回滚/score 收敛；不触碰 P-395 S-1/S-2 代码 |
| 既有文档/门禁/Spec workflow | 本批创建 RESEARCH/DESIGN、PROGRESS P-396 行、session（digest 6 文档）与派生视图；不改代码/测试，后续 T1 补 IMPLEMENTATION/CHECKLIST |
| 不得出现私网 IP/凭证 | `<C-STATION-HOST>` 代指；trace 只记文件名/属性名/digest |
| 3 个既有 dirty 文件/未跟踪产物 | 本批不触碰；后续 T1 亦仅改 P-396 范围文件 |

### 7.2 建议实施顺序（后续 T1）

1. **T1-a（S-1）**：先实现 `integration_probe.py` 配置类发现与 `_ProbeConfig` 保留，配套 T-S1-1..T-S1-5；验证 C-18 同类错误从 `_ProbeConfig` 假错误变为真实配置字段错误；回退开关单测。
2. **T1-b（S-2）**：在 `codegen_evidence.py` 实现纯函数与测试 T-S2-1..T-S2-6，再接入 `code_agent.py` 的 `_guard_rewrites`/`_merge_late_write` 与 probe 候选 `_new_contract_issues`；确认 P-317/P-342 既有 late-write 测试零回归。
3. **T1-c（S-3）**：在 `code_agent.py` 增加 `_last_exec_fix` 跟踪、Review 前快照与回滚 diag，配套 T-S3-1..T-S3-5；确认 P-386/P-387/P-389 相关 fake PM / sandbox 测试零回归。
4. 三个单元全部落盘后统一跑定向 + 回归 + 全量 pytest + Spec 全门禁；按惯例后续再安排 C 站现场复验并登记为 C-19。

---

## 8. 未决项与回退（四元块摘要）

| 编号 | 决策 | 主要判据 | 回退/关闭 | 未决项 |
|---|---|---|---|---|
| D-1 / S-1 | `_find_config` 扩展 `*Config` 无参实例化发现，`_ProbeConfig` 保留真实 base 属性、不伪造字段 | `ExperimentConfig` 可发现；真实错误透传；`Config` 优先；开关关闭恢复旧行为 | `PROBE_CONFIG_DISCOVERY_ENABLED=False` | `config_class` 诊断字段是否加入 probe raw（T1 确认既有快照容忍度） |
| D-2 / S-2 | `config_contract_delta_problems` 静态 AST 回归守卫，接入 `_guard_rewrites`/`_merge_late_write`/`_new_contract_issues` | 新未知字段被拒保留旧文件；合法字段/动态配置无误报；config 删字段被拒；trace 可定位 | `CONFIG_CONTRACT_GUARD_ENABLED=False` | 动态配置类（`__getattr__`/`**kwargs`）识别边界与字段抽取测试夹具（T1 固化） |
| D-3 / S-3 | Review 前 sandbox 成功快照；Review 后仍失败时回滚并记录 `review_rollback`；`runs_ok`/`score` 反映 sandbox 结果 | 回滚保留可运行版本；成功 Review 不被误回滚；无快照失败 score 0；无 sandbox legacy | `REVIEW_ROLLBACK_ON_EXEC_FAIL_ENABLED=False` | `failed_digest` 计算需对应 reviewed_files；diag 摘要键名与既有 `CODEGEN_DIAG_KEYS` 兼容（T1 确认） |
| 后续观察（不在本批） | probe repair 预验 `no_progress` 后的重试策略；probe repair 候选摘要持久化 | P-384 既有事务零回归优先 | 不引入开关（本批保持现状） | T1 实施后视 C-19 结果再评估是否立项 |

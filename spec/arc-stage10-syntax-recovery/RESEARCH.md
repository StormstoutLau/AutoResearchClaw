---
id: arc-stage10-syntax-recovery-RESEARCH
type: design
version: 1.1
status: verified
date: 2026-12-17
depends: [arc-stage10-filename-echo-compile-gate-DESIGN, arc-stage10-repair-surface-guards-DESIGN]
upstream: arc-stage10-repair-surface-guards-DESIGN
---

# 调研：Stage 10 生成期语法故障恢复与重试诊断——回灌修复、确定性上移、提示约束、异常重试与诊断补齐

> **Feature**: arc-stage10-syntax-recovery（P-385 立项批，T3 / Layer-0；零代码 / 零门禁）
> **创建日期**: 2026-12-17
> **状态**: verified（Step 1-2 调研完成；机制设计草案见 [DESIGN.md](./DESIGN.md)）
> **修订**: v1.1（2026-12-17，P-385 异构复审 R-1 订正：§3.1.1 蓝图首档输出预算由 4096 订正为 8192）
> **Spec 步骤**: Step 1-2（实施留后续 T1 批）

---

## 1. 调研目标

**核心问题**：

1. P-384 部署后的 C 站现场 Stage 10 在 CodeAgent Phase 2 因 `main.py: generated module does not compile (line 30): from __future__ imports must occur at the beginning of the file` 失败（2642.3 s / 48,648,743 tokens），该失败是单点偶发还是系统性？同一模型/同一题目的 p377 为何成功？
2. 针对该失败的五条建议方向——（a）生成期语法错误回灌修复、（b）错位 `from __future__` 确定性上移、（c）生成提示增加 future import 位置规则、（d）异常路径与重试/退出类对齐、（e）诊断补齐——外部学术、官方工具与工程实践分别提供了哪些可复用锚点、反例与代价约束？
3. 既有防护（P-268 compile 门与首行文件名剥离、P-314/P-346 契约修复、P-375 截断防护、P-247/P-251 exit_class、Stage 10 `max_retries=2`）哪些已生效、哪些被绕过、为什么没有阻止整阶段失败？
4. 外部资料是否表明「确定性改写」本身也可能引入该错误、单纯自纠是否可靠、语法约束解码与整阶段重试是否值得作为主方案？

## 2. 调研方法

### 2.1 使用的工具

| 工具 | 用途 | 查询 / 对象 |
|------|------|------------|
| 仓内 Read / Grep / PowerShell | 本仓代码与机制覆盖核对（E1） | `researchclaw/pipeline/code_agent.py`、`researchclaw/pipeline/executor.py`、`researchclaw/pipeline/stage_verdict.py`、`researchclaw/pipeline/stage10_gates.py`、`researchclaw/pipeline/contracts.py`、`researchclaw/prompts/shared.py`、`spec/arc-stage10-filename-echo-compile-gate/`、`spec/arc-stage10-repair-surface-guards/` |
| C 站只读取证（ssh + tar/scp） | 读取 p384 现场产物与历史 run 日志（E1） | `~/arc-runs/p384-onsite-stage10/`（`decision.json`、`stage_verdict.json`、`steps.jsonl`、`llm_calls.jsonl`、`attempts/stage-10/attempt-30.json`、`p384-stage10.log`）与 `~/arc-runs/*` 全量日志/Experiment 文件扫描 |
| WebSearch | 官方文档、论文页面、工具文档与工程案例检索 | Python Language Reference、PEP 236、Pylint W0410、Ruff F404、JetBrains Inspectopedia、Aider、nbdev、arXiv 页面、Microsoft Learn、ACL Anthology |
| WebFetch | 逐页核验文档/论文/ACL/GitHub API 元数据 | `pylint.readthedocs.io`、`docs.astral.sh`、`jetbrains.com/help/inspectopedia`、`aider.chat`、`nbdev1.fast.ai`、`aclanthology.org/2024.findings-acl.124/`、`export.arxiv.org/api/query`、`api.github.com/repos/hhatto/autopep8/issues/851`、`learn.microsoft.com` |
| GitHub Search API（WebFetch） | 检索该错误在公开社区的出现面与相关 PR | `api.github.com/search/issues?q="from __future__ imports must occur at the beginning of the file"`（total_count=615）；`api.github.com/repos/hhatto/autopep8/issues/851` |

> 说明：外部论文均经 **arXiv API 元数据核验**（标题/作者/发布与更新日期）；外部官方文档与 GitHub PR 经 WebFetch 页面正文核验；ACL 论文经 ACL Anthology 页面核验。未回抓论文全文，论断以其摘要/页面摘录为准。

### 2.2 调研范围

- **时间范围**: 2015–2026（LangChain/自纠与编译反馈论文 2023–2024；Python future statement 规则与 linter/IDE 检查；autopep8 2026-12 PR）
- **领域**: LLM 代码生成与自修复、编译器反馈与语法错误恢复、Python `__future__` 语义与静态检查、编码智能体（Aider）编辑后 lint/test 回路、瞬时故障重试与错误分类、语法约束解码
- **排除**: 与生成期语法错误/重试/诊断无关的模型架构、训练与领域科学内容；新增第三方运行时依赖的库选型（只作对照）

### 2.3 调研档位（S0 / S1 / S2）

- **档位**: **S2 探索型**（新失败模式 + 方法学选择 + 跨生态案例）
- **最小来源**: 外部 ≥5 条且 ≥1 条 T1；**实际**: 外部 16 条（T1 论文/标准/官方文档 15 条：S-1..S-15；T2 维护者 PR 1 条：S-16），另含 GitHub 错误面检索 1 项，加内部 E1 现场与历史扫描
- **豁免说明**（S1 必填）: 不适用（本批非 S1）

### 2.4 降级链

| 目标通道 | 实际走到 | 结果 |
|---------|---------|------|
| 学术元数据（arXiv API） | WebFetch `export.arxiv.org/api/query` 两批（4 篇 + 2 篇） | 全部命中（2304.05128v2、2306.09896v5、2305.11738v4、2310.01798v2、2403.01632v4、2403.16792v3），元数据以 API 返回为准 |
| 官方文档/工具文档（WebFetch） | Pylint、Ruff、JetBrains、Aider、nbdev、Microsoft Learn、ACL Anthology | 全部命中正文；Python 文档页 WebFetch 截断在 §7.1-§7.2，future statements 段落以 WebSearch 命中的正文摘录核验 |
| GitHub 社区/PR（GitHub API） | 精确错误短语全局 issue 搜索（total_count=615）与 autopep8 PR #851 | 命中；针对 LLM/Coding Agent 的专门同错 issue 未检索到，不伪造社区案例 |
| 通用搜索（WebSearch） | 精确错误短语与工具/论文检索 | 命中官方文档与 GitHub 页面；StackOverflow 限定检索未返回对应问答页（只返回无关列表/PyPI） |
| 本仓 / C 站（Read/Grep/ssh） | 实读代码与 p384 现场产物；扫描历史日志与生成文件 | 全部内部锚点命中（E1 读数见 §3.1） |

### 2.5 标准工具复用检查（立项前置）

| 问题域 | 候选标准工具 | 接入成本 | 许可 / 离线约束 | 判定 |
|--------|-------------|---------|----------------|------|
| 检测错位 `__future__` | Pylint `misplaced-future`（W0410）、Ruff `late-future-import`（F404） | 低（静态检查） | 均不在 [pyproject.toml](../../pyproject.toml) 依赖清单；引入即违反「零新增第三方依赖」；且它们只报告、不修复生成流程 | 不接入运行时；作为规则口径与外部佐证（S-3/S-4/S-5） |
| 错位 `__future__` 自动修复 | JetBrains `PyFromFutureImport` quick-fix（把 import 移到文件开头）；autopep8 的 `fix_e402`（反例：多 future 语句时插错位置导致编译失败） | 低-中 | IDE 检查器不可脚本化复用于离线；autopep8 需新增依赖且存在反例 | **借鉴 quick-fix 语义自研 stdlib 版本**（S-2）：仅移动顶层 future import，移动后 compile 复验 |
| 生成期语法错误回灌 | Aider 的 lint/test 自动回路（AI 编辑后 lint/test，非零退出把错误回灌给模型修复）；编码智能体的 compile/test feedback | 低 | 仅作工程模式参考；Aider 用 tree-sitter/lint 工具链，ARC 已具备 `compile()` 与 `_chat` | **复用既有 `_chat` + compile 校验自研 1 轮定向修复**（S-1），不新增依赖 |
| 语法约束解码 | SynCode (arXiv:2403.01632) 的 CFG/DFA mask store | 高 | 需改 LLM 解码层/推理端点；ARC 通过本地 OpenAI 兼容端点调用，无法强制 mask；引入新引擎/依赖 | 不接入运行时；记录为替代方案（预防性但不可控） |
| 重试/异常分类 | Azure Architecture Center 瞬时故障处理指南（先判定 transient/long-lasting/terminal，仅重试 transient，记录重试次数） | 低 | 官方文档指南；仓内已有 `exit_codes` 与 `should_retry` | **复用既有 exit_class 政策**补齐异常路径（S-4），不新增第三方库（不引入 tenacity 等） |
| 诊断留痕 | Python 内建 `SyntaxError`（`lineno`/`msg`/`offset`/`text`）与既有 `module_failures.jsonl`/`stage_verdict` | 低 | stdlib + 既有 JSONL | **补齐 details 与排序 bug**（S-5），零新依赖 |

- **自研理由**：上述工具分别只解决「检测一条规则」「IDE 内手动 quick-fix」或「通用 lint 回路」；ARC 需要的是**在 Stage 10 Phase 2 模块生成边界内**完成「确定性上移 → 失败回灌 1 轮 → 复验 → fail-fast 保留 → trace/diagnostic 落盘」的闭环，且必须保持 P-268/P-314/P-346/P-375/P-384 既有语义与零新增依赖，无法直接引入外部库。
- **未采用工具的证据**：`pyproject.toml` 依赖清单无 pylint/ruff/autopep8/libcst；模型服务为本地 OpenAI 兼容端点，无法插入 SynCode 解码 mask；IDE quick-fix 仅交互场景可用。

## 3. 调研发现

### 3.1 前几轮现场与机制核对（内部 E1）

#### 3.1.1 P-384 C 站现场失败链

> 现场位置：C 站 `seaviv`（`<C_STATION_HOST>`），部署树 `~/arc-p384-src`（`git archive c400f6a` 解包），run `~/arc-runs/p384-onsite-stage10`（从 `p377-onsite-stage10` 复制，清除旧 `stage-10` 与 `deploy_manifest.json`）。

| 项 | 读数 | 证据 |
|---|---|---|
| 运行结果 | **FAILED**，耗时 **2642.254 s**，tokens **48,648,743**，attempt 30，decision=`retry` | `stage-10/stage_verdict.json`、`attempts/stage-10/attempt-30.json`、`stage-10/decision.json` |
| 失败错误 | `main.py: module extraction failed (syntax_error) — refusing to continue with a missing or partial module` | `stage-10/decision.json`、`p384-stage10.log` L106-L140 |
| Blueprint 过程 | 13:02:57–13:30:02 经 8192→32768→65536 ladder（首档为默认输出预算 8192=`DEFAULT_OUTPUT_TOKENS`，[limits.py L32](../../researchclaw/llm/limits.py#L32)；对应 `llm_calls.jsonl` 第 2-4 条）截断、compact 请求、segmented 切换（含 2 次 YAML 解析错误）后采用 **segmented blueprint：7 文件、4422 字符** | `p384-stage10.log` L35-L78、run 级 `llm_calls.jsonl` 第 2-4 条、`stage-10/architecture_spec.yaml` |
| Phase 2 生成 | `config.py`、`data.py`、`models.py`、`training.py`、`methods.py`、`evaluate.py` 均 done（`steps.jsonl` seq 2-7）；`main.py` 生成 13:44:33→13:46:27（114.075 s） | `stage-10/steps.jsonl`、run 级 `llm_calls.jsonl` 末行 |
| `main.py` LLM 调用 | `prompt_tokens=20470`、`completion_tokens=6329`、`max_tokens=8192`、`finish_reason=stop`、`truncated=false` | run 级 `llm_calls.jsonl` 末行（`status/stop`，无截断重试） |
| 编译失败点 | `compile(code, "main.py", "exec")` 报 `SyntaxError: from __future__ imports must occur at the beginning of the file`，**line 30**；抛 `ModuleExtractionError(reason="syntax_error")` | `p384-stage10.log` L106-L140、[code_agent.py L2276-L2304](../../researchclaw/pipeline/code_agent.py#L2276-L2304) |
| 诊断缺失 | `stage-10/` 无 `module_failures.jsonl`、无 `codegen_evidence.json`、无 `repair_trace.jsonl`；`llm_calls.jsonl` 只有 prompt/response sha256 | C 站 `ls stage-10/` 与 `find` 扫描（见 §3.1.4） |
| 错报字段 | `stage_verdict.json` 的 `exit_class="ok"`，而 `attempt-30.json` 为 `exit_class="retryable"`、`exit_code=75` | 两者对比 + `stage_verdict.py` 排序 bug（§3.1.4） |

- **原始 `main.py` 无法回看**：I-2 仅保存 digest；`_record_module_failure` 只在 `details` 非空时写 `module_failures.jsonl`，而 `syntax_error` 分支未传 `details`（[code_agent.py L1337-L1354](../../researchclaw/pipeline/code_agent.py#L1337-L1354)、[L2291-L2299](../../researchclaw/pipeline/code_agent.py#L2291-L2299)）。从 line 30 可判定 future import 前已有实际语句（不是首行文件名回显形态）；具体前文不可考。

#### 3.1.2 历史频率与同模型对照

| 统计项 | 读数 | 说明 |
|---|---|---|
| C 站全量日志去重（md5） | **84** 份 unique `.log`/`.stdout` | 同一错误被复制到多 run 目录，去重后统计 |
| `from __future__`/compile 失败事件 | **2 起**：b17（2026-12-03，`adjoint_monitors.py` line 18，首行裸文件名回显）与 p384（2026-12-17，`main.py` line 30） | 两次均使用同一模型 `halogen-qwen3.8-flash-next`；b17 已由 P-268 修复首行回显 + compile 门 |
| 近期有 `stage-10/decision.json` 的 run | 7 个：p343 done(3746.2 s)、p346 done(2860.9 s)、p373 failed(identifiability gate)、p374 failed(probe)、p375 failed(probe)、p377 done(6448.0 s)、**p384 failed(syntax)** | 编译期失败 1/7；p377 与 p384 同题同模型同 Stage-09 计划 |
| 已落盘生成模块扫描 | **35** 个 `experiment/*.py`，**2** 个含 `from __future__ import annotations`（p374 `methods.py:3`、p377 `training.py:3`，均为 docstring 后第 3 行合法位置），**0** 个 compile 失败 | 模型有稳定写 future import 的倾向（约 5.7% 文件） |
| p377 vs p384 蓝图/输入差异 | p377：6 文件 / 2374 字符 / `->` 2 处 / `Tensor` 0 处；p384：7 文件（含 `models.py` 类方法签名）/ 4422 字符 / `->` 26 处 / `Tensor` 32 处；p384 `main.py` prompt 20470 tokens | 两 run 蓝图均走 segmented 路径；p384 首次包含 P-381 的 17-19 条生成规则。相关但非因果证据（原始输出缺失） |

**判定**：触发是**低概率模型输出错误（偶发）**；但同一模型两周内两次触发 `from __future__` 位置类错误、且约 6% 生成文件带 future import，属**会复发的故障类**；由于管线侧只有检测没有恢复，每次触发都造成整阶段报废（系统性放大）。

#### 3.1.3 既有机制覆盖审计

| 机制 | 应有作用 | 本次是否生效 | 原因 / 证据 |
|---|---|---|---|
| P-268 模块边界 `compile` 门（[code_agent.py L2276-L2304](../../researchclaw/pipeline/code_agent.py#L2276-L2304)） | 抓 `ast.parse` 漏掉的编译错误并快速失败 | **已生效** | 44 min 时模块边界报错，避免拖到阶段末 smoke（约 2 h 浪费）；但设计即直接 `raise ModuleExtractionError`，无回灌修复 |
| P-268 首行文件名剥离（[`_helpers.py` L676-L707](../../researchclaw/pipeline/_helpers.py#L676-L707)） | 剥离首行回显的裸文件名/标记 | 与本次无直接关系 | 只删首行且命名当前文件；本次错位在 line 30（前面有真实语句），不同于 b17 的 line 18 首行回显形态 |
| P-268 修复回复 compile 校验（`validate_syntax`、`_is_parseable`、`_valid_single_file`） | 拒收含错位 future 的修复回复 | 未到达（本次未发起修复） | 残留缺口：[code_agent.py L4015-L4022](../../researchclaw/pipeline/code_agent.py#L4015-L4022) `_accept_repair_files` 仍只用 `ast.parse`，与 P-268 A-5 口径不一致 |
| P-314/P-346 符号契约修复（整文件 / symbol-only / 常量默认回填） | 缺失声明符号/签名时定向修复 | 不触发 | 只在 `file_contract_violations` 非空时触发；p384 蓝图 `main.py` 仅有 `purpose`/`max_lines`，无声明符号，且 compile 检查在其后 |
| B-34 M1-b / P-375 截断/空响应防护 | 拒收截断/空回复 | 不适用 | `finish_reason=stop`、`truncated=false`、`completion_tokens=6329`，无截断重试记录 |
| Phase 2.5 `_hard_validate_and_repair`（4 轮，[code_agent.py L2544](../../researchclaw/pipeline/code_agent.py#L2544)）与 `_exec_fix_loop`（[L4090](../../researchclaw/pipeline/code_agent.py#L4090-L4107)） | 语法/运行错误可由定向修复处理 | **执行不到** | 均在 `_phase2_sequential_generate` 返回后运行；P-268 把 compile 门放进 Phase 2 直接 raise，绕过了 b17 时曾实际触发过的 `Targeted repair: ... SyntaxError` 路径 |
| P-303 确定性修复 `_apply_deterministic_fixes`（[L2738-L2776](../../researchclaw/pipeline/code_agent.py#L2738-L2776)） | 确定性修局部问题 | 不适用 | 只有 `auto_fix_unbound_locals` 与 `fix_parameter_resets`，无语法/future 修复；位于 hard validation 阶段 |
| Stage 10 契约 `max_retries=2`（[contracts.py L101-L109](../../researchclaw/pipeline/contracts.py#L101-L109)） | 阶段失败自动重试 | **未生效** | `_call_with_retries`（[executor.py L615-L637](../../researchclaw/pipeline/executor.py#L615-L637)）只对返回的 FAILED 结果重试，不捕获异常；`ModuleExtractionError` 冒到外层 `except`（[L755-L763](../../researchclaw/pipeline/executor.py#L755-L763)）才构造 StageResult，重试循环已结束；`exit_class=None` 留给 runner 事后分类（attempt-30 = retryable/75） |
| 退出类策略（[stage10_gates.py L24-L35](../../researchclaw/pipeline/stage10_gates.py#L24-L35)） | 仅重试 infra/server/capacity | 未参与 | 因异常绕过 `should_retry` 判定；`should_retry(None)` 为历史兼容返回 True |
| 生成提示（[shared.py L1206-L1318](../../researchclaw/prompts/shared.py#L1206-L1318)） | 约束代码格式 | 无此规则 | 19 条 CRITICAL Rules 中没有 future import 位置/import 顺序要求 |
| Probe 门 / P-311 / P-375 / P-384 G-3+G-4 / P-330 写盘前预检 | 后段修复、预验与契约 | 未到达 | 均在 CodeAgent 返回之后 |

#### 3.1.4 诊断与可观测缺口

| 缺口 | 事实 | 影响 |
|---|---|---|
| `module_failures.jsonl` 未写 | `_record_module_failure` 仅当 `details` truthy 才写；`syntax_error` 调用（[code_agent.py L2291-L2299](../../researchclaw/pipeline/code_agent.py#L2291-L2299)）未传 `details` | postmortem 无结构化 failure 行（缺 line/msg） |
| 失败时 `codegen_evidence.json` / `_codegen_diag` 未落盘 | Phase 2 直接 raise，`_write_codegen_evidence` 未执行 | 失败 run 无 `codegen_diag`（如 `module_failures` 列表） |
| `stage_verdict.exit_class` 误报 `"ok"` | `_attempts()` 对 `attempt-*.json` 做字符串排序取 `[-1]`（[stage_verdict.py L104-L112](../../researchclaw/pipeline/stage_verdict.py#L104-L112)），`attempt-9.json`（旧成功，exit_class=ok）排在 `attempt-30.json` 之后 | 诊断字段误导：实际 attempt-30 为 `retryable/75`，verdict 显示 `ok` |
| 原始代码不留存 | I-2 digest-only（`llm_calls.jsonl` 只有 sha256） | 无法确认 line 30 前文是 import 块还是其他语句 |
| `_accept_repair_files` 用 `ast.parse` | [code_agent.py L4015-L4022](../../researchclaw/pipeline/code_agent.py#L4015-L4022) 仅 `ast.parse`，与 `validate_syntax`/`_is_parseable` 的 compile 口径不一致 | 修复回复中错位 future 可能先被接受、下一轮 `hard_validate` 再报（非本次原因，属残留缺口） |

### 3.2 外部案例与文献

#### 3.2.1 Python 规则与工程工具对「错位 `__future__`」的处理

- **语言规则（S-1）**：Python Language Reference §7 "Simple statements → Future statements" 明确：future statement 必须出现在模块顶部附近，其前只允许 module docstring、注释、空行和其他 future statements；PEP 236 给出同一规则与语法形式。`from __future__` 放在其他 import/语句之后即编译期 `SyntaxError`（与 p384 现场错误一致）。
- **静态检查器（S-2、S-3）**：Pylint 有 `misplaced-future / W0410`（消息：`__future__ import is not the first nondocstring statement`）；Ruff 有 `late-future-import (F404)`（correctness 类，示例 `from pathlib import Path` 后接 `from __future__ import annotations` 会 `SyntaxError`，并给出正确顺序）；JetBrains PyCharm/IntelliJ Inspectopedia 有 `PyFromFutureImport` 检查，报「Improper position of from `__future__` import」，其 **quick-fix 正是把 future import 移到文件开头**（`a = 1; from __future__ ...` → `from __future__ ...; a = 1`）——这是 S-2 确定性上移的直接工程先例。
- **代码生成/导出工具（S-2、S-3）**：nbdev 的 Export to modules 文档明确因为「`__future__` imports must occur at the beginning of the file」，允许在 cell flags 区写 `#|export from __future__ import annotations`，由导出器把 future import 放到生成模块顶部——说明**生成链路对 future import 位置负责**已有先例。
- **确定性改写也会制造该错误（S-2 反例）**：autopep8 PR #851（2026-12-14，open）标题「Fix E402: keep moved imports below every `__future__` import」；PR 正文显示 `has_future_import()` 在第一条 future import 后提前返回，`fix_e402` 将移动的 import 插进多条 future import 中间或注释之后，导致格式化结果 `compile()` 报 `SyntaxError: from __future__ imports must occur at the beginning of the file`（仓库内 `test/test_suite.py`、`test/acid.py` 复现）。**教训**：S-2 的确定性移动必须保留 future 块相对顺序并在改写后 compile 复验，失败即不应用。
- **社区错误面**：GitHub Search API 精确查询 `"from __future__ imports must occur at the beginning of the file"` 返回 `total_count=615`（`incomplete_results=false`，2026-12-17）。未检索到专门针对 LLM/Coding Agent 的同错 issue；但错误面广、工具链已有检查与 quick-fix 证明这是长期存在的 Python 工程陷阱。

#### 3.2.2 LLM 自修复与外部反馈

- **Self-Debugging（arXiv:2304.05128v2）**：教模型通过少样本演示对生成程序做自我调试；有执行结果/单元测试反馈时提升显著（TransCoder/MBPP 最高 +12%），无单测时靠代码解释也有 +2-3%（Spider）。→ 支持 S-1：把编译器 `SyntaxError`（行号+消息）作为外部反馈回灌，比纯自纠更可靠。
- **Is Self-Repair a Silver Bullet for Code Generation?（arXiv:2306.09896v5，ICLR 2024）**：计入修复成本后自修复收益常有限、随数据子集波动；反馈质量是瓶颈（换更强模型/人类反馈显著提升）。→ 支持「局部 1 轮低成本修复」而非「整阶段多次重试」；同时说明反馈质量比次数重要（S-1 必须给出准确 `line`/`msg`）。
- **CRITIC（arXiv:2305.11738v4，ICLR 2024）**：LLM 通过与外部工具（搜索/代码解释器）交互获得反馈再修正，外部反馈对持续自我改进至关重要。→ 支持编译器作为工具的 verify-then-correct。
- **Large Language Models Cannot Self-Correct Reasoning Yet（arXiv:2310.01798v2，ICLR 2024）**：无外部反馈时 LLM 内在自纠不可靠，甚至性能退化。→ 直接反对「只靠 prompt 或模型自觉」；必须有机械校验与外部反馈。
- **INTERVENOR（Findings of ACL 2024，pp.2081-2107）**：双角色（Code Learner/Code Teacher）+ 编译器反馈的 Interactive Chain-of-Repair；论文摘要指出借助编译器反馈可准确识别 syntax error 与 assertion error 并给出修复指令。→ 支持编译器反馈的定向修复方向。
- **CoCoGen（arXiv:2403.16792v3）**：用静态分析/编译器反馈迭代修正项目级上下文失配，Python 代码生成相对 vanilla LLM 提升超过 80%。→ 支持 S-1「针对单个模块的编译器反馈修复」思路。

#### 3.2.3 预防方案：语法约束解码

- **SynCode（arXiv:2403.01632v4）**：基于 CFG 的语法约束解码（DFA mask store），在 Python/Go 上减少 96.07% 语法错误，JSON 上消除全部语法错误。→ 证明「语法错误是生成期可预防问题」，但需要改推理/解码层；ARC 走本地 OpenAI 兼容端点、不能强制 mask，且引入新引擎违反零新增依赖，本批不采纳（记录为替代方案）。

#### 3.2.4 编码智能体回路与重试分类

- **Aider — Linting and testing**：每次 AI 编辑后自动 lint/test；非零退出码把 lint/test 错误输出回传给模型，由模型尝试修复；对编译型语言也建议用 `--lint-cmd`/`--test-cmd` 做编译检查并回灌。→ 支持 S-1「lint/compile 错误回灌模型修复」为行业常见闭环模式；但 Aider 的回路在编辑后持续触发，而 ARC Phase 2 在生成边界直接 fail-fast，缺少这一小回路。
- **Microsoft Learn — Best practices for transient fault handling**：先判定故障是 transient、long-lasting 还是 terminal；只对可判定为 transient 的故障重试；记录重试次数并配置策略。→ 支持 S-4：异常路径必须显式分类（不可把未知异常/确定性编译错误盲当成可重试瞬态故障，也不能让异常绕过重试策略），并修正 `exit_class` 诊断。

### 3.3 发现的空白

1. **生成期语法错误无本地恢复**：Phase 2 在 compile 失败时直接 `ModuleExtractionError`；下游本可处理 SyntaxError 的 `_hard_validate_and_repair`/`_exec_fix_loop` 被绕过。
2. **确定性上移能力缺失**：对唯一一个错误消息（错位 future import），没有 JetBrains quick-fix 等价的 stdlib codemod，导致本可零 LLM 成本修复的形态消耗整阶段。
3. **提示层无位置约束**：生成提示无 future import 规则。
4. **异常路径破坏重试/退出类契约**：`@_call_with_retries` 不捕获异常、`StageResult.exit_class` 未在异常路径赋值，配置的 `max_retries=2` 对异常失败形同虚设，同时 `stage_verdict.exit_class` 因字典序 bug 误报 `ok`。
5. **诊断不完整**：`syntax_error` 无 `module_failures.jsonl` 明细、无失败时 diag 落盘、原始代码不可回溯；`_accept_repair_files` 仍用 `ast.parse`。

## 4. 综合分析

### 4.1 关键发现总结

1. p384 失败是模型偶发生成错误（`from __future__` 位于 line 30）叠加**管线恢复缺口**：P-268 compile 门正确检测并快速失败，但上游未恢复、下游修复不可达、阶段重试失效。
2. 外部证据一致表明：外部机械反馈（编译器/lint）优于纯自纠；确定性 quick-fix 对固定错误形态零成本；但确定性改写本身必须 compile 复验（autopep8 PR #851 反例）。
3. 重试应按错误类别克制：只重试 transient；确定性生成错误应走局部 1 轮修复与显式 `exit_class`，避免整阶段重试的高成本（每次 ~44 min / ~48M tokens）。

### 4.2 技术 landscape（方案对比）

| 方案 | 定位 | 成本 | 风险 | 结论 |
|---|---|---|---|---|
| S-1 生成期 1 轮回灌修复 | 恢复（主） | 1 次小 LLM 调用（~1-2 min） | 模型再次失败；需预算/截断保护 | 推荐 |
| S-2 错位 future 确定性上移 | 恢复（快速路径） | 纯本地毫秒级 | 移动错误或引入其它变化；需严格边界+compile 复验 | 推荐（先于 S-1） |
| S-3 提示位置规则 | 预防（软） | 0 | 模型仍可能违反；不可核验 | 推荐（配套） |
| S-4 异常路径 exit_class/重试对齐 | 契约正确性 | 低 | 改 executor 通用路径需回归；未知异常分类边界 | 推荐（按 D-3 定边界） |
| S-5 诊断补齐 | 可观测 | 低 | 仅写行号/消息，不泄代码正文 | 推荐 |
| 整阶段重试 2 次兜底 | 恢复（粗） | 每次 ~44 min / 48M tokens | 成本不可接受；确定性错误重复概率高；掩盖根因 | 拒绝为主方案 |
| 引入 Ruff/Pylint/autopep8/LibCST | 检测/改写 | 新增依赖与打包/离线成本 | 违反零新增依赖；autopep8 已有引入该错的反例 | 拒绝 |
| SynCode 语法约束解码 | 预防（硬） | 改解码层/新依赖/端点不支持 | 本仓无法控制本地 OpenAI 兼容端点 | 拒绝（记录替代） |
| 放宽 compile 门（只 `ast.parse`） | 绕过 | 0 | 错误延迟到 smoke/更后，2.5 h 浪费回归 | 拒绝 |

### 4.3 研究空白

- 本项目尚无「生成期语法恢复」专属 trace 事件与预算读数（S-1/S-2 实施后需在 T1 回归与 C 站现场验证）。
- `ModuleExtractionError` 与其他执行器异常在 `_call_with_retries` 中的分类映射没有成文规则；需 T1 明确并回归其他阶段不受影响（D-3）。
- 无 C 站现场对「修复率/回滚率/新增耗时」的读数，需修复合入后部署重跑 Stage 10 顺带取 G-3/G-4 产出（D-4）。

## 5. 幻觉抑制审查（Step 2 Review）

### 5.1 文献验证

| ID | 来源 | 类型 | 核验方式 | 状态 |
|---|---|---|---|---|
| S-1 | Python Language Reference §7 Simple statements → Future statements（docs.python.org/3/reference/simple_stmts.html#future-statements） | T1 官方文档 | WebSearch 正文摘录（`must appear near the top of the module`，仅允许 docstring/comments/blank/future）；WebFetch 页面截断于 §7.1-§7.2 | 已核（摘要级） |
| S-2 | PEP 236 – Back to the __future__（peps.python.org/pep-0236/） | T1 标准提案 | WebSearch 命中页面与语法/位置规则摘录 | 已核（摘要级） |
| S-3 | Pylint misplaced-future / W0410（pylint.readthedocs.io/en/stable/user_guide/messages/warning/misplaced-future.html） | T1 官方文档 | WebFetch 页面正文（消息 `__future__ import is not the first nondocstring statement`） | 已核（正文） |
| S-4 | Ruff late-future-import / F404（docs.astral.sh/ruff/rules/late-future-import/） | T1 官方文档 | WebFetch 页面正文（added v0.0.34；故意示例与正确顺序） | 已核（正文） |
| S-5 | JetBrains Inspectopedia `PyFromFutureImport`（jetbrains.com/help/inspectopedia/PyFromFutureImport.html） | T1 官方文档 | WebFetch 页面正文（quick-fix 将 `from __future__` 移到开头；last modified 2026-06-30） | 已核（正文） |
| S-6 | Aider docs — Linting and testing（aider.chat/docs/usage/lint-test.html） | T1 官方文档 | WebFetch 页面正文（AI 编辑后 lint/test，错误回灌修复） | 已核（正文） |
| S-7 | nbdev Export to modules（nbdev1.fast.ai/export.html） | T1 工具官方文档 | WebFetch 页面正文（允许 cell flags 中 `__future__` import，因必须在文件开头） | 已核（正文） |
| S-8 | Chen et al. 2023, Teaching Large Language Models to Self-Debug, arXiv:2304.05128v2（published 2023-04-11, updated 2023-10-05） | T1 论文 | arXiv API 元数据 + 摘要（作者 Xinyun Chen, Maxwell Lin, Nathanael Schärli, Denny Zhou） | 已核（API） |
| S-9 | Olausson et al. 2023/2024, Is Self-Repair a Silver Bullet for Code Generation?, arXiv:2306.09896v5（published 2023-06-16, updated 2024-02-02；ICLR 2024） | T1 论文 | arXiv API 元数据 + 摘要（作者 Theo X. Olausson, Jeevana Priya Inala, Chenglong Wang, Jianfeng Gao, Armando Solar-Lezama） | 已核（API） |
| S-10 | Gou et al. 2023/2024, CRITIC: LLMs Can Self-Correct with Tool-Interactive Critiquing, arXiv:2305.11738v4（published 2023-05-19, updated 2024-02-21；ICLR 2024） | T1 论文 | arXiv API 元数据 + 摘要 | 已核（API） |
| S-11 | Huang et al. 2023/2024, Large Language Models Cannot Self-Correct Reasoning Yet, arXiv:2310.01798v2（published 2023-10-03, updated 2024-03-14；ICLR 2024） | T1 论文 | arXiv API 元数据 + 摘要 | 已核（API） |
| S-12 | Wang et al. 2024, INTERVENOR: Prompting the Coding Ability of LLMs with the Interactive Chain of Repair, Findings of ACL 2024, pp.2081-2107, DOI 10.18653/v1/2024.findings-acl.124 | T1 论文 | WebFetch ACL Anthology 页面（作者、页码、DOI、摘要） | 已核（正文） |
| S-13 | Bi et al. 2024, Iterative Refinement of Project-Level Code Context for Precise Code Generation with Compiler Feedback, arXiv:2403.16792v3（published 2024-03-25, updated 2024-06-11） | T1 论文 | arXiv API 元数据 + 摘要 | 已核（API） |
| S-14 | Ugare et al. 2024, SynCode: LLM Generation with Grammar Augmentation, arXiv:2403.01632v4（published 2024-03-03, updated 2024-11-06） | T1 论文 | arXiv API 元数据 + 摘要 | 已核（API） |
| S-15 | Microsoft Learn — Best practices for transient fault handling（learn.microsoft.com/en-us/azure/architecture/best-practices/transient-faults） | T1 官方文档 | WebFetch 页面正文（判定 transient/long-lasting/terminal；仅重试 transient；跟踪重试次数） | 已核（正文） |
| S-16 | autopep8 PR #851 — Fix E402: keep moved imports below every `__future__` import（github.com/hhatto/autopep8/pull/851，created 2026-12-14，open） | T2 维护者 PR | GitHub API 元数据 + 正文（多 future import 时插入中间导致 `SyntaxError` 复现） | 已核（API 正文） |

### 5.2 技术声明验证

| 声明 | 证据 | 结论 |
|---|---|---|
| p384 Stage 10 于 13:46:27 失败，耗时 2642.254 s / 48,648,743 tokens，attempt 30 | C 站 `p384-onsite-stage10/stage-10/stage_verdict.json`、`attempts/stage-10/attempt-30.json`、`decision.json`；log L140 | E1 已核 |
| `main.py` 生成调用 `finish_reason=stop`、`completion_tokens=6329`、`truncated=false` | run 级 `llm_calls.jsonl` 末行；`p384-stage10.log` 无 main.py 截断重试行 | E1 已核 |
| 编译错误为 `from __future__ imports must occur at the beginning of the file`，line 30 | `p384-stage10.log` L107-L114、`decision.json` error | E1 已核 |
| 历史 84 份去重日志中仅 2 起 compile 失败（b17、p384）；35 个生成 py 中 2 个含合法 future import | C 站只读扫描脚本（md5 去重 + glob/compile 扫描） | E1 已核 |
| 7 个近期 run 的 Stage 10 结果与耗时 | C 站各 run `stage-10/decision.json`、`stage_verdict.json` 汇总 | E1 已核 |
| `_call_with_retries` 不捕获异常；`ModuleExtractionError` 绕过重试循环 | [executor.py L615-L637](../../researchclaw/pipeline/executor.py#L615-L637)、[L754-L763](../../researchclaw/pipeline/executor.py#L754-L763)；traceback `p384-stage10.log` L119-L139 | E1 已核 |
| `stage_verdict.exit_class` 误报 `ok` 源于 attempt 文件字典序取 `attempt-9.json` | [stage_verdict.py L104-L112](../../researchclaw/pipeline/stage_verdict.py#L104-L112)；C 站 `attempt-9.json` 为 2026-11-28 成功 `exit_class=ok` | E1 已核 |
| GitHub 精确短语 `from __future__ imports must occur at the beginning of the file` 命中 615 issue | GitHub Search API 响应（`total_count=615`, `incomplete_results=false`，2026-12-17） | E2 已核（API） |
| 外部文献/文档论断 | S-1..S-16（见 §5.1 核验方式） | 已核（API/WebFetch/摘要级） |

### 5.3 待修正项

- [ ] 原始 `main.py` 未落盘（I-2 digest-only；`module_failures.jsonl` 未写），无法逐字确认 line 30 前文语句；本批仅以行号与模型 history 推断。
- [ ] 外部论文仅核验元数据与摘要/页面摘录，未全文回抓；实施批如需引用具体实验数字须回原文核对。
- [ ] 未检索到针对 LLM/Coding Agent 的专门同错社区 issue；GitHub 615 条为通用错误面，不用作 LLM 特例证明。
- [ ] p377 vs p384 蓝图类型标注密度差异只是相关因素，未证明因果（原始输出缺失）。

## 6. 对设计的输入

### 6.1 可用的技术方案

| 编号 | 方案 | 依据 |
|---|---|---|
| S-1 | 生成期语法错误回灌修复：Phase 2 `compile()` 失败时，先做 1 轮定向修复（回灌文件/行号/消息与代码上下文，要求完整重发或按现有提取/契约校验），失败再 `ModuleExtractionError` | §3.1.3、§3.2.2；S-6、S-8..S-13 |
| S-2 | 错位 `from __future__` 确定性上移：仅当 compile 错误为该固定消息时，把顶层 `ImportFrom(module="__future__")` 移到 docstring 之后/其它语句之前，保持相对顺序，移动后 compile 复验；不通过则不改 | §3.2.1；S-1、S-3、S-4、S-5、S-7、S-16 |
| S-3 | 生成提示规则：`generate_single_file` CRITICAL Rules 增加 future import 位置约束（若使用必须紧跟 docstring、位于所有其他 import/语句之前） | §3.2.1、§3.2.2；S-1、S-2、S-11 |
| S-4 | 异常路径与重试/退出类对齐：执行器异常转为显式 `StageResult(exit_class=...)` 并进入 `should_retry` 决策；仅 transient 类重试，确定性生成错误映射为 data/hard_contract 不整阶段重试；Stage 10 包装层显式分类 | §3.1.3、§3.2.4；S-15；P-247/P-251 exit_class 政策 |
| S-5 | 诊断补齐：syntax_error 写 `module_failures.jsonl`（line/msg）；`_attempts` 按数字排序；`_accept_repair_files` 改用 compile 校验并保留原 SyntaxError 消息 | §3.1.4；S-3、S-4；P-268 A-5 |

### 6.2 关键约束

- **零新增第三方依赖**：只用 stdlib（`ast`、`re` 等）+ 既有代码；不引入 pylint/ruff/autopep8/libcst/SynCode/tenacity。
- **不改变既有语义与门禁**：P-268 fail-fast 边界保留（S-1/S-2 失败后仍 raise）；P-314/P-346/P-375/P-384 判据与 Stage 10 gate 清单不变；S-4 只补齐异常路径 exit_class 赋值与决策，不改退出码映射表/门禁序号。
- **成本可控**：S-1 最多 1 轮；S-2 零 LLM；拒绝整阶段重试作为主恢复手段。
- **诊断合规**：只写行号/错误消息/digest，不把完整生成代码正文写入 trace（延续 I-2）。
- **可回退**：每单元独立常量/函数/调用块，T1 实施时在 IMPLEMENTATION/CHECKLIST 逐项列回退点。

### 6.3 风险

- S-1 修复回复可能再次编译失败或引入契约回归；必须复用截断保护（truncated/空）与 compile/契约/重写护栏，失败保持原 fail-fast。
- S-2 若只移动部分 future 或破坏注释/多行语句可能制造新错误；必须保持相对顺序、行级只移动 future 语句、改写后 compile 复验并设幂等/反例测试（对照 autopep8 PR #851）。
- S-4 改动 executor 通用异常路径可能改变其他阶段行为；需单测覆盖 retryable 与 non-retryable 两类并保留 `should_retry(None)` 历史兼容语义或显式处理。
- S-3 规则对模型是软约束；不能替代 S-1/S-2，且提示变长可能影响其它文件生成，需回归 prompt 相关测试。

### 6.4 未决项登记（四元块）

> 未决项编号与 [DESIGN.md](./DESIGN.md) §8.1 的 D-1..D-4 一一对应。

- **D-1 S-1 修复回合的协议与预算**
  - **判据**：T1 测试中 1 轮回灌可修复错位 future/其它编译错误的样例通过，且修复失败时仍按 P-268 fail-fast；单次修复成本显著低于整阶段重跑
  - **触发条件**：后续 T1 实施批设计与回归测试（正例 1 轮成功、反例修复仍失败/截断/丢符号不写盘）
  - **当前倾向**：1 轮整文件重发（复用 `sp.system`/`sp.user` + SyntaxError 行号与消息；截断时沿用现有 32768 升级；回复经 `_extract_single_file_code` + compile + `file_contract_violations` 校验）；不做多轮循环
  - **证据等级**：E1（现场失败链）+ E2（设计推断）

- **D-2 S-2 错位上移的安全边界**
  - **判据**：正例（future 位于 import 块中）移动后 compile 通过且非 future 行字节不变；反例（其它 SyntaxError、无 future import、多行/分号 future、嵌套/非顶层）保持不改；重复应用幂等
  - **触发条件**：后续 T1 实施批单测 + 用 autopep8 PR #851 的多 future 场景做反例
  - **当前倾向**：仅处理 `exc.msg == "from __future__ imports must occur at the beginning of the file"` 且 `ast.parse` 通过的输入；只移动顶层 `ImportFrom(module="__future__")`，保持相对顺序插到 docstring 之后；改写后 compile 复验 + 非 future 行序列比对；任何校验失败返回原文
  - **证据等级**：E1（规则与现场）+ 外部摘要/文档（S-1、S-4、S-5、S-16）

- **D-3 S-4 异常分类与重试边界**
  - **判据**：OOM/超时/连接失败等 transient 异常仍重试（或保持既有路径）；`ModuleExtractionError`/代码契约类异常显式映射为非重试 data/hard_contract；其他阶段既有测试全绿；不再出现 `stage_verdict.exit_class` 与 attempt 记录矛盾
  - **触发条件**：后续 T1 实施批 executor/stage10 回归测试 + 一个可重试异常用例与一个不可重试异常用例
  - **当前倾向**：`_call_with_retries` 捕获执行器异常并构造带显式 `exit_class` 的 StageResult；异常自带 `exit_class` 属性优先，否则已知瞬态网络/超时→`infra`，其余未知/确定性错误→`hard_contract`（不整阶段重试）；Stage 10 wrapper 将 `ModuleExtractionError` 映射为 `hard_contract`；不改 `exit_codes` 表与 gate 注册表
  - **证据等级**：E1（现场绕过重试循环）+ 外部文档 S-15 + E2

- **D-4 S-3 提示文案/位置与现场验证安排**
  - **判据**：新增规则后现有 prompt 相关测试全绿（无快照/契约破坏）；部署修复源码到 C 站重跑 Stage 10 时，若再次出现错位 future 应被 S-2/S-1 恢复并在 trace/diag 留痕，且能继续产出 G-3/G-4 数据
  - **触发条件**：T1 实施批提示测试 + 修复合入后 C 站部署（`~/arc-p385-src` 或后续批树）重跑 Stage 10
  - **当前倾向**：在 `generate_single_file` CRITICAL Rules 追加一条（`from __future__ import` 若使用必须紧跟 module docstring、位于所有其它 import/语句之前，否则省略）；不修改修复提示（由 S-1 的 SyntaxError 消息覆盖）；现场 run 另起新 run 并记录是否触发 S-1/S-2
  - **证据等级**：E2 + 外部摘要 S-1/S-2

## 7. 参考文献

### 一手论文 / 标准（T1）

- Python Software Foundation. *The Python Language Reference §7 Simple statements — Future statements.* https://docs.python.org/3/reference/simple_stmts.html#future-statements
- Python Software Foundation. *PEP 236 – Back to the `__future__`.* https://peps.python.org/pep-0236/
- Chen, X., Lin, M., Schärli, N., Zhou, D. (2023). *Teaching Large Language Models to Self-Debug.* arXiv:2304.05128v2. https://arxiv.org/abs/2304.05128
- Olausson, T. X., Inala, J. P., Wang, C., Gao, J., Solar-Lezama, A. (2023/2024). *Is Self-Repair a Silver Bullet for Code Generation?* arXiv:2306.09896v5 (ICLR 2024). https://arxiv.org/abs/2306.09896
- Gou, Z., Shao, Z., Gong, Y., Shen, Y., Yang, Y., Duan, N., Chen, W. (2023/2024). *CRITIC: Large Language Models Can Self-Correct with Tool-Interactive Critiquing.* arXiv:2305.11738v4 (ICLR 2024). https://arxiv.org/abs/2305.11738
- Huang, J., Chen, X., Mishra, S., Zheng, H. S., Yu, A. W., Song, X., Zhou, D. (2023/2024). *Large Language Models Cannot Self-Correct Reasoning Yet.* arXiv:2310.01798v2 (ICLR 2024). https://arxiv.org/abs/2310.01798
- Wang, H., Liu, Z., Wang, S., Cui, G., Ding, N., Liu, Z., Yu, G. (2024). *INTERVENOR: Prompting the Coding Ability of Large Language Models with the Interactive Chain of Repair.* Findings of ACL 2024, pp.2081-2107. DOI:10.18653/v1/2024.findings-acl.124. https://aclanthology.org/2024.findings-acl.124/
- Bi, Z., Wan, Y., Wang, Z., Zhang, H., Guan, B., Lu, F., Zhang, Z., Sui, Y., Jin, H., Shi, X. (2024). *Iterative Refinement of Project-Level Code Context for Precise Code Generation with Compiler Feedback.* arXiv:2403.16792v3. https://arxiv.org/abs/2403.16792
- Ugare, S., Suresh, T., Kang, H., Misailovic, S., Singh, G. (2024). *SynCode: LLM Generation with Grammar Augmentation.* arXiv:2403.01632v4. https://arxiv.org/abs/2403.01632

### 官方文档 / 开源项目（T1）

- Pylint. *misplaced-future / W0410.* https://pylint.readthedocs.io/en/stable/user_guide/messages/warning/misplaced-future.html
- Ruff. *late-future-import (F404).* https://docs.astral.sh/ruff/rules/late-future-import/
- JetBrains. *Improper position of from `__future__` import (PyFromFutureImport).* https://www.jetbrains.com/help/inspectopedia/PyFromFutureImport.html
- Aider. *Linting and testing.* https://aider.chat/docs/usage/lint-test.html
- nbdev. *Export to modules.* https://nbdev1.fast.ai/export.html
- Microsoft Learn. *Best practices for transient fault handling.* https://learn.microsoft.com/en-us/azure/architecture/best-practices/transient-faults

### 维护者 PR / 社区检索（T2 / T3）

- hhatto/autopep8. *PR #851: Fix E402: keep moved imports below every `__future__` import.* https://github.com/hhatto/autopep8/pull/851
- GitHub Search API（2026-12-17）：`q="from __future__ imports must occur at the beginning of the file"` → `total_count=615`（通用错误面；未发现 LLM 特例 issue）

### 本仓现场与代码（E1）

- C 站现场：`~/arc-runs/p384-onsite-stage10/`（`stage-10/{decision.json,stage_verdict.json,steps.jsonl,architecture_spec.yaml,llm_calls.jsonl,stage_health.json}`、`attempts/stage-10/attempt-30.json`、`p384-stage10.log`、run 级 `llm_calls.jsonl`）；历史对照 `~/arc-runs/g7-baseline-p346/b17-stage10-12-p267.log`、`~/arc-runs/p377-onsite-stage10/stage-10/experiment/{training.py,main.py}`、`~/arc-runs/p374-onsite-s09-10/stage-10/experiment/methods.py`
- 仓内代码：[code_agent.py](../../researchclaw/pipeline/code_agent.py#L2276-L2304)、[executor.py](../../researchclaw/pipeline/executor.py#L615-L637)、[stage_verdict.py](../../researchclaw/pipeline/stage_verdict.py#L104-L112)、[stage10_gates.py](../../researchclaw/pipeline/stage10_gates.py#L24-L35)、[contracts.py](../../researchclaw/pipeline/contracts.py#L101-L109)、[shared.py](../../researchclaw/prompts/shared.py#L1206-L1318)
- 既有规格：[P-268 调研](../arc-stage10-filename-echo-compile-gate/RESEARCH.md)、[P-376 设计](../arc-stage10-repair-surface-guards/DESIGN.md)

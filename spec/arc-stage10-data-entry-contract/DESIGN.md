---
id: arc-stage10-data-entry-contract-DESIGN
type: design
version: 1.0
status: verified
date: 2026-12-01
depends: [arc-stage10-data-entry-contract-RESEARCH]
upstream: arc-stage10-data-entry-contract-RESEARCH
---

# 设计：Stage 10 数据入口契约与 GitHub 检索降噪（P-257）

## 1. 决策

| ID | 决策 | 被拒替代 | 理由 |
|---|---|---|---|
| D-1 | 在 canonical blueprint 落盘前调用 `ensure_data_entry_contract`：若没有任何文件声明白名单入口，且存在名称/用途可识别的 data 模块，则向该模块 `functions` 注入 `get_dataset(config)` | 只改提示词 | 提示词不保证模型遵守；注入后复用既有符号门，在模块边界强制生成 |
| D-2 | 只注入可识别的 data 模块（`data/dataset/features/pipeline` 等 stem，或 purpose 含 data/dataset/preprocess/feature）；无可识别模块时不注入 | 回退到第一个非 main 文件 | 避免把数据契约塞进纯模型模块，制造无关符号失败 |
| D-3 | 注入的 pseudocode 固定要求返回 `X`（2-D，T>=64）、`y_next`（长度 T）与可选 `cal_mask`/`test_mask`，并禁止只暴露类方法 | 只写函数名 | 探针不仅要求可调用，还要求可消费的数据形状 |
| D-4 | 架构规划提示的 `data.py` 示例改为 `get_dataset(config)`；单文件生成提示新增第 13 条数据入口契约 | 保留 `get_dataloaders` 示例 | 示例是模型最强的隐式契约；负向提及保留但不再作为模板 |
| D-5 | `GitHubClient.search_code` 在无 token 时直接返回 `[]`；agent 层也前置跳过，只记一条 info；`_get` 的 401 单独提示 `GITHUB_TOKEN` | 无 token 时继续请求并忽略 401 | 401 是确定性失败，重试/多查询只会制造噪声 |
| D-6 | 不改变探针白名单、失败层分类与 exit_class | 放宽探针接受类方法 | 放宽会把「不可运行产物」伪装成通过，违背探针目的 |

## 2. 接口

```python
# researchclaw/pipeline/codegen_evidence.py
def ensure_data_entry_contract(blueprint: dict[str, Any]) -> bool: ...

# researchclaw/agents/code_searcher/github_client.py
def search_code(self, query, language="Python", max_results=10) -> list[CodeSnippet]: ...
# 无 token → []，不调用 _get

# researchclaw/agents/code_searcher/agent.py
# if not self._github.has_token: 记录一次 info，跳过 code search 循环
```

## 3. 行为

```text
Blueprint parsed
  → _write_canonical_blueprint(blueprint)
      → ensure_data_entry_contract:
          - 已有 get_dataset/load_dataset/make_dataset/build_dataset → 不变
          - 有 data 模块 → 注入 get_dataset(config) + 返回结构 pseudocode
          - 无 data 模块 → 不变（探针仍会诚实失败）
      → architecture_spec.yaml / .json 落盘
  → 逐模块生成
      → data.py 的 declared_symbols 包含 get_dataset
      → 缺失时模块边界定向修复，而不是等到探针

Code search
  → 无 GITHUB_TOKEN：
      agent 记录一条 info，跳过 search_code
      GitHubClient.search_code 兜底返回 []
  → 有 token：保持原请求与限流
```

## 4. 非目标

- 不改变 `integration_probe` 的白名单、层分类、修复提示或 exit_class。
- 不新增 `github_token` 配置字段；token 仍来自 `GITHUB_TOKEN`。
- 不修复 main.py 未使用 data.py 的独立问题；本批只保证数据入口可被探针调用。
- 不重跑完整 B 站 Stage 10-12。

## 5. 验收

见 [RESEARCH §4](./RESEARCH.md) A-1..A-6。

---
id: arc-claude-science-reuse-DESIGN
type: design
version: 1.0
status: verified
date: 2026-12-01
depends: [arc-claude-science-reuse-RESEARCH]
upstream: arc-claude-science-reuse-RESEARCH
---

# 设计：Claude Science 报告的调用复用裁决（P-245）

## 1. 决策

| ID | 决策 | 被拒替代 | 理由 |
|---|---|---|---|
| D-1 | 复用只发生在**模型调用契约**层：ARC 继续用现有 `AnthropicAdapter` + `b-station-anthropic` preset；网关地址由配置提供，不引入 Claude Science 依赖 | 复用 Claude Science 守护进程/登录态 | 本仓已有 Anthropic 协议实现；OAuth-only 依赖不可控 |
| D-2 | 本地网关仅用于**开发/回退**试点；生产仍走 B 站直连。配置规则：base_url 不带 `/v1`、`http` 仅字面回环 | 把 CC Switch 作为生产依赖 | 代理退出即断；模型映射不透明 |
| D-3 | 空 `/v1/models`（`{"models":[]}` 或 `{"data":[]}`）必须回落 `UNKNOWN/fallback`，不视为端点故障 | 空列表即失败 | 与 P-240「未知端点行为不变」一致 |
| D-4 | 不复用 Claude Science 的 313 条 `/api/*` 控制面与 Electron 壳 | 逆向内部 API 做自动化 | 无版本承诺，升级即断 |
| D-5 | `compute_provider` 式端点注册（start/stop/live + 凭据名 + 审批）仅作为**自建模型服务**时的候选设计，不进入近期批次 | 立即实现端点注册 | 当前无自建服务需求；组织授权门控不适用 |
| D-6 | 报告第 10 章（Run Frame / Grant / Boot）作为后续证据链加固候选：先 frame 级 `exit_class` 与三态，再 grant 内容哈希，最后 boot/lease 证明 | 一次性全量实现 | 三者依赖递增，需独立验收 |
| D-7 | 本批不写代码；后续实施按独立 P 批立项，并以本文件 D-3/D-6 为上游 | 在本批顺带改 `LLMClient` | 调研批保持零代码，避免证据链混杂 |

## 2. 接口（后续批次的候选）

```text
# 已存在，无需新增
LLMClient.from_rc_config(provider="b-station-anthropic", base_url=...)
AnthropicAdapter.complete(...) → OpenAI 形状的 choices/usage

# 后续候选（不在本批）
normalize_anthropic_base_url(base_url) -> str      # 防 /v1/v1/messages
resolve_limits(...) -> ModelLimits                 # 空列表 → fallback
```

## 3. 行为

```text
配置 provider=b-station-anthropic / base_url=http://127.0.0.1:15721
  → adapter POST /v1/messages（x-api-key + anthropic-version）
  → 网关映射 claude-opus-5 → 上游模型
  → stop_reason=max_tokens → length → 输出阶梯重试

GET /v1/models 返回空
  → parse_models_payload = None
  → resolve_limits = fallback（不抛错、不改既有行为）
```

## 4. 非目标

- 不实现 Claude Science 客户端、不转发 OAuth Bearer、不读取令牌。
- 不改 `LLMClient`/`AnthropicAdapter`/`limits.py` 代码。
- 不实现 Run Frame / Grant / Boot；仅登记为后续候选。

## 5. 验收（本批）

| ID | 判据 |
|---|---|
| A-1 | 报告结论与本仓契约的对应关系有代码锚点 |
| A-2 | 动态测量有可重放命令与 JSON 证据 |
| A-3 | 三条复用路径与三条不复用路径均给出理由 |
| A-4 | D-6 的后续顺序可独立立项 |
| A-5 | 本批零代码变更，门禁全绿 |

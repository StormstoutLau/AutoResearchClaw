---
id: arc-claude-science-reuse-RESEARCH
type: design
version: 1.0
status: verified
date: 2026-12-01
depends: [arc-stage10-probe-contract-hardening-IMPLEMENTATION]
upstream: arc-stage10-probe-contract-hardening-IMPLEMENTATION
---

# 调研：Claude Science 逆向报告的调用复用价值（P-245）

> **来源**：外部报告 `D:\rea-main\reports\claude-science-reverse-engineering.md`（目标 `ClaudeScience 0.1.75`，静态磁盘分析，未启动守护进程/未登录）。
> **本批性质**：T3 调研落档，不改代码；动态补充测量仅使用空请求与假鉴权，记录见 `probes/cc-switch.json`。

## 1. 结论

报告价值不在“Claude Science 怎么用”，而在三条**可复用调用契约**：

| 层 | 报告结论 | 对 ARC 的复用价值 |
|---|---|---|
| A 模型调用 | `ANTHROPIC_BASE_URL` 可指向自建网关；OAuth-only；`http` 仅字面回环；不追加 `/v1` | **高**，且本机 CC Switch 实测可用 |
| B 科学计算 | `compute_provider` 注册本地模型服务（start/stop/live + 凭据名 + 审批卡） | 中，契约可借鉴 |
| C 控制面 | 313 条 `/api/*`，nonce + Cookie + CSRF | 低，不建议依赖 |

长期价值最高的是报告第 10 章的运行证据语义（Run Frame / Grant / Boot），不是 Claude Science 本身。

## 2. 动态补充测量（报告未做）

本机 `127.0.0.1:15721` 在听，实测摘要（完整记录见 [probes/cc-switch.json](./probes/cc-switch.json)）：

| 请求 | 结果 |
|---|---|
| `GET /v1/models`（无鉴权） | `200 {"models":[]}` |
| `POST /v1/messages` + `x-api-key: test` | `200`，`claude-opus-5` → `halogen-qwen3.8-flash-next`，`stop_reason=max_tokens`，仅 thinking 块 |
| `POST /v1/chat/completions` | 无 token `401`；空 body `404`；最小 body `500` |
| `POST /v1/messages/count_tokens` | `404` |

结论：**Anthropic 协议路径稳定可用，OpenAI 协议路径不稳定**。重放命令：

```powershell
curl.exe -s -i http://127.0.0.1:15721/v1/models
curl.exe -s -o NUL -w "%{http_code}" -X POST http://127.0.0.1:15721/v1/chat/completions -H "Content-Type: application/json" -d "{}"
curl.exe -s -X POST http://127.0.0.1:15721/v1/messages -H "content-type: application/json" -H "x-api-key: test" -H "anthropic-version: 2023-06-01" --data-binary "@probe.json"
```

## 3. 与本仓的契约对齐

1. **协议已就绪**：本仓已有 [AnthropicAdapter](../../researchclaw/llm/anthropic_adapter.py) 与 `b-station-anthropic` preset；适配器拼 `/v1/messages`，因此 base_url 不应带 `/v1`（与报告一致，[示例配置](../../config.researchclaw.example.yaml)）。
2. **空模型列表可降级**：[parse_models_payload](../../researchclaw/llm/limits.py) 只认 `data` 列表；CC Switch 返回 `models: []` → `None` → `resolve_limits` 回落 `source="fallback"`，符合 P-240「未知端点行为不变」。
3. **停止原因可接阶梯**：adapter 把 `max_tokens` 映射为 `length`，正好驱动 P-240 输出阶梯重试。
4. **thinking 块**：adapter 只提取 `type=="text"` 的块；低 `max_tokens` 时正文可能为空，需在网关侧给足输出预算。
5. **count_tokens 404**：ARC 的 adapter 不调用该端点，无影响；Claude Science 会受影响。

## 4. 复用价值矩阵

| 项 | 价值 | 成本 | 风险 | 结论 |
|---|---|---|---|---|
| ARC 经 AnthropicAdapter 走本地网关（开发/回退） | 高 | 低 | 代理进程依赖、模型映射不透明 | 可立即试点，不作生产依赖 |
| 空 `/v1/models` 回落回归样本 | 高 | 低 | 无 | 纳入后续小批测试 |
| Anthropic base_url 归一化守卫（防 `/v1/v1/messages`） | 中 | 低 | 无 | 后续小批 |
| `compute_provider` 式端点注册（start/stop/live） | 中 | 中 | 组织授权门控不适用 | 自建模型服务时再落地 |
| Run Frame / Grant / Boot 证据语义 | 高 | 中 | 需改证据链 | 作为后续 P 批候选 |
| Claude Science 313 内部 API | 低 | 高 | 无版本承诺 | 不复用 |
| OAuth Bearer 转发 | 低 | 中 | 合规/安全 | 不复用 |

## 5. 第 10 章与 ARC 证据链的映射

| 报告机制 | ARC 现状 | 差距 |
|---|---|---|
| Run Frame 事件折叠 + `exit_class` | `attempt_summary.json`、`llm_calls.jsonl`、`steps.jsonl` | 有遥测，无可复算的 frame 级不可变报告；无失败分类 |
| `null / [] / 0` 三态 | 部分实践 | 未全链路统一 |
| Grant + 内容哈希 | `repair_trace` 有 prompt/response sha | 缺目标文件内容 sha 与 TOCTOU 复核 |
| Boot/lease 证明 | B 站 `lease.json` 有 owner/pid/expires/fencing | 缺 `boot_id + pid_start_time + ready_proof`；`orphaned` 未建模 |

## 6. 未验证与边界

1. 报告未动态运行 Claude Science；其 `ANTHROPIC_BASE_URL` 请求路径来自内嵌 JS 与错误文案。
2. 本批动态测量只覆盖 CC Switch 的本地代理，不代表 Claude Science 守护进程的真实行为。
3. 未登录、未读取任何令牌；`x-api-key: test` 为占位值。
4. `operon_model_endpoints` 的实际 entitlement 未知。
5. 不建议把 CC Switch 或 Claude Science 内部 API 作为生产依赖。

## 7. 参考

- 外部报告：`D:\rea-main\reports\claude-science-reverse-engineering.md`
- 本仓：[AnthropicAdapter](../../researchclaw/llm/anthropic_adapter.py)、[limits.py](../../researchclaw/llm/limits.py)、[示例配置](../../config.researchclaw.example.yaml)
- 动态证据：[probes/cc-switch.json](./probes/cc-switch.json)

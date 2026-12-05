---
id: arc-acp-mode-hardening-RESEARCH
type: design
version: 1.0
status: verified
date: 2026-12-05
depends: []
upstream: null
---

# 调研：ACP 模式专项（P-295）

## 1. 定位

ACP 是 LLM 调用层的替换实现，不改变 23 阶段调度、门禁与产物结构。它把“HTTP 无状态请求”换成“acpx 驱动的本机 Agent 持久会话子进程”。本专项登记其架构差异与需要在后续实施批处理的风险。

## 2. 当前架构事实

| ID | 事实 | 证据 |
|---|---|---|
| F-1 | `llm.provider="acp"` 时 `create_llm_client` 返回 `ACPClient`；执行期不走 base_url/api_key 校验 | [llm/__init__.py](../../researchclaw/llm/__init__.py#L88-L95)、[executor.py](../../researchclaw/pipeline/executor.py#L710-L729) |
| F-2 | `chat()` 接受 model/max_tokens/temperature/json_mode 但**不转发**；消息拍平为单段文本；默认剥离 thinking | [acp_client.py](../../researchclaw/llm/acp_client.py#L102-L135) |
| F-3 | 命名持久会话（默认 `researchclaw`）跨阶段共享上下文；warm-up 要求禁用工具；`max_turns=1` | [acp_client.py](../../researchclaw/llm/acp_client.py#L208-L267)、[config.py](../../researchclaw/config.py#L258-L267) |
| F-4 | 单 prompt 默认 1800s，30s 心跳；超长提示词切 stdin 文件传输；断线重连 2 次 | [acp_client.py](../../researchclaw/llm/acp_client.py#L269-L305)、[acp_client.py](../../researchclaw/llm/acp_client.py#L395-L472) |
| F-5 | ACP 下不建独立 reviewer 与多模型辩论面板；对齐/评审复用生成 agent，`independent=False` | [llm/__init__.py](../../researchclaw/llm/__init__.py#L98-L157)、[_code_generation.py](../../researchclaw/pipeline/stage_impls/_code_generation.py#L2898-L2909) |
| F-6 | Stage 13 迭代中 ACP 超时 → PAUSED（`acp_prompt_timeout`），等 resume | [_execution.py](../../researchclaw/pipeline/stage_impls/_execution.py#L1787-L1797) |
| F-7 | 配置校验跳过 `llm.base_url` / `llm.api_key_env`；doctor 改查 ACP agent | [config.py](../../researchclaw/config.py#L1401-L1409)、[health.py](../../researchclaw/health.py#L773-L776) |

## 3. 风险缺口

| ID | 缺口 | 影响 |
|---|---|---|
| G-1 | `session_name` 默认固定为 `researchclaw`，未按 run 隔离 | 同机多次/多 run 复用同一 Agent 会话，上下文串味，产物不可复现 |
| G-2 | `LLMResponse` 无 usage；trace 只记摘要与 model | 预算/成本门禁在 ACP 下失效，无法审计调用量 |
| G-3 | `json_mode`/`max_tokens`/`temperature` 被忽略 | 结构化输出依赖后置容错解析；无输出上限控制 |
| G-4 | `--approve-all` 开启，仅靠 warm-up 文本约束禁工具；`cwd` 默认 `.` | Agent 违约时工具写入可能落在进程工作目录 |
| G-5 | 审查/辩论独立性为 False | 自评偏差；评审结论不宜作为独立证据 |

## 4. 非目标

- 不改变 23 阶段流程、门禁与产物契约。
- 不引入新的远程服务或私有端点。

## 5. 验收（登记层）

| ID | 判据 |
|---|---|
| A-1 | 七条架构事实均有代码锚点 |
| A-2 | 五个风险缺口均给出影响面与后续实施目标文件 |
| A-3 | 后续实施范围写入 DESIGN/IMPLEMENTATION，但本批不改代码 |

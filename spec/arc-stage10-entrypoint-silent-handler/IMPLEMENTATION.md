---
id: arc-stage10-entrypoint-silent-handler-IMPLEMENTATION
type: design
version: 1.0
status: verified
date: 2026-12-02
depends: [arc-stage10-entrypoint-silent-handler-DESIGN]
upstream: arc-stage10-entrypoint-silent-handler-DESIGN
---

# 实施：Stage 10 入口契约静默异常（P-263）

## 1. 交付

| 文件 | 内容 |
|---|---|
| `researchclaw/pipeline/entrypoint_contract.py` | `entrypoint_issues` 复用 `metric_scan.scan_source`，把 hard findings 转为契约 issue；入口生成提示新增第 11 条，禁止静默异常处理并要求显式 fallback + `WARN:` |
| `tests/test_entrypoint_contract.py` | 新增 5 例：broad `except: pass`、常量 fallback、窄异常放行、提示规则、候选拒绝后重生成 |

## 2. 实现要点

- **单一规则源**：`entrypoint_issues` 导入 `metric_scan.scan_source`，只把 `severity == "fail"` 的发现转为 issue，避免与最终门禁规则漂移。
- **可操作文本**：issue 含行号、code、detail 与修法（显式 fallback + `WARN:`）。
- **窄异常保留**：`except ValueError: pass` 在 scan 中为 warn，不会进入 `entrypoint_issues`，避免误杀可选依赖保护。
- **复用重试**：`_generate_entrypoint` 把 issue 作为候选拒绝原因重试；`_new_contract_issues` 同样只拦截候选新引入的静默处理。
- **兜底**：两次 LLM 候选都失败时，`synthesize_entrypoint` 的模板不含 broad `except: pass`。

## 3. 测试

- `python -m pytest tests/test_entrypoint_contract.py tests/test_integration_probe.py tests/test_entry_completeness.py tests/test_codegen_truncation.py -q` → **99 passed**。

### B 站真实产物复验

对 b13 失败的 `stage-10/experiment/main.py` 调用新 `entrypoint_issues`，得到 **7 条** issue，行号 7/25/36/39/97/98/129，与 `metric_scan.json` 的 `silent_except_pass` 行号完全一致：

```text
main.py line 7: silent_except_pass (broad exception handler only passes; metric failures are hidden).
Replace `except ...: pass` or a constant fallback with an explicit fallback value and a `WARN:` line on stderr; silent handlers are rejected.
...
```

即入口候选在写入前就会因同一原因被拒绝并重生成，而不是等到指标扫描门整阶段失败。

## 4. 边界

- 未修改 `metric_scan` 的规则、severity、`stage10_metric_contract` 开关与门顺序。
- 未修改数据入口、探针、monitor 与 Stage 11/12。
- 未重跑完整 Stage 10-12；合并部署后另行执行。

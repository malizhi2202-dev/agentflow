# Claude Code CLI 接入与实跑记录（2026-11-27）

## 实施范围

- Agent runtime 新增 `claude_code`，仅在本机 Claude CLI 可执行时列入 `/api/agent-runtime-options`；支持 Mutica importer 的 `claude`、`claude-code` 和 `claude_code` runtime 标识。
- 复用现有 `CliProvider`：`--print --output-format json --no-session-persistence --safe-mode --tools "" --permission-mode dontAsk --permission-prompts none`；对话进程使用临时工作目录，显式模型透传 `--model`。取消时终止子进程组。Claude JSON 错误结果、最终文本和 usage 均有解析；非零退出从 JSON `result` 读取诊断，避免丢掉 API 错误。
- 此接入是单 Agent CLI 调用能力，不代表同会话 Agent 接力或 D1 多 CLI 蜂群已完成。

## 测试结果

| 检查 | 结果 |
|---|---|
| `tests.test_cli_provider + tests.test_agent_model_from_runtime + tests.test_runtime_registry.TestRoutes.test_agent_runtime_options_include_detected_local_cli_without_daemon_registration + tests.test_runtime_and_rollback.TestD8RuntimeWhitelist + tests.test_import_multica.TestRuntimeMap` | disposable MySQL **48/48 OK** |
| `tests.test_cli_provider` | disposable MySQL **21/21 OK**，包括取消回收、JSON parsing、stderr/stdout 错误提取、数据库凭据环境过滤 |
| `frontend/src/__tests__/agent-model-from-runtime.test.tsx` | **10/10 OK**，含 Claude Code 本机运行时选择 |
| `npm run typecheck`, `npm run lint` | 均 exit 0 |
| 后端 `py_compile`, scoped `git diff --check` | exit 0 |

## 真实 CLI 尝试与限制

本机 Claude Code CLI 为 **2.1.310**，`claude auth status` 显示 OAuth 登录态。经 AgentFlow `CliProvider(kind="claude_code")` 发起的真实非交互调用未成功：CLI 输出当前自定义模型 `qwen3.8-flash`，后端返回 HTTP 400、错误码 `Arrearage`（Aliyun Model Studio 余额/账务拒绝）。指定模型重试仍由现有用户配置路由到该模型端点；绕过 user settings 则 CLI 表示没有登录态。因此有真实执行失败证据，但没有 Claude 模型成功响应，A4 仍不得判通过。没有读取或记录任何凭据。

## 未覆盖

A3 同一会话跨 Codex→Claude Code→DSh 接力、真实成功模型输出及 D1 三运行时蜂群仍未验收。当前只完成 Agent runtime 与调用适配基础；错误诊断在环境恢复后应重新验证，不得把 CLI 安装/选项显示当成运行成功。

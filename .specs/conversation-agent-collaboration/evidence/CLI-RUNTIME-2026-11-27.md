# 本机 CLI provider 实际运行记录（2026-11-27）

## 环境与调用方式

通过 AgentFlow `services.cli_provider.CliProvider.chat` 发起非交互请求，prompt 要求各 CLI 返回一个固定验收标记；不是直接调用 provider mock。Codex 使用其配置可执行文件、临时工作目录、`--ephemeral` 和只读 sandbox；Hermes 使用 `hermes -z`；DSh 使用配置的 Node CLI 文件和 DSh profile。未读取或记录凭据。

| Runtime | 本机版本/身份线索 | AgentFlow provider 结果 | 判定 |
|---|---|---|---|
| Codex | `codex 0.171.0-alpha.13.2`；`codex login status` 为 Logged in using ChatGPT | `CliProvider('codex')` 返回精确文本 `AGENTFLOW_CODEX_OK`，解析 usage 21839 input / 10 output tokens | 本次真实调用成功；仅证明 Codex adapter 单次正常路径 |
| Hermes | `Hermes Agent v0.18.0 (2026.7.1)` | CLI 因余额不足输出 `HTTP 402: Insufficient Balance`，但退出码为 0；provider 原先把错误文本误当回复 | 暴露并修复 provider 假成功；余额问题仍阻断真实模型成功路径 |
| DSh | 配置路径 `/home/malizhi/ai/deepseek-harness/apps/cli/lib/bin.js`，仓库 revision `a42f728862de226610a7cbdabbd5148ce124720a`；CLI `--version` 为 `0.1.3-alpha.2` | 经 AgentFlow provider 调用退出码 1，报告 `dsh: QUOTA: Insufficient Balance`（HTTP 402） | 正确返回运行失败；余额问题阻断真实模型成功路径 |

## Hermes 假成功修复

`CliProvider` 之前只检查 Hermes 进程退出码。实测 402 文本由 stdout 返回而进程退出码为 0，因此它会作为 assistant 正常回复返回。增加 `hermes_reply` 校验：识别 `HTTP 4xx/5xx:`、`API Error:` 诊断前缀并抛出经过脱敏/截断的运行时错误，同时拒绝空输出。`test_hermes_zero_exit_with_http_error_is_not_reported_as_success` 先红后绿；`tests.test_cli_provider` **22/22 OK**，`tests.test_chat_runtime` **10/10 OK**（合并运行 **32/32**），Python 编译和 diff 检查通过。修复后对真实 Hermes 重试，provider 将同类余额响应明确转换为 `CLI(hermes) 返回 API 错误`，未再误报成功。

## 真实 Codex 回退

使用真实 `_generate` 路径分别请求 Hermes 和 DSh：Hermes 的 402 stdout 错误以及 DSh 的 QUOTA/402 非零退出均触发真实 Codex CLI；Codex 分别返回精确标记 `AGENTFLOW_HERMES_FALLBACK_CODEX_OK` 与 `AGENTFLOW_DSH_FALLBACK_CODEX_OK`。两次返回 usage 都记录 `cli=codex` 和正确的 `runtime_fallback_from=hermes/dsh`。这验证余额故障下现有 fallback 的实际通路；不表示 Hermes/DSh 自身成功，也不覆盖会话 worker 持久化、重启/取消竞态或跨运行时事实接力。

## 验收边界

这次记录证明 Codex 正常调用，以及 Hermes/DSh 余额故障时由 Codex 接手的真实调用路径；不能证明这三种 runtime 间已经成功传递上下文。Claude Code 的真实失败证据另见 [Claude Code 实跑记录](CLAUDE-CODE-2026-11-27.md)。Codex→Claude Code→DSh→Codex 连续事实接力、Hermes/DSh 余额恢复后的自身成功、实际对话取消和蜂群仍未验收；A3/A4/D1 保持 partial。

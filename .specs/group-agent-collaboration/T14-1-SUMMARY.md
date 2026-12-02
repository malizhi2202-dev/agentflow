# T14-1 Hermes/DSh 运行时切换

2026-11-30 用户要求后续与已有 Agent 都改用 Hermes 或 DSh。正式应用库盘点有 40 个 Agent，全部为 Codex、待机；无运行中 Agent 或排队/执行中的 ChatRun。平台机未发现 DSh CLI；Hermes 已安装且状态为运行中，默认模型为 `deepseek-flash`（DeepSeek）。因此本次将 40 个 Agent 统一迁移为 Hermes，`model_provider=cli`，模型名清空以使用 Hermes 当前默认模型，并清除 Codex 专用 thinking/service tier 及运行时注册/配置绑定。

迁移在单个 MySQL 事务中执行，先锁定并检查全部 Agent 与运行任务，再核对 40/40 更新行数。结果：`runtime=hermes` 共 40；非 Hermes/DSh 数量 0；残留 `gpt-6-luna` 或 Codex 档位 0。数据库变更前的运行时字段备份保存在 `/tmp/agentflow-agent-runtime-backup-20261130.json`，权限 0600。正式应用健康检查仍为 200，`consistent:true`，无问题。数据已保留的对话、系统提示词、Agent身份、工具和资源配置未改动。

Agent 创建/编辑页现在只列 Hermes/DSh；新建默认先选 DSh，DSh 当前不可用时选 Hermes。现有 Hermes 默认模式不要求手工选择模型目录；模型字段留空使用 Hermes 本机模型配置。前端专项 13/13 通过。

## 尚未完成

这次只切换配置，没有声称群任务已调用 Hermes：当前群执行队列仍使用应用 Responses API 的模型连接。T14-1 还需接通所选 Hermes/DSh 的真实群执行器，并验证隔离、撤权、运行时错误和无静默回退；真实模型调用也未在本次执行。

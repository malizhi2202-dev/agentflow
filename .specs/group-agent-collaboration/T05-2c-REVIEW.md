# T05-2c 评审：AgentFlow 自有模型连接

日期：2026-11-30。此文档只定义实现与验收合同；未读取 Codex 登录凭据，未调用真实模型。

## 现状与决定

- 当前 Agent 的 `runtime=codex` 会被 `agent_channel.provider_for_runtime` 和 `llm_providers.get_provider` 固定落到本机 CLI。`Agent.api_key_encrypted` 对新建 CLI Agent 为空；运行时模型目录由执行器上报，不是 AgentFlow 可用于服务端 API 的凭据或授权。
- 本机 `codex login status` 只说明 Codex CLI 已用 ChatGPT 登录。`codex exec --ignore-user-config` 的帮助明确认证仍使用 `CODEX_HOME`；`--sandbox read-only` 约束模型生成命令，不能证明同一进程读不到登录文件。不得读取、复制、解析或自动复用 CLI `auth.json`。
- 群执行新增**独立的应用模型连接**。旧私聊 runtime/model 与 CLI 配置保持原样；群授权必须显式显示连接类型、固定模型、预算和可用范围。没有可用连接时，群节点继续 `blocked/awaiting_runtime`，显示可操作的缺少连接原因，不把全拒绝计作执行验收通过。
- 最小可真实使用的首条通道为应用自有的 OpenAI API 连接：拥有者主动输入 API 凭据，由服务端加密保存并在受信服务端内调用无工具 Responses API。当前用户没有这类凭据，真实推理须在获得授权后单列 UAT。
- ChatGPT 计划用量的可选通道是应用自己的 Sign in with ChatGPT OAuth：应用注册自己的 client，用户同意，服务端保存与刷新该应用的 token，再直接使用无工具 Responses API。不能把 Codex CLI 的登录态当作本应用 OAuth 授权。该通道依赖外部 client 注册/资格和用户授权，不能用 fixture 宣称真实可用。

官方依据：[模型与推理](https://developers.openai.com/siwc/token-sharing-open-source/models-and-inference)、[账户与会话](https://developers.openai.com/siwc/token-sharing-open-source/profiles-and-sessions)、[预览限制](https://developers.openai.com/siwc/token-sharing-open-source/preview-limitations)、[沙箱安全](https://developers.openai.com/api/docs/guides/agents-api/environments/security)。OAuth 路径要求 `POST /v1/responses` 使用 `store:false`、`stream:true`；本地工具和 agent 仍可由 Codex app-server 调用，因此 app-server 本身不是群无工具隔离边界。

## 最小数据与接口

新增 `GroupModelConnection`：`id`、`owner_id`、`workspace_id`、`provider=openai`、`auth_kind=api_key|siwc_oauth`、`credential_ciphertext`、`credential_key_version`、`oauth_client_id`、`oauth_host_id`、`oauth_expires_at`、`status`、`version`、`revoked_at`、时间戳。凭据和 token 仅存服务端密文；列表/详情只返回 `has_credential`、连接状态、过期时间和脱敏账户标签，不返回密文、token 片段或可逆摘要。API key 和 OAuth 使用不同校验及轮换流程。

新增 `GroupAgentModelGrant`：`conversation_id`、`agent_id`、`connection_id`、固定 `model_slug`、每请求/群预算、`grantor_id`、`version`、`revoked_at`，并与现有群 Agent 调用授权分开。写入时锁工作区、群、Agent 成员、现有 `ConversationAgentGrant`、连接、模型授权；要求当前 Agent 拥有者和同工作区成员，连接也归该拥有者且属于该工作区。群管理员可撤销，不可代替拥有者创建/轮换连接或授予模型用量。重复授权幂等；撤销、重授、连接轮换均增加版本。固定模型必须来自该连接的账号级目录或真实可验证的模型能力，不能盲信 CLI 模型目录。

建议 API：

| 接口 | 合同 |
| --- | --- |
| `POST /api/group-model-connections` | 当前工作区成员创建归自己所有的连接；API key 只在 HTTPS 请求体传入一次；返回脱敏状态。 |
| `GET /api/group-model-connections`、`GET /{id}` | 仅连接拥有者可见；不回显凭据。 |
| `POST /{id}/verify`、`GET /{id}/models` | 服务端实时验证连接和账号模型目录；不把认证头或原始错误回传。 |
| `PUT /{id}/credential`、`DELETE /{id}` | 拥有者轮换或撤销；版本递增并使相关群 scope 失效。 |
| `PUT /api/chat/groups/{gid}/agent-model-grants/{aid}`、`DELETE ...` | Agent 拥有者显式选择连接、模型和预算；当前群权限复核；撤权立即失效。 |
| `GET /api/chat/groups/{gid}/agent-model-grants` | 群成员只见模型/预算/状态，不见连接秘密或拥有者私有配置。 |
| OAuth `start/callback/refresh/revoke` | 只有应用获得自有 client 注册后开放；PKCE、state、nonce、ID token 校验、回调绑定发起用户和工作区，刷新/撤销在服务端。 |

`backend/services/group_model_connections.py` 负责连接授权、加密、版本和模型目录；`group_model_connections_api.py` 仅做请求映射；`group_execution_scope.py` 的冻结/校验必须新增模型授权 ID+版本、连接 ID+版本、固定模型与预算，并在**执行前、每次模型调用前、结果发布前**复核。T05-2c 当前 `write_files` 未列出 `group_execution_scope.py`，但“撤销使 scope 失效”无法仅靠新表保证；实施时须与 T05-2b 协调把这项写入其可修改文件，或调整 T05-2c 文件范围。不要仅在 UI 隐藏按钮。

密钥实现须使用经长度校验的服务端主密钥、随机 nonce 的 AEAD，AAD 绑定连接 ID、拥有者、工作区和凭据版本；主密钥缺失/弱值时拒绝创建连接。现有 `encryption_service._get_key` 会将短字符串补零，`mask_key` 处理的是密文，不能直接作为新连接的安全校验或脱敏展示。HTTP 客户端固定官方 HTTPS endpoint，不接受用户自填 URL、代理、header 或任意 provider；禁用自动重试或用请求 ID 约束重试，设置连接/总超时与最大响应字节。模型调用不提供 tools、MCP、文件系统、项目路径、Agent 私有工具或 CLI fallback。只把冻结允许的群文本和最小提示发给模型。

迁移须用下一个空闲编号；独立建表和必要外键/唯一键，重复 up 幂等。down 先检查连接、授权、密文或清理账本是否存在，任何数据存在就拒绝，避免删除凭据/授权记录。工作区删除先撤销并清理相关模型授权/连接，再删群和工作区根；同一连接不能跨工作区复用。运行中撤销按 scope 版本停止后续调用并禁止结果发布。

## 验收矩阵

1. 真实 MySQL：创建、列出、轮换、撤销、并发重复授权；跨账号/工作区/群/非 Agent 拥有者全部拒绝；接口、事件、日志和异常不含明文或密文；迁移重复 up 与有数据 down 预检。
2. 凭据存储：数据库只见密文；同密钥可恢复，篡改 AAD、错密钥和弱/缺失主密钥均拒绝；轮换使旧 scope 失效。测试只用一次性假凭据，不读本机 CLI 登录文件。
3. 模型目录与验证：API 连接使用受控 HTTP fixture 验证请求头、官方固定目标、账号模型列表、错误脱敏、超时/429/401；CLI runtime 目录不能自动成为连接目录。
4. 群授权：Agent 入群和 chat grant 仍是前提；拥有者显式授权连接+固定模型+预算后才有资格；撤权/重授、拥有者离群、连接过期、Agent 换 owner、工作区撤权均使冻结 scope 失效。
5. 正向执行：真实群请求到达一个**可用连接**，无工具模型调用成功并以正确 Agent 身份回群；模型收到的请求体只含获准群文本，不含其他群、项目、私有文件、凭据或 Agent 自定义环境。仅模型 fixture 通过不等于真实账号成功；真实 API/UAT 单列。
6. OAuth 如启用：真实应用 client 注册和用户同意、PKCE/state/nonce/ID token、账号切换、刷新失败、撤销后拒绝；无外部注册时明确标为待验，不允许借用 Codex CLI `auth.json` 通过。
7. 前端：连接创建和授权是两层 UI；显示固定模型、预算、谁可撤销及阻塞原因；凭据输入提交后清空，任何页面/开发工具的 API 响应不回显秘密。桌面与 390px 浏览器验证错误、撤权与重新连接状态。

完成门槛：源码、真实 MySQL、前端专项和浏览器 fixture 可以先通过；“群 Agent 真正可用”只有应用自有连接在真实授权下成功调用模型、撤权测试通过后才可宣称完成。

# AUTH-SUPPORT-02：公开配置字段合同复核（2026-11-28）

固定参照：Mutica `757732a205239357e8893ffbf20b8cb465bc1a83` 的 `server/internal/handler/config.go::AppConfig/GetConfig` 与 `server/cmd/server/router.go` 匿名 `/api/config`。AgentFlow 当前入口为 `backend/routes/public_config_api.py`，同为匿名且受部署来源闸门限制。该叶只验公开配置投影和客户端兼容，不替代字段所指的实际产品功能叶项。

| 固定 Mutica 字段 | AgentFlow 当前合同与归属 |
|---|---|
| `allow_signup`, `google_client_id` | AgentFlow `allow_signup=false`，仅用户名/密码；Google/验证码缺口在 AUTH-LOGIN-01，不以空配置冒充 provider 可用。 |
| `workspace_creation_disabled`, `feature_flags` | AgentFlow 实际工作区创建门禁及 UI 均消费该 flag；仅投影 `password_login`、`anonymous_user_directory`、`workspace_creation` 三个确定的客户端安全布尔值，不返回原始规则。 |
| `local_worktree_supported` | Mutica 用于客户端判断服务端能否保留并门禁 `execution_mode=worktree`。AgentFlow 项目资源创建/更新已经保留此字段，并检查执行器 `local_directory_worktree_v1` 能力；本轮公开 `true`，单独的执行器能力仍须在资源操作时检查。对应 PRO-03。 |
| `cdn_domain`, `cdn_signed` | AgentFlow 无 CDN/CloudFront 签名分发；本轮显式返回空 `cdn_domain`，不声明 `cdn_signed`。文件/附件实际能力属 FILE-UPLOAD-01。 |
| `posthog_key`, `posthog_host`, `analytics_environment` | AgentFlow 无 PostHog SDK/发送管道；本轮显式返回空值，确保客户端不会因公开配置误开启外发。真实启用态与隐私合同仍属 ANALYTICS-01，保持 missing。 |
| `daemon_server_url`, `daemon_app_url` | Mutica 从配置的 app/public URL 推导自托管 CLI setup 地址，缺 app URL 时省略。AgentFlow 当前 CLI 只有 `auth`/`runtime`，无等价 daemon setup UI 或已配置公开 URL 合同；字段仍缺，交叉归 DMN-02。不得从未验证的 Host 请求头拼接。 |
| `vcs_integration_available` | Mutica 由 VCS feature switch 决定 UI 部署级门禁；AgentFlow 的项目 Git 资源不等于 GitHub App 连接，尚不能宣称 true。实际连接能力归 SCM-01。 |
| `local_dir_browser_supported`, `agent_conversation_starters_supported`, `comment_delete_keep_replies_supported`, `tuitui_supported` | 这些是客户端对具体服务端操作的兼容声明，缺失应 fail closed。AgentFlow 目前不宣称支持；真实行为分别归 DIR-01、AG-01/CHAT-01、ISS-03、CHAN-01。不得仅为填字段写 true。 |
| `server_version` | Mutica 只在自托管且有 build stamp 时输出。AgentFlow 尚无对应后端构建版本注入与帮助页消费，待部署发布链补齐；不能把前端 `package.json` 版本冒充后端版本。 |

## 本轮验证与边界

- `backend/tests/test_public_config.py` 的匿名响应白名单加入真实 `local_worktree_supported=true` 和无 CDN/analytics 的空字段；项目资源测试原有正反例验证运行器具有/缺少 worktree 能力时保存分别成功/400。
- 命令：`AGENTFLOW_TEST_DATABASE_URL='mysql+pymysql://root@127.0.0.1:3307/mysql' python scripts/run_backend_mysql_tests.py -m unittest tests.test_public_config tests.test_project_resources -q`；disposable MySQL **20/20 OK**。未进行真实 PostHog、CDN、VCS 或 daemon setup 启用态验证；本叶继续 `partial`，各被引用功能叶项状态不随公开字段变化。

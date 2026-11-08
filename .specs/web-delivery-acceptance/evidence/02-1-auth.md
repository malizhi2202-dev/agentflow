# T02-1 本地合成身份与认证 OpenAPI

- 批次：`T02-1-local-auth-20261108-212924`；环境：T01 已核本机隔离 MySQL schema。
- T01 批次：`T01-w0-7aa2b88da7f9-20261108-03`；schema：`wda_t01_m79_a60428bd_03`；MySQL 端口：3307。
- 服务：同 checkout SHA `a60428bd129dcf55373564adf7a52dbfa6977a90`；地址仅监听 `127.0.0.1:18107`；`DEPLOY_MODE=localhost`。
- 原件：`raw/auth-results.json` 与 `raw/project/audit.jsonl`（目录 0700、文件 0600）；五身份口令仅在 `raw/identity-credentials.json`（0600）供后续本地批次受限使用，cookie/token 不持久化。
- 五类身份通过真实 HTTP 登录与 `/api/auth/me`：

| 类别 | 登录 | `/me` | 有效角色 | 权限 | 必须改密 |
|---|---:|---:|---|---|---|
| admin | 200 | 200 | admin | audit:view, project:delete, project:read, project:write, user:manage, workflow:stop | true |
| guest | 200 | 200 | user | 无 | false |
| owner | 200 | 200 | user | 无 | false |
| participant | 200 | 200 | user | 无 | false |
| operator | 200 | 200 | user | 无 | false |

- `/openapi.json`：认证 HTTP 200（JSON 可解析）；匿名 HTTP 401。
- 权限、会话和响应体核验通过；登记远端与 `./logs` 仍为 `NOT_VERIFIED`。

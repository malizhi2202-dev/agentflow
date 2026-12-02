# T05-2c 应用自有模型连接：后端首批

2026-11-30。状态：**后端连接与显式群授权子合同通过；完整配置 UI、OAuth 和真实模型调用待验**。没有读取、复制或使用 Codex CLI 登录凭据，没有调用收费模型。

## 已实现

- `backend/models/group_model_connection.py`：独立连接与群 Agent 模型授权表，连接限定 owner/workspace/OpenAI API key；授权绑定既有群 Agent chat grant、固定模型、预算和双方版本。
- `backend/migrations.py` 的 `204_group_model_connections`：建表和约束重复 up 安全；有连接或授权记录时 down 拒绝以防凭据丢失。`backend/routes/workspaces_api.py` 删除目标工作区时先清授权再清连接。
- `backend/services/group_model_connections.py`、`backend/routes/group_model_connections_api.py`：拥有者创建/列出/详情/轮换/撤销连接；以官方固定模型目录验证模型，再由 Agent 拥有者显式授权群模型。AES-GCM 随机 nonce 与行 ID/owner/workspace/version AAD；主密钥缺失或不足 32 字节时拒绝创建。API 从不返回凭据或密文，所有响应均 `executable:false`，以免将目录资格当实际执行资格。
- `backend/models/__init__.py`、`backend/main.py` 注册模型和路由。群 scope 的版本冻结与无工具调用子合同记录于 `T05-2b-SUMMARY.md`。

## 证据与边界

真实 disposable MySQL `tests.test_group_model_connections` 原有 **6/6 OK**；新增模型目录正向/撤销竞态/401 脱敏 **2/2 OK**。覆盖密文/owner 隔离、缺主密钥拒绝、群授权与连接撤销、轮换使旧授权不可用并显式重授、迁移重复 up 和有数据 down 拒绝、非法/畸形/超长凭据请求不回显。秘密请求由异步受限解析依赖读取；创建与轮换数据库路由保持同步函数，由 FastAPI 线程池执行，专项断言了该线程边界。新增 `GET /api/group-model-connections/{id}/models` 只用该连接的应用凭据请求固定官方 `/v1/models`，限制时间、响应字节数和条目数，仅返回安全模型 ID；请求前后复核 owner、工作区、连接版本和撤销。Python 编译通过。测试仅使用一次性假 API key 与 HTTP fixture；模型目录和真实推理均无真实账号成功证据，不能把 CLI `--list-models` 当来源。

待验：桌面/390px 的连接和群授权 UI；跨工作区浏览器操作；应用自有 OAuth client 注册与用户同意（如启用）；T05-3 worker 到群消息/事件的完整执行链；由用户提供的真实 API 凭据及实际获准模型成功调用。不能以现有 fixture 将 T05-2c 或 AC21/26 标为完整完成。

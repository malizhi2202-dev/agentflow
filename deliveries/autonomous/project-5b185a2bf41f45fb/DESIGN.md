# DESIGN.md — 4A 最小系统

## 0. 决策摘要
以 FastAPI + SQLite（参数化 SQL/SQLAlchemy 由实现方按兼容性择一）+ React/Vite 实现单体应用；同源 `/api` 代理到 FastAPI。登录使用服务端签名/随机会话令牌（HttpOnly、SameSite cookie），密码使用成熟 bcrypt/argon2 库哈希；不得自制密码学。配置仅从环境读取，禁止记录密钥。SQLite 便于独立托管和可重复验收，首版单实例。

## 1. 模块与边界
- `backend`: API、认证、授权、账号/角色数据、审计及 `/api/ask`。
- `frontend`: 登录、账号管理、审计 UI；仅呈现服务端授权结果。
- `tests`: API 与浏览器端到端验证，真实推理路径不得 mock。
- 数据模型：User(id, username unique, password_hash, active, created_at, updated_at)，Role(id,name)，Permission(id,code)，UserRole、RolePermission 关联；AuditEvent(id, actor_id nullable, action, target, outcome, request_id, created_at)。
- 初始 admin 凭据只由托管环境注入或首次启动安全生成；不得写入仓库、日志或文档。

## 2. 身份、授权与审计
每个请求在后端解析会话并检查账户 active。权限以 permission code 表达，管理员默认拥有管理账号/角色/审计权限；普通用户仅有自助读取权限。角色修改和停用管理员前在事务中检查至少保留一个有效管理员。登录失败也写 audit，但不得暴露用户名是否存在。管理操作审计与变更同事务；拒绝的授权操作尽可能记录 actor/action/target/outcome。

## 3. API 契约
详见 `API_CONTRACT.md`。统一错误体 `{ "detail": "...", "code": "..." }`。分页参数 limit(1..100)、offset(>=0)。时间为 UTC ISO-8601。API JSON 使用 snake_case。

## 4. 风险与缓解
- Cookie CSRF：SameSite=Lax，修改请求校验 Origin/CSRF token；部署 HTTPS 时 Secure。
- 会话泄漏：HttpOnly cookie、短期过期、登出服务端撤销；响应禁缓存。
- 最后管理员竞态：数据库事务/锁保护不变量并作并发测试。
- 密码暴力猜测：统一失败响应及合理速率限制；限制记录敏感数据。
- 推理服务不可用：`/api/ask` 有超时并返回 503，不提供预置结果；平台端点从托管注入。

## 5. 验收门
G2 通过条件：边界清晰、API 冻结、上述安全风险可测试。G3 审查代码与实际文件清单；测试门执行 AC 与错误路径。未经真实托管/真实推理调用不得宣称交付完成。

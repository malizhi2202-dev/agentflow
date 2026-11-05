# T01 环境、身份与证据探针

## 批次与版本

- 批次：`T01-resume-2026-11-05-01`
- 仓库提交：`9d12df41`
- 范围：只对批准的测试地址 `192.168.36.129` 发起无凭据只读 HTTP/TCP 探针；未读取环境变量、凭据、令牌或服务端配置。
- 服务端实际版本、运行服务归属、浏览器版本：未能从当前只读接口确认。

## 实际数据库入口

- 源码入口：`backend/database.py` 以 `DATABASE_URL` 环境变量构造 SQLAlchemy engine；未配置时源码默认值是项目 `platform.db` SQLite 文件。此为源码默认，不能证明当前运行服务采用该入口。
- 测试目标：调度评论授权候选环境 `192.168.36.129` 的 `agentflow` schema。
- 命令：Python TCP connect probe 至 `192.168.36.129:3306` 与 `:3307`（2 秒超时）；两端口均返回 `ConnectionRefusedError: [Errno 111] Connection refused`。
- 结果：未能确认运行服务实际数据库入口，也未证明 `agentflow` 对应此服务；没有连接数据库或尝试其他端口/凭据。影响：不能声称真实数据库读写/业务状态已验证；W1 保持阻塞。

## 服务健康与业务日志

- 命令：`GET http://192.168.36.129:8000/api/health`，超时 4 秒。
- 结果：HTTP 200，响应 `{"consistent":true,"issues":[]}`（31 bytes）。
- 命令：`GET http://192.168.36.129:8000/api/projects`、`/api/auth/me`、`/api/roles`，均未带认证信息。
- 结果：三项均 HTTP 401；不记录响应正文，不尝试猜测或读取身份凭据。
- 项目根 `./logs/t01-service-probe.jsonl`：保存以上真实请求结果的客户端探针记录，目录 mode `0700`、记录文件 mode `0600`（仅当前执行用户可读）；校验器逐行核 JSON 命令及退出码并扫描疑似凭据模式。
- 该文件是客户端探针日志，不冒充服务端业务日志。服务端业务日志目录、只读主体/范围及业务事件日志尚未核实；HTTP 401 及无法查询服务端日志是明确阻塞。影响：请求级业务日志链路和数据库响应未验收。

## 五类合成身份及实际权限

| 身份 | 已知角色标识 | 实际认证/授权验证 |
|---|---|---|
| guest | guest | 未运行：无已提供的合成登录材料；不能将匿名 401 当作 guest 权限验证 |
| admin | admin | 未运行：同上 |
| owner | owner | 未运行：同上 |
| participant | participant | 未运行：同上 |
| operator | operator | 未运行：同上 |

`/api/projects`、`/api/auth/me`、`/api/roles` 匿名请求都返回 401。该结果只证明匿名请求被拒绝，不证明五类身份的实际角色映射或权限矩阵。未读取凭据、未伪造登录或用合成数据替代验收。影响：T01 身份权限门未通过，W1 不释放。

## OCR 与原始证据

- 检查命令：`command -v tesseract ocrmypdf pdftoppm`；均不可用。
- Python 模块探针：`pytesseract`、`easyocr`、`paddleocr`、`rapidocr`、`doctr`、`cv2` 均未安装；Pillow 可用但不提供 OCR。
- 可用 OCR：当前环境未发现。明确限制：无法扫描截图内文字；任何包含截图的原始证据必须阻塞，直至提供/批准可用 OCR 能力并完成验证。未生成原始截图/HAR/响应，不以空扫描宣称安全通过。
- 原始证据保留期限：本批未生成原始件；后续生成件的清理时点须在生成前由 T01/T11 账本逐件登记并核实。

## 阻塞与裁决

- 阻塞：运行服务数据库入口/schema 对应关系、服务端业务日志只读范围、五种身份的真实凭证与权限、OCR 扫描能力均未验证。
- 已查阅 `.specs/LESSONS.md` 的 L-014；本次只读查证环境连接与源码入口，不执行 schema 变更/迁移，因此不重试 L-014 中真 MySQL 迁移操作。
- T01_RESULT=BLOCKED。当前证据不满足 T01 done；W1 不释放。

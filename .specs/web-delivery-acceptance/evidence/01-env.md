# T01 · 隔离验收环境和五类合成身份

## 结果

**状态：BLOCKED；W1 不释放。** 当前证据只能确认指定主机上有可达的 Web/API 服务，无法证明 `agentflow` MySQL schema 可用、业务日志范围只读、五类账号在目标环境中的实际权限，也无法扫描截图中的文字。没有使用或查看任何凭据，没有连接到可写数据库，没有启动验收数据操作。

## 固定信息

- 代码提交：`9d12df412e8784417fda1f248a4beb85e762c942`（本 worktree HEAD）。批准基线：`347e9a01`。
- 主机：`192.168.36.129`；Web `5173`、API `8000` 可达；MySQL 预设端口 `3306`、项目 E2E 文档端口 `3307` 均拒绝连接。
- 项目 schema 名：`agentflow`（任务指定）；实例/schema 对应关系尚未验证。
- 项目根 `./logs` 与 `./.logs` 均不存在，因而没有可确认的只读日志主体或目录权限。
- 角色映射（任务指定的合成角色名）：`guest → guest`、`admin → admin`、`owner → owner`、`participant → participant`、`operator → operator`。实际账号标识、登录探针与服务端授权结果均未验证；未尝试猜测或读取凭据。
- 原始证据保留：按 DESIGN §1 / D4，原始件仅作本 change 受控临时文件，验收结束后逐件删除并记录；本轮没有生成或保存原始 HAR、截图、响应或逐请求日志。当前没有可验证的目录访问控制或到期清理执行记录。
- 本地工具：Python 3.14.0、MySQL CLI 8.0.46、Node.js v22.23.1、pnpm 12.15.0；没有安装 `tesseract` / Python OCR 包。浏览器版本未探测。

## 探针账本

每条输出是本轮实际命令的脱敏摘要；端口探测没有读取服务内容。健康检查响应仅记录状态码，不保存响应体或请求头。

| 探针 | 状态 | 批次 | 命令 | 退出码 | 脱敏输出 / 原因 |
|---|---|---|---|---:|---|
| Web/API 可达性 | passed | `T01-env-20261105-01` | Python `urllib` GET `http://192.168.36.129:5173/`、`http://192.168.36.129:8000/api/health` | 0 | Web 200；API health 200；只记录状态码与 Content-Type。 |
| API 默认健康路径鉴权 | blocked | `T01-env-20261105-01` | Python `urllib` GET `http://192.168.36.129:8000/health` | 1 | HTTP 401；未提供认证信息。认证角色探针未执行。 |
| `agentflow` MySQL 只读探测 | blocked | `T01-env-20261105-01` | `mysql --no-defaults --connect-timeout=3 -h 192.168.36.129 -P 3306 -u root -N -e 'SELECT DATABASE(), VERSION()'` | 1 | TCP 连接拒绝；未连接数据库。3307 TCP 连接也拒绝。实例、schema 与只读权限未验证。 |
| 项目根日志目录与只读范围 | blocked | `T01-env-20261105-01` | `find logs .logs -maxdepth 2 -type f`；`stat logs .logs` | 1 | 两个候选目录均不存在；业务日志路径、主体与权限未知。 |
| 五类身份与角色权限 | blocked | `T01-env-20261105-01` | 未运行（无可验证合成账号及安全凭据供登录探针使用） | `not_run` | 五类角色名称已按任务登记；实际账号和授权结果未核实。 |
| 截图 OCR 能力 | blocked | `T01-env-20261105-01` | `tesseract --version` | 127 | OCR 可执行文件不存在；当前无截图原件。存在截图时不得跳过 OCR 扫描。 |

## 扫描与公开内容

- 原始文件清单：空；本轮未生成原始证据，不将其记作扫描通过。
- 扫描器会对公开工件和受控目录中的文本原件扫描凭据 / JWT / 邮箱模式；图像原件需 OCR；未知格式或扫描工具缺失将阻塞。匹配诊断只输出相对路径与类别，不输出匹配值。
- 当前工件仅含环境标识、状态码、命令摘要和阻塞原因，没有原始响应、日志、截图、个人数据或访问凭据。
- W1 前置待补：确认 MySQL 实例与 `agentflow` schema 的实际映射并执行只读探针；提供/核实项目业务日志路径与最小只读范围；在不读取或输出密钥的前提下验证五类合成账号角色权限；具备截图 OCR 扫描器及受控原始件目录/清理记录。

## 机器可读账本

```json
{
  "task": "T01",
  "status": "blocked",
  "raw_files": [],
  "probes": [
    {"name":"web_api_reachability","status":"passed","batch_id":"T01-env-20261105-01","command":"Python urllib GET web root and /api/health; status codes only","exit_code":0,"output":"Web 200; API health 200"},
    {"name":"api_authenticated_health","status":"blocked","batch_id":"T01-env-20261105-01","command":"Python urllib GET API /health without credentials","exit_code":1,"output":"HTTP 401; authentication probe not run"},
    {"name":"agentflow_mysql_read_only","status":"blocked","batch_id":"T01-env-20261105-01","command":"mysql --no-defaults --connect-timeout=3 -h 192.168.36.129 -P 3306 -u root -N -e 'SELECT DATABASE(), VERSION()'","exit_code":1,"output":"TCP connection refused on 3306; 3307 also refused; schema unverified"},
    {"name":"business_log_path_permissions","status":"blocked","batch_id":"T01-env-20261105-01","command":"find logs .logs -maxdepth 2 -type f; stat logs .logs","exit_code":1,"output":"Neither candidate directory exists; scope and permissions unverified"},
    {"name":"synthetic_identity_role_mapping","status":"blocked","batch_id":"T01-env-20261105-01","command":"not run; no verified synthetic account identifiers available","exit_code":"not_run","output":"Role labels recorded; actual account permissions unverified"},
    {"name":"screenshot_ocr_scanner","status":"blocked","batch_id":"T01-env-20261105-01","command":"tesseract --version","exit_code":127,"output":"OCR executable unavailable; no screenshot originals present"}
  ]
}
```

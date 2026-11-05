# T01 环境、身份与证据边界

## T01 决策与范围

✅ 超时自决：按已授权本地隔离替代方案续跑。只在自建 DB/schema 与本项目日志范围内操作；不读取已有账号、凭据或他人数据。没有把本地观察写成真实 `agentflow` 环境通过。

本地替代环境：当前 checkout `9d12df412e8784417fda1f248a4beb85e762c942`。用户授权的目标 `agentflow` 现场与当前运行服务归属未能核实，因此未向本地已有端口发送请求、未连接已有 MySQL、未启动或修改共享服务，也未签发任何账号。W1/T02 保持锁定。

## 环境与边界

| 项目 | 现场观察 | 判定 |
|---|---|---|
| checkout | `git rev-parse HEAD` → `9d12df412e8784417fda1f248a4beb85e762c942` | 已记录 |
| Python / Node | `python3 --version` → Python 3.14.0；`node --version` → v22.23.1 | 已记录 |
| 本地监听 | `ss -ltn` 显示 8000、5173、3306 有监听；未请求端口 | 服务归属未验证 |
| 进程来源 | 只读进程表显示 8000 服务来自 `/home/malizhi/ai/agentflow-data`；5173 来自 `/home/malizhi/ai/agentflow`；另有 MySQL 进程。它们不是当前 checkout 的自建实例 | 不连接、不读进程环境、不读取数据库配置 |
| 独立数据库 | 未创建本任务专属 MySQL 实例/schema；已发现的 `/var/tmp/agentflow-mysql` 不属于本任务自建数据，未访问 | 阻塞：须在本任务隔离边界内自建后复验 |
| 浏览器 | 当前没有本任务启动的浏览器现场 | 未验证 |
| 依赖/日志 | 未读取外部服务日志或其配置；未找到可证明属于本 checkout 的业务日志目录 | 未验证 |

## 五类合成身份

| 身份类别 | 合成账号 | 角色映射 | 状态 |
|---|---|---|---|
| 管理员 | 未签发 | 未验证 | 阻塞：没有本任务自建认证环境 |
| 项目负责人 | 未签发 | 未验证 | 阻塞：没有本任务自建认证环境 |
| 项目参与者 | 未签发 | 未验证 | 阻塞：没有本任务自建认证环境 |
| 普通用户 | 未签发 | 未验证 | 阻塞：没有本任务自建认证环境 |
| 访客/未认证 | 未签发 | 未验证 | 阻塞：没有本任务自建认证环境 |

不曾读取既有账号或凭据。后续身份只能在隔离替代环境按项目认证代码签发，并应记录一次性合成标识与实际角色权限，不记录密码、令牌或会话值。

## 只读数据库与日志范围

尚未创建自有 DB/schema、只读主体或受控日志目录，故没有可执行的只读范围探针。远端 `agentflow` 的最小只读权限、主体及范围仍未验证；不得用当前已存在的本机 MySQL 或监听端口推断其隔离归属。

## 实时探针

| 探针 | 命令 | 退出码 | 结果 |
|---|---|---:|---|
| checkout 版本 | `git rev-parse HEAD` | 0 | `9d12df412e8784417fda1f248a4beb85e762c942` |
| runtime 版本 | `python3 --version && node --version` | 0 | Python 3.14.0；Node v22.23.1 |
| 监听概况 | `ss -ltn` | 0 | 8000/5173/3306 监听；因服务归属不符/未证实，未发 HTTP 请求 |
| 浏览器逐身份探针 | 未运行 | — | 未建立隔离身份与浏览器现场 |
| DB 权限/数据前后态 | 未运行 | — | 未连接已有 DB，尚无本任务自建 schema |
| 业务日志读权限/逐请求日志 | 未运行 | — | 未读取现有日志，尚无本任务自建日志目录 |

## 证据生命周期与原始件

本轮没有生成 Network/HAR、截图、响应或逐请求日志原始件；因此无原始件可扫描、无可脱敏索引，也无可核验的到期删除记录。当前仅有脱敏摘要；原始件四类索引为空，按 T01 契约阻塞。仅本地工件中的脱敏状态摘要对本 workspace 可见。保留期限以测试结束为界；测试未开始，尚未触发清理。

```raw-evidence-index
[]
```

## 最新精确 verify

命令：`python3 scripts/acceptance/check_evidence.py --task T01 && git diff --check`

实际输出：

```text
BLOCKED: T01 raw original missing from index: network_har
BLOCKED: T01 raw original missing from index: request_log
BLOCKED: T01 raw original missing from index: response
BLOCKED: T01 raw original missing from index: screenshot
BLOCKED: T01 live environment evidence is incomplete
BLOCKED: T01 retention and cleanup evidence is incomplete
T01 evidence blocked: 6 issue(s)
```

退出码：1。由于 `&&` 短路，链中的 `git diff --check` 未执行；单独运行 `git diff --check` 退出码 0。`python3 -m py_compile scripts/acceptance/check_evidence.py` 退出码 0（语法检查）。本次差异检查确认只新增本任务写集两项：本工件与 `scripts/acceptance/check_evidence.py`；开始前已存在的 `.multica/`、`AGENTS.md` 未修改。该 verify 失败不放行 W1。真实 `agentflow` 环境、五类身份的有效角色、浏览器现场及逐请求数据库/日志证据仍未验证。

`LIVE_ENVIRONMENT=BLOCKED`
`RETENTION_CLEANUP=BLOCKED`

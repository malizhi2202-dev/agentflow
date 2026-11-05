# T01 环境与身份证据

- task: T01
- status: BLOCKED（W1/T02 保持锁定）
- verified_at: 2026-11-05（本地工作区时区）
- checkout: `agent/agent/mali-6-1b5606ac2741-0d452b57892b`
- checkout_head_at_probe: `9d12df412e8784417fda1f248a4beb85e762c942`
- approved_environment: `192.168.36.129` / `agentflow`（test-environments 登记）
- raw_materials_created: none
- retention: 本轮未产生原始截图/HAR/响应/逐请求日志；无清理对象。后续原始材料须只放在受控且被忽略的目录，并在 T11 核验清理；公开工件只保留脱敏摘要与索引。

## 实际只读探针

| 批次 | 命令 | 退出码 | 脱敏结果 |
|---|---|---:|---|
| T01-env-01 | `systemctl --user --no-pager --type=service --state=running --plain` | 0 | `agentflow-backend.service`、`agentflow-frontend.service`、`agentflow-mysql.service` 均 active；MySQL unit 描述绑定本机 `127.0.0.1:3307`。 |
| T01-env-02 | `ss -ltn` | 0 | MySQL 3307 仅监听 `127.0.0.1`；API 8000 与前端 5173 监听 `0.0.0.0`。监听地址不单独视作隔离证明。 |
| T01-env-03 | `systemctl --user show agentflow-backend.service --property=Id,ActiveState,MainPID,FragmentPath`；MySQL unit 同命令 | 0 | API unit PID `1921`，MySQL unit PID `985`；未读取 unit 原文或进程环境。 |
| T01-env-04 | `mysql --no-defaults --protocol=tcp -h127.0.0.1 -P3307 -uroot --connect-timeout=2 --batch --skip-column-names -e "SELECT VERSION(); SELECT SCHEMA_NAME FROM information_schema.schemata WHERE SCHEMA_NAME='agentflow';"` | 0 | 版本 `8.0.46-0ubuntu0.22.04.4`；获批 schema `agentflow` 存在。只读查询；没有修改 schema 或数据。 |
| T01-env-05 | `mysql --no-defaults --protocol=tcp -h127.0.0.1 -P3307 -uroot --connect-timeout=2 --batch --skip-column-names -e "SELECT ID, USER, HOST, DB, COMMAND FROM information_schema.PROCESSLIST WHERE DB='agentflow';"` | 0 | 三条连接均为 `DB=agentflow`、`COMMAND=Sleep`；仅记录非秘密连接元数据。查询身份为 `root`，不能证明最小只读权限。 |
| T01-env-06 | `ss -tnp | rg ':(54774\|54778\|54758)([[:space:]]|$)'` | 0 | MySQL 3307 的三个对端 socket 均对应 `python` PID `1921`；与 API unit PID 相同，关联到获批 `agentflow` schema。未读取进程环境。 |
| T01-env-07 | `curl --silent --show-error --max-time 3 http://127.0.0.1:8000/api/health --output /dev/null --write-out 'HTTP %{http_code}\n'` | 0 | HTTP 200；健康路由响应未输出或保存正文。 |
| T01-env-08 | `ls -ld /tmp/mysql /var/tmp/agentflow-mysql/data .logs logs` | 2 | `/tmp/mysql`、项目 `.logs`、`logs` 不存在；现有 MySQL 数据目录为 `/var/tmp/agentflow-mysql/data`。仅列目录元数据。 |
| T01-env-09 | `python3 --version; node --version; pnpm --version` | 0 | Python `3.14.0`、Node `22.23.1`、pnpm `12.15.0`。 |
| T01-env-10 | `mysql --no-defaults --protocol=tcp -h127.0.0.1 -P3307 -uroot --connect-timeout=2 --batch --skip-column-names -e "SELECT VERSION();"` | 0 | MySQL `8.0.46-0ubuntu0.22.04.4`。 |
| T01-env-11 | `for browser in chromium chromium-browser google-chrome firefox; do command -v "$browser" || true; done` | 0 | 没有发现这些浏览器在当前命令搜索路径中的可执行文件；未启动浏览器。 |

## 闭锁项

- `datasource_association: PASS`：以 service unit PID、socket 对端、只读 `PROCESSLIST.DB` 将 API 进程关联到本机 MySQL `agentflow` schema；未查看 `DATABASE_URL` 实际值、进程环境、密钥或含凭据配置原文。
- `runtime_versions: BLOCKED`：已记录 MySQL 与 Python/Node/pnpm 版本，但 backend/frontend 服务构建版本及实际依赖锁定状态未形成证据。
- `browser_version: BLOCKED`：命令搜索路径未发现 Chromium/Chrome/Firefox；T01 浏览器版本与真实浏览器探针未核实。
- `synthetic_identities: BLOCKED`：guest/admin/owner/participant/operator 五类账号的实际合成账号标识、角色映射及签发路径尚无非秘密证据；没有创建身份或调用登录/API。
- `database_log_read_only: BLOCKED`：schema 探针使用 `root` 只执行只读 SELECT，不能证明该主体具备最小只读权限；日志位置/查询主体与可见范围未核实，`.logs`/`logs` 均不存在。登记范围为项目 `./logs`，但无目录或日志读取授权证据。
- `raw_original_scan: BLOCKED`：本轮未生成原始网络记录、HAR、截图、响应或逐请求日志；因此尚无可扫描原始件，也没有证据证明图中文字 OCR、疑似命中处理、访问控制和到期清理链路。原始件进入前不得解除此项。
- `probe_status: BLOCKED`：健康探针通过；完整 T01 权限、身份与原始件安全条件未满足，不能据此判定 AC-10～14 完成。
- W1/T02：LOCKED；须补足以上全部条件并重新运行 T01 校验器。

## 证据边界

所有 SQL 都是显式只读 SELECT；没有创建账号、改库、写业务数据、读取日志、读取进程环境/凭据或保存原始网络响应。MySQL `root` 仅用于本次只读识别查询，不作为后续验收身份或只读权限证明。

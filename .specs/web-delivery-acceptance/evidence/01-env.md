# T01 环境与现场证据记录

## 基线与执行范围

- 批准基线：`75a1cc98519b517594636072074f5f8a5c4d6fe8`；目标提交：`7c4c876e7204f36a75a8564d8acaaa3939bd89fa`。目标提交基于批准基线的独立分支 `agent/agent/mali-16-t01`，此次续办在该分支进行；只允许写本文件与 `scripts/acceptance/check_evidence.py`。
- 登记环境：`192.168.36.129` 的 `agentflow` schema、项目根 `./logs`、guest/admin/owner/participant/operator 合成身份。授权动作含合成身份映射与验收、数据库建测数据及项目日志操作；本次数据库和日志只读探查没有成功建立，未创建或删除数据，未读取凭据、未改数据库/系统配置、未接触生产数据。
- 本地执行器：Python `3.10.12`、Node `v22.23.1`、npm `10.9.8`；`tesseract`、Chromium/Chrome、Firefox、Playwright 与 pytesseract 未发现。Python Pillow、PyMySQL 可用。运行服务构建 SHA 与依赖版本尚未核实。
- 用户已确认原始证据仅保留至本轮测试完成，随后删除。本轮未取得原始件，因此未创建证据留存目录。

## 身份、权限与数据范围

| 项目 | 现场结果 | 判定 |
| --- | --- | --- |
| guest/admin/owner/participant/operator 实际身份与权限 | 未获取身份材料、未发身份请求；无目标实例角色映射证据 | BLOCKED：需可核验的五类合成身份及实际角色权限 |
| 匿名访问保护路由 | `GET /api/projects` 与 `GET /api/auth/me` 均 HTTP 401 | 仅证明匿名请求被拒绝，不证明任一合成身份的权限 |
| `agentflow` schema 只读权限 | 对登记地址 `192.168.36.129:3306` TCP 连接被拒绝；未建立数据库会话 | BLOCKED：数据库端口当前不可达，schema、实例归属及 grants 均未核实 |
| 项目根 `./logs` 只读探查 | 当前项目工作树不存在 `./logs` 目录；没有读取日志 | BLOCKED：业务日志目录/来源与实际读取权限未核实 |
| 原始证据范围与清理 | 无 `evidence/T01/raw/`、无脱敏索引、无原始响应/截图/HAR/逐请求日志 | BLOCKED：现场原始证据缺失；完成测试后按用户要求删除原始件 |

## 探针批次

批次 `T01-env-20261105-02`。以下请求均只针对获准测试地址的只读 GET/TCP 探测；不保留响应正文，不发送身份凭据，不将健康响应折算为业务库、日志或角色权限通过。

| 探针 | 命令/目标 | 退出/结果 | 证据与结论 |
| --- | --- | --- | --- |
| 后端健康 | Python `urllib.request.urlopen(url, timeout=3)`；`GET http://192.168.36.129:8000/api/health` | 命令退出 0；HTTP 200 | 仅健康路由可达，响应正文丢弃；不证明服务构建、DB、日志或身份 |
| 后端 ping | 同一只读命令；`GET http://192.168.36.129:8000/api/ping` | 命令退出 0；HTTP 200 | 仅 ping 路由可达，响应正文丢弃 |
| 匿名身份边界 | Python `urllib`；分别 GET `/api/projects`、`/api/auth/me` | 命令退出 0；均 HTTP 401 | 匿名访问被拒绝；五类合成身份仍 BLOCKED |
| OpenAPI/服务版本 | Python `urllib`；GET `/openapi.json` | HTTP 401 | 版本与路由清单不可匿名读取，服务版本/依赖版本未核实 |
| MySQL 端口 | Python `socket.create_connection(('192.168.36.129', 3306), timeout=2)` | `ConnectionRefusedError` | 数据库现场不可达，未连接/查询 |
| 日志目录 | `Path('logs').is_dir()` 与文件计数 | 目录不存在 | 无可读取的项目日志；日志来源与权限未核实 |
| 浏览器/OCR | `shutil.which` 检查浏览器和 Tesseract；Python 模块检查 Playwright/pytesseract | 均不可用 | 当前无浏览器现场操作能力。校验器只在实际存在截图时调用 OCR；无截图时报告截图证据缺失并阻塞，不额外报 OCR 不可用 |

上述命令只索引了状态码/错误类别，未保留响应正文或网络包。运行目标的服务归属与构建 SHA 仍未证明。

## 原始证据与安全扫描

- 校验器要求受控原始件目录 `.specs/web-delivery-acceptance/evidence/T01/raw/`，目录权限 `0700`、文件权限 `0600` 且不得被 Git 跟踪；公开工件只保留脱敏索引。
- 当前目录没有 Network/HAR、截图、响应、逐请求日志或 `evidence/T01/index.md`。无截图时校验器不会调用 OCR；截图本身仍是 TASK 要求的证据项，缺失仍须非零退出。具备截图时若 OCR 工具不可用/失败则该截图不可扫描并阻塞。
- 实际校验命令输出：

```text
BLOCKED .specs/web-delivery-acceptance/evidence/T01/raw: raw_evidence_directory_missing
BLOCKED .specs/web-delivery-acceptance/evidence/T01/raw: network_and_har_evidence_required
BLOCKED .specs/web-delivery-acceptance/evidence/T01/raw: screenshots_evidence_missing
BLOCKED .specs/web-delivery-acceptance/evidence/T01/raw: responses_evidence_missing
BLOCKED .specs/web-delivery-acceptance/evidence/T01/raw: request_logs_evidence_missing
BLOCKED .specs/web-delivery-acceptance/evidence/T01/index.md: public_redacted_index_missing
T01 evidence check blocked: 6 issue(s); values were not emitted.
退出码：1
```

## 结论与最小外部缺口

**BLOCKED；W1/T02 继续锁定。** 可达证据仅有健康/ping HTTP 200 和两个匿名保护路由 HTTP 401。不可达/缺失项为：MySQL `192.168.36.129:3306` 拒绝连接、项目工作树没有 `./logs`、无经核验的五类合成身份与角色映射、OpenAPI 被匿名访问拒绝、无浏览器与 OCR 可执行环境、无 Network/HAR/截图/响应/逐请求日志及脱敏索引。最小外部缺口：恢复登记测试库的可达性并提供非秘密实例归属与只读合成账号角色映射；提供已授权业务日志目录/只读范围；提供五类合成身份的可用测试登录方式；在具备浏览器和 OCR 的验收执行环境中运行真实请求并安全采集所需证据。齐备后重跑 TASK 精确 verify。健康检查和匿名 401 均不计为数据库、日志或身份实权通过。

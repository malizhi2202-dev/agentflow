# T01 隔离环境与证据记录

T01_STATUS: BLOCKED
SOURCE_COMMIT: `9d12df41`（本轮实际 HEAD；不是早前批准基线 `75a1cc98`）
SERVICE_PROBE: `GET /api/health` → HTTP 200（exit/status 0/200）
DATABASE_PROBE: self-owned SQLite file opened read-only after app shutdown; MySQL initialization exit 1
AUTH_PROBE: five synthetic accounts; login + `/api/auth/me` each HTTP 200
LOG_PROBE: five synthetic auth events in task-owned audit log; raw copy indexed, mode 0600
IDENTITIES: admin / guest / owner / participant / operator; synthetic only
RETENTION: 24 hours proposed; no verified expiry mechanism
CLEANUP: no expiry cleanup record; BLOCKED
DATASOURCE_LINKAGE: SQLite only, local replacement; required isolated MySQL linkage BLOCKED
RAW_INDEX: `evidence/T01/raw/health.har`, `api-docs.png`, `health-response.json`, `requests.log`; OCR BLOCKED

## 环境与归属

- 实际启动了项目 FastAPI 服务（本地代码 `backend/main.py`，Uvicorn，绑定 `127.0.0.1:18080`），使用任务自建路径 `.specs/web-delivery-acceptance/evidence/T01/local-runtime/`。不访问已有监听端口或既有实例。
- `SERVICE_PROBE`: `GET http://127.0.0.1:18080/api/health`，HTTP 200，退出/状态 0/200；输出摘要 `{"consistent":true,"issues":[]}`。运行批次 `T01-local-20261106-01`。
- 项目启动时通过 `DATABASE_URL` 指向本任务新建的 `agentflow.sqlite3`；登录会话及应用启动 schema 均落在该独立 SQLite 文件。只读 schema 核查仅针对本轮自建文件。**这证明本地替代服务与 SQLite 关联，但不满足 TASK 要求的隔离 MySQL。**
- 尝试用自带 MySQL 8.0.46 初始化任务目录：`mysqld --no-defaults --initialize-insecure --user=malizhi --datadir="$PWD/.specs/web-delivery-acceptance/evidence/T01/local-runtime/mysql/data-init" --basedir=/usr`，退出码 1；stderr 为 `Can't create directory ... (OS errno 13 - Permission denied)`，MySQL 报 data directory unusable。该限制未通过改系统配置绕过。MySQL 服务/schema 归属未建立，不能以 SQLite 冒充。
- 服务日志路径为本地运行目录 `server.log`；认证审计写入本地隔离 `audit.jsonl`。本轮五类账户登录与 `/api/auth/me` 均实际请求自建服务，HTTP 状态均为 200。账户记录只含项目生成的密码哈希；不记录口令、会话 Cookie 或其值。

## 身份与权限探针

`IDENTITIES:` 五个任务合成身份已创建并按项目认证代码登录；这些是应用角色/权限探针，不代表真实组织身份或项目授权：

| 身份 | 项目 role | 权限探针结果 |
|---|---|---|
| `t01_admin` | `admin` | 登录成功；管理员权限集由应用定义 |
| `t01_guest` | `user` | 登录成功；无自定义权限 |
| `t01_owner` | `user` | 登录成功；`project:read`, `project:write`；未创建项目，项目范围未验证 |
| `t01_participant` | `user` | 登录成功；`project:read` |
| `t01_operator` | `user` | 登录成功；`project:read`, `project:write`；危险权限未授予 |

每个身份的 `POST /api/auth/login` 和 `GET /api/auth/me` 均返回 200。账号、权限范围是合成配置，不读取已有账号/凭据/数据。应用访问自建数据库以签发会话；没有 MySQL 只读主体，也没有独立只读日志主体，因此对应最小权限探针未完成。

## 浏览器、原始件、留存

- `Chromium screenshot /docs`: 安装的 Chromium headless shell 实际打开本地服务并保存截图，命令退出码 0；页面显示未认证响应。无前端依赖安装，因此未启动 Vite UI，不能视作逐身份浏览器验收。
- `RAW_INDEX:` 受控目录 `evidence/T01/raw/`，当前索引：`health.har`（本地服务健康请求/响应元数据）、`health-response.json`（健康响应）、`requests.log`（仅本轮认证审计行）与 `api-docs.png`（Chromium 页面截图）。公开工件只引用文件名和探针摘要，不包含原始响应内容、口令、Cookie 或凭据。
- 原始目录为 owner-only `0700`，文件 `0600`；仅本轮用户拥有。敏感项扫描：HAR/响应/日志由校验器执行；图片已验证为 PNG，但当前环境缺少 `tesseract` OCR，截图中文字无法自动扫描，故证据校验阻塞。
- `RETENTION:` 暂定 24 小时，仅适用于本轮自建原始件；没有可验证的自动到期清理器。
- `CLEANUP:` 尚无到期清理记录。原始件留在隔离、owner-only 路径，不外发；需要负责人后续核验到期删除。本项未通过。
- `DATASOURCE_LINKAGE:` 本任务自建 SQLite 本地替代的启动配置与应用创建的 DB 文件关联可复核；TASK 要求 MySQL 的服务/schema 交叉关联缺失，状态 BLOCKED。

## 探针与命令结果

批次 `T01-local-20261106-01`。服务是由当前任务启动并在探针后关闭的本地实例；敏感响应字段未写入公开工件。

| 探针 | 命令/操作 | 结果 | 脱敏索引/差异 |
|---|---|---|---|
| 服务健康 | `GET http://127.0.0.1:18080/api/health` | HTTP 200 | `raw/health-response.json`; 本地 SQLite 替代 |
| 五类身份登录 | 各身份 `POST /api/auth/login`，`user_id` 与合成口令在进程内传递 | 5/5 HTTP 200 | 仅状态和身份名记入本表；凭据与 Cookie 不落原始件 |
| 身份回读 | 各身份 `GET /api/auth/me` | 5/5 HTTP 200 | 角色/权限摘要见上表；项目资源范围未验证 |
| 数据库 | 应用启动时初始化任务路径 SQLite schema；登录实际创建应用会话 | 应用链路可用；MySQL 未建立 | `local-runtime/agentflow.sqlite3`; MySQL 初始化退出 1 |
| 请求日志 | 项目认证审计写入隔离 `local-runtime/audit.jsonl` | 五个认证事件存在 | `raw/requests.log`; 不含认证材料 |
| 浏览器 | `chrome-headless-shell --headless --screenshot=... http://127.0.0.1:18080/docs` | 退出 0 | `raw/api-docs.png`; 画面为未认证响应，OCR 缺失 |
| MySQL 初始化 | 上文 `mysqld --no-defaults --initialize-insecure ...` | 退出 1 | 权限错误；系统服务/配置未触碰 |
| JSON 凭据回归探针 | 临时原始 JSON 含带引号的 `password` 字段，运行 `python3 scripts/acceptance/check_evidence.py --task T01` | checker 退出 1；断言检出 `json-scan-probe.json.auth.password: credential` | 诊断未包含哨兵值；临时文件已删除 |

## 完整 verify 记录

TASK 第 42 行完整命令：

```sh
python3 scripts/acceptance/check_evidence.py --task T01 && git check-ignore -q .specs/web-delivery-acceptance/evidence/T01/raw/probe.har && git check-ignore -q .specs/web-delivery-acceptance/evidence/T11/local-runtime/probe.log && git diff --check
```

退出码 **1**。校验器输出两项阻塞：`raw/api-docs.png: OCR-unavailable`、`01-env.md: live-evidence-not-passing`；因 `&&`，完整命令未执行后续子命令。单独运行两个忽略探针分别退出 **0**；单独 `git diff --check` 退出 **0**。因此本 task verify 仍失败，不能报通过。

## 阻塞结论

本地替代完成了项目服务、SQLite、本地认证和审计链路的有限探针，但仍缺隔离 MySQL、独立只读主体、项目 UI 的逐身份浏览器探针、可用 OCR 敏感扫描，以及可验证的期限清理记录。T01 **不通过**；W1/T02 保持锁定。未读取现存实例的凭据、他人数据或系统配置，未以旧批次抵扣。

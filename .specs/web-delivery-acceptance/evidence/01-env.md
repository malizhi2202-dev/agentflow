# T01 · W0 当前执行检出隔离环境

- 采集时间：2026-11-08（Asia/Shanghai）。

- 本轮状态：**PASS（W0 本地替代探针）**；执行 SHA：`9c2ff355b976b6855d50d6de644cad27f7d70339`；TASK 来源：`.specs/web-delivery-acceptance/TASK.md` 当前 HEAD，W0→W1a→T02 顺序不变。
- 批次：`T01-w0-9c2ff355-20261108-01`；执行 SHA：`9c2ff355b976b6855d50d6de644cad27f7d70339`。
- Python：`python3.14` 为 3.14.6；私有 venv `.specs/web-delivery-acceptance/.venv-t01` 使用 `python3.14 -m venv` 创建，随后以 venv 的 pip 执行 `pip install -r backend/requirements.txt`，退出 0。实装 FastAPI 0.162.2、SQLAlchemy 2.1.8、Uvicorn 0.54.0、PyMySQL 1.2.3；W0 不需要 Playwright。
- 授权来源：`test-environments/SKILL.md#2026-11-06-local-mysql`；登记内容 SHA-256：`ef75b1a2383cc7974c67dd6004a9d5300b84d7dc41b8d678ddbf7f3bd8ad21c6`。本轮仅使用登记的本机测试 MySQL `127.0.0.1:3307`，只创建本批自有 schema、合成 marker 和 schema 限定只读主体；未改共享账号/角色。远端仍 `NOT_VERIFIED`。
- 另一套 checkout 的服务端口探测为 13307/18307；未连接或复用。尝试在本 checkout 私有目录初始化独立 mysqld 时命令退出 1，stderr 摘要为 OS errno 13（数据目录创建权限拒绝）。失败记录保留于 `raw/private-mysqld-init-failure.txt`；后续使用登记的 3307 测试入口，在唯一新 schema 内完成实际 W0 探针。
- 隔离 MySQL：`127.0.0.1:3307`；schema：`wda_t01_m79_20261108a`。批次专属只读主体 `wda_t01_ro_m79_20261108a` 对 marker 的 SELECT 成功；CREATE TABLE 写探针被 MySQL 错误码 1142 拒绝。原件：`raw/mysql-read.txt`、`raw/mysql-write-denied.txt`。
- 当前 checkout API 由 `backend/` 下的 Python 3.14.6 私有 venv 启动，监听 `127.0.0.1:18308`；进程 cwd 与 Git HEAD 均核为当前 checkout / `9c2ff355b976b6855d50d6de644cad27f7d70339`。`GET /api/health` 返回 HTTP 200；响应 `consistent=false` 及 issues 原样保留。MySQL `PROCESSLIST` 与 socket/PID 关联已核；未读取进程环境。原件：`raw/service-health.txt`、`raw/service-response.json`、`raw/network.json`、`raw/network.har`、`raw/service-requests.log`、`raw/service-attribution.txt`。
- 本轮受限日志仅为本任务自建的 `local-runtime/audit.log`，文件 mode 0400；本用户读取成功、追加写入被拒，命令退出 0。登记项目 `./logs` 未探测，保持 `NOT_VERIFIED`。原件：`local-runtime/permission-check.txt`。
- 自动过期/保留时限未实测，保持 `NOT_VERIFIED`；本轮仅验证权限与本地探针记录完整性。
- 五类合成身份候选：guest/admin/owner/participant/operator，来自登记环境授权范围和本 change 的身份矩阵；仅核候选与创建范围，未在 W0 创建登录会话。W1a 仍锁定，需在 W0 精确 verify 退出 0 后再启动。
- 浏览器身份流与截图 OCR：`NOT_RUN`（属于 W1a 的浏览器会话采集；W0 仅执行服务健康、MySQL 权限与受限日志探针）。无截图生成；OCR 状态记录于 `raw/screenshot-ocr.txt`。Network/HAR 原件为 `raw/network.json`、`raw/network.har`；响应、服务请求日志及失败探针分别在 `raw/service-response.json`、`raw/service-requests.log`、`raw/private-mysqld-init-failure.txt`、`raw/probes.json`，均纳入逐件清单。
- 原件目录 mode 0700、文件 mode 0600；所有可扫描原件仅含合成数据，未发现凭据或个人数据。独立清单：`local-runtime/originals.manifest.json`，逐件绑定相对路径、字节数、SHA-256、批次、schema、端口、执行 SHA 与批准来源。
- `python3.14 scripts/acceptance/check_evidence.py --task T01 && git diff --check`：退出 0。
- W0 evidence checks: PASS；same-SHA service startup: PASS；W0 MySQL read probe: PASS；W0 MySQL write denial: PASS；W0 local log read-only probe: PASS。T01 done 的时限子项仍未验证，不据 checker 单独宣称 T01 全部 AC 完成。
- W1a locked：已尝试但被现有 `bootstrap_local_auth.py` 的旧 batch 前缀前置检查拒绝（退出 1，未写库）；详情见 `02-1-auth.md`。T02 pending；T03～T11 locked。登记远端与 `./logs` 为 `NOT_VERIFIED`。

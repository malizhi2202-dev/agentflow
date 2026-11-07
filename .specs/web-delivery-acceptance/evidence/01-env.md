# T01 · W0 隔离环境与权限实测

- **批次**：`T01-local-w0-20261107`
- **检查时间**：2026-11-07（Asia/Shanghai）
- **执行 checkout HEAD**：`101b126316142318fe45118680ec004729fc83e8`
- **结果**：本地 MySQL schema 与受限日志探针通过；同 SHA 服务启动失败，故 **W0 overall: BLOCKED**。**W1a locked: yes**。
- **W0 MySQL read probe: PASS**（同一只读主体的写入拒绝也通过）。
- **same-SHA service startup: BLOCKED**（Python 环境缺少 Uvicorn）。
- **登记环境**：测试环境登记表明确授权 `127.0.0.1:3307` 上的本机 MySQL 测试实例，仅可自建隔离 schema、写入/清理自有合成数据和运行 MySQL 验收探针；本次只使用新建 schema `wda_t01_20261107_1016f42e`。登记的远端 `192.168.36.129` 仍为 **NOT_VERIFIED**。
- **实例归属**：只读命令输出表明候选 3307 实例进程由当前用户 `malizhi` 启动，cwd `/var/tmp/agentflow-mysql/data`，cgroup 为 `agentflow-mysql.service`；登录后再次核对 `@@port=3307` 与该 datadir。系统 MySQL `3306` 未连接或探测。

## MySQL schema 与只读主体

本批仅新建自己的 schema、合成 marker 表及临时专用只读探针主体，不查看其他 schema，不改共享主体或权限。创建完成后使用该主体读取自有 marker，并尝试 INSERT；读权限实测成功，写权限由 MySQL 拒绝。探针结束删除临时主体和含其随机口令的临时客户端配置/SQL 文件；隔离 schema 与一行合成 marker 留给后续任务。

```text
$ mysql --no-defaults --protocol=TCP --connect-timeout=3 -h 127.0.0.1 -P 3307 -u root < .specs/web-delivery-acceptance/evidence/T01/raw/setup.sql
exit=0

$ mysql --defaults-extra-file=.specs/web-delivery-acceptance/evidence/T01/raw/readonly.cnf --database=wda_t01_20261107_1016f42e --batch --raw -e "SELECT CURRENT_USER(), DATABASE(), @@port; SELECT marker FROM probe_marker WHERE id=1;"
exit=0
CURRENT_USER()  DATABASE()  @@port
wda_t01_ro_20261107@127.0.0.1  wda_t01_20261107_1016f42e  3307
marker
synthetic

$ mysql --defaults-extra-file=.specs/web-delivery-acceptance/evidence/T01/raw/readonly.cnf --database=wda_t01_20261107_1016f42e --batch --raw -e "INSERT INTO probe_marker VALUES (2, 'write-must-fail');"
exit=1 (expected denial)
ERROR 1142 (42000) at line 1: INSERT command denied to user 'wda_t01_ro_20261107'@'localhost' for table 'probe_marker'

$ mysql --no-defaults --protocol=TCP --connect-timeout=3 -h 127.0.0.1 -P 3307 -u root -e "DROP USER 'wda_t01_ro_20261107'@'127.0.0.1';"
exit=0
```

原始输出索引：`raw/mysql-read.txt`、`raw/mysql-write-denied.txt`、`raw/mysql-instance.txt`、`raw/mysql-process-attribution.txt`。含临时随机口令的 setup/config 文件已在探针后删除，不纳入原件。

## 同 SHA 服务健康探针

```text
$ env DATABASE_URL='mysql+pymysql://root@127.0.0.1:3307/wda_t01_20261107_1016f42e' timeout 8s python3 -m uvicorn main:app --host 127.0.0.1 --port 18107 --log-level warning
exit=1
/usr/bin/python3: No module named uvicorn
failure_category=no module named uvicorn
监听确认：127.0.0.1:18107 未启动
```

原始输出：`raw/service-startup.txt`。该 checkout 的 Python 环境也缺少 FastAPI，浏览器二进制及 Python Playwright 不可用；未连接主 checkout 服务、未安装依赖、未调用认证接口。当前不能证明本任务 SHA 的健康响应、进程 cwd/SHA 与数据库连接关联，故此项 **BLOCKED**，不以其他进程的 HTTP 200 抵算。

## 日志权限、保留与后续身份边界

本任务在 `local-runtime` 自建合成日志，目录 `0700`、文件 `0600`。对本次日志临时设为 `0400` 后，执行 `test -r ... && ! test -w ...` 退出 0，证明可读且不可写；随后恢复 `0600` 以符合受限原件权限。该自建日志最迟保留至 **2026-11-21**，或 T11 结束清理时（以较早者为准）；仅保留脱敏索引至工件。原始输出索引：`local-runtime/audit.log`、`local-runtime/permission-check.txt`。`./logs` 登记入口未核，状态 **NOT_VERIFIED**。

测试环境登记表允许在获准隔离范围内创建 guest/admin/owner/participant/operator 五类合成身份；本任务只确认来源与范围，未创建或登录身份。真实 bootstrap/login、`/me` 和认证 OpenAPI 探针由 **T02-1** 执行；T02-1 和后续 T02 不得在本 W0 阻断状态下启动。

## ignore 与敏感扫描范围

`.gitignore` 已为 `T01/raw`、`T01/local-runtime`、`T02-1/raw`、`T02/raw`、`T02/local-runtime` 设置精确目录规则。`git check-ignore -v` 对各目录内嵌套探针均命中 `.gitignore`。当前只扫描并索引本任务实际生成的文本原件；未生成 HAR、截图、业务响应或浏览器请求日志，因此不宣称这些后续证据层已扫描或通过。临时口令文件已删除；原始件目录/文件权限均分别为 `0700`/`0600`，原件不会提交。

**门禁判定：W0 当前 BLOCKED；T01 校验器只核本阶段证据，不要求 T02-1 登录、OpenAPI 或 T02～T11 尚未产生的原件。登记环境缺口继续标 `NOT_VERIFIED`。**

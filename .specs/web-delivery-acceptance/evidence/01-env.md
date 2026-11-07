# T01 · W0 当前执行检出隔离环境

- 批次：`T01-local-w0-20261108-2f070cd2`；执行 SHA：`2f070cd2265ddeaea5c67e543e5d5d4163c8cc5f`。
- 隔离 MySQL：`127.0.0.1:3307`；schema：`wda_t01_m79_20261108_2f070cd`。
- 隔离 schema `wda_t01_m79_20261108_2f070cd`；MySQL 8.0.46。仅在本批新建 schema 中建立合成 marker 和专用主体，未查询或修改其他 schema。
- W0 MySQL read probe：PASS，`raw/mysql-read.txt`；数据库、端口、只读主体及 marker 已绑定。
- W0 MySQL write denial：PASS，`raw/mysql-write-denied.txt`；只读主体的合成 INSERT 被 MySQL 1142 拒绝。
- Same-SHA service startup: PASS，`raw/service-health.txt`、`raw/service-health.json`、`raw/service-attribution.txt`；SHA `2f070cd2265ddeaea5c67e543e5d5d4163c8cc5f` 服务于 `127.0.0.1:18079` 返回 HTTP 200，响应 `consistent=true`，PID/cwd/数据库会话归属已记录。启动日志在 `local-runtime/mysql-log/service-startup.log`；runtime watcher 使用仅含本任务空目录的 `raw/project`。
- W0 local log read-only probe：PASS，`local-runtime/audit.log`、`local-runtime/permission-check.txt`；0400 时可读且追加被拒，保留文件 0600，目录 0700；保留至 `2026-11-21` 或 T11 完成（较早者）。
- 私有证据：`raw/mysql-read.txt`、`raw/mysql-write-denied.txt`、`raw/service-health.txt`、`raw/service-health.json`、`raw/service-attribution.txt`、`local-runtime/audit.log`、`local-runtime/permission-check.txt`；独立逐件清单 `local-runtime/originals.manifest.json` 绑定来源授权、相对路径、字节数与 SHA-256。原件目录 0700、证据文件 0600，T01/T02-1/T02 raw 忽略规则已核。
- 五类合成身份候选来源为本地合成身份；W0 未执行登录或 OpenAPI，**W1a locked** 仅表示按依赖顺序等待本次 W0 verify 完成。登记远端 `192.168.36.129` 与项目 `./logs` 仍为 **NOT_VERIFIED**。

**W0 overall: PASS**；same-SHA service startup: PASS；W0 MySQL read probe: PASS；W0 MySQL write denial: PASS；W0 local log read-only probe: PASS。

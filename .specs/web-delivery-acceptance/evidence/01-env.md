# T01 · W0 当前执行检出隔离环境

- 批次：`T01-local-w0-20261108-b9ee07f6`；执行 SHA：`b9ee07f6562ef56f099b0f823073862df548df1a`。
- 隔离 MySQL：`127.0.0.1:3307`；schema：`wda_t01_m79_20261108_b9ee07f6`。
- 隔离 schema `wda_t01_m79_20261108_b9ee07f6`。实例版本 `8.0.46-0ubuntu0.22.04.4`、hostname `ubntu`；仅新建本轮 schema 和专用主体，未访问或修改其它 schema。
- W0 MySQL read probe：PASS，`T01/raw/mysql-read.txt`；专用只读主体读取本轮 schema synthetic marker 成功。
- W0 MySQL write denial：PASS，`T01/raw/mysql-write-denied.txt`；只读主体 INSERT 被 MySQL 1142 拒绝。
- Same-SHA service startup: PASS，`T01/raw/service-health.txt`、`T01/raw/service-attribution.txt`；SHA `b9ee07f6562ef56f099b0f823073862df548df1a` 服务于 `127.0.0.1:18079` 返回 HTTP 200；真实响应体、PID/cwd/数据库会话归属已记录。
- W0 local log read-only probe：PASS，`T01/local-runtime/audit.log`、`T01/local-runtime/permission-check.txt`；0400 时可读且追加被拒；文件恢复 0600、目录 0700，保留至 2026-11-21 或 T11 完成（较早者）。
- 私有证据：`T01/raw/mysql-read.txt`、`T01/raw/mysql-write-denied.txt`、`T01/raw/service-health.txt`、`T01/raw/service-attribution.txt`、`T01/local-runtime/audit.log`、`T01/local-runtime/permission-check.txt`；独立逐件清单 `T01/local-runtime/originals.manifest.json` 绑定来源授权、相对路径、字节数和 SHA-256。目录 0700、证据文件 0600；T01/T02-1/T02 raw ignore 规则已核。
- 本地替代环境：五类身份候选来源为本地合成；W0 未执行登录或 OpenAPI，**W1a locked**。登记远端及项目 `./logs` 仍为 **NOT_VERIFIED**。

**W0 overall: PASS**；same-SHA service startup: PASS；W0 MySQL read probe: PASS；W0 MySQL write denial: PASS；W0 local log read-only probe: PASS。

# T01 · W0 当前执行检出隔离环境

- 历史批次：`T01-local-w0-20261107`；历史执行 SHA：`e3bdb7a677ca78c6785b2cb68053112a9a860898`。历史结果不能代表当前检出。
- 本轮在授权本机 `127.0.0.1:3307` 建立隔离 schema `wda_t01_m79_e3bd`，只写入本任务 synthetic marker；MySQL 专用只读主体 `SELECT` 成功，`INSERT` 被 MySQL 1142 拒绝。登记远端 `192.168.36.129` 及项目 `./logs` 本轮未验证，均为 **NOT_VERIFIED**。
- 从当前 checkout 的 `backend/` 以 Python 3.14 虚拟环境启动隔离 API（端口 18079）；健康端点返回 HTTP 200。启动进程 cwd、当前 SHA、服务数据库连接归属记录在受限原件；进程已停止。服务账号权限限于本任务 schema。
- 五类身份候选来源：登记授权的本机合成身份类别 guest/admin/owner/participant/operator；本轮仅记录来源，不创建/登录身份（留给 T02-1）。
- 本任务受限日志读探针及权限结果见 `local-runtime/audit.log`、`local-runtime/permission-check.txt`；保留至 2026-11-21 或 T11 完成（较早者）。
- Python：3.14.0；安装命令 `.specs/web-delivery-acceptance/.venv-t01/bin/python -m pip install -r backend/requirements.txt`，退出码 0。依赖版本及 venv 私有路径记录在 `T01-SUMMARY.md`。
- 隔离原件（私有目录权限 0700，文件权限 0600）：`raw/mysql-read.txt`、`raw/mysql-write-denied.txt`、`raw/service-health.txt`、`raw/service-health.json`、`raw/service-startup.log`、`raw/service-attribution.txt`、`local-runtime/audit.log`、`local-runtime/permission-check.txt`。独立私有 manifest：`local-runtime/originals.manifest.json`，逐件记录相对路径、字节数和 SHA-256。
- 当前复核检出：`2e043e07d00de50e00b7af844628dde64a96aa3a`。本工作树缺少 T01 受限原件及独立 manifest；`127.0.0.1:3307` 的 MySQL 无凭据探测被拒绝，故未恢复或重采，未核权限/逐件 SHA-256/脱敏扫描。
- 当前逐项状态：W0 overall: PENDING；same-SHA service startup: PENDING；W0 MySQL read probe: PENDING；W0 MySQL write denial: PENDING；W0 local log read-only probe: PENDING。禁止将这些 pending 项写为 PASS；需在同一交付 SHA 完成重采、manifest 核对和 checker 退出 0 后再更新。
- 历史批次的 MySQL read probe、write denial、same-SHA service startup、local log read-only probe 曾记录 PASS；范围仅为本机隔离替代环境。登记环境仍 NOT_VERIFIED；`consistent=false` 未作为通过依据。当前 SHA 的 W0 复核未完成，W1a/T02-1 保持 pending。原执行轮 T02-1 命令通过记录不等同于同 SHA 干净检出验收通过。

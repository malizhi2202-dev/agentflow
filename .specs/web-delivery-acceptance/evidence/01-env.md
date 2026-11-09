# T01 · W0 当前 SHA 复验状态

- 本轮状态：**BLOCKED**；执行 HEAD：`4326e88a51b8cdbf1e71a576233a82369caa5913`。当前 SHA 没有可复用的 W0 原件、独立清单或批次索引；未生成新的 W0 批次。
- 已复核候选旧原件位于此前 MALI-79 工作树，清单绑定 SHA `29135200e5ad9587637c9973977d3b204f107781`，与本轮 HEAD 不同，不用于当前 SHA 通过或交接。当前 issue 指定的父任务工作树路径不存在。
- 运行环境：Python `3.14.6`；`.specs/web-delivery-acceptance/.venv-t01` 已按 `backend/requirements.txt` 安装依赖。`git check-ignore` 确认 T01 raw/local-runtime、T02-1 raw、T02 raw 运行路径受精确规则忽略。
- 固定端口探测：`ss -ltnp '( sport = :3307 )'` 显示 `127.0.0.1:3307` 已由现存 `mysqld` PID `989` 监听。该实例不属于本任务；未停止、连接写入或改动它。不能在固定端口建立本任务隔离 MySQL，因此未采集当前 SHA 的只读权限、服务健康/归属或本地日志探针。
- 精确 W0 checker：`.specs/web-delivery-acceptance/.venv-t01/bin/python scripts/acceptance/check_evidence.py --task T01` 退出 **12**，脱敏诊断为 T01 raw/local-runtime 目录缺失、manifest 缺失、当前批次/schema 索引缺失、W0 标记缺失及探针输出缺失。`git diff --check` 退出 **0**。W1a 未运行；T02 实时业务批次仍为 **0**，T02 pending，T03～T11 锁定。
- 登记远端及 `./logs`：**NOT_VERIFIED**。当前 SHA 的受限原件和清单未产生，故没有可验证的本轮 durable handoff。


## 2026-11-09 本轮只读连接预检

- 固定执行 HEAD：`2c55b3831e79b6a4b1d6df1a09da064f19c4248c`。本节仅记录本轮只读预检；没有创建 schema、读取已有 schema 清单或写数据库。
- 项目配置：`backend/database.py` 由 `DATABASE_URL` 环境变量覆盖默认 SQLite URL。本轮仅输出脱敏 URL 元数据：scheme=`postgres`、host=`localhost`、port=`5433`、database=`multica`、username=`multica`；口令值未输出。故当前继承的 datasource 不是批准的 MySQL `127.0.0.1:3307`。
- 固定端口监听：`ss -ltnp '( sport = :3307 )'` 显示 `127.0.0.1:3307` 由 `mysqld` PID `989` 监听；未停止或检查其进程文件。
- 只读 TCP 身份探针：`mysql --protocol=TCP -h 127.0.0.1 -P 3307 -Nse "SELECT CURRENT_USER(), USER(), COALESCE(DATABASE(), '<none>'), @@hostname, @@port"` → **退出 1**，脱敏错误：`ERROR 1045 (28000): Access denied for user 'malizhi'@'localhost' (using password: NO)`。无法确认连接主体或 schema 所有权。
- 只读 socket 身份探针：`mysql --protocol=SOCKET -uroot -Nse "SELECT CURRENT_USER(), USER(), COALESCE(DATABASE(), '<none>'), @@hostname, @@port"` → **退出 1**，脱敏错误：`ERROR 1045 (28000): Access denied for user 'root'@'localhost' (using password: NO)`。
- 因没有可验证的授权主体及 datasource，未尝试 schema 枚举/创建、项目服务启动或其它数据库写入；W0 未恢复，未产生原件、manifest 或 durable handoff。需要提供绑定至该测试实例的本任务连接主体/凭据注入方式，或由任务拆解修订 datasource/端口绑定后再继续。

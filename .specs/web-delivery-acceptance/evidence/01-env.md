# T01 环境与身份核验记录

- 状态：阻塞，未执行业务/API/浏览器探针。
- 日期：2026-11-05（工作区本地时间）。
- 代码基线：`347e9a01`；分支：`agent/agent/mali-6-1b5606ac2741-28faedd8f02b`。
- 适用边界：仅核验用户授权的非生产 `agentflow` 候选环境；不读取凭据，不访问其他 schema/业务，不写库。

## 只读核验

| 项目 | 命令/观察 | 结果 |
|---|---|---|
| 任务分支 | `git status --short --branch`、`git log -3 --oneline` | HEAD 为 `347e9a01`；既有未跟踪项仅 `.multica/`、`AGENTS.md`，未改动。 |
| MySQL 进程/监听 | `ps -eo pid=,comm=`、`ss -lntp` | `mysqld` PID 986 在 `127.0.0.1:3307` 监听；3306 也有监听，但无可归属进程信息，本任务不连接。 |
| 候选目录 | `stat /tmp/mysql /var/tmp/agentflow-mysql /var/tmp/agentflow-mysql/data` | `/tmp/mysql` 不存在；`/var/tmp/agentflow-mysql/data` 存在，属当前用户，权限 750。 |
| MySQL 实例/schema | `mysql --no-defaults --protocol=TCP -h 127.0.0.1 -P 3307 -u root --batch --skip-column-names --connect-timeout=3 -e "SELECT CONCAT('instance=',@@hostname,':',@@port,' datadir=',@@datadir,' version=',@@version); SELECT SCHEMA_NAME FROM INFORMATION_SCHEMA.SCHEMATA WHERE SCHEMA_NAME LIKE '%agentflow%' OR SCHEMA_NAME LIKE '%test%' ORDER BY SCHEMA_NAME;"` | 退出码 0；确认 MySQL 8.0.46、端口 3307、数据目录 `/var/tmp/agentflow-mysql/data/`，匹配 schema 仅 `agentflow`。只执行实例元信息和 schema 名称查询，未读业务表。 |
| 项目日志目录 | `if test -d .logs; then find .logs ...; else ...; fi` | `.logs` 不存在，未运行目录枚举，无法核验现有日志归属/权限或读取范围；创建目录不在 T01 `write_files` 中。 |
| 应用监听 | `ss -lntp` | Web/API 分别监听 `0.0.0.0:5173`、`0.0.0.0:8000`；本轮未调用。 |
| T01 校验器 | `test -e scripts/acceptance/check_evidence.py` | 不存在；`scripts/acceptance/` 目录也不存在。 |

## 阻塞与未执行项

用户确认 `192.168.36.129` 是其非线上环境，并授权在本业务范围创建合成账号；但当前候选实例与指示的 `/tmp` MySQL 不一致。仓库 `scripts/e2e/README.md` 描述的是私有 `/tmp/mysql-e2e/data` 实例和 `agentflow_e2e` schema；该路径/实例并未在本轮确认为正在运行的目标。当前活跃实例落在 `/var/tmp/agentflow-mysql/data`，只发现 `agentflow` schema，不能据此认定它是专用隔离验收库。应用端口绑定所有接口，网络隔离范围也未由本地元信息证明。

另外，`.logs` 当前不存在且不在 T01 写入清单中，无法按声明核验日志可见范围；五类合成身份的账号标识/角色映射及受限主体也尚未落入正式证据。故不在未确认的实例/schema 创建账号、不改库权限、不请求 API、不启动浏览器、不读取日志，不生成原始测试记录。

继续 T01 所需：指定并核实专用测试 MySQL 实例和 schema（优先确认文档中的 `/tmp/mysql-e2e` / `agentflow_e2e` 是否要创建并启动，或明确允许将现存 `agentflow` schema 作为隔离测试库）；并由任务 owner 将 `.logs/` 加入 T01 `write_files` 或提供已存在且可核验的业务日志目录。另需在证据中固定五类合成身份及角色映射。无需提供口令；本记录不请求或包含凭据。

## 证据与清理

- 本轮只产生此脱敏核验工件；没有保存命令原始日志、响应、截图、HAR 或数据库行快照。
- 未创建账号、测试数据或原始临时记录；清理结果：无对象需要删除。
- 健康/权限探针、身份登录、数据库业务记录前后态、请求日志及原始证据扫描均未运行，不能据此判定 T01 完成。

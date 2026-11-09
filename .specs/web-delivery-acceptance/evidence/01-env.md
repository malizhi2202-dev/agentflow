# T01 · W0 当前 SHA 复验状态

- 本轮状态：**BLOCKED**；执行 HEAD：`4326e88a51b8cdbf1e71a576233a82369caa5913`。当前 SHA 没有可复用的 W0 原件、独立清单或批次索引；未生成新的 W0 批次。
- 已复核候选旧原件位于此前 MALI-79 工作树，清单绑定 SHA `29135200e5ad9587637c9973977d3b204f107781`，与本轮 HEAD 不同，不用于当前 SHA 通过或交接。当前 issue 指定的父任务工作树路径不存在。
- 运行环境：Python `3.14.6`；`.specs/web-delivery-acceptance/.venv-t01` 已按 `backend/requirements.txt` 安装依赖。`git check-ignore` 确认 T01 raw/local-runtime、T02-1 raw、T02 raw 运行路径受精确规则忽略。
- 固定端口探测：`ss -ltnp '( sport = :3307 )'` 显示 `127.0.0.1:3307` 已由现存 `mysqld` PID `989` 监听。该实例不属于本任务；未停止、连接写入或改动它。不能在固定端口建立本任务隔离 MySQL，因此未采集当前 SHA 的只读权限、服务健康/归属或本地日志探针。
- 精确 W0 checker：`.specs/web-delivery-acceptance/.venv-t01/bin/python scripts/acceptance/check_evidence.py --task T01` 退出 **12**，脱敏诊断为 T01 raw/local-runtime 目录缺失、manifest 缺失、当前批次/schema 索引缺失、W0 标记缺失及探针输出缺失。`git diff --check` 退出 **0**。W1a 未运行；T02 实时业务批次仍为 **0**，T02 pending，T03～T11 锁定。
- 登记远端及 `./logs`：**NOT_VERIFIED**。当前 SHA 的受限原件和清单未产生，故没有可验证的本轮 durable handoff。
# MALI-99 续跑复核（2026-11-09；HEAD `2c55b3831e79b6a4b1d6df1a09da064f19c4248c`）

- 当前 worktree 不含 `.venv-t01`（缺失检查退出 0）；系统 Python 为 3.14.0，低于 TASK 指定 3.14.6，仅用于诊断，不作为验收环境。T01 raw、local-runtime 和独立 manifest 均缺失；此前不同 SHA 原件不可复用。
- `ss -ltnp '( sport = :3307 )'`：PID 989 的既有 mysqld 监听固定端口。只读 TCP / socket 身份探针分别因未配置本任务凭据而退出 1（malizhi@localhost / root@localhost Access denied）；未停止、改配或写入服务，也未访问或创建 schema。连接主体和 schema 归属未验证。
- `python3.14 scripts/acceptance/check_evidence.py --task T01`（Python 3.14.0）退出 13：受限目录、manifest、当前批次/MySQL 绑定、W0 标记与探针原件缺失。`git diff --check` 退出 0。W0 **BLOCKED**；未采原件，故无 durable handoff。T02 批次 0，T02 pending，T03～T11 锁定。
- 私有路径忽略规则已核：`git check-ignore -v` 分别命中 `.gitignore:26`（T01/raw）、`:27`（T01/local-runtime）、`:29`（T02-1/raw），退出 0。

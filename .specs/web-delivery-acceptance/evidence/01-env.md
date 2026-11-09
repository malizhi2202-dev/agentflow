# T01 · W0 当前 SHA 复验状态

- 本轮状态：**BLOCKED**；执行 HEAD：`2c55b3831e79b6a4b1d6df1a09da064f19c4248c`。未找到与该 SHA 绑定的 W0 原件、独立清单或批次索引，未生成新的 W0 批次。
- 续跑工作树 `/home/malizhi/multica_workspaces/malizhi-ws-cc3bdf9ad6bd/mali-99-73c836bb3370/worktree` 的 HEAD 与本轮相同，tracked 状态干净；其 `evidence/` 下只有公开索引，没有 `T01/raw`、`T01/local-runtime` 私有原件或 manifest。此候选因此无法复用。更早记录的清单绑定 `29135200e5ad9587637c9973977d3b204f107781`，SHA 不同，也不抵扣本轮验收。
- 运行环境：本轮新建 `.specs/web-delivery-acceptance/.venv-t01`，Python `3.14.6`，并从 `backend/requirements.txt` 安装依赖。`git check-ignore -v --no-index` 核实 venv、T01 raw/local-runtime 和 T01 manifest 均由项目规则忽略；私有原件及 manifest 当前不存在。
- 固定端口探测：`ss -ltnp '( sport = :3307 )'` 显示 `127.0.0.1:3307` 由现存 `mysqld` PID `989` 监听。实例不属于本任务；未连接写入、停止或改动该进程/实例。未能建立获授权的隔离 MySQL，故未采当前 SHA 的权限、服务归属或日志探针。
- 精确 W0 checker：`.specs/web-delivery-acceptance/.venv-t01/bin/python scripts/acceptance/check_evidence.py --task T01` 退出 **13**；脱敏诊断包含 T01 raw/local-runtime 缺失、独立 manifest 无效/缺失、当前批次与本地 MySQL 绑定缺失、W0 标记缺失及必需探针输出缺失。`git diff --check` 退出 **0**。W1a 未运行；T02 实时业务批次仍为 **0**，T02 pending，T03～T11 锁定。
- 登记远端及 `./logs`：**NOT_VERIFIED**。当前 SHA 的受限原件和清单未产生，因此无可验证的 durable handoff；不能报告 W0/T01 通过。

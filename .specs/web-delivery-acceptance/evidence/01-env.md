# T01 · 当前执行检出隔离环境

- 状态：**BLOCKED**；固定工作树分支 `agent/agent/mali-79`；最终执行 HEAD `77b9e5597ee5edf363315808d4e11b61e83db275`，已包含任务源修订 `77b9e559`。
- 已建立忽略目录内 Python `3.14.6` 虚拟环境并安装 `backend/requirements.txt`；依赖安装退出 0。
- 固定工作树下的 `evidence/T01/raw`、`evidence/T01/local-runtime`、`evidence/T02-1/raw`、`evidence/T02/raw` 与受控清单均缺失。另一工作树 handoff manifest 所列原件绑定旧服务 SHA `1e8ab671ef148ee2cc24c580143f2691df03e4a8`，且 manifest 明确判定不可复用；未复制。
- 本轮 T01 精确检查：`.specs/web-delivery-acceptance/.venv-t01/bin/python scripts/acceptance/check_evidence.py --task T01`，退出 **12**；报告 T01 raw/local-runtime、独立 manifest、当前批次/本机 MySQL绑定、W0 原件与探针输出缺失。
- 本轮 W1a 前置检查：`.specs/web-delivery-acceptance/.venv-t01/bin/python scripts/acceptance/bootstrap_local_auth.py --verify`，退出 **1**；因 T01 当前批次索引和清单不存在，在数据库写入前拒绝。
- 127.0.0.1:3307 只读版本探针返回 MySQL `8.0.46-0ubuntu0.22.04.4`；当前数据库为 `NULL`。未创建 schema、账号或数据。主 checkout 的 5173/8000 和其它 checkout 的 13307/18307 服务未复用。
- 登记远端、`./logs` 与证据保留期限仍为 **NOT_VERIFIED**；W1a 与 T02 实时批次未运行，T02 保持 pending，T03～T11 锁定。

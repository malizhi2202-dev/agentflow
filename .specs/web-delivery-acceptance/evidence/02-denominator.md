# T02 实时分母与唯一归属复核

## 执行边界

- 任务基线：`af68b85e516e9cd4b0e6b244e1af6e202f294670`（分支 `agent/agent/mali-46-t02-af68-rerun`）；该提交包含 T01 `4745ef14` 与任务源 `bfca1042`，两个 `git merge-base --is-ancestor` 检查均退出 0。
- 本轮按要求从该基线建立隔离分支。基线上的 `evidence/T01/raw`、`evidence/T02/raw` 与 `scripts/acceptance/test_check_evidence.py` 均不存在；T01 旧 SQLite 浏览器记录不作为本轮 MySQL 分母证据。
- LESSONS 已查阅：L-001（使用独立分支，且未用 `git add -A`）；L-002（不依赖碰巧存在的已迁移库，本轮不以共享服务替代独立任务环境）；L-009（端口已有进程，未启动或重启它们）；L-014（MySQL 是本任务要求的方言，本轮未用 SQLite 结果抵扣）。

## 本地替代环境检查

| 检查 | 命令 / 实际结果 | 结论 |
|---|---|---|
| API / 页面端口 | Python socket 探测 `127.0.0.1:8000`、`:5173` 均连接成功；`/proc` cwd 分别指向 `/home/malizhi/ai/agentflow/backend` 与 `/home/malizhi/ai/agentflow/frontend`，不属于本轮基线 checkout。 | 不用该服务代表 T02 的目标源码。 |
| OpenAPI | `GET http://127.0.0.1:8000/api/openapi.json` 返回 HTTP 401。 | 无可核的运行时方法+路径清单。 |
| 健康探针 | 同一服务 `GET /api/health` 返回 HTTP 200，但服务源码工作目录与任务 checkout 不同。 | 仅记录环境现象，不计 T02 通过。 |
| MySQL | `mysql --protocol=tcp --connect-timeout=3 -h127.0.0.1 -P3307 -u root agentflow_t01_local -Nse 'SELECT DATABASE(), CURRENT_USER()'` 输出 `agentflow_t01_local root@localhost`，退出码 0。 | 登记的本地隔离 schema 可达；本轮未查询或修改任何数据。 |
| Python / FastAPI | `python3 --version` 输出 Python 3.14.0；`python3.10 -c 'import fastapi,sqlalchemy,aiomysql,pymysql,uvicorn,httpx,playwright'` 报 `ModuleNotFoundError`（首个缺项 FastAPI）。 | 任务 checkout 无可用应用依赖与浏览器自动化模块。 |
| 依赖安装 | `.venv/bin/python -m pip install -r backend/requirements.txt`；以及经升级权限重试的同一命令。两次均因 DNS `Temporary failure in name resolution` 无法访问包索引，未安装完成。 | 无法在本轮启动目标 checkout 的 API / 浏览器。 |

## 精确 verify 结果

在基线 `af68b85e516e9cd4b0e6b244e1af6e202f294670` 执行：

1. `python3 -m unittest discover -s scripts/acceptance -p 'test_check_evidence.py'`：退出码 5，输出 `Ran 0 tests`；基线缺少该测试文件，故此结果不构成测试通过。
2. `python3 scripts/acceptance/check_evidence.py --task T02`：退出码 1；T01 raw 目录、Network/HAR、截图、响应、请求日志均缺失，且 `t01_authoritative_environment_prerequisite_unverified`；随后报告 `T02 evidence check blocked: 1 prerequisite(s) failed`。没有输出证据值。
3. `git diff --check`：退出码 0。
4. 任务要求的复合 verify 在第 1 项退出 5 后短路，整体退出码 5；第 2 项另行执行并退出 1，第 3 项另行执行并退出 0。不得将 T02 记为通过。

## 分母与 owner 状态

- 实时 OpenAPI、五类身份下真实浏览器页面/控件、运行批次及逐行输出未能从目标基线启动，故本轮没有重算 I/B/C，也没有冻结 owner、用例文件或资源分区。
- `REQUIREMENT.md` 附录 A/B/C 保持原样；未把旧快照或其他 checkout 的分母抄作实时结果。
- 登记远端环境仍为 `NOT_VERIFIED`。本地 MySQL schema 的可达性仅是环境探针，不代表 API、页面或身份验收通过。

## 阻塞与下一步

缺口：目标 checkout 的 Python / FastAPI / Playwright 依赖未安装，包索引 DNS 不可用；T01 受控 raw 不在该 checkout，T01 前置校验因此阻断 T02。需要在该 checkout 可用的依赖来源恢复后，按 T01/T02 要求重新生成受控 MySQL 原始证据，再逐批重取接口与页面分母。上述依赖和 T01 证据补齐前，AC-1/4/8 状态为 BLOCKED，I/B/C 不得计通过。

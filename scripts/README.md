# 脚本入口

生产代码在 `backend/` 和 `frontend/src/`。本目录保留 CLI、执行器、运维与验收工具；脚本按以下入口查找。

| 用途 | 入口 |
| --- | --- |
| 平台 CLI | [agentflow_cli.py](agentflow_cli.py) |
| 启动局域网开发服务 | [serve_lan.sh](serve_lan.sh) |
| 安装用户级 systemd 服务 | [systemd_user_install.sh](systemd_user_install.sh) |
| CI 检查 | [ci.sh](ci.sh) |
| 隔离 MySQL 后端测试 | [run_backend_mysql_tests.py](run_backend_mysql_tests.py) |
| 外部运行时发现 | [runtime-daemon.py](runtime-daemon.py) |
| 任务执行器 | [runtime_executor.py](runtime_executor.py) |
| 执行器工作目录、MCP、技能 | `runtime_workspace.py`、`runtime_mcp_bridge.py`、`runtime_local_skills.py` |
| 迁移已有 Multica 数据 | [import_multica.py](import_multica.py) |
| 验收证据工具及其测试 | [acceptance/](acceptance/) |
| 真实环境/浏览器端到端验收 | [e2e/README.md](e2e/README.md) |
| 历史手工域测试 | [manual/legacy/](manual/legacy/) |

`check_mutica_*` 和 `build_mutica_*` 是现有功能对齐台账的维护工具，不能用其结果代替真实功能验收。`check-ui-copy.mjs`、`proto_parity_check.py`、`gen_proto_nav.py` 分别维护界面文案和原型相关检查。

## 测试入口

从仓库根目录运行；数据库连接通过环境变量提供：

```bash
python scripts/run_backend_mysql_tests.py -m unittest tests.test_group_action_tools -v
npm --prefix frontend test
npm --prefix frontend run typecheck
```

MySQL runner 创建并清理随机隔离测试库，要求 `AGENTFLOW_TEST_DATABASE_URL` 具备建库权限。手工测试和真实端到端脚本应按各自文档准备隔离环境，不能直接拿线上业务数据作夹具。

数据库初始化已由后端启动流程完成，不再维护独立的一次性 `_init_db.py`。根目录旧的 `_test_models.py`、`_verify_*.py` 和后端 `test_import.py` 已移除；正式后端测试集中在 `backend/tests/`。

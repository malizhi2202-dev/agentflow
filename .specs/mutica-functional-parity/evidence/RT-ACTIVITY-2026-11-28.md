# RT-ACTIVITY-01：真实 PAT、CLI、API 联验

2026-11-28，固定 Mutica SHA `757732a205239357e8893ffbf20b8cb465bc1a83`。Mutica `GetRuntimeTaskHourlyActivity` 按单 runtime 的非空 `started_at` 与 viewer timezone 分组，返回稀疏小时数组；CLI `runtime activity` 展示 table 或 JSON。AgentFlow 实现路径为 migration 168 的 `WorkItemRun.runtime_registry_id`、远程领取时记录 runtime、`GET /api/runtimes/{id}/activity` 及 `scripts/agentflow_cli.py`。

## 本轮验证

使用 disposable MySQL、真实 FastAPI HTTP 服务和 subprocess CLI；普通成员 Alice 通过登录 API 签发显式空 scope 的“仅身份”PAT，而非测试桩令牌。测试用户修改时区为 `Asia/Shanghai`，一条 UTC 00:30 的已开始运行在 table/JSON 均显示为 08 时，计数 1。另一用户的 private runtime 请求返回 404；撤销 PAT 后同 CLI 请求返回 401，错误输出不包含令牌。服务端和 CLI 都在测试结束后关闭。

```bash
AGENTFLOW_TEST_DATABASE_URL='mysql+pymysql://root@127.0.0.1:3307/mysql' \
  python scripts/run_backend_mysql_tests.py -m unittest \
  tests.test_runtime_registry.TestRoutes.test_activity_cli_with_real_pat_over_http \
  tests.test_runtime_registry.TestRoutes.test_activity_counts_only_exact_runtime_starts_in_viewer_timezone \
  tests.test_agentflow_cli -q
```

原联验初次运行暴露 `member` 没有默认 `project:read`，当时用 admin 夹具临时完成链路验证。随后 AgentFlow 增加显式空 scope 的仅身份 PAT，成员无全局授权仍可使用自己的资源；当前真实联验已改为成员。合并 `TestPat`、活动 API 与 CLI 测试结果：`Ran 16 tests ... OK`。这不授予任何全局权限。

## 未封口

RT-ACTIVITY-01 保持 `partial`：T19 同一交付版本的完整回归和部署健康检查尚未运行。此项直接使用现有 PAT；Mutica 浏览器授权→短期会话交接→CLI 创建 PAT 的流程归 `AUTH-CLI-01`，不能以本联验替代。PAT 吊销/过期/续期归 `USER-02`，daemon 使用归 `DMN-*`。T09 全量入口与行为清单也未封口，不据此计算整体百分比。

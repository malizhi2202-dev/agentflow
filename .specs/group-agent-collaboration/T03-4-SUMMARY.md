# T03-4 Redis 群缓存与事件唤醒

2026-11-30。完成可选 Redis 最近消息页、逐人未读缓存及 Pub/Sub SSE 唤醒。隔离环境测试结果见下文。后续已为本机 systemd 部署安装项目专用 Redis，使用权限 0700 的 Unix socket、64 MiB 键容量和 allkeys-lru、512 最大客户端及 8 MiB Pub/Sub 单客户端硬缓冲上限；systemd MemoryMax 为 192 MiB。`agentflow.env` 增加 `REDIS_URL`。正式后端重启后健康接口 200、迁移至206，进程环境与配置值一致；项目 `group_cache` 在正式 Redis 上读写回环 1 hit/1 write/0 error，socket PING 通过。正式库尚无群，所以未制造生产群消息；群消息 HTTP/SSE 正确性仍以随机隔离库的真实 Redis 验收为证。独立复核发现 target 停止不会传播和仅 Redis maxmemory 无法限制进程，已给所有 AgentFlow unit 增加 PartOf、给 Redis 增加进程上限，并以 systemd ConsistsOf/MemoryMax 和 CONFIG GET 复核。

复用 redis-py 及 MySQL 持久事件，新增 `services/group_cache.py`；客户端通过 LRU 复用连接池。每次读仍先核验当前工作区/群成员、成员代次、MySQL 事件水位及个人已读游标。键包含数据库目标摘要、工作区、群、用户与成员代次、水位、读游标和分页参数/格式版本；不同 MySQL unix_socket 不会共用正文键，凭据不出现在键中。值上限 256 KiB，TTL 为 1–60 秒；Redis 总容量由部署 maxmemory/淘汰策略限制，README 已说明。

消息/已读提交后才发布通知。旧水位回填不能覆盖新水位键；清空、损坏值、停服、发布失败均回源 MySQL。Pub/Sub 仅唤醒，订阅窗口丢通知仍由有界等待后的 MySQL 查询补发；持久 ChatEvent 才是恢复来源。消息编辑/删除/影响呈现的媒体状态后续写入必须持群行锁并同事务写事件，不能绕过水位合同。撤权后即使物理旧键仍在，也不可读。

## 真实验证

Python 为 `/home/malizhi/ai/agentflow-data/venv/bin/python`。连接从受控环境读取后传给 `AGENTFLOW_TEST_DATABASE_URL`；runner 创建并删除随机 `af_test_*` MySQL。Redis 为真实 6.0.16，redis-py 8.1.0；测试使用独立临时 Unix socket、禁 TCP/持久化、16 MiB allkeys-lru，不触碰既有 Redis。下列命令中的 python 均指上述解释器。

初始 RED：8 项，4 failures/3 missing module errors（47.458s）。随后正确性组合：

```text
python scripts/run_backend_mysql_tests.py -m unittest tests.test_group_redis_cache tests.test_group_messages_api tests.test_group_events -v
Ran 36 tests in 143.059s
OK (exit 0)
```

覆盖冷热一致、逐人状态、撤权、真实停服降级、损坏缓存、发布失败、异步旧水位回填竞态、SQL 查空到订阅之间丢通知的恢复及既有消息/SSE 合同。

独立审阅发现数据库 socket 未纳入命名空间；先新增用例 RED（1 failure），修复后只定向复验新键及真实缓存/PubSub：

```text
python scripts/run_backend_mysql_tests.py -m unittest tests.test_group_redis_cache.GroupCacheNamespaceTests tests.test_group_redis_cache.GroupRedisCacheTests.test_hot_cache_avoids_message_sql_and_matches_cold_page tests.test_group_redis_cache.GroupRedisCacheTests.test_real_pubsub_wakes_without_becoming_message_store -v
Ran 3 tests in 20.430s
OK (exit 0)
```

## 性能实测与限制

最近 50 条、每条 910 字，单客户端相同读取请求。冷模式逐次清缓存，热模式读固定已缓存页，故障模式真实停止 Redis；故障所有请求仍成功。

```text
python scripts/run_backend_mysql_tests.py -m unittest tests.test_group_redis_cache.GroupRedisCacheTests.test_measure_cold_hot_and_failure_p95_hit_rate_and_sql_count -v
Ran 1 test in 19.496s
OK (exit 0)
```

| 模式（各 20 次） | 中位数 ms | P95 ms | hit/miss/error | 消息+提及 SELECT | 总 SELECT |
|---|---:|---:|---|---:|---:|
| 冷 | 23.438 | 32.431 | 0/20/0 | 40 | 280 |
| 热 | 17.405 | 42.285 | 20/0/0 | 0 | 240 |
| 停服 | 80.820 | 111.746 | 0/0/40 | 40 | 280 |

error 包括查询与回填失败，非 HTTP 失败。随后按审阅要求仅再做一次预热 100 次对照，每模式预热 5 次，固定同规格消息页：

```text
python scripts/run_backend_mysql_tests.py -m unittest tests.test_group_redis_cache.GroupRedisCacheTests.test_measure_prewarmed_100_read_cold_hot -v
Ran 1 test in 31.043s
OK (exit 0)
```

| 模式（各 100 次） | 中位数 ms | P95 ms | hit/miss/error | 消息+提及 SELECT | 总 SELECT |
|---|---:|---:|---|---:|---:|
| 冷 | 24.708 | 127.924 | 0/100/0 | 200 | 1400 |
| 热 | 63.784 | 96.863 | 100/0/0 | 0 | 1200 |

已证明热页命中率 100%，正文/提及 SQL 从每次 2 条降到 0，总 SELECT 从 14 降到 12。不同样本的延迟方向不一致；预热样本 P95 下降但中位数显著上升，因此不声称稳定加速。源码已确认不是每读新建 Redis 客户端；没有 profile 证据可把波动归因于锁/调度/网络。此为共享机器单客户端 TestClient 测量，不是生产 SLO。

后续补做了 100 条真实 Uvicorn SSE 并发压测（`scripts/e2e/group_sse_load.py`，随机 MySQL schema + 独立 Redis + 单 worker）。初始实现每条流在工作线程等待临时 Redis 订阅，100 条均收到事件但 P95 约 2.5 秒。改为每条流持久异步订阅，同时把当前成员核验与下一条持久事件读取合为一次短数据库事务；没有移除 SQL 权限复核。订阅连接超时在 100 条同时建立时由 150ms 调整为 2s。最终全 100 条 Redis 订阅就绪、100/100 收到同一消息，P50 889ms、P95 1425ms、最大 1570ms；隔离 schema 和子服务均已清理。`tests.test_group_events` 10/10 在变更后通过。不同轮次的 P95 仍在约 1.3–1.8 秒波动，不能据此宣称稳定提速或部署 SLO 达标。

后续 TEST/UAT 仍需在目标真实群负载下测同部署容量；不能降低 SQL 鉴权或水位核验换速度。本片关闭隔离环境缓存正确性、100 条订阅功能与目标部署连接配置合同，不代表全群产品已验收。

独立静态复审指出不同 MySQL Unix socket 共用 Redis 时的键碰撞并推动 RED→GREEN 修复；最终缓存权限/水位顺序、故障回源、Pub/Sub 兜底和有界资源审阅无新阻断。主代理结合 36 项真实 Redis/MySQL 组合与 3 项命名空间定向通过，确认本片隔离环境正确性门禁；运行部署启用和性能验收仍待后续。

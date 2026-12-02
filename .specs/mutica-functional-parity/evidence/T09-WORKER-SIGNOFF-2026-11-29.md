# T09 后台入口与 worker 语义核对：WeCom outbound / Redis realtime relay（2026-11-29）

## 范围与结论

只核对固定 Mutica SHA `757732a205239357e8893ffbf20b8cb465bc1a83` 中新补入的两个启动组：WeCom relay outbound（`CHAN-01`）与 Redis realtime relay（`RTIME-01`），以及 AgentFlow 当前的对应能力。这里不重复通用入口索引，也没有运行测试；测试证据分为“测试源码覆盖”与“已有记录的运行结果”。

| 项目 | Mutica 行为判断 | AgentFlow 对应判断 | T09 处理 |
|---|---|---|---|
| `CHAN-01` WeCom outbound relay | Mutica 自托管能力的一部分；只有 Redis relay 的 sharded/dual 模式才启用跨副本转发。具备 Redis 持久 claim、重放去重、lease handoff 重试、按安装顺序投递及有界关闭 drain。 | 已有持久 channel outbound ledger/worker，覆盖已支持渠道的 queued delivery、并发 claim 与未知结果 fail-closed；但 adapter 实际只支持 Feishu/Lark、Slack、Telegram、DingTalk，`wecom` 没有 outbound adapter。是**产品能力缺失**，不是“尚未测到 WeCom”或“Redis 没配置”。 | 将 WeCom 明确列为 `CHAN-01` 的 AgentFlow 缺失子能力，并保留安装/绑定、入站、外发、撤权和媒体验收条件。它不能被已有 Slack delivery 测试改判为 aligned。此结论可进入清单，不要求 T09 等实现后才封口。 |
| `RTIME-01` Redis relay | Relay 是可配置的多副本事件传输。`REDIS_URL` 未配置时 Mutica 明确退回单进程内存 hub；不是单实例下必需的产品 worker。sharded 模式对 Redis stream 有界回放与 retention，发布/读取失败有日志及重读路径。 | 未找到 AgentFlow 通用 WebSocket 路由或 Redis relay；已有按会话授权的 replayable chat SSE、带 cursor/resync 的 `/api/watch`，以及任务/运行事件 HTTP/SSE。当前对照是逐业务事件流，不是共享 WS 协议等价实现。 | 按冻结的 self-host 单实例部署剖面，将 Redis 多副本 fanout 记为**部署架构有意差异**；不把它误记成 `RTIME-01` 功能已经等价。`RTIME-01` 本身在候选表是 cross-reference，不额外增加 80 叶项；事件行为仍由对应 CHAT/ISS/INB/TEAM 叶项验收。 |

## Mutica：启动、配置、队列、幂等、replay、重试、关闭

### WeCom outbound (`CHAN-01`)

- **启动/配置**：`server/cmd/server/main.go:497–556` 只在 `REDIS_URL` 有效时建立 relay；模式默认 `sharded`，可设 `REALTIME_RELAY_MODE=legacy|dual|sharded`（`main.go:113–132`）。`legacy` 不设置 WeCom relay；`dual` 与 `sharded` 将 WeCom deliverer 注册到 sharded relay。配置包含 `REALTIME_RELAY_REPLAY_GRACE`，默认配置由 `ShardedStreamRelayConfig` 给出；WeCom claim 使用专用 Redis client。未配置 Redis 时使用本地 hub（`main.go:576`），无跨副本 WeCom relay。
- **队列/顺序**：`server/internal/integrations/wecom/relay_outbound.go:43–53, 452–481, 510–523, 616–676, 801–825`：固定 shard 数的有界 worker queue，按 installation hash；同一 installation 的回复按到达顺序处理，失败重投留在队首，队列满则 shed 而不阻塞共享 shard reader。dispatcher 默认 8 shards、每 shard depth 256，见 `relay_outbound.go:205–214`。
- **幂等/重放**：relay reader 的 startup cursor 是 `now-ReplayGrace`（`server/internal/realtime/sharded_stream_relay.go:310–335`），因此重启会重读窗口内事件。`RelayOutbound` 用 event ID 建 Redis claim，TTL 为 `max(1h, 2×ReplayGrace)`（`relay_outbound.go:115–130, 832–875`）；Redis Lua claim/release/settle/resolve 均 token-fenced（`dedupe_redis.go:77–131, 141–182`）。process-local seen set 仅是快速门，不是持久幂等依据。持 socket 检查在 claim 前，避免无 socket 副本抢占 claim。
- **重试/失败**：lease move 或可证明未写出的发送会按从 `CHANNEL_WS_LEASE_POLL_INTERVAL` 派生的有界 backoff re-offer；队首保持顺序（`relay_outbound.go:188–203, 244–273, 631–699, 832–941`）。ack timeout 不按“肯定未发送”重试；dedupe 不可用时不降级成 at-least-once。Redis XREAD 错误有一秒退避后继续，见 `server/internal/realtime/sharded_stream_relay.go:443–474`。
- **关闭**：`main.go:455–479` 的 `stopRelay` 先停 relay reader、cancel context、join relay，再 join WeCom dispatcher，之后才关闭其 Redis clients；注释和 shutdown wiring 要求在 channel supervisor 拆连接前 drain。dispatcher 的整体 drain budget 默认 10 秒且有界；仅仍拥有 live socket 的连接会发送，超时/无法发送留给 replay/claim 生命周期，见 `relay_outbound.go:175–181, 725–770` 与 `server/cmd/server/main.go:925–934`。
- **固定 SHA 测试源码**：`server/internal/integrations/wecom/outbound_two_replica_db_test.go` 含 `TestTwoReplicas_RelayCarriesTheReplyToTheLeaseHolder`、`TestRelay_StartupReplayDoesNotResend`、`TestRelay_LeaseMoveDoesNotDoubleSend`、`TestRelay_DedupeOutageWithholdsRatherThanDuplicates`、`TestRelay_LeaseMoveMidFlightIsRescuedByRetry`、`TestDrainDeliversOnlyWhileSocketsLive`；同文件也覆盖不阻塞 shard reader 和 bounded queue shed。`server/internal/realtime/sharded_stream_relay_test.go::TestShardedStreamRelayReadShardOnceReplaysRetainedMessages` 覆盖 bounded startup cursor 和回放投递；`server/cmd/server/main_test.go` 覆盖 relay mode/retention 配置。此审查没有执行这些 Go tests，不能将测试源码存在写成此次运行通过。

### Redis realtime relay (`RTIME-01`)

- **启动/配置**：`server/cmd/server/main.go:95–110, 113–132, 497–557`：Redis URL 有效才初始化；默认 sharded，可显式 legacy/dual；cluster mode 只允许 sharded。所有 deliverer（daemon、WeCom）在 `relay.Start` 前注册，以免错过 startup replay。部署 knob 包括 shard 数、stream max length、read count/block、replay grace、trim horizon、stream TTL 与 refresh/maintenance interval。
- **消费/幂等/replay**：sharded relay 每 shard 一个 XREAD loop、分 scope 固定 shard；启动从 replay window 起读，读到的 Redis entry 按 ID 前进；hub fanout 注入 event ID 供客户端/业务消费者 dedupe，见 `server/internal/realtime/sharded_stream_relay.go:152–175, 271–300, 318–337, 440–483` 与 `server/internal/realtime/redis_relay.go:36–80, 109–130`。stream 受 MAXLEN、年龄 trim 和可选 TTL 控制，trim horizon 必须大于 replay grace，见 `sharded_stream_relay.go:33–49, 83–149, 340–401`。
- **重试/故障降级**：sharded XREAD error 记录指标/日志，等一秒再读；Redis initial ping failure 会报告健康状态而不是立即杀主服务。配置无 Redis 时明确回到 local in-memory hub。dual mode 两边以同一 event ID 写入，记录 primary/mirror 错误和 divergence（`server/internal/realtime/relay_lifecycle.go:23–110`）。这证明有重读/可观测降级，不证明 Redis publish 失败的业务事件有独立 DB outbox。
- **关闭**：relay `Stop` 设置 stopping，`Wait` join read/heartbeat/retention loops；主进程取消 relay context、join relay 后再关闭 Redis clients（`sharded_stream_relay.go:223–249`、`main.go:455–479`）。legacy Redis relay 的 consumer 由 `Stop` cancel 并清理；`redis_relay.go:210–228, 330–367, 393–453`。
- **固定 SHA 测试源码**：`server/internal/realtime/sharded_stream_relay_test.go` 覆盖 defaults/retention normalize、回放 cursor、replay entry fanout、trim/TTL 修复与 missing-stream generation；`redis_relay_test.go::TestRedisRelayStopPreventsNewConsumers` 覆盖 Stop 后不再建 consumer；`relay_lifecycle_test.go` 覆盖 mirrored publish 和 divergence。静态存在不等于这轮的 Redis 运行验收；此审查未执行 Go tests，也没有证据证明实际部署设置了 `REDIS_URL` 或 `REALTIME_RELAY_MODE`。

## AgentFlow：对应代码与测试证据

### 渠道投递（`CHAN-01`）

- `backend/services/chat_service.py:584–665` 在 callback admission 同事务创建 ChatRun 和 `ChannelOutboundDelivery`，目标加密保存并记录 route fingerprint；`backend/services/chat_queue.py:250–261, 513–538, 642–659` 将终态与 delivery 激活一起提交，过期的渠道运行不自动重跑 Agent；`backend/main.py:265–284, 513–516, 540–548` 启动 bounded recovery poller（每轮最多 4 个并行 worker、2 秒轮询）并在 lifespan shutdown cancel/join。
- `backend/services/channel_outbound_delivery.py:18–52, 64–95, 114–237`：终态 run 激活唯一 pending delivery；worker 用 MySQL pending→sending CAS 和 lease claim；发送前重验 channel config、conversation archive、route fingerprint 与 reply；成功记 provider message ID；provider 异常/过期 sending 置 `unknown`，不自动重送；凭据/route 漂移取消。`backend/routes/channel_api.py:481–498` 对在线完成的 callback 走同一个 ledger delivery 函数。与 Mutica WeCom relay 的语义差异是：AgentFlow 单实例 channel sender 使用 DB delivery ledger；它不是 Redis 跨副本 socket relay。
- **能力缺口**：adapter factory 的完整分支在 `backend/services/channel_outbound_delivery.py:98–111`，只接收 Feishu/Lark、Slack、Telegram、DingTalk，其他类型抛 `unsupported_channel`。结合 `.specs/mutica-functional-parity/DEV.md:732` 的渠道矩阵，AgentFlow 没有 `wecom` outbound adapter，Mutica 的 WeCom install/reply 不能由现有 generic ledger 代替。
- **测试证据**：`backend/tests/test_channel_outbound_delivery.py` 源码覆盖 admission/terminal activation、cancel/archive、provider stub 成功 ID、provider timeout→unknown/no resend、inline 与 recovery worker 竞争、过期 sending→unknown/no resend、route drift 不发送；`backend/tests/test_channel_binding_permissions.py` 含 callback→queued→delivery 联动。现有运行记录在 `.specs/mutica-functional-parity/DEV.md:554–558, 604–606`：delivery ledger 实现及对应 disposable MySQL suites 已有通过记载；但不覆盖不存在的 WeCom adapter。T09 本次 review 未再执行这些 tests。

### 实时事件（`RTIME-01` cross-reference）

- `backend/routes/chat_api.py:853–950` 提供按会话 owner/workspace 授权、带 `Last-Event-ID`/`since_id` 的 lifecycle SSE；每批和每条 event 重新核用户、workspace/conversation 与 task access，payload 只含状态/ID。已有对话事件存储/回放不是 Redis 分布式 relay。
- `backend/routes/watch_api.py:1–9, 40–95` 提供 `change_log` cursor SSE：断线后用 cursor 续读，cursor 过期发 `resync`；每批/每事件校验账号和资源可见性。
- 源码检索未发现 `backend/routes` 的通用 WebSocket endpoint 或 AgentFlow Redis realtime relay。已有文档记录 `.specs/mutica-functional-parity/TASK.md` 的 2026-11-26 增量指出 `/api/watch` 跨 owner 泄露、chat SSE 成员撤权后继续推送已复现并修复；`.specs/AGENTFLOW-DELIVERY-GOAL.md:29` 记录相关 SSE 撤权修复的定向模块 22/22。`backend/tests/test_chat_events.py`（另含 task/chat event suites 的既有执行记录）需按最终版本复验；本次未执行测试。这里的 SSE evidence 不应被解释为 Redis WS relay 等价实现。

## T09 真正阻塞项：最小签核动作

以下三项就足以关闭本次 worker 语义歧义；不要求本阶段实现 WeCom 或引入 Redis：

1. **在 CHAN-01 行确认渠道分母**：沿当前 DEV 渠道枚举，把 WeCom 留在 Mutica self-host 范围内，并将 AgentFlow adapter 状态记为 missing；T09 验收条件直接引用“安装/绑定/签名入站、会话隔离、外发、撤权/归档、附件/未知送达”中适用的 WeCom 子集。既有 Slack/Feishu delivery ledger 只作为通用队列局部证据。
2. **在 RTIME-01 cross-reference 增加部署裁定**：本次目标单实例，Redis fanout/sharded relay 属可选多副本架构，不进当前自托管部署验收；Mutica `REDIS_URL` unset 的 local-hub 分支仍应保持源码证据。不要把架构排除扩大成“事件实时行为排除”，聊天/任务/团队/收件箱事件仍各归其叶项，按自身 ACL、cursor/replay、撤权与离线语义验收。
3. **给启动索引的两行挂上本文件并保留验证状态**：`ENTRYPOINTS.md` 的 `main.go:513–551`/`:556` 行注明“源码与测试合同已审；Mutica tests 本轮未执行；部署配置未实测”。AgentFlow 对照明确记录“有记录的 generic ledger suite；WeCom adapter 缺失；SSE 是按功能拆分的替代传输”。这样清单能封口为已知 missing/intentional deployment difference，而不把未执行测试或没有配置 Redis误报为能力证据。

## 仍待总验收（不阻塞本轮 T09 源码签核）

- WeCom 实现与真实 provider/安装生命周期验收属于后续 Mutica 缺口实现，不是 T09 清单是否能正确记录 `missing` 的前置条件。
- 真正启用 Redis 的多副本故障/发布环境测试超出冻结的单实例部署剖面；如果目标部署后来改为多副本，应重新打开此裁定并验 `REDIS_URL`、relay mode、replay/dedupe、lease handoff、retention 与 shutdown。
- AgentFlow 所有实时事件类别的最终 ACL/撤权/cursor 验收仍由对应 80 叶项和 T19 同版终验承接；本证据不宣称 RTIME 全功能 parity。

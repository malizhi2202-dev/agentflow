# T09 固定源码入口交叉核验（2026-11-29）

## 基准和命令

- Mutica checkout：`/home/malizhi/ai/multica`
- 固定 SHA：`757732a205239357e8893ffbf20b8cb465bc1a83`
- 核验前 `git status --porcelain=v1` 为空；脚本自身也要求 checkout SHA 正确且工作树干净。
- 命令：`python scripts/check_mutica_source_crosswalk.py --mutica-root /home/malizhi/ai/multica`
- 结果：PASS。Web 页面/路由文件 **50/50 exact**；Desktop React Router path **27/27 exact**；Cobra 用户 roots **21 exact**、全仓 `Use:` 声明 **195 exact**；`server/cmd/**/main.go` 可执行入口 **9 exact**；生产 Go HTTP listener 相关源码文件 **8 个均在入口索引中引用**。
- 另运行 `python scripts/check_mutica_entrypoint_index.py`：HTTP 460/460，Web 50 页面路由文件 + 1 analytics 模块行，CLI 21 roots，后台启动组在本轮发现 relay 后由 21 修正为 23，叶项 ID 引用无未知项。

## 清单分母

Inventory 的最终叶项主表为 **80 行、80 个唯一 ID**；Candidate 主定义表为 **47 行、47 个唯一候选 ID**。已依照 `SCOPE.md` 和归并表冻结 80 项功能分母：旧台账 44 个范围内项 − 旧 `PLG-01` 父项 + 8 个替代子项 + 29 个新增项 = 80。候选项拆为 29 个新计数叶项、7 个交叉引用、8 个 PLG 替代项和 3 个范围排除。结构核数不等于功能已验收；80 项源码初判分布不是验收率。

## 此次补记的真实入口

入口审计发现只列主 server 的 21 个启动组不能覆盖 router 构造副作用及 CLI daemon 的本地监听。已补入 [ENTRYPOINTS](../ENTRYPOINTS.md)：

| 来源 | 入口 | 映射 |
|---|---|---|
| `server/cmd/server/main.go:410–412` | realtime hub `hub.Run()` | RTIME-01 |
| `server/cmd/server/main.go:513–556` | `REDIS_URL`/relay mode 初始化、`wecomRelayOutbound.Start`、`relay.Start`；分别启动 CHAN-01 outbound worker 与 RTIME-01 分布式 relay | CHAN-01、RTIME-01；分别验 dedupe/replay/ordering/lease recovery 和 relay 配置分支/retention/shutdown |
| `server/cmd/server/main.go:589–590`；`server/internal/analytics/client.go:73–92`；`posthog.go:49–50` | 配置 `POSTHOG_API_KEY` 后创建 PostHog flush worker | ANALYTICS-01 |
| `server/cmd/server/router.go:692–705` | Lark installation/config backfill goroutines | CHAN-01 |
| `server/cmd/server/router.go:1282–1300`；`server/internal/service/plugin_event_dispatch.go:66–78` | router 初始化时启动 plugin event dispatch/sweep | PLG-HOOK-01 |
| `server/internal/daemon/health.go:93–101,399–418`；`daemon.go:2071–2083,2133–2142` | local `/health`、`/shutdown`、`/repo/checkout` server | DMN-01、DMN-02、PRO-03 |
| `server/internal/daemon/plugin_hook_mcp.go:74–124` | task-scoped plugin hook MCP loopback listener | PLG-HOOK-01、PLG-MCP-01、ISS-04 |
| `server/internal/daemon/remote_mcp_broker.go:55–75,112–150` | Remote MCP loopback broker | PLG-MCP-01、ISS-04 |
| `server/cmd/multica/cmd_auth.go:249–290` | CLI browser OAuth callback ephemeral listener | AUTH-CLI-01 |

桌面 UI 与 CLI 子命令也有独立来源：`apps/desktop/src/renderer/src/routes.tsx` 的 27 个 path 已逐条映射；workspace/onboarding/invite overlay 和桌面 main-process IPC 已记录平台入口与共享叶项归属。CLI 映射记录了每个 root 使用的源码 glob 和 Use 声明数，文件计数合计 194；加 `main.go` 的 `multica` root 为 195。Web 文件集合由校验器双向比较，既检查漏项，也检查过期索引。

## 证据边界 / 未关闭项

这是固定源树的**入口文件与声明集合**静态交叉核验，不证明：

- 每一个 CLI 子命令的完整 parent-child 树、请求参数、身份来源、具体 API 与副作用语义均已逐项签核；
- Desktop IPC 的 ACL、输入校验、失败行为、身份边界和运行结果已通过语义验收；当前三段 channel 索引见 [`DESKTOP-IPC.md`](../DESKTOP-IPC.md)，仅证明静态入口能对应；
- 所有 worker/定时器在运行中的并发、开关、重启恢复和失败处理通过行为验收；
- HTTP handler/middleware 的角色矩阵、数据库写入/队列/外部调用副作用，以及已知安全差异已全部测试；
- AgentFlow 对应的 80 项达到交付通过状态。

因此本次关闭的是 80 项分母确定、Web/Desktop route 集合、CLI 声明数/可执行文件、显式 listener source-reference 与 Desktop IPC 静态 channel 三段索引。后台 server 启动点再经生产源码扫描发现两处原漏项（main.go:551 WeCom relay outbound、:556 realtime relay），已补到索引并将静态启动组数量从 21 更新为 23；当前未发现其它 main.go process-level worker/relay Start 调用遗漏。该审计不等同于逐 worker 行为验收。IPC 统计为 39 个 Main channel 注册（27 `handle`/12 `on`）、53 个 preload 调用和 14 个 Main→Renderer channel 事件；静态索引运行 `node scripts/build_mutica_desktop_ipc_index.mjs --mutica-root /home/malizhi/ai/multica` 校验。T09 仍保持进行中，后续需继续逐子命令、IPC、worker 和 handler 做语义到最终叶项的映射及权限/副作用验收；不得把本次静态 PASS 当作 T09 封口或整体完成百分比。

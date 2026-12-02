# RT-04 固定 Mutica 源码合同与 AgentFlow 缺口（2026-11-28）

参照源码固定为 `/home/malizhi/ai/multica` commit `757732a205239357e8893ffbf20b8cb465bc1a83`，部署范围为 AgentFlow self-host 单实例。下表先记录固定源码合同和实施前差距；文末记录首批行为证据。RT-04 当前为 `partial`，T09 未封口。

| 验收面 | 固定 Mutica 行为与源码依据 | AgentFlow 当前差距及需要的证据 |
|---|---|---|
| 发起和读取 | `server/internal/handler/runtime_models.go::InitiateListModels/GetModelListRequest` 用 `requireRuntimeReadAccess`；仅在线 runtime 可发起。请求 ID 只可在所属 runtime 读取；私有 runtime 的无关成员和 workspace admin 也不能借身份读取，公开 runtime 可由可见成员读取（`runtime_visibility_test.go`）。 | 现有 `RuntimeRegistry.models_json` 在 `scripts/runtime-daemon.py` 心跳上报，没有 POST 发起、GET 轮询。需用户对象级 ACL、公开/私有矩阵、离线 503、跨 runtime ID 404 的 MySQL/HTTP 测试。 |
| 领取和回报 | daemon 下一次心跳领取指定 runtime 的 pending 请求；`ReportModelListResult` 校验 daemon 对该 runtime 的权限和 request-runtime 归属。终态迟到/重复回报返回成功但不覆盖；持久写失败返回 5xx 供 daemon 重试（`runtime_models.go`、`daemon.go`）。 | 需持久请求队列和 daemon 精确 runtime/profile 领取、报告端点；验证伪造 executor/runtime、并发只领取一次、重复/过期/失联回报。不能复用任务运行的另一 runtime 目录。 |
| 生命周期 | `pending → running → completed/failed/timeout`；未领取 30 秒、已领取 60 秒转 timeout，请求存储保留 2 分钟（`runtime_models.go`）。 | 需 MySQL 状态、claim 时间、过期扫描与可读取终态；测试定时边界、重启后轮询及失败消息。 |
| 目录内容 | 可选 `models` 的条目包含 id、label、provider、default、thinking supported/default levels、service tiers；`unavailable_models` 单列且不能进入可选值；`supported=false` 禁用选择。Hermes 支持模型选择，不能误判为不支持（`runtime_models.go` 的结构及注释）。 | 当前只存字符串模型名。需元数据及不可用列表合同，前端只让可运行 ID 被选择；真实 CLI 的能力差异需逐一验证。 |
| 快速读取和强刷 | 成功、非空、支持选择且非 fallback 的目录按 runtime 缓存 24 小时；命中立即返回 `completed/cached/cached_at`，超过 60 秒时后台排队重验。`force=true` 跳过缓存。失败或 fallback 保留旧快照；成功空目录或 `supported=false` 清掉旧快照（`runtime_model_catalog.go`、`runtime_models.go`；相关测试 `runtime_model_catalog_test.go`、`runtime_model_catalog_fallback_test.go`）。 | 需缓存生命周期、后台刷新去重和强刷。现有 daemon 启动参数 `--refresh-models` 不是用户 API 的 `force=true`。验缓存命中、超龄、失效、失败和静态兜底不污染可选目录。 |

## 实施顺序与验收证据

1. 在 MySQL 建按 runtime 隔离的请求状态和目录快照，API 发起/轮询先实现权限、在线门禁、超时和 cache/force；用隔离 MySQL 测试并发请求、owner/公开/无关 admin、跨 runtime ID、重启可读。
2. 让 executor 以现有身份只领取自己已登记的 runtime 请求，固定 profile 命令/参数做现场发现，再报告结果；按当前 token/fencing 规则拒绝冒充和迟到回报。以本地临时 CLI、真实 FastAPI/MySQL/daemon 联调验证失败、超时、重复及多 runtime 串线。
3. 将 rich model metadata、`unavailable_models` 和 `supported` 接到 Agent 创建/编辑模型选择处，测试不可用 ID 不可选、默认/思考档位显示、force 刷新和离线状态；在离线/在线 Chromium 两种流程回读。
4. 分别保存真实 Codex、Claude Code、DSh、Hermes CLI 的成功/失败版本矩阵和权限边界；最后参加 T19 同一版本全后端、全前端、浏览器及部署验收。CLI 无法返回动态目录时应记录明确能力差异，不能用静态假目录冒充成功发现。

以上步骤仅是 RT-04 的可执行切片和证据门槛，不计为已通过项。

## AgentFlow 首批实现与验证

- MySQL migration 177 增加按 runtime ID 的请求生命周期和目录快照表，runtime 删除时级联清理；用户 `POST /api/runtimes/{id}/models`、`GET /api/runtimes/{id}/models/{request_id}` 按当前 owner/公开权限检查，离线/无 executor 返回 503，跨 runtime 请求返回 404。
- executor 凭据只列出/领取自己的注册 runtime，并回报对应请求；profile 停用或 owner 失去工作区成员资格后拒绝新发现和迟到回报。daemon 心跳成功后逐 runtime 领取，按当前 profile 的命令与固定参数执行；CLI 无现场目录时回报失败，不用静态兜底冒充成功。
- MySQL 定向测试先因缺 API/模型失败，接通后 **9/9**，覆盖私有/公开 ACL、无关 admin、离线、跨 runtime、30/60 秒超时、2 分钟保留、force、缓存成功/失败/fallback、过期后台刷新、重复/迟到回报、错误 executor、profile 停用及 runtime 删除。真实 FastAPI+MySQL+daemon urllib+临时可执行 CLI 的请求→领取→回报→轮询完整链通过；该 CLI 是确定性测试程序，不是生产 Codex/DSh。
- 相邻运行时注册、executor 身份、profile 和迁移纪律合并 **55/55**；daemon 单元组 **31/31**。Agent 表单按精确注册 runtime ID 读取结果、支持强刷、单列不可用模型；同 CLI 多台远程机器未绑定时不再误用第一台目录。前端定向 **27/27**、typecheck 通过。隔离 MySQL 浏览器离线/在线专项都 `passed=true`、`errors=[]`，验证模型可选、不可用不进下拉和强刷请求；浏览器专项的模型结果由定向 route fixture 提供，真实 daemon 协议由上述 HTTP 联调独立验证。

## 2026-11-28 真实 Codex 目录增量

- 本机 `codex-cli 0.171.0-alpha.13.2` 的 `app-server` 经 `initialize`、`model/list(includeHidden=true)` 实测返回 12 项；AgentFlow daemon 现场发现得到 **10 个可选、2 个隐藏不可选**，默认项 `gpt-6.2-sol`，首项含 6 个思考档和 `priority` 服务档。目录来自本机登录态和 app-server 当前响应，不是静态枚举或 daemon 心跳旧字符串。临时假 CLI 协议回归先 RED 后 GREEN，含隐藏模型分流、默认/档位元数据；daemon 全组 **32/32**，隔离 MySQL 模型请求 **9/9**，编译和差异检查通过。
- 探测进程环境现在移除 `AF_EXECUTOR_TOKEN`、`AF_DAEMON_TOKEN`、`AF_PAT_TOKEN` 及数据库连接变量；假 CLI 若见执行器或 daemon 凭据会退出，回归先 RED 后 GREEN。真实 Codex 调用成功，未打印认证内容。
- 本机 `hermes v0.18.0` 执行 `--list-models` 返回 argparse usage / exit 2；DeepSeek Harness checkout 和已安装 DSh 均对 `--profile headless --list-models` 返回 unknown option / exit 1。`hermes model` 是交互选择器，DSh 的 dump 只描述当前 profile 默认模型；两者尚未满足 RT-04 的动态可选目录合同。当前 PATH 没有 `claude`，不能宣称 Claude Code 真实目录通过。

## 2026-11-28 模型档位传递与并发回归

- Agent 表单选定模型后只显示该模型目录宣告的思考/服务档位；换模型会清除旧档位。前端定向 **13/13**、typecheck、ESLint、build 通过；隔离离线/在线 Chromium 均 `passed=true`、`errors=[]`，检查准确 runtime、不可用模型不进下拉、逐模型档位、强刷。
- 远程任务 claim 现在带 `thinking_level/service_tier`；Codex app-server 的 `thread/start/resume` 和 `turn/start` 分别收到服务档与思考档；Codex exec 模式与进程内 CLI 聊天、runtime_exec 聊天也传入独立参数。恶意档位 token 在 executor claim 阶段被拒绝。真实本机 Codex app-server 指定 `gpt-6.2-sol/low/priority` 的最小回合完成并回显随机 canary；真实 CLI 聊天同样按指定三项完成并回显 canary。前者验证协议接受字段，后者验证聊天命令可执行，不代表完整任务调度端到端通过。
- 任务领取 **33/33**、执行器 **49/49**；运行时/CLI 聊天/对话队列/任务领取/模型发现/执行器合并 MySQL 回归 **161/161**。合并回归先遇到对话队列并发死锁：清空跟进消息锁顺序为 Conversation→ChatRun，worker 原先先更新 ChatRun，后写 ChatEvent 时外键等待 Conversation。MySQL `SHOW ENGINE INNODB STATUS` 证实两事务环；worker 现于更新前锁 Conversation，竞态单项连续 **5/5**，随后合并组通过。

Agent 创建/修改 API 现拒绝非 Codex 服务档、未绑定具体 runtime 的档位设置、无/过期目录、目录不存在的模型、该模型不支持的思考档或服务档；profile-backed Agent 按 owner/profile/runtime 解析注册目录。仅修改无关字段时保留历史值，不额外要求重新发现目录。MySQL 实体目录校验 **2/2**。认证 HTTP 路由用真实 executor 注册/心跳与 MySQL 目录记录验创建有效档位、更新拒绝错误模型/思考档/服务档、无关字段更新保留有效旧值；Agent 附加字段 + 此路由组 **3/3**。

## 2026-11-28 真实 Codex executor HTTP 目录发现

- 新增显式启用的真实 CLI 联调用例 `test_real_codex_cli_executor_http_discovery`。本机 `codex-cli 0.171.0-alpha.13.2` 从 daemon 已知安装路径解析；在 disposable MySQL、真实 FastAPI HTTP 服务和真实登录用户上下文中，测试发起目录请求，再由 daemon executor 身份读取运行时、领取精确 Codex 请求、调用 Codex app-server `model/list`、回报并通过用户 API 轮询完成结果。未发送模型推理请求。
- 目录回读断言包含非空可选目录、ID 去重、隐藏/不可用 ID 与可选 ID 不重叠、最多一个默认模型、思考档默认值属于支持集合、服务档为列表、不可用项有原因。命令经 `scripts/run_backend_mysql_tests.py` 创建并清理独立 MySQL schema；当前 live run **1/1** 通过（约 10 秒），认证内容未输出。
- 这补足 Codex 模型目录发现的真实 executor HTTP 链路，不代表真实 Codex 任务执行链路通过。Hermes/DSh 的真实发现证据见下节；DSh executor HTTP 实跑与两者的版本/差异签核仍缺，Claude Code 当前未安装；请求并发/缓存边界/服务重启恢复及 T19 同版终验仍缺，RT-04 保持 `partial`。

## 2026-11-28 Hermes 与 DSh 按需目录协议对齐

- 对照 Mutica 固定源码 `server/pkg/agent/models.go::discoverHermesModels` 和 `server/pkg/agent/dsh.go::discoverDshModels` 后，补齐 daemon 的真实按需协议：Hermes 启动隔离 CWD 的 ACP 子进程，经 `initialize` + `session/new` 解析 `availableModels/currentModelId`，并兼容 Mutica 接受的 `configOptions` 新模型选择器格式；DSh 用实际执行 profile 发 `--list-models` 并解析版本化 JSONL `models` 帧。没有把周期心跳中的 Hermes 缓存或 DSh 单个默认模型写成权威选择目录。
- 新增协议 fixture 先 RED（Hermes 旧路径调用 `--list-models` 失败、DSh 未识别协议、Hermes 不识别 `configOptions`），实现后 GREEN；daemon 定向模块 **35/35** 通过。Hermes 子进程从空临时目录启动，MCP 列表为空，使用隔离探测环境，并在完成/失败后清理子进程组和临时目录。目录返回验证默认模型来自运行时目录/配置当前值。
- 本机 Hermes Agent **v0.18.0** 第一次 ACP `session/new` 超过 35 秒上限；诊断确认 `initialize` 约 0.65 秒，`session/new` 冷启动较慢；将超时按 Mutica 40 秒 Hermes discovery 上限调整后，真实本地 CLI 再次调用成功，返回 **5 个可选模型、1 个当前默认**。本次协议复验 5 项均包含 provider 字段。该次是直接本地 CLI 协议联调，尚未走 executor HTTP；真实 Codex executor HTTP 已由上节独立覆盖。
- 随后在隔离 MySQL/FastAPI 中通过真实登录用户创建请求、真实 executor 身份上报 Hermes runtime 并领取请求、由 Hermes ACP 现场发现后回报、最后用户轮询完成状态；模型目录 **5 项 / 1 默认**、每项 provider 有值，真实 Hermes executor HTTP 用例 **1/1**（21.3 秒）通过。此次没有执行模型生成。
- 本机 DSh `0.1.3-alpha.2` 真实按需发现明确失败：`--list-models` 返回 `unknown option`，没有生成可选目录。保留失败提示，UI 不会收到静态 profile 模型列表。固定 Mutica 版本期待的 JSONL 合同由 fixture 验证，但本机 DSh CLI 版本矩阵/升级后实跑尚缺；Hermes/DSh 角色与部署差异仍待 T09 裁定，RT-04/T09 保持开放。

仍缺：存量无效值降级策略（当前只读旧值、设置运行时拒绝保存不兼容值）；真实 executor 身份下 Codex HTTP 任务端到端及 DSh HTTP 目录链路；DSh 新版 CLI 和 Claude Code 目录的真实版本矩阵/差异签核；多请求竞争、cache 24 小时边界与重启恢复矩阵；T19 同版本终验。RT-04 保持 `partial`。

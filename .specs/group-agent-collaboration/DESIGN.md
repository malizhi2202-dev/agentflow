# DESIGN：群聊、自动分派、媒体与持续语音

日期：2026-11-30。状态：技术建议稿，供用户审阅；无产品代码变更、未部署、未运行验收。需求见 [REQUIREMENT](REQUIREMENT.md)，演示清单见 [UAT](UAT.md)。

完整产品主线与群交互见 [PRODUCT](PRODUCT.md)：群与成员、多人消息、互相点名、无@接单、协作上下文、工作交付、多种材料、两种语音、管理可靠性九个模块均属于本设计。语音不是唯一实施范围。

## 0. 技术栈与方案选择

沿用项目既有锁定栈（CLAUDE.md、依赖文件和源码），不套用 CodeKit 模板中的 Postgres/JWT/Celery 默认值。

| 能力 | 建议选择 | 理由与代价 |
|---|---|---|
| 页面与状态 | React 18 + TypeScript + Vite + Zustand，现有组件与 token | 已有会话中心；需要区分单聊/群聊状态与逐人未读 |
| API/数据库 | FastAPI + SQLAlchemy 2 + MySQL，既有 migration 账本 | 群、消息、请求、租约、事件原子落库；不引第二数据库 |
| 消息实时性 | REST 发消息 + 现有 SSE 事件模式，新增群订阅鉴权与断点续传；Redis Pub/Sub 用于低延迟唤醒 | MySQL事件账本负责断点补发；不能沿用 owner-only 过滤来广播群消息 |
| 群消息加速 | 已安装 redis-py，新增按工作区/群/成员版本命名的短期最近消息与逐人未读读缓存 | MySQL仍是消息与已读游标的权威存储；Redis故障或冷启动回源 |
| 实时音频 | getUserMedia + AudioWorklet + WebSocket，服务端分帧收音 | 双向音频与控制；需自做帧序号、背压、端点检测和重连 |
| 群语音录制 | MediaRecorder + 现有上传 HTTP 模式 | 完整录音上传，按浏览器探测支持的编码 |
| 任务与协作 | 复用 MySQL 持久队列、ChatRun、WorkItem、执行器；新增群请求与分派记录 | 有现成执行与恢复能力；需补真实发起人，不能借群主权限执行 |
| 分派/问答/执行 | 现有 Agent/runtime；单独的群路由职责和严格输出合同 | 全部 Agent 只选 Hermes 或 DSh，新建时优先 DSh；模型能力仍按所选运行时实际探测与验收 |
| 文档 | 现有 PyPDF2、python-docx、文本提取；增量保留页/行位置 | 当前提取会合并页，需新增带位置的提取入口并保留旧 API |
| 表格/图片/扫描件 | 新增 openpyxl + defusedxml、Pillow、pypdfium2；扫描页图交视觉 Agent | 已装依赖没有这些完整能力；需文件限制和进程隔离 |
| 视频/音频 | FFmpeg + ffprobe：探测、转码、音轨、带时间戳抽帧 | 新系统依赖；不是把视频文件名塞进提示词 |
| ASR 语音识别 | 独立本地 Python worker，faster-whisper + Silero VAD，先评估多语言 small/int8 | 有中文与时间位置；分段增量包装不是现成真流式保证，需实测延迟/准确率 |
| TTS 语音回答 | 独立本地 CosyVoice 服务，固定合法音色、分段流式输出 | 满足中文连续播报；依赖/模型较重，需资格验证并锁定版本及权重 hash |
| 文件保存 | 现有私有磁盘目录模式 + MySQL 元数据，媒体 worker 单独进程 | 适合当前单实例；不立即引 MinIO、Kafka 或 Redis 队列 |
| 群 CLI 执行隔离 | 复用 per-run systemd scope，群路径新增 bubblewrap 文件系统/进程/网络隔离与受控代理 | cgroup、临时工作目录和只读模式不能单独证明群间读隔离；具体策略见 §3.1 |
| 部署 | 现有 systemd 进程 + 独立媒体/语音进程，HTTPS/WSS 入口 | 远程浏览器麦克风需要安全上下文；不能只在 localhost 验收 |

### 备选与取舍

分派有三条路线：①纯 @（无法满足无 @自动接单）；②全部 Agent 各自看每条消息（成本、重复接单、循环及隐私面较大）；③一次受控分派选主负责人，再允许 Agent 接力。推荐③，保留显式 @优先。此为设计推荐，用户尚未审定完整实现。

语音采用 ASR → 原有 Agent → TTS，使现有 Codex/DSh 等执行器都能参与。原生实时语音模型可作为以后适配，但不能代替任务队列、持久身份和授权。自建 WebRTC/SFU 主要服务多人通话，本轮单人对 Agent 不需要该设施。

本地 ASR/TTS 是建议选型而非性能承诺。必须先在目标部署机器跑资格验证；不达语音门槛时提出 GPU 资源或明确云语音供应商方案，由用户选择成本与数据出口后再定，不暗中换服务。浏览器 speechSynthesis 可作故障降级，音色依赖设备，不能替代正式 TTS 验收。

## 0.5. 当前代码与复用边界

2026-11-30 源码查看结果（不是运行验收）：

| 已有模块 | 当前事实 | 本次计划 |
|---|---|---|
| `backend/models/conversation.py` | owner、非空默认 agent、单个 last_read_at | 增加群类型；逐人成员状态；单聊继续按 owner |
| `backend/models/message.py` | role/agent_id/content，无人类发送者 ID | 补作者、引用、结构化提及、附件关联；旧 user 消息按 owner 回填 |
| `backend/models/chat_run.py` | user_message_id 唯一，默认一输入一运行 | 新群请求可扇出；不能把同一输入塞入多条旧唯一字段 |
| `backend/services/chat_queue.py` | 恢复时从 conv.owner_id 取调用者 | 群路径从冻结的真实发起人取身份；旧路径单独回归 |
| `backend/services/chat_events.py`、`routes/chat_api.py` | 事件记录和 SSE 以 owner 为边界 | 群事件按会话及当前成员过滤，私聊事件继续按 owner |
| `backend/services/conversation_swarm.py` | 有限成员并发、快照、fencing、汇总 | 复用租约/快照原则；一次讨论是群的一种操作，不把群永久限制为 2–4 成员 |
| `backend/services/decision_inference.py` | 现有 chat_triage 只有三类意图，且需显式开启 | 新增群路由合同，复用合法候选、审计和失败处理；不复用三类枚举冒充群语义 |
| `backend/services/document_ingestion.py` | PDF/DOCX/MD 等文本提取 | 复用；补页/段引用、扫描件、表格及媒体管线 |
| `backend/services/task_attachments.py` | 私有路径、原子写、附件清理 | 复用安全模式；会话附件独立所属关系，不能伪造 task_id 保存 |
| `services/agent_chat_tools.py`、`services/executor_queue.py` | 工具动作与任务执行已有入口 | 接入群 scope 与真实 caller，保留执行和审批门禁 |
| `backend/models/collab.py`、`services/collab_service.py` | WorkItem 已支持 member/agent 指派、revision、`in_review` 与通知 | 复用人类负责人及项目任务验收；群请求独立保存审查状态 |
| `backend/models/agent_memory.py` | owner/agent 长期记忆，含 decision 类型 | 不直接作为群决定；新增群级确认、来源和撤销模型 |
| `frontend/src/stores/chat.ts`、`components/chat/types.ts` | 私聊状态及一消息一 run 假设 | 加群请求/成员/附件/语音状态，避免多个页面散落网络调用 |

新业务文件计划：`conversation_access/group_dispatch/group_requests/conversation_media/voice_sessions` 相关 service/model/route；前端群成员、接单卡片、媒体消息、语音会话组件。不是新微服务架构；重媒体/模型加载才放独立进程。

不顺手改训练、全部历史验收台账、整站视觉或全局身份认证；执行器只补群授权必需的 scope 与隔离适配，旧私聊路径独立回归。本轮设计稿不占用生产数据库迁移号。

## 1. 请求与媒体数据流

```mermaid
flowchart TD
    A[人发消息/附件/语音] --> B[成员鉴权、幂等接收、持久消息]
    B --> C{需要读取材料?}
    C -->|需要| D[媒体任务: 文本/页图/音轨/帧/转写]
    C -->|不需要| E[关联话题和已有工作]
    D --> E
    E --> F{明确提及或自动分派}
    F --> G[校验候选、冻结发起人和上下文]
    G --> H[群请求及一个主负责人]
    H --> I[ChatRun/WorkItem → 现有执行器]
    I --> J[独立 Agent 回复、文件、工作状态]
    J --> K[事务写消息和事件 → SSE 给当前成员]
    I --> L[明确协作请求/等待人回复]
    L --> H
```

语音另有：麦克风 PCM → WebSocket → VAD/ASR → 临时字幕 → 最终轮次提交 → 同一消息入口 → Agent 文本 → TTS 音频段 → 浏览器播放。打断走高优先控制通道，按 response_epoch 丢弃旧音频。

## 2. 数据模型与不变量

名称为设计名称；实施时按既有命名规范调整，但保留约束。

| 表/实体 | 新增或扩展的关键字段与约束 |
|---|---|
| Conversation | `kind=direct/group`、group routing policy、可选分派 Agent、history policy；group 允许 default agent 为空，direct 保持非空；owner 对群仅表示管理归属 |
| ConversationMember | conversation、`member_kind=user/agent`、user_id 或 agent_id（二选一）、role、joined_at/left_at、membership_version；每个身份唯一 |
| ConversationMemberState | conversation/user 唯一；last_read_message_id、pinned、muted、个人归档；群解散与个人隐藏分开 |
| ConversationAgentGrant | 群内调用 Agent 的有限授权：agent_owner/grantor、有效状态、允许能力、共享资源绑定；拉入别人私有 Agent 必须由有权者授予 |
| Message 扩展 | sender_user_id/agent_id/role、reply_to、thread_root、request_id、client_message_id、content_revision；作者由认证/执行上下文生成，客户端不得自报冒充 |
| MessageMention | message + target_member 唯一；all 是显式广播目标，由服务端在提交时展开；引用文本/附件内 @不触发 |
| GroupRequest | 来源消息集合、requester_user_id、主负责人、状态、parent/root、revision、context cutoff、策略/路由结果、可选 WorkItem ID、deadline/call budget |
| GroupPolicy / RoutingRule | 群触发模式与 revision；群级路由规则保存条件、目标 Agent、创建者、优先级、启停和版本，运行时仍校验权限及能力 |
| GroupReview | request/WorkItem、reviewer_user_id、完成标准、交付 revision、待审/接受/退回/重开、处理人/时间/理由；每交付版本一个有效结论 |
| GroupDecision | 群、正文、来源消息/附件、确认人、revision、active/revoked；只检索 active 且当前可见决定 |
| GroupArtifactRevision | request、逻辑产物、父 revision、hash/存储键、作者/运行、状态；接受版本指针用条件更新 |
| GroupActionItem | 目标用户、来源事件、行动类型、状态；和既有 InboxItem 映射去重 |
| ChatRun 扩展 | group_request_id、trigger_message_id、caller_user_id、node_key、generation/fencing；群子运行 user_message_id 置空，新唯一键 `(group_request_id,node_key)`，旧单聊唯一约束保留 |
| ConversationAttachment | opaque ID、conversation、uploader、message、mime/size/hash、storage key、status；未发送上传有 TTL |
| MediaJob / MediaDerivation | attachment+version+processor 唯一；状态、租约、fencing；派生页/行/帧/时间段、覆盖范围、错误和来源 hash |
| VoiceSession / VoiceTurn | owner/conversation/agent、session epoch、状态、帧 ACK；`(session_id,turn_id)` 唯一，最终文本 revision、message_id、response_epoch |

每条已发送群消息持久排序按服务端 message ID，分页/增量游标不按客户端时钟。事件按 durable event ID 回放，成员重验后推送。Agent 的显示身份、请求发起人和用于执行的授权主体不得混淆。

旧服务不得把群 `user_message_id=NULL` 当作丢失输入：group_request_id 分支先读取 trigger_message，再读取冻结 caller；所有 claim、取消、恢复、删除、草稿恢复、历史消息和 SSE 查询均须做引用图检查和回归。

## 3. 权限与共享上下文

新增统一 `can_read_conversation/can_send/can_manage/can_invoke_group_agent/can_read_attachment`。工作区成员资格、当前群成员资格必须成立；旧全局 admin 或 Agent.public 单独成立不能绕过群成员边界。

Agent 拥有者授予的是“群中可调用这个 Agent”及具体共享资源，不是其全部账号权限。每次执行权限取真实发起人权限、群授权、Agent 可用能力和资源共享范围的交集。群内上传物属于群资源；项目/私有知识须另外具有资源访问和向群披露的授权，不能仅因发起人能读就把私有内容群发。

Agent 接力继承 root requester 与授权 scope；@一个人获得答复不会自动切换为那个人的执行权限。人可明确发起新请求，才产生新 caller。

上下文包括：当前请求、被引用话题、受控近期消息、群已确认摘要与相关材料片段。默认不跨群带入记忆，不带另一人的私聊、私有工具输出或凭据。每次模型调用和最终发布前都复核成员/Agent/资源授权，摘要记录源消息及版本，撤权/删除后不能继续检索使用。

新成员可见全部群历史为提案默认，创建/邀请时明示；成员被移除后立即失去 API/新推送/新下载权限，不能收回其已经看见或下载的内容。持续 SSE/WS 定期及每次输出前重验，失权关闭。会话权限标记不代替任务/项目原 ACL。

### 3.1 群授权如何约束实际执行

现有 `scripts/runtime_executor.py` 提供 per-run systemd scope、工作目录和 Codex sandbox 参数；`cli_provider.py` 的只读参数也不能单独证明宿主文件不可读取。群调用不得把 `cwd` 或提示词中的权限说明当作隔离。

群运行生成不可由模型修改的 ExecutionScope：caller、group/request/revision、资源快照、可读材料、可写 checkout、允许工具及审批状态、过期时间。落库保存 hash，工具代理每次调用重验当前权限和代次。普通模型回答只获得已授权上下文，模型 API 凭据留在服务端。

CLI 群路径采用 Linux bubblewrap 包装已有 per-run scope：只读挂载运行时必需二进制/库和本次授权材料；仅挂载本次可写 checkout，独立 HOME/tmp/proc，隔离 PID/IPC/network，不挂宿主 HOME、数据库目录、daemon socket或个人凭据。群策略必须拒绝额外宿主路径与未批准环境变量；工具进程继承限制。工作副本复用现有 runtime_workspace，但不能从一个项目工作副本跳转到其他资源。

外部模型连接经本次运行专用的受控代理通道，代理注入模型凭据并限制目标；平台工具经 scope 校验的 broker 调用。不能为兼容某 CLI 而直接开放宿主网络或挂入完整登录目录。官方 bubblewrap 是隔离构建工具，实际约束仍由本项目启动策略实现并测试；部署须验证 user namespace 支持。某运行时若无法在此约束下认证/执行，则标记为不支持群执行，拒绝该次调用并明确原因；至少一个实际选定运行时通过后才能交付，不以拒绝全部执行作为验收通过。

第一批资格验证必须包含 Codex 实际模型调用、允许路径读写成功、越界读取/符号链接/环境凭据/工具访问失败。此处是待实现的新增适配，未声称当前执行器已满足。

## 4. 自动分派与协作细节

1. 幂等接收：真实 sender + conversation + client_message_id 唯一。消息、待分派请求及事件同一事务落库，后台领取。
2. 合并输入：优先显式 reply/request ID；同一发送者、同话题、尚未派发的附件+说明可在最多 3 秒窗口合并；不同人不自动合并。发送时仍在上传的附件显示待就绪，不能无附件提前跑。
3. 需要材料才能确定任务时等待解析，显示进度。纯材料给一张受限概况卡，不创建项目任务；解析失败必须告知覆盖缺口。
4. 显式 @优先，候选必须为当前群成员且当前可调用。一次多 @产生一个根请求和多个明确节点；普通请求一个主负责人。人发 @所有人可邀请全体参与但按并发限制排队；Agent 不自动扩散 @所有人，须有明确允许的根任务范围。
5. 无 @时先按权限/在线能力过滤候选，再一次结构化路由；不逐个问所有 Agent。能力描述包括职责、输入模态、输出、工具、资源及健康状态，不能仅按昵称或模型名称判断。
6. 路由结果限定 `answer/task/followup/clarify/material/no_action`、candidate IDs、request link、简短理由、需要的资源。JSON schema 校验，目标 ID 必须在候选集合。模型自报置信度只作信号，还要检查信息完整性和评测校准；不得仅凭“0.9”允许副作用。
7. 群自动分派与旧私聊“决策小模型”开关独立。群创建时显式配置能调用的 routing Agent；未配/故障时提示配置或人工选择，群仍可聊天和明确 @。优先评估已有 Codex Agent；小模型只在冻结路由集达标后替换，不另造必需推理平台。
8. 自动分派范围与工具审批分开。直接问答用 ChatRun；需要跟踪的工作才关联 WorkItem，项目关联需当前权限。接单卡包含负责人、状态、来源、改派、停止和实际产物。
9. Agent 协作通过结构化 `request_agent_help` / `ask_member` 动作；显示为群内提及消息。只把明确动作提交到调度器，Agent 普通输出/附件/引用文本不自动递归路由。
10. 等待人回复时保存问题与目标人，释放 worker；收到有效引用回复后幂等唤醒。等待不消耗执行槽，不无限提醒；24 小时后标记待跟进，不假装替人答复。
11. 补充/改派递增 request revision；未开始的旧运行取消，运行中的在安全检查点应用变更，不能直接修改已发生动作。多人同时改派用版本条件更新，冲突返回可理解提示。

建议执行预算：群内并发 Agent 运行 3；根请求最多 8 次模型执行节点/转交深度 3，主动执行 15 分钟；等待人不计主动时长。持续语音按每项工作计预算，不把整场对话当成 15 分钟任务。语音会话初始 30 分钟上限，提前提示并允许新建会话继续。

### 4.1 工作与项目的归属规则（建议默认）

每次请求均保存 GroupRequest。即时问答、材料总结、生成一次性方案文件可以直接完成并交付附件，不强制创建 WorkItem；用户明确“创建任务/安排执行”，或请求包含异步多步执行、修改代码/项目资源、截止日期与持续跟踪时创建 WorkItem。路由给出分类，服务端按动作合同验证；用户可把已交付方案转为任务，使用同一请求的升级操作幂等创建。

群可复用 Conversation.project_id 绑定默认项目。创建项目任务时优先使用明确指定项目，其次使用群默认项目，并检查真实发起人创建/执行权限及向群披露结果的权限。不满足或没有项目时，保存原请求进入 waiting_member，要求选择有权使用的项目；不擅自新建项目或使用 Agent 拥有者的项目。选择后恢复同一请求，最多创建一个根 WorkItem；子工作记录 parent/root 关系。v1 不新增“无项目群任务”的另一套权限模型，群内问答和文件方案仍不需要项目。

需求示例：“写一份登录方案.md”→群请求与附件；“创建任务并实现登录接口”→合法项目下的 WorkItem；“再把刚才方案安排开发”→原请求升级并关联项目。已有项目不可向全群披露时，只显示缺少授权的状态，不广播私有项目名称/产物。

### 4.2 群触发模式与纠错规则

GroupPolicy 定义三种模式：`mention_only` 只响应结构化 @及明确引用的既有工作；`auto` 对无 @的新输入执行路由；`suggest` 只显示候选与理由，由有权用户确认后创建负责人执行运行；只读路由推断可以先运行，不能调用执行工具。明确@在建议模式下也先确认，但不得改变被点名目标。模式在新消息事务中冻结版本；切换后不追溯重跑旧消息。普通人对人的 @在所有模式下只通知目标人。

群管理员设置模式，发起人可对自己的一次请求显式选择目标或拒绝建议，但不能覆盖群禁止调用的 Agent。纠错先改派当前请求；只有用户明确选择“保存为本群规则”才新增 RoutingRule。规则优先级：显式 @/本次指定 → 群规则 → 能力路由；规则目标每次重新检查成员、授权、在线和能力。不合法时停在待处理，不静默改派。规则可查看、编辑、撤销，记录命中次数和来源，不能外溢到其他群或用户私聊。

### 4.3 人类负责人、修改权与交付验收

GroupRequest 的负责人允许 human/agent。发起人、群管理员可邀请群成员认领或转交；受邀人接受后才成为负责人，拒绝则回到待分派。本人也可主动认领无主工作。人类负责人更新状态、附成果、请求协助都写同一请求事件；Agent 不替人生成接受/完成决定。项目任务沿用 WorkItem `member` 指派；群请求与项目任务保持单一映射，不建第二个不关联的任务。

权限矩阵：发起人可改自己请求的目标、停止、改派及验收；管理员可介入并留审计；负责人可更新进度、交付和邀请协助；其他成员可发消息和补充材料，但修改目标、取消及验收需要发起人或管理员确认。群管理员权限不能扩大项目资源访问或代替原工具审批。多人的修改以 expected_revision 条件提交，冲突显示两条主张与来源；原要求保持生效，直到有权者选择。发起人离群后，管理员只能处理群内可见工作；涉及发起人私有授权的执行应停止等待重新授权。

每个有交付要求的 GroupRequest 在负责人提交成果时进入 `in_review`，留下完成标准、文件/任务链接与交付 revision；发起人或明确指定的有权验收人接受、退回修改或重开。接受才标 `accepted`，退回创建新修订并保留旧交付与意见。对于 WorkItem 复用现有 `in_review` 和通知，但写入与 GroupReview 的状态映射必须原子提交；旧 `done` 不能被群 UI 误读成“用户已验收”。即时聊天问答无需强制验收，用户可把可交付请求升级为有完成标准的工作。验收/改派/取消请求用幂等键和 expected_revision；外部已完成副作用不因重开而重做。

### 4.4 群决定、产物版本与待我处理

群已确认决定采用显式“加入群决定”动作，保存原消息/材料引用、确认人、内容与版本；普通聊天、模型摘要和语音临时转写不能自动成为规则。管理员或有权确认人可修改/撤销，修改形成新版本，旧来源保留审计。上下文构造只检索当前成员可见、未撤销、来源仍可访问的决定；附件删除或群撤权使相关决定停止进入后续执行，必要时提示重新确认。

逻辑产物按版本保存，提交需要 `base_revision`。同版并行提交先保留两个候选，不自动覆盖被验收的版本；有权限者可以比较差异、指定接受版或发起人工合并。代码工作复用现有隔离 checkout，最终合并仍检查目标分支和资源版本；不能凭两条群消息的时间顺序自动覆盖代码。

待我处理整合现有 InboxItem 的任务通知与群新增 GroupActionItem。类型为提及、待认领、待答复、审批、待验收、冲突待决；其中提及默认只提示，后五类标为需要行动。唯一 `(target_user, source_event, action_type)` 防重，服务端按当前成员与资源权限过滤；完成/失权后关闭行动项，重连从持久事件恢复。通知按用户静音/订阅设置节流，审批和明确 @按既有紧急通知规则；不向整群反复发送催办。

## 5. 媒体实现

上传内容先保存到不公开的 conversation/workspace 路径；随机存储名、流式限额、MIME/文件签名检查、hash、校验归属后 finalize 并绑定消息。暂不做跨群全局去重，避免共享 blob 权限和删除语义复杂化。

| 输入 | 处理方式 | 必须展示的边界 |
|---|---|---|
| MD/TXT/代码 | 现有文本提取，段落/行号；Markdown 展示过滤可执行内容 | 不运行上传代码，编码或截断明确显示 |
| PDF | 逐页取文字；低文本覆盖页用 pypdfium2 转页图交有能力的视觉 Agent | 保留页码；加密/损坏明示；页图和文本各自覆盖情况 |
| DOCX/XLSX | 现有 python-docx；新增 openpyxl 只读解析，配 defusedxml、ZIP 展开限额 | 表格保存工作表/单元格；不执行宏或重算公式；说明公式与缓存值区别 |
| PNG/JPEG/WebP | Pillow 检查像素/缩放；原件留存，视觉输入带附件 ID | 只在已支持图像的 runtime adapter 传图；不以 OCR 文本冒充完整图像理解 |
| 语音文件/群录音 | FFmpeg 规范化音频，ASR 分段带时间戳，保留原声和转写修订 | 识别失败可重试；改写已派发转写不能悄悄重复执行 |
| 视频 | ffprobe 探测；FFmpeg 提取音轨与定时/场景帧；ASR + 图像理解合并时间线 | 无声视频仍读取画面；抽帧并非每帧理解，回答引用实际时间片段 |
| 未支持格式 | 安全附件上传/下载，不自动执行、解压或分析 | 明确“已保存，尚不支持内容解析” |

建议初始配额：一般附件 100MiB/个、每消息最多10个；图片20MiB且解码40MP；单份 PDF 200页；视频10分钟/100MiB、初次最多60帧；语音消息5分钟。超限在执行前返回可处理提示；页数/帧预算不足不能报告完整阅读。配额为待确认部署默认，不等于用户需求被删除。

视频可依据问题再提取局部时间段；无关帧不进入模型上下文。语音和视频上传后的原件均为群资源，派生转写/缩略图/摘要继承其 ACL。视觉理解复用声明并实际验证图像输入能力的 Agent/runtime；图片、扫描 PDF、无声视频的真实成功调用是发布门槛，缺该能力即该项未完成。

媒体处理在受资源限额的独立进程运行，ffmpeg 只接受受控本地文件及允许的协议，不接任意网络 URL；禁 shell 字符串拼接，限制时长/进程/输出量。PDFium 并行使用进程，不能多线程同时调用。大任务不占 FastAPI 请求线程。

## 6. 持续语音与打断

### 6.1 采集、识别、提交

浏览器点击“与 Agent 语音对话”后显式申请麦克风；页面显示收音/静音/处理中/播报中，退出立即停止 tracks。远程访问须 HTTPS/WSS；当前开发用 HTTP 局域网地址不能作为语音上线入口。

AudioWorklet 采集实际设备采样率音频，再按服务端协商转为 16kHz 单声道 PCM16；20–40ms 有序帧。服务端按 epoch/seq ACK，设置缓冲上限与背压，落后过多时提示暂停而不是无限堆积。群录音采用完整 MediaRecorder 容器上传；不能把每个 WebM blob 当成可独立解码的音频。

VAD 识别开始/结束，ASR 以有重叠的有限片段做增量转写；partial 只显示字幕，final 与轮次 ID 形成最终输入。建议约 1.2 秒静音进入候选结束、短修正窗口后提交；实际端点参数在资格验证时冻结。持续陈述中的停顿不天然等于新任务：可按“先听我说”进入积累状态，直到按钮或用户明确“开始执行”；客户端显示当前状态。

只有 final + commit 经服务端认证和去重后进入正常消息入口。高歧义的人名、日期、金额、执行对象先澄清；不能利用声纹代替账户身份或审批。多句独立需求可变成相关子任务；“刚才那个改成…”走同一 request revision。已开始的任务不会因新语音无声地回滚。

### 6.2 回复、播报、插话

文本由所选 Agent 正常生成；适合播报的完整短句排入 CosyVoice 流式合成，音频返回带 session/turn/response_epoch/chunk_seq。长代码、表格和路径以文字/文件交付，语音说明结果和下一步。播报内容与文字回复共用来源，不另调一个模型编造“语音答案”。

麦克风持续开启并请求浏览器回声消除/降噪；VAD 检测用户插话后浏览器立即停播、清空音频队列并发送 interrupt。服务端递增 response_epoch，取消旧 TTS 和纯回复生成；所有迟到音频按旧 epoch 丢弃。不能仅从文字里看见“停止”才停止播报。

打断播报与停止任务语义分开：普通插话暂停旧答复、接收新内容；“停止当前任务”或任务停止按钮才请求取消正在执行的工作。取消在工具安全检查点生效；已提交操作保留真实记录，结果不明标记待确认。麦克风物理回声不能只靠提示词处理，需要扬声器/耳机实测；不能通过永久关闭收音来假装实现可插话。

### 6.3 连接与身份

语音连接使用当前会话身份验证、Origin 白名单和同源策略；浏览器需要临时 ticket 时用已认证且受 CSRF 防护的 POST 换一次性短寿命 ticket，绑定 user/conversation/agent/session，不能把长期服务密钥放 URL。每次 commit/输出/恢复都重验权限。

断线显示“连接中断”；只重传未 ACK 且仍在有限恢复窗口内的音频，不重发已提交轮次。建议 30秒恢复缓冲；超过窗口保留可恢复草稿并提示重新说。后端重启无法恢复进程内音频时如实提示，已提交文本/任务从 MySQL 恢复。1分钟无连接关闭孤儿会话并释放资源；显式挂断立即关闭。

连续语音输入原件默认仅保存于受限临时缓冲/文件，结束后15分钟内清理，定期清理器1小时内回收崩溃残留；最终文字按会话保存。群语音消息及明确保存的语音回复按附件保存可播放。删除附件时同步失效派生索引与新上下文权限，异步删除原件/派生物；日志不留录音正文。

## 7. API 与事件合同（草案）

| 接口 | 行为 |
|---|---|
| POST `/api/chat/groups` | 创建群、成员和自动分派配置；只允许授予自己有权授予的调用范围 |
| GET/POST/DELETE `/api/chat/groups/{id}/members` | 查成员、邀请、移除；管理权在服务端校验 |
| POST/GET `/api/chat/groups/{id}/messages` | 群消息写入与分页：text、attachment_ids、mentions、reply_to、client_message_id；作者/调用主体不信任客户端字段 |
| PUT `/api/chat/groups/{id}/read`、GET `/api/chat/groups/{id}/unread` | 当前成员的个人已读游标与未读数，不共享给其他成员 |
| GET `/api/chat/groups/{id}/events` | 群专用 SSE；Last-Event-ID 回放，重验成员，不给其他群事件 |
| POST `/api/chat/conversations/{id}/attachments` | multipart 流式上传，验证限额/成员；返回 opaque ID和状态 |
| GET/DELETE `/api/chat/attachments/{id}` | 当前权限控制下载/删除；预览及 Range 请求同样鉴权 |
| GET `/api/chat/requests/{id}` | 接单进度、成员运行、任务、产物，不暴露私有工具原文 |
| POST `/api/chat/requests/{id}/reassign`、`/cancel` | 发起人/有管理权成员操作，expected_revision 并发控制 |
| PUT `/api/chat/groups/{id}/policy`、GET/POST/PATCH/DELETE `/api/chat/groups/{id}/routing-rules` | 管理群触发模式及群级纠错规则；修改需版本条件并记录作者 |
| POST `/api/chat/requests/{id}/claim`、`/accept-transfer`、`/submit` | 人类认领/接收转交、提交成果；同一请求与任务 ID 关联 |
| POST `/api/chat/requests/{id}/review` | 接受、退回、重开指定交付版本；验证 reviewer 与 expected_revision |
| GET/POST/PATCH/DELETE `/api/chat/groups/{id}/decisions` | 查询、显式确认、修订、撤销有来源的群决定 |
| GET `/api/chat/action-items` | 本人可见的待我处理，聚合任务 InboxItem 与群行动项 |
| POST `/api/chat/conversations/{id}/voice-sessions` | 指定 Agent、声明录音/保留策略，返回 session与短期连接授权 |
| WS `/api/chat/voice-sessions/{id}/stream` | PCM帧、ACK、partial/final、commit、interrupt、audio chunk、暂停/恢复/关闭 |

旧发送接口先保留，内部复用已鉴权的 admission；不要求所有旧客户端同时迁移。新增事件包括 member.changed、message.created、media.progress、request.assigned、request.waiting、request.finished；消息和事件事务提交后再发。音频临时帧不写 ChatEvent，最终轮次和工作状态写持久事件。

## 8. 状态、恢复与预算

### Redis 群消息加速与一致性

群消息先取得同一群 Conversation 行锁，再在 MySQL 同一事务写 Message 与 ChatEvent，提交后按群/工作区命名空间更新 Redis 最近消息与逐人未读读缓存，并用 Pub/Sub 唤醒 SSE。所有影响群消息呈现或未读的后续写入也须遵循同一事件分配锁，防止较小事件 ID 晚提交后被游标越过。读接口先完成当前工作区/群成员鉴权并核对 MySQL 最新群事件水位及个人已读游标，才可命中相同水位的缓存；这样写入提交后缓存更新失败也不会返回旧页。消息编辑、删除及会改变呈现的媒体状态更新也必须同事务写事件。消息页键至少含 workspace、conversation、before/after、方向、limit、群事件水位、群成员版本和格式版本；未读键另含当前用户与已读游标。移除成员、编辑删除消息、附件失效、已读提交时立即失效相关缓存，推送前再次检查权限。

缓存容量与 TTL 有界，不存运行时凭据。未命中或 Redis 不可用时从 MySQL 读并回填；Redis 故障不阻断发消息。Pub/Sub 不保证离线补发，也可能在“查空→订阅”窗口丢通知，因此 SSE 始终保留有限超时的 MySQL 补查，重连按 MySQL ChatEvent.id 游标回放；Redis 等待不阻塞异步事件循环。复用现有 redis-py 依赖，不把 Redis 作为群任务队列或唯一消息存储。实现前后按相同负载测量延迟与正确性。

群请求：collecting → preprocessing → routing → `suggested`（建议模式等人确认）/queued → running 或 `waiting_member`（人类认领/答复）/approval → `in_review`（有成果的工作）→ accepted 或 returned→running；另有 failed/cancelled/needs_attention。clarify 是 waiting_member 的原因；材料/闲聊允许 no_action 终态。纯问答可直接 completed，不伪装为人工已验收。

媒体：uploaded → queued → processing → ready/partial/failed/deleted；只在原始材料版本未变且当前租约有效时提交派生结果。

语音：connecting → listening ↔ processing/speaking → interrupted/listening；disconnected 可按 session epoch 恢复，ended 不复活；输入收音与输出播报用两个独立状态，不能单一互斥状态阻止插话。

claim 和最终写入均带租约代次；消息创建、接单和节点执行具有独立幂等键。取消先落库，子运行领取/工具执行/结果发布前检查。媒体和纯分析可安全重试；工具副作用需既有执行收据或人工确认。群删除/成员退出/凭据撤销与发布竞态需要独立 MySQL 测试。

## 9. 界面行为与技术边界

会话中心提供单聊/群聊入口，群列表显示名称、成员摘要、未读、@我；群标题区管理成员和自动接单状态。每条消息保留作者、引用、附件、任务状态，Agent 内部推理不作为群消息公开。

接单卡以人能理解的描述显示“交给谁、做什么、缺什么、怎么停”；多 Agent 长讨论可展开，但各成员的回复仍能直接找到。文件解析状态与执行状态分别显示，避免上传完成被当作理解完成。

群设置显示触发模式与路由规则；工作卡允许人认领、接受转交、交付、验收或退回，并显示版本冲突。群详情呈现已确认决定及来源；“待我处理”汇集个人行动，区分一般 @提醒和需要本人处理。状态文案必须区分“Agent 已提交”与“人已验收”。

输入框支持结构化 @、拖放文件、录音试听/发送；单聊提供持续语音按钮，语音面板显示目标 Agent、实时字幕、静音、打断/停止任务、挂断和文字输入。群内语音消息默认不自动播放给所有人。页面无障碍要求见 AC28。

人 @人仅产生提及通知和消息定位，不自动由 Agent 代答；Agent @人等待工作所需信息时使用 ask_member 建立恢复关系。持续语音归属目标 Agent 单聊，不自动将私聊音频/文本广播至群；从群成员入口跳转单聊时明示会话位置。

## 10. 实现顺序与每批退出条件

1. **能力资格验证**：群运行时隔离与真实模型调用、真实图像 adapter、ASR/TTS 中文准确率/延迟、回声与打断、HTTPS 移动浏览器；锁定版本/权重/硬件和配额。若本机不达标，提出明确资源方案，不删语音/视频要求。
2. **群数据与权限**：扩展模型、兼容迁移、成员、发送者、逐人状态、API/SSE及撤权；两浏览器真实互发与旧私聊回归通过。
3. **点名与协作**：群调用授权、caller传播、group_request/ChatRun 子节点、Agent间协作、人类认领/转交、等待人恢复、取消和去重通过。
4. **自动分派与协作规则**：三种触发模式、能力过滤、严格结构化路由、群级纠错、材料/补充/新任务关系、交付验收、行动项；冻结路由集和冲突/重启/失败用例通过。
5. **附件和视频**：所有声明格式真实解析、源位置引用、输入到执行器可追踪、产物回群和删除清理通过。
6. **语音交付**：群录音、持续收音、最终轮次提交、流式播报、打断、连续改口、断线恢复及保留策略通过。
7. **同版本总验收**：UAT 全矩阵，包括群决定、产物并发冲突和待我处理，真实人/Agent、浏览器/运行时和故障场景；不拿上一批的旧版本证据替代。

上述为依赖批次，不是已批准的可执行 TASK；正式任务需在设计审阅和 CodeKit 门禁后补 write_files、verify、迁移回滚和自动化范围。

## 11. ADR 摘要、风险和迁移

- ADR-GC1（建议）：Conversation 增加 kind、群成员及独立调用主体，旧 owner ACL 保持；代价是要检查所有会话读写/恢复路径。备选另建全套群消息存储重复度较高。
- ADR-GC2（建议）：MySQL 持久群请求与事件，单实例 REST/SSE；备选独立消息队列/聊天服务暂不引入。超过已验单实例容量时再设计 relay，不宣称天然多副本实时广播。
- ADR-GC3（建议）：ASR/Agent/TTS 解耦，语音轮次最终提交才执行；成本是端到端延迟与打断协调，需要专用资格验证。

| 风险 | 应对 |
|---|---|
| 群调用错用 owner 身份泄漏私有数据 | caller、成员、资源与披露权限分别保存并在运行和发布时检查 |
| SQL唯一约束/旧worker使多Agent子运行失败 | 保留旧unique，新增群source/node键和显式分支，覆盖恢复/取消/迁移回归 |
| ASR误识别、背景回声产生错误任务 | partial不执行、最终修订、歧义澄清、回声处理与真实设备测试 |
| 多Agent循环与重复副作用 | 根请求预算、结构化转交、节点幂等、租约fencing与执行收据 |
| 大媒体阻塞API或耗尽磁盘 | 私有流式上传、配额、进程隔离、持久队列与清理重试 |
| 本地语音模型硬件不足 | 第一批测端到端延迟及并发；部署条件不满足就保留未通过状态 |
| 群增量迁移影响旧数据 | expand后回填direct作者/个人状态；功能开关渐进启用；不原地删除旧字段 |

回滚先禁用群新写入并排空/取消工作，保留消息附件；回退到不能理解 group 的旧程序前，必须隔离群路由和worker查询，不把 group 行当私聊。结构降级只有在确认不删除已产生群数据时执行，否则保留扩展表；迁移前备份/恢复在隔离 MySQL 演练。

## 12. 官方依据与待冻结项

检索日期：2026-11-30。来源说明技术能力，不说明本项目已实现或达到该产品指标。

- [MDN getUserMedia](https://developer.mozilla.org/en-US/docs/Web/API/MediaDevices/getUserMedia)：麦克风权限与安全上下文。
- [MDN AudioWorklet](https://developer.mozilla.org/en-US/docs/Web/API/AudioWorklet)：独立音频处理线程。
- [faster-whisper](https://github.com/SYSTRAN/faster-whisper)：CPU int8、时间位置、集成 VAD；增量收音仍需本项目实现。
- [CosyVoice](https://github.com/QwenAudio/CosyVoice)：中文与流式语音合成能力；官方延迟不能直接作为本项目延迟。
- [FFmpeg](https://ffmpeg.org/ffmpeg.html)：音视频处理；[pypdfium2](https://pypdfium2.readthedocs.io/en/stable/python_api.html)：PDF渲染及线程限制。
- [openpyxl](https://openpyxl.readthedocs.io/en/stable/)：表格解析及XML防护建议；[Pillow](https://pillow.readthedocs.io/en/stable/reference/Image.html)：图片处理。
- [bubblewrap](https://github.com/containers/bubblewrap)：构建受限文件系统及进程/网络环境；不是自带完整安全策略，需要本项目明确挂载和代理合同。
- [Slack Agent sessions](https://docs.slack.dev/ai/agent-sessions/)：工作状态和停止入口；[飞书 aily](https://aily.feishu.cn/hc/1u7kleqg_uv8vbhxz)：触发与回复位置；[AutoGen终止条件](https://microsoft.github.io/autogen/stable/user-guide/agentchat-user-guide/tutorial/termination.html)：协作终止/交人参考，不引入该框架作为必需依赖。

待冻结：用户审阅建议默认值、语音本地部署资源、版本及模型能力基线、性能和媒体配额。不得通过降低指标把失败测试改记为通过；变更需留决策记录。

未来可沉淀：会话访问谓词、统一媒体引用、授权主体与展示身份区分、语音最终轮次提交合同；本轮仅设计，尚无可复用实现产物。

# T12 一对一持续语音前端接线预审（只读）

当前不修改 ConversationCenter、ChatWindow 或 chat store；等待 T11 资格结果与 T12-1 会话协议。以下是最小接线方案，不表示持续语音已实现。

## 可复用能力

- `frontend/src/components/ChatWindow.tsx` 已有 `conversationId/agentId/readOnly/agent` 和 `extraHeader` 插槽；消息流、运行状态、停止任务按钮继续复用。组件同时被项目/Agent 详情复用，语音入口须显式启用，不能默认在所有调用方出现。
- `frontend/src/stores/chat.ts` 的 `createConversation/loadMessages/pollMessages` 以及现有 SSE 提示刷新可复用；语音最终轮次落库后回读已有消息 ID，无需另一套文字消息列表。
- `composeBlockReason` 复用会话归档及 Agent 停用门控；服务端仍独立校验 owner/workspace/direct 会话与 Agent。
- 本批 GroupVoiceRecorder 可复用设备释放、权限错误和试听经验；其完整 WebM 容器方案仅适合群录音附件，不能直接替代持续 PCM 会话协议。

## 最小前端边界

1. 新 `VoiceSession.tsx` 管理连接、收音、静音、字幕、播放、断线、挂断状态；仅接收明确的 user/workspace/conversation/agent 身份，不从群会话推断目标。后续在 ConversationCenter 的单聊分支使用现有 extraHeader 插槽放入口；必要的面板采用独立对话框，保留原聊天输入草稿。此接入点待主代理协调共享文件后再修改。
2. 新 `voiceAudio.ts` 加 AudioWorklet 工作脚本，真实设备采样率重采样为协商的 16kHz/mono/PCM16，20–40ms 帧。请求回声消除/降噪；有界缓冲、ACK 水位和背压暂停，不能无限保存麦克风音频。
3. 播放队列以 session/turn/response_epoch/chunk_seq 校验。用户插话先在本地即时停止所有已排程音源、清队列并失效旧 epoch，再发 interrupt；后端 ACK 不能决定客户端何时停声。
4. 挂断、切身份/工作区/会话/Agent、组件卸载和失权时清 AudioWorklet、AudioContext、tracks、播放队列、定时器、WS 与临时音频。暂存只放有界内存；不把原始语音写 localStorage/sessionStorage。

## 必须先冻结的服务合同

- 已认证创建 session 的 endpoint、当前 direct/Agent 资格与只读失败原因；WS Origin/鉴权或一次性短 ticket，不能暴露长期密钥。
- hello/resume 协商采样格式、帧上限、session epoch、ACK seq、允许重传窗口；重启丢失音频时明确不可恢复状态。
- partial/final 的 turn_id 与 revision，唯一 commit/commit_ack；已提交轮次恢复只取 message/run ID，不再次执行。
- audio chunk 的格式/采样率/序号/response_epoch；interrupt ACK 与“停止任务”两个控制语义分开。
- 资格失败、队列繁忙、模型缺失、超时、会话过期和撤权的稳定 reason_code；前端禁止把 available/dependencies_ready 当成可用的低延迟语音。

## 已知接线风险

- 现有 `useChat.sendMessage` 是普通 POST `/api/agents/{id}/chat`，没有 voice turn 幂等键。不能在收到 ASR final 后直接调用它：断线重放会重复执行。最终提交应由 T12-1 唯一事务负责，前端以 commit_ack 的 message ID 同步列表。
- 现有 `stopRun` 会调用停止运行并可能恢复/删除未处理消息。插话只打断播报不能借用该方法；显式停止任务才能走对应运行取消语义。
- 当前 `speech_service.py` 是有限片段适配：ASR 接受 16kHz mono PCM16 WAV、最多 60 秒；TTS 返回完整 WAV，health 仍 `qualified:false`。尚无浏览器可接的 WS/增量字幕/流式 TTS 合同；不能把每帧 PCM 或每个 MediaRecorder Blob 单独当成一次服务输入。
- DESIGN 曾写 CosyVoice，当前实现使用本地 Piper WAV。需以最终资格和协议冻结实际能力；前端可排队播放完整句段，但不得把它宣传为已通过流式低延迟资格。
- 浏览器自动播放必须在用户点击入口后恢复 AudioContext；远程须 HTTPS/WSS。麦克风持续开启的插话与扬声器回声需要真机测试，模拟麦克风不能替代。

## 最小验收矩阵

- 权限拒绝/设备断开/切会话/挂断后无活跃 tracks、WS、音源或定时器。
- 48kHz→16kHz 重采样样本数量/时间与有界缓冲，ACK 丢失/乱序/断线重连不无限堆积。
- partial 不提交；同 turn/revision final+commit 重发只出现一条用户消息和一次执行。
- 插话本地立即静音且迟到旧 epoch 音频永不播放；普通插话不会取消已启动任务。
- 群成员入口跳到明确单聊后才可呼叫；声频、字幕不广播群。
- 字幕、静音、先听我说/提交、停止任务、挂断各有可见状态及键盘操作；桌面/390px 可用。
- 浏览器协议夹具与 fake mic 可覆盖机械行为；真实中文 ASR、语音回答、真人插话/回声/延迟另做 UAT，不能用 stub 代替。

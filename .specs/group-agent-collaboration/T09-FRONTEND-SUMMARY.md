# T09 群附件发送与展示

本片接入已有真实群附件接口：用户选择文件后上传，上传完成后可和正文一起发送，也可发送纯附件消息；其他当前群成员看到文件卡、下载入口，以及 PNG/JPEG/GIF/WebP 图片预览。PDF、Markdown、音频和视频作为文件发送/下载，本片不包含解析、转写、录音或持续语音通话。

## 实现边界

- `frontend/src/components/chat/types.ts`：附件元数据、上传条目及 `attachment_ids` 草稿类型。
- `frontend/src/stores/chat.ts`：复用原群请求鉴权/身份隔离；FormData 请求不设置 JSON Content-Type，让浏览器生成 multipart boundary。
- `frontend/src/stores/groupChat.ts`：上传、取消、失败重试、附件删除；最多 10 个附件，图片 20 MiB、其他文件 100 MiB 的前置检查；仍由后端最终校验。账号/群切换中止本地上传，迟到响应不恢复旧文件。
- `frontend/src/components/chat/GroupComposer.tsx`：文件选择、上传/失败状态、取消和重试；未完成上传时禁止发送；发送结果未知时冻结附件集合。
- `frontend/src/components/chat/GroupAttachments.tsx`：文件卡与图片预览；只接受同源、当前群、对应附件 ID 的下载路径，不嵌入 SVG/HTML/PDF/音视频活动内容；预览失败保留下载入口。
- `frontend/src/components/chat/GroupChat.tsx`：消息附件展示和上传控件接线；引用纯附件消息时显示文件名。
- `frontend/src/components/chat/group-chat.css`：复用现有设计 token 和群消息层次，限制上传列表和图片高度。
- `frontend/src/__tests__/group-attachments.test.tsx`：11 项专项测试。

没有修改 backend、TASK、App 或旧私聊 ChatWindow。上述文件此前已有其他批次增量，本片在其基础上修改，没有回滚既有代码。

## 可靠性

附件 ID 随消息草稿和原 `client_message_id` 一起写入已有账号/工作区/群隔离的 sessionStorage。消息发送失败后重试复用相同 ID 集合和消息 key；刷新/重新进入先和已提交消息对账。明确放弃未知结果草稿时清除本地附件集合，不删除可能已经绑定的服务器附件。

未发送、尚未提交消息的本地文件选择不跨整页刷新或切群保留；未知上传响应或中断请求可能留下尚未绑定的服务器文件，由已有后端过期清理处理。上传完成后主动移除会请求 DELETE；清理失败会提示，文件仍从当前待发集合中移除。File 对象不写 sessionStorage。

## 验证

初始 RED：2 项失败，分别为缺少上传 store 动作和文件选择入口。实现后，分批验证结果如下：

| 检查 | 结果 |
| --- | --- |
| 附件专项 `group-attachments.test.tsx` | 11/11 |
| 原群消息 `group-messages.test.tsx` | 23/23 |
| 群成员 + 私聊 store | 28/28 |
| `chat-request-isolation.test.ts` | 5/5 |
| `npm run typecheck` | exit 0 |
| 本片 7 个 TS/TSX 文件定向 ESLint | exit 0 |
| `npx vite build --outDir /tmp/agentflow-t09-frontend-build` | exit 0，1m9s |

专项覆盖 FormData、纯附件发送、上传失败重试、取消与迟到结果、账号切换、大小/数量限制、附件草稿同键恢复、撤权、只读失败草稿、图片回退、各类文件下载卡、危险/跨群 URL 拒绝和纯附件引用。

原群消息 23 项的最终通过记录位于合并测试日志；该轮新增引用测试因 mock 返回同步 Response 而失败，修正为 Promise 后附件专项 11 项单独通过。此修正仅涉及测试夹具，未改变产品实现；这里的 67 项是分批有效证据，未声称一次命令全量执行。

## 真实页面验收

使用真实 FastAPI、真实 Vite/React 完整 App、Chromium 和随机隔离 MySQL，没有浏览器 API 夹具或依赖覆盖。5 项验收通过，页面异常和非预期 HTTP 错误均为 0：

1. Alice/Bob 真实登录，页面建群并邀请。
2. Alice 从实际文件 input 选择 Markdown、PDF 和 PNG，完成 3 次真实 multipart 上传并发送空正文附件消息。
3. Bob 实际浏览器下载 Markdown，文件名和下载字节匹配；PNG 图片解码成功（`naturalWidth > 0`）。
4. Bob 整页刷新并重进群，消息仍为 1 条、附件仍为 3 个；390px 无横向溢出，文件卡和发送控件可用。
5. Alice 移除 Bob 后，Bob 对上述三个附件的下载均返回 404。

实际服务地址：FastAPI `http://127.0.0.1:51751`、Vite `http://127.0.0.1:54981`。随机 schema `af_test_1401028_683c50aad7` 已删除，所有子服务已关闭，上传目录位于临时目录并已清理。本次未重新执行此前已通过的 Redis 故障/SSE 完整链路。

证据位于 `evidence/T09-ui-e2e-*`：`result.json`、`environment.json`、后端/浏览器日志、`desktop.png`、`mobile.png`、`uploaded.png`、`members.png`。可复现脚本为该目录的 `T09-ui-e2e-runner.py` 与 `T09-ui-e2e-browser.cjs`，要求显式提供 `AGENTFLOW_TEST_DATABASE_URL`，只创建随机隔离库。

真实浏览器只覆盖上述三类文件的正常流程和撤权。音频/视频文件卡、上传取消/失败、未知发送结果恢复为前端定向测试证据；真实网络故障下附件发送恢复、所有音视频格式和大文件设备兼容仍待后续专项，不能据此宣称完整多媒体或语音能力已验收。真实页面证据采集后仅补充了纯附件引用文件名、附件按钮上限提示和隐藏 input 的 Tab 顺序；这些最终增量已有定向测试、类型/lint/构建验证。

## 独立复核修正：已发送附件删除同步

复核发现原实现只订阅新消息/已读事件，5 秒轮询也仅使用新消息游标，所以已加载旧消息里的图片和下载入口在服务端删除附件后不会更新。本片已修复：

- `groupChatEvents.ts` 订阅 `attachment.deleted`，保留原事件水位和跨群/重复事件过滤。
- `GroupChat.tsx` 把合法删除事件交给 store，重连时强制复核已加载附件。
- `groupChat.ts` 立即标记删除，并保留本次群视图的删除标记，阻止迟到旧响应恢复入口；事件水位变化或重连时，使用现有已鉴权消息分页接口逐条回读已加载附件消息，包括旧历史页，每批最多 4 个并发请求。稳定水位不重复回读。
- 历史页若在复核过程中迟到，递增历史版本并使下一轮继续复核，避免刚加载的旧附件漏检；回读失败不推进校验水位，下一轮继续恢复。
- `GroupAttachments.tsx` 显示明确“已删除”状态，不保留图片节点或下载链接。

新增 `frontend/src/__tests__/group-attachment-deletion.test.tsx`。初始 3 项 RED；随后额外精确复现“旧历史页/删除复核交错”的 1 项 RED，修复后最终 **7/7 GREEN**。首轮原附件 11 项及群消息 23 项同时通过。最终 typecheck、定向 ESLint 均 exit 0；构建到 `/tmp/agentflow-t09-delete-build`，exit 0，21.86 秒。日志为 `evidence/T09-delete-{red,race-red,green,final,typecheck,lint,build}.log`。

真实浏览器专项 **5/5 GREEN**，无页面异常或非预期 HTTP 错误：

1. 真实 Alice/Bob 登录、建群和邀请。
2. 创建含 3 个附件的消息，再发送 55 条后续消息；Bob 点击加载历史，读到最新 50 条之外的旧附件消息，共加载 56 条。
3. 在线删除图片：收到真实删除 SSE 帧后旧预览和下载入口消失。
4. 关闭 Bob 的真实 SSE TCP 并令其离线，期间删除第二张图；恢复网络后旧消息的入口消失，实际建立新 SSE 连接。
5. 禁用浏览器 EventSource 模拟无 SSE 环境，重载并加载旧历史；删除 Markdown 后由真实 5 秒轮询发现水位变化并回读旧消息，最终三个附件均显示“已删除”。

该专项 FastAPI `http://127.0.0.1:42373`、Vite `http://127.0.0.1:42707`，随机库 `af_test_1550938_610f1ea3e5` 已删除，子服务已关闭。`evidence/T09-delete-e2e-{result.json,environment.json,desktop.png,mobile.png}` 为主要证据，配套 runner/browser 脚本可复现。没有修改后端。本专项真实页面后补的历史页竞态已用精确单元测试验证；没有声称真实浏览器覆盖所有网络交错。

按主代理要求，后端 SSE 改为持久异步 Redis 订阅并合并成员/事件读取后，又复跑原真实联调 **12/12 GREEN**：403 条群请求/响应记录、16 条 SSE 帧，异常为 0；覆盖真实 TCP 重连、Redis 停服 SQL/SSE 回源、撤权后的新请求拒绝与旧流不泄漏。最新结果为 `evidence/T04-2-real-e2e-result.json`，之前的通过证据已冻结到 `evidence/T04-2-real-e2e-frozen-before-sse-update/`。

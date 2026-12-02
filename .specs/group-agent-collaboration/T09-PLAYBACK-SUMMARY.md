# 群附件原生音视频回放

GroupAttachments 对当前群、未删除且地址校验通过的 audio/video 附件显示原生 controls，`preload="metadata"`，不自动播放。视频使用 playsInline，继续保留明确下载入口。音频标识“音频未转写”，视频标识“视频未分析”；本批不包含 ASR、视觉分析或持续语音。

播放器只接同源、当前群和对应附件 ID 的受控下载 URL。附件删除、地址失效、父层因群撤权清空消息或离开群时，捕获原媒体元素并暂停、清除 src、终止未完成媒体加载，随后卸载。媒体加载/解码失败也卸载播放器，保留下载及错误提示。复用已有 SSE 删除更新和失权清消息机制，没有改 backend、store 或 GroupChat。

文件：`GroupAttachments.tsx`、`group-chat.css`、新 `group-media-playback.test.tsx`、原 `group-attachments.test.tsx` 中一条过时断言、本 SUMMARY 与 `evidence/T09-PLAYBACK-*`。

## 专项验证

- 初始 RED 5 失败/1 通过；新增回放 6 项及删除 7 项 GREEN。附件旧回归 10 项通过，原“禁止audio/video”断言与新需求冲突，改为禁止 iframe/object/embed、确认仅原生受控播放器后定向 1/1 GREEN。合计 24 个用例验证通过，未重复已通过长链路。
- `npm run typecheck`、目标 ESLint、`vite build --outDir /tmp/agentflow-group-media-build` 均 exit 0。
- 实际播放验证用 ffmpeg 生成的纯合成三秒 Opus/VP8 WebM，无真人音频或敏感视频。首轮本地文件路径上传时，浏览器按 .webm 扩展名把音频也声明为 video/webm，夹具期望失败；随后明确 File 的 audio/webm MIME（与现有录音组件一致），仍上传真实 WebM 字节并经真实后端内容检测。此为夹具文件类型修正，不是后端或播放器绕过。

真实浏览器发现 StrictMode 副作用重挂后 src 被清理却未恢复，形成 0:00 无请求的实际故障。补 StrictMode 精确用例 1 RED 后，effect setup 恢复受控 URL；真实卸载仍停止并清除。回放专项最终 7/7 GREEN，累计 25 个不同用例验证。故障截图与日志冻结在 `evidence/T09-PLAYBACK-strict-red-*`。

真实 FastAPI/MySQL/Redis + Chromium 最终 **5/5 GREEN**（不是 API fixture）：实际上传并发送 Opus 音频 30,025 字节及 VP8 视频 38,131 字节；两个播放器成功读取元数据、起始不自动播放、点击后 currentTime 前进且视频尺寸 320×180；390px 无横向溢出；Alice 删除正在播放的音频后 Bob 原元素暂停、清 src、卸载；移除 Bob 后其正在播放的视频停止、清 src、卸载，后续下载 404。零 pageerror、零意外 HTTP 错误。

证据 `evidence/T09-PLAYBACK-real-e2e-result.json`、`*-environment.json`、`*-playing-desktop.png`、`*-playing-mobile.png`。隔离 schema `af_test_2147098_8e6102114f` 已删除；FastAPI `127.0.0.1:33317`、Vite `127.0.0.1:40669`、Redis `127.0.0.1:48469` 均已退出。未选择生产库，也未调用真实模型。

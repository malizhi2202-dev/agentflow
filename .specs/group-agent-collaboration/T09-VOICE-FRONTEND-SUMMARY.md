# 群语音附件录制首批

范围：在现有群聊输入器增加点击开始/停止录音、试听、取消、确认添加到群消息。确认后复用现有 File → 附件上传 → attachment_ids 消息发送链路，未修改后端或 store。录音和试听期间不能误发已有文字；取消后文字草稿保留。

录制最长两分钟。停止、取消、切到工作标签、浏览器页面进入后台、组件卸载以及权限请求迟到时，都会释放麦克风；试听对象 URL 在取消/添加/卸载时回收。权限拒绝和设备错误显示可重试提示，不回显底层错误细节。不支持 MediaRecorder 的浏览器仍可使用上传音频文件入口。浏览器生成的 MIME codecs 参数在上传前去除，保留实际音频类型，兼容现有文件内容检测。

试听标识“录音未转写”，消息中的音频附件标识“音频未转写”。本批没有 ASR、语义理解、语音回复、持续语音对话或插话打断；不是单 Agent 实时语音通话交付。

## 文件边界

- `frontend/src/components/chat/GroupVoiceRecorder.tsx`：录音生命周期、设备释放和试听。
- `frontend/src/components/chat/GroupComposer.tsx`：录音入口、待确认录音发送门控、复用 onFiles。
- `frontend/src/components/chat/GroupChat.tsx`：只增加 active 标签状态传参，保留已有聊天子树及已读门控。
- `frontend/src/components/chat/GroupAttachments.tsx`：音频未转写标识。
- `frontend/src/components/chat/group-chat.css`：沿用已有颜色/间距的录音控件样式。
- `frontend/src/__tests__/group-voice-recorder.test.tsx`：生命周期和误发送专项。
- 本 SUMMARY 及 `evidence/T09-VOICE-*` 验证脚本/证据。

## 验证

- 录音专项 11/11：权限拒绝重试、停止即释放、确认前不上传、迟到权限取消、切工作、重复录音、卸载、错误释放、不支持提示、两分钟上限、浏览器后台、文字发送门控（部分同用例覆盖多个断言）。
- 相关附件 11、工作卡 2、群消息 24，共计 48 项通过。保留原先工作卡/来源定位和附件删除的真实验证证据，没有重跑附件长链路。
- `npm run typecheck`、目标 ESLint、`vite build --outDir /tmp/agentflow-group-voice-build` 均 exit 0；构建 55.52 秒。
- 浏览器后台释放专项先 RED：`expected stop 1 times got 0`，增加 visibilitychange 清理后 GREEN。最初整个录音测试的首次 RED 是 JSDOM 缺少 createObjectURL 的夹具问题，已修正；不将其当成产品缺陷证据。

真实浏览器验收 5/5 通过，pageerror 与非预期 HTTP 错误均为零。使用随机 MySQL schema `af_test_1897199_ff1a74c25a`、真实 FastAPI `http://127.0.0.1:34697`、Vite/React `http://127.0.0.1:51099`、Redis `127.0.0.1:45873` 和完整 Chromium 的 fake microphone；不使用真实人员音频或付费模型 API。已停止隔离服务并删除随机 schema。

浏览器覆盖：真实权限拒绝后允许重试；录音取消不上传且 MediaStreamTrack 全为 ended；重复录音并切工作页释放设备；停止后音频可解码试听，桌面/390px 无横向溢出；录音经真实内容检测上传为 audio/webm，再以纯附件消息发送，Bob 可下载。确认只有一次上传、一次消息 POST，消息显示“音频未转写”。

首轮 chrome-headless-shell 返回 NotSupportedError，改用已安装完整 Chromium 后能区分真实浏览器权限拒绝/允许；该环境失败已冻结为 `evidence/T09-VOICE-headless-environment-*`，不作为产品 RED。

- [真实结果](evidence/T09-VOICE-real-e2e-result.json)
- [隔离环境及清理](evidence/T09-VOICE-real-e2e-environment.json)
- [桌面试听截图](evidence/T09-VOICE-real-e2e-preview-desktop.png)
- [390px 试听截图](evidence/T09-VOICE-real-e2e-preview-mobile.png)
- [390px 已发送音频](evidence/T09-VOICE-real-e2e-sent-mobile.png)
- [可复跑启动器](evidence/T09-VOICE-real-e2e-runner.py)
- [真实浏览器脚本](evidence/T09-VOICE-real-e2e-browser.cjs)

浏览器验证使用模拟麦克风而非真人说话；Safari/移动设备真实麦克风兼容性、ASR、音频语义理解、实时语音通话仍待后续验收。

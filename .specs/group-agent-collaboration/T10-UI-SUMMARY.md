# T10 群决定界面

资料页现在可查看群决定，群主/管理员可创建、编辑和撤销；普通成员只读。复用现有 groupRequest、群成员状态、已加载群消息、GroupAttachments 与来源定位，未修改后台、私聊或 T14 文件。

创建需要明确选择来源消息；含附件消息必须再选择绑定于该消息的确切附件。正文 1–4096 字，修改保留来源，撤销保留历史。卡片展示确认人、修订、来源消息/附件及有效/失效/撤销状态。列表 include_inactive=true，5 秒刷新并提供历史分页；附件删除的 SSE 状态可立即隐藏下载，后台下一次权威查询确认 invalidated。失效/撤销卡保留审计正文与来源记录，不再展示播放器或下载。

只有当前群 owner/admin 显示写操作。操作携带 revision（修改/撤销）与 operation_id；编辑/撤销使用打开编辑器或确认提示时的版本，不自动采用轮询更新后的版本。409 回读新记录，重新编辑或确认。迟到读响应、切账号/群/工作区/成员代次的旧响应不写入新组件。资料页保持聊天草稿、提及和录音 active/未读门禁。

## 未确认结果与存储

提交前将必要 payload 和 operation_id 按 user/workspace/group 保存于 sessionStorage；存储失败则不发送。刷新/切页后恢复待确认操作，只可使用同 key 重试，不能改动已发送正文。切账号或登出清理其他账号的待确认操作。用户显式放弃前提示原操作可能已提交、重新创建可能重复。存储只保存当前浏览器会话的必要决定内容，不包含凭据。

## 文件

- `frontend/src/components/chat/GroupDecisions.tsx`
- `frontend/src/components/chat/GroupDecisions.css`
- `frontend/src/components/chat/GroupChat.tsx`：仅资料标签、挂新组件、隐藏聊天体条件
- `frontend/src/__tests__/group-decisions.test.tsx`
- `frontend/src/__tests__/group-messages.test.tsx`：新增资料页草稿/未读门禁专项
- 本 SUMMARY 与 `evidence/T10-UI-*`。

## 验证

初始 RED 为尚缺组件导致测试导入失败；组件落地后 7/7 GREEN。另补撤销确认期间后台版本变化，精确 RED（错误提交新 revision 2，预期打开时 revision 1），修复冻结确认版本后最终 **8/8 GREEN**。资料页切换草稿/提及/未读专项 **1/1 GREEN**，其余 24 条聊天测试未重复跑。

最终 `npm run typecheck`、目标 ESLint、Vite build 均 exit 0；构建 14.50 秒，产物 `/tmp/agentflow-group-decisions-build`。

真实 MySQL + FastAPI + Redis + Vite/React + Chromium **8/8 GREEN**，没有 API 响应 mock、假模型或模型执行：

1. 后端真实 POST 已返回 201 后，代理层主动断 TCP 响应；刷新页面恢复 pending，同 operation_id 双击重试只发一次并返回 200，数据库仍只有一条决定。
2. Bob 成员只读无写按钮，强行 POST 403。
3. 另一窗口修改后，旧编辑器 PATCH 409，界面刷新新正文，不重发旧内容。
4. 编辑成功，原操作 replay 200。
5. 真实上传 MD 并绑定群消息，必须选确切附件才能确认，决定卡提供授权下载。
6. 删除附件后决定 invalidated、移除下载，保留审计内容。
7. 明确撤销后历史仍可查看。
8. 从决定卡定位原群消息。

桌面 1440px 与手机 390px 截图已检查，无横向溢出；零 pageerror、零意外 HTTP 错误。证据 `evidence/T10-UI-real-e2e-result.json`、`*-environment.json`、`*-decisions-desktop.png`、`*-decisions-mobile.png`、`*-invalidated-mobile.png`。隔离 schema `af_test_2385480_f99ff4bb76` 已删除，FastAPI `127.0.0.1:36571`、Vite `127.0.0.1:35665`、Redis `127.0.0.1:55757` 已退出，未选择生产库。

## 本批边界

来源选择只列已加载消息；更早消息需先在群聊加载历史。决定页提供群内显式确认记录，没有把决定注入 Agent 私有记忆，也没有宣称完成“待我处理”聚合页。Agent grant 撤权重授的来源代次约束使用后台 T10-1 已冻结的 9/9 证据，本批不重复后台测试。

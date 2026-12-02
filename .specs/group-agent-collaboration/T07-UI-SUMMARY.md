# T07 群策略、路由与规则设置前端

成员管理页新增可展开的“群协作设置”，复用现有卡片、颜色与间距。三块独立保存：仅点名/自动分派/先建议后确认；路由 Agent 与每消息判断预算；分派规则创建、修改和确认撤销。普通成员可以查看，只有当前群主或管理员可编辑。没有修改后端、GroupChat 或 T12 文件。

API 合同由 T07-3 实施者确认后接入：

- GET/PUT `/api/chat/groups/{id}/policy`，保存携带 `revision`。
- GET/PUT `/routing-config`，仅提交 `policy_revision/routing_agent_id/max_route_tokens`。关闭为 null+0，启用要求群调用及有效模型授权，预算 1..1024 且不超过该模型授权预算。
- GET/POST `/routing-rules`、PATCH/DELETE `/routing-rules/{ruleId}`；修改/撤销携带规则 version 和最新 policy_revision，撤销前显式确认。
- GET `/agent-model-grants` 提供路由资格候选；规则目标仅列出当前群已获调用授权的 Agent。目标失权后卡片标识失效，可撤销或重新选择。

四项读取并行，但 policy/routing-config/rules 的共享 revision 必须一致才允许修改。409 不自动重试；网络结果未确认也强制先读取最新状态。读取失败会清空旧卡片并禁用保存，避免凭旧权限快照操作。模式与路由授权不代表模型已经可执行，也不会补执行历史消息。

## 文件

- `frontend/src/components/chat/GroupSettings.tsx`：独立设置组件。
- `frontend/src/components/chat/GroupMembers.tsx`：可展开入口、当前管理权限与可调用 Agent 传入。
- `frontend/src/components/chat/group-chat.css`：复用模型/工作卡样式，新增设置布局及手机单列。
- `frontend/src/__tests__/group-settings.test.tsx`：9 项专项。
- 本 SUMMARY 及 `evidence/T07-ui-*`、`T07-UI-*`、`T07-real-e2e-*`。

## 验证

RED：初始独立组件未实现时 8 项失败；补充非法 MIME 无反馈用例 1 RED 后修复。GREEN：设置 9 + 成员管理 17 = 26/26；typecheck、目标 ESLint、`vite build --outDir /tmp/agentflow-group-settings-build` 均 exit 0，构建 34.33 秒。

Chromium API 夹具 7/7，通过模式保存、路由与预算、规则创建/修改/撤销和 390px 无溢出。桌面及手机截图已检查。未连接模型供应商或执行任务。

- [夹具结果](evidence/T07-ui-result.json)
- [桌面](evidence/T07-ui-desktop.png)
- [390px](evidence/T07-ui-mobile.png)
- [可复跑夹具](evidence/T07-ui-browser.mjs)

真实 FastAPI/MySQL/Redis + React/Chromium 联调 9/9 通过，无 pageerror 或非预期 HTTP 错误。服务地址 FastAPI `http://127.0.0.1:57281`、Vite `http://127.0.0.1:47335`、Redis `127.0.0.1:56707`；随机 schema `af_test_2021996_9c3c6fe59c` 已删除，隔离服务已停止。未访问生产数据库，未连接模型供应商。

真实浏览器覆盖：创建 Agent/群/邀请和授权；版本化触发模式保存；无模型授权 Agent 不列为路由候选及 null+0 关闭合同；规则创建、手机编辑、确认撤销；模拟另一个配置写入后的真实 409 冲突不得自动覆盖；Bob 普通成员只读；撤销群调用后可见规则目标失效。设置修改没有手工创建执行请求。

- [真实结果与请求记录](evidence/T07-real-e2e-result.json)
- [隔离环境及清理](evidence/T07-real-e2e-environment.json)
- [真实桌面](evidence/T07-real-e2e-desktop.png)
- [真实手机](evidence/T07-real-e2e-mobile.png)
- [真实启动器](evidence/T07-real-e2e-runner.py)
- [真实浏览器脚本](evidence/T07-real-e2e-browser.cjs)

边界：真实模型授权资格与路由推断不由本 UI 验收冒充；正向选择具备模型授权的路由 Agent 及预算已由组件和浏览器夹具覆盖。真实后端这次使用无模型密钥的 Agent，验证禁止选用和关闭路由；真实模型资格、建议确认执行与自动任务结果仍由对应后端/整体 UAT 验收。

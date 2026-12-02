# T04-1 会话中心建群与成员操作

日期：2026-11-30。状态：代码、专项验证与独立复审完成；T04-1 建群和成员管理 UI 子合同通过，不代表群协作全量验收完成。

## 行为与复用

- 会话中心新增“协作群 / 单独对话”分区、建群表单及独立群选择。群由当前成员资格列出，不再套用私聊 owner 过滤。进入群清空旧私聊选择，旧 ChatWindow、私聊轮询和私聊 SSE 不接收群 ID。
- 群成员面板显示真实成员 ID 对应的工作区姓名、Agent 名称、人类/Agent 身份、群角色及独立调用授权状态。邀请、移除、退出、转让、授予/撤销调用权限接当前群 API。
- 群主须先转让给当前人类成员才能退出；普通成员没有管理控件；群主也不能授予他人 Agent 的权限。界面限制只辅助交互，最终资格仍由后端每次复核。
- 授权、撤销、移除、转让、退出先显示确认信息；确认可取消或 Escape 关闭。请求中禁用重复操作。失败提示可见，刷新失败清除可操作的旧成员/授权快照。
- 账号切换清空群内存；请求响应绑定账号与工作区；工作区切换丢弃旧结果。群列表检测到当前群不可访问时取消选中并提示。
- 群导航使用已有深色文字 token 作深色底、主色选中；成员人类/Agent 分别采用既有橙/绿语义 token。手机进入成员页后隐藏列表，返回列表恢复焦点；没有添加颜色字面值或依赖。

实际接线：`GET/POST /api/chat/groups`、`GET/POST /{id}/members`、`DELETE /{id}/members/{member_id}`、`PUT /{id}/owner`、`POST /{id}/leave`、`GET /{id}/agent-grants`、`PUT/DELETE /{id}/agent-grants/{agent_id}`，目录使用 `GET /api/workspaces/{id}/members`。请求复用 `dedupedFetch`、原有同源身份和工作区 header 包装；群读取使用 `cache: no-store`，不复用通用五秒权限快照。

## 精确文件范围

代码与测试：

- `frontend/src/pages/ConversationCenter.tsx`
- `frontend/src/stores/chat.ts`
- `frontend/src/components/chat/types.ts`
- `frontend/src/components/chat/GroupMembers.tsx`（新增）
- `frontend/src/components/chat/group-chat.css`（新增；主代理授权的相关样式）
- `frontend/src/__tests__/group-members.test.tsx`（新增）
- 本 SUMMARY。

主代理另授权保存的证据：`evidence/T04-1-desktop.png`、`T04-1-mobile.png`、`T04-1-browser-result.json`、`T04-1-browser.mjs`、`T04-1-final-vitest.log`、`T04-1-regression-vitest.log`。

已有三个代码文件在任务开始前已有脏改，先备份至 `/tmp/agentflow-t04-1-baseline/` 再做局部增量；没有回滚、格式化或覆盖原改动。没有修改 backend、TASK、生产配置或生产数据库。

## 验证证据

1. RED：`npm --prefix frontend test -- group-members.test.tsx`，5/5 失败，原因是缺少 loadGroups/createGroup/selectGroup 以及建群入口；退出码 1，6.73s。不是用 mock 隐藏故障。
2. 首轮 GREEN：同命令 5/5 通过，10.47s。
3. 扩展专项与回归：`npm --prefix frontend test -- group-members.test.tsx ConversationCenter.test.tsx chat-store.test.ts chat-request-isolation.test.ts`，**4 files、43 tests passed**，15.38s，退出码 0。原始输出见 [回归日志](evidence/T04-1-regression-vitest.log)。覆盖成员与授权操作、不可越权授予、取消不写入、旧私聊隔离、账号/工作区在途响应以及撤权。
4. 最后文案/响应式细化后：`npm --prefix frontend test -- group-members.test.tsx ConversationCenter.test.tsx`，**2 files、26 tests passed**（群专项 15 + 会话中心 11），8.64s，退出码 0；没有 React act 警告。见 [最终专项日志](evidence/T04-1-final-vitest.log)。
5. `npm --prefix frontend run typecheck` 通过；在 frontend 目录运行 ESLint 检查上述 5 个 TS/TSX 文件通过；跟踪文件 `git diff --check` 与新增文件行尾空白检查通过。
6. `vite build --outDir /tmp/agentflow-t04-1-build` 通过，14.57s，退出码 0；未写项目 dist。之后仅细化局部文案/样式，最终浏览器与相关专项重新通过。构建有仓库既有 chunk/动态导入提示，未把它们当作新错误。

## 浏览器可用性

Browser 插件/skill 不在当前工具目录，因此复用本机 Playwright + Chromium；未安装新依赖。临时 Vite 服务 `http://127.0.0.1:5174/group-qa.html` 已关闭。

**这是隔离 API 合同夹具验证，不是真实后端 E2E。** 夹具只有 Alice/Bob/研究 Agent 等明确测试数据；真实 FastAPI/MySQL 的整条 UI 往返尚待后续同版联调，不能把本记录计作 AC01–37 全量完成。

浏览器结果 `passed=true`、`errors=[]`，1440×960 与 390×844：

- 建群后进入群成员页；邀请人类与 Agent；Agent 入群后单独确认授权，状态正确更新。
- 转让群主后才可退出；退出从列表移除。
- 手机无横向溢出；群成员页与列表分层；返回后焦点回到建群入口。
- 所有群 API 请求携带当前工作区 header，写请求方法、URL、body 保存在结果 JSON；没有 Vite 错误覆盖层或浏览器脚本/控制台错误。

证据：[桌面截图](evidence/T04-1-desktop.png) · [手机截图](evidence/T04-1-mobile.png) · [结果 JSON](evidence/T04-1-browser-result.json) · [可重跑脚本](evidence/T04-1-browser.mjs)。脚本依赖本机既有 Vite、Playwright 和 Chromium 的绝对路径，不包含凭据。Vite 隔离 harness 有 Tailwind content 配置警告；页面使用已有 CSS token，页面端日志无警告。

原型对照：群/私聊层级、身份色、授权状态、窄屏分层已落地。这里是成员管理子任务；原型的消息页/四页导航/工作/资料/待办不在本任务中伪造入口，群消息页与成员入口组合由 T04-2 及后续任务完成。

## 六维自查与阶梯判定

- 已读取 CodeKit、React best practices、UI-DESIGN、批准原型及 CLAUDE。当前路径及祖先没有 AGENTS.md；没有使用新的 UI 库或状态管理层。
- 复用搜索：`rg 'apiClient|fetchWith|fetch\\(|Modal|Dialog' frontend/src/lib frontend/src/components/ui`；进一步读取 `frontend/src/utils/requestDedup.ts`，采用已有 `dedupedFetch` 并兼容 204 空体。沿用 Zustand 会话 store、agents store、现有 token / btn / input / panel / chip。
- `rg 'ConversationCenter|表单|群|权限|工作区' .specs/LESSONS.md`：命中既有部署/工作区监视器经验，无冲突方案。浏览器使用已有运行环境，无新增安装。
- R1：一个 GroupMembers 实现当前成员生命周期；读取与动作函数分开；无通用权限框架。R2：仅授权文件和证据。R3：群请求错误与身份保护集中于 store 的 groupRequest。R4：不加缓存、任务调度或未来功能占位。R5：组件使用 store 请求入口；未反向引入页面依赖。R6：GroupConversation/GroupMember/GroupAgentGrant 与后端概念对齐。
- 阶梯止点：已有 React/Zustand/请求包装与 token 优先；确认使用简单内联确认区域和原生按钮/选择框；需要独立成员生命周期才新增 GroupMembers。未引入新依赖、schema 或审批流程。
- UI 禁忌：新增控件没有硬编码颜色、装饰渐变、假活动数据、scrollIntoView 或全局 styles 对象。现有项目是 ESM/Vite，不采用仅适用于 Babel script 原型的 window 组件挂载；窄屏、失败、禁用、空态和焦点恢复已验证。

## 限制与后续接点

- `useChat.groups/currentGroupId/selectGroup` 是群选择入口，保持 `conversations/currentConversationId` 专供旧私聊。T04-2 接入群消息/SSE 时应继续使用独立边界。
- 当前成员/API 采用短轮询重验；即时成员变更事件和群消息未读展示由后续接线任务承接。服务器鉴权不依赖前端角色按钮。
- 未部署、未重启生产；真实后端浏览器 E2E、媒体、语音及完整群协作 UAT 尚待。由主代理独立审阅并更新任务门禁。

## 独立复审后补充

Agent 邀请候选新增工作区匹配：仅展示 `workspace_id` 为空或与当前群一致、且未禁用/归档/已入群的 Agent。精确 Vitest 先 RED（跨工作区候选仍出现，1 failed / 15 skipped，3.82s），再 GREEN 全群成员专项 **16/16**，4.41s；修订仅涉及 GroupMembers、AgentLite 类型及专项测试。主代理独立复审无阻断，仍只代表 T04-1 专项通过。

# 主代理门禁记录

独立静态审阅未发现 T04-1 阻断：群 API 合同、工作区切换与旧私聊隔离、撤权后状态清理均符合本片边界。审阅指出跨工作区 Agent 候选 UX，随后以 1 项 RED 复现并修复，群成员专项 16/16 GREEN。主代理结合前述 Vitest、typecheck/lint/build 和隔离浏览器桌面/390px 证据，确认仅建群与成员管理 UI 子合同通过。真实后端浏览器 E2E 和完整四页群界面仍待后续。

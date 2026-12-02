# 群工作确认、取消与路由建议恢复

复用已有 GroupWorkPanel、groupRequest 的账号/工作区检查、真实群工作与路由作业 API。未改后台、store、GroupChat、私聊或持续语音。

明确点名产生的工作与无 @ 路由建议分别展示，避免两个对象 ID 混用。原作者才显示操作；群管理员不能代替作者确认。建议只展示冻结的 Agent 候选，确认提交 policy_revision，不支持客户端改派。两类列表各自按 before_id 翻页，可返回最新页，5 秒刷新当前页。

请求确认/取消提交 revision 和 operation_id。行内取消确认说明：已完成工作不回滚，已经发出的模型调用可能仍计费。取消成功显示“已取消发布，调用结果可能不明”，保留节点的实际完成/失败状态。补充 preprocessing、needs_attention，以及文档/图片/音频/视频材料尚未就绪的原因，没有把上传或排队等同于模型已理解。

同卡连点只发一次；请求期间暂停轮询落地，读代次与 revision 防止迟到列表覆盖动作结果。409 回读并要求重新明确操作，不自动再次提交。网络结果不明先回读对账，若状态未推进只提供携带原操作编号的显式重试。账号/工作区/群变化重新挂载作用域，丢弃迟到结果。读取失败清空旧可操作快照。

## 文件边界

- `frontend/src/components/chat/GroupWorkPanel.tsx`
- `frontend/src/components/chat/group-chat.css`
- 新 `frontend/src/__tests__/group-work-actions.test.tsx`
- `frontend/src/__tests__/group-work-panel.test.tsx` 适配第二个真实列表请求的 fixture
- 本文与 `evidence/T06-2-UI-*`。

## 已验证

新增动作首轮 6 RED/1 通过，随后 7/7 GREEN。补充响应已提交但丢失、动作前列表迟到、建议独立分页，最终 10/10 GREEN。原只读工作卡 2/2 GREEN，聊天标签草稿/未读门禁定向 1/1 GREEN（其余 23 项未重复运行）。最终版本 typecheck、目标 ESLint、Vite build 均 exit 0；构建 24.56 秒，产物 `/tmp/agentflow-group-work-actions-build`。

真实浏览器验收 **7/7 GREEN**：非作者无按钮且强行确认 403；作者双击只发一条确认 POST，同操作回放 200；另一窗口取消后旧卡确认 409、刷新且不自动重发；行内取消及计费提示；浏览器刷新恢复无 @ 建议及固定候选；建议确认/重复确认只创建一条工作；未执行模型、无虚构 Agent 回复。桌面 1440px 与手机 390px 截图已检查，无横向溢出，零 pageerror、零意外 HTTP 错误。首轮脚本因卡头/节点都有“已接单”而定位不唯一，收窄到卡头后通过；原证据保留 `T06-2-UI-locator-failure-*`，未据此修改产品。

随机隔离 MySQL、真实 FastAPI/Redis/React/Chromium。仅模型连接/授权与模型路由决策使用隔离数据库种子；启动器关闭聊天执行队列，假凭据不可执行，所有群消息、列表、确认、取消、权限与 CAS 均走真实 API。不可将其解释为模型执行或路由推断资格。

结果与截图：`evidence/T06-2-UI-real-e2e-result.json`、`*-environment.json`、`*-pending-desktop.png`、`*-pending-mobile.png`、`*-suggestion-mobile.png`。隔离 schema `af_test_2258344_f6d3dec409` 已删除，FastAPI `127.0.0.1:35437`、Vite `127.0.0.1:46635`、Redis `127.0.0.1:37785` 均停止，未选择生产库。

## 后端独立静态审阅

本代理以一位审阅者检查 `group_requests.control_group_request`、`group_auto_routing` 的列表与确认、`group_run_worker`、`group_execution_scope` 及对应路由：作者校验发生在幂等返回前；当前成员/工作区鉴权仍保留；请求动作锁定记录并比较 revision；取消递增 generation、清租约、保留已完成节点；发布前重新检验冻结权限、request revision、租约、generation 与取消标记。路由确认校验原作者、policy_revision、当前策略、来源内容与当前目标资格，已派发决策只回放现有请求。未发现本批 UI 接线的阻断问题。没有冒充两位专家投票，也没有重复运行后台完整测试。

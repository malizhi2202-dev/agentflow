# 验证记录 2026-11-30

根因：用户所指 message 79/80 属于 conversation 23；message 80 的 decision_json 是 conversation_swarm/swarm_id=2，真实讨论存在。ChatWindow 原本把勾选成员沿用后续消息并直接提交，汇总要求突出实质分歧。

实现：只读职责匹配推荐API；每轮原生dialog确认、候选/理由/勾选、同意讨论、否单Agent继续、返回编辑、Escape按否继续；跨会话迟到响应丢弃、完成后重置成员。沿用服务端swarm准入和权限检查。汇总先判断和可操作建议；询问/评价不发任务写操作。

验证：
- 随机隔离MySQL：tests.test_discussion_recommendations，2/2，19.256s；无消息或运行副作用、不可调用/停用成员过滤、普通招呼不推荐。
- Vitest ChatWindow.test.tsx + chat-discussion-consent.test.tsx：28/28；同意/拒绝/跨会话/不延续成员。
- npm run build：tsc + Vite成功，构建24.82s。
- Python py_compile、scoped git diff --check成功。
- 5173和8000的systemd服务均已重启，active。

限制：推荐为可解释的职责关键词匹配，不是语义模型排序。尚无真实浏览器+在线多Agent本轮产出质量验收；回答内容依赖模型，提示规则不等于结果证明。

## 用户修订验收
移除输入区手动讨论details及手动选择兜底，只有系统推荐后出现确认弹窗。收紧推荐、讨论准入、成员执行前后与发布权限，不自动使用其他owner的私有Agent。
验证：前端28/28；隔离MySQL推荐+ConversationSwarmAdmissionTests共11/11，123.730s；构建通过25.42s；Python编译和scoped diff检查通过。5173/8000均已重启active。

## 询问卡片位置修正
用户明确要求跟随当前对话的询问卡片，非全屏居中弹窗。以composer矩形锚定left/width/bottom，增加专属样式、淡遮罩与窄屏滚动。全局reset原本覆盖原生dialog的margin导致左上角显示。
Browser plugin not available；本地Playwright+已安装Chromium，临时渲染真实ChatWindow并模拟推荐接口，1440×900、390×844均验证卡片在聊天栏内、输入区上方、不溢出及拒绝正常发送。截图 /tmp/agentflow-discussion-1440.png、/tmp/agentflow-discussion-390.png。临时页面已删除；未将模拟接口验证声称为真实后端讨论验证。
前端28/28；构建通过14.74s；5173已重启active。

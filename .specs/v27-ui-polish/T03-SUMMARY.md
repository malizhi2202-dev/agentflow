# T03 Summary：ProjectDetail 分栏

- 项目详情按概览、对话、Agent、编排、监控、历史六个页签组织。
- 增加 tab/tabpanel 语义、方向键/Home/End 键盘交互及选中态；已访问面板保持挂载，聊天草稿和面板状态可保留。
- Agent 面板请求受每项目进入标记保护，避免来回切换重复拉取；移除不可达的旧指标块。
- 新增回归覆盖键盘切换、聊天面板保留与 Agent 面板仅请求一次。
- 验证：ProjectDetail 2 项测试通过；TypeScript 检查及整组定向测试通过。

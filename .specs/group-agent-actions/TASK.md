# 群内任务动作：第一批
用户授权：群Agent可按用户要求执行动作，以用户/Agent配置/资源权限的交集为准。保持现有MySQL内部自增ID与显示编号。
复用：agent_chat_tools.execute、capabilities、任务API、group execution scope、ChatEvent持久事件、Hermes文本推理。
- [x] 按WS编号查询任务与项目，工具目录按实时权限和Agent model_config_json.group_tool_allowlist计算；未配置时沿用用户已有工具权限，非Agent owner仅文本回复。
- [x] 明确动作指令才开放写工具，多Agent同条交办拒绝写动作；共享任务上下文只允许全体人类成员可读的目标。
- [x] 有界平台工具JSON循环；调用前后权限复核；操作事件可查，重启不重放外部副作用。
- [x] 验证查询/启动实际队列、权限拒绝、更新后群回复发布；重启后端。
范围：平台任务/项目与负责人查询、创建/指派/状态/评论。执行仓库代码依托任务执行器，不开放群消息到主机任意终端。未解决的资源操作另行接入既有平台工具。
